#!/usr/bin/env python3
"""Every EAWS service's bulletin API, from regions.avalanches.org's outline, into the sources config.

outline.geojson (one feature per region, its services in `aws`)
  → each service's API, one address per language, `{region}` and `{lang}` filled
  → languages that answer neither at `latest` nor dated over the past year left out
  → one document fetched and read as CAAML    readable: a source; else `unsupported`, with why
  → config/avalanche-bulletins.json           its own sources kept, the outline's replaced

python3 workers/avalanche/outline.py [--config=config/avalanche-bulletins.json] [--dry-run]
"""

import argparse
import datetime
import json
import os
import re
import sys
import unicodedata

import caaml
import pages
from collect import Fetcher, log, missing

_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
LANGUAGE = re.compile(r"^[a-z]{2}$")
NAMES = "https://regions.avalanches.org/micro-regions_names/{language}.json"
# weekly over the past year: the last whole season, whichever hemisphere
PAST_DAYS = range(0, 366, 7)


def slug(text):
    plain = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", plain.lower()).strip("-")


def covers(region, regions):
    """Whether `region` is one of `regions` or lies inside one."""
    return any(region == r or region.startswith(r + "-") for r in regions)


def site_languages(url):
    return [k for k, v in url.items() if LANGUAGE.match(k) and isinstance(v, str)]


def primary_language(site, languages):
    """The service's own language: its site's first that is not English, where the API has it."""
    for lang in site:
        if lang != "en" and lang in languages:
            return lang
    return "en" if "en" in languages else (languages[0] if languages else None)


def addresses(url, region):
    """Each language's address of a service's API; None as the key where the outline names none."""
    api = url.get("api")
    if not isinstance(api, str):
        return {}
    api = api.replace("{region}", region)
    own = {k[4:]: v for k, v in url.items() if k.startswith("api:") and LANGUAGE.match(k[4:])}
    if "{lang}" in api:
        languages = url.get("api:lang") or site_languages(url)
        return {lang: api.replace("{lang}", lang) for lang in languages}
    out = {lang: v.replace("{region}", region) for lang, v in own.items()}
    # the bare address serves whichever language the site lists that no `api:xx` claims
    rest = [lang for lang in site_languages(url) if lang not in out]
    out[rest[0] if len(rest) == 1 else None] = api
    return out


def dated(url, region, languages):
    """Each language's address on `{date}` from the outline's `api:date`, where it names one."""
    api = url.get("api:date")
    if not isinstance(api, str):
        return {}
    api = api.replace("{region}", region)
    if "{lang}" in api:
        return {lang: api.replace("{lang}", lang) for lang in languages}
    return {languages[0]: api} if len(languages) == 1 else {}


def answers(address, fetch):
    """True when the address serves a document, False when the server has none, None if unknown."""
    try:
        fetch(address)
        return True
    except OSError as exc:
        return False if missing(exc) else None


def live(service, primary, fetch, today):
    """Its languages answering at `latest`, else on the past year's newest day; None if unknown."""
    docs = {lang: a for lang, a in service["docs"].items() if lang and "{date}" not in a}
    if not docs:
        return None
    now = {lang: answers(a, fetch) for lang, a in docs.items()}
    if any(now.values()):
        return sorted(lang for lang, ok in now.items() if ok is not False)
    if None in now.values():
        return None
    days = dated(service["url"], sorted(service["regions"])[0], sorted(docs))
    first = primary if primary in days else next(iter(sorted(days)), None)
    for back in PAST_DAYS if first else ():
        day = (today - datetime.timedelta(days=back)).isoformat()
        ok = answers(days[first].replace("{date}", day), fetch)
        if ok is None:
            return None
        if ok:
            then = {lang: answers(a.replace("{date}", day), fetch) for lang, a in days.items()}
            return sorted(lang for lang, got in then.items() if got is not False)
    return [] if days else None


