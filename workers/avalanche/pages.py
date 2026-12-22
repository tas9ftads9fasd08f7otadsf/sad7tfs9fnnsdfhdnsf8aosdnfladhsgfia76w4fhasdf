"""Avalanche services that publish only a web page or a picture, mapped to CAAML v6 JSON's bulletins."""

import datetime
import json
import re
import urllib.parse
from zoneinfo import ZoneInfo

from mapped import ASPECTS, MappingError, level, local, region, text, valid

PNG = b"\x89PNG\r\n\x1a\n"


def _decoded(data):
    try:
        return data.decode("utf-8") if isinstance(data, bytes) else str(data)
    except UnicodeDecodeError as exc:
        raise MappingError(f"HTML can't be read: {exc}") from exc


def _page(data):
    return re.sub(r"\s+", " ", _decoded(data))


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


# the list's area_id: region and the name its pages say
JAN_AREAS = {
    "1": ("JP-JAN-TATEYAMA", "Tateyama"),
    "2": ("JP-JAN-HAKUBA", "Hakuba"),
    "3": ("JP-JAN-MYOKO", "Myoko"),
    "4": ("JP-JAN-KAGURA", "Kagura Tanigawa Hotaka"),
    "6": ("JP-JAN-SW-HOKKAIDO", "SW Hokkaido"),
    "7": ("JP-JAN-CENTRAL-HOKKAIDO", "Central Hokkaido"),
}
JAN_PROVIDER = "日本雪崩ネットワーク（JAN） / Japan Avalanche Network (JAN)"
JAN_CURRENT = "The danger rating posted is based on the current condition, not a forecast."
JAN_LEVELS = {
    "Low": "low",
    "Moderate": "moderate",
    "Considerable": "considerable",
    "High": "high",
    "Extreme": "very_high",
    "No rating": "no_rating",
}
JAN_BANDS = (("alpine", "Alpine"), ("treeline", "Treeline"), ("below_treeline", "Below Treeline"))
JAN_PROBLEMS = {
    "storm slab": "new_snow",
    "dry loose snow": "new_snow",
    "wind slab": "wind_slab",
    "persistent slab": "persistent_weak_layers",
    "deep persistent slab": "persistent_weak_layers",
    "wet slab": "wet_snow",
    "wet loose snow": "wet_snow",
    "glide slab": "gliding_snow",
    "glide": "gliding_snow",
    "cornice": "cornices",
    "cornice fall": "cornices",
}
JAN_SECTOR = re.compile(r"/info2_(alp|tl|btl)_(n|ne|e|se|s|sw|w|nw)_([ab])-\w+\.png")


def jan_latest(data, url, fetch):
    """The newest bulletin of one area's list with its page, or None where the area has none."""
    area = urllib.parse.parse_qs(urllib.parse.urlsplit(url).query).get("area_id", [""])[0]
    if area not in JAN_AREAS:
        raise MappingError(f"no JAN area {area!r}")
    table = re.search(r"<tbody\b[^>]*>(.*?)</tbody>", _decoded(data), re.S)
    if not table:
        raise MappingError("no JAN bulletin table")
    rows = re.findall(r"<tr\b.*?</tr>", table.group(1), re.S)
    if not rows:
        return None
    link = re.search(r"href=\"(/avalanche_informations/(\d+))\"[^>]*>\s*(\d{4}/\d\d/\d\d \d\d:\d\d)", rows[0])
    cells = [text(c) for c in re.findall(r"<td>(.*?)</td>", rows[0], re.S)]
    levels = re.findall(r"<img alt=\"([^\"]*)\"[^>]*/icon_", rows[0])
    if not link or len(levels) != len(JAN_BANDS):
        raise MappingError("JAN's list row holds no link, time and three levels")
    # an ignored area_id would tell one area's bulletin for every area
    if JAN_AREAS[area][1] not in cells:
        raise MappingError(f"JAN's list of area {area} is not {JAN_AREAS[area][1]}'s")
    address = urllib.parse.urljoin(url, link.group(1)) + "?locale=en"
    found = {"area": area, "id": link.group(2), "time": link.group(3), "levels": levels, "url": address}
    found["page"] = _decoded(fetch(address))
    return json.dumps(found).encode()


