#!/usr/bin/env python3
"""GUGiK's 1 m terrain sheets of Poland measured by laser scanning, as `(name, url)` for `lidar.py`."""

import os
import re
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor

INDEX = "https://mapy.geoportal.gov.pl/wss/service/PZGIK/NumerycznyModelTerenuEVRF2007/WFS/Skorowidze"
# half the sheets come from aerial photos at 0.5 m error; laser scanning gives 0.1–0.2 m
FILTER = (
    '<fes:Filter xmlns:fes="http://www.opengis.net/fes/2.0"><fes:And>'
    "<fes:PropertyIsEqualTo><fes:ValueReference>zrodlo_danych</fes:ValueReference>"
    "<fes:Literal>Skaning laserowy</fes:Literal></fes:PropertyIsEqualTo>"
    "<fes:PropertyIsEqualTo><fes:ValueReference>char_przestrz</fes:ValueReference>"
    "<fes:Literal>1.00 m</fes:Literal></fes:PropertyIsEqualTo>"
    "</fes:And></fes:Filter>"
)
PAGE = 5000
# a shorter list is a broken index, not a smaller country (56 020 sheets in December 2026)
MIN_SHEETS = 40_000
TRIES = 6


def read(url, opener=urllib.request.urlopen, sleep=time.sleep):
    """A GUGiK answer's text; the index is slow and drops now and then, so it is retried."""
    for attempt in range(1, TRIES + 1):
        try:
            with opener(urllib.request.Request(url), timeout=300) as resp:
                return resp.read().decode("utf-8")
        except OSError as exc:
            print(f"  index read {attempt} broke off: {exc}", flush=True)
            sleep(min(2**attempt, 60))
    raise SystemExit(f"::error::GUGiK's sheet index could not be read in {TRIES} attempts: {url}")


def layers(capabilities):
    """The yearly index layers the service offers, oldest first, so a new year comes in by itself."""
    return sorted(set(re.findall(r"gugik:SkorowidzNMT\d{4}", capabilities)))


def page_url(layer, start):
    query = {
        "SERVICE": "WFS",
        "VERSION": "2.0.0",
        "REQUEST": "GetFeature",
        "TYPENAMES": layer,
        "PROPERTYNAME": "godlo,akt_data,url_do_pobrania,uklad_xy",
        "COUNT": str(PAGE),
        "STARTINDEX": str(start),
        "FILTER": FILTER,
    }
    return f"{INDEX}?{urllib.parse.urlencode(query)}"


def sheets_in(page):
    """`[{sheet, system, date, url}]` of one index page."""
    out = []
    for member in page.split("<wfs:member>")[1:]:

        def field(name, text=member):
            hit = re.search(rf"<gugik:{name}>([^<]+)", text)
            return hit[1].strip() if hit else ""

        date = re.search(r"<gml:timePosition>([^<]+)", member)
        url = field("url_do_pobrania")
        if url:
            out.append(
                {"sheet": field("godlo"), "system": field("uklad_xy"), "date": date[1] if date else "", "url": url}
            )
    return out


def layer_sheets(layer, fetch=read):
    """Every LiDAR 1 m sheet of one yearly layer, page by page."""
    out, start = [], 0
    while True:
        page = sheets_in(fetch(page_url(layer, start)))
        out += page
        if len(page) < PAGE:
            return out
        start += PAGE


def newest(rows):
    """The newest version of each sheet; a sheet is its name in its coordinate system."""
    best = {}
    for row in rows:
        key = (row["system"], row["sheet"])
        if key not in best or (row["date"], row["url"]) > (best[key]["date"], best[key]["url"]):
            best[key] = row
    return list(best.values())


def files(fetch=read):
    """The newest LiDAR 1 m version of every sheet, named as GUGiK names the file, sorted."""
    names = layers(fetch(f"{INDEX}?SERVICE=WFS&REQUEST=GetCapabilities"))
    with ThreadPoolExecutor(len(names) or 1) as pool:
        rows = [r for part in pool.map(lambda n: layer_sheets(n, fetch), names) for r in part]
    chosen = newest(rows)
    if len(chosen) < MIN_SHEETS:
        raise SystemExit(f"::error::GUGiK's index gave {len(chosen)} LiDAR sheets, expecting over {MIN_SHEETS}.")
    return sorted((os.path.basename(urllib.parse.urlsplit(r["url"]).path), r["url"]) for r in chosen)
