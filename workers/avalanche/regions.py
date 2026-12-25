#!/usr/bin/env python3
"""Outlines of the avalanche regions the EAWS repository lacks, in its shape, for the app.

each service in OUTLINES
  → its own answer, read into one MultiPolygon per region   named as its bulletins name it
  → avalanche-regions/<file>_micro-regions.geojson.json       EAWS's shape: id, start_date, end_date
  → a region redrawn or gone ends on the day, a new drawing starts on it
  → written only when an outline changed

--continents: then every provider's outlines, one file a continent
  → the EAWS repository's archive and the files above     an own outline beats EAWS on an id
  → ended over a year ago left out, thinned to ~20 m
  → avalanche/<continent>/regions.geojson.json and avalanche/index.json, for continents
    with a bulletin service; one losing over 10 % of its regions is left as it was

--zones=…: the daily run, from the map layer collect.py has just read its bulletins from
  → colorado's zones, drawn anew with each forecast, into the US file and north-america

python3 workers/avalanche/regions.py [--continents] [--out=…] [--avalanche=…] [--today=YYYY-MM-DD]
"""

import argparse
import datetime
import glob
import hashlib
import io
import json
import math
import os
import re
import sys
import tarfile

from avcan import AVCAN_SUBREGIONS, avcan_region
from collect import Fetcher, log
from continents import UnknownCountry, continent_of, continents
from mapped import NZAA_REGIONS, nac_region, nzaa_region

_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
# a region seen for the first time was drawn on a day we cannot know
FIRST = "2000-01-01"
DIGITS = 6
# one request for the whole folder: GitLab limits file by file after about thirty
EAWS_ARCHIVE = "https://gitlab.com/eaws/eaws-regions/-/archive/master/eaws-regions-master.tar.gz?path=public"
# meteomont rates whole italian regions, which eaws draws beside its micro regions, not among them;
# so does the polish tatra service, whose region eaws split in two
EAWS_MEMBER = re.compile(
    r"/public/(?:micro-regions/[^/]+_micro-regions|outline/(?:IT-(?:42|45|52|65|77)|PL-12)_outline)\.geojson\.json$"
)
# swedish areas eaws has not drawn yet, taken from the service that rates them
SE_AREAS = {24}
SE_PUBLISHED = (
    "https://nvgis.naturvardsverket.se/geoserver/lavinprognoser/ows?service=WFS&version=1.0.0"
    "&request=GetFeature&typeName=lavinprognoser:published_forecasts&outputformat=application/json"
    "&srsName=EPSG:4326&viewparams=lang:sv;"
)
# colorado numbers its zones anew with each forecast, so the weekly run never has them
ZONES = "US-CAIC-"
# days an ended zone is kept for a bulletin still in a phone, lest the file grow by ten a day
ZONE_DAYS = 7
# rated, with no official outline to read: never draw or guess a border
MISSING = {
    "CZ-07": "eaws has no beskydy and the czech mountain rescue publishes no border",
    "IS-EY": "neither eaws nor the icelandic met office publishes its border",
}
# degrees, about 20 m: the app thins to that anyway
TOLERANCE = 0.0002
# metres past its border on every side, so a slope on the border falls in both regions
MARGIN = 200
# metres in a degree of latitude, and of longitude at the equator
DEGREE = 111_320
PLACES = 5
MOST_LOST = 0.1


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


def avalanche_canada(data):
    """Avalanche Canada's sub-regions, the parts its daily forecast areas are made of."""
    root = json.loads(data)
    items = root.get("features") if isinstance(root, dict) else None
    found = {}
    for item in items if isinstance(items, list) else []:
        props = item.get("properties") if isinstance(item, dict) else None
        rid = avcan_region(props.get("id")) if isinstance(props, dict) else None
        geometry = multipolygon(item.get("geometry")) if rid else None
        if geometry:
            found[rid] = geometry
    if not found:
        raise RegionsError("no sub-region with an id and a polygon")
    return found


