from pyearthmesh.utility.mpas_tools.check_mpas_mesh_quality import (
    check_mpas_mesh_quality,
)

sFilename_mpas_mesh = "/data2/share/liaochang/04model/pyhexwatershed/mississippi/pyhexwatershed20261224001/jigsaw/out/base_mesh.nc"

check_mpas_mesh_quality(sFilename_mpas_mesh)
