#!/usr/bin/env python3
"""South Tyrol's 2023 orthophoto at 20 cm, built into 20 km blocks from the province's WMS for `raw.py`."""

import http.client
import os
import re
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor

WMS = "https://geoservices.buergernetz.bz.it/mapproxy/p_bz-Orthoimagery/ows"
LAYER = "Aerial-2023-RGB"
SRC_EPSG = 25832
RES = 0.2
# 2000 px a side: the largest the WMS serves (4000 is refused)
TILE_M = 400
BLOCK_KM = 20
PREFIX = "BZ_ORTHO2023_20cm"
_BLOCK = re.compile(rf"^{PREFIX}_E(\d{{3}})_N(\d{{4}})\.tif$")
# the 20 km blocks (south-west corner in km) where the layer has a pixel, from a 100 m overview (December 2026)
BLOCK_ROWS = {
    5100: [660],
    5120: [660, 680, 700],
    5140: [600, 620, 640, 660, 680, 700, 720],
    5160: [600, 620, 640, 660, 680, 700, 720, 740, 760],
    5180: [600, 620, 640, 660, 680, 700, 720, 740, 760],
    5200: [640, 660, 680, 700, 720, 740],
    5220: [720, 740],
}
TRIES = 6
# a 2000 px tile takes the province's mapproxy ~4 s; more at once only queue there
JOBS = 6


def block_name(e_km, n_km):
    return f"{PREFIX}_E{e_km}_N{n_km}.tif"


def block_files():
    """Every block, as `(name, "")` sorted, for `raw.py` to build."""
    return sorted((block_name(e, n), "") for n, es in BLOCK_ROWS.items() for e in es)


def block_box(name):
    """A block's `(west, south, east, north)` in EPSG:25832 metres."""
    m = _BLOCK.match(name)
    if not m:
        raise SystemExit(f"::error::{name} is no South Tyrol orthophoto block.")
    e, n = (int(v) * 1000 for v in m.groups())
    return (e, n, e + BLOCK_KM * 1000, n + BLOCK_KM * 1000)


def tiles(box):
    """The `TILE_M` squares covering a box, west to east, south to north."""
    w, s, e, n = box
    return [(x, y, x + TILE_M, y + TILE_M) for y in range(s, n, TILE_M) for x in range(w, e, TILE_M)]


def tile_url(tile):
    side = round(TILE_M / RES)
    query = {
        "SERVICE": "WMS",
        "VERSION": "1.1.1",
        "REQUEST": "GetMap",
        "LAYERS": LAYER,
        "STYLES": "",
        "SRS": f"EPSG:{SRC_EPSG}",
        "BBOX": ",".join(str(v) for v in tile),
        "WIDTH": side,
        "HEIGHT": side,
        # webp keeps the alpha outside the province at a jpeg's size
        "FORMAT": "image/webp",
        "TRANSPARENT": "true",
    }
    return f"{WMS}?{urllib.parse.urlencode(query)}"


def fetch(url, dest, opener=urllib.request.urlopen, sleep=time.sleep):
    """One tile; mapproxy may answer an error as XML, which is retried like a drop."""
    part = dest + ".part"
    for attempt in range(1, TRIES + 1):
        try:
            with opener(urllib.request.Request(url), timeout=300) as resp:
                kind = resp.headers.get("Content-Type", "")
                body = resp.read()
            if kind.startswith("image/webp") and body:
                with open(part, "wb") as f:
                    f.write(body)
                os.replace(part, dest)
                return dest
            print(f"  tile {attempt} came as {kind or '?'}: {body[:160]!r}", flush=True)
        except (OSError, http.client.HTTPException) as exc:
            print(f"  tile {attempt} broke off: {exc}", flush=True)
        sleep(min(2**attempt, 60))
    raise SystemExit(f"::error::South Tyrol's WMS gave no image in {TRIES} attempts: {url}")


def georef(src, tile, net):
    """A VRT placing the tile, always RGBA, since a tile wholly inside the province comes without alpha."""
    dest = src[: -len(".webp")] + ".vrt"
    x0, y0, x1, y1 = (str(v) for v in tile)
    net.run(
        [
            "gdal_translate", "-q", "-of", "VRT", "-a_srs", f"EPSG:{SRC_EPSG}", "-a_ullr", x0, y1, x1, y0,
            "-b", "1", "-b", "2", "-b", "3", "-b", "mask", "-colorinterp_4", "alpha", src, dest,
        ]
    )  # fmt: skip
    return dest


def build_block(name, work, net, opener=urllib.request.urlopen, sleep=time.sleep):
    """One block at 20 cm, masked outside the province, as a JPEG cloud-optimized GeoTIFF."""
    todo = tiles(block_box(name))
    net.log(f"{name}: {len(todo)} tiles")
    sub = os.path.join(work, name[: -len(".tif")])
    os.makedirs(sub, exist_ok=True)

    def one(item):
        k, t = item
        return georef(fetch(tile_url(t), os.path.join(sub, f"{k}.webp"), opener, sleep), t, net)

    with ThreadPoolExecutor(JOBS) as pool:
        parts = list(pool.map(one, enumerate(todo)))
    inputs, vrt, dest = (os.path.join(work, name + ext) for ext in (".txt", ".vrt", ""))
    with open(inputs, "w", encoding="utf-8") as f:
        f.write("".join(p + "\n" for p in parts))
    net.run(["gdalbuildvrt", "-q", "-input_file_list", inputs, vrt])
    net.run(
        [
            "gdal_translate", "-q", "-of", "COG", "-co", "COMPRESS=JPEG", "-co", "QUALITY=85",
            "-co", "BIGTIFF=YES", "-co", "NUM_THREADS=ALL_CPUS", vrt, dest,
        ]
    )  # fmt: skip
    os.remove(inputs)
    os.remove(vrt)
    for p in parts:
        os.remove(p)
        os.remove(p[: -len(".vrt")] + ".webp")
    os.rmdir(sub)
    return dest
