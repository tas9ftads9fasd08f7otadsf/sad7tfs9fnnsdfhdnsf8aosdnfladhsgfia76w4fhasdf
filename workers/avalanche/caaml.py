"""CAAML avalanche bulletins (v5 XML, v6 XML, v6 JSON) read into one shape, CAAML v6 JSON's."""

import html
import json
import re
import xml.etree.ElementTree as ET

import avcan
import mapped
import pages

MAPPED = {**mapped.FORMATS, **avcan.FORMATS, **pages.FORMATS}
FORMATS = ("caaml6-json", "caaml6-xml", "caaml5-xml", *MAPPED)

DANGER_LEVELS = ("low", "moderate", "considerable", "high", "very_high")
EXTRA_DANGER = ("no_snow", "no_rating")
ASPECTS = ("N", "NE", "E", "SE", "S", "SW", "W", "NW")
PROBLEMS = (
    "new_snow",
    "wind_slab",
    "persistent_weak_layers",
    "wet_snow",
    "gliding_snow",
    "cornices",
    "no_distinct_avalanche_problem",
    "favourable_situation",
)
# v5 names its problems in words; v6 in snake case
V5_PROBLEMS = {
    "new snow": "new_snow",
    "wind drifted snow": "wind_slab",
    "wind slab": "wind_slab",
    "old snow": "persistent_weak_layers",
    "persistent weak layers": "persistent_weak_layers",
    "wet snow": "wet_snow",
    "gliding snow": "gliding_snow",
    "cornices": "cornices",
    "favourable situation": "favourable_situation",
    "no distinct problem": "no_distinct_avalanche_problem",
}
TEXT_GROUPS = ("avalancheActivity", "snowpackStructure", "travelAdvisory", "weatherForecast", "weatherReview")


class CaamlError(ValueError):
    """A document that is no CAAML bulletin this reader knows."""


def sniff(data):
    """The format of `data` by its first bytes and root element."""
    head = data.lstrip()[:1]
    if head in (b"{", b"["):
        return "caaml6-json"
    if head != b"<":
        raise CaamlError("neither JSON nor XML")
    text = data[:4096].decode("utf-8", "replace")
    return "caaml5-xml" if "V5.0" in text or "ObsCollection" in text else "caaml6-xml"


def parse(data, fmt=None, language=None):
    """Bulletins of one document, each in CAAML v6 JSON's shape with `lang` set."""
    if not data or not data.strip():
        raise CaamlError("empty document")
    fmt = fmt or sniff(data)
    if fmt == "caaml6-json":
        bulletins = _from_json(data)
    elif fmt == "caaml6-xml":
        bulletins = _from_v6_xml(_xml(data))
    elif fmt == "caaml5-xml":
        bulletins = _from_v5_xml(_xml(data))
    elif fmt in MAPPED:
        try:
            bulletins = [_normalise(b) for b in MAPPED[fmt](data, language)]
        except mapped.MappingError as exc:
            raise CaamlError(f"{fmt}: {exc}") from exc
    else:
        raise CaamlError(f"unknown format {fmt!r}, one of {', '.join(FORMATS)}")
    for b in bulletins:
        if language and not b.get("lang"):
            b["lang"] = language
    return [b for b in bulletins if b.get("bulletinID")]


def follow(data, fmt, url, fetch):
    """What `fmt` parses of the document at `url`: itself, or what it leads to; None for nothing."""
    step = {**avcan.FOLLOW, **pages.FOLLOW}.get(fmt)
    if not step:
        return data
    try:
        return step(data, url, fetch)
    except mapped.MappingError as exc:
        raise CaamlError(f"{fmt}: {exc}") from exc


def clean_text(value):
    """Plain text from a bulletin's text, whose sources write `<br/>` and entities in it."""
    if not isinstance(value, str):
        return None
    text = re.sub(r"<br\s*/?>", "\n", value, flags=re.I)
    text = re.sub(r"</p>\s*", "\n\n", text, flags=re.I)
    text = re.sub(r"<[^>]+>", "", text)
    text = html.unescape(text)
    text = "\n".join(" ".join(line.split()) for line in text.split("\n"))
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    return text or None


def danger_level(value):
    """A danger rating's 1–5, or None for no snow, no rating and anything unknown."""
    try:
        return DANGER_LEVELS.index(value) + 1
    except ValueError:
        return None


def _from_json(data):
    try:
        doc = json.loads(data)
    except (ValueError, UnicodeDecodeError) as exc:
        raise CaamlError(f"JSON can't be read: {exc}") from exc
    items = doc.get("bulletins") if isinstance(doc, dict) else doc
    if not isinstance(items, list):
        raise CaamlError("no `bulletins` list")
    return [_normalise(b) for b in items if isinstance(b, dict)]


def _xml(data):
    try:
        return ET.fromstring(data)
    except ET.ParseError as exc:
        raise CaamlError(f"XML can't be read: {exc}") from exc


def _local(tag):
    return tag.rsplit("}", 1)[-1] if isinstance(tag, str) else ""


