#!/usr/bin/env python3
"""Mississippi MPAS mesh PyFlowline simulation workflow.

Loads the YAML configuration via ``pyflowline.config.load_configuration`` and runs
setup, river network simplification, mesh generation, topological reconstruction,
and export.
"""

import argparse
import logging
import sys
from pathlib import Path

from pyflowline.config import load_configuration

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger(__name__)
_SEPARATOR = "#" + "-" * 60


def _log_step(title: str) -> None:
    logger.info("\n%s\n# %s\n%s", _SEPARATOR, title, _SEPARATOR)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--config",
        "-c",
        default=None,
        help="Path to workflow YAML configuration file (default: pyflowline_mississippi_mpas.yaml)",
    )
    parser.add_argument(
        "--simulate",
        action="store_true",
        help="Run simulation pipeline (simplification, mesh generation, topological reconstruction)",
    )
    parser.add_argument(
        "--visualize",
        action="store_true",
        help="Generate flowline visualization map",
    )
    args = parser.parse_args()

    # ── Step 1: Resolve configuration path ────────────────────────────────────
    if args.config:
        sFilename_workflow = Path(args.config).expanduser().resolve()
    else:
        sFilename_workflow = Path(__file__).with_name(
            "pyflowline_mississippi_mpas.yaml"
        )

    _log_step(f"Step 1: Loading configuration from: {sFilename_workflow}")
    case = load_configuration(sFilename_workflow)
    if case is None:
        logger.error("Failed to load configuration from: %s", sFilename_workflow)
        sys.exit(1)

    logger.info("   * Region: %s", case.sRegion)
    logger.info("   * Mesh type: %s", case.sMesh_type)
    logger.info("   * Case ID: %s", case.sCase)
    logger.info("   * Output workspace: %s", case.sWorkspace_output)
    sFilename_mpas_mesh_netcdf = case.pMesh_case.config.get(
        "sFilename_mpas_mesh_netcdf"
    )
    if sFilename_mpas_mesh_netcdf:
        logger.info("   * MPAS mesh NetCDF: %s", sFilename_mpas_mesh_netcdf)
    sFilename_mesh_boundary = case.pMesh_case.config.get("sFilename_mesh_boundary")
    if sFilename_mesh_boundary:
        logger.info("   * Mesh boundary: %s", sFilename_mesh_boundary)

    # ── Step 2: Model setup ───────────────────────────────────────────────────
    _log_step("Step 2: Setting up PyFlowline model...")
    case.setup()

    # ── Step 3: Visualization ─────────────────────────────────────────────────
    if args.visualize or getattr(case, "iFlag_visualization", 0) == 1:
        _log_step("Step 3: Generating initial filtered flowline visualization...")
        case.plot(
            sVariable_in="flowline_filter", sFilename_output_in="filter_flowline.png"
        )

    # ── Step 4: Simulation Execution ──────────────────────────────────────────
    if args.simulate or getattr(case, "iFlag_simulation", 0) == 1:
        _log_step("Step 4: Running flowline simplification...")
        case.flowline_simplification()

        _log_step("Step 5: Generating mesh...")
        aCell = case.mesh_generation()

        _log_step("Step 6: Reconstructing topological relationships...")
        case.reconstruct_topological_relationship(aCell)

        _log_step("Step 7: Exporting simulation results...")
        case.export()

    _log_step("Done.")


if __name__ == "__main__":
    main()
