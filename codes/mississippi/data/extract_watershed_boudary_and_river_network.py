"""Option 2: Auto-merge QGIS-selected HydroBASINS sub-basins and clip HydroRIVERS using GDAL/OGR.

Workflow using only the GDAL/OGR Python API (`osgeo.gdal`, `osgeo.ogr`, `osgeo.osr`):
1. Load one or more HydroBASINS sub-basin polygons manually selected and exported
   from QGIS.
2. Repair geometries and automatically merge/dissolve them into a single clean
   watershed boundary polygon (or keep separate units with --no-dissolve).
3. Load HydroRIVERS within the boundary bounding box, prune reaches to target
   mesh scale (UPLAND_SKM and ORD_STRA), clip to the boundary, validate
   LineString geometries, and export both outputs to GeoJSON.
"""

import argparse
from pathlib import Path
from typing import Optional

from osgeo import gdal, ogr, osr

gdal.UseExceptions()

sFilename_watershed_boudnary = "/Users/changliao/workspace/python/liao_hexwatershed_enforced_watershed_boundary/data/mississippi/input/watershed_boundary.geojson"
sFilename_hydroriver = "/Users/changliao/scratch/rawdata/hydrology/hydrosheds/hydroriver/HydroRIVERS_v10_na_shp/HydroRIVERS_v10_na.shp"


def _make_srs(crs_str: str) -> osr.SpatialReference:
    """Create a SpatialReference with traditional GIS (lon, lat) axis order."""
    srs = osr.SpatialReference()
    srs.SetFromUserInput(crs_str)
    srs.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)
    return srs


def _make_transform(
    src_srs: Optional[osr.SpatialReference], target_srs: osr.SpatialReference
) -> Optional[osr.CoordinateTransformation]:
    """Return a CoordinateTransformation if src_srs differs from target_srs."""
    if src_srs is None:
        return None
    src_clone = src_srs.Clone()
    src_clone.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)
    if src_clone.IsSame(target_srs):
        return None
    return osr.CoordinateTransformation(src_clone, target_srs)


def _repair_geom(geom: ogr.Geometry) -> ogr.Geometry:
    """Ensure geometry is valid via MakeValid when needed."""
    if not geom.IsValid():
        geom = geom.MakeValid()
    return geom


def _extract_linestrings(geom: ogr.Geometry) -> list[ogr.Geometry]:
    """Recursively explode multi-part/collection geometries into valid non-zero LineStrings."""
    if geom is None or geom.IsEmpty():
        return []
    flat_type = ogr.GT_Flatten(geom.GetGeometryType())
    if flat_type == ogr.wkbLineString:
        if geom.Length() > 0:
            repaired = _repair_geom(geom)
            if not repaired.IsEmpty() and repaired.Length() > 0:
                return [repaired]
        return []
    if flat_type in (ogr.wkbMultiLineString, ogr.wkbGeometryCollection):
        lines: list[ogr.Geometry] = []
        for i in range(geom.GetGeometryCount()):
            lines.extend(_extract_linestrings(geom.GetGeometryRef(i)))
        return lines
    return []


def merge_qgis_subbasins(
    subbasins_path: Path,
    target_srs: osr.SpatialReference,
    dissolve: bool = True,
) -> tuple[list[tuple[dict, ogr.Geometry]], int]:
    """Load QGIS-exported sub-basins, repair geometries, and auto-merge into one boundary."""
    ds = ogr.Open(str(subbasins_path), 0)
    if ds is None:
        raise RuntimeError(f"Failed to open sub-basins dataset: {subbasins_path}")
    layer = ds.GetLayer(0)
    coord_tx = _make_transform(layer.GetSpatialRef(), target_srs)

    selected: list[tuple[dict, ogr.Geometry]] = []
    for idx, feat in enumerate(layer):
        geom = feat.GetGeometryRef()
        if geom is None or geom.IsEmpty():
            continue
        g = geom.Clone()
        if coord_tx is not None:
            g.Transform(coord_tx)
        g = _repair_geom(g)
        selected.append(({"subbasin_idx": idx}, g))
    ds = None

    n_subbasins = len(selected)
    if n_subbasins == 0:
        raise ValueError(f"No valid features found in {subbasins_path}")

    if not dissolve:
        return selected, n_subbasins

    multi_poly = ogr.Geometry(ogr.wkbMultiPolygon)
    for _, g in selected:
        flat_type = ogr.GT_Flatten(g.GetGeometryType())
        if flat_type == ogr.wkbPolygon:
            multi_poly.AddGeometry(g)
        elif flat_type == ogr.wkbMultiPolygon:
            for i in range(g.GetGeometryCount()):
                multi_poly.AddGeometry(g.GetGeometryRef(i))

    merged = _repair_geom(multi_poly.UnionCascaded())
    if merged is None or merged.IsEmpty() or not merged.IsValid():
        raise ValueError("Merged watershed boundary is empty or invalid.")
    return [({"dissolve_id": 1}, merged)], n_subbasins


