#!/usr/bin/env python3
"""Download and export a base Natural Earth land-ocean mask for offline HPC runs.

Run this script on a machine with internet access, then copy the generated file
to the HPC and reference it via ``paths.naturalearth_land`` in your
``pyearthmesh`` YAML configuration. ``pyearthmesh`` will handle all remaining
mesh-resolution coastline preprocessing, river reconciliation, and rasterization
offline.
"""

from __future__ import annotations

import argparse
from pathlib import Path

from pyearth.toolbox.data.ocean.define_land_ocean_mask import (
    create_land_ocean_vector_mask_naturalearth,
)


def main() -> None:
    repo_root = Path(__file__).resolve().parents[3]
    default_output = (
        repo_root
        / "data"
        / "mississippi"
        / "input"
        / "coastline"
        / "land_ocean_mask_naturalearth.parquet"
    )

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "-o",
        "--output",
        type=Path,
        default=default_output,
        help="Output vector path (.parquet or .geojson)",
    )
    parser.add_argument(
        "-r",
        "--resolution",
        default="110m",
        choices=["110m", "50m", "10m"],
        help="Natural Earth coastline resolution (default: 110m)",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Overwrite output file if it already exists",
    )
    args = parser.parse_args()

    output_path = args.output.resolve()
    if output_path.exists() and not args.force:
        print(f"Natural Earth land mask already exists: {output_path}")
        print("Use --force to regenerate.")
        return

    output_path.parent.mkdir(parents=True, exist_ok=True)
    create_land_ocean_vector_mask_naturalearth(
        str(output_path),
        sResolution_coastal=args.resolution,
    )
    print(f"Saved Natural Earth ({args.resolution}) land mask -> {output_path}")


if __name__ == "__main__":
    main()
