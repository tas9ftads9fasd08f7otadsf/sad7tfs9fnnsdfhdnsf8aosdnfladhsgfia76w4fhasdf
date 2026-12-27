#!/usr/bin/env python3
"""The height model of a region's routing; with its bbox, the neighbours' met there: `dem-source.py <region> [bbox]`."""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "lib"))
import map_settings  # noqa: E402

FIELD = "routing_dem"
NEIGHBOURS = "routing_neighbours"
DEFAULT = "dmr5"


def dem_source(key, regions):
    """The region's own model, else its country's; empty = the build's default."""
    region = regions.get(key.partition("_test")[0]) or {}
    country = regions.get(region.get("country")) or {}
    return region.get(FIELD, country.get(FIELD, ""))


def abroad(key, bbox, regions):
    """The models of the neighbour countries whose box meets `bbox`."""
    region = regions.get(key.partition("_test")[0]) or {}
    country = regions.get(region.get("country")) or {}
    w, s, e, n = bbox
    met = []
    for neighbour in country.get(NEIGHBOURS, []):
        nw, ns, ne, nn = regions[neighbour]["bbox"]
        if w < ne and nw < e and s < nn and ns < n:
            met.append(dem_source(neighbour, regions) or DEFAULT)
    return met


if __name__ == "__main__":
    asked = sys.argv[1] if len(sys.argv) > 1 else ""
    if len(sys.argv) > 2:
        print(" ".join(abroad(asked, [float(v) for v in sys.argv[2].split(",")], map_settings.regions())))
    else:
        print(dem_source(asked, map_settings.regions()))
