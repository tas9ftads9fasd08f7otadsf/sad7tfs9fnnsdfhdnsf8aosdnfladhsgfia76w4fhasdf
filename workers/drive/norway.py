#!/usr/bin/env python3
"""Kartverket's 1 m terrain (DTM1) in 50 km EPSG:3035 cells for `raw.py`."""

import http.client
import importlib.util
import os
import re
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor

FEED = "https://nedlasting.geonorge.no/geonorge/ATOM/hoydedata/datasett/DTM1.atom"
SRC_EPSG = 25833
# a shorter feed is a broken one: 2033 tiles in December 2026
MIN_TILES = 1900
TRIES = 6
JOBS = 6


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

# the mountains only: the 50 km EPSG:3035 cells with ground over 1000 m, and those an avalanche
# region reaches, which here go down to the coast (December 2026)
CELL_ROWS = {
    3900000: [(4100000, 4150000)],
    3950000: [(4050000, 4150000)],
    4000000: [(4050000, 4250000)],
    4050000: [(4050000, 4250000)],
    4100000: [(4050000, 4300000)],
    4150000: [(4050000, 4300000)],
    4200000: [(4050000, 4400000)],
    4250000: [(4050000, 4450000)],
    4300000: [(4050000, 4400000)],
    4350000: [(4050000, 4400000)],
    4400000: [(4100000, 4400000)],
    4450000: [(4250000, 4400000)],
    4500000: [(4400000, 4450000)],
    4550000: [(4450000, 4500000)],
    4600000: [(4450000, 4500000)],
    4650000: [(4400000, 4500000)],
    4700000: [(4400000, 4500000)],
    4750000: [(4400000, 4550000)],
    4800000: [(4400000, 4550000)],
    4850000: [(4450000, 4600000)],
    4900000: [(4500000, 4600000)],
    4950000: [(4400000, 4650000)],
    5000000: [(4450000, 4650000)],
    5050000: [(4500000, 4750000)],
    5100000: [(4500000, 4800000)],
    5150000: [(4550000, 4800000)],
    5200000: [(4600000, 4900000)],
    5250000: [(4650000, 4950000)],
    5300000: [(4750000, 4950000)],
    5350000: [(4800000, 4950000)],
    5400000: [(4850000, 4950000)],
}
GRID_PREFIX = "NO_DTM1"
GRID_M = 1

# a tile's name counts 15 km steps from here; each side runs 5 m over into its neighbour
WEST, SOUTH, STEP, SIDE = -1_599_575, 4_925_995, 15_000, 15_010
_LINK = re.compile(r'<link[^>]*href="(https://[^"]+/DTM1/33-(\d+)-(\d+)\.tif)"')


def cell_names():
    return [grid50.cell_name(GRID_PREFIX, n, e) for n, e in grid50.expand(CELL_ROWS)]


def read(url, opener=urllib.request.urlopen, sleep=time.sleep):
    for attempt in range(1, TRIES + 1):
        try:
            with opener(url, timeout=120) as resp:
                return resp.read().decode("utf-8")
        except (OSError, http.client.HTTPException) as exc:
            print(f"  {url}: attempt {attempt} broke off: {exc}", flush=True)
            sleep(min(2**attempt, 60))
    raise SystemExit(f"::error::Geonorge gave no answer in {TRIES} tries: {url}")


def tiles(feed):
    """`{url: (west, south, east, north)}` in UTM 33 of every tile the feed links."""
    out = {}
    for url, i, j in _LINK.findall(feed):
        x, y = WEST + int(i) * STEP, SOUTH + int(j) * STEP
        out[url] = (x, y, x + SIDE, y + SIDE)
    if len(out) < MIN_TILES:
        raise SystemExit(f"::error::Geonorge's feed links {len(out)} DTM1 tiles, at least {MIN_TILES} expected.")
    return out


def build_cell(name, work, net, fetch=read, envelope=grid50.envelope):
    """One 50 km cell: the 15 km tiles touching it, warped from UTM 33 into a 1 m COG."""
    _prefix, n, e = grid50.parse(name)
    box = envelope(n, e, SRC_EPSG)
    todo = sorted(url for url, tile in tiles(fetch(FEED)).items() if grid50.intersects(tile, box))
    if not todo:
        raise SystemExit(f"::error::Cell {name} has no DTM1 tile, though the cell list says it does.")
    net.log(f"{name}: {len(todo)} tiles of 15 km")
    src = os.path.join(work, "dtm1")
    os.makedirs(src, exist_ok=True)

    def get(url):
        path = os.path.join(src, url.rsplit("/", 1)[1])
        # the feed's own lengths are out of date
        net.fetch(url, path, net.remote_size(url))
        return path

    with ThreadPoolExecutor(JOBS) as pool:
        parts = list(pool.map(get, todo))
    dest = net.warp_cell(parts, os.path.join(work, name), n, e, GRID_M, SRC_EPSG)
    for part in parts:
        os.remove(part)
    return dest