def services(outline):
    """The outline's services, one per set of addresses, each with every region it covers."""
    found = {}
    for feature in outline.get("features", []):
        props = feature.get("properties") or {}
        region = props.get("id")
        for aws in props.get("aws") or []:
            url = aws.get("url") or {}
            docs = addresses(url, region)
            key = (aws.get("name"), tuple(sorted((k or "", v) for k, v in docs.items())))
            entry = found.setdefault(key, {"name": aws.get("name", region), "url": url, "docs": docs, "regions": []})
            entry["regions"].append(region)
    # a region the outline gives a service's name but no API is told in that service's data
    read = {name: e for (name, _), e in found.items() if e["docs"]}
    for (name, _), e in list(found.items()):
        if not e["docs"] and name in read:
            read[name]["regions"] += e["regions"]
            del found[(name, _)]
    return list(found.values())


def why_not(docs):
    """Why the run cannot read these addresses as they stand, or None."""
    if not docs:
        return "the outline names no API"
    for address in docs.values():
        if not address.startswith("https://"):
            return "its API is not HTTPS"
        if "{micro_region}" in address:
            return "its API takes one micro-region at a time"
    return None


def probe(docs, primary, regions, fetch):
    """Why one of the service's documents does not read as CAAML for its regions, and its bulletins."""
    address = docs.get(primary) or next(iter(docs.values()))
    address = address.replace("{date}", datetime.date.today().isoformat())
    try:
        bulletins = caaml.parse(fetch(address), None, primary)
    except OSError as exc:
        if "caaml" in address.lower():
            log(f"    … unreachable now, kept for its CAAML address: {str(exc)[:120]}")
            return None, []
        return f"unreachable: {str(exc)[:120]}", []
    except caaml.CaamlError as exc:
        return f"not CAAML: {str(exc)[:120]}", []
    if not bulletins:
        return "not CAAML: no bulletin with a bulletinID", []
    ids = sorted({r["regionID"] for b in bulletins for r in b.get("regions", [])})
    if not any(covers(i, regions) for i in ids):
        return f"its regions are not EAWS micro-regions ({', '.join(ids[:3]) or 'none'})", bulletins
    return None, bulletins


def own_language(bulletins):
    """The one language a document's bulletins are written in, or None."""
    found = {str(b.get("lang", "")).lower()[:2] for b in bulletins}
    return found.pop() if len(found) == 1 and LANGUAGE.match(next(iter(found))) else None


def source_of(service, primary):
    url, regions = service["url"], sorted(service["regions"])
    docs = {lang: a for lang, a in service["docs"].items() if lang}
    entry = {
        "id": slug(f"{regions[0]} {service['name']}"),
        "name": service["name"],
        "provider": service["name"],
    }
    website = next(
        (url[k] for k in (primary, "en", *site_languages(url)) if k and str(url.get(k, "")).startswith("https://")),
        None,
    )
    if website:
        entry["website"] = website
    entry |= {
        "countries": sorted({r[:2] for r in regions}),
        "regions": regions,
        "from": "outline",
        "primaryLanguage": primary,
        "bulletins": [{"language": lang, "format": "caaml6-json", "url": docs[lang]} for lang in sorted(docs)],
        "regionNames": NAMES,
        "api": api_of(service),
    }
    return entry


def api_of(service):
    """The outline's API addresses of a service, as it writes them: what a change is told by."""
    url = service["url"]
    return [url[k] for k in sorted(url) if (k == "api" or k.startswith("api:")) and isinstance(url[k], str)]


def unsupported_of(service, reason):
    regions = sorted(service["regions"])
    return {
        "id": slug(f"{regions[0]} {service['name']}"),
        "name": service["name"],
        "regions": regions,
        "api": api_of(service),
        "reason": reason,
    }


def shares(regions, others):
    """Whether a region of either list is, or lies inside, one of the other's."""
    return any(covers(r, others) for r in regions) or any(covers(r, regions) for r in others)


def owners(service, own):
    """The config's own sources that read the service: by its name, or by its regions."""
    regions = set(service["regions"])
    named = [s for s in own if s.get("name") == service["name"] and shares(regions, s.get("regions", []))]
    return named or [s for s in own if regions & set(s.get("regions", []))]


def from_pages(source):
    """Whether the source is read from web pages or pictures alone."""
    formats = {b.get("format") for b in source.get("bulletins", [])}
    return bool(formats) and formats <= set(pages.FORMATS)


def replaced(service, own):
    """Whether a source of the config's own reads the service: by its name, or every region of it."""
    regions = set(service["regions"])
    # a page or a picture stands in for no service whose data it lacks
    owned = {r for s in own if not from_pages(s) for r in s.get("regions", [])}
    named = any(s.get("name") == service["name"] and shares(regions, s.get("regions", [])) for s in own)
    return named or regions <= owned


