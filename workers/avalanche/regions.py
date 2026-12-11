#!/usr/bin/env python3
"""Outlines of the avalanche regions the EAWS repository lacks, in its shape, for the app.

each service in OUTLINES
  → its own answer, read into one MultiPolygon per region   named as its bulletins name it
  → avalanche-regions/<file>_micro-regions.geojson.json       EAWS's shape: id, start_date, end_date
  → a region redrawn or gone ends on the day, a new drawing starts on it
  → written only when an outline changed

python3 workers/avalanche/regions.py [--out=avalanche-regions] [--today=YYYY-MM-DD]
"""

import argparse
import datetime
import json
import os
import sys

from collect import Fetcher, log
from mapped import NZAA_REGIONS, nac_region, nzaa_region

_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
# a region seen for the first time was drawn on a day we cannot know
FIRST = "2000-01-01"
DIGITS = 6


class RegionsError(Exception):
    pass


def avalanche_ge(data):
    """Avalanche Georgia's regions: `regionID` names one, as its bulletins do."""
    root = json.loads(data)
    if not isinstance(root, dict) or not isinstance(root.get("features"), list):
        raise RegionsError("not a FeatureCollection")
    found = {}
    for feature in root["features"]:
        props = (feature or {}).get("properties") or {}
        rid = props.get("id") or props.get("regionID")
        geometry = multipolygon((feature or {}).get("geometry"))
        if isinstance(rid, str) and geometry:
            found[rid] = geometry
    if not found:
        raise RegionsError("no region with an id and a polygon")
    return found


def avalanche_org(data):
    """avalanche.org's zones from its map layer, named as `nac-json` names their bulletins."""
    root = json.loads(data)
    if not isinstance(root, dict) or not isinstance(root.get("features"), list):
        raise RegionsError("not a FeatureCollection")
    found = {}
    for feature in root["features"]:
        rid = nac_region(feature)
        geometry = multipolygon(feature.get("geometry")) if rid else None
        if rid and geometry:
            found[rid] = geometry
    if not found:
        raise RegionsError("no zone with a center, an id and a polygon")
    return found


def avalanche_net_nz(data):
    """The NZ Avalanche Advisory's regions: each one's `geometry` is a GeoJSON text of layers."""
    root = json.loads(data)
    items = root.get("regions") if isinstance(root, dict) else None
    if not isinstance(items, list):
        raise RegionsError("no `regions` list")
    found = {}
    for item in items:
        number = item.get("id") if isinstance(item, dict) else None
        if number not in NZAA_REGIONS or not isinstance(item.get("geometry"), str):
            continue
        try:
            layers = json.loads(item["geometry"]).get("layers")
        except (ValueError, AttributeError):
            continue
        polygons = []
        for layer in layers if isinstance(layers, list) else []:
            drawn = multipolygon(layer.get("geometry")) if isinstance(layer, dict) else None
            polygons += drawn["coordinates"] if drawn else []
        if polygons:
            found[nzaa_region(number)] = {"type": "MultiPolygon", "coordinates": polygons}
    if not found:
        raise RegionsError("no region with a known number and a polygon")
    return found


OUTLINES = {
    "GE": {"url": "https://avalanche.ge/api/v1/regions", "read": avalanche_ge},
    "US": {"url": "https://api.avalanche.org/v2/public/products/map-layer", "read": avalanche_org},
    "NZ": {"url": "https://www.avalanche.net.nz/api/region", "read": avalanche_net_nz},
}


def multipolygon(geometry):
    """A Polygon or MultiPolygon as a MultiPolygon, coordinates rounded to about 10 cm; else None."""
    if not isinstance(geometry, dict):
        return None
    kind, coords = geometry.get("type"), geometry.get("coordinates")
    polygons = [coords] if kind == "Polygon" else coords if kind == "MultiPolygon" else None
    if not isinstance(polygons, list):
        return None
    try:
        rounded = [
            [[[round(float(p[0]), DIGITS), round(float(p[1]), DIGITS)] for p in ring] for ring in polygon]
            for polygon in polygons
        ]
    except (TypeError, ValueError, IndexError):
        return None
    rounded = [polygon for polygon in rounded if polygon and len(polygon[0]) >= 4]
    return {"type": "MultiPolygon", "coordinates": rounded} if rounded else None


def merged(features, drawn, today):
    """The file's features after today's drawing: unchanged kept, redrawn and gone ended today."""
    out = [json.loads(json.dumps(f)) for f in features]
    current = {f["properties"]["id"]: f for f in out if f["properties"].get("end_date") is None}
    known = {f["properties"]["id"] for f in out}
    for rid in sorted(drawn):
        held = current.pop(rid, None)
        if held and held["geometry"] == drawn[rid]:
            continue
        if held:
            held["properties"]["end_date"] = today
        start = today if rid in known else FIRST
        out.append(
            {
                "type": "Feature",
                "properties": {"id": rid, "start_date": start, "end_date": None},
                "geometry": drawn[rid],
            }
        )
    for gone in current.values():
        gone["properties"]["end_date"] = today
    return sorted(out, key=lambda f: (f["properties"]["id"], f["properties"]["start_date"]))


def dumps(features):
    """The file as EAWS writes it, one feature a line so a redrawn region is a small diff."""
    lines = ",\n".join(json.dumps(f, ensure_ascii=False, separators=(",", ":")) for f in features)
    return '{"type":"FeatureCollection","features":[\n' + lines + "\n]}\n"


def path_of(out, file):
    return os.path.join(out, f"{file}_micro-regions.geojson.json")


def existing(path):
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8") as f:
        return json.load(f)["features"]


def update(file, service, out, fetch, today):
    """Whether the file changed; a service that fails leaves its file as it was."""
    path = path_of(out, file)
    try:
        drawn = service["read"](fetch(service["url"]))
    except (OSError, ValueError, RegionsError) as exc:
        log(f"::warning::avalanche regions {file}: {str(exc)[:200]}, file left as it was")
        return False
    before = existing(path)
    text = dumps(merged(before, drawn, today))
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            if f.read() == text:
                log(f"  = {file}: {len(drawn)} regions, unchanged")
                return False
    os.makedirs(out, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    log(f"  ✔ {file}: {len(drawn)} regions, written to {os.path.relpath(path, _ROOT)}")
    return True


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--out", default=os.path.join(_ROOT, "avalanche-regions"))
    p.add_argument("--today", default=datetime.datetime.now(datetime.timezone.utc).date().isoformat())
    p.add_argument("--config", default=os.path.join(_ROOT, "config", "avalanche-bulletins.json"))
    args = p.parse_args(argv)
    with open(args.config, encoding="utf-8") as f:
        fetch = Fetcher(json.load(f).get("settings", {}))
    changed = [file for file, service in OUTLINES.items() if update(file, service, args.out, fetch, args.today)]
    log(f"{len(changed)} of {len(OUTLINES)} outline files changed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
