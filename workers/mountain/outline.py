#!/usr/bin/env python3
"""A range's outline: its avalanche micro-regions or OSM areas, in its box and its model's coverage.

    python3 workers/mountain/outline.py --mountain=vysoke_tatry
    python3 workers/mountain/outline.py --all

A range wholly inside its model and naming no areas keeps its box: no file is written.
"""

import argparse
import json
import math
import os
import sys
import time
import urllib.parse
import urllib.request

_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(_HERE), "lib"))
import map_settings  # noqa: E402

OUTLINES = os.path.join(os.path.dirname(_HERE), "data", "outlines")
LOOKUP = "https://nominatim.openstreetmap.org/lookup"
# the EAWS regions repo, which regions.avalanches.org publishes
MICROREGIONS = (
    "https://gitlab.com/eaws/eaws-regions/-/raw/master/public/micro-regions/{country}_micro-regions.geojson.json"
)
# a range is built from DMR 5.0, as `mountain.yml` asks for it
MODEL = "dmr5"
# a park's scattered plots are no part of the range
MIN_KM2 = 1.0
# ~11 m, finer than the borders are drawn
TOLERANCE = 0.0001
# a cut losing less than this of the box is the box
WHOLE = 0.9999
# a micro-region losing more than this to its range's box needs a larger box
SPILL = 0.01
AGENT = "maptiles outline (skifahrer/maptiles)"


def registry(name):
    """`regions`, `areas` or `mountains` of the settings, without `_comment`."""
    return map_settings.plain(getattr(map_settings, name)())


def path_for(key):
    return os.path.join(OUTLINES, f"{key}.geojson")


def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": AGENT})
    with urllib.request.urlopen(req, timeout=90) as resp:
        return json.load(resp)


def fetch(relation):
    """An OSM relation's area as GeoJSON, from Nominatim."""
    query = urllib.parse.urlencode(
        {"osm_ids": f"R{relation}", "format": "json", "polygon_geojson": 1, "polygon_threshold": TOLERANCE}
    )
    found = get(f"{LOOKUP}?{query}")
    # Nominatim's usage policy: one request a second
    time.sleep(1.1)
    if not found or "geojson" not in found[0]:
        raise SystemExit(f"::error::OSM relation {relation} has no area in Nominatim.")
    return found[0]["geojson"]


def microregions(ids, load=None):
    """The micro-regions' shapes by id, one EAWS file per country they are in."""
    load = load or get
    found = {}
    for country in sorted({i.split("-")[0] for i in ids}):
        for feature in load(MICROREGIONS.format(country=country)).get("features") or []:
            found[(feature.get("properties") or {}).get("id")] = feature.get("geometry")
    missing = [i for i in ids if not found.get(i)]
    if missing:
        raise SystemExit(f"::error::EAWS has no micro-region {', '.join(missing)}.")
    return [found[i] for i in ids]


def spilled(regions, ids, bbox):
    """The micro-regions reaching past `bbox` by more than SPILL of their area."""
    from shapely.geometry import box, shape  # noqa: PLC0415

    frame = box(*bbox)
    return [i for i, r in zip(ids, regions) if shape(r).difference(frame).area > SPILL * shape(r).area]


def km2(geom):
    lat = (geom.bounds[1] + geom.bounds[3]) / 2
    return geom.area * 111.32 * math.cos(math.radians(lat)) * 110.54


def pieces(geom):
    return [p for p in getattr(geom, "geoms", [geom]) if p.geom_type == "Polygon"]


def leftover(piece, other):
    """The largest part of `piece` outside `other`: the strips a cut leaves beside it are not the range."""
    rest = pieces(piece.difference(other))
    return max(rest, key=lambda p: p.area) if rest else piece.difference(other)


