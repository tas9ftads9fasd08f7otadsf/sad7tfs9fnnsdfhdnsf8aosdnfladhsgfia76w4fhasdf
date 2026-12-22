#!/usr/bin/env python3
"""Trentino's and South Tyrol's LiDAR terrain built into 50 km EPSG:3035 cells for `raw.py`."""

import http.client
import importlib.util
import os
import re
import shutil
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor

TN_INDEX = "https://siatservices.provincia.tn.it/stemdata/2014_lidar_dtm_asc/"
# a shorter listing is a broken index, not a smaller province (25 201 sheets in December 2026)
TN_MIN_SHEETS = 20_000
TN_SHEET_M = 500
_TN_ROW = re.compile(r'href="(5h(\d{4})(\d{5})_DTM\.asc)">[^<]*</a>\s+\S+\s+\S+\s+(\d+)')
BZ_WCS = "https://geoservices9.civis.bz.it/geoserver/ows"
# (coverage, its extent in EPSG:25832, tile side): the 0.5 m settlements go over the 2.5 m whole
BZ_LAYERS = (
    ("p_bz-Elevation__DigitalTerrainModel-2.5m", (604998.75, 5119998.75, 768201.25, 5220801.25), 10_000),
    ("p_bz-Elevation__DigitalTerrainModel-0.5m", (610544.75, 5121880.25, 758512.75, 5216600.25), 2_500),
)
SRC_EPSG = 25832
TRIES = 6
JOBS = 8
# the province's GeoServer takes 5–35 s a tile; more requests at once only queue there
BZ_JOBS = 4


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

# the 50 km EPSG:3035 cells the Trentino sheets and South Tyrol's 2.5 m model touch (December 2026)
CELL_ROWS = {
    2500000: [(4350000, 4450000)],
    2550000: [(4350000, 4450000)],
    2600000: [(4300000, 4500000)],
    2650000: [(4400000, 4450000)],
}
GRID_PREFIX = "IT_DTM"
GRID_M = 1


def cell_names():
    return [grid50.cell_name(GRID_PREFIX, n, e) for n, e in grid50.expand(CELL_ROWS)]


def read(url, opener=urllib.request.urlopen, sleep=time.sleep):
    """A page's text; a dropped read is retried."""
    for attempt in range(1, TRIES + 1):
        try:
            with opener(urllib.request.Request(url), timeout=300) as resp:
                return resp.read().decode("utf-8")
        except (OSError, http.client.HTTPException) as exc:
            print(f"  read {attempt} broke off: {exc}", flush=True)
            sleep(min(2**attempt, 60))
    raise SystemExit(f"::error::{url} could not be read in {TRIES} attempts.")


def tn_sheets(listing):
    """`[{name, e, n, size}]` of the Trentino directory listing; a short list is an error."""
    out = [
        {"name": m[1], "e": int(m[2]) * 100, "n": int(m[3]) * 100, "size": int(m[4])} for m in _TN_ROW.finditer(listing)
    ]
    if len(out) < TN_MIN_SHEETS:
        raise SystemExit(f"::error::Trentino's listing gives {len(out)} sheets, expecting over {TN_MIN_SHEETS}.")
    return out


def tn_box(sheet):
    return (sheet["e"], sheet["n"], sheet["e"] + TN_SHEET_M, sheet["n"] + TN_SHEET_M)


def tiles(box, extent, side):
    """Tiles on the `side` lines covering the box, each cut to the coverage's extent."""
    x0, y0 = max(box[0], extent[0]), max(box[1], extent[1])
    x1, y1 = min(box[2], extent[2]), min(box[3], extent[3])
    out = []
    if x0 >= x1 or y0 >= y1:
        return out
    y = y0 // side * side
    while y < y1:
        x = x0 // side * side
        while x < x1:
            out.append((max(x, x0), max(y, y0), min(x + side, x1), min(y + side, y1)))
            x += side
        y += side
    return out


def wcs_url(coverage, tile):
    x0, y0, x1, y1 = (f"{v:.2f}".rstrip("0").rstrip(".") for v in tile)
    return (
        f"{BZ_WCS}?service=WCS&version=2.0.1&request=GetCoverage&coverageId={coverage}"
        f"&subset=E({x0},{x1})&subset=N({y0},{y1})&format=image/tiff&geotiff:compression=Deflate"
    )


