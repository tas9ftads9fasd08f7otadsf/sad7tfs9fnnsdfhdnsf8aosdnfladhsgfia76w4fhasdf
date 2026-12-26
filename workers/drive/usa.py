#!/usr/bin/env python3
"""USGS 3DEP 1 m LiDAR terrain of the US avalanche centres' regions in 50 km cells for `raw.py`."""

import http.client
import importlib.util
import json
import os
import sys
import time
import urllib.parse
import urllib.request

# the National Map's product list, which knows every project's 10 km tile and when it came out
TNM = "https://tnmaccess.nationalmap.gov/api/v1/products"
DATASET = "Digital Elevation Model (DEM) 1 meter"
PAGE = 500
# NAD83(2011) Conus Albers, the projection of 3DEP's own seamless 1 m layer
GRID_EPSG = 6350
TRIES = 6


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

# the 50 km cells of EPSG:6350 where a US avalanche centre's region in the lower 48 has 3DEP
# 1 m LiDAR; that is 90 % of the regions' 210 000 km² (December 2026). Alaska's regions lie off
# this projection and wait for a grid of their own.
CELL_ROWS = {
    1450000: [(-1450000, -1400000)],
    1500000: [(-900000, -850000)],
    1550000: [(-950000, -800000)],
    1600000: [(-1100000, -800000)],
    1650000: [(-1100000, -800000)],
    1700000: [(-1500000, -1500000), (-1250000, -1200000), (-1100000, -850000)],
    1750000: [
        (-2000000, -2000000),
        (-1500000, -1450000),
        (-1200000, -1150000),
        (-1050000, -900000),
        (-800000, -800000),
    ],
    1800000: [
        (-2000000, -1950000),
        (-1450000, -1350000),
        (-1200000, -1150000),
        (-1050000, -900000),
        (-800000, -800000),
    ],
    1850000: [(-2050000, -2000000), (-1450000, -1300000), (-1050000, -800000)],
    1900000: [(-2050000, -2000000), (-1400000, -1300000), (-1050000, -800000)],
    1950000: [(-2100000, -2050000), (-1350000, -1300000), (-1000000, -800000)],
    2000000: [(-2100000, -2050000), (-1350000, -1300000), (-1000000, -800000)],
    2050000: [(-2100000, -2050000), (-1350000, -1250000), (-1000000, -850000)],
    2100000: [(-2100000, -2100000), (-1350000, -1300000), (-900000, -850000)],
    2150000: [(-1350000, -1300000)],
    2200000: [(-1300000, -1300000), (-1200000, -1200000)],
    2250000: [(-1300000, -1200000)],
    2300000: [(-2200000, -2150000), (-1250000, -1200000)],
    2350000: [(-2200000, -2100000), (-1500000, -1450000), (-1250000, -1150000), (-900000, -900000)],
    2400000: [(-2150000, -2100000), (-1550000, -1450000), (-1250000, -1150000), (-950000, -900000)],
    2450000: [(-2150000, -2100000), (-1550000, -1450000), (-1250000, -1250000), (-950000, -900000)],
    2500000: [
        (-2150000, -2100000),
        (-1600000, -1500000),
        (-1250000, -1200000),
        (-1100000, -1100000),
        (-950000, -950000),
        (1700000, 1750000),
    ],
    2550000: [(-2100000, -2100000), (-1600000, -1550000), (-1250000, -1150000), (1700000, 1750000)],
    2600000: [(-2050000, -2050000), (-1750000, -1550000), (-1200000, -1200000), (1900000, 1950000)],
    2650000: [(-1750000, -1600000), (-1450000, -1400000)],
    2700000: [(-1750000, -1700000), (-1450000, -1400000)],
    2750000: [(-1700000, -1700000), (-1450000, -1350000)],
    2800000: [(-2050000, -2000000), (-1400000, -1350000)],
    2850000: [(-2050000, -1900000), (-1550000, -1500000), (-1350000, -1350000)],
    2900000: [(-2000000, -1850000), (-1500000, -1500000), (-1350000, -1300000)],
    2950000: [(-1950000, -1800000), (-1550000, -1500000), (-1400000, -1350000)],
    3000000: [(-2100000, -2050000), (-1950000, -1800000), (-1550000, -1500000), (-1400000, -1400000)],
    3050000: [(-2100000, -2050000), (-1950000, -1800000), (-1550000, -1550000)],
    3100000: [(-1950000, -1800000)],
}
GRID_PREFIX = "US_3DEP1M"
GRID_M = 1