def clip_and_prune_rivers(
    hyriv_path: Path,
    boundary_feats: list[tuple[dict, ogr.Geometry]],
    min_upland_skm: float,
    min_order: int,
    target_srs: osr.SpatialReference,
) -> tuple[list[tuple[dict, ogr.Geometry]], list[tuple[str, int]]]:
    """Load HydroRIVERS within boundary bbox, prune to mesh scale, clip, and validate."""
    boundary_union = boundary_feats[0][1]
    if len(boundary_feats) > 1:
        multi = ogr.Geometry(ogr.wkbMultiPolygon)
        for _, bg in boundary_feats:
            flat_type = ogr.GT_Flatten(bg.GetGeometryType())
            if flat_type == ogr.wkbPolygon:
                multi.AddGeometry(bg)
            elif flat_type == ogr.wkbMultiPolygon:
                for i in range(bg.GetGeometryCount()):
                    multi.AddGeometry(bg.GetGeometryRef(i))
        boundary_union = _repair_geom(multi.UnionCascaded())

    minx, maxx, miny, maxy = boundary_union.GetEnvelope()

    ds = ogr.Open(str(hyriv_path), 0)
    if ds is None:
        raise RuntimeError(f"Failed to open HydroRIVERS dataset: {hyriv_path}")
    layer = ds.GetLayer(0)
    coord_tx = _make_transform(layer.GetSpatialRef(), target_srs)

    layer.SetAttributeFilter(
        f"UPLAND_SKM >= {min_upland_skm} AND ORD_STRA >= {min_order}"
    )
    if coord_tx is None:
        layer.SetSpatialFilterRect(minx, miny, maxx, maxy)

    layer_defn = layer.GetLayerDefn()
    field_specs = [
        (layer_defn.GetFieldDefn(i).GetName(), layer_defn.GetFieldDefn(i).GetType())
        for i in range(layer_defn.GetFieldCount())
    ]

    clipped_reaches: list[tuple[dict, ogr.Geometry]] = []
    for feat in layer:
        geom = feat.GetGeometryRef()
        if geom is None or geom.IsEmpty():
            continue
        g = geom.Clone()
        if coord_tx is not None:
            g.Transform(coord_tx)
        clipped = g.Intersection(boundary_union)
        lines = _extract_linestrings(clipped)
        if lines:
            attrs = {name: feat.GetField(name) for name, _ in field_specs}
            for line in lines:
                clipped_reaches.append((attrs, line))
    ds = None

    if not clipped_reaches:
        raise ValueError(
            f"No reaches remain after pruning/clipping (UPLAND_SKM>={min_upland_skm}, ORD_STRA>={min_order})."
        )
    return clipped_reaches, field_specs


