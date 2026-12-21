"""Example: Convert a river network vector file into a raster mask."""

from pathlib import Path

from pyearth.toolbox.conversion.convert_vector_to_global_raster import (
    convert_vector_to_global_raster,
)
from pyearthriver.formats.export_flowline import export_flowline_to_vector
from pyflowline.formats.convert_flowline_to_vector import convert_flowline_to_vector

PROJECT_ROOT = Path(__file__).resolve().parents[3]
DATA_DIR = PROJECT_ROOT / "data" / "river"
OUTPUT_DIR = PROJECT_ROOT / "data" / "output" / "river"

watershed_boundary_km = 5
sFilename_raw = "/Users/changliao/workspace/python/liao_hexwatershed_enforced_watershed_boundary/data/mississippi/input/watershed_boundary.geojson"


def main() -> None:

    if not Path(sFilename_raw).exists():
        print(f"Input watershed boundary not found: {sFilename_raw}")
        return

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    sFilename_tif_out = OUTPUT_DIR / "watershed_boundary_mask.tif"

    dResolution_x_in = 30.0 / 3600.0 * watershed_boundary_km
    dResolution_y_in = dResolution_x_in
    convert_vector_to_global_raster(
        str(sFilename_raw),
        str(sFilename_tif_out),
        dResolution_x_in,
        dResolution_y_in,
    )
    print(f"Finished creating watershed boundary raster: {sFilename_tif_out}")


if __name__ == "__main__":
    main()
