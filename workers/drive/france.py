#!/usr/bin/env python3
"""IGN's LiDAR HD terrain in 50 km EPSG:3035 cells and BD ORTHO photos in 20 km blocks for `raw.py`."""

import http.client
import importlib.util
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor

WFS = "https://data.geopf.fr/wfs/ows"
WMS = "https://data.geopf.fr/wms-r"
# IGN refuses urllib's default client name
UA = "riki-maps-import/1"
INDEX = "IGNF_LIDAR-HD_METADONNEE:metadata"
TERRAIN = "IGNF_LIDAR-HD_MNT_ELEVATION.ELEVATIONGRIDCOVERAGE.LAMB93"
# the 20 cm layer; ORTHOIMAGERY.ORTHOPHOTOS.BDORTHO is 50 cm drawn larger
PHOTOS = "HR.ORTHOIMAGERY.ORTHOPHOTOS"
SRC_EPSG = 2154
PAGE = 5000
# its map service times out for minutes at a time when busy
TRIES = 10
JOBS = 8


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

# the mountains only: the 50 km EPSG:3035 cells the photo blocks below reach into (December 2026)
CELL_ROWS = {
    2000000: [(4200000, 4250000)],
    2050000: [(4200000, 4250000)],
    2100000: [(4200000, 4250000)],
    2150000: [(3600000, 3750000), (4200000, 4250000)],
    2200000: [(3450000, 3700000), (3950000, 3950000)],
    2250000: [(3350000, 3750000), (3950000, 4100000)],
    2300000: [(3350000, 3350000), (3650000, 3800000), (3900000, 4100000)],
    2350000: [(3700000, 4050000)],
    2400000: [(3700000, 4050000)],
    2450000: [(3700000, 4100000)],
    2500000: [(3700000, 4050000)],
    2550000: [(3750000, 3850000), (3950000, 4050000)],
    2600000: [(3950000, 4050000)],
    2650000: [(4000000, 4050000)],
    2700000: [(4050000, 4100000)],
    2750000: [(4050000, 4100000)],
    2800000: [(4100000, 4100000)],
}
GRID_PREFIX = "FR_LIDARHD"
GRID_M = 1
# the native grid: IGN's own 1 m output is off by 0.4 m on steep ground
TERRAIN_M = 0.5
# pixel centres lie on the half metres, so a tile's edge is a quarter metre off its kilometre
SHIFT = 0.25
SQUARE_KM = 2

# the 20 km Lambert-93 blocks with ground over 1000 m, which hold every French avalanche region,
# by their south-west corners in km
BLOCK_ROWS = {
    6060: [(1200, 1200)],
    6080: [(1180, 1220)],
    6100: [(1180, 1220)],
    6120: [(600, 600), (640, 660), (1160, 1200)],
    6140: [(580, 700), (1160, 1220)],
    6160: [(460, 500), (560, 660), (1160, 1220)],
    6180: [(400, 640), (1180, 1220)],
    6200: [(360, 600), (1220, 1220)],
    6220: [(320, 460)],
    6240: [(640, 660), (920, 920)],
    6260: [(640, 680)],
    6280: [(660, 700), (960, 1020)],
    6300: [(880, 900), (940, 1060)],
    6320: [(680, 680), (720, 760), (880, 1060)],
    6340: [(680, 760), (860, 1060)],
    6360: [(700, 780), (860, 1000)],
    6380: [(680, 780), (860, 1000)],
    6400: [(680, 800), (860, 1020)],
    6420: [(660, 820), (860, 1000)],
    6440: [(660, 820), (880, 1000)],
    6460: [(660, 820), (880, 1020)],
    6480: [(660, 820), (900, 1020)],
    6500: [(660, 700), (740, 760), (900, 1000)],
    6520: [(680, 700), (740, 740), (880, 1000)],
    6540: [(740, 760), (880, 1000)],
    6560: [(900, 1000)],
    6580: [(900, 920), (960, 980)],
    6600: [(900, 940)],
    6620: [(920, 960)],
    6640: [(940, 960)],
    6660: [(940, 980)],
    6680: [(960, 980)],
    6740: [(980, 1000)],
    6760: [(980, 1000)],
    6780: [(980, 1000)],
    6800: [(1000, 1000)],
    6820: [(1000, 1000)],
}
BLOCK_KM = 20
IMAGE_RES = 0.2
IMAGE_PREFIX = "BDORTHO_20cm"
_BLOCK = re.compile(rf"^{IMAGE_PREFIX}_E(\d{{4}})_N(\d{{4}})\.tif$")
_TIFF = (b"II*\x00", b"MM\x00*", b"II+\x00", b"MM\x00+")


