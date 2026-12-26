#!/usr/bin/env python3
"""Refuses heights that miss places of known height, or contours that miss the terrain.

check-heights.py --tif out/N49E021.tif …              the DMR 5.0 tiles
check-heights.py --pmtiles terrain.pmtiles [--poly region.geojson]
check-heights.py --pmtiles terrain.pmtiles --contours contours.pmtiles
"""

import argparse
import gzip
import io
import json
import math
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TOLERANCE = 10.0
ZOOM = 13


def known(path=os.path.join(ROOT, "config", "known-heights.json")):
    with open(path, encoding="utf-8") as file:
        return json.load(file)


def misses(points, sample):
    """(checked, missed) of the points `sample(point)` has a height for."""
    checked, missed = [], []
    for point in points:
        height = sample(point)
        if height is None:
            continue
        checked.append(point["name"])
        off = height - point["height"]
        if abs(off) > point.get("tolerance", TOLERANCE):
            missed.append(f"{point['name']}: {height:.0f} m, is {point['height']} m ({off:+.0f} m)")
    return checked, missed


def tile_of(lon, lat, zoom):
    n = 2**zoom
    x = (lon + 180) / 360 * n
    y = (1 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2 * n
    return x, y


def terrarium(rgb):
    return rgb[0] * 256 + rgb[1] + rgb[2] / 256 - 32768


def tif_sample(files):
    def sample(point):
        for path in files:
            answer = subprocess.run(
                ["gdallocationinfo", "-wgs84", "-valonly", path, str(point["lon"]), str(point["lat"])],
                capture_output=True,
                text=True,
            ).stdout.strip()
            # outside the file, or one of the nodata values
            if answer and -100 < float(answer) < 9000:
                return float(answer)
        return None

    return sample


class Terrain:
    def __init__(self, path):
        from pmtiles.reader import MmapSource, Reader

        self.file = open(path, "rb")
        self.reader = Reader(MmapSource(self.file))
        self.zoom = min(ZOOM, self.reader.header()["max_zoom"])
        self.tiles = {}

    def at(self, lon, lat):
        from PIL import Image

        fx, fy = tile_of(lon, lat, self.zoom)
        key = (int(fx), int(fy))
        if key not in self.tiles:
            data = self.reader.get(self.zoom, *key)
            self.tiles[key] = Image.open(io.BytesIO(data)).convert("RGB") if data else None
        image = self.tiles[key]
        if image is None:
            return None
        width, height = image.size
        return terrarium(image.getpixel((int((fx % 1) * width), int((fy % 1) * height))))


def contour_offsets(contours, terrain, points):
    """Each contour vertex's `ele` less the terrain under it, around the known points."""
    import mapbox_vector_tile
    from pmtiles.reader import MmapSource, Reader

    with open(contours, "rb") as file:
        reader = Reader(MmapSource(file))
        zoom = min(14, reader.header()["max_zoom"])
        for point in points:
            fx, fy = tile_of(point["lon"], point["lat"], zoom)
            data = reader.get(zoom, int(fx), int(fy))
            if not data:
                continue
            if data[:2] == b"\x1f\x8b":
                data = gzip.decompress(data)
            decoded = mapbox_vector_tile.decode(data, default_options={"y_coord_down": True})
            for layer in decoded.values():
                for feature in layer["features"]:
                    ele = feature["properties"].get("ele")
                    if ele is None:
                        continue
                    for x, y in vertices(feature["geometry"])[::5]:
                        if 0 <= x < layer["extent"] and 0 <= y < layer["extent"]:
                            gx = (int(fx) + x / layer["extent"]) / 2**zoom
                            gy = (int(fy) + y / layer["extent"]) / 2**zoom
                            lat = math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * gy))))
                            height = terrain.at(gx * 360 - 180, lat)
                            if height is not None:
                                yield float(ele) - height


def vertices(geometry):
    found = geometry["coordinates"]
    while found and isinstance(found[0][0], list):
        found = [pair for part in found for pair in part]
    return found


def inside_polygon(path, points):
    import importlib.util

    spec = importlib.util.spec_from_file_location("region_mask", os.path.join(ROOT, "workers/lib/region-mask.py"))
    mask = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mask)
    rings = mask.rings_from_geojson(path)
    return [point for point in points if mask.inside(rings, point["lon"], point["lat"])]


def main(argv):
    parser = argparse.ArgumentParser()
    parser.add_argument("--tif", nargs="+")
    parser.add_argument("--pmtiles")
    parser.add_argument("--contours")
    parser.add_argument("--poly")
    args = parser.parse_args(argv)
    points = known()
    if args.poly and os.path.getsize(args.poly):
        points = inside_polygon(args.poly, points)
    if args.contours:
        offsets = sorted(contour_offsets(args.contours, Terrain(args.pmtiles), points))
        if not offsets:
            print("::warning::no contour near a known point – the contours are unchecked")
            return 0
        middle = offsets[len(offsets) // 2]
        print(f"contours against the terrain: median {middle:+.1f} m over {len(offsets)} vertices")
        return 1 if abs(middle) > TOLERANCE else 0
    if args.tif:
        sample = tif_sample(args.tif)
    else:
        terrain = Terrain(args.pmtiles)

        def sample(point):
            height = terrain.at(point["lon"], point["lat"])
            return height if height is None or height > -100 else None

    checked, missed = misses(points, sample)
    if checked:
        print(f"known heights checked: {', '.join(checked)}")
    else:
        # a wrong datum in a new country would otherwise pass in silence
        print("::warning::no place of known height in this area – add one to config/known-heights.json, unchecked now")
    for line in missed:
        print(f"::error::heights miss a known place – {line}")
    return 1 if missed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
