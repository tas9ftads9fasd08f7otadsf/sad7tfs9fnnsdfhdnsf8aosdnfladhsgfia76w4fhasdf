"""Avalanche services that publish no CAAML, each mapped to CAAML v6 JSON's bulletins."""

import datetime
import html
import json
import re
import xml.etree.ElementTree as ET
from zoneinfo import ZoneInfo

LEVELS = ("low", "moderate", "considerable", "high", "very_high")
ASPECTS = ("N", "NE", "E", "SE", "S", "SW", "W", "NW")


class MappingError(ValueError):
    """A document that is not what its service's mapping expects."""


def level(value, none="no_rating"):
    """CAAML's danger word for a 1–5, `none` for anything else."""
    try:
        number = int(str(value).strip())
    except ValueError:
        return none
    return LEVELS[number - 1] if 1 <= number <= 5 else none


def rating(value, none="no_rating"):
    return [{"mainValue": level(value, none)}]


def text(value):
    """A comment from a service's text, its HTML and entities turned plain; None when empty."""
    if not isinstance(value, str):
        return None
    plain = re.sub(r"<br\s*/?>|</p>|</div>", "\n", value, flags=re.I)
    plain = html.unescape(html.unescape(re.sub(r"<[^>]+>", "", plain)))
    plain = re.sub(r"[ \t\r\xa0]+", " ", plain)
    plain = re.sub(r"\n\s*\n+", "\n\n", plain).strip()
    return plain or None


def comment(value):
    plain = text(value)
    return {"comment": plain} if plain else None


