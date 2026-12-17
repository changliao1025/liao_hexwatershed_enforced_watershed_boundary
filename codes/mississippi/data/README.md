# Preparing HydroSHEDS Watershed Boundary & River Network for HexWatershed

This guide provides **two workflows** to prepare **watershed boundary** (**HydroBASINS**) and **river network** (**HydroRIVERS**) inputs from HydroSHEDS for a **HexWatershed** / **PyFlowline** simulation (e.g., the Mississippi River Basin):

1. **Option 1 (Python — River-First):** Provide an approximate outlet location and drainage area in Python; automatically find the largest matching river drainage, trace upstream, extract/dissolve the watershed boundary, and prune/clip rivers.
2. **Option 2 (QGIS Manual Boundary + Python Auto-Merge & River Clip):** Manually select one or more HydroBASINS sub-basins in QGIS, export them, and run Python to automatically merge/dissolve them into one clean boundary and clip/prune HydroRIVERS to mesh scale.

---

## Key Practical Choices Before You Extract

1. **Single-Basin vs. Multi-Basin Domain**
   - **Single-watershed workflow:** Dissolve selected sub-basins into one clean outer boundary polygon.
   - **Multi-basin / continuous domain:** Keep individual `HYBAS_ID` sub-basin units intact if running a multi-watershed setup.

2. **Mesh Resolution vs. Stream Density**
   - Coarser hexagonal meshes (e.g., coarser DGGS levels or larger cell areas) need more aggressive tributary pruning so stream burning and flow routing remain stable and fast.
   - **Attribute pruning:** Filter HydroRIVERS by `UPLAND_SKM` and `ORD_STRA` matched to your target cell area.
   - **Network simplification:** Optionally pass the extracted network through **REACH** before PyFlowline preprocessing.

3. **DEM & Auxiliary Layers**
   - Pair your boundary and river network with a matching elevation raster (e.g., HydroSHEDS DEM) in a consistent CRS (**EPSG:4326** by default for PyFlowline / HexWatershed).

---

## Workflow Overview

| Step | Task | Option 1 (Python River-First) | Option 2 (QGIS Boundary + Python Merge/Clip) |
| :--- | :--- | :--- | :--- |
| **1** | Acquire regional tiles | Load HydroRIVERS + HydroBASINS in `EPSG:4326` | Load HydroBASINS in QGIS + HydroRIVERS in `EPSG:4326` |
| **2** | Define watershed boundary | Match outlet `(lon, lat)` & drainage approx $\rightarrow$ largest `UPLAND_SKM` $\rightarrow$ trace upstream $\rightarrow$ dissolve HydroBASINS | Manually select sub-basin(s) in QGIS $\rightarrow$ export $\rightarrow$ Python auto-dissolves into one clean polygon |
| **3** | Extract & prune river network | Prune upstream reaches to mesh scale & clip to boundary | Use dissolved boundary to spatially read, prune to mesh scale, and clip HydroRIVERS |
| **4** | Validate topology & CRS | Remove null/zero-length geometries, explode MultiLineStrings, verify `is_valid` & `EPSG:4326` | Remove null/zero-length geometries, explode MultiLineStrings, verify `is_valid` & `EPSG:4326` |

### Python Prerequisites
```bash
pip install geopandas shapely pyogrio
```

---

## Option 1: Automated Python River-First Workflow (HydroRIVERS $\rightarrow$ HydroBASINS)

Use this when you want a fully scripted workflow starting from an **approximate outlet `(lon, lat)`** and **approximate drainage area (km²)**. The algorithm locates nearby HydroRIVERS reaches, selects the reach with the **largest `UPLAND_SKM`** matching your drainage approximation, traces upstream reaches, derives and dissolves the HydroBASINS boundary, and outputs a mesh-ready river network.

