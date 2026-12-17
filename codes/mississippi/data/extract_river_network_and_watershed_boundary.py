"""Option 1: River-first extraction of river network and watershed boundary using GDAL/OGR.

Starting from an approximate outlet location (lon, lat) and approximate drainage area (km^2),
this script uses only the GDAL/OGR Python API (`osgeo.gdal`, `osgeo.ogr`, `osgeo.osr`) and
`hexwatershed_utility`:
1. Searches HydroRIVERS near the outlet and selects the reach with the largest UPLAND_SKM
   consistent with the drainage approximation.
2. Traces all upstream reaches via NEXT_DOWN / MAIN_RIV and prunes to target mesh scale.
3. Writes the validated river network GeoJSON.
4. Calls `find_containing_boundary` to find the smallest HydroBASINS polygon that
   completely contains the extracted river network, and exports it as the watershed boundary.
"""

import argparse
from collections import defaultdict, deque
from pathlib import Path
from typing import Optional

from hexwatershed_utility.preprocess.feature.watershed_boundary.find_boundary import (
    find_containing_boundary,
)
from osgeo import gdal, ogr, osr

gdal.UseExceptions()

# Default Mississippi configuration (can also be overridden via CLI arguments)
dLongitude_outlet_approx = -89.25
dLatitude_outlet_approx = 29.15
dDrainage_area_approx = 3.2e6  # km^2
sFilename_hydroriver = "/Users/changliao/scratch/rawdata/hydrology/hydrosheds/hydroriver/HydroRIVERS_v10_na_shp/HydroRIVERS_v10_na.shp"
sWorkspace_hydrobasin = "/Users/changliao/scratch/rawdata/hydrology/hydrosheds/hydrobasin/hybas_lake_na_lev01-12_v1c"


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


def find_outlet_reach(
    hyriv_path: Path,
    lon: float,
    lat: float,
    radius_deg: float,
    approx_skm: float,
    tol_frac: float,
    target_srs: osr.SpatialReference,
) -> tuple[int, int, float]:
    """Find candidate reaches near (lon, lat) and return (HYRIV_ID, MAIN_RIV, UPLAND_SKM)."""
    ds = ogr.Open(str(hyriv_path), 0)
    if ds is None:
        raise RuntimeError(f"Failed to open HydroRIVERS dataset: {hyriv_path}")
    layer = ds.GetLayer(0)
    coord_tx = _make_transform(layer.GetSpatialRef(), target_srs)

    pt = ogr.Geometry(ogr.wkbPoint)
    pt.AddPoint(lon, lat)
    search_buf = pt.Buffer(radius_deg)

    if coord_tx is None:
        layer.SetSpatialFilterRect(
            lon - radius_deg, lat - radius_deg, lon + radius_deg, lat + radius_deg
        )

    candidates: list[tuple[int, int, float]] = []
    for feat in layer:
        geom = feat.GetGeometryRef()
        if geom is None or geom.IsEmpty():
            continue
        g = geom.Clone()
        if coord_tx is not None:
            g.Transform(coord_tx)
        if g.Intersects(search_buf):
            candidates.append(
                (
                    int(feat.GetField("HYRIV_ID")),
                    int(feat.GetField("MAIN_RIV")),
                    float(feat.GetField("UPLAND_SKM")),
                )
            )
    ds = None

    if not candidates:
        raise ValueError(
            f"No HydroRIVERS reaches found within {radius_deg} deg of ({lon}, {lat})."
        )

    low = approx_skm * (1.0 - tol_frac)
    high = approx_skm * (1.0 + tol_frac)
    matched = [c for c in candidates if low <= c[2] <= high]
    pool = matched if matched else candidates
    pool.sort(key=lambda c: c[2], reverse=True)
    return pool[0]


