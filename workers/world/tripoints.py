#!/usr/bin/env python3
"""Where three or more states meet, OSM's node in place of Natural Earth's guess (ADkB).

Natural Earth's borders end up to 2 km off the tri-points, so a downloaded region's
OSM borders met them nowhere. The vertices are looked up in Overpass a batch per query
and kept in `tripoints.json`, a cache of its own that each build adds to (651); `snap`
then moves each vertex onto OSM's node.
A point Overpass can't place keeps Natural Earth's position, with a warning.

    python3 workers/world/tripoints.py <ne_10m_admin_0_boundary_lines_land.geojson> \\
        --cache=data/world/tripoints/tripoints.json
"""

import argparse
import collections
import json
import math
import os
import sys
import time
import urllib.parse
import urllib.request

# 651: overpass-api.de answered 502 for most of run 47662948999; the others stand in.
# 653: in run 47669732191 kumi and private.coffee had lost their database; mail.ru answered
MIRRORS = tuple(
    os.environ.get(
        "OVERPASS",
        "https://maps.mail.ru/osm/tools/overpass/api/interpreter "
        "https://overpass-api.de/api/interpreter "
        "https://overpass.kumi.systems/api/interpreter "
        "https://overpass.private.coffee/api/interpreter",
    ).split()
)
# Natural Earth is off by up to about 2 km; the wider look is for the few that are worse
RADII = (4000, 15000)
PLACES = 6
PAUSE = 2  # s between queries, as Overpass asks of scripts
# one query a point took run 47662948999's 45 minutes for 36 of 177 points
BATCH = 20
# a busy Overpass answers 502 for minutes (649); its waits double from 15 s
BACKOFF = (15, 30, 60, 120)
GIVE_UP = 3  # failed queries in a row: Overpass is down, the rest keep NE's
BUDGET = 90 * 60  # s the lookup may take in all before the build goes on; 653 177 at ~15 s


def key(point):
    return (round(point[0], PLACES), round(point[1], PLACES))


def parts(geometry):
    if geometry.get("type") == "LineString":
        return [geometry["coordinates"]]
    if geometry.get("type") == "MultiLineString":
        return geometry["coordinates"]
    return []


def junctions(features, iso3=None):
    """Each vertex three or more states share, with their ISO codes (Natural Earth's own: SDS)."""
    iso3 = iso3 or {}
    states = collections.defaultdict(set)
    for feature in features:
        p = feature.get("properties") or {}
        sides = {iso3.get(code, code) for code in (p.get("ADM0_A3_L"), p.get("ADM0_A3_R")) if code}
        for part in parts(feature.get("geometry") or {}):
            for point in part:
                states[key(point)] |= sides
    return sorted((point, sorted(found)) for point, found in states.items() if len(found) >= 3)


def metres(a, b):
    lat = math.radians((a[1] + b[1]) / 2)
    return math.hypot((a[0] - b[0]) * math.cos(lat), a[1] - b[1]) * 111_320


def query(points, radius):
    """State borders near any of `points`, each way followed by the states it bounds."""
    near = "".join(
        f'way(around:{radius},{lat},{lon})["boundary"="administrative"]["admin_level"="2"];' for lon, lat in points
    )
    return (
        f"[out:json][timeout:300];({near});"
        f"foreach->.w(.w out skel geom;"
        f'rel(bw.w)["boundary"="administrative"]["admin_level"="2"];out tags;);'
    )


def meeting(elements, least=3):
    """OSM nodes `least` or more states' borders share: id → (lon, lat, A3 codes)."""
    nodes = {}
    way = None
    for element in elements:
        if element["type"] == "way":
            way = element
            continue
        if element["type"] != "relation" or way is None:
            continue
        tags = element.get("tags") or {}
        # unions and old states share the ways too, but carry no code
        state = tags.get("ISO3166-1:alpha3") or tags.get("ISO3166-1")
        if not state:
            continue
        for node, at in zip(way.get("nodes") or [], way.get("geometry") or []):
            entry = nodes.setdefault(node, [at["lon"], at["lat"], set()])
            entry[2].add(state)
    return {node: (lon, lat, states) for node, (lon, lat, states) in nodes.items() if len(states) >= least}


def pick(point, states, found, within=math.inf):
    """The nearest node naming the same states; another one would join the wrong borders."""
    near = {n: v for n, v in found.items() if metres(point, v[:2]) <= within}
    same = {n: v for n, v in near.items() if set(states) <= v[2]}
    if not same and len(states) >= 4:
        # four states meet as two tri-points (Kazungula's are 150 m apart): the nearer stands in
        same = {n: v for n, v in near.items() if len(set(states) & v[2]) >= 3}
    if not same:
        return None
    node = min(same, key=lambda n: metres(point, same[n][:2]))
    return node, same[node]


_mirror = [0]  # the mirror that answered last is asked first