def _write_geojson(
    out_path: Path,
    layer_name: str,
    srs: osr.SpatialReference,
    geom_type: int,
    features: list[tuple[dict, ogr.Geometry]],
    field_specs: list[tuple[str, int]],
) -> None:
    """Write features to a GeoJSON file using OGR."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    if out_path.exists():
        out_path.unlink()

    driver = ogr.GetDriverByName("GeoJSON")
    out_ds = driver.CreateDataSource(str(out_path))
    if out_ds is None:
        raise RuntimeError(f"Failed to create GeoJSON: {out_path}")

    out_layer = out_ds.CreateLayer(layer_name, srs=srs, geom_type=geom_type)
    for name, ftype in field_specs:
        out_layer.CreateField(ogr.FieldDefn(name, ftype))

    layer_defn = out_layer.GetLayerDefn()
    for attrs, geom in features:
        feat = ogr.Feature(layer_defn)
        for name, _ in field_specs:
            if name in attrs and attrs[name] is not None:
                feat.SetField(name, attrs[name])
        feat.SetGeometry(geom)
        out_layer.CreateFeature(feat)
        feat = None
    out_ds = None


def extract_watershed_boundary_and_river_network(
    subbasins_path: Path,
    hyriv_path: Path,
    min_upland_skm: float,
    min_order: int,
    out_boundary: Path,
    out_rivers: Path,
    target_crs: str = "EPSG:4326",
    dissolve: bool = True,
) -> None:
    """Run the full Option 2 GDAL/OGR boundary-merge and river-clipping pipeline."""
    srs = _make_srs(target_crs)

    boundary_feats, n_subbasins = merge_qgis_subbasins(
        subbasins_path, target_srs=srs, dissolve=dissolve
    )
    river_feats, river_fields = clip_and_prune_rivers(
        hyriv_path,
        boundary_feats,
        min_upland_skm=min_upland_skm,
        min_order=min_order,
        target_srs=srs,
    )

    boundary_fields = (
        [("dissolve_id", ogr.OFTInteger)]
        if dissolve
        else [("subbasin_idx", ogr.OFTInteger)]
    )
    _write_geojson(
        out_boundary,
        "watershed_boundary",
        srs,
        ogr.wkbMultiPolygon,
        boundary_feats,
        boundary_fields,
    )
    _write_geojson(
        out_rivers, "river_network", srs, ogr.wkbLineString, river_feats, river_fields
    )

    print(
        f"Merged {n_subbasins} sub-basin(s) into {len(boundary_feats)} boundary feature(s) -> {out_boundary}"
    )
    print(f"Saved clipped river network ({len(river_feats)} reach(es)) -> {out_rivers}")


def parse_args(argv: Optional[list[str]] = None) -> argparse.Namespace:
    default_data_dir = Path(__file__).resolve().parent
    parser = argparse.ArgumentParser(
        description="Option 2: GDAL/OGR merge of QGIS-selected HydroBASINS sub-basins and HydroRIVERS clip."
    )
    parser.add_argument(
        "--subbasins",
        type=Path,
        default=Path(sFilename_watershed_boudnary),
        help="Path to QGIS-exported HydroBASINS sub-basins file.",
    )
    parser.add_argument(
        "--hydrorivers",
        type=Path,
        default=Path(sFilename_hydroriver),
        help="Path to HydroRIVERS vector file.",
    )
    parser.add_argument(
        "--min-upland-skm", type=float, default=500.0, help="Minimum UPLAND_SKM (km^2)."
    )
    parser.add_argument(
        "--min-order", type=int, default=3, help="Minimum Strahler stream order."
    )
    parser.add_argument(
        "--no-dissolve", action="store_true", help="Do not merge sub-basin polygons."
    )
    parser.add_argument(
        "--out-boundary",
        type=Path,
        default=default_data_dir / "mississippi_boundary_opt2.geojson",
        help="Output GeoJSON path for merged watershed boundary.",
    )
    parser.add_argument(
        "--out-rivers",
        type=Path,
        default=default_data_dir / "mississippi_rivers_opt2.geojson",
        help="Output GeoJSON path for clipped river network.",
    )
    parser.add_argument("--crs", type=str, default="EPSG:4326", help="Target CRS.")
    return parser.parse_args(argv)


if __name__ == "__main__":
    args = parse_args()
    extract_watershed_boundary_and_river_network(
        subbasins_path=args.subbasins,
        hyriv_path=args.hydrorivers,
        min_upland_skm=args.min_upland_skm,
        min_order=args.min_order,
        out_boundary=args.out_boundary,
        out_rivers=args.out_rivers,
        target_crs=args.crs,
        dissolve=not args.no_dissolve,
    )
