from hexwatershed_utility.preprocess.feature.river.simplify_river_network import (
    simplify_river_network,
)

sFilename_flowline_hydroshed_in = "/Users/changliao/workspace/python/liao_hexwatershed_enforced_watershed_boundary/codes/mississippi/data/mississippi_rivers_opt1.geojson"
sFilename_flowline_hydroshed_out = "/Users/changliao/workspace/python/liao_hexwatershed_enforced_watershed_boundary/codes/mississippi/data/mississippi_rivers_opt1_simplified.geojson"
dDistance_tolerance_in = 10000.0
dDrainage_area_threshold_in = 1.0e4 * 1.0e6  # units ?
iFlag_endorheic_in = 0
iFlag_pyflowline_configuration_in = 1
nOutlet_largest = 1

simplify_river_network(
    sFilename_flowline_hydroshed_in,
    sFilename_flowline_hydroshed_out,
    dDistance_tolerance_in,
    dDrainage_area_threshold_in,
    iFlag_endorheic_in,
    iFlag_pyflowline_configuration_in,
    nOutlet_largest,
)