def fetch(text, mirrors=MIRRORS, urlopen=urllib.request.urlopen, sleep=time.sleep):
    """Overpass's elements from the first mirror that answers, or None when none did."""
    data = urllib.parse.urlencode({"data": text}).encode()
    for wait in (*BACKOFF, None):
        for step in range(len(mirrors)):
            at = (_mirror[0] + step) % len(mirrors)
            request = urllib.request.Request(mirrors[at], data=data, headers={"User-Agent": "maptiles-world-build"})
            try:
                with urlopen(request, timeout=360) as response:
                    answer = json.load(response)
                elements = answer["elements"]
                # out of memory or time, Overpass still answers 200, with what it had by then
                if "error" in answer.get("remark", ""):
                    raise ValueError(answer["remark"])
            except (OSError, ValueError, KeyError) as exc:
                print(f"  overpass {urllib.parse.urlsplit(mirrors[at]).netloc}: {exc}", file=sys.stderr)
                continue
            _mirror[0] = at
            return elements
        if wait is None:
            return None
        sleep(wait)
    return None


def keep(rows, cache):
    """Writes the table now, so a build cut short still hands its finds to the next."""
    os.makedirs(os.path.dirname(cache) or ".", exist_ok=True)
    with open(cache, "w", encoding="utf-8") as f:
        json.dump(sorted(rows.values(), key=lambda row: row["ne"]), f, indent=1)
        f.write("\n")


def why(point, states, elements, radius):
    """What OSM has around a point no node of its states joins, for the build's log."""
    near = {n: v for n, v in meeting(elements, least=1).items() if metres(point, v[:2]) <= radius}
    seen = sorted(set().union(*(v[2] for v in near.values())))
    pairs = [v for v in near.values() if len(set(states) & v[2]) >= 2]
    text = f"OSM names {', '.join(seen) or 'no state'} within {radius // 1000} km"
    if pairs:
        best = min(pairs, key=lambda v: metres(point, v[:2]))
        text += f"; {'-'.join(sorted(set(states) & best[2]))} meet {metres(point, best[:2]):.0f} m off"
    return text


def locate(batch, ask=fetch, pause=PAUSE, notes=None):
    """The OSM nodes found for `batch` (point → (node, lon, lat)), and whether Overpass answered all."""
    found = {}
    left = list(batch)
    for radius in RADII:
        if not left:
            break
        elements = ask(query([point for point, _ in left], radius))
        time.sleep(pause)
        if elements is None:
            return found, False
        nodes = meeting(elements)
        for point, states in left:
            hit = pick(point, states, nodes, within=radius)
            if hit:
                node, (lon, lat, _) = hit
                found[point] = (node, lon, lat)
        left = [(point, states) for point, states in left if point not in found]
    if notes is not None:
        for point, states in left:
            notes[point] = why(point, states, elements, radius)
    return found, True


def table(features, cache, iso3=None, ask=fetch, pause=PAUSE, budget=BUDGET, clock=time.monotonic, batch=BATCH):
    """Natural Earth's vertex → OSM's, asking Overpass only for points the cache lacks."""
    rows = {}
    if os.path.isfile(cache):
        with open(cache, encoding="utf-8") as f:
            rows = {tuple(row["ne"]): row for row in json.load(f)}
    wanted = junctions(features, iso3)
    missing = [(p, s) for p, s in wanted if p not in rows]
    # west to east, so a batch's points are neighbours that share their borders' ways
    batches = [missing[i : i + batch] for i in range(0, len(missing), batch)]
    if missing:
        print(f"Tri-points: {len(wanted)}, {len(missing)} to look up in Overpass in {len(batches)} batches")
    failed = 0
    done = 0
    start = clock()
    for group in batches:
        if clock() - start > budget:
            print(
                f"::warning::The tri-point lookup took its {budget // 60} minutes; "
                f"{len(missing) - done} tri-points keep Natural Earth's place."
            )
            break
        if failed >= GIVE_UP:
            print(
                f"::warning::Overpass didn't answer {GIVE_UP} times in a row; "
                f"{len(missing) - done} tri-points keep Natural Earth's place."
            )
            break
        notes = {}
        found, asked = locate(group, ask, pause, notes)
        done += len(group)
        failed = 0 if found or asked else failed + 1
        for point, states in group:
            if point not in found and not asked:
                print(f"  {'-'.join(states)} at {point}: Overpass didn't answer, Natural Earth's place kept")
                continue
            if point not in found:
                print(
                    f"::warning::{'-'.join(states)} at {point}: no OSM node joins those states "
                    f"({notes.get(point, 'nothing asked')}), Natural Earth's place kept."
                )
                continue
            node, lon, lat = found[point]
            rows[point] = {"states": states, "ne": list(point), "osm": [lon, lat], "node": node}
            print(f"  [{done}/{len(missing)}] {'-'.join(states)}: {metres(point, (lon, lat)):.0f} m off")
        keep(rows, cache)
    keep(rows, cache)
    return {point: tuple(row["osm"]) for point, row in rows.items()}


def snap(features, places):
    """Every vertex `places` names moves onto OSM's node; returns how many moved."""
    moved = 0
    for feature in features:
        for part in parts(feature.get("geometry") or {}):
            for i, point in enumerate(part):
                target = places.get(key(point))
                if target:
                    part[i] = [target[0], target[1]]
                    moved += 1
    return moved


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("lines", help="Natural Earth's ne_10m_admin_0_boundary_lines_land.geojson")
    ap.add_argument("--cache", required=True, help="where the found tri-points are kept")
    args = ap.parse_args(argv)
    with open(args.lines, encoding="utf-8") as f:
        features = json.load(f)["features"]
    places = table(features, args.cache)
    print(f"{len(places)} of {len(junctions(features))} tri-points placed on OSM's nodes")
    return 0


if __name__ == "__main__":
    sys.exit(main())