def cell_names():
    return [grid50.cell_name(GRID_PREFIX, n, e) for n, e in grid50.expand(CELL_ROWS)]


def read(url, good=lambda body: True, opener=urllib.request.urlopen, sleep=time.sleep):
    """A whole answer; a dropped one, or one that isn't `good` (IGN sends errors as XML), is asked again."""
    why = ""
    for attempt in range(1, TRIES + 1):
        try:
            with opener(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=300) as resp:
                body = resp.read()
            if good(body):
                return body
            why = f"unexpected answer {body[:160]!r}"
        except (OSError, http.client.HTTPException) as exc:
            why = str(exc)
        print(f"  {url[:200]}: attempt {attempt} broke off: {why}", flush=True)
        sleep(min(2**attempt, 60))
    raise SystemExit(f"::error::IGN gave no answer in {TRIES} tries ({why}): {url}")


def is_json(body):
    return body[:1] == b"{"


def index_url(box, start):
    """A page of the LiDAR HD tiles touching a Lambert-93 box."""
    return f"{WFS}?" + urllib.parse.urlencode(
        {
            "SERVICE": "WFS",
            "VERSION": "2.0.0",
            "REQUEST": "GetFeature",
            "TYPENAMES": INDEX,
            "OUTPUTFORMAT": "application/json",
            "PROPERTYNAME": "coordonnees_nw,systeme_planimetrique",
            "CQL_FILTER": "BBOX(geom,{},{},{},{},'EPSG:2154')".format(*box),
            "SORTBY": "coordonnees_nw",
            "COUNT": PAGE,
            "STARTINDEX": start,
        }
    )


def tiles(box, fetch=read):
    """`{(east, north)}` in km of the south-west corners of the LiDAR HD tiles touching the box."""
    out, start = set(), 0
    while True:
        page = json.loads(fetch(index_url(box, start), is_json))["features"]
        for tile in (f["properties"] for f in page):
            if tile["systeme_planimetrique"] == "LAMB93":
                e, north = (int(v) for v in tile["coordonnees_nw"].split("-"))
                out.add((e, north - 1))
        if len(page) < PAGE:
            return out
        start += PAGE