def jan(data, language):
    """Japan Avalanche Network: one area's newest bulletin, the list's levels and its page's words."""
    found = json.loads(data)
    rid, name = JAN_AREAS[found["area"]]
    page = found["page"]
    advice, problems, summary = _jan_sections(page)
    if not re.search(rf"<h2 class=\"tw:daisy-card-title\">\s*{name}\s*</h2>", page):
        raise MappingError(f"JAN's bulletin {found['id']} is not {name}'s")
    unknown = [w for w in found["levels"] if w not in JAN_LEVELS]
    if unknown:
        raise MappingError(f"unknown JAN danger level {unknown[0]!r}")
    levels = {band: JAN_LEVELS[word] for (band, _), word in zip(JAN_BANDS, found["levels"])}
    start = local(found["time"], "Asia/Tokyo", "%Y/%m/%d %H:%M")
    if not start:
        raise MappingError(f"no JAN publication time in {found['time']!r}")
    # JAN's rules end a level at 22:00 of the day it is issued, so a later issue is born expired
    end = max(start, local(f"{found['time'][:10]} 22:00", "Asia/Tokyo", "%Y/%m/%d %H:%M"))
    disclaimer = re.search(r"The danger rating posted is based on[^<]*", page)
    confidence, notes = _jan_confidence(page)
    own = {"bands": levels, "confidence": confidence, "notes": notes, "url": found["url"]}
    custom = {"JAN": {k: v for k, v in own.items() if v}}
    custom["RIKI"] = {"provider": {"name": JAN_PROVIDER, "website": found["url"]}}
    # the app draws no link from the source, so the text the card shows carries it
    notice = (
        f"{text(disclaimer.group(0)) if disclaimer else JAN_CURRENT}\n"
        "Not for use inside ski resorts.\n"
        f"Issued {found['time']} JST, valid until 22:00 JST the same day.\n"
        f"{JAN_PROVIDER}: {found['url']}"
    )
    picture = re.search(r"<img[^>]*src=\"(https://data\.nadare\.jp/rails/active_storage/[^\"]+\.png)\"", page)
    if picture:
        photo = {"url": picture.group(1), "copyright": "Japan Avalanche Network", "locationName": name}
        custom["ALBINA"] = {"bulletinPhotos": [photo | {"microRegionId": rid}]}
    bulletin = {
        "bulletinID": f"jan-{found['id']}",
        "publicationTime": start,
        "validTime": valid(start, end),
        "regions": [region(rid, name)],
        "dangerRatings": _bands(levels),
        "highlights": notice,
        "avalancheProblems": problems,
        "travelAdvisory": advice,
        "customData": custom,
    }
    return [bulletin | summary]


def _jan_sections(page):
    """Travel advice, problems and the summary's cards; a page without any of the three raises."""
    heads = ("Travel and Terrain Advice", "Avalanche Problem", "概要")
    marks = [re.search(rf"<h2\b[^>]*>\s*{head}\s*</h2>", page) for head in heads]
    if not all(marks):
        missing = next(head for head, mark in zip(heads, marks) if not mark)
        raise MappingError(f"JAN's page has no {missing!r} section")
    advice = _comment(_first(page[marks[0].end() : marks[1].start()], "tw:whitespace-pre-line"))
    blocks = re.split(r"<h3\b[^>]*>", page[marks[1].end() : marks[2].start()])[1:]
    problems = [_jan_problem(block) for block in blocks]
    cards = re.split(r"<h2\b[^>]*>", page[marks[2].end() :])
    summary = {}
    for card in cards:
        title = card.split("</h2>")[0].strip()
        key = {"Avalanche": "avalancheActivity", "Snowpack": "snowpackStructure", "Weather": "weatherForecast"}
        said = _comment(_first(card, "tw:whitespace-pre-line")) if title in key else None
        if said:
            summary[key[title]] = said
    return advice, problems, summary


def _jan_problem(block):
    name = text(block.split("</h3>")[0]) or ""
    kind = JAN_PROBLEMS.get(name.lower())
    if not kind:
        raise MappingError(f"unknown JAN avalanche problem {name!r}")
    # a sector's picture is there only where the problem lies, dark (a) or light (b)
    sectors = JAN_SECTOR.findall(block)
    likelihood = re.findall(r"/info3_graph_([a-z_]+?)_on-", block)
    sizes = [int(n) / 10 for n in re.findall(r"/info4_size_(\d\d)_on-", block)]
    if not sectors or len(likelihood) != 1:
        raise MappingError(f"JAN's {name!r} names no aspect or likelihood")
    lit = {band for band, _, _ in sectors}
    named = {side.upper() for _, side, _ in sectors}
    problem = {"problemType": kind, "aspects": [a for a in ASPECTS if a in named]}
    if "btl" not in lit:
        problem["elevation"] = {"lowerBound": "treeline"}
    elif lit == {"btl"}:
        problem["elevation"] = {"upperBound": "treeline"}
    if sizes:
        problem["avalancheSize"] = int(max(sizes))
    comment = _comment(_first(block, "tw:whitespace-pre-line"))
    if comment:
        problem["comment"] = comment["comment"]
    bands = {"alp": "alpine", "tl": "treeline", "btl": "below_treeline"}
    where = {}
    for band, side, shade in sectors:
        where.setdefault(bands[band], {})[side.upper()] = shade
    own = {"name": name, "likelihood": likelihood[0], "size": [min(sizes), max(sizes)] if sizes else None}
    problem["customData"] = {"JAN": {k: v for k, v in (own | {"sectors": where}).items() if v}}
    return problem


def _jan_confidence(page):
    """Each band's confidence (Good, Fair, Low) and the reason given for it."""
    confidence, notes = {}, {}
    for band, label in JAN_BANDS:
        row = re.search(rf">\s*{label}\s*</span>(.*?)tw:daisy-divider", page, re.S)
        if not row:
            continue
        said = re.search(r"daisy-badge-soft\">\s*(\w+)\s*</span>", row.group(1))
        why = text(_first(row.group(1), "tw:whitespace-pre-line") or "")
        if said:
            confidence[band] = said.group(1)
        if why:
            notes[band] = why
    return confidence, notes


FORMATS = {"topr-html": topr, "livigno-html": livigno, "fmi-png": fmi, "jan-html": jan}
# formats whose address lists bulletins: the newest one's page is fetched and read with its row
FOLLOW = {"jan-html": jan_latest}
