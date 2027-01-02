#!/usr/bin/env python3
"""A range's outline: its EAWS micro-region or OSM areas, in its box and its own model's coverage.

    python3 workers/mountain/outline.py --mountain=vysoke-tatry-zapad
    python3 workers/mountain/outline.py --all

An OSM area gives up what lies in another range's micro-region.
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
# the EAWS regions as regions.avalanches.org publishes them, vendored with their licence (CC0 1.0)
EAWS = os.path.join(os.path.dirname(os.path.dirname(_HERE)), "config", "eaws")
MICROREGIONS = os.path.join(EAWS, "{country}_micro-regions.geojson.json")
# the model of a range whose settings name none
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


def read(path):
    if not os.path.isfile(path):
        raise SystemExit(f"::error::{path} isn't vendored: there are no EAWS outlines for it.")
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def microregions(ids, load=None):
    """The micro-regions' shapes by id, one vendored EAWS file per country they are in."""
    load = load or read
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


def outline(areas, bbox, relations, coverage=None, model=MODEL, eaws="", taken=()):
    """The areas' union (or the box) in `bbox` and `coverage`; None when that is the box.

    `relations` or `eaws` (a micro-region id) name where the areas came from;
    `taken` are other ranges' micro-regions.
    """
    from shapely.geometry import box, mapping, shape  # noqa: PLC0415
    from shapely.ops import unary_union  # noqa: PLC0415

    frame = box(*bbox)
    cut = unary_union([shape(a) for a in areas]).intersection(frame) if areas else frame
    if coverage is not None:
        cut = cut.intersection(shape(coverage))
    if taken:
        # simplified first, so the shared border stays the micro-region's own
        cut = cut.simplify(TOLERANCE, preserve_topology=True).difference(unary_union([shape(t) for t in taken]))
    parts = [p for p in pieces(cut) if km2(p) >= MIN_KM2]
    if not parts:
        raise SystemExit(f"::error::Nothing of {eaws or relations or 'the box'} {bbox} lies inside {model}'s coverage.")
    whole = unary_union(parts)
    if not areas and whole.area >= WHOLE * frame.area:
        return None
    # neighbouring micro-regions share their border only while neither is simplified
    shaped = whole if eaws or taken else whole.simplify(TOLERANCE, preserve_topology=True)
    geom = json.loads(json.dumps(mapping(shaped)), parse_float=lambda v: round(float(v), 6))
    return {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "properties": dict({"eaws": eaws} if eaws else {"osm_relations": relations}, bbox=bbox, model=model),
                "geometry": geom,
            }
        ],
    }


def model_of(key, settings=None):
    """The height model a range's terrain is read from: its `shading_source`, else its category's."""
    settings = map_settings.load() if settings is None else settings
    cat = (settings.get("maps") or {}).get("mountains") or {}
    levels = (((cat.get("ranges") or {}).get(key) or {}).get("settings"), cat.get("settings"), settings.get("defaults"))
    return next((lv["shading_source"] for lv in levels if lv and lv.get("shading_source")), MODEL)


def coverage_of(model, cache, settings=None):
    """The model's coverage as GeoJSON, fetched once a run; None where it names none."""
    if model not in cache:
        covered = (map_settings.dem_sources(settings=settings).get(model) or {}).get("coverage_osm")
        cache[model] = fetch(covered) if covered else None
    return cache[model]


def write(key, data, model=MODEL):
    """The outline file, or none for a range that keeps its box."""
    path = path_for(key)
    if data is None:
        if os.path.exists(path):
            os.remove(path)
        print(f"{key}: its box, wholly inside {model}")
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
    coverages = {}
    for key in keys:
        model = model_of(key)
        write(key, shaped(key, mountains, areas, coverage_of(model, coverages), model), model)
    if args.all:
        retire(mountains)
    return 0


def retire(mountains):
    """Delete the outlines of ranges the settings no longer have."""
    for name in sorted(os.listdir(OUTLINES)) if os.path.isdir(OUTLINES) else []:
        key, ext = os.path.splitext(name)
        if ext == ".geojson" and key not in mountains:
            os.remove(os.path.join(OUTLINES, name))
            print(f"{key}: no longer a range, its outline deleted")


def shaped(key, mountains, areas, coverage, model=MODEL):
    """A range's outline from its settings: its EAWS micro-region over OSM relations."""
    entry = mountains[key]
    bbox = [float(v) for v in areas[entry["area"]]["bbox"]]
    relations = [int(r) for r in entry.get("outline") or []]
    eaws = entry.get("eaws") or ""
    if eaws:
        found = microregions([eaws])
        for i in spilled(found, [eaws], bbox):
            print(f"::warning::{key}: micro-region {i} reaches past its box {bbox}; the box cuts it.")
    else:
        found = [fetch(r) for r in relations]
    others = sorted({m["eaws"] for k, m in mountains.items() if k != key and m.get("eaws")})
    taken = microregions(others) if relations and not eaws else []
    return outline(found, bbox, relations, coverage, model, eaws=eaws, taken=taken)


if __name__ == "__main__":
    sys.exit(main())
