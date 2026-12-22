#!/usr/bin/env python3
"""swisstopo's terrain (swissALTI3D), as files and as 1 m cells, and its photos at 20 cm for `raw.py`."""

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

STAC = "https://data.geo.admin.ch/api/stac/v1/collections"
# (collection, the asset of the best grid, tiles a whole listing has at least)
ALTI = ("ch.swisstopo.swissalti3d", "_0.5_2056_5728.tif", 40_000)
IMAGE = ("ch.swisstopo.swissimage-dop10", "_0.1_2056.tif", 40_000)
# switzerland and liechtenstein with a margin, cut into strips listed at once
BOX = (5.9, 45.8, 10.5, 47.9)
STRIPS = 24
JOBS = 8
TRIES = 6
_ID = re.compile(r"_(\d{4})_(\d{4}-\d{4})$")
_TILE = re.compile(r"_\d{4}_(\d{4})-(\d{4})_")
# the photos go to Drive as 20 km mosaics at 20 cm, as Austria's, read from each tile's overview
BLOCK_KM = 20
IMAGE_RES = 0.2
IMAGE_PREFIX = "SWISSIMAGE_20cm"
_BLOCK = re.compile(rf"^{IMAGE_PREFIX}_E(\d{{4}})_N(\d{{4}})\.tif$")
# the 50 km EPSG:3035 cells the swissALTI3D tiles touch (December 2026)
CELL_ROWS = {
    2500000: [(4050000, 4250000)],
    2550000: [(4000000, 4300000)],
    2600000: [(4000000, 4350000)],
    2650000: [(4000000, 4350000)],
    2700000: [(4050000, 4300000)],
}
GRID_PREFIX = "CH_ALTI3D"
GRID_M = 1
SRC_EPSG = 2056
# tiles read at once for a cell
READERS = 16


def strips(box=BOX, n=STRIPS):
    """`n` boxes side by side west to east; an item on a seam is listed twice, and kept once."""
    w, s, e, nn = box
    step = (e - w) / n
    return [(round(w + i * step, 6), s, round(w + (i + 1) * step, 6), nn) for i in range(n)]


def get(url, opener=urllib.request.urlopen, sleep=time.sleep):
    """One page of the API as JSON, retried after a dropped connection."""
    for attempt in range(1, TRIES + 1):
        try:
            with opener(urllib.request.Request(url), timeout=120) as resp:
                return json.load(resp)
        except (OSError, ValueError, http.client.HTTPException) as exc:
            print(f"  {url}: attempt {attempt} broke off: {exc}", flush=True)
            sleep(min(2**attempt, 60))
    raise SystemExit(f"::error::swisstopo's STAC API gave no answer for {url} in {TRIES} tries.")


def items(collection, box, opener=urllib.request.urlopen, sleep=time.sleep):
    """`(item id, {asset name: url})` of every item in the box, page after page."""
    url = f"{STAC}/{collection}/items?" + urllib.parse.urlencode({"bbox": ",".join(map(str, box)), "limit": 100})
    out = []
    while url:
        page = get(url, opener, sleep)
        out += [(f["id"], {k: a["href"] for k, a in f["assets"].items()}) for f in page["features"]]
        url = next((link["href"] for link in page.get("links", []) if link["rel"] == "next"), None)
    return out


def newest(found, suffix):
    """Each 1 km tile's newest year that has the asset, as `(name, url)` sorted by name."""
    best = {}
    for item_id, assets in found:
        m = _ID.search(item_id)
        asset = next((name for name in assets if name.endswith(suffix)), None)
        if not m or not asset:
            continue
        year, tile = m.groups()
        if tile not in best or year > best[tile][0]:
            best[tile] = (year, asset, assets[asset])
    return sorted((name, url) for _year, name, url in best.values())


def files(product, opener=urllib.request.urlopen, sleep=time.sleep):
    """Every tile of a product at its finest grid, the newest year of each; a short list is an error."""
    collection, suffix, least = product
    with ThreadPoolExecutor(JOBS) as pool:
        parts = pool.map(lambda box: items(collection, box, opener, sleep), strips())
    out = newest([item for part in parts for item in part], suffix)
    if len(out) < least:
        raise SystemExit(
            f"::error::swisstopo's {collection} lists {len(out)} tiles, expecting over {least}. Is the API whole?"
        )
    return out


def block_name(e_km, n_km):
    return f"{IMAGE_PREFIX}_E{e_km}_N{n_km}.tif"