def imported(config, outline, fetch, today=None):
    """The config with the outline's services as sources, or as unsupported where unreadable."""
    mine = [s for s in config["sources"] if s.get("from") != "outline"]
    # the outline rewrites the API of the sources it lists; one it does not list keeps its own
    own = [{k: v for k, v in s.items() if k != "api"} for s in mine]
    today = today or datetime.date.today()
    sources, unsupported = [], []
    for service in sorted(services(outline), key=lambda s: (sorted(s["regions"])[0], s["name"])):
        label = f"{', '.join(sorted(service['regions']))} – {service['name']}"
        if replaced(service, own):
            log(f"  = {label}: a source of the config's own reads it")
            for s in owners(service, own):
                s["api"] = sorted({*s.get("api", []), *api_of(service)})
            continue
        docs = service["docs"]
        languages = [lang for lang in docs if lang]
        primary = primary_language(site_languages(service["url"]), languages)
        reason = why_not(docs)
        one = len(docs) == 1
        alive = None if reason else live(service, primary, fetch, today)
        if alive == []:
            reason = "no language answers, at latest or on any day of the past year"
        elif alive and set(alive) < set(languages):
            log(f"  - {label}: {', '.join(sorted(set(languages) - set(alive)))} never answer, left out")
            service["docs"] = docs = {lang: a for lang, a in docs.items() if lang in alive or not lang}
            languages = [lang for lang in docs if lang]
            primary = primary_language(site_languages(service["url"]), languages)
        if not reason:
            reason, bulletins = probe(docs, primary, service["regions"], fetch)
            if not reason and one:
                # one address: the document says its language better than the site does
                lang = own_language(bulletins) or primary
                service["docs"] = docs = {lang: next(iter(docs.values()))} if lang else docs
                primary, languages = lang, [lang] if lang else []
            reason = reason or (None if primary else "its API names no language")
        if reason:
            unsupported.append(unsupported_of(service, reason))
            log(f"  ✘ {label}: {reason}")
            continue
        sources.append(source_of(service, primary))
        log(f"  ✔ {label}: {', '.join(sorted(languages))}, {primary} kept whole")
    for s, was in zip(own, mine):
        if "api" not in s and "api" in was:
            s["api"] = was["api"]
    out = dict(config)
    out["sources"] = own + sources
    out["unsupported"] = unsupported
    return out


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--config", default=os.path.join(_ROOT, "config", "avalanche-bulletins.json"))
    p.add_argument("--dry-run", action="store_true", help="print what would change, write nothing")
    args = p.parse_args(argv)
    with open(args.config, encoding="utf-8") as f:
        config = json.load(f)
    fetch = Fetcher(config.get("settings", {}))
    url = config["outline"]["url"]
    log(f"Outline {url}")
    out = imported(config, json.loads(fetch(url)), fetch)
    log(f"{len(out['sources'])} sources, {len(out['unsupported'])} services waiting for a mapping")
    if args.dry_run:
        return 0
    with open(args.config, "w", encoding="utf-8") as f:
        f.write(dumps(out))
    log(f"Wrote {args.config}")
    return 0


def dumps(config, indent=""):
    """The config as the repo keeps it: a list of plain values or a flat object on one line."""
    inner = indent + "  "
    if isinstance(config, dict) and config:
        if all(not isinstance(v, (dict, list)) for v in config.values()) and indent:
            return json.dumps(config, ensure_ascii=False)
        items = [f"{inner}{json.dumps(k, ensure_ascii=False)}: {dumps(v, inner)}" for k, v in config.items()]
        text = "{\n" + ",\n".join(items) + "\n" + indent + "}"
    elif isinstance(config, list) and config:
        if all(not isinstance(v, (dict, list)) for v in config):
            return json.dumps(config, ensure_ascii=False)
        text = "[\n" + ",\n".join(inner + dumps(v, inner) for v in config) + "\n" + indent + "]"
    else:
        text = json.dumps(config, ensure_ascii=False)
    return text if indent else text + "\n"


if __name__ == "__main__":
    sys.exit(main())
