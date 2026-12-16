#!/usr/bin/env python3
"""BEV's 1 m LiDAR terrain of Austria (ALS DTM) and its 20 cm aerial photos (DOP) as `(name, url)` for `raw.py`."""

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


ORTHO_BASE = "https://data.bev.gv.at/download/DOP"
# the newest flight of each of BEV's 32 DOP blocks, per its coverage table of 15.04.2025
ORTHO_RELEASES = {
    "20221027": "2021160 2021250 2021360",
    "20221231": "2022150 2022160 2022250 2022260 2022350 2022360 2022370 2022450 2022460 2022470 2022650",
    "20240625": "2023150 2023160 2023250 2023260 2023270 2023350 2023360 2023370 2023450 2023460 2023470",
    "20250415": "2024150 2024250 2024260 2024350 2024450 2024460 2024470",
}
ORTHO = tuple((release, op) for release, ops in ORTHO_RELEASES.items() for op in ops.split())


def ortho_files():
    """Every block's RGB mosaic, a tiled GeoTIFF of up to 27 GB, with its download address."""
    return [(f"{op}_Mosaik_RGB.tif", f"{ORTHO_BASE}/{release}/{op}_Mosaik_RGB.tif") for release, op in ORTHO]
