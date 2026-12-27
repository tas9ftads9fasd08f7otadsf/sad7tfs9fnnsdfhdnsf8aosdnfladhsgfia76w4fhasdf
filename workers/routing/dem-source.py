#!/usr/bin/env python3
"""The height model of a region's routing, `routing_dem` in the settings: `dem-source.py <region>`."""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "lib"))
import map_settings  # noqa: E402

FIELD = "routing_dem"


def dem_source(key, regions):
    """The region's own model, else its country's; empty = the build's default."""
    region = regions.get(key.partition("_test")[0]) or {}
    country = regions.get(region.get("country")) or {}
    return region.get(FIELD, country.get(FIELD, ""))


if __name__ == "__main__":
    print(dem_source(sys.argv[1] if len(sys.argv) > 1 else "", map_settings.regions()))
