#!/usr/bin/env python3
"""Generate coastline vector and raster masks in data/coastline/ for Qinghaihu MPAS mesh."""

from __future__ import annotations

import argparse
from pathlib import Path

from pyearthmesh.utility.coastline.preprocess import (
    preprocess_coastline_and_land_ocean_mask,
)


def main() -> None:
    repo_root = Path(__file__).resolve().parents[3]
    default_data_dir = repo_root / "data" / "mississippi" / "input"

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output-workspace",
        type=Path,
        default=default_data_dir,
        help="Base data directory (writes under <output-workspace>/coastline/...)",
    )
    parser.add_argument(
        "--ocean-km", type=float, default=100.0, help="Ocean resolution (km)"
    )
    parser.add_argument(
        "--land-km", type=float, default=12.5, help="Land resolution (km)"
    )
    parser.add_argument(
        "--coastline-km", type=float, default=8, help="Coastline resolution (km)"
    )
    parser.add_argument(
        "--naturalearth-resolution",
        default="110m",
        choices=["110m", "50m", "10m"],
        help="Natural Earth coastline resolution",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Recompute even if cached coastline files exist",
    )
    args = parser.parse_args()

    result = preprocess_coastline_and_land_ocean_mask(
        output_workspace=str(args.output_workspace),
        ocean_km=args.ocean_km,
        land_km=args.land_km,
        coastline_km=args.coastline_km,
        naturalearth_resolution=args.naturalearth_resolution,
        reconcile_rivers=False,
        rasterize=True,
        force=args.force,
    )

    print("Coastline preprocessing completed:")
    print(f"  coastline_vector: {result['coastline_vector']}")
    print(f"  coastline_raster: {result['coastline_raster']}")
    print(f"  grid: {result['ncolumn_space']} x {result['nrow_space']}")


if __name__ == "__main__":
    main()