def trace_upstream_reaches(
    hyriv_path: Path,
    outlet_hyriv_id: int,
    main_riv_id: int,
    target_srs: osr.SpatialReference,
) -> tuple[list[tuple[dict, ogr.Geometry]], list[tuple[str, int]]]:
    """Load MAIN_RIV reaches and traverse NEXT_DOWN upstream from outlet_hyriv_id."""
    ds = ogr.Open(str(hyriv_path), 0)
    if ds is None:
        raise RuntimeError(f"Failed to open HydroRIVERS dataset: {hyriv_path}")
    layer = ds.GetLayer(0)
    layer.SetAttributeFilter(f"MAIN_RIV = {main_riv_id}")
    coord_tx = _make_transform(layer.GetSpatialRef(), target_srs)

    layer_defn = layer.GetLayerDefn()
    field_specs = [
        (layer_defn.GetFieldDefn(i).GetName(), layer_defn.GetFieldDefn(i).GetType())
        for i in range(layer_defn.GetFieldCount())
    ]

    children: dict[int, list[int]] = defaultdict(list)
    reaches: dict[int, tuple[dict, ogr.Geometry]] = {}
    for feat in layer:
        geom = feat.GetGeometryRef()
        if geom is None or geom.IsEmpty():
            continue
        g = geom.Clone()
        if coord_tx is not None:
            g.Transform(coord_tx)
        hyriv_id = int(feat.GetField("HYRIV_ID"))
        next_down = int(feat.GetField("NEXT_DOWN"))
        children[next_down].append(hyriv_id)
        attrs = {name: feat.GetField(name) for name, _ in field_specs}
        reaches[hyriv_id] = (attrs, g)
    ds = None

    visited: set[int] = set()
    queue: deque[int] = deque([outlet_hyriv_id])
    upstream: list[tuple[dict, ogr.Geometry]] = []
    while queue:
        curr = queue.popleft()
        if curr in visited:
            continue
        visited.add(curr)
        if curr in reaches:
            upstream.append(reaches[curr])
        queue.extend(children.get(curr, []))

    return upstream, field_specs


def prune_rivers(
    upstream_rivers: list[tuple[dict, ogr.Geometry]],
    min_upland_skm: float,
    min_order: int,
) -> list[tuple[dict, ogr.Geometry]]:
    """Prune reaches to target mesh scale and validate LineStrings."""
    pruned: list[tuple[dict, ogr.Geometry]] = []
    for attrs, geom in upstream_rivers:
        if (
            float(attrs["UPLAND_SKM"]) < min_upland_skm
            or int(attrs["ORD_STRA"]) < min_order
        ):
            continue
        for line in _extract_linestrings(geom):
            pruned.append((attrs, line))

    if not pruned:
        raise ValueError(
            f"No reaches remain after pruning (UPLAND_SKM>={min_upland_skm}, ORD_STRA>={min_order})."
        )
    return pruned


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


def extract_river_network_and_watershed_boundary(
    hyriv_path: Path,
    hybas_folder: Path,
    outlet_lon: float,
    outlet_lat: float,
    search_radius_deg: float,
    approx_drainage_skm: float,
    drainage_tol_frac: float,
    min_upland_skm: float,
    min_order: int,
    out_boundary: Path,
    out_rivers: Path,
    target_crs: str = "EPSG:4326",
) -> None:
    """Run the full Option 1 GDAL/OGR river-first extraction pipeline."""
    srs = _make_srs(target_crs)

    outlet_hyriv_id, main_riv_id, upland_skm = find_outlet_reach(
        hyriv_path,
        outlet_lon,
        outlet_lat,
        search_radius_deg,
        approx_drainage_skm,
        drainage_tol_frac,
        srs,
    )
    print(
        f"Selected outlet HYRIV_ID={outlet_hyriv_id}, "
        f"MAIN_RIV={main_riv_id}, UPLAND_SKM={upland_skm:.1f}"
    )

    upstream_rivers, river_fields = trace_upstream_reaches(
        hyriv_path, outlet_hyriv_id, main_riv_id, srs
    )
    print(f"Traced {len(upstream_rivers)} upstream reaches.")

    river_feats = prune_rivers(
        upstream_rivers, min_upland_skm=min_upland_skm, min_order=min_order
    )
    _write_geojson(
        out_rivers, "river_network", srs, ogr.wkbLineString, river_feats, river_fields
    )
    print(f"Saved river network ({len(river_feats)} reach(es)) -> {out_rivers}")

    # Find the smallest HydroBASINS polygon that completely contains the river network
    boundary_wkt = find_containing_boundary(
        sFilename_river_network_in=str(out_rivers),
        sFolder_boundary_in=str(hybas_folder),
        sDataset_type="hydrobasins",
    )
    if not boundary_wkt:
        raise RuntimeError(
            f"find_containing_boundary failed to locate a containing polygon in {hybas_folder}"
        )

    boundary_geom = _repair_geom(ogr.CreateGeometryFromWkt(boundary_wkt))
    _write_geojson(
        out_boundary,
        "watershed_boundary",
        srs,
        ogr.wkbMultiPolygon,
        [({"id": 1}, boundary_geom)],
        [("id", ogr.OFTInteger)],
    )
    print(f"Saved watershed boundary -> {out_boundary}")