def wcs_get(url, dest, opener=urllib.request.urlopen, sleep=time.sleep):
    """A GeoTIFF from the WCS; GeoServer may answer an error as XML, which is retried like a drop."""
    part = dest + ".part"
    for attempt in range(1, TRIES + 1):
        try:
            with opener(urllib.request.Request(url), timeout=600) as resp:
                kind = resp.headers.get("Content-Type", "")
                body = resp.read()
            if kind.startswith("image/tiff"):
                with open(part, "wb") as f:
                    f.write(body)
                os.replace(part, dest)
                return dest
            print(f"  tile {attempt} came as {kind or '?'}: {body[:160]!r}", flush=True)
        except (OSError, http.client.HTTPException) as exc:
            print(f"  tile {attempt} broke off: {exc}", flush=True)
        sleep(min(2**attempt, 60))
    raise SystemExit(f"::error::South Tyrol's WCS gave no GeoTIFF in {TRIES} attempts: {url}")


def to_tif(src, dest, net, res=None):
    """A sheet or tile as a compressed GeoTIFF in EPSG:25832, averaged to `res` when given."""
    shrink = ["-tr", str(res), str(res), "-r", "average"] if res else []
    net.run(
        [
            "gdal_translate",
            "-q",
            "-a_srs",
            f"EPSG:{SRC_EPSG}",
            *shrink,
            # some of South Tyrol's WCS tiles come as integers, which PREDICTOR=3 refuses
            "-ot",
            "Float32",
            "-co",
            "COMPRESS=DEFLATE",
            "-co",
            "PREDICTOR=3",
            "-co",
            "TILED=YES",
            src,
            dest,
        ]
    )
    os.remove(src)
    return dest


def mosaic(paths, dest, net):
    """One VRT of rasters on a shared grid, so the warp takes three inputs, not thousands."""
    listing = dest + ".txt"
    with open(listing, "w", encoding="utf-8") as f:
        f.write("".join(p + "\n" for p in paths))
    net.run(["gdalbuildvrt", "-q", "-srcnodata", "-9999", "-vrtnodata", "-9999", "-input_file_list", listing, dest])
    return dest


def build_cell(name, work, net):
    """One 50 km cell: South Tyrol's 2.5 m, its 0.5 m over that, Trentino's sheets, warped to 1 m."""
    _prefix, n, e = grid50.parse(name)
    box = grid50.envelope(n, e, SRC_EPSG)
    sheets = [s for s in tn_sheets(read(TN_INDEX)) if grid50.intersects(tn_box(s), box)]
    layers = [(cov, tiles(box, extent, side)) for cov, extent, side in BZ_LAYERS]
    if not sheets and not any(t for _, t in layers):
        raise SystemExit(f"::error::Cell {name} has no Italian LiDAR, though the cell list says it does.")
    net.log(f"{name}: {len(sheets)} Trentino sheets, " + ", ".join(f"{len(t)} tiles of {c}" for c, t in layers))
    parts = []
    # 0.5 m is averaged to the cell's 1 m at once, so a cell's sheets fit the runner's disk
    for i, (cov, todo) in enumerate(layers):
        if not todo:
            continue
        res = GRID_M if i else None
        sub = os.path.join(work, f"bz{i}")
        os.makedirs(sub, exist_ok=True)

        def tile(item, sub=sub, cov=cov, res=res):
            k, t = item
            raw = wcs_get(wcs_url(cov, t), os.path.join(sub, f"{k}.raw.tif"))
            return to_tif(raw, os.path.join(sub, f"{k}.tif"), net, res)

        with ThreadPoolExecutor(BZ_JOBS) as pool:
            parts.append(mosaic(list(pool.map(tile, enumerate(todo))), os.path.join(work, f"bz{i}.vrt"), net))
    if sheets:
        sub = os.path.join(work, "tn")
        os.makedirs(sub, exist_ok=True)

        def sheet(s):
            path = os.path.join(sub, s["name"])
            net.fetch(TN_INDEX + s["name"], path, s["size"])
            return to_tif(path, path[: -len(".asc")] + ".tif", net, GRID_M)

        with ThreadPoolExecutor(JOBS) as pool:
            # Trentino's sheets go last, so they win where the provinces' models overlap
            parts.append(mosaic(list(pool.map(sheet, sheets)), os.path.join(work, "tn.vrt"), net))
    dest = os.path.join(work, name)
    net.warp_cell(parts, dest, n, e, GRID_M, SRC_EPSG)
    for p in parts:
        os.remove(p)
        os.remove(p + ".txt")
        shutil.rmtree(p[: -len(".vrt")], ignore_errors=True)
    return dest