```python
from collections import defaultdict, deque
from pathlib import Path
import geopandas as gpd
from shapely.geometry import Point
from shapely.validation import make_valid

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------
DATA_DIR = Path("codes/mississippi/data")
HYRIV_PATH = DATA_DIR / "HydroRIVERS_v10_na.shp"
HYBAS_PATH = DATA_DIR / "hybas_na_lev06_v1c.shp"

OUT_RIVERS = DATA_DIR / "mississippi_rivers_opt1.geojson"
OUT_BOUNDARY = DATA_DIR / "mississippi_boundary_opt1.geojson"

# User approximations for outlet and drainage area
OUTLET_LON = -89.25           # Approximate outlet longitude (degrees)
OUTLET_LAT = 29.15            # Approximate outlet latitude (degrees)
SEARCH_RADIUS_DEG = 0.50      # Spatial search radius around outlet
APPROX_DRAINAGE_SKM = 3.2e6   # Approximate drainage area (km^2)
DRAINAGE_TOL_FRAC = 0.50      # Accept reaches within +/-50% (fallback to largest nearby)

# Mesh-scale river pruning thresholds
MIN_UPLAND_SKM = 500.0
MIN_STRAHLER_ORDER = 3
TARGET_CRS = "EPSG:4326"


def find_outlet_reach(
    rivers: gpd.GeoDataFrame,
    lon: float,
    lat: float,
    radius_deg: float,
    approx_skm: float,
    tol_frac: float = 0.5,
) -> gpd.GeoSeries:
    """Find candidate reaches near (lon, lat) and pick the largest matching drainage."""
    search_geom = Point(lon, lat).buffer(radius_deg)
    candidates = rivers[rivers.intersects(search_geom)].copy()
    if candidates.empty:
        raise ValueError(f"No HydroRIVERS reaches found within {radius_deg}° of ({lon}, {lat}).")

    low, high = approx_skm * (1.0 - tol_frac), approx_skm * (1.0 + tol_frac)
    matched = candidates[(candidates["UPLAND_SKM"] >= low) & (candidates["UPLAND_SKM"] <= high)]

    # Pick the largest drainage area among matched candidates (or all nearby if none in tolerance)
    pool = matched if not matched.empty else candidates
    return pool.sort_values("UPLAND_SKM", ascending=False).iloc[0]


def trace_upstream_reaches(rivers: gpd.GeoDataFrame, outlet_hyriv_id: int) -> gpd.GeoDataFrame:
    """Traverse NEXT_DOWN graph upstream from the selected outlet reach."""
    children = defaultdict(list)
    for hyriv_id, next_down in zip(rivers["HYRIV_ID"], rivers["NEXT_DOWN"]):
        children[int(next_down)].append(int(hyriv_id))

    visited = set()
    queue = deque([int(outlet_hyriv_id)])
    while queue:
        curr = queue.popleft()
        if curr in visited:
            continue
        visited.add(curr)
        queue.extend(children.get(curr, []))

    return rivers[rivers["HYRIV_ID"].isin(visited)].copy()


def run_river_first_pipeline() -> None:
    # Step 1: Load HydroRIVERS & HydroBASINS
    rivers = gpd.read_file(HYRIV_PATH)
    basins = gpd.read_file(HYBAS_PATH)
    rivers = rivers.set_crs(TARGET_CRS) if rivers.crs is None else rivers.to_crs(TARGET_CRS)
    basins = basins.set_crs(TARGET_CRS) if basins.crs is None else basins.to_crs(TARGET_CRS)

    # Step 2: Locate outlet reach & trace upstream river network
    outlet = find_outlet_reach(
        rivers, OUTLET_LON, OUTLET_LAT, SEARCH_RADIUS_DEG, APPROX_DRAINAGE_SKM, DRAINAGE_TOL_FRAC
    )
    print(f"Selected outlet HYRIV_ID={outlet['HYRIV_ID']} (UPLAND_SKM={outlet['UPLAND_SKM']:.1f})")

    main_riv_sub = rivers[rivers["MAIN_RIV"] == outlet["MAIN_RIV"]]
    upstream_rivers = trace_upstream_reaches(main_riv_sub, int(outlet["HYRIV_ID"]))

    # Build watershed boundary from HydroBASINS intersecting the upstream network
    basin_sel = gpd.sjoin(basins, upstream_rivers[["geometry"]], how="inner", predicate="intersects")
    basin_sel = basins.loc[basin_sel.index.unique()].copy()
    basin_sel["geometry"] = basin_sel["geometry"].apply(make_valid)
    basin_sel["dissolve_id"] = 1
    boundary = basin_sel.dissolve(by="dissolve_id", as_index=False)
    boundary["geometry"] = boundary["geometry"].apply(make_valid)

    # Step 3 & 4: Prune rivers to mesh scale, clip to boundary, and validate
    pruned = upstream_rivers[
        (upstream_rivers["UPLAND_SKM"] >= MIN_UPLAND_SKM)
        & (upstream_rivers["ORD_STRA"] >= MIN_STRAHLER_ORDER)
    ].copy()
    clipped = gpd.clip(pruned, boundary)
    clipped = clipped[~clipped.geometry.is_empty & clipped.geometry.notnull()].copy()
    clipped = clipped[clipped.geometry.length > 0].copy()
    clipped["geometry"] = clipped["geometry"].apply(make_valid)
    clipped = clipped.explode(index_parts=False).reset_index(drop=True)
    clipped = clipped[clipped.geometry.type == "LineString"].copy()

    assert boundary.is_valid.all() and clipped.is_valid.all(), "Invalid output geometries!"

    boundary.to_file(OUT_BOUNDARY, driver="GeoJSON")
    clipped.to_file(OUT_RIVERS, driver="GeoJSON")
    print(f"Saved boundary -> {OUT_BOUNDARY} | rivers ({len(clipped)} reaches) -> {OUT_RIVERS}")


if __name__ == "__main__":
    run_river_first_pipeline()
```

---

