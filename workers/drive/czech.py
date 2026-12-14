#!/usr/bin/env python3
"""ČÚZK's LiDAR terrain of Czechia (DMR 5G map sheets) as `(name, url)` for `lidar.py`."""

import re
import time
import urllib.request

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


def read_feed(product, opener=urllib.request.urlopen, sleep=time.sleep):
    """The feed's text; it is 30 MB and ČÚZK is slow, so a dropped read is retried."""
    for attempt in range(1, TRIES + 1):
        try:
            with opener(urllib.request.Request(feed_url(product)), timeout=300) as resp:
                return resp.read().decode("utf-8")
        except OSError as exc:
            print(f"  feed read {attempt} broke off: {exc}", flush=True)
            sleep(min(2**attempt, 60))
    raise SystemExit(f"::error::ČÚZK's {product} feed could not be read in {TRIES} attempts.")


def files(product, feed=None):
    """Every sheet of a product with its download address, sorted."""
    text = read_feed(product) if feed is None else feed
    return [(f"{s}.zip", sheet_url(product, s)) for s in sheets_in(text, product)]
