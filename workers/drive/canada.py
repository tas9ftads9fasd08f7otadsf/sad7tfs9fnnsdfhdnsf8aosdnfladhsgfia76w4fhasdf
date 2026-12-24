#!/usr/bin/env python3
"""NRCan's 1 m LiDAR terrain (HRDEM mosaic) of Canada's avalanche regions in 50 km cells for `raw.py`."""

import importlib.util
import os
import sys

# one DTM COG per 500 km square of EPSG:3979, named `<column>_<row>`; read over HTTP Range
MOSAIC = "https://canelevation-dem.s3.ca-central-1.amazonaws.com/hrdem-mosaic-1m/{}-mosaic-1m-dtm.tif"
GRID_EPSG = 3979
# the corner of mosaic 0_0; a 50 km cell lies wholly in one 500 km mosaic
WEST, SOUTH, MOSAIC_M = -3_000_000, -1_500_000, 500_000


def _load(name, path):
    """workers/*.py can't be imported normally because of the dash in some names."""
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, os.path.join(os.path.dirname(os.path.abspath(__file__)), path))
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


grid50 = _load("drive_grid50", "grid50.py")

# the 50 km cells of EPSG:3979 where an Avalanche Canada region has HRDEM LiDAR; that is
# 13 % of the regions' 373 000 km², the rest not flown yet (December 2026)
CELL_ROWS = {
    200000: [(-1500000, -1400000)],
    250000: [(-1600000, -1400000)],
    300000: [(-1750000, -1700000), (-1600000, -1400000)],
    350000: [(-1900000, -1850000), (-1750000, -1700000), (-1600000, -1400000)],
    400000: [(-1950000, -1700000), (-1550000, -1500000), (-1400000, -1400000), (2050000, 2050000)],
    450000: [
        (-2150000, -2100000),
        (-2000000, -1850000),
        (-1700000, -1700000),
        (-1600000, -1500000),
        (-1400000, -1400000),
        (2000000, 2050000),
    ],
    500000: [(-2200000, -1850000), (-1700000, -1700000), (-1600000, -1500000), (2000000, 2050000)],
    550000: [(-2200000, -1850000), (-1700000, -1650000)],
    600000: [(-2200000, -2200000), (-2100000, -1900000), (-1650000, -1650000)],
    650000: [
        (-2200000, -2100000),
        (-2000000, -2000000),
        (-1750000, -1650000),
        (-1550000, -1500000),
        (2500000, 2500000),
    ],
    700000: [(-2200000, -2150000), (-1750000, -1750000), (-1600000, -1500000), (2500000, 2550000)],
    750000: [(-1650000, -1600000), (2500000, 2550000)],
    800000: [(-1650000, -1650000), (2500000, 2550000)],
    850000: [(-1700000, -1650000), (2500000, 2500000)],
    900000: [(-1750000, -1700000)],
    950000: [(-1750000, -1700000)],
    1000000: [(-1750000, -1750000)],
    1050000: [(-2100000, -1950000)],
    1100000: [(-2100000, -1900000)],
    1150000: [(-2100000, -1900000)],
    1200000: [(-2000000, -1900000)],
    1250000: [(-2000000, -2000000)],
    1300000: [(-2050000, -2050000)],
    1850000: [(-2050000, -2050000)],
}
GRID_PREFIX = "CA_HRDEM"
GRID_M = 1


def cell_names():
    return [grid50.cell_name(GRID_PREFIX, n, e, GRID_EPSG) for n, e in grid50.expand(CELL_ROWS)]


def mosaic_of(n, e):
    """The mosaic `<column>_<row>` the 50 km cell with this south-west corner lies in."""
    return f"{(e - WEST) // MOSAIC_M}_{(n - SOUTH) // MOSAIC_M}"


def build_cell(name, work, net):
    """One 50 km cell cut from its mosaic at 1 m, already on the cell's grid in EPSG:3979."""
    _prefix, n, e = grid50.parse(name)
    if grid50.crs_of(name) != GRID_EPSG:
        raise SystemExit(f"::error::{name} is no EPSG:{GRID_EPSG} cell.")
    url = MOSAIC.format(mosaic_of(n, e))
    net.log(f"{name}: from {url}")
    # a COG of ~150 GB is read only where the cell lies, without listing its bucket
    os.environ.setdefault("GDAL_DISABLE_READDIR_ON_OPEN", "EMPTY_DIR")
    return net.warp_cell([f"/vsicurl/{url}"], os.path.join(work, name), n, e, GRID_M, GRID_EPSG, GRID_EPSG)
