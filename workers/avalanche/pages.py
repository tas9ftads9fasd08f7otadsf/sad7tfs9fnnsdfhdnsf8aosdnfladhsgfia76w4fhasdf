"""Avalanche services that publish only a web page or a picture, mapped to CAAML v6 JSON's bulletins."""

import datetime
import re
import urllib.parse
from zoneinfo import ZoneInfo

from mapped import ASPECTS, MappingError, level, local, region, text, valid

PNG = b"\x89PNG\r\n\x1a\n"


def _page(data):
    try:
        page = data.decode("utf-8") if isinstance(data, bytes) else str(data)
    except UnicodeDecodeError as exc:
        raise MappingError(f"HTML can't be read: {exc}") from exc
    return re.sub(r"\s+", " ", page)


def _inner(page, cls, tag=r"\w+"):
    """The contents of each element whose class attribute holds `cls`, nested ones too."""
    found = []
    for start in re.finditer(
        rf"<({tag})\b[^>]*class=['\"](?:[^'\"]*\s)?{re.escape(cls)}(?:\s[^'\"]*)?['\"][^>]*>", page
    ):
        name, depth, at = start.group(1), 1, start.end()
        for m in re.finditer(rf"<(/?){name}\b[^>]*?(/?)>", page[at:]):
            if m.group(2):
                continue
            depth += -1 if m.group(1) else 1
            if depth == 0:
                found.append(page[at : at + m.start()])
                break
    return found


def _first(page, cls, tag=r"\w+"):
    found = _inner(page, cls, tag)
    return found[0] if found else None


TOPR_TENDENCIES = (
    ("wzrost", "increasing"),
    ("increas", "increasing"),
    ("spadek", "decreasing"),
    ("decreas", "decreasing"),
    ("bez zmian", "steady"),
    ("stable", "steady"),
    ("steady", "steady"),
)
TOPR_PROBLEMS = {
    "new_snow",
    "wind_slab",
    "persistent_weak_layers",
    "wet_snow",
    "gliding_snow",
    "cornices",
    "no_distinct_avalanche_problem",
}


def topr(data, language):
    """Tatrzański OPR: one article per bulletin, the Polish Tatras' single EAWS region."""
    page, out = _page(data), []
    articles = _inner(page, "topr-bulletin", "article")
    if not articles:
        raise MappingError("no TOPR bulletin article")
    for i, article in enumerate(articles):
        danger = re.search(r"\b([1-5])\b", text(_first(article, "topr-mobile-detail-danger") or "") or "")
        stamps = re.findall(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}", _first(article, "topr-meta") or "")
        start = local(stamps[0], "Europe/Warsaw") if stamps else None
        if not start:
            raise MappingError("no TOPR publication time")
        tendency = (text(_first(article, "topr-mobile-detail-tendency") or "") or "").lower()
        kind = next((k for word, k in TOPR_TENDENCIES if word in tendency), None)
        out.append(
            {
                "bulletinID": f"topr-{start[:10]}-{i}",
                "publicationTime": start,
                "validTime": valid(start, local(stamps[1], "Europe/Warsaw") if len(stamps) > 1 else None),
                "regions": [region("PL-12")],
                "dangerRatings": [{"mainValue": level(danger.group(1) if danger else None)}],
                "avalancheProblems": _topr_problems(article),
                "avalancheActivity": _comment(_first(article, "avalanche-comment")),
                "travelAdvisory": _comment(_first(article, "avalanche-info-desc")),
                "tendency": [{"tendencyType": kind}] if kind else None,
            }
        )
    return out


def _topr_problems(article):
    problems = []
    for row in _inner(article, "problem-row"):
        named = re.search(r"data-problem=['\"]prb_([a-z_]+?)_topr\.", row)
        if not named or named.group(1) not in TOPR_PROBLEMS:
            continue
        # the compass draws N first, then clockwise
        sides = re.findall(r"class=\"exposure-(active|inactive)\"", row)
        aspects = [a for a, side in zip(ASPECTS, sides) if side == "active"]
        problem = {"problemType": named.group(1)}
        if aspects and named.group(1) != "no_distinct_avalanche_problem":
            problem["aspects"] = aspects
        problems.append(problem)
    return problems or None


def _comment(fragment):
    """A section's words without its heading and links, as a CAAML comment."""
    if not fragment:
        return None
    fragment = re.sub(r"<h\d\b.*?</h\d>|<a\b.*?</a>", "", fragment)
    fragment = re.sub(r"(</span>)", r"\1 ", fragment)
    plain = text(fragment)
    return {"comment": plain} if plain else None


MONTHS = {
    m: i + 1
    for names in (
        ("JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"),
        ("GEN", "FEB", "MAR", "APR", "MAG", "GIU", "LUG", "AGO", "SET", "OTT", "NOV", "DIC"),
    )
    for i, m in enumerate(names)
}
LIVIGNO_PROBLEMS = (
    ("old", "persistent_weak_layers"),
    ("persist", "persistent_weak_layers"),
    ("new", "new_snow"),
    ("wind", "wind_slab"),
    ("wet", "wet_snow"),
    ("glid", "gliding_snow"),
    ("favourable", "favourable_situation"),
)
LIVIGNO_ASPECTS = {
    "nord": "N",
    "nord-est": "NE",
    "est": "E",
    "sud-est": "SE",
    "sud": "S",
    "sud-ovest": "SW",
    "sud-west": "SW",
    "ovest": "W",
    "west": "W",
    "nord-ovest": "NW",
    "nord-west": "NW",
}


