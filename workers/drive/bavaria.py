#!/usr/bin/env python3
"""Bavaria's 1 m terrain (LDBV DGM1) in 50 km EPSG:3035 cells, and its 20 cm photos (DOP20) in 10 km blocks, for `raw.py`."""

import hashlib
import http.client
import importlib.util
import os
import re
import sys
import time
import urllib.request
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor

# the whole state's tiles with size and sha256; a district's list sits beside it as `<code>.meta4`
METALINK = "https://geodaten.bayern.de/odd/a/dgm/dgm1/meta/metalink/09.meta4"
_NS = {"m": "urn:ietf:params:xml:ns:metalink"}
SRC_EPSG = 25832
TILE_M = 1000
# a shorter list is a broken one: 71 979 tiles in December 2026
MIN_TILES = 65_000
TRIES = 6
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

# the 50 km EPSG:3035 cells the ten Bavarian avalanche regions (DE-BY) touch (December 2026)
CELL_ROWS = {
    2650000: [(4300000, 4400000)],
    2700000: [(4300000, 4550000)],
}
GRID_PREFIX = "DE_DGM1"
GRID_M = 1


def cell_names():
    return [grid50.cell_name(GRID_PREFIX, n, e) for n, e in grid50.expand(CELL_ROWS)]


def read(url, opener=urllib.request.urlopen, sleep=time.sleep):
    for attempt in range(1, TRIES + 1):
        try:
            with opener(url, timeout=300) as resp:
                return resp.read().decode("utf-8")
        except (OSError, http.client.HTTPException) as exc:
            print(f"  {url}: attempt {attempt} broke off: {exc}", flush=True)
            sleep(min(2**attempt, 60))
    raise SystemExit(f"::error::geodaten.bayern.de gave no answer in {TRIES} tries: {url}")


def tiles(text):
    """`[{name, url, size, sha256, box}]` of the metalink; the name is the lower-left corner in km."""
    out = []
    for f in ET.fromstring(text).iterfind("m:file", _NS):
        name = f.get("name", "")
        east, _, north = name[: -len(".tif")].partition("_")
        url = f.findtext("m:url", "", _NS)
        if not (east.isdigit() and north.isdigit() and url):
            continue
        x, y = int(east) * TILE_M, int(north) * TILE_M
        out.append(
            {
                "name": name,
                "url": url,
                "size": int(f.findtext("m:size", "0", _NS)),
                "sha256": f.findtext("m:hash[@type='sha-256']", "", _NS),
                "box": (x, y, x + TILE_M, y + TILE_M),
            }
        )
    if len(out) < MIN_TILES:
        raise SystemExit(f"::error::Bavaria's metalink lists {len(out)} DGM1 tiles, at least {MIN_TILES} expected.")
    return out