def _attr(el, *names):
    for key, value in el.attrib.items():
        if _local(key) in names:
            return value
    return None


def _children(el, name):
    return [c for c in el if _local(c.tag) == name]


def _child(el, name):
    found = _children(el, name)
    return found[0] if found else None


def _text(el, name):
    c = _child(el, name) if el is not None else None
    return c.text.strip() if c is not None and c.text and c.text.strip() else None


def _walk(el, name):
    return [c for c in el.iter() if _local(c.tag) == name]


def _elevation(el):
    if el is None:
        return None
    out = {k: _text(el, k) for k in ("lowerBound", "upperBound")}
    return {k: v for k, v in out.items() if v} or None


def _from_v6_xml(root):
    if _local(root.tag) not in ("bulletins", "bulletin"):
        raise CaamlError(f"root <{_local(root.tag)}> is no CAAML v6 bulletin list")
    items = [root] if _local(root.tag) == "bulletin" else _children(root, "bulletin")
    return [_normalise(_v6_bulletin(b)) for b in items]


def _v6_bulletin(el):
    b = {
        "bulletinID": _attr(el, "bulletinID", "id"),
        "lang": _attr(el, "lang"),
        "publicationTime": _text(el, "publicationTime"),
        "unscheduled": _text(el, "unscheduled") == "true",
        "highlights": _text(el, "highlights"),
    }
    vt = _child(el, "validTime")
    if vt is not None:
        b["validTime"] = {"startTime": _text(vt, "startTime"), "endTime": _text(vt, "endTime")}
    b["regions"] = [{"regionID": _attr(r, "regionID", "id"), "name": _text(r, "name")} for r in _children(el, "region")]
    b["dangerRatings"] = [_v6_rating(r) for r in _children(el, "dangerRating")]
    b["avalancheProblems"] = [_v6_problem(p) for p in _children(el, "avalancheProblem")]
    for group in TEXT_GROUPS:
        g = _child(el, group)
        b[group] = {
            "highlights": _text(g, "highlights") if g is not None else _text(el, group + "Highlights"),
            "comment": _text(g, "comment") if g is not None else _text(el, group + "Comment"),
        }
    b["tendency"] = [
        {
            "highlights": _text(t, "highlights"),
            "comment": _text(t, "comment"),
            "tendencyType": _text(t, "tendencyType"),
            "validTime": {
                "startTime": _text(_child(t, "validTime"), "startTime"),
                "endTime": _text(_child(t, "validTime"), "endTime"),
            }
            if _child(t, "validTime") is not None
            else None,
        }
        for t in _children(el, "tendency")
    ]
    comment = _text(el, "tendencyComment")
    if comment:
        b["tendency"].append({"comment": comment})
    return b


def _v6_rating(el):
    return {
        "mainValue": _text(el, "mainValue"),
        "elevation": _elevation(_child(el, "elevation")),
        "validTimePeriod": _text(el, "validTimePeriod"),
    }


def _v6_problem(el):
    # the 2022 XML puts a problem's details under its own <dangerRating>
    inner = _child(el, "dangerRating")
    body = inner if inner is not None else el
    size = _text(body, "avalancheSize")
    return {
        "problemType": _text(el, "problemType") or _text(el, "type"),
        "aspects": [a.text.strip() for a in _children(body, "aspect") if a.text],
        "elevation": _elevation(_child(body, "elevation")),
        "validTimePeriod": _text(body, "validTimePeriod") or _text(el, "validTimePeriod"),
        "snowpackStability": _text(body, "snowpackStability"),
        "frequency": _text(body, "frequency"),
        "avalancheSize": int(size) if size and size.isdigit() else None,
        "dangerRatingValue": _text(body, "dangerRatingValue") or _text(body, "mainValue"),
    }


def _v5_elevation(href):
    m = re.match(r"ElevationRange_(\w+?)(Hi|Lw)$", href or "")
    if not m:
        return None
    bound = m.group(1) if m.group(1).isdigit() else m.group(1).lower()
    return {"lowerBound": bound} if m.group(2) == "Hi" else {"upperBound": bound}


def _v5_aspect(href):
    m = re.match(r"AspectRange_(\w+)$", href or "")
    return m.group(1).upper() if m else None


def _from_v5_xml(root):
    if _local(root.tag) != "ObsCollection":
        raise CaamlError(f"root <{_local(root.tag)}> is no CAAML v5 ObsCollection")
    return [_normalise(_v5_bulletin(b)) for b in _walk(root, "Bulletin")]