def livigno(data, language):
    """ALPSOLUT for Livigno: a level per elevation band, the main problems and four texts."""
    page = _page(data)
    issued = re.search(r"class=\"previsione\">[^<]*?(\d{1,2}) ([A-Z]{3}) (\d{4})\D+(\d{1,2}):(\d{2})", page)
    if not issued or issued.group(2) not in MONTHS:
        raise MappingError("no Livigno issue date")
    d, _, y, hh, mm = issued.groups()
    moment = datetime.datetime(
        int(y), MONTHS[issued.group(2)], int(d), int(hh), int(mm), tzinfo=ZoneInfo("Europe/Rome")
    )
    start = moment.astimezone(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    bands = {}
    for band in ("alpine", "treeline", "below_treeline"):
        block = re.search(rf"id=\"{band}\".*?data-valore=\"(\d)\"", page)
        bands[band] = level(block.group(1) if block else None)
    texts = [_comment(t) for t in _inner(page, "text-description-bullettin") + _inner(page, "dettaglioValanghe")]
    texts += [None] * 4
    return [
        {
            "bulletinID": f"livigno-{start[:10]}",
            "publicationTime": start,
            "validTime": valid(start),
            "regions": [region("IT-25-SO-LI", "Livigno")],
            "dangerRatings": _bands(bands),
            "avalancheProblems": _livigno_problems(page),
            "avalancheActivity": texts[0],
            "travelAdvisory": texts[1],
            "snowpackStructure": texts[2],
            "weatherForecast": texts[3],
        }
    ]


def _bands(bands):
    """Above and below the treeline, as CAAML can name no third band."""
    order = ("no_rating", "low", "moderate", "considerable", "high", "very_high")
    above = max(bands["alpine"], bands["treeline"], key=order.index)
    below = bands["below_treeline"]
    if above == below:
        return [{"mainValue": above}]
    return [
        {"mainValue": above, "elevation": {"lowerBound": "treeline"}},
        {"mainValue": below, "elevation": {"upperBound": "treeline"}},
    ]


def _livigno_problems(page):
    problems = []
    for block in re.split(r"<!-- PROBLEMA PRINCIPALE \d+ -->", page)[1:]:
        picture = re.search(r"caratteristiche_valanghe\">\s*<img src=\"[^\"]*/([^/\"]+)\"", block)
        if not picture:
            continue
        name = picture.group(1).lower()
        kind = next((k for word, k in LIVIGNO_PROBLEMS if word in name), None)
        if not kind:
            continue
        sides = re.findall(r"icon_feature/([a-z-]+?)_\d+\.png\"[^>]*alt=\"[^\"]*\"", _first(block, "esposizione") or "")
        aspects = [LIVIGNO_ASPECTS[s] for s in sides if s in LIVIGNO_ASPECTS]
        problems.append({"problemType": kind, "aspects": aspects} if aspects else {"problemType": kind})
    return problems or None


FMI = "https://cdn.fmi.fi/apps/avalanche-forecast/"
FMI_AREAS = {
    "FI-01": "Kilpisjärvi",
    "FI-02": "Saariselkä",
    "FI-03": "Ounas-Pallas",
    "FI-04": "Ylläs-Levi",
    "FI-05": "Luosto-Pyhä",
    "FI-06": "Ruka",
}


def fmi(data, language, now=None):
    """Ilmatieteen laitos: pictures alone, so each area's bulletin carries them as photos."""
    if not (isinstance(data, bytes) and data.startswith(PNG)):
        raise MappingError("FMI's map is no PNG")
    helsinki = ZoneInfo("Europe/Helsinki")
    today = (now or datetime.datetime.now(datetime.timezone.utc)).astimezone(helsinki).date()
    midnight = datetime.datetime.combine(today, datetime.time(), helsinki)
    start = midnight.astimezone(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    lang = urllib.parse.quote(language or "fi")
    out = []
    for rid, name in FMI_AREAS.items():
        graph = f"{FMI}show-graph.php?location={urllib.parse.quote(name)}"
        photos = [
            {"url": graph, "copyright": "Ilmatieteen laitos", "locationName": name, "microRegionId": rid},
            {"url": f"{FMI}show-map.php?lang={lang}", "copyright": "Ilmatieteen laitos", "locationName": "Lappi"},
        ]
        out.append(
            {
                "bulletinID": f"fmi-{rid}-{today.isoformat()}",
                "validTime": valid(start),
                "regions": [region(rid, name)],
                "dangerRatings": [{"mainValue": "no_rating"}],
                "customData": {"ALBINA": {"bulletinPhotos": photos}},
            }
        )
    return out


FORMATS = {"topr-html": topr, "livigno-html": livigno, "fmi-png": fmi}
