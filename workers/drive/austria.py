#!/usr/bin/env python3
"""BEV's 1 m LiDAR terrain of Austria (ALS DTM) as `(name, url)` for `lidar.py`."""

BASE = "https://data.bev.gv.at/download/ALS/DTM"
RELEASE = "20250915"

# the 50 km EPSG:3035 cells BEV publishes, by south-west corner; every other cell answers 404
CELLS = (
    (2550000, 4650000),
    *((2600000, e) for e in range(4300000, 4750001, 50000)),
    *((2650000, e) for e in range(4250000, 4800001, 50000)),
    *((2700000, e) for e in range(4250000, 4800001, 50000)),
    *((2750000, e) for e in range(4500000, 4850001, 50000)),
    *((2800000, e) for e in range(4500000, 4800001, 50000)),
    *((2850000, e) for e in range(4600000, 4800001, 50000)),
)
TILES = tuple(f"ALS_DTM_CRS3035RES50000mN{n}E{e}.tif" for n, e in CELLS)


def tile_url(release, name):
    return f"{BASE}/{release}/{name}"


def files(release):
    """Every tile of a release with its download address, in a fixed order."""
    return [(name, tile_url(release, name)) for name in TILES]
