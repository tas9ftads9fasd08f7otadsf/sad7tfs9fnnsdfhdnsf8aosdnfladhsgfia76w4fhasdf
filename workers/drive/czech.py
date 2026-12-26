#!/usr/bin/env python3
"""ČÚZK's LiDAR terrain (DMR 5G) and aerial photos (Ortofoto ČR) of Czechia as `(name, url)` for `raw.py`."""

import http.client
import importlib.util
import json
import os
import re
import sys
import time
import urllib.request
import zipfile
from concurrent.futures import ThreadPoolExecutor

# a feed with fewer sheets is broken, not a smaller country (20 308 sheets in 2026)
MIN_SHEETS = 15_000
TRIES = 6


def feed_url(product):
    return f"https://atom.cuzk.gov.cz/{product}-ETRS89/{product}-ETRS89.xml"


def sheet_url(product, sheet):
    return f"https://openzu.cuzk.gov.cz/opendata/{product}/epsg-3045/{sheet}.zip"


def sheets_in(feed, product):
    """The map sheets a product's ATOM feed lists, sorted; a short list is an error."""
    found = sorted(set(re.findall(rf"CUZK_{product}-ETRS89_(\d+_\d+)\.xml", feed)))
    if len(found) < MIN_SHEETS:
        raise SystemExit(
            f"::error::ČÚZK's {product} feed lists {len(found)} sheets, expecting over {MIN_SHEETS}. "
            f"Is {feed_url(product)} whole?"
        )
    return found


def read_feed(product, opener=urllib.request.urlopen, sleep=time.sleep, url=""):
    """The feed's text; it is 30 MB and ČÚZK is slow, so a dropped read is retried."""
    for attempt in range(1, TRIES + 1):
        try:
            with opener(urllib.request.Request(url or feed_url(product)), timeout=300) as resp:
                return resp.read().decode("utf-8")
        except (OSError, http.client.HTTPException) as exc:
            print(f"  feed read {attempt} broke off: {exc}", flush=True)
            sleep(min(2**attempt, 60))
    raise SystemExit(f"::error::ČÚZK's {product} feed could not be read in {TRIES} attempts.")


def files(product, feed=None):
    """Every sheet of a product with its download address, sorted."""
    text = read_feed(product) if feed is None else feed
    return [(f"{s}.zip", sheet_url(product, s)) for s in sheets_in(text, product)]


ORTHO_FEED = "https://atom.cuzk.gov.cz/ORTOFOTO/ORTOFOTO.xml"
# 16 301 sheets in 2026, each named by its flight year
MIN_ORTHO_SHEETS = 15_000


def ortho_sheets_in(feed):
    """The Ortofoto ČR sheets the feed lists, as `WRTO24.2025.BENE09`, sorted; a short list is an error."""
    found = sorted(set(re.findall(r"CUZK_ORTOFOTO_(WRTO\d+\.\d{4}\.[A-Z]+\d+)\.xml", feed)))
    if len(found) < MIN_ORTHO_SHEETS:
        raise SystemExit(
            f"::error::ČÚZK's Ortofoto feed lists {len(found)} sheets, expecting over {MIN_ORTHO_SHEETS}. "
            f"Is {ORTHO_FEED} whole?"
        )
    return found


def ortho_files(feed=None):
    """Every Ortofoto ČR sheet, a ZIP of JPEG and world files, with its download address."""
    text = read_feed("ORTOFOTO", url=ORTHO_FEED) if feed is None else feed
    base = "https://openzu.cuzk.gov.cz/opendata/ORTOFOTO"
    return [(f"{s}.zip", f"{base}/{s}.zip") for s in ortho_sheets_in(text)]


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

# the 50 km EPSG:3035 cells DMR 5G's sheets touch (computed from the 20 308 sheets, 2026)
CELL_ROWS = {
    2800000: [(4600000, 4650000)],
    2850000: [(4550000, 4850000)],
    2900000: [(4500000, 4900000)],
    2950000: [(4450000, 4950000)],
    3000000: [(4450000, 4900000)],
    3050000: [(4500000, 4850000)],
    3100000: [(4600000, 4650000)],
}
GRID_PREFIX = "CZ_DMR5G"
# DMR 5G keeps one ground point per ~11 m², so 2 m already samples its triangles finely
GRID_M = 2
SRC_EPSG = 3045
BLOCK_M = 10_000
# each block is triangulated with its neighbours' points, so blocks meet without a seam
OVERLAP_M = 200
SHEET_M = 2_000
JOBS = 8


def cell_names():
    return [grid50.cell_name(GRID_PREFIX, n, e) for n, e in grid50.expand(CELL_ROWS)]


def sheet_box(sheet):
    """A sheet's square in EPSG:3045 from its name: `566_5482` is 566–568 km E, 5482–5484 km N."""
    x, y = (int(v) * 1000 for v in sheet.split("_"))
    return (x, y, x + SHEET_M, y + SHEET_M)


