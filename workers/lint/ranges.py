#!/usr/bin/env python3
"""Check: a range's key is its own dashed id, no node of a catalog shares a key, an `eaws` id is its range's alone."""

import json
import re
import sys

SETTINGS = "config/map-settings.json"
CATALOGS = ("maps.json", "maps-test.json")
RANGE_KEY = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
# the pattern of maps.schema.json, which refuses the catalog only after the whole build
EAWS_ID = re.compile(r"^[A-Z]{2}[0-9]?(-[A-Z0-9][A-Za-z0-9]*)*$")


def countries(data):
    """Countries are root keys; metadata starts with an underscore."""
    return {k: v for k, v in data.items() if not k.startswith("_") and isinstance(v, dict)}


def keys_of(node, where, found):
    """Every key of the catalog tree with the places that use it."""
    for nest in ("regions", "subregions", "ranges"):
        for k, v in (node.get(nest) or {}).items():
            if isinstance(v, dict):
                found.setdefault(k, []).append(f"{where}/{k}" if where else k)
                keys_of(v, f"{where}/{k}" if where else k, found)
    return found


def key_clashes(path, data):
    """A key keys a record, a folder and packages, so no two nodes of a catalog may share one."""
    found = {k: [k] for k in countries(data)}
    for k, v in countries(data).items():
        keys_of(v, k, found)
    return [
        f"{path}: key `{k}` is used {len(places)} times ({', '.join(places)}) – a key names one node."
        for k, places in sorted(found.items())
        if len(places) > 1
    ]


def range_problems(settings):
    """A range is named by its own dashed id and its EAWS id, if any, is its alone."""
    found, taken = [], {}
    ranges = ((settings.get("maps") or {}).get("mountains") or {}).get("ranges") or {}
    for key, entry in ranges.items():
        if key.startswith("_"):
            continue
        if not RANGE_KEY.match(key):
            found.append(
                f"{SETTINGS}: range `{key}` isn't `^[a-z0-9]+(-[a-z0-9]+)*$` – an underscored key could meet a region's."
            )
        if key in (settings.get("regions") or {}):
            found.append(f"{SETTINGS}: range `{key}` is also a region key.")
        eaws = entry.get("eaws")
        if eaws is not None and not EAWS_ID.match(str(eaws)):
            found.append(f"{SETTINGS}: range `{key}` has `eaws` {eaws!r}, which isn't an EAWS id like `SK-01`.")
        if eaws:
            taken.setdefault(eaws, []).append(key)
    for eaws, keys in taken.items():
        if len(keys) > 1:
            found.append(f"{SETTINGS}: ranges {', '.join(keys)} are all the EAWS micro-region {eaws}.")
    return found


def main():
    bad = []
    for path in CATALOGS:
        try:
            with open(path, encoding="utf-8") as f:
                bad += key_clashes(path, json.load(f))
        except (OSError, ValueError):
            pass  # catalog.py reports a missing or broken catalog
    try:
        with open(SETTINGS, encoding="utf-8") as f:
            bad += range_problems(json.load(f))
    except (OSError, ValueError) as exc:
        bad.append(f"{SETTINGS} can't be read ({exc}) – the ranges' keys go unchecked.")
    for b in bad:
        print(f"::error::{b}")
    print(f"range keys: {len(bad)} errors")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
