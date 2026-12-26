#!/usr/bin/env python3
"""Resolve a mountain package to its country, cut-out, keys and outline (`data/region.geojson`).

The outline is `data/outlines/<range>.geojson` where the range has one, else its box.

    python3 workers/mountain/plan.py --mountain=vysoke-tatry-zapad --out=$GITHUB_OUTPUT
"""

import argparse
import hashlib
import json
import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
_WORKERS = os.path.dirname(_HERE)

sys.path.insert(0, os.path.join(_WORKERS, "plan"))
import area  # noqa: E402

sys.path.insert(0, os.path.join(_WORKERS, "lib"))
import map_settings  # noqa: E402

OSMFR = "https://download.openstreetmap.fr/extracts"


def registry(name):
    """`regions`, `areas` or `mountains` of the settings, without `_comment`."""
    return map_settings.plain(getattr(map_settings, name)())


def bbox_key(bbox):
    """The bbox as a cache key spells it: `_` for `,.-`."""
    text = ",".join(f"{v:g}" for v in bbox)
    return "".join("_" if ch in ",.-" else ch for ch in text)


def is_cut_out(mountain):
    """Whether the range is a bare sample with no neighbour to meet, as the demo is."""
    return mountain.endswith("-demo")


def outline(bbox, margin_m=None):
    """The cut-out as the region polygon the DEM layers clip to; `margin_m` for clip-tiles.py."""
    w, s, e, n = bbox
    ring = [[w, s], [e, s], [e, n], [w, n], [w, s]]
    properties = {} if margin_m is None else {"margin_m": margin_m}
    geometry = {"type": "Polygon", "coordinates": [ring]}
    return {
        "type": "FeatureCollection",
        "features": [{"type": "Feature", "properties": properties, "geometry": geometry}],
    }


def outline_file(key):
    path = os.path.join(_WORKERS, "data", "outlines", f"{key}.geojson")
    return path if os.path.isfile(path) else None


def shape(key, bbox, margin_m=None):
    """The range's own outline where it has one, else its box."""
    path = outline_file(key)
    if not path:
        return outline(bbox, margin_m)
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def rings(fc):
    """`[(ring, is_hole)]` of every polygon in a FeatureCollection."""
    out = []
    for feat in fc["features"]:
        geom = feat["geometry"]
        polys = [geom["coordinates"]] if geom["type"] == "Polygon" else geom["coordinates"]
        out += [(ring, i > 0) for poly in polys for i, ring in enumerate(poly)]
    return out


def osm_urls(entry, country):
    """Every extract the range's OSM layers are cut from; its country's when it names none."""
    paths = entry.get("osm") or [f"{country['osmfr']['dir']}/{country['osmfr']['slugs'][0]}"]
    return [f"{OSMFR}/{p}.osm.pbf" for p in paths]


def poly(fc):
    """The outline as an osmium/Planetiler `.poly`, for the OSM layers."""
    text = "mountain\n"
    for i, (ring, hole) in enumerate(rings(fc), start=1):
        points = "".join(f"   {x:.7f} {y:.7f}\n" for x, y in ring)
        text += f"{'!' if hole else ''}{i}\n{points}END\n"
    return text + "END\n"


def digest(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()[:8]


def plan(key, test_km2=0.0, test_at="", mountains=None, areas=None, regions=None, countries=None):
    mountains = registry("mountains") if mountains is None else mountains
    areas = registry("areas") if areas is None else areas
    regions = registry("regions") if regions is None else regions
    countries = map_settings.mountain_countries() if countries is None else countries
    if key not in mountains:
        raise SystemExit(
            f"::error::Unknown mountain “{key}”. Known "
            f"(`maps.mountains.ranges` of config/map-settings.json): {', '.join(sorted(mountains))}."
        )
    entry = mountains[key]
    country, cut = entry["country"], entry["area"]
    if country not in countries:
        raise SystemExit(f"::error::Mountain {key}: country “{country}” isn't in `maps.mountains.countries`.")
    if not entry.get("osm") and country not in regions:
        raise SystemExit(f"::error::Mountain {key}: names no `osm` extract, and “{country}” has no region map's.")
    if cut not in areas:
        raise SystemExit(f"::error::Mountain {key}: cut-out “{cut}” isn't in `areas`.")
    bbox = [float(v) for v in areas[cut]["bbox"]]
    name = areas[cut]["name"]
    region_key, area_key = key, cut
    drawn = outline_file(key) if test_km2 <= 0 else None
    if test_km2 > 0:
        bbox = area.test_square(bbox, test_km2, test_at)
        # a test never shares a cache, store asset or catalog node with the real one
        region_key, area_key = f"{key}_test{test_km2:g}", f"{cut}_test{test_km2:g}"
        name = f"{name} – test {test_km2:g} km²"
    return {
        "key": region_key,
        "mountain": key,
        "country": country,
        "area": cut,
        "area_key": area_key,
        "name": name,
        "bbox": ",".join(f"{v:g}" for v in bbox),
        "bboxkey": bbox_key(bbox),
        # what the layers clip to: the outline's own key, so a new edge recomputes them
        "shapekey": bbox_key(bbox) + (f"_o{digest(drawn)}" if drawn else ""),
        "km2": f"{area.bbox_km2(*bbox):.0f}",
        "osm": " ".join(osm_urls(entry, regions.get(country))),
        "countries": ",".join(entry.get("countries") or []),
        # the EAWS micro-region it is, so the app can show its bulletin
        "eaws": entry.get("eaws") or "",
    }


def ranges(mountains=None):
    """Range keys in settings order, the ones `mountain: all` builds."""
    mountains = map_settings.mountains() if mountains is None else mountains
    return [k for k in mountains if not k.startswith("_")]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mountain", default="")
    ap.add_argument("--ranges", action="store_true", help="list the range keys and stop")
    ap.add_argument("--test-km2", type=float, default=0.0)
    ap.add_argument("--test-at", default="")
    ap.add_argument("--geojson", default="data/region.geojson")
    ap.add_argument("--poly", default="data/region.poly")
    ap.add_argument("--out", default="")
    args = ap.parse_args()
    if args.ranges:
        print("\n".join(ranges()))
        return 0
    if not args.mountain:
        ap.error("give --mountain=<range> or --ranges")

    got = plan(args.mountain, args.test_km2, args.test_at)
    os.makedirs(os.path.dirname(args.geojson) or ".", exist_ok=True)
    bbox = [float(v) for v in got["bbox"].split(",")]
    drawn = shape(got["key"], bbox, 0 if is_cut_out(args.mountain) else None)
    with open(args.geojson, "w") as f:
        json.dump(drawn, f)
    with open(args.poly, "w") as f:
        f.write(poly(drawn))
    text = "".join(f"{k}={v}\n" for k, v in got.items())
    sys.stdout.write(text)
    if args.out:
        with open(args.out, "a") as f:
            f.write(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
