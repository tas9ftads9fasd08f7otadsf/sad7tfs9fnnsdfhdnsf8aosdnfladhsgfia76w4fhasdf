#!/usr/bin/env python3
"""Add each protected and military area's border as a line running clockwise around it."""

import argparse
import gzip
import importlib.util
import math
import os
import sys
from collections import defaultdict

import mapbox_vector_tile
from pmtiles.reader import MmapSource, Reader, all_tiles
from pmtiles.tile import Compression, zxy_to_tileid
from pmtiles.writer import Writer
from shapely.affinity import translate
from shapely.geometry import LineString, MultiLineString, box, shape
from shapely.geometry.polygon import orient
from shapely.ops import unary_union

_spec = importlib.util.spec_from_file_location(
    "lift", os.path.join(os.path.dirname(os.path.abspath(__file__)), "lift-landcover.py")
)
lift = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(lift)

# (source layer, the classes taken or None for all, border layer, whether it has name lines)
RULES = [("park", None, "park_border", True), ("landuse", {"military"}, "military_border", False)]
# the style's band is wider than the base map's 8 px buffer, so its line reaches further
BUFFER_PX = 32
# a translucent band folds over itself, a dark wedge, where the border bends tighter than
# its width; every bend is rounded to this radius in px, a strip narrower than twice it goes
BAND_ROUND_PX = 12
# the classes the style draws a band for, by substring as `PARK_LANDSCAPE_CLASSES` in themes.js
BANDED = [
    "national_park",
    "národný_park",
    "národní_park",
    "krajinná_oblasť",
    "krajinná_oblast",
    "park_narodowy",
    "park_krajobrazowy",
    "nationalpark",
]
SIMPLIFY_PX = 2
# a name along the border bends at every kink and isn't placed; a straighter line, marked
# `label`, carries it in the same layer, which the packages already split
LABEL_SHAPE = (12, 4, 16)
TILE_PX = 512
# Planetiler names an area by `protect_class` first, so a CHKO comes as `conservation`
# and a buffer zone as `national_park`; the title its name starts with tells them apart
TITLES = {
    "chránená krajinná oblasť": "chránená_krajinná_oblasť",
    "chko": "chránená_krajinná_oblasť",
    "chráněná krajinná oblast": "chráněná_krajinná_oblast",
    "park krajobrazowy": "park_krajobrazowy",
    "ochranné pásmo": "ochranné_pásmo",
}


def border_class(props):
    """The border's class: the title the area's name starts with, else the area's class."""
    name = " ".join(str(props.get("name") or "").lower().split())
    for title, cls in TITLES.items():
        if name.startswith(title + " "):
            return cls
    return props.get("class", "")


def border_properties(props):
    """The border's class and the area's names, which the style writes along the band."""
    names = {k: v for k, v in props.items() if k == "name" or k.startswith("name:")}
    return {"class": border_class(props), **names}


def areas(reader, gz, z, x, y, source, classes):
    """The tile's areas of `source` as `{id: (properties, polygon in tile units, extent)}`."""
    data = reader.get(z, x, y)
    if not data:
        return {}
    raw = gzip.decompress(data) if gz else data
    _, own = lift.split(raw, source)
    if not own:
        return {}
    layer = mapbox_vector_tile.decode(own, default_options={"y_coord_down": True})[source]
    out = {}
    for f in layer["features"]:
        if f.get("id") is None or not f["geometry"]["type"].endswith("Polygon"):
            continue
        if classes is not None and f["properties"].get("class") not in classes:
            continue
        out[f["id"]] = (f["properties"], shape(f["geometry"]).buffer(0), layer.get("extent", 4096))
    return out


def lines(geom):
    if isinstance(geom, LineString):
        return [geom]
    return [g for part in getattr(geom, "geoms", []) for g in lines(part)]


def rounded(coords, rounds, reach):
    """A closed ring with its corners cut `rounds` times, each at most `reach` deep."""
    pts = list(coords)[:-1]
    for _ in range(rounds):
        out = []
        for (ax, ay), (bx, by) in zip(pts, pts[1:] + pts[:1]):
            # Chaikin's quarter, but a long edge would pull the corner far off the border
            t = min(0.25, reach / max(math.hypot(bx - ax, by - ay), 1e-9))
            out += [(ax + t * (bx - ax), ay + t * (by - ay)), (bx - t * (bx - ax), by - t * (by - ay))]
        pts = out
    return pts + pts[:1]


def banded(cls):
    """Whether the style draws a band inside an area of class `cls`."""
    return any(b in cls for b in BANDED)


