#!/usr/bin/env python3
"""How many percent of a region its height model must cover: `min-cover.py <region>`."""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "lib"))
import map_settings  # noqa: E402

FIELD = "dem_min_cover_pct"
DEFAULT = 95


def min_cover(key, regions):
    """The region's own share, else its country's, else the default; 0 = no model there."""
    region = regions.get(key.partition("_test")[0]) or {}
    country = regions.get(region.get("country")) or {}
    return region.get(FIELD, country.get(FIELD, DEFAULT))


if __name__ == "__main__":
    print(min_cover(sys.argv[1] if len(sys.argv) > 1 else "", map_settings.regions()))