def outline(areas, bbox, relations, coverage=None, model=MODEL, without=(), regions=()):
    """The areas' union (or the box) in `bbox` and `coverage`, less `without`; None when it is the box.

    `relations` or `regions` (micro-region ids) name where the areas came from.
    """
    from shapely.geometry import box, mapping, shape  # noqa: PLC0415
    from shapely.ops import unary_union  # noqa: PLC0415

    frame = box(*bbox)
    cut = unary_union([shape(a) for a in areas]).intersection(frame) if areas else frame
    if coverage is not None:
        cut = cut.intersection(shape(coverage))
    if without:
        cut = unary_union([leftover(p, unary_union([shape(w) for w in without])) for p in pieces(cut)])
    parts = [p for p in pieces(cut) if km2(p) >= MIN_KM2]
    if not parts:
        raise SystemExit(
            f"::error::Nothing of {regions or relations or 'the box'} {bbox} lies inside {model}'s coverage."
        )
    whole = unary_union(parts)
    if not areas and not without and whole.area >= WHOLE * frame.area:
        return None
    shaped = whole.simplify(TOLERANCE, preserve_topology=True)
    geom = json.loads(json.dumps(mapping(shaped)), parse_float=lambda v: round(float(v), 6))
    return {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "properties": dict(
                    {"microregions": list(regions)} if regions else {"osm_relations": relations}, bbox=bbox, model=model
                ),
                "geometry": geom,
            }
        ],
    }


def write(key, data):
    """The outline file, or none for a range that keeps its box."""
    path = path_for(key)
    if data is None:
        if os.path.exists(path):
            os.remove(path)
        print(f"{key}: its box, wholly inside {MODEL}")
        return
    os.makedirs(OUTLINES, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, separators=(",", ":"))
        f.write("\n")
    geom = data["features"][0]["geometry"]
    rings = [geom["coordinates"]] if geom["type"] == "Polygon" else geom["coordinates"]
    print(f"{path}: {geom['type']}, {sum(len(r) for poly in rings for r in poly)} points")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mountain", default="")
    ap.add_argument("--all", action="store_true")
    args = ap.parse_args()
    mountains, areas = registry("mountains"), registry("areas")
    keys = sorted(mountains) if args.all else [args.mountain]
    if not all(k in mountains for k in keys):
        raise SystemExit(f"::error::Name a range of `maps.mountains.ranges`, or --all: {', '.join(sorted(mountains))}.")
    covered = map_settings.dem_sources()[MODEL].get("coverage_osm")
    coverage = fetch(covered) if covered else None
    for key in sorted(keys, key=lambda k: bool(mountains[k].get("without"))):
        write(key, shaped(key, mountains, areas, coverage))
    return 0


def shaped(key, mountains, areas, coverage):
    """A range's outline from its settings: micro-regions over OSM relations, less the ranges it leaves out."""
    entry = mountains[key]
    bbox = [float(v) for v in areas[entry["area"]]["bbox"]]
    relations = [int(r) for r in entry.get("outline") or []]
    ids = list(entry.get("microregions") or [])
    if ids:
        found = microregions(ids)
        for i in spilled(found, ids, bbox):
            print(f"::warning::{key}: micro-region {i} reaches past its box {bbox}; the box cuts it.")
    else:
        found = [fetch(r) for r in relations]
    without = [drawn(w, mountains, areas) for w in entry.get("without") or []]
    return outline(found, bbox, relations, coverage, without=without, regions=ids)


def drawn(key, mountains, areas):
    """Another range's drawn outline: its file, written before this one, else its box."""
    if key not in mountains:
        raise SystemExit(f"::error::`without` names {key}, which isn't a range.")
    path = path_for(key)
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            return json.load(f)["features"][0]["geometry"]
    w, s, e, n = (float(v) for v in areas[mountains[key]["area"]]["bbox"])
    return {"type": "Polygon", "coordinates": [[[w, s], [e, s], [e, n], [w, n], [w, s]]]}


if __name__ == "__main__":
    sys.exit(main())