def opened(polygon, extent, radius_px=BAND_ROUND_PX):
    """`polygon` with every bend rounded to `radius_px`, so a band inside never folds."""
    px = extent / TILE_PX
    simple = polygon.simplify(SIMPLIFY_PX * px, preserve_topology=True)
    r = radius_px * px
    # opening rounds the bends around the area, closing those into it, where joins overlap
    rounded_area = simple.buffer(-r, quad_segs=8).buffer(2 * r, quad_segs=8).buffer(-r, quad_segs=8)
    # an area thinner than the band everywhere keeps its own border, not none
    return rounded_area if not rounded_area.is_empty else simple


def border(polygon, extent, shape=(SIMPLIFY_PX, 0, 0)):
    """Rings of `polygon` around the tile, clockwise on screen, so the area is on their right."""
    simplify_px, rounds, cut_px = shape
    px = extent / TILE_PX
    reach = BUFFER_PX * px
    window = box(-reach, -reach, extent + reach, extent + reach)
    rings = []
    smooth = polygon.simplify(simplify_px * px, preserve_topology=True)
    for part in lift.polygons(smooth):
        # y points down: shapely's counter-clockwise exterior is clockwise on screen
        p = orient(part, 1.0)
        rings += [LineString(rounded(r.coords, rounds, cut_px * px)) for r in [p.exterior, *p.interiors]]
    kept = [seg for ring in rings for seg in lines(ring.intersection(window)) if seg.length > 0]
    return MultiLineString(kept) if kept else None


class Borders:
    def __init__(self, reader, gz, source, classes, name, labelled):
        self.reader, self.gz = reader, gz
        self.source, self.classes, self.name, self.labelled = source, classes, name, labelled
        self.memo = {}

    def areas(self, z, x, y):
        if (z, x, y) not in self.memo:
            self.memo[(z, x, y)] = areas(self.reader, self.gz, z, x, y, self.source, self.classes)
        return self.memo[(z, x, y)]

    def layer(self, z, x, y):
        own = self.areas(z, x, y)
        if not own:
            return b""
        extent = next(iter(own.values()))[2]
        parts = defaultdict(list)
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for fid, (_, geom, ext) in self.areas(z, x + dx, y + dy).items():
                    if fid in own and ext == extent:
                        parts[fid].append(translate(geom, dx * extent, dy * extent))
        features = []
        for fid, pieces in parts.items():
            # the neighbours' buffers overlap; their union is the area without the cut edges
            area = unary_union(pieces)
            props = border_properties(own[fid][0])
            line = border(opened(area, extent), extent, (0, 0, 0)) if banded(props["class"]) else border(area, extent)
            if line is not None:
                features.append({"geometry": line, "id": fid, "properties": props})
            straight = border(area, extent, LABEL_SHAPE) if self.labelled and props.get("name") else None
            if straight is not None:
                features.append({"geometry": straight, "id": fid, "properties": {**props, "label": 1}})
        if not features:
            return b""
        return mapbox_vector_tile.encode(
            [{"name": self.name, "features": features}], default_options={"extents": extent, "y_coord_down": True}
        )


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("archive")
    ap.add_argument("--from-z", type=int, default=11)
    args = ap.parse_args()
    tmp = args.archive + ".borders"
    added = 0
    with open(args.archive, "rb") as src:
        reader = Reader(MmapSource(src))
        header, metadata = reader.header(), reader.metadata()
        gz = header["tile_compression"] == Compression.GZIP
        borders = [Borders(reader, gz, *rule) for rule in RULES]
        with open(tmp, "wb") as dst:
            writer = Writer(dst)
            for (z, x, y), data in sorted(all_tiles(reader.get_bytes), key=lambda t: zxy_to_tileid(*t[0])):
                if z >= args.from_z:
                    raw = gzip.decompress(data) if gz else data
                    for b in borders:
                        raw, _ = lift.split(raw, b.name)
                    extra = b"".join(b.layer(z, x, y) for b in borders)
                    if extra:
                        # mtime=0, or equal tiles hash apart and lose deduplication
                        data = gzip.compress(raw + extra, 9, mtime=0) if gz else raw + extra
                        added += 1
                writer.write_tile(zxy_to_tileid(z, x, y), data)
            layers = metadata.get("vector_layers")
            for b in borders:
                if isinstance(layers, list) and not any(v.get("id") == b.name for v in layers):
                    layers.append(
                        {
                            "id": b.name,
                            "fields": {"class": "String", "name": "String", "label": "Number"},
                            "minzoom": args.from_z,
                            "maxzoom": header["max_zoom"],
                        }
                    )
            writer.finalize(header, metadata)
    os.replace(tmp, args.archive)
    print(f"{args.archive}: area borders in {added} tiles from z{args.from_z}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