def block_of(tile_name):
    """The block a tile's name lies in, by its south-west corner in LV95 kilometres."""
    m = _TILE.search(tile_name)
    if not m:
        raise SystemExit(f"::error::{tile_name} names no swisstopo tile.")
    e, n = (int(v) // BLOCK_KM * BLOCK_KM for v in m.groups())
    return block_name(e, n)


def tiles_in(listing, name):
    """The urls of the listing's tiles in one block."""
    if not _BLOCK.match(name):
        raise SystemExit(f"::error::{name} is no SWISSIMAGE block.")
    return [url for tile, url in listing if block_of(tile) == name]


def block_files(listing=None):
    """Every block holding a SWISSIMAGE tile, as `(name, "")` sorted, for `raw.py` to build."""
    listing = files(IMAGE) if listing is None else listing
    return [(b, "") for b in sorted({block_of(tile) for tile, _url in listing})]


def build_block(name, work, net, listing=None):
    """One block at 20 cm, masked where swisstopo has no tile, as a JPEG cloud-optimized GeoTIFF."""
    urls = tiles_in(files(IMAGE) if listing is None else listing, name)
    if not urls:
        raise SystemExit(f"::error::Block {name} has no SWISSIMAGE tile, though the block list says it does.")
    net.log(f"{name}: {len(urls)} tiles")
    inputs = os.path.join(work, name + ".txt")
    with open(inputs, "w", encoding="utf-8") as f:
        f.write("".join(f"/vsicurl/{u}\n" for u in urls))
    vrt, dest = os.path.join(work, name + ".vrt"), os.path.join(work, name)
    net.run(["gdalbuildvrt", "-q", "-addalpha", "-input_file_list", inputs, vrt])
    # gdal reads the 10 cm tiles' 20 cm overview, a quarter of their bytes
    net.run(
        [
            "gdal_translate", "-q", "-of", "COG", "-tr", repr(IMAGE_RES), repr(IMAGE_RES), "-r", "average",
            "-co", "COMPRESS=JPEG", "-co", "QUALITY=85", "-co", "BIGTIFF=YES", "-co", "NUM_THREADS=ALL_CPUS",
            "--config", "GDAL_DISABLE_READDIR_ON_OPEN", "EMPTY_DIR", "--config", "GDAL_HTTP_MULTIPLEX", "YES",
            "--config", "GDAL_NUM_THREADS", "ALL_CPUS", vrt, dest,
        ]
    )  # fmt: skip
    os.remove(inputs)
    os.remove(vrt)
    return dest


def cell_names():
    return [grid50.cell_name(GRID_PREFIX, n, e) for n, e in grid50.expand(CELL_ROWS)]


def tile_box(tile_name):
    """A 1 km tile's LV95 box, by the south-west corner in its name."""
    m = _TILE.search(tile_name)
    if not m:
        raise SystemExit(f"::error::{tile_name} names no swisstopo tile.")
    e, n = (int(v) * 1000 for v in m.groups())
    return (e, n, e + 1000, n + 1000)


def build_cell(name, work, net, listing=None, envelope=grid50.envelope):
    """One 50 km cell: the newest tiles touching it, averaged from 0.5 m to 1 m and warped from LV95."""
    _prefix, n, e = grid50.parse(name)
    box = envelope(n, e, SRC_EPSG)
    listing = files(ALTI) if listing is None else listing
    todo = [(tile, url) for tile, url in listing if grid50.intersects(tile_box(tile), box)]
    if not todo:
        raise SystemExit(f"::error::Cell {name} has no swissALTI3D tile, though the cell list says it does.")
    net.log(f"{name}: {len(todo)} tiles")
    src = os.path.join(work, "alti3d")
    os.makedirs(src, exist_ok=True)

    def read(item):
        tile, url = item
        path = os.path.join(src, tile)
        # the file's own 1 m overview picks every other cell, metres off on a cliff
        net.run(
            [
                "gdal_translate", "-q", "-ovr", "NONE", "-r", "average", "-tr", str(GRID_M), str(GRID_M),
                "-co", "COMPRESS=DEFLATE", "-co", "PREDICTOR=3", "-co", "TILED=YES",
                "--config", "GDAL_DISABLE_READDIR_ON_OPEN", "EMPTY_DIR",
                "--config", "GDAL_HTTP_MAX_RETRY", str(TRIES), "--config", "GDAL_HTTP_RETRY_DELAY", "5",
                f"/vsicurl/{url}", path,
            ]
        )  # fmt: skip
        return path

    with ThreadPoolExecutor(READERS) as pool:
        parts = list(pool.map(read, todo))
    listed, vrt = os.path.join(src, "tiles.txt"), os.path.join(src, "tiles.vrt")
    with open(listed, "w", encoding="utf-8") as f:
        f.write("".join(p + "\n" for p in parts))
    net.run(["gdalbuildvrt", "-q", "-input_file_list", listed, vrt])
    dest = net.warp_cell([vrt], os.path.join(work, name), n, e, GRID_M, SRC_EPSG)
    for path in [*parts, listed, vrt]:
        os.remove(path)
    return dest
