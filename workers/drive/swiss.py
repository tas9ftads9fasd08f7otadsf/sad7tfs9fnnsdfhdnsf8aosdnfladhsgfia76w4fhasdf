#!/usr/bin/env python3
"""swisstopo's 0.5 m terrain (swissALTI3D) and 10 cm aerial photos (SWISSIMAGE) as `(name, url)` for `raw.py`."""

import json
import re
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor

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
        except (OSError, ValueError) as exc:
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
