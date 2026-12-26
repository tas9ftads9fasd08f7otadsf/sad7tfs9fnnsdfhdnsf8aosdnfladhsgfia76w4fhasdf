"""Which regions of a country have published rocks, as the catalog says."""

import os
import re

CATALOG = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "maps.json")
SUFFIX = "-rocks.pmtiles"


def children(regions, region):
    """The regions cut from `region`."""
    return sorted(k for k, r in regions.items() if region and (r.get("osmfr") or {}).get("parent") == region)


def published(maps, regions, region):
    """`({key: {id, size, name, slope, source}}, [keys without rocks])` of the region's children."""
    country = (maps.get((regions.get(region) or {}).get("country") or region) or {}).get("regions") or {}
    found, missing = {}, []
    for key in children(regions, region):
        entry = country.get(key) or {}
        package = (entry.get("maps") or {}).get("rocks") or {}
        zip_ = (package.get("formats") or {}).get("zip") or package
        link = re.search(r"(?:[?&]id=|/d/)([\w-]{20,})", zip_.get("download") or zip_.get("link") or "")
        if not link or not zip_.get("size") or not entry.get("rock_source"):
            missing.append(key)
            continue
        found[key] = {
            "id": link.group(1),
            "size": int(zip_["size"]),
            "name": zip_.get("file") or "",
            "slope": entry.get("rock_slope"),
            "source": entry["rock_source"],
        }
    return found, missing


def facts(found):
    """The slope and source the most regions share."""
    out = {}
    for key in ("slope", "source"):
        values = [item[key] for item in found.values()]
        out[key] = max(sorted(set(values), key=str), key=values.count)
    return out
