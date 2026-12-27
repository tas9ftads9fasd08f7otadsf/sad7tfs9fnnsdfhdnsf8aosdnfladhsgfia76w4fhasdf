#!/usr/bin/env python3
"""Marks municipalities whose settlement point carries their name, so the map writes it once.

`--region`: only a point the region keeps counts; a municipality it cuts gets a label inside.
"""

import argparse
import os
import sys
from pathlib import Path

import osmium

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "lib"))
from place_twins import bbox, twins  # noqa: E402

MUNICIPALITY = "8"
MARK = "named_by_place"
# the label of the part the region keeps, a node of its own (`range.yml`)
PART = "part_label"
KEPT = ("name", "name:en", "admin_level", "ref", "wikidata", "wikipedia")
# a smaller part has no room for a name
PART_KM2 = 0.25


class Collect(osmium.SimpleHandler):
    def __init__(self):
        super().__init__()
        self.points = []
        self.areas = []
        self.tags = {}
        self.rings = {}
        self.last_node = 0

    def node(self, n):
        self.last_node = max(self.last_node, n.id)
        if "place" in n.tags and n.location.valid():
            self.points.append((n.id, n.tags.get("name"), n.tags.get("wikidata"), n.location.lon, n.location.lat))

    def area(self, a):
        t = a.tags
        if t.get("boundary") != "administrative" or t.get("admin_level") != MUNICIPALITY:
            return
        # a military district is named as a district, its hamlet point only says "Záhorie"
        if t.get("landuse") == "military":
            return
        rings = [[(n.lon, n.lat) for n in outer if n.location.valid()] for outer in a.outer_rings()]
        ring = [point for outer in rings for point in outer]
        if ring:
            key = ("w" if a.from_way() else "r", a.orig_id())
            self.areas.append((key, t.get("name"), t.get("wikidata"), bbox(ring)))
            self.tags[key] = {k: t.get(k) for k in KEPT if t.get(k)}
            self.rings[key] = rings


class Write(osmium.SimpleHandler):
    def __init__(self, marked, writer, labels=()):
        super().__init__()
        self.marked = marked
        self.w = writer
        self.labels = list(labels)

    def flush(self):
        """The labels follow the last node: a PBF keeps its nodes before its ways."""
        for label in self.labels:
            self.w.add_node(label)
        self.labels = []

    def node(self, n):
        self.w.add_node(n)

    def way(self, w):
        self.flush()
        self.w.add_way(w.replace(tags={**dict(w.tags), MARK: "yes"}) if ("w", w.id) in self.marked else w)

    def relation(self, r):
        self.flush()
        self.w.add_relation(r.replace(tags={**dict(r.tags), MARK: "yes"}) if ("r", r.id) in self.marked else r)


def parts(rings, region):
    """`{key: (lon, lat)}` inside the region's part of each municipality it cuts."""
    from shapely.geometry import Polygon
    from shapely.ops import unary_union

    out = {}
    for key, outers in rings.items():
        whole = unary_union([Polygon(r).buffer(0) for r in outers if len(r) > 3])
        if whole.is_empty or region.contains(whole):
            continue
        part = whole.intersection(region)
        largest = max(getattr(part, "geoms", [part]), key=lambda g: g.area, default=None)
        if largest is None or km2(largest) < PART_KM2:
            continue
        inside = largest.representative_point()
        out[key] = (inside.x, inside.y)
    return out


def km2(polygon):
    import math

    return polygon.area * 111.32**2 * math.cos(math.radians(polygon.centroid.y)) if polygon.area else 0


def label(key, tags, lonlat, number):
    kind, osm_id = key
    return osmium.osm.mutable.Node(
        id=number,
        version=1,
        location=lonlat,
        tags={**tags, PART: "yes", "part_of_id": str(osm_id), "part_of_type": "way" if kind == "w" else "relation"},
    )


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pbf", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--region", help="the outline the tiles are cut to")
    a = ap.parse_args()

    seen = Collect()
    seen.apply_file(a.pbf, locations=True, idx="flex_mem")
    points, labels = seen.points, []
    if a.region:
        from region_shape import region_polygon
        from shapely.geometry import Point

        region = region_polygon(a.region)[0]
        points = [p for p in points if region.contains(Point(p[3], p[4]))]
    marked = set(twins(points, seen.areas))
    if a.region:
        own = parts({k: r for k, r in seen.rings.items() if k not in marked}, region)
        labels = [label(k, seen.tags[k], at, seen.last_node + i) for i, (k, at) in enumerate(sorted(own.items()), 1)]
        # its label elsewhere would be a second one, or cut away
        marked |= set(own)
    Path(a.out).unlink(missing_ok=True)
    writer = osmium.SimpleWriter(a.out)
    try:
        write = Write(marked, writer, labels)
        write.apply_file(a.pbf)
        write.flush()
    finally:
        writer.close()
    print(
        f"Municipalities: {len(seen.areas)}, {len(marked) - len(labels)} named by their settlement point, "
        f"{len(labels)} by a label in their part"
    )


if __name__ == "__main__":
    main()