def blocks(box, side=BLOCK_M, step=GRID_M):
    """The box cut into blocks on the grid's own lines, so neighbouring cells share cell edges."""
    x0, y0 = (v // step * step for v in box[:2])
    out = []
    y = y0
    while y < box[3]:
        x = x0
        while x < box[2]:
            out.append((x, y, x + side, y + side))
            x += side
        y += side
    return out


def pipeline(lazs, block, out, res=GRID_M, overlap=OVERLAP_M):
    """PDAL's stages: the sheets' points around the block, triangulated, rasterised over the block."""
    x0, y0, x1, y1 = block
    readers = [
        {"type": "readers.las", "filename": p, "override_srs": f"EPSG:{SRC_EPSG}", "tag": f"r{i}"}
        for i, p in enumerate(lazs)
    ]
    return readers + [
        {"type": "filters.merge", "inputs": [r["tag"] for r in readers]},
        {"type": "filters.crop", "bounds": f"([{x0 - overlap},{x1 + overlap}],[{y0 - overlap},{y1 + overlap}])"},
        {"type": "filters.delaunay"},
        {
            "type": "filters.faceraster",
            "resolution": res,
            "origin_x": x0,
            "origin_y": y0,
            "width": int((x1 - x0) / res),
            "height": int((y1 - y0) / res),
        },
        {
            "type": "writers.raster",
            "filename": out,
            "gdaldriver": "GTiff",
            "gdalopts": "COMPRESS=DEFLATE,TILED=YES",
            "data_type": "float32",
            "nodata": -9999,
        },
    ]


# under this many points a block may lie outside the state, and not triangulate
FEW_POINTS = 100


def points_in(stages, spec, net):
    """How many points the crop leaves for the triangulation."""
    crop = next(i for i, stage in enumerate(stages) if stage["type"] == "filters.crop")
    meta = f"{spec}.meta"
    with open(spec, "w") as f:
        json.dump([*stages[: crop + 1], {"type": "filters.stats", "dimensions": "Z"}, {"type": "writers.null"}], f)
    net.run(["pdal", "pipeline", spec, "--metadata", meta])
    with open(meta) as f:
        stats = json.load(f).get("stages", {}).get("filters.stats") or {}
    return max((s.get("count", 0) for s in stats.get("statistic") or ()), default=0)


def build_cell(name, work, net):
    """One 50 km cell: its sheets downloaded, triangulated block by block, warped to a 2 m COG."""
    _prefix, n, e = grid50.parse(name)
    box = grid50.envelope(n, e, SRC_EPSG)
    sheets = [s for s in sheets_in(read_feed("DMR5G"), "DMR5G") if grid50.intersects(sheet_box(s), box)]
    if not sheets:
        raise SystemExit(f"::error::Cell {name} has no DMR 5G sheet, though the cell list says it does.")
    net.log(f"{name}: {len(sheets)} sheets of DMR 5G")
    lazdir = os.path.join(work, "laz")
    os.makedirs(lazdir, exist_ok=True)

    def get(sheet):
        url = sheet_url("DMR5G", sheet)
        zpath = os.path.join(work, f"{sheet}.zip")
        net.fetch(url, zpath, net.remote_size(url))
        with zipfile.ZipFile(zpath) as z:
            member = next(m for m in z.namelist() if m.lower().endswith(".laz"))
            target = os.path.join(lazdir, f"{sheet}.laz")
            with z.open(member) as src, open(target, "wb") as dst:
                dst.write(src.read())
        os.remove(zpath)
        return sheet, target

    with ThreadPoolExecutor(JOBS) as pool:
        lazs = dict(pool.map(get, sheets))

    parts = []
    for i, block in enumerate(blocks(box)):
        near = [lazs[s] for s in sheets if grid50.intersects(sheet_box(s), grow(block, OVERLAP_M))]
        if not near:
            continue
        out = os.path.join(work, f"block-{i}.tif")
        spec = os.path.join(work, f"block-{i}.json")
        stages = pipeline(near, block, out)
        with open(spec, "w") as f:
            json.dump(stages, f)
        try:
            net.run(["pdal", "pipeline", spec])
        except Exception as exc:  # noqa: BLE001
            # a block at the border may crop to too few points; any other hole would be stored
            if points_in(stages, spec, net) >= FEW_POINTS:
                raise
            net.log(f"::warning::{name}: block {i} left empty ({str(exc).strip().splitlines()[-1][:160]})")
            continue
        # PDAL finishes without a raster when the block's overlap holds no point
        if not os.path.exists(out):
            net.log(f"::warning::{name}: block {i} has no point, left empty")
            continue
        parts.append(out)
    if not parts:
        raise SystemExit(f"::error::{name}: not one block could be gridded.")
    dest = os.path.join(work, name)
    net.warp_cell(parts, dest, n, e, GRID_M, SRC_EPSG)
    for p in parts + list(lazs.values()):
        os.remove(p)
    return dest


def grow(box, by):
    return (box[0] - by, box[1] - by, box[2] + by, box[3] + by)
