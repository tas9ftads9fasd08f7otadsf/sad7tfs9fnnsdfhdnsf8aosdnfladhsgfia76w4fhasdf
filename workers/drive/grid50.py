#!/usr/bin/env python3
"""The 50 km EPSG:3035 grid BEV tiles Austria by, which Europe's converted LiDAR shares; elsewhere
the same 50 km cells lie in a projection of that continent."""

import re
import subprocess

SIDE = 50_000
CRS = 3035
# a projection's false origin can leave a cell's corner negative
_NAME = re.compile(r"^(?P<prefix>.+)_CRS(?P<crs>\d+)RES50000mN(?P<n>-?\d+)E(?P<e>-?\d+)\.tif$")


def cell_name(prefix, n, e, crs=CRS):
    return f"{prefix}_CRS{crs}RES50000mN{n}E{e}.tif"


def parse(name):
    """`(prefix, north, east)` of a cell's file name in any CRS; anything else is an error."""
    hit = _NAME.match(name)
    if not hit:
        raise SystemExit(f'::error::"{name}" is no 50 km cell name.')
    return hit["prefix"], int(hit["n"]), int(hit["e"])


def expand(rows):
    """`{north: [(first east, last east)]}` → every cell's `(north, east)`, south to north, west to east."""
    return [(n, e) for n in sorted(rows) for first, last in rows[n] for e in range(first, last + 1, SIDE)]


def gdaltransform(points, src, dst):
    """Points from one EPSG code to another with GDAL, easting first."""
    text = "".join(f"{x} {y}\n" for x, y in points)
    out = subprocess.run(
        ["gdaltransform", "-s_srs", f"EPSG:{src}", "-t_srs", f"EPSG:{dst}", "-output_xy"],
        input=text,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.split()
    return [(float(out[i]), float(out[i + 1])) for i in range(0, len(out), 2)]


def crs_of(name):
    """The EPSG code of the projection a cell's name says it lies in."""
    parse(name)
    return int(_NAME.match(name)["crs"])


def envelope(n, e, epsg, buffer=0.0, transform=gdaltransform, grid=CRS):
    """The cell's extent in another CRS, its edges sampled since a projected square bends there."""
    steps = [i * SIDE / 8 for i in range(9)]
    edge = (
        [(e + s, n) for s in steps]
        + [(e + s, n + SIDE) for s in steps]
        + [(e, n + s) for s in steps]
        + [(e + SIDE, n + s) for s in steps]
    )
    pts = transform(edge, grid, epsg)
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    return (min(xs) - buffer, min(ys) - buffer, max(xs) + buffer, max(ys) + buffer)


def intersects(a, b):
    """Do two `(x0, y0, x1, y1)` boxes overlap with some area?"""
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]