## Option 2: QGIS Manual Sub-Basin Selection + Python Auto-Merge & River Clip

Use this when you want full visual control in **QGIS** to manually select or edit the target HydroBASINS sub-basins (one or multiple polygons), and then let **Python** automatically merge/dissolve them into a single clean boundary and clip/prune HydroRIVERS.

### Part A — Manual Sub-Basin Selection in QGIS
1. Load the regional **HydroBASINS** layer (e.g., `hybas_na_lev06_v1c.shp`) into QGIS in **EPSG:4326**.
2. Use QGIS selection tools (**Select Features by Area**, **Select by Expression**, or manual editing) to select all sub-basins belonging to your target watershed (multiple polygons are fine).
3. Right-click the layer $\rightarrow$ **Export $\rightarrow$ Save Selected Features As...** and save them to `codes/mississippi/data/mississippi_subbasins_qgis.geojson` in **EPSG:4326**.

### Part B — Python Auto-Merge & River Clipping
Run the script below to automatically repair and dissolve your QGIS-exported sub-basins into one boundary polygon, then use that boundary to extract, prune, and validate the HydroRIVERS network:

```python
from pathlib import Path
import geopandas as gpd
from shapely.validation import make_valid

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------
DATA_DIR = Path("codes/mississippi/data")
QGIS_SUBBASINS_PATH = DATA_DIR / "mississippi_subbasins_qgis.geojson"  # Exported from QGIS
HYRIV_PATH = DATA_DIR / "HydroRIVERS_v10_na.shp"

OUT_BOUNDARY = DATA_DIR / "mississippi_boundary_opt2.geojson"
OUT_RIVERS = DATA_DIR / "mississippi_rivers_opt2.geojson"

# Mesh-scale river pruning thresholds
MIN_UPLAND_SKM = 500.0
MIN_STRAHLER_ORDER = 3
TARGET_CRS = "EPSG:4326"


def run_qgis_boundary_then_clip_rivers() -> None:
    # Step 1 & 2: Load QGIS-selected sub-basins, repair, and auto-merge into one polygon
    subbasins = gpd.read_file(QGIS_SUBBASINS_PATH)
    if subbasins.empty:
        raise ValueError(f"No features found in {QGIS_SUBBASINS_PATH}")

    subbasins = subbasins.set_crs(TARGET_CRS) if subbasins.crs is None else subbasins.to_crs(TARGET_CRS)
    subbasins["geometry"] = subbasins["geometry"].apply(make_valid)

    # Auto-merge all selected sub-basins into a single watershed boundary
    subbasins["dissolve_id"] = 1
    boundary = subbasins.dissolve(by="dissolve_id", as_index=False)
    boundary["geometry"] = boundary["geometry"].apply(make_valid)
    assert boundary.is_valid.all(), "Merged boundary contains invalid geometries!"

    # Step 3: Read HydroRIVERS within boundary bbox, prune to mesh scale, and clip
    bbox = tuple(boundary.total_bounds)
    rivers = gpd.read_file(HYRIV_PATH, bbox=bbox)
    rivers = rivers.set_crs(TARGET_CRS) if rivers.crs is None else rivers.to_crs(TARGET_CRS)

    pruned = rivers[
        (rivers["UPLAND_SKM"] >= MIN_UPLAND_SKM)
        & (rivers["ORD_STRA"] >= MIN_STRAHLER_ORDER)
    ].copy()
    clipped = gpd.clip(pruned, boundary)

    # Step 4: Remove null/zero-length geometries, explode MultiLineStrings, and validate
    clipped = clipped[~clipped.geometry.is_empty & clipped.geometry.notnull()].copy()
    clipped = clipped[clipped.geometry.length > 0].copy()
    clipped["geometry"] = clipped["geometry"].apply(make_valid)
    clipped = clipped.explode(index_parts=False).reset_index(drop=True)
    clipped = clipped[clipped.geometry.type == "LineString"].copy()
    assert clipped.is_valid.all(), "River network contains invalid geometries!"

    boundary.to_file(OUT_BOUNDARY, driver="GeoJSON")
    clipped.to_file(OUT_RIVERS, driver="GeoJSON")
    print(
        f"Merged {len(subbasins)} sub-basins -> {OUT_BOUNDARY} | "
        f"clipped rivers ({len(clipped)} reaches) -> {OUT_RIVERS}"
    )


if __name__ == "__main__":
    run_qgis_boundary_then_clip_rivers()
```

---

## Verification Checklist After Running Either Option
- [ ] **Boundary:** Single closed polygon (`is_valid == True`), covering the full target watershed without neighboring catchments.
- [ ] **Rivers:** Strictly within the boundary polygon, main stem and major tributaries connected, zero-length/null geometries removed, single-part `LineString`s.
- [ ] **CRS & Alignment:** Boundary, river network, and DEM all use `EPSG:4326` (or your configured HexWatershed/PyFlowline projection).
