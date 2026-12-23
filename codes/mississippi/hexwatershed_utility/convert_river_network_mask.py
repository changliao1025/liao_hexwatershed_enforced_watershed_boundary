"""Example: Convert a river network vector file into a raster mask."""

from pathlib import Path

from pyearth.toolbox.conversion.convert_vector_to_global_raster import (
    convert_vector_to_global_raster,
)

PROJECT_ROOT = Path(__file__).resolve().parents[3]
DATA_DIR = PROJECT_ROOT / "data" / "river"
OUTPUT_DIR = PROJECT_ROOT / "data" / "mississippi" / "input" / "river"

sFilename_raw = "/Users/changliao/workspace/python/liao_hexwatershed_enforced_watershed_boundary/data/mississippi/input/river/mississippi_rivers_opt1_simplified.geojson"
river_network_km = 5


def main() -> None:
    if not Path(sFilename_raw).exists():
        print(f"Input river network not found: {sFilename_raw}")
        return

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    sFilename_tif_out = OUTPUT_DIR / "river_network_mask.tif"

    dResolution_x_in = 30.0 / 3600.0 * river_network_km
    print(f"Resolution: {dResolution_x_in}")
    # dResolution_x_in = 1 / 8.0 * river_network_km
    print(f"Resolution: {dResolution_x_in}")
    dResolution_y_in = dResolution_x_in
    convert_vector_to_global_raster(
        str(sFilename_raw),
        str(sFilename_tif_out),
        dResolution_x_in,
        dResolution_y_in,
    )
    print(f"Finished creating river network raster: {sFilename_tif_out}")


if __name__ == "__main__":
    main()