def naturvardsverket(data):
    """The Swedish areas of SE_AREAS from the published forecasts' own polygons."""
    root = json.loads(data)
    if not isinstance(root, dict) or not isinstance(root.get("features"), list):
        raise RegionsError("not a FeatureCollection")
    found = {}
    for feature in root["features"]:
        props = feature.get("properties") if isinstance(feature, dict) else None
        area = props.get("area_id") if isinstance(props, dict) else None
        geometry = multipolygon(feature.get("geometry")) if area in SE_AREAS else None
        if geometry:
            found[f"SE-{area:02d}"] = geometry
    if not found:
        raise RegionsError("none of the areas with a polygon")
    return found


OUTLINES = {
    "GE": {"url": "https://avalanche.ge/api/v1/regions", "read": avalanche_ge},
    "US": {"url": "https://api.avalanche.org/v2/public/products/map-layer", "read": avalanche_org},
    "NZ": {"url": "https://www.avalanche.net.nz/api/region", "read": avalanche_net_nz},
    "CA": {"url": AVCAN_SUBREGIONS, "read": avalanche_canada},
    "SE": {"url": SE_PUBLISHED, "read": naturvardsverket},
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


def eaws_features(data):
    """Every feature of the EAWS archive's outline files."""
    found = []
    try:
        with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as archive:
            for member in sorted(archive.getmembers(), key=lambda m: m.name):
                if member.isfile() and EAWS_MEMBER.search(member.name):
                    found += json.load(archive.extractfile(member))["features"]
    except (tarfile.TarError, EOFError, KeyError, TypeError) as exc:
        raise RegionsError(f"not the EAWS archive: {exc!r}") from exc
    if not found:
        raise RegionsError("the archive holds no outline")
    return found


def own_features(folder):
    """Every feature of the outlines kept in the repo, written by a service or drawn by hand."""
    paths = sorted(glob.glob(path_of(folder, "*")))
    return [feature for path in paths for feature in existing(path)]


def combined(eaws, own):
    """Both sets; where they share an id, the service's own outline is the only one."""
    mine = {f["properties"]["id"] for f in own}
    for rid in sorted(mine & {f["properties"].get("id") for f in eaws}):
        log(f"::warning::avalanche region {rid}: in EAWS and drawn by its service, the service's kept")
    return own + [f for f in eaws if f["properties"].get("id") not in mine]


def year_before(today):
    day = datetime.date.fromisoformat(today)
    try:
        return day.replace(year=day.year - 1).isoformat()
    except ValueError:
        return day.replace(year=day.year - 1, day=28).isoformat()


def recent(features, today):
    """Without the features that ended over a year ago, whose bulletins the app no longer gets."""
    cut = year_before(today)
    return [f for f in features if not f["properties"].get("end_date") or f["properties"]["end_date"] >= cut]


def current_ids(features, today):
    return {
        f["properties"]["id"]
        for f in features
        if not f["properties"].get("end_date") or f["properties"]["end_date"] > today
    }


def _ring(points):
    out = []
    for x, y in points:
        point = [round(x, PLACES), round(y, PLACES)]
        if not out or out[-1] != point:
            out.append(point)
    return out


def _rounded(polygons):
    out = []
    for polygon in polygons:
        rings = [_ring(ring) for ring in polygon]
        if rings and len(rings[0]) >= 4:
            out.append([rings[0]] + [ring for ring in rings[1:] if len(ring) >= 4])
    return out


def widened(polygons):
    """The shape MARGIN metres wider on every side, in metres about its own latitude; None if broken."""
    from shapely import affinity  # noqa: PLC0415

    if polygons.is_empty:
        return None
    centre = polygons.centroid
    across = DEGREE * math.cos(math.radians(centre.y))
    metres = affinity.affine_transform(polygons, [across, 0, 0, DEGREE, -centre.x * across, -centre.y * DEGREE])
    # square corners, no longer than twice MARGIN: an arc's points would cost Europe a third more
    wide = metres.buffer(MARGIN, join_style="mitre", mitre_limit=2)
    if wide.is_empty:
        return None
    return affinity.affine_transform(wide, [1 / across, 0, 0, 1 / DEGREE, centre.x, centre.y])


def thinned(geometry):
    """A MultiPolygon MARGIN wider, thinned without breaking a ring, to PLACES decimals; else None."""
    # only the weekly run installs it
    from shapely.geometry import mapping, shape  # noqa: PLC0415

    whole = multipolygon(geometry)
    # a speck below the rounding goes before it is widened, never drawn as a blob
    kept = _rounded(whole["coordinates"]) if whole else []
    if not kept:
        return None
    base = {"type": "MultiPolygon", "coordinates": kept}
    wide = widened(shape(base))
    thin = multipolygon(mapping(wide.simplify(TOLERANCE, preserve_topology=True))) if wide else None
    polygons = _rounded((thin or base)["coordinates"]) or kept
    return {"type": "MultiPolygon", "coordinates": polygons}


def published(feature):
    """The feature as the continent's file holds it, or None without an id and a polygon."""
    props = feature.get("properties") or {}
    geometry = thinned(feature.get("geometry"))
    if not isinstance(props.get("id"), str) or not geometry:
        log(f"::warning::avalanche region {props.get('id')}: no id or no polygon, left out")
        return None
    kept = {key: props.get(key) for key in ("id", "start_date", "end_date")}
    return {"type": "Feature", "properties": kept, "geometry": geometry}


def by_continent(features):
    found = {}
    for feature in features:
        found.setdefault(continent_of(feature["properties"]["id"]), []).append(feature)
    for held in found.values():
        held.sort(key=lambda f: (f["properties"]["id"], f["properties"]["start_date"] or ""))
    return found


def served(sources):
    """Each continent with a bulletin service: its countries and providers."""
    found = {}
    for source in sources:
        # collect.py leaves such a source out, so no bulletin of it is offered
        if source.get("awaits"):
            continue
        provider = {
            "name": source["provider"],
            "website": source.get("website"),
            "licence": source.get("licence"),
        }
        for country in source["countries"]:
            held = found.setdefault(continent_of(country), {"countries": set(), "providers": []})
            held["countries"].add(country)
            if provider not in held["providers"]:
                held["providers"].append(provider)
    return {
        key: {
            "countries": sorted(found[key]["countries"]),
            "providers": sorted(found[key]["providers"], key=lambda p: p["name"]),
        }
        for key in continents()
        if key in found
    }


def write_if_changed(path, text):
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            if f.read() == text:
                return False
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    return True


def continent_file(folder, key):
    return os.path.join(folder, key, "regions.geojson.json")


def write_index(folder, services, today, now):
    """`index.json` from the files on disk, so a continent left as it was keeps its sha256."""
    entries = []
    for key, service in services.items():
        path = continent_file(folder, key)
        if not os.path.exists(path):
            continue
        with open(path, "rb") as f:
            data = f.read()
        entries.append(
            {
                "key": key,
                **service,
                "regions": len(current_ids(json.loads(data)["features"], today)),
                "outlines": {
                    "path": f"{key}/regions.geojson.json",
                    "size": len(data),
                    "sha256": hashlib.sha256(data).hexdigest(),
                },
            }
        )
    path = os.path.join(folder, "index.json")
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            before = json.load(f)
        if before.get("continents") == entries:
            return False
    index = {"version": 1, "generatedAt": now, "continents": entries}
    return write_if_changed(path, json.dumps(index, ensure_ascii=False, indent=2) + "\n")


def publish(features, sources, folder, today, now):
    """Write each served continent's outlines and the index; its rows, and whether all were written."""
    services = served(sources)
    found = by_continent([p for p in map(published, recent(features, today)) if p])
    rows, sound = [], True
    for key in services:
        path = continent_file(folder, key)
        before = current_ids(existing(path), today)
        after = current_ids(found.get(key, []), today)
        if before and len(before) - len(after) > MOST_LOST * len(before):
            log(f"::error::avalanche regions {key}: {len(before)} → {len(after)} regions, file left as it was")
            sound = False
            after = before
        else:
            write_if_changed(path, dumps(found.get(key, [])))
        rows.append(
            {
                "continent": key,
                "regions": len(after),
                "added": len(after - before),
                "ended": len(before - after),
                "size": os.path.getsize(path) if os.path.exists(path) else 0,
            }
        )
    write_index(folder, services, today, now)
    return rows, sound


def summary(rows):
    lines = ["| continent | regions | added | ended | bytes |", "|---|---:|---:|---:|---:|"]
    lines += [f"| {r['continent']} | {r['regions']} | {r['added']} | {r['ended']} | {r['size']} |" for r in rows]
    return "\n".join(lines)


def zoned(features, drawn, today):
    """The file's features with today's zones, other centres' outlines as they were."""
    mine = [f for f in features if f["properties"]["id"].startswith(ZONES)]
    others = [f for f in features if not f["properties"]["id"].startswith(ZONES)]
    cut = (datetime.date.fromisoformat(today) - datetime.timedelta(days=ZONE_DAYS)).isoformat()
    held = merged(mine, {rid: g for rid, g in drawn.items() if rid.startswith(ZONES)}, today)
    kept = [f for f in held if not f["properties"]["end_date"] or f["properties"]["end_date"] >= cut]
    return sorted(others + kept, key=lambda f: (f["properties"]["id"], f["properties"]["start_date"]))


def zones_run(config, args):
    """0 once the US file and north-america hold the zones of the given map layer."""
    try:
        with open(args.zones, "rb") as f:
            drawn = avalanche_org(f.read())
        if not any(rid.startswith(ZONES) for rid in drawn):
            log("avalanche zones: none drawn today, the files are left as they were")
            return 0
        path = path_of(args.out, "US")
        text = dumps(zoned(existing(path), drawn, args.today))
        if not write_if_changed(path, text):
            return 0
        # no eaws outline lies there, so the services' own files are the whole continent
        services = served(config["sources"])
        found = by_continent([p for p in map(published, recent(own_features(args.out), args.today)) if p])
        write_if_changed(continent_file(args.avalanche, "north-america"), dumps(found.get("north-america", [])))
        now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        write_index(args.avalanche, services, args.today, now)
    except (OSError, ValueError, RegionsError, UnknownCountry) as exc:
        log(f"::warning::avalanche zones: {str(exc)[:300]}")
        return 1
    return 0


def continents_run(config, fetch, args):
    """0 when every continent was written; an unreadable source or unknown country writes none."""
    try:
        features = combined(eaws_features(fetch(EAWS_ARCHIVE)), own_features(args.out))
        now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        rows, sound = publish(features, config["sources"], args.avalanche, args.today, now)
    except (OSError, ValueError, RegionsError, UnknownCountry) as exc:
        log(f"::error::avalanche regions by continent: {str(exc)[:300]}")
        return 1
    table = summary(rows)
    log(table)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            f.write("### Avalanche regions by continent\n\n" + table + "\n")
    return 0 if sound else 1


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--out", default=os.path.join(_ROOT, "avalanche-regions"))
    p.add_argument("--continents", action="store_true")
    p.add_argument("--zones", help="the NAC map layer collect.py kept")
    p.add_argument("--avalanche", default=os.path.join(_ROOT, "avalanche"))
    p.add_argument("--today", default=datetime.datetime.now(datetime.timezone.utc).date().isoformat())
    p.add_argument("--config", default=os.path.join(_ROOT, "config", "avalanche-bulletins.json"))
    args = p.parse_args(argv)
    with open(args.config, encoding="utf-8") as f:
        config = json.load(f)
    if args.zones:
        return zones_run(config, args)
    fetch = Fetcher(config.get("settings", {}))
    changed = [file for file, service in OUTLINES.items() if update(file, service, args.out, fetch, args.today)]
    log(f"{len(changed)} of {len(OUTLINES)} outline files changed")
    return continents_run(config, fetch, args) if args.continents else 0


if __name__ == "__main__":
    sys.exit(main())
