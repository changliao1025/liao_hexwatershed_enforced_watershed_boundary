#!/usr/bin/env python3
"""Mississippi River Basin MPAS mesh PyHexWatershed simulation workflow.

This example demonstrates loading the YAML configuration using load_configuration
and running any of the three Mississippi MPAS cases:
  1. Elevation-based priority-flood (without stream burning or enforced boundary)
  2. Hybrid stream burning and priority-flood (without enforced boundary)
  3. Stream burning seeded priority-flood (with enforced watershed boundary)
"""

import argparse
import logging
import sys
from pathlib import Path

from pyhexwatershed.config import load_configuration

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger(__name__)

CASE_DESCRIPTIONS = {
    1: "Elevation based priority-flood",
    2: "Hybrid stream burning and priority-flood",
    3: "Stream burning seeded priority-flood",
}

AEXTENT_JEFFSON = [-85.6, -78.7, 34.8, 38.9]


def run_simulation(case) -> None:
    """Execute the full PyHexWatershed simulation pipeline."""
    logger.info("Running PyFlowline river simplification & mesh intersection...")
    aCell_origin = case.run_pyflowline()

    if getattr(case, "iFlag_use_mesh_dem", 0) != 1:
        logger.info("Sampling and assigning elevation to mesh cells...")
        case.assign_elevation_to_cells()
        case.update_outlet(aCell_origin)

    logger.info("Exporting PyFlowline results and configuration for HexWatershed...")
    case.pPyFlowline.export()
    case.export_config()

    logger.info("Running HexWatershed flow direction model...")
    case.run_hexwatershed()

    logger.info("Analyzing and exporting watershed products...")
    case.analyze()
    case.export()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--case",
        type=int,
        choices=[1, 2, 3],
        default=3,
        help="Mississippi MPAS experiment case (1, 2, or 3; default: 3)",
    )
    parser.add_argument(
        "--config",
        "-c",
        default=None,
        help="Path to workflow YAML configuration file (overrides --case config selection)",
    )
    parser.add_argument(
        "--simulate",
        action="store_true",
        help="Run full simulation pipeline",
    )
    parser.add_argument(
        "--create-job",
        action="store_true",
        help="Generate HPC SLURM submission script instead of running locally",
    )
    parser.add_argument(
        "--slurm",
        default="slurm",
        help="SLURM partition name when --create-job is set (default: slurm)",
    )
    parser.add_argument(
        "--visualize",
        action="store_true",
        help="Generate flow direction visualization map",
    )
    parser.add_argument(
        "--workspace-output",
        default=None,
        help="Override output workspace directory",
    )
    parser.add_argument(
        "--case-index",
        type=int,
        default=None,
        help="Override simulation case index",
    )
    parser.add_argument(
        "--date",
        default=None,
        help="Override simulation date (YYYYMMDD)",
    )
    args = parser.parse_args()

    repo_root = Path(__file__).resolve().parents[2]
    input_dir = repo_root / "data" / "mississippi" / "input"

    if args.config:
        sFilename_workflow = Path(args.config).expanduser().resolve()
    else:
        sFilename_workflow = (
            input_dir / f"pyhexwatershed_mississippi_mpas_{args.case:02d}.yaml"
        )

    logger.info("Loading configuration from: %s", sFilename_workflow)

    overrides: dict[str, object] = {}
    if args.workspace_output is not None:
        overrides["workspace_output"] = args.workspace_output
    if args.case_index is not None:
        overrides["case_index"] = args.case_index
    if args.date is not None:
        overrides["date"] = args.date

    case = load_configuration(sFilename_workflow, **overrides)
    if case is None:
        logger.error("Failed to load configuration from: %s", sFilename_workflow)
        sys.exit(1)

    logger.info("   * Region: %s", case.sRegion)
    logger.info("   * Mesh type: %s (code %d)", case.sMesh_type, case.iMesh_type)
    logger.info("   * Case ID: %s", case.sCase)
    logger.info("   * Output workspace: %s", case.sWorkspace_output)

    case.setup()

    if args.create_job:
        case._pyhexwatershed_create_hpc_job(sSlurm_in=args.slurm, hours_in=10)
        logger.info("Created HPC job in: %s", case.sWorkspace_output)
    elif args.simulate:
        run_simulation(case)

    if args.visualize:
        iCase = int(case.iCase_index)
        aLegend = [
            f"Case {iCase}",
            CASE_DESCRIPTIONS.get(iCase, CASE_DESCRIPTIONS[3]),
        ]
        sFilename = str(
            Path(case.sWorkspace_output_hexwatershed)
            / "flow_direction_w_mesh_zoom_jeffson.png"
        )
        logger.info("Generating flow direction visualization: %s", sFilename)
        case.plot(
            sFilename_output_in=sFilename,
            iFlag_title_in=1,
            iFlag_esri_hydro_image_in=1,
            iFlag_filter_in=1,
            iFlag_arrow_in=0,
            sVariable_in="flow_direction_with_observation",
            aExtent_in=AEXTENT_JEFFSON,
            sFilename_boundary_in=case.sFilename_mesh_boundary,
            aLegend_in=aLegend,
        )

    logger.info("Finished successfully.")


if __name__ == "__main__":
    main()
