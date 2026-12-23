"""Avalanche Canada's products, mapped to CAAML v6 bulletins over its fixed sub-regions."""

import json
import re

from mapped import ASPECTS, LEVELS, MappingError, _json, _nac_time, level, region, text, valid

# Avalanche Canada's forecast areas are regrouped daily from these fixed sub-regions
AVCAN_SUBREGIONS = (
    "https://raw.githubusercontent.com/avalanche-canada/forecast-polygons/master/canadian_subregions.geojson"
)
AVCAN_LEVELS = {"low": 1, "moderate": 2, "considerable": 3, "high": 4, "extreme": 5}
AVCAN_PROBLEMS = (
    ("glide", "gliding_snow"),
    ("cornice", "cornices"),
    ("wet", "wet_snow"),
    ("persistent", "persistent_weak_layers"),
    ("wind", "wind_slab"),
    ("storm", "new_snow"),
    ("dry", "new_snow"),
)
AVCAN_TEXTS = {
    "avalanche-summary": "avalancheActivity",
    "snowpack-summary": "snowpackStructure",
    "weather-summary": "weatherForecast",
}


def avcan_region(uuid):
    """A sub-region's id as a region id: `CA-AVCAN-9C8757D5`; None for no id."""
    short = re.sub(r"[^0-9A-F]", "", str(uuid or "").upper())[:8]
    return f"CA-AVCAN-{short}" if len(short) == 8 else None


def avcan_follow(data, url, fetch):
    """The products with the day's forecast areas and the sub-regions they are made of."""
    bundle = {
        "products": _json(data),
        "areas": _json(fetch(url.rsplit("/", 1)[0] + "/areas")),
        "subregions": _json(fetch(AVCAN_SUBREGIONS)),
    }
    return json.dumps(bundle).encode()


def _polygons(geometry):
    if not isinstance(geometry, dict):
        return []
    found = geometry.get("coordinates")
    found = [found] if geometry.get("type") == "Polygon" else found
    return [p for p in found if p and len(p[0]) >= 4] if isinstance(found, list) else []


def _crossings(ring, y):
    return [
        (x2 - x1) * (y - y1) / (y2 - y1) + x1
        for (x1, y1, *_), (x2, y2, *_) in zip(ring, ring[1:])
        if (y1 > y) != (y2 > y)
    ]


def inner_point(geometry):
    """A point inside the largest polygon, which a concave shape's centroid may miss."""
    polygons = _polygons(geometry)
    if not polygons:
        return None
    ring = max((p[0] for p in polygons), key=len)
    ys = [p[1] for p in ring]
    y = (min(ys) + max(ys)) / 2
    xs = sorted(_crossings(ring, y))
    spans = list(zip(xs[::2], xs[1::2]))
    if not spans:
        return None
    west, east = max(spans, key=lambda s: s[1] - s[0])
    return (west + east) / 2, y


def holds(geometry, point):
    """Whether the point lies in a Polygon or MultiPolygon, its holes left out."""
    x, y = point
    return any(sum(sum(1 for c in _crossings(ring, y) if c > x) for ring in p) % 2 for p in _polygons(geometry))


def _features(doc, what):
    found = doc.get("features") if isinstance(doc, dict) else None
    if not isinstance(found, list):
        raise MappingError(f"{what}: no `features` list")
    return [f for f in found if isinstance(f, dict)]


def _dict(value):
    return value if isinstance(value, dict) else {}


def _avcan_word(band):
    value = str(_dict(_dict(band).get("rating")).get("value") or "").lower()
    return level(AVCAN_LEVELS.get(value))


def _avcan_text(value):
    if not isinstance(value, str):
        return None
    value = re.sub(r"(?is)<(style|script)\b.*?</\1>", "", value)
    return text(re.sub(r"(?i)</li>", "\n", value))


def _avcan_comment(value):
    plain = _avcan_text(value)
    return {"comment": plain} if plain else None


def _avcan_problem(p):
    kind_of = _dict(_dict(p).get("type"))
    value = str(kind_of.get("value") or "").lower()
    kind = next((k for word, k in AVCAN_PROBLEMS if word in value), None)
    if not kind:
        return None
    data = _dict(p.get("data"))

    def values(key):
        return [str(_dict(v).get("value") or "").lower() for v in data.get(key) or []]

    named = {a.upper() for a in values("aspects")}
    bands = values("elevations")
    problem = {
        "problemType": kind,
        "aspects": [a for a in ASPECTS if a in named],
        "comment": _avcan_text(p.get("comment")),
    }
    if bands and "btl" not in bands:
        problem["elevation"] = {"lowerBound": "treeline"}
    elif bands and set(bands) == {"btl"}:
        problem["elevation"] = {"upperBound": "treeline"}
    size = _dict(data.get("expectedSize"))
    try:
        largest = int(float(size.get("max")))
    except (TypeError, ValueError):
        largest = None
    if largest and 1 <= largest <= 5:
        problem["avalancheSize"] = largest
    own = {
        "name": kind_of.get("display"),
        "likelihood": _dict(data.get("likelihood")).get("value"),
        "size": size or None,
        "elevations": bands or None,
    }
    problem["customData"] = {"AVCAN": {k: v for k, v in own.items() if v}}
    return problem