def squares(found, side=SQUARE_KM):
    """The `side` km squares holding a tile, by their south-west corners in km."""
    return sorted({(e // side * side, n // side * side) for e, n in found})


def map_url(layer, box, pixels):
    return f"{WMS}?" + urllib.parse.urlencode(
        {
            "SERVICE": "WMS",
            "VERSION": "1.3.0",
            "REQUEST": "GetMap",
            "EXCEPTIONS": "text/xml",
            "LAYERS": layer,
            "STYLES": "",
            "FORMAT": "image/geotiff",
            "CRS": f"EPSG:{SRC_EPSG}",
            "BBOX": ",".join(str(v) for v in box),
            "WIDTH": pixels,
            "HEIGHT": pixels,
        }
    )


def terrain_url(e, n):
    """One square of the terrain on its native grid."""
    x, y, side = e * 1000 - SHIFT, n * 1000 + SHIFT, SQUARE_KM * 1000
    return map_url(TERRAIN, (x, y, x + side, y + side), round(side / TERRAIN_M))


def photo_url(e, n):
    """One square kilometre of the photos."""
    x, y = e * 1000, n * 1000
    return map_url(PHOTOS, (x, y, x + 1000, y + 1000), round(1000 / IMAGE_RES))


def whole(pixels, bands, width):
    """Whether an answer is a GeoTIFF holding every pixel; IGN sends them uncompressed."""
    return lambda body: body[:4] in _TIFF and len(body) >= pixels * pixels * bands * width


def save(body, path):
    with open(path, "wb") as f:
        f.write(body)
    return path


def clear(folder):
    for name in os.listdir(folder):
        os.remove(os.path.join(folder, name))


def build_cell(name, work, net, fetch=read, envelope=grid50.envelope):
    """One 50 km cell: the squares holding LiDAR HD, warped from 0.5 m into a 1 m COG."""
    _prefix, n, e = grid50.parse(name)
    todo = squares(tiles(envelope(n, e, SRC_EPSG), fetch))
    if not todo:
        raise SystemExit(f"::error::Cell {name} has no LiDAR HD tile, though the cell list says it does.")
    net.log(f"{name}: {len(todo)} squares of {SQUARE_KM} km")
    src = os.path.join(work, "squares")
    os.makedirs(src, exist_ok=True)
    good = whole(round(SQUARE_KM * 1000 / TERRAIN_M), 1, 4)

    def get(square):
        raw = save(fetch(terrain_url(*square), good), os.path.join(src, "{}_{}.raw.tif".format(*square)))
        tif = raw.replace(".raw.tif", ".tif")
        net.run(["gdal_translate", "-q", "-co", "COMPRESS=DEFLATE", "-co", "PREDICTOR=3", "-co", "TILED=YES", raw, tif])
        os.remove(raw)
        return tif

    with ThreadPoolExecutor(JOBS) as pool:
        parts = list(pool.map(get, todo))
    # thousands of paths don't fit a command line everywhere, so the warp reads one mosaic
    listed, vrt = os.path.join(src, "squares.txt"), os.path.join(src, "squares.vrt")
    save("".join(p + "\n" for p in parts).encode(), listed)
    net.run(["gdalbuildvrt", "-q", "-input_file_list", listed, vrt])
    dest = net.warp_cell([vrt], os.path.join(work, name), n, e, GRID_M, None)
    clear(src)
    return dest


def block_name(e, n):
    return f"{IMAGE_PREFIX}_E{e:04d}_N{n:04d}.tif"


def block_files():
    """Every block of the photos as `(name, "")`, south to north, for `raw.py` to build."""
    return [
        (block_name(e, n), "")
        for n in sorted(BLOCK_ROWS)
        for first, last in BLOCK_ROWS[n]
        for e in range(first, last + 1, BLOCK_KM)
    ]


def blank(body):
    """Whether a photo is white all over: beyond the border and the coast IGN paints white."""
    # the first and last kilobyte hold the file's header and tags
    return not body[1024:-1024].strip(b"\xff")


def build_block(name, work, net, fetch=read):
    """One 20 km block at 20 cm, masked where IGN has no photo, as a JPEG cloud-optimized GeoTIFF."""
    hit = _BLOCK.match(name)
    if not hit:
        raise SystemExit(f"::error::{name} is no BD ORTHO block.")
    e0, n0 = int(hit[1]), int(hit[2])
    src = os.path.join(work, "photos")
    os.makedirs(src, exist_ok=True)
    good = whole(round(1000 / IMAGE_RES), 3, 1)

    def get(square):
        body = fetch(photo_url(*square), good)
        if blank(body):
            return None
        raw = save(body, os.path.join(src, "{}_{}.raw.tif".format(*square)))
        bare, tif = raw.replace(".raw.tif", ".vrt"), raw.replace(".raw.tif", ".tif")
        # IGN marks white as nodata, which would pass to the mask's own 255
        net.run(["gdal_translate", "-q", "-of", "VRT", "-a_nodata", "none", raw, bare])
        # only white reaching in from the edge is masked, so a glacier's white stays
        net.run(
            [
                "nearblack", "-q", "-white", "-near", "0", "-nb", "0", "-setalpha", "-of", "GTiff", "-co", "TILED=YES",
                "-co", "COMPRESS=WEBP", "-co", "WEBP_LEVEL=95", "-o", tif, bare,
            ]
        )  # fmt: skip
        os.remove(raw)
        os.remove(bare)
        return tif

    todo = [(e0 + i, n0 + j) for j in range(BLOCK_KM) for i in range(BLOCK_KM)]
    with ThreadPoolExecutor(JOBS) as pool:
        parts = [p for p in pool.map(get, todo) if p]
    if not parts:
        raise SystemExit(f"::error::Block {name} has no photo, though the block list says it does.")
    net.log(f"{name}: {len(parts)} of {len(todo)} km² have photos")
    listed, vrt = os.path.join(src, "photos.txt"), os.path.join(src, "photos.vrt")
    save("".join(p + "\n" for p in parts).encode(), listed)
    net.run(["gdalbuildvrt", "-q", "-input_file_list", listed, vrt])
    dest = os.path.join(work, name)
    net.run(
        [
            "gdal_translate", "-q", "-of", "COG", "-co", "COMPRESS=JPEG", "-co", "QUALITY=85", "-co", "BIGTIFF=YES",
            "-co", "NUM_THREADS=ALL_CPUS", vrt, dest,
        ]
    )  # fmt: skip
    clear(src)
    return dest
