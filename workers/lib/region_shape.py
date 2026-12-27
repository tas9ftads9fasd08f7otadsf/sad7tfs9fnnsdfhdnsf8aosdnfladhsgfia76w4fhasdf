"""The outline a region's tiles are cut to."""

import json
import math

from shapely.geometry import shape
from shapely.ops import unary_union

# beyond the border, so neighbouring regions meet without a seam
MARGIN_M = 100


def region_polygon(path, margin_m=None):
    """The region polygon grown by its margin, and that margin in metres."""
    with open(path) as f:
        data = json.load(f)
    if data.get("type") == "FeatureCollection":
        feats = data.get("features") or []
    elif data.get("type") == "Feature":
        feats = [data]
    else:
        feats = [{"geometry": data}]
    # a published region.geojson also holds the outside
    kinds = {(f.get("properties") or {}).get("kind") for f in feats}
    own = [f for f in feats if (f.get("properties") or {}).get("kind") in ("outline", "hranica")]
    if not own:
        own = [f for f in feats if (f.get("properties") or {}).get("kind") not in ("outside", "mimo")]
    if not own:
        raise SystemExit(f"{path}: no region polygon in it (kinds {sorted(map(str, kinds))})")
    polygon = unary_union([shape(f["geometry"]).buffer(0) for f in own])
    if margin_m is None:
        # a cut-out with no neighbour says 0 in its own outline
        margin_m = (own[0].get("properties") or {}).get("margin_m", MARGIN_M)
    lat = polygon.centroid.y
    grown = polygon.buffer(margin_m / (111_320 * math.cos(math.radians(lat)))) if margin_m else polygon
    return grown, margin_m