def parse_args(argv: Optional[list[str]] = None) -> argparse.Namespace:
    default_data_dir = Path(__file__).resolve().parent

    parser = argparse.ArgumentParser(
        description="Option 1: GDAL/OGR river-first extraction of HydroRIVERS and HydroBASINS."
    )
    parser.add_argument(
        "--hydrorivers",
        type=Path,
        default=Path(sFilename_hydroriver),
        help="Path to HydroRIVERS vector file.",
    )
    parser.add_argument(
        "--hydrobasins",
        type=Path,
        default=Path(sWorkspace_hydrobasin),
        help="Path to HydroBASINS workspace directory.",
    )
    parser.add_argument(
        "--outlet-lon",
        type=float,
        default=dLongitude_outlet_approx,
        help="Approximate outlet longitude.",
    )
    parser.add_argument(
        "--outlet-lat",
        type=float,
        default=dLatitude_outlet_approx,
        help="Approximate outlet latitude.",
    )
    parser.add_argument(
        "--search-radius", type=float, default=0.50, help="Search radius (degrees)."
    )
    parser.add_argument(
        "--approx-drainage",
        type=float,
        default=dDrainage_area_approx,
        help="Approx drainage area (km^2).",
    )
    parser.add_argument(
        "--drainage-tol",
        type=float,
        default=0.50,
        help="Drainage area tolerance fraction.",
    )
    parser.add_argument(
        "--min-upland-skm", type=float, default=500.0, help="Minimum UPLAND_SKM (km^2)."
    )
    parser.add_argument(
        "--min-order", type=int, default=3, help="Minimum Strahler stream order."
    )
    parser.add_argument(
        "--out-boundary",
        type=Path,
        default=default_data_dir / "mississippi_boundary_opt1.geojson",
        help="Output GeoJSON path for watershed boundary.",
    )
    parser.add_argument(
        "--out-rivers",
        type=Path,
        default=default_data_dir / "mississippi_rivers_opt1.geojson",
        help="Output GeoJSON path for river network.",
    )
    parser.add_argument("--crs", type=str, default="EPSG:4326", help="Target CRS.")
    return parser.parse_args(argv)


if __name__ == "__main__":
    args = parse_args()
    extract_river_network_and_watershed_boundary(
        hyriv_path=args.hydrorivers,
        hybas_folder=args.hydrobasins,
        outlet_lon=args.outlet_lon,
        outlet_lat=args.outlet_lat,
        search_radius_deg=args.search_radius,
        approx_drainage_skm=args.approx_drainage,
        drainage_tol_frac=args.drainage_tol,
        min_upland_skm=args.min_upland_skm,
        min_order=args.min_order,
        out_boundary=args.out_boundary,
        out_rivers=args.out_rivers,
        target_crs=args.crs,
    )