def _v5_bulletin(el):
    lang = _attr(el, "lang")
    meta = _walk(el, "dateTimeReport")
    period = _walk(el, "TimePeriod")
    b = {
        "bulletinID": _attr(el, "id"),
        "lang": lang,
        "publicationTime": meta[0].text.strip() if meta and meta[0].text else None,
        "validTime": {"startTime": _text(period[0], "beginPosition"), "endTime": _text(period[0], "endPosition")}
        if period
        else None,
        "regions": [{"regionID": _attr(r, "href")} for r in _children(el, "locRef")],
    }
    m = _walk(el, "BulletinMeasurements")
    m = m[0] if m else el
    ratings = []
    for r in _walk(m, "DangerRating"):
        value = _text(r, "mainValue")
        level = int(value) if value and value.isdigit() else 0
        ve = _child(r, "validElevation")
        ratings.append(
            {
                "mainValue": DANGER_LEVELS[level - 1] if 1 <= level <= 5 else "no_rating",
                "elevation": _v5_elevation(_attr(ve, "href")) if ve is not None else None,
            }
        )
    b["dangerRatings"] = ratings
    problems = []
    for p in _walk(m, "AvProblem"):
        kind = (_text(p, "type") or "").lower()
        ve = _child(p, "validElevation")
        problems.append(
            {
                "problemType": V5_PROBLEMS.get(kind, kind.replace(" ", "_") or None),
                "aspects": [a for a in (_v5_aspect(_attr(x, "href")) for x in _children(p, "validAspect")) if a],
                "elevation": _v5_elevation(_attr(ve, "href")) if ve is not None else None,
            }
        )
    b["avalancheProblems"] = problems
    b["avalancheActivity"] = {"highlights": _text(m, "avActivityHighlights"), "comment": _text(m, "avActivityComment")}
    b["snowpackStructure"] = {"comment": _text(m, "snowpackStructureComment")}
    b["travelAdvisory"] = {"comment": _text(m, "travelAdvisoryComment")}
    b["weatherForecast"] = {"comment": _text(m, "wxSynopsisComment")}
    comment = _text(m, "tendencyComment")
    b["tendency"] = [{"comment": comment}] if comment else []
    return b


def _texts(group):
    if not isinstance(group, dict):
        return None
    out = {k: clean_text(group.get(k)) for k in ("highlights", "comment")}
    return {k: v for k, v in out.items() if v} or None


def _strip(d):
    return {k: v for k, v in d.items() if v not in (None, [], {}, "")}


# repeated in every bulletin and drawn by no reader: Euregio's week, SLF's hourly weather
DROPPED = {"ALBINA": {"tendencyProgression"}, "CH": {"weather"}}


def _custom(value):
    """A service's own data, less what it repeats in every bulletin for no reader."""
    if not isinstance(value, dict):
        return None
    out = {k: v for k, v in value.items() if isinstance(v, dict)}
    for owner, keys in DROPPED.items():
        if owner in out:
            out[owner] = {k: v for k, v in out[owner].items() if k not in keys}
    return _strip({k: v for k, v in out.items() if v}) or None


def _normalise(b):
    """One bulletin with only the fields this reader carries, empty ones dropped."""
    vt = b.get("validTime") if isinstance(b.get("validTime"), dict) else {}
    out = {
        "bulletinID": b.get("bulletinID"),
        "lang": b.get("lang"),
        "publicationTime": b.get("publicationTime"),
        "validTime": _strip({"startTime": vt.get("startTime"), "endTime": vt.get("endTime")}),
        "nextUpdate": b.get("nextUpdate"),
        "unscheduled": bool(b.get("unscheduled")),
        "highlights": clean_text(b.get("highlights")),
        "regions": [
            _strip({"regionID": r.get("regionID"), "name": r.get("name")})
            for r in b.get("regions") or []
            if isinstance(r, dict) and r.get("regionID")
        ],
        "dangerRatings": [
            _strip(
                {
                    "mainValue": r.get("mainValue"),
                    "elevation": r.get("elevation") or None,
                    "validTimePeriod": r.get("validTimePeriod"),
                }
            )
            for r in b.get("dangerRatings") or []
            if isinstance(r, dict) and r.get("mainValue")
        ],
        "avalancheProblems": [
            _strip(
                {
                    "problemType": p.get("problemType"),
                    "aspects": [a for a in p.get("aspects") or [] if a in ASPECTS],
                    "elevation": p.get("elevation") or None,
                    "validTimePeriod": p.get("validTimePeriod"),
                    "snowpackStability": p.get("snowpackStability"),
                    "frequency": p.get("frequency"),
                    "avalancheSize": p.get("avalancheSize"),
                    "dangerRatingValue": p.get("dangerRatingValue"),
                    "comment": clean_text(p.get("comment")),
                    "customData": p.get("customData") if isinstance(p.get("customData"), dict) else None,
                }
            )
            for p in b.get("avalancheProblems") or []
            if isinstance(p, dict) and p.get("problemType")
        ],
        "tendency": [
            _strip(
                {
                    "tendencyType": t.get("tendencyType"),
                    "validTime": _strip(t.get("validTime") or {}),
                    "highlights": clean_text(t.get("highlights")),
                    "comment": clean_text(t.get("comment")),
                }
            )
            for t in b.get("tendency") or []
            if isinstance(t, dict)
        ],
    }
    for group in TEXT_GROUPS:
        out[group] = _texts(b.get(group))
    out["customData"] = _custom(b.get("customData"))
    out["tendency"] = [t for t in out["tendency"] if t]
    return _strip(out) | {"unscheduled": out["unscheduled"]}
