#!/usr/bin/env python3
"""`_site/tiles/<range>-avalanche-elevation.geojson`: the range's EAWS elevation bands.

    REGION_KEY=vysoke-tatry-zapad EAWS=SK-02 python3 workers/mountain/avalanche.py _site

A range without an EAWS micro-region gets no file.
"""

import json
import os
import sys

_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
# regions.avalanches.org's micro-regions cut at their elevation line, vendored (CC0 1.0)
ELEVATION = os.path.join(_ROOT, "config", "eaws", "{country}_micro-regions_elevation.geojson.json")
SUFFIX = "-avalanche-elevation.geojson"


def env(name):
    return (os.environ.get(name) or "").strip()


def path_for(site, key):
    return os.path.join(site, "tiles", f"{key}{SUFFIX}")


def rounded(coords):
    if isinstance(coords, (int, float)):
        return round(float(coords), 6)
    return [rounded(c) for c in coords]


def band(feature):
    """One band of a micro-region, its properties named as the other layers name theirs."""
    props = feature.get("properties") or {}
    out = {"id": props.get("id"), "elevation": props.get("elevation")}
    # metres between `low` and `high`; switzerland has one `low_high` band and a line of 0
    line = props.get("elevation line_visualization")
    if isinstance(line, (int, float)) and line > 0:
        out["elevation_line"] = int(line)
    if isinstance(props.get("threshold"), (int, float)):
        out["threshold"] = int(props["threshold"])
    geom = feature.get("geometry") or {}
    return {"type": "Feature", "properties": out, "geometry": dict(geom, coordinates=rounded(geom["coordinates"]))}


def bands(eaws, load=None):
    """The `low` and `high` bands of micro-region `eaws`, low first; one `low_high` where EAWS draws no line."""
    path = ELEVATION.format(country=eaws.split("-")[0])
    if load is None:
        if not os.path.isfile(path):
            raise SystemExit(f"::error::{path} isn't vendored: there are no EAWS elevation bands for {eaws}.")
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    else:
        data = load(path)
    found = [band(f) for f in data.get("features") or [] if (f.get("properties") or {}).get("id") == eaws]
    if not found:
        raise SystemExit(f"::error::EAWS draws no elevation bands for micro-region {eaws}.")
    order = {"low": 0, "high": 1}
    return {
        "type": "FeatureCollection",
        "features": sorted(found, key=lambda f: order.get(f["properties"]["elevation"], 2)),
    }


def write(site, key, eaws, load=None):
    """The range's bands as a file, or None for a range EAWS draws no region for."""
    if not eaws:
        print(f"{key}: no EAWS micro-region, no avalanche elevation bands")
        return None
    data = bands(eaws, load)
    path = path_for(site, key)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, separators=(",", ":"))
        f.write("\n")
    names = ", ".join(f["properties"]["elevation"] for f in data["features"])
    print(f"{path}: {eaws}, bands {names}")
    return path


def main(args):
    site = args[0] if args else "_site"
    write(site, env("REGION_KEY"), env("EAWS"))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