def sha256_of(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def build_cell(name, work, net, fetch=read, envelope=grid50.envelope):
    """One 50 km cell: the 1 km tiles touching it, each checked by sha256, warped into a 1 m COG."""
    _prefix, n, e = grid50.parse(name)
    box = envelope(n, e, SRC_EPSG)
    todo = sorted((t for t in tiles(fetch(METALINK)) if grid50.intersects(t["box"], box)), key=lambda t: t["name"])
    if not todo:
        raise SystemExit(f"::error::Cell {name} has no DGM1 tile, though the cell list says it does.")
    net.log(f"{name}: {len(todo)} tiles of 1 km, {sum(t['size'] for t in todo) / 1e9:.1f} GB")
    src = os.path.join(work, "dgm1")
    os.makedirs(src, exist_ok=True)

    def get(tile):
        path = os.path.join(src, tile["name"])
        net.fetch(tile["url"], path, tile["size"])
        # the size alone would pass a tile the server swapped mid-download
        if tile["sha256"] and sha256_of(path) != tile["sha256"]:
            os.remove(path)
            raise RuntimeError(f"{tile['name']}: its sha256 is not the metalink's")
        return path

    with ThreadPoolExecutor(JOBS) as pool:
        parts = list(pool.map(get, todo))
    listing = os.path.join(work, "dgm1.txt")
    with open(listing, "w", encoding="utf-8") as f:
        f.write("".join(p + "\n" for p in parts))
    # thousands of tiles go in as one VRT, so gdalwarp's command line stays short
    vrt = os.path.join(work, "dgm1.vrt")
    net.run(["gdalbuildvrt", "-q", "-input_file_list", listing, vrt])
    dest = net.warp_cell([vrt], os.path.join(work, name), n, e, GRID_M, SRC_EPSG)
    for path in [*parts, listing, vrt]:
        os.remove(path)
    return dest


# the districts whose photo lists hold the Alps: Oberbayern and Schwaben
DOP_METALINKS = tuple(f"https://geodaten.bayern.de/odd/a/dop20/meta/metalink/{d}.meta4" for d in ("091", "097"))
# the two lists held 28 783 tiles in January 2027
MIN_DOP_TILES = 25_000
DOP_PREFIX = "DE_DOP20"
# 1 km tiles of ~70 MB: a 10 km block is ~7 GB of them, a 20 km one would not fit a runner
DOP_BLOCK_KM = 10
_DOP_TILE = re.compile(r"^32(\d{3})_(\d{4})\.tif$")
_DOP_BLOCK = re.compile(rf"^{DOP_PREFIX}_E(\d{{3}})_N(\d{{4}})\.tif$")
# the 10 km EPSG:25832 blocks (south-west corner in km) within 1 km of a DE-BY region (January 2027)
DOP_BLOCK_ROWS = {
    5230: [580, 590, 600],
    5240: [580, 590, 600, 640, 650],
    5250: [570, 580, 590, 600, 610, 630, 640, 650, 660, 670, 680],
    5260: [570, 580, 590, 600, 610, 620, 630, 640, 650, 660, 670, 680, 690, 780, 790, 800],
    5270: [580, 590, 600, 610, 620, 630, 640, 650, 660, 670, 680, 690, 700, 710, 720, 730, 740, 760, 780, 790, 800],
    5280: [630, 640, 650, 660, 670, 680, 690, 700, 710, 720, 730, 740, 750, 760, 770, 780, 790, 800],
    5290: [680, 690, 700, 710, 720, 730, 740, 750, 760, 770, 780, 790, 800],
    5300: [740, 750, 760, 770, 780, 790],
}


def dop_block_name(e_km, n_km):
    return f"{DOP_PREFIX}_E{e_km}_N{n_km}.tif"


def dop_block_files():
    """Every photo block, as `(name, "")` sorted, for `raw.py` to build."""
    return sorted((dop_block_name(e, n), "") for n, es in DOP_BLOCK_ROWS.items() for e in es)


def dop_block_box(name):
    """A block's `(west, south, east, north)` in EPSG:25832 metres."""
    m = _DOP_BLOCK.match(name)
    if not m:
        raise SystemExit(f"::error::{name} is no Bavarian photo block.")
    e, n = (int(v) * 1000 for v in m.groups())
    return (e, n, e + DOP_BLOCK_KM * 1000, n + DOP_BLOCK_KM * 1000)


def dop_tiles(texts):
    """`[{name, url, size, sha256, box}]` of the photo lists; `32700_5327` is zone 32, km 700 east, 5327 north."""
    out = {}
    for text in texts:
        for f in ET.fromstring(text).iterfind("m:file", _NS):
            name = f.get("name", "")
            m = _DOP_TILE.match(name)
            url = f.findtext("m:url", "", _NS)
            if not (m and url):
                continue
            x, y = (int(v) * TILE_M for v in m.groups())
            out[name] = {
                "name": name,
                "url": url,
                "size": int(f.findtext("m:size", "0", _NS)),
                "sha256": f.findtext("m:hash[@type='sha-256']", "", _NS),
                "box": (x, y, x + TILE_M, y + TILE_M),
            }
    if len(out) < MIN_DOP_TILES:
        raise SystemExit(
            f"::error::Bavaria's photo lists hold {len(out)} DOP20 tiles, at least {MIN_DOP_TILES} expected."
        )
    return sorted(out.values(), key=lambda t: t["name"])


def inside(tile, box):
    x0, y0, x1, y1 = tile
    return x0 >= box[0] and y0 >= box[1] and x1 <= box[2] and y1 <= box[3]


def build_dop_block(name, work, net, fetch=read):
    """One 10 km block of 20 cm photos, each tile checked by sha256, masked where none lies, as a JPEG COG."""
    box = dop_block_box(name)
    todo = [t for t in dop_tiles([fetch(u) for u in DOP_METALINKS]) if inside(t["box"], box)]
    if not todo:
        raise SystemExit(f"::error::Block {name} has no DOP20 tile, though the block list says it does.")
    net.log(f"{name}: {len(todo)} tiles of 1 km, {sum(t['size'] for t in todo) / 1e9:.1f} GB")
    sub = os.path.join(work, name[: -len(".tif")])
    os.makedirs(sub, exist_ok=True)

    def get(tile):
        path = os.path.join(sub, tile["name"])
        net.fetch(tile["url"], path, tile["size"])
        if tile["sha256"] and sha256_of(path) != tile["sha256"]:
            os.remove(path)
            raise RuntimeError(f"{tile['name']}: its sha256 is not the metalink's")
        return path

    with ThreadPoolExecutor(JOBS) as pool:
        parts = list(pool.map(get, todo))
    inputs, vrt, dest = (os.path.join(work, name + ext) for ext in (".txt", ".vrt", ""))
    with open(inputs, "w", encoding="utf-8") as f:
        f.write("".join(p + "\n" for p in parts))
    # the border with Tyrol leaves tiles out, which the mask keeps transparent
    net.run(["gdalbuildvrt", "-q", "-addalpha", "-a_srs", f"EPSG:{SRC_EPSG}", "-input_file_list", inputs, vrt])
    net.run(
        [
            "gdal_translate", "-q", "-of", "COG", "-co", "COMPRESS=JPEG", "-co", "QUALITY=85",
            "-co", "BIGTIFF=YES", "-co", "NUM_THREADS=ALL_CPUS", vrt, dest,
        ]
    )  # fmt: skip
    for path in [inputs, vrt, *parts]:
        os.remove(path)
    os.rmdir(sub)
    return dest
