"""The outlines the ranges are cut by, whole for a build and thinned for the catalog."""

import json
import math
import os

FOLDER = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "outlines")
# a shape on a map of a whole country; every phone loads the catalog
MOST_POINTS = 300


def read(key, folder=FOLDER):
    """The range's outline as MultiPolygon coordinates, or None for its box."""
    path = os.path.join(folder, f"{key}.geojson")
    if not os.path.isfile(path):
        return None
    with open(path, encoding="utf-8") as f:
        geoms = [feat["geometry"] for feat in json.load(f)["features"]]
    return [poly for g in geoms for poly in ([g["coordinates"]] if g["type"] == "Polygon" else g["coordinates"])]


def _off(point, a, b, squeeze):
    """How far `point` lies from the line `a`–`b`, in degrees of latitude."""
    px, py, ax, ay, bx, by = (
        point[0] * squeeze,
        point[1],
        a[0] * squeeze,
        a[1],
        b[0] * squeeze,
        b[1],
    )
    dx, dy = bx - ax, by - ay
    length = dx * dx + dy * dy
    t = min(1.0, max(0.0, ((px - ax) * dx + (py - ay) * dy) / length)) if length else 0.0
    return math.hypot(px - ax - t * dx, py - ay - t * dy)


def _thin(line, tolerance, squeeze):
    """Douglas–Peucker without recursion; both ends stay."""
    keep, todo = {0, len(line) - 1}, [(0, len(line) - 1)]
    while todo:
        first, last = todo.pop()
        if last - first < 2:
            continue
        far = max(range(first + 1, last), key=lambda i: _off(line[i], line[first], line[last], squeeze))
        if _off(line[far], line[first], line[last], squeeze) > tolerance:
            keep.add(far)
            todo += [(first, far), (far, last)]
    return [line[i] for i in sorted(keep)]


def thin_ring(ring, tolerance):
    """The closed ring with fewer points, never under a triangle."""
    points = [[round(float(p[0]), 5), round(float(p[1]), 5)] for p in ring]
    if points[0] != points[-1]:
        points.append(points[0])
    if tolerance <= 0 or len(points) <= 4:
        return points
    squeeze = math.cos(math.radians(points[0][1]))
    # its ends are one point, so it is thinned as two lines
    far = max(range(1, len(points) - 1), key=lambda i: _off(points[i], points[0], points[0], squeeze))
    thin = _thin(points[: far + 1], tolerance, squeeze)[:-1] + _thin(points[far:], tolerance, squeeze)
    return thin if len(thin) >= 4 else points


def thinned(polygons, most=MOST_POINTS):
    """The polygons in at most `most` points, as fine as that allows."""
    tolerance = 0.0
    while True:
        out = [[thin_ring(ring, tolerance) for ring in poly] for poly in polygons]
        # past a tenth of a degree the shape is gone; islands that small keep their triangles
        if sum(len(ring) for poly in out for ring in poly) <= most or tolerance > 0.1:
            return out
        tolerance = tolerance * 1.5 or 0.00005


def for_catalog(key, folder=FOLDER):
    """What the catalog lists of a range, under its key old or new; None for a box."""
    polygons = read(key.replace("_", "-"), folder)
    return thinned(polygons) if polygons else None