def cell_names():
    return [grid50.cell_name(GRID_PREFIX, n, e, GRID_EPSG) for n, e in grid50.expand(CELL_ROWS)]


def read(url, opener=urllib.request.urlopen, sleep=time.sleep):
    for attempt in range(1, TRIES + 1):
        try:
            with opener(url, timeout=120) as resp:
                return resp.read().decode("utf-8")
        except (OSError, http.client.HTTPException) as exc:
            print(f"  {url}: attempt {attempt} broke off: {exc}", flush=True)
            sleep(min(2**attempt, 60))
    raise SystemExit(f"::error::The National Map gave no answer in {TRIES} tries: {url}")


def page_url(box, offset):
    west, south, east, north = box
    query = {
        "datasets": DATASET,
        "bbox": f"{west},{south},{east},{north}",
        "max": PAGE,
        "offset": offset,
        "outputFormat": "JSON",
    }
    return f"{TNM}?{urllib.parse.urlencode(query)}"


def page_of(box, offset, fetch, sleep):
    """`(items, total)` of one page; an empty one is asked for again, as a busy server sends it too."""
    total = 0
    for attempt in range(1, TRIES + 1):
        try:
            page = json.loads(fetch(page_url(box, offset)))
        except ValueError:
            page = {}
        items, total = page.get("items") or [], max(total, int(page.get("total") or 0))
        if items:
            break
        if attempt < TRIES:
            sleep(min(2**attempt, 60))
    return items, total


def products(box, fetch=read, sleep=time.sleep):
    """`[{url, date}]` of every 1 m tile meeting the box in degrees, page by page, each once."""
    out, seen, offset, total = [], set(), 0, 0
    while True:
        items, said = page_of(box, offset, fetch, sleep)
        # a broken page says a total of 0
        total = max(total, said)
        if not items and offset < total:
            raise SystemExit(f"::error::The National Map gave {offset} of {total} products and no more.")
        for item in items:
            url = item.get("downloadURL") or ""
            if url.endswith(".tif") and url not in seen:
                seen.add(url)
                out.append({"url": url, "date": item.get("publicationDate") or ""})
        offset += len(items)
        if not items or offset >= total:
            return out


def build_cell(name, work, net, fetch=read, envelope=grid50.envelope, sleep=time.sleep):
    """One 50 km cell from every project's tiles over it, oldest first so the newest wins."""
    _prefix, n, e = grid50.parse(name)
    if grid50.crs_of(name) != GRID_EPSG:
        raise SystemExit(f"::error::{name} is no EPSG:{GRID_EPSG} cell.")
    found = products(envelope(n, e, 4326, grid=GRID_EPSG), fetch, sleep)
    if not found:
        raise SystemExit(f"::error::Cell {name} has no 3DEP 1 m tile, though the cell list says it does.")
    # an older project fills where the newest one over a tile has no ground
    found.sort(key=lambda p: (p["date"], p["url"]))
    net.log(f"{name}: {len(found)} tiles of 10 km from {len({p['url'].split('/')[-3] for p in found})} projects")
    # tiles are read over http range where the cell lies, each in its own UTM zone
    os.environ.setdefault("GDAL_DISABLE_READDIR_ON_OPEN", "EMPTY_DIR")
    parts = [f"/vsicurl/{p['url']}" for p in found]
    return net.warp_cell(parts, os.path.join(work, name), n, e, GRID_M, None, GRID_EPSG)
