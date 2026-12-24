#!/usr/bin/env python3
"""LINZ's national 1 m LiDAR terrain of New Zealand's mountains, sheet by sheet, for `raw.py`."""

BASE = "https://nz-elevation.s3.ap-southeast-2.amazonaws.com/new-zealand/new-zealand/dem_1m/2193/"
PREFIX = "NZ_DEM1_"
SRC_EPSG = 2193

# the Topo50 sheets (LERC COGs in NZTM) whose extent meets an avalanche region of the Mountain
# Safety Council, NZ-MSC-01 to -15; 66 of LINZ's 424, ~71 GB (December 2026)
SHEETS = (
    "BH28 BH29 BH34 BH35 BJ28 BJ29 BJ33 BJ34 BJ35 BR24 BR25 BS23 BS24 BS25 BT23 BT24 BU20 BU21 "
    "BV20 BV21 BW16 BW17 BW20 BW21 BW22 BX14 BX15 BX16 BX17 BX18 BX20 BX21 BY13 BY14 BY15 BY16 "
    "BY17 BY18 BZ11 BZ12 BZ13 BZ14 BZ15 BZ17 CA10 CA11 CA12 CA14 CA15 CB08 CB09 CB11 CB12 CB13 "
    "CC07 CC08 CC09 CC10 CC11 CC12 CC13 CD06 CD07 CD08 CD11 CD12"
).split()


def files():
    """`(name on Drive, url)` of every sheet; the name carries the prefix the builds read by."""
    return [(f"{PREFIX}{sheet}.tif", f"{BASE}{sheet}.tiff") for sheet in SHEETS]
