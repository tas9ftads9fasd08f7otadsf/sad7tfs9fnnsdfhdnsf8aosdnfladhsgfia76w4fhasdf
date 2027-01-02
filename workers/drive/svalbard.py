#!/usr/bin/env python3
"""The Norwegian Polar Institute's 2–5 m terrain models of Svalbard, ZIP by ZIP, for `raw.py`."""

import http.client
import re
import time
import urllib.parse
import urllib.request

# an open directory of regional models (DTM2, DTM2_5, DTM5 by flight year and block), CC BY 4.0
LISTING = "https://publicdatasets.data.npolar.no/kartdata/S0_Terrengmodell/Delmodell/"
_ZIP = re.compile(r'HREF="(/kartdata/S0_Terrengmodell/Delmodell/(NP_S0_DTM[0-9_]+[A-Za-z_]*\.zip))"', re.I)
# a shorter listing is a broken one: 36 models in January 2027
MIN_ZIPS = 30
TRIES = 6


def read(url, opener=urllib.request.urlopen, sleep=time.sleep):
    for attempt in range(1, TRIES + 1):
        try:
            with opener(url, timeout=120) as resp:
                return resp.read().decode("utf-8", "replace")
        except (OSError, http.client.HTTPException) as exc:
            print(f"  {url}: attempt {attempt} broke off: {exc}", flush=True)
            sleep(min(2**attempt, 60))
    raise SystemExit(f"::error::The Polar Institute's server gave no answer in {TRIES} tries: {url}")


def files(fetch=read):
    """`(name on Drive, url)` of every model in the directory, under the Institute's own name."""
    found = {}
    for path, name in _ZIP.findall(fetch(LISTING)):
        found[name] = urllib.parse.urljoin(LISTING, path)
    if len(found) < MIN_ZIPS:
        raise SystemExit(
            f"::error::Svalbard's directory lists {len(found)} terrain models, at least {MIN_ZIPS} expected."
        )
    return [(name, found[name]) for name in sorted(found)]