# the app's card reads the bands by these names, whatever the service
AVCAN_BANDS = (("alp", "alpine"), ("tln", "treeline"), ("btl", "below_treeline"))


def _avcan_bulletin(product, regions):
    report = _dict(product.get("report"))
    start = _nac_time(str(report.get("dateIssued") or "").replace("Z", "+00:00"))
    if not start or not report.get("id"):
        return None
    end = _nac_time(str(report.get("validUntil") or "").replace("Z", "+00:00"))
    # the first day is the one the bulletin is issued for
    days = report.get("dangerRatings") or []
    ratings = _dict(_dict(days[0] if days else None).get("ratings"))
    bands = {name: _avcan_word(ratings.get(band)) for band, name in AVCAN_BANDS}
    lower = max(bands["treeline"], bands["below_treeline"], key=("no_rating", *LEVELS).index)
    owner = _dict(product.get("owner"))
    site = str(owner.get("url") or "")
    provider = {"name": owner.get("display"), "website": site if site.startswith("https://") else None}
    confidence = _dict(report.get("confidence"))
    sure = _dict(confidence.get("rating")).get("value")
    own = {
        "bands": bands,
        "confidence": sure if sure != "noRating" else None,
        "confidenceStatements": confidence.get("statements"),
        "owner": owner.get("value"),
        "title": report.get("title"),
        "forecast": product.get("url"),
    }
    bulletin = {
        "bulletinID": f"avcan-{str(report['id'])[:36]}-{str(product['area']['id'])[:8]}",
        "publicationTime": start,
        "validTime": valid(start, end if end and end > start else None),
        "regions": regions,
        "dangerRatings": [
            {"mainValue": bands["alpine"], "elevation": {"lowerBound": "treeline"}},
            {"mainValue": lower, "elevation": {"upperBound": "treeline"}},
        ],
        "highlights": _avcan_text(report.get("highlights")),
        "avalancheProblems": [p for p in map(_avcan_problem, report.get("problems") or []) if p],
        "travelAdvisory": _avcan_comment(
            "\n".join(t for t in report.get("terrainAndTravelAdvice") or [] if isinstance(t, str))
        ),
        "customData": {"AVCAN": {k: v for k, v in own.items() if v}},
    }
    if provider["name"]:
        bulletin["customData"]["RIKI"] = {"provider": {k: v for k, v in provider.items() if v}}
    for summary in report.get("summaries") or []:
        key = AVCAN_TEXTS.get(_dict(_dict(summary).get("type")).get("value"))
        said = _avcan_comment(_dict(summary).get("content"))
        if key and said:
            bulletin[key] = said
    return bulletin


def avcan(data, language):
    """Avalanche Canada's products: a bulletin per area, naming the sub-regions inside it."""
    doc = _json(data)
    products = doc.get("products") if isinstance(doc, dict) else None
    if not isinstance(products, list):
        raise MappingError("no list of products")
    areas = {f.get("id"): f.get("geometry") for f in _features(doc.get("areas"), "areas")}
    points = []
    for f in _features(doc.get("subregions"), "sub-regions"):
        props = _dict(f.get("properties"))
        rid, point = avcan_region(props.get("id")), inner_point(f.get("geometry"))
        if rid and point:
            points.append((rid, props.get("polygon_name"), point))
    out, placed = [], 0
    for product in products:
        area = _dict(_dict(product).get("area")).get("id")
        inside = [region(rid, name) for rid, name, point in points if holds(areas.get(area), point)]
        if not inside:
            print(f"::warning::avcan: no sub-region in area {str(area)[:8]}, its forecast left out")
            continue
        placed += 1
        bulletin = _avcan_bulletin(product, inside)
        if bulletin:
            out.append(bulletin)
    if products and not placed:
        raise MappingError("no product's area holds a sub-region")
    return out


FORMATS = {"avcan-json": avcan}
# the day's areas and the sub-regions are fetched beside the products
FOLLOW = {"avcan-json": avcan_follow}