def local(value, zone, fmt="%Y-%m-%d %H:%M"):
    """A service's local time as UTC ISO 8601, or None."""
    try:
        moment = datetime.datetime.strptime(value.strip(), fmt).replace(tzinfo=ZoneInfo(zone))
    except (AttributeError, ValueError):
        return None
    return moment.astimezone(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def day_after(start):
    """The end of a bulletin valid a day from `start`, for services that give no end."""
    moment = datetime.datetime.strptime(start, "%Y-%m-%dT%H:%M:%SZ") + datetime.timedelta(days=1)
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


def valid(start, end=None):
    return {"startTime": start, "endTime": end or day_after(start)} if start else {}


def region(rid, name=None):
    return {"regionID": rid, "name": name} if name else {"regionID": rid}


def _json(data):
    try:
        return json.loads(data)
    except (ValueError, UnicodeDecodeError) as exc:
        raise MappingError(f"JSON can't be read: {exc}") from exc


def _xml(data):
    try:
        return ET.fromstring(data)
    except ET.ParseError as exc:
        raise MappingError(f"XML can't be read: {exc}") from exc


def hscr(data, language):
    """Horská služba ČR: one record per region, levels 1–5 and 6 for not assessed."""
    records, out = _json(data), []
    for r in records if isinstance(records, list) else []:
        start = local(r.get("date_time"), "Europe/Prague", "%Y-%m-%d %H:%M:%S")
        out.append(
            {
                "bulletinID": f"hscr-{r.get('id')}",
                "publicationTime": start,
                "validTime": valid(start),
                "regions": [region(f"CZ-{r.get('region_id')}", r.get("region_name"))],
                "dangerRatings": rating(r.get("warning_level")),
                "avalancheActivity": comment(r.get("description")),
            }
        )
    return out


SAIS_HAZARD = re.compile(r"hazard (?:will be|is|remains)\s+(low|moderate|considerable|high|very high)", re.I)


def sais(data, language):
    """Scottish Avalanche Information Service: the hazard is said in its stability text."""
    records, out = _json(data), []
    for r in records if isinstance(records, list) else []:
        said = SAIS_HAZARD.search(" ".join(str(r.get(k) or "") for k in ("SnowStability", "Comment", "Summary")))
        start = local(f"{r.get('DatePublished')} 18:00", "Europe/London")
        out.append(
            {
                "bulletinID": f"sais-{r.get('ID')}",
                "publicationTime": start,
                "validTime": valid(start),
                "regions": [region(f"GB-SCT-{r.get('Region')}")],
                "dangerRatings": [{"mainValue": said.group(1).lower().replace(" ", "_") if said else "no_rating"}],
                "highlights": text(r.get("Summary")),
                "avalancheActivity": comment(r.get("SnowStability")),
                "snowpackStructure": comment(r.get("SnowDistribution")),
                "travelAdvisory": comment(r.get("Comment")),
                "weatherForecast": comment(r.get("WeatherInfluences")),
                "weatherReview": comment(r.get("ObservedWeatherInfluences")),
            }
        )
    return out


# the words of vedur.is's map, coloured and named in its legend as EAWS's five levels:
# green „Lítil“, yellow „Nokkur“, orange „Töluverð“, red „Mikil“, black „Mjög mikil hætta“
IMO_LEVELS = {"Stable": 1, "StableToModerate": 2, "ModerateToPoor": 3, "Poor": 4, "Unstable": 5}


def imo(data, language):
    """Veðurstofa Íslands: each region's level and snowpack for each of the coming days."""
    doc = _json(data)
    days = doc.get("timeline") if isinstance(doc, dict) else None
    if not isinstance(days, dict):
        raise MappingError("no `timeline` object")
    out = []
    for key, areas in sorted(days.items()):
        # Iceland keeps UTC all year, so a day's key is its local midnight
        start = local(key, "Atlantic/Reykjavik", "%Y-%m-%dT%H:%M:%SZ")
        if not start or not isinstance(areas, dict):
            continue
        for code, area in sorted(areas.items()):
            word = area.get("danger") if isinstance(area, dict) else None
            # „NoForecast“ is the map's grey: no forecast in force, nothing to show
            if not isinstance(word, str) or word == "NoForecast":
                continue
            out.append(
                {
                    "bulletinID": f"imo-{code}-{start[:10]}",
                    "validTime": valid(start),
                    "regions": [region(f"IS-{code}", text(area.get("regionName")))],
                    "dangerRatings": rating(IMO_LEVELS.get(word)),
                    "snowpackStructure": comment(area.get("snowpack")),
                }
            )
    return out


# the zone ICGC numbers; zone 1 lies in Aran, which Lauegi warns for and EAWS splits otherwise
ICGC_ZONES = {"2": "ES-CT-RF", "3": "ES-CT-PA", "4": "ES-CT-PP", "5": "ES-CT-VN", "6": "ES-CT-PR", "7": "ES-CT-TF"}


def icgc(data, language):
    """Institut Cartogràfic i Geològic de Catalunya: one record per zone, the same in each language."""
    records, out = _json(data), []
    for z in records if isinstance(records, list) else []:
        rid = ICGC_ZONES.get(str(z.get("id_zona")))
        start = local(f"{z.get('databutlleti')} 14:00", "Europe/Madrid")
        if not rid or not start:
            continue
        end = local(f"{z.get('datavalidesabutlleti')} 14:00", "Europe/Madrid")
        out.append(
            {
                "bulletinID": f"icgc-{z.get('id_zona')}-{z.get('databutlleti')}",
                "publicationTime": start,
                "validTime": valid(start, end if end and end > start else None),
                "regions": [region(rid, z.get("nom_zona"))],
                "dangerRatings": rating(z.get("grau_perill_primari")),
                "highlights": text(z.get("nota_text")),
                "avalancheActivity": comment(z.get("perill_text") or z.get("text_distribucio")),
                "snowpackStructure": comment(z.get("text_estat_mantell")),
                "tendency": [{"comment": text(z.get("text_tendencia"))}] if text(z.get("text_tendencia")) else [],
            }
        )
    return out


SMA_ZONES = {"nord": "AD-01", "centre": "AD-02", "sud": "AD-03"}


def smad(data, language):
    """Servei Meteorològic d'Andorra: a level on the European scale for each of three zones."""
    root = _xml(data)
    if root.tag != "weather":
        raise MappingError(f"root <{root.tag}> is no SMA snow status")
    # the date is month first: 12/06/2026 is the sixth of December
    start = local(f"{root.findtext('date')} 16:00", "Europe/Andorra", "%m/%d/%Y %H:%M")
    out = []
    for gp in root.iter("gp"):
        rid = SMA_ZONES.get(gp.get("id", ""))
        europe = next((n.get("idstate") for n in gp.iter("neige") if n.get("data") == "europeu"), None)
        if rid and start:
            out.append(
                {
                    "bulletinID": f"sma-{gp.get('id')}-{start[:10]}",
                    "publicationTime": start,
                    "validTime": valid(start),
                    "regions": [region(rid)],
                    "dangerRatings": rating(europe),
                }
            )
    return out


GOPR_REGIONS = {"Karkonosze": "PL-01", "Babia Góra": "PL-02", "Bieszczady": "PL-03"}


def gopr(data, language):
    """Górskie Ochotnicze Pogotowie Ratunkowe: CAAML's shape with its own keys, ids and languages."""
    doc = _json(data)
    items = doc.get("bulletins") if isinstance(doc, dict) else None
    if not isinstance(items, list):
        raise MappingError("no `bulletins` list")
    out = []
    for b in items:
        lang = str(b.get("lang", "")).lower()
        if language and lang != language:
            continue
        regions = [
            region(GOPR_REGIONS[r["name"]], r["name"]) for r in b.get("regions") or [] if r.get("name") in GOPR_REGIONS
        ]
        start = _offset_time((b.get("validTime") or {}).get("startTime"))
        if not regions or not start:
            continue
        out.append(
            {
                "bulletinID": b.get("bulletinId") or b.get("bulletin_id"),
                "lang": lang,
                "publicationTime": _offset_time(b.get("publicationTime")),
                "validTime": valid(start, _offset_time((b.get("validTime") or {}).get("endTime"))),
                "regions": regions,
                "dangerRatings": b.get("dangerRatings") or [{"mainValue": "no_rating"}],
                "highlights": text(b.get("highlights")),
                "snowpackStructure": comment(b.get("snowpackStructure")),
                "travelAdvisory": comment(b.get("travelAdvisory")),
                "weatherForecast": comment(b.get("weatherForecast")),
            }
        )
    return out


def _offset_time(value):
    """`2026-12-05 17:15:00+01:00` as UTC ISO 8601, or None."""
    try:
        moment = datetime.datetime.fromisoformat(str(value).strip().replace(" ", "T"))
    except ValueError:
        return None
    return moment.astimezone(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def naturvardsverket(data, language):
    """Naturvårdsverket's WFS: a feature per area, its forecast in the properties."""
    doc = _json(data)
    if not isinstance(doc, dict) or not isinstance(doc.get("features"), list):
        raise MappingError("no `features` list")
    out = []
    for f in doc["features"]:
        p = f.get("properties") or {}
        start = local(p.get("valid_from"), "Europe/Stockholm")
        if p.get("area_id") is None or not start:
            continue
        trend = text(p.get("trend_content"))
        out.append(
            {
                "bulletinID": f"naturvardsverket-{p.get('id')}",
                "publicationTime": local(p.get("change_date"), "Europe/Stockholm"),
                "validTime": valid(start, local(p.get("valid_to"), "Europe/Stockholm")),
                "regions": [region(f"SE-{int(p['area_id']):02d}", p.get("location"))],
                "dangerRatings": rating(p.get("risk")),
                "highlights": text(p.get("assessment_title")),
                "avalancheActivity": comment(p.get("assessment_content")),
                "snowpackStructure": comment(p.get("snow_content")),
                "weatherForecast": comment(p.get("weather_content")),
                "travelAdvisory": comment(p.get("recommendation")),
                "tendency": [{"comment": trend}] if trend else [],
            }
        )
    return out


NVE_PROBLEMS = (
    ("new snow", "new_snow"),
    ("wind", "wind_slab"),
    ("persistent", "persistent_weak_layers"),
    ("wet", "wet_snow"),
    ("glid", "gliding_snow"),
)


def nve(data, language):
    """NVE's varsom: one region's warnings for three days; RegId 0 is a day not yet warned."""
    items = _json(data)
    if not isinstance(items, list):
        raise MappingError("no list of warnings")
    out = []
    for w in items:
        start = local(w.get("ValidFrom"), "Europe/Oslo", "%Y-%m-%dT%H:%M:%S")
        if not w.get("RegId") or not start:
            continue
        out.append(
            {
                "bulletinID": f"nve-{w['RegId']}",
                "publicationTime": local(str(w.get("PublishTime", ""))[:19], "Europe/Oslo", "%Y-%m-%dT%H:%M:%S"),
                "validTime": valid(start, local(w.get("ValidTo"), "Europe/Oslo", "%Y-%m-%dT%H:%M:%S")),
                "regions": [region(f"NO-{w.get('RegionId')}", w.get("RegionName"))],
                "dangerRatings": rating(w.get("DangerLevel")),
                "highlights": text(w.get("MainText")),
                "avalancheActivity": comment(w.get("AvalancheDanger")),
                "snowpackStructure": comment(
                    "\n\n".join(t for t in (w.get("SnowSurface"), w.get("CurrentWeaklayers")) if isinstance(t, str))
                ),
                "weatherReview": comment(w.get("LatestAvalancheActivity")),
                "avalancheProblems": [p for p in map(_nve_problem, w.get("AvalancheProblems") or []) if p],
            }
        )
    return out


def _nve_problem(p):
    name = str(p.get("AvalancheProblemTypeName", "")).lower()
    kind = next((k for word, k in NVE_PROBLEMS if word in name), None)
    if not kind:
        return None
    bits = str(p.get("ValidExpositions") or "")
    height, fill = p.get("ExposedHeight1") or 0, p.get("ExposedHeightFill")
    elevation = {1: {"lowerBound": str(height)}, 2: {"upperBound": str(height)}}.get(fill) if height else None
    size = re.match(r"\s*(\d)", str(p.get("DestructiveSizeExtName") or ""))
    return {
        "problemType": kind,
        "aspects": [a for a, bit in zip(ASPECTS, bits) if bit == "1"],
        "elevation": elevation,
        "avalancheSize": int(size.group(1)) if size else None,
        "comment": text(p.get("TriggerSenitivityPropagationDestuctiveSizeText")),
    }


# regions METEOMONT alone warns for, which EAWS does not split
METEOMONT_REGIONS = {
    "LIGURIA": "IT-42",
    "EMILIA ROMAGNA": "IT-45",
    "TOSCANA": "IT-52",
    "ABRUZZO": "IT-65",
    "BASILICATA": "IT-77",
    "SICILIA": "IT-82",
}
RANK = ("no_snow", "no_rating", *LEVELS)


def meteomont(data, language):
    """METEOMONT Carabinieri: today's level per sub-sector, the highest kept for its region."""
    doc = _json(data)
    rows = ((doc.get("giorno0") or {}).get("previsioneValanga") if isinstance(doc, dict) else None) or []
    if not isinstance(rows, list):
        raise MappingError("no `giorno0.previsioneValanga` list")
    worst, day = {}, {}
    for r in rows:
        rid = METEOMONT_REGIONS.get(str(r.get("regione", "")).upper())
        if not rid:
            continue
        none = "no_snow" if "snow" in str(r.get("quotaN", "")).lower() else "no_rating"
        found = level(r.get("colorePericolo1"), none)
        worst[rid] = max(worst.get(rid, "no_snow"), found, key=RANK.index)
        day[rid] = str(r.get("dataRif", ""))[:10]
    out = []
    for rid in sorted(worst):
        start = local(f"{day[rid]} 00:00", "Europe/Rome")
        if start:
            out.append(
                {
                    "bulletinID": f"meteomont-{rid}-{day[rid]}",
                    "publicationTime": start,
                    "validTime": valid(start),
                    "regions": [region(rid)],
                    "dangerRatings": [{"mainValue": worst[rid]}],
                }
            )
    return out


def ukrhmc(data, language):
    """Ukrainian Hydrometeorological Center's map: a level per numbered area, one update time."""
    doc = _json(data)
    if not isinstance(doc, dict) or not isinstance(doc.get("OBJ"), list):
        raise MappingError("no `OBJ` list")
    start = local(str(doc.get("UPD", "")), "Europe/Kyiv", "%d.%m.%Y, %H:%M")
    out = []
    for area in (doc["OBJ"] or [[]])[0]:
        if start and isinstance(area, dict) and area.get("R"):
            out.append(
                {
                    "bulletinID": f"ukrhmc-{area['R']}-{start[:10]}",
                    "publicationTime": start,
                    "validTime": valid(start),
                    "regions": [region(f"UA-{int(area['R']):02d}")],
                    "dangerRatings": rating(area.get("L")),
                }
            )
    return out


AEMET_LEVELS = {"débil": 1, "limitado": 2, "notable": 3, "fuerte": 4, "muy fuerte": 5}
_WORD = r"(muy fuerte|fuerte|notable|limitado|débil)"
# a level word only beside "peligro" or its number: "débil" and "fuerte" also tell layers and wind
AEMET_SAID = (
    re.compile(rf"peligro[^.\n]{{0,40}}?\b{_WORD}\b"),
    re.compile(rf"\b{_WORD}\s*\(\s*[1-5]\s*\)"),
    re.compile(rf"\b[1-5]\s*[-–—]\s*{_WORD}\b"),
)
AEMET_ZONES = (
    ("navarro y aragon", ("ES-NA", "ES-JA", "ES-GA", "ES-SO", "ES-RI")),
    ("navarr", ("ES-NA",)),
    ("aragon", ("ES-JA", "ES-GA", "ES-SO", "ES-RI")),
)
SPANISH_MONTHS = (
    "enero",
    "febrero",
    "marzo",
    "abril",
    "mayo",
    "junio",
    "julio",
    "agosto",
    "septiembre",
    "octubre",
    "noviembre",
    "diciembre",
)


def aemet(data, language):
    """AEMET: free text whose level is said in the European scale's Spanish words."""
    root = _xml(data)
    words = root.findtext("TXT_PREDICCION")
    if root.tag != "ROOT" or words is None:
        raise MappingError(f"root <{root.tag}> is no AEMET mountain forecast")
    lower = words.lower()
    if "finalizada la campa" in lower:
        return []
    made = re.search(r"elaborado el d[ií]a (\d{1,2}) de (\w+) de (\d{4})", lower)
    if not made or made.group(2) not in SPANISH_MONTHS:
        raise MappingError("no date it was made")
    named = f"{root.get('nombre', '')} {lower[:300]}".lower()
    zones = next((rs for word, rs in AEMET_ZONES if word in named), None)
    if not zones:
        raise MappingError(f"no known zone in {root.get('nombre')!r}")
    said = [AEMET_LEVELS[m.group(1)] for pattern in AEMET_SAID for m in pattern.finditer(lower)]
    if not said:
        raise MappingError("no danger level said")
    day = f"{made.group(3)}-{SPANISH_MONTHS.index(made.group(2)) + 1:02d}-{int(made.group(1)):02d}"
    start = local(f"{day} 00:00", "Europe/Madrid")
    # made one day for the next, so it holds two
    end = day_after(day_after(start))
    body = re.sub(r"(?s)^.*?elaborado el d[ií]a[^\n]*\n", "", words, count=1, flags=re.I)
    return [
        {
            "bulletinID": f"aemet-{root.get('id', 'x')}-{day}",
            "publicationTime": start,
            "validTime": valid(start, end),
            "regions": [region(r) for r in zones],
            "dangerRatings": [{"mainValue": LEVELS[max(said) - 1]}],
            "avalancheActivity": comment(body),
        }
    ]


def nac_region(feature):
    """avalanche.org's zone as a region id, its center first: `US-NWAC-3030`; None without both."""
    if not isinstance(feature, dict):
        return None
    props = feature.get("properties") if isinstance(feature.get("properties"), dict) else {}
    center = re.sub(r"[^A-Z0-9]", "", str(props.get("center_id") or "").upper())
    number = feature.get("id")
    if not center or isinstance(number, bool) or not isinstance(number, int):
        return None
    return f"US-{center}-{number}"


def _nac_time(value):
    """A map-layer time as UTC ISO 8601: it names no zone, and is UTC (COAA issues 19 h PST, 03 UTC)."""
    try:
        moment = datetime.datetime.fromisoformat(str(value).strip())
    except ValueError:
        return None
    if moment.tzinfo:
        moment = moment.astimezone(datetime.timezone.utc)
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


def nac(data, language):
    """avalanche.org's map layer: a zone's highest level of the day, its advice and center's link."""
    doc = _json(data)
    if not isinstance(doc, dict) or not isinstance(doc.get("features"), list):
        raise MappingError("no `features` list")
    out = []
    for f in doc["features"]:
        rid = nac_region(f)
        props = f.get("properties") or {} if rid else {}
        start = _nac_time(props.get("start_date")) if props.get("start_date") else None
        # a zone without a forecast or out of season tells nothing for a day
        if not rid or not start or props.get("off_season") is True:
            continue
        end = _nac_time(props.get("end_date")) if props.get("end_date") else None
        warning = props.get("warning") if isinstance(props.get("warning"), dict) else {}
        nac_data = {
            "center": props.get("center"),
            "centerID": props.get("center_id"),
            "centerLink": props.get("center_link"),
            "forecast": props.get("link"),
            "warning": bool(warning.get("product")) or None,
        }
        out.append(
            {
                "bulletinID": f"nac-{f['id']}-{start}",
                "publicationTime": start,
                "validTime": valid(start, end if end and end > start else None),
                "regions": [region(rid, text(props.get("name")))],
                "dangerRatings": rating(props.get("danger_level")),
                "travelAdvisory": comment(props.get("travel_advice")),
                "customData": {"NAC": {k: v for k, v in nac_data.items() if v}},
            }
        )
    return out


# /api/region's titles of 2026-12-11; 14, "Outside Forecast Region", has no outline or forecast
NZAA_REGIONS = {
    1: "Tongariro",
    2: "Taranaki",
    4: "Arthur's Pass",
    5: "Craigieburn Range",
    6: "Mt Hutt",
    7: "Aoraki/Mt Cook",
    8: "Ohau",
    9: "Two Thumbs",
    10: "Queenstown",
    11: "Wanaka",
    12: "Fiordland",
    13: "Nelson Lakes",
    15: "Aspiring",
}
NZAA_PROBLEMS = (
    ("storm slab", "new_snow"),
    ("dry", "new_snow"),
    ("wind", "wind_slab"),
    ("persistent", "persistent_weak_layers"),
    ("wet", "wet_snow"),
    ("glide", "gliding_snow"),
    ("cornice", "cornices"),
)
NZAA_TEXTS = {
    "recent avalanche activity": "avalancheActivity",
    "current snowpack conditions": "snowpackStructure",
    "mountain weather": "weatherForecast",
    "sliding danger": "travelAdvisory",
}


def nzaa_region(number):
    """The Advisory's region number as a region id: `NZ-MSC-07`."""
    return f"NZ-MSC-{number:02d}"


def nzaa(data, language):
    """NZ Avalanche Advisory: each region's newest forecast, in bands of metres; closed bands left out."""
    doc = _json(data)
    items = doc.get("forecasts") if isinstance(doc, dict) else None
    if not isinstance(items, list):
        raise MappingError("no `forecasts` list")
    newest = {}
    for f in items:
        number = f.get("regionId") if isinstance(f, dict) else None
        if number in NZAA_REGIONS and str(f.get("created") or "") > str(
            (newest.get(number) or {}).get("created") or ""
        ):
            newest[number] = f
    out = []
    for number, f in sorted(newest.items()):
        start = local(str(f.get("created") or ""), "Pacific/Auckland", "%Y-%m-%d %H:%M:%S")
        ratings = _nzaa_ratings(f.get("altitudeDanger"))
        # a closed centre (−3) tells nothing, so a forecast closed in every band gives no bulletin
        if not start or not ratings:
            continue
        hours = re.match(r"\s*(\d+)\s*hrs", str(f.get("validPeriod") or ""))
        end = None
        if hours:
            moment = datetime.datetime.strptime(start, "%Y-%m-%dT%H:%M:%SZ") + datetime.timedelta(hours=int(hours[1]))
            end = moment.strftime("%Y-%m-%dT%H:%M:%SZ")
        bulletin = {
            "bulletinID": f"nzaa-{f.get('id')}",
            "publicationTime": local(str(f.get("lastEdited") or ""), "Pacific/Auckland", "%Y-%m-%d %H:%M:%S") or start,
            "validTime": valid(start, end),
            "regions": [region(nzaa_region(number), NZAA_REGIONS[number])],
            "dangerRatings": ratings,
            "highlights": text(f.get("importantInformation")),
            "avalancheProblems": [p for p in map(_nzaa_problem, f.get("avalancheDangers") or []) if p],
        }
        for info in f.get("additionalInformation") or []:
            key = NZAA_TEXTS.get(str((info or {}).get("title", "")).strip().lower())
            if key and comment(info.get("content")):
                bulletin[key] = comment(info.get("content"))
        own = {"confidence": f.get("confidenceLevel"), "confidenceReasons": f.get("confidenceReasons") or None}
        bulletin["customData"] = {"NZAA": {k: v for k, v in own.items() if v}}
        out.append(bulletin)
    return out


def _nzaa_ratings(bands):
    """The bands top down: above the first's `altitudeFrom`, between, and below the second's."""
    if not isinstance(bands, list) or not all(isinstance(b, dict) for b in bands):
        return []
    out = []
    for i, band in enumerate(bands):
        try:
            rating = int(band.get("rating"))
        except (TypeError, ValueError):
            continue
        if rating == -3:
            continue
        word = "no_snow" if rating == -2 else level(rating)
        # the lowest band repeats the middle's lower bound as its own `altitudeFrom`
        if i == len(bands) - 1 and i > 0:
            bound = {"upperBound": _metres(bands[i - 1].get("altitudeFrom"))}
        else:
            bound = {"lowerBound": _metres(band.get("altitudeFrom")), "upperBound": _metres(band.get("altitudeTo"))}
        bound = {k: v for k, v in bound.items() if v}
        out.append({"mainValue": word, "elevation": bound} if bound else {"mainValue": word})
    return out


def _metres(value):
    try:
        return str(int(value))
    except (TypeError, ValueError):
        return None


def _nzaa_problem(p):
    if not isinstance(p, dict):
        return None
    name = str((p.get("character") or {}).get("title") or "") if isinstance(p.get("character"), dict) else ""
    kind = next((k for word, k in NZAA_PROBLEMS if word in name.lower()), None)
    if not kind:
        return None
    # the aspects named under either band are the ones the problem lies on; their values say nothing
    bands = p.get("aspects") if isinstance(p.get("aspects"), dict) else {}
    named = {a.upper() for b in bands.values() if isinstance(b, dict) for a in b}
    size = p.get("size")
    own = {"name": name, "likelihood": p.get("likelihood"), "size": size, "trend": p.get("trend")}
    return {
        "problemType": kind,
        "aspects": [a for a in ASPECTS if a in named],
        "avalancheSize": size if isinstance(size, int) and not isinstance(size, bool) and 1 <= size <= 5 else None,
        "comment": text(p.get("description")),
        "customData": {"NZAA": {k: v for k, v in own.items() if v is not None}},
    }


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


def _avcan_bulletin(product, regions):
    report = _dict(product.get("report"))
    start = _nac_time(str(report.get("dateIssued") or "").replace("Z", "+00:00"))
    if not start or not report.get("id"):
        return None
    end = _nac_time(str(report.get("validUntil") or "").replace("Z", "+00:00"))
    # the first day is the one the bulletin is issued for
    days = report.get("dangerRatings") or []
    ratings = _dict(_dict(days[0] if days else None).get("ratings"))
    bands = {band: _avcan_word(ratings.get(band)) for band in ("alp", "tln", "btl")}
    lower = max(bands["tln"], bands["btl"], key=("no_rating", *LEVELS).index)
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
            {"mainValue": bands["alp"], "elevation": {"lowerBound": "treeline"}},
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


# formats that need more than their own document: what each fetches beside it
FOLLOW = {"avcan-json": avcan_follow}


FORMATS = {
    "hscr-json": hscr,
    "sais-json": sais,
    "imo-json": imo,
    "icgc-json": icgc,
    "sma-xml": smad,
    "gopr-json": gopr,
    "naturvardsverket-json": naturvardsverket,
    "nve-json": nve,
    "meteomont-json": meteomont,
    "ukrhmc-json": ukrhmc,
    "aemet-xml": aemet,
    "nac-json": nac,
    "nzaa-json": nzaa,
    "avcan-json": avcan,
}
