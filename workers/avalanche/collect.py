#!/usr/bin/env python3
"""Every configured avalanche bulletin, in all its languages, gathered into one bulletin.json.

config/avalanche-bulletins.json
  → each source's documents, one per language (CAAML v5 XML, v6 XML or v6 JSON)
  → caaml.py                 one shape, CAAML v6 JSON's
  → merged by bulletin       the primary language's bulletin, the others' words in `translations`
  → EAWS region names        for documents that name no region (CAAML v5)
  → duplicates left out      a bulletin or a region told twice; the region's own service wins
  → each source's state      out of season, or stale since its newest bulletin in season
  → bulletin.json            a CAAML v6 collection any v6 reader takes, with the run's sources
  → bulletins/<region>.json  the same, cut to the bulletins of one micro-region (a range's own)
  → avalanche/<continent>/bulletin.json  the same, cut to one continent (the app's choice)

python3 workers/avalanche/collect.py [--config=config/avalanche-bulletins.json] [--out=bulletin.json]
"""

import argparse
import datetime
import json
import os
import sys
import time
import urllib.error
import urllib.request

import caaml
from continents import UnknownCountry, continent_of, continents

VERSION = 1
_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TEXT_KEYS = ("highlights", *caaml.TEXT_GROUPS)
SCHEMA = "https://raw.githubusercontent.com/skifahrer/schemas/master/schema/v1/avalanche-bulletin.schema.json"
STALE_DAYS = 7
# beside the output, one file per micro-region, so a range downloads its bulletin alone
REGIONS_DIR = "bulletins"
# beside the output too, one folder per continent with the outlines regions.py writes
CONTINENTS_DIR = "avalanche"
NOTHING = "no bulletins in the document"


def log(message):
    print(message, flush=True)


def now_iso():
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class Fetcher:
    """HTTP GET with retries, logging each try's size and time."""

    def __init__(self, settings):
        self.timeout = settings.get("timeoutSeconds", 30)
        self.retries = max(1, settings.get("retries", 3))
        self.delay = settings.get("retryDelaySeconds", 5)
        self.agent = settings.get("userAgent", "riki-maps-avalanche-bulletin")

    def __call__(self, url):
        last = None
        for attempt in range(1, self.retries + 1):
            started = time.monotonic()
            try:
                req = urllib.request.Request(url, headers={"User-Agent": self.agent})
                with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                    data = resp.read()
                log(f"    ↓ {url} – {len(data):,} B in {time.monotonic() - started:.1f} s")
                return data
            except (urllib.error.URLError, OSError) as exc:
                last = exc
                log(f"    ✘ {url} – try {attempt}/{self.retries}: {exc}")
                if missing(exc):
                    break
                if attempt < self.retries:
                    time.sleep(self.delay)
        raise OSError(f"{url}: {last}") from last


def missing(exc):
    """Whether a fetch failed because the server has no such document, not for the network."""
    cause = exc if isinstance(exc, urllib.error.HTTPError) else exc.__cause__
    return isinstance(cause, urllib.error.HTTPError) and cause.code in (404, 410)


def fetch_documents(source, fetch, today=None):
    """Each language's bulletins of a source, and what each fetch did."""
    documents, parsed = [], {}
    today = today or now_iso()[:10]
    get = paced(fetch, source.get("crawlDelaySeconds"))
    for doc in source.get("bulletins", []):
        lang, fmt, url = doc["language"], doc.get("format"), doc["url"].replace("{date}", today)
        entry = {"language": lang, "format": fmt or "auto", "url": url}
        try:
            bulletins = []
            for each in addresses(url, source.get("microRegions")):
                data = caaml.follow(get(each), fmt, each, get)
                if data is not None:
                    bulletins += caaml.parse(data, fmt, lang)
            if not bulletins:
                raise caaml.CaamlError(NOTHING)
            parsed[lang] = bulletins
            entry.update(status="ok", bulletins=len(bulletins))
            log(f"    ✔ {lang}: {len(bulletins)} bulletins ({fmt or 'told from the document'})")
        except (OSError, caaml.CaamlError) as exc:
            entry.update(status="failed", error=str(exc)[:300], nothing=missing(exc) or str(exc) == NOTHING)
            log(f"    ✘ {lang}: {exc}")
        documents.append(entry)
    return parsed, documents


def paced(fetch, seconds):
    """`fetch` waiting `seconds` before each request, as a site's Crawl-delay asks."""
    if not seconds:
        return fetch

    def waiting(url):
        time.sleep(seconds)
        return fetch(url)

    return waiting


def addresses(url, micro_regions):
    """The addresses of one document, one per micro-region where the API takes them singly."""
    if "{micro_region}" not in url:
        return [url]
    return [url.replace("{micro_region}", m) for m in micro_regions or []]


def in_season(season, day):
    """Whether `day` (YYYY-MM-DD) lies in `[first, last]` (MM-DD), over New Year where first > last."""
    if not season:
        return True
    first, last, md = season[0], season[1], day[5:10]
    return first <= md <= last if first <= last else md >= first or md <= last


def newest(parsed):
    """When the newest bulletin of every language read was published, or None."""
    times = [
        b.get("publicationTime") or (b.get("validTime") or {}).get("startTime") for bs in parsed.values() for b in bs
    ]
    return max((t for t in times if t), default=None)


def stale_since(published, now):
    """`published` if it is over STALE_DAYS before `now`: the feed answers but stands still."""
    if not published:
        return None
    cutoff = datetime.datetime.strptime(now, "%Y-%m-%dT%H:%M:%SZ") - datetime.timedelta(days=STALE_DAYS)
    return published if published < cutoff.strftime("%Y-%m-%dT%H:%M:%SZ") else None


def current(bulletins, now):
    """The bulletins still worth showing: none whose validity ended two days before `now`."""
    cutoff = (datetime.datetime.strptime(now, "%Y-%m-%dT%H:%M:%SZ") - datetime.timedelta(days=2)).strftime(
        "%Y-%m-%dT%H:%M:%SZ"
    )
    kept = [b for b in bulletins if ((b.get("validTime") or {}).get("endTime") or "9") > cutoff]
    if len(kept) < len(bulletins):
        log(f"  {len(bulletins) - len(kept)} bulletins ended before {cutoff}, left out")
    return kept


def merge(source, parsed, names=None):
    """Bulletins keyed by id: the primary language's whole, every other language's words."""
    names = names or {}
    order = sorted(parsed, key=lambda lang: (lang != source.get("primaryLanguage"), lang))
    merged = {}
    for lang in order:
        for b in parsed[lang]:
            out = merged.get(b["bulletinID"])
            if out is None:
                merged[b["bulletinID"]] = primary(source, b, names)
                continue
            words = translation(b, names.get(lang, {}))
            if words and lang != out.get("lang"):
                out.setdefault("translations", {})[lang] = words
    return list(merged.values())


def primary(source, b, names):
    """A bulletin in its primary language, named as the source and with every region named."""
    out = dict(b)
    lang = b.get("lang")
    out["regions"] = [r if r.get("name") else _named(r, names.get(lang, {})) for r in b.get("regions", [])]
    custom = dict(b.get("customData") or {})
    provider = {k: v for k, v in (("name", source.get("provider")), ("website", source.get("website"))) if v}
    # a service publishing for others names whose forecast it is
    provider = (custom.get("RIKI") or {}).get("provider") or provider
    if provider:
        out["source"] = {"provider": provider}
    custom["RIKI"] = {"sourceID": source["id"]}
    out["customData"] = custom
    return out


def _named(region, table):
    name = table.get(region["regionID"])
    return region | {"name": name} if name else region


def translation(b, table):
    """A bulletin's words in another language: texts, region names and problem comments."""
    out = {k: b[k] for k in TEXT_KEYS if b.get(k)}
    tendency = [{k: t[k] for k in ("highlights", "comment") if t.get(k)} for t in b.get("tendency", [])]
    if any(tendency):
        out["tendency"] = tendency
    regions = {r["regionID"]: r.get("name") or table.get(r["regionID"]) for r in b.get("regions", [])}
    regions = {k: v for k, v in regions.items() if v}
    if regions:
        out["regions"] = regions
    comments = [p.get("comment") for p in b.get("avalancheProblems", [])]
    if any(comments):
        out["avalancheProblems"] = [{"comment": c} if c else {} for c in comments]
    return out


def region_names(source, languages, fetch):
    """EAWS names of every region, by language, then region id."""
    template = source.get("regionNames")
    out = {}
    if not template:
        return out
    for lang in languages:
        url = template.replace("{language}", lang)
        try:
            table = json.loads(fetch(url))
        except (OSError, ValueError) as exc:
            log(f"::warning::{source['id']} names in {lang}: {exc}")
            continue
        out[lang] = {k: v for k, v in table.items() if isinstance(v, str)} if isinstance(table, dict) else {}
    return out


def needs_names(parsed):
    return any(not r.get("name") for bs in parsed.values() for b in bs for r in b.get("regions", []))


def previous_of(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def source_of(b):
    return ((b.get("customData") or {}).get("RIKI") or {}).get("sourceID")


def carry_over(previous, source_id, now):
    """The last file's bulletins of a source that failed, while still valid, marked stale."""
    kept = []
    for b in (previous or {}).get("bulletins", []):
        if source_of(b) == source_id and (b.get("validTime") or {}).get("endTime", "") > now:
            b = dict(b)
            b["customData"] = dict(b["customData"])
            b["customData"]["RIKI"] = {"sourceID": source_id, "stale": True}
            kept.append(b)
    return kept


def build(config, fetch, previous=None, now=None):
    """The whole bulletin.json document and whether any source gave anything."""
    now = now or now_iso()
    sources, bulletins = [], []
    for source in config["sources"]:
        if source.get("awaits"):
            log(f"{source['id']}: left out, awaits {source['awaits']}")
            continue
        started = time.monotonic()
        log(f"::group::{source['id']} – {source.get('name', '')}")
        parsed, documents = fetch_documents(source, fetch, now[:10])
        nothing = [d.pop("nothing", False) for d in documents]
        season = in_season(source.get("season") or config.get("settings", {}).get("season"), now[:10])
        ok = [d["language"] for d in documents if d["status"] == "ok"]
        keys = ("id", "name", "provider", "website", "licence", "countries", "regions")
        entry = {k: source[k] for k in keys if k in source}
        if ok:
            names = region_names(source, ok, fetch) if needs_names(parsed) else {}
            found = current(merge(source, parsed, names), now)
            entry["status"] = "ok" if len(ok) == len(documents) else "partial"
            since = stale_since(newest(parsed), now) if season else None
            if since:
                entry["staleSince"] = since
                log(f"::warning::{source['id']}: stale since {since[:10]}, its newest bulletin")
            bulletins += found
            regions = {r["regionID"] for b in found for r in b["regions"]}
            unnamed = sorted({r["regionID"] for b in found for r in b["regions"] if not r.get("name")})
            if unnamed:
                log(f"::warning::{source['id']}: no name for {', '.join(unnamed)}")
            log(f"  {len(found)} bulletins over {len(regions)} regions, languages {', '.join(ok)}")
        else:
            kept = carry_over(previous, source["id"], now)
            bulletins += kept
            if not season or all(nothing):
                entry["status"] = "out-of-season"
                log(f"  out of season: {'nothing published' if season else 'outside its season'}; kept {len(kept)}")
            else:
                entry["status"] = "stale" if kept else "failed"
                log(f"::warning::{source['id']}: every document failed; kept {len(kept)} still valid from before")
        if entry["status"] != "out-of-season":
            for d in documents:
                if d["status"] == "failed":
                    log(f"::warning::{source['id']} {d['language']}: {d['error']}")
        entry.update(languages=ok, documents=documents)
        sources.append(entry)
        log(f"  done in {time.monotonic() - started:.1f} s")
        log("::endgroup::")
    owners = {s["id"]: s.get("regions", []) for s in config["sources"]}
    bulletins, duplicates = deduplicated(bulletins, owners)
    languages = sorted({lang for b in bulletins for lang in [b.get("lang"), *b.get("translations", {})] if lang})
    doc = {
        "$schema": SCHEMA,
        "version": VERSION,
        "generatedAt": now,
        "languages": languages,
        "sources": sources,
        "duplicates": duplicates,
        "bulletins": by_region(bulletins),
    }
    return doc, any(s["status"] != "failed" for s in sources)


def covers(region, regions):
    """Whether `region` is one of `regions` or lies inside one."""
    return any(region == r or region.startswith(r + "-") for r in regions)


def owns(b, owners):
    """Whether the bulletin's source warns for every region it names."""
    regions = owners.get(source_of(b), [])
    return bool(regions) and all(covers(r["regionID"], regions) for r in b["regions"])


def overlaps(a, b):
    va, vb = a.get("validTime") or {}, b.get("validTime") or {}
    starts = max(va.get("startTime", ""), vb.get("startTime", ""))
    ends = min(va.get("endTime") or "9", vb.get("endTime") or "9")
    return starts < ends


def better(a, b, owners, region=None):
    """Whether `a` should stay over `b`: the region's own service, then the newer, then more languages."""

    def rank(x):
        own = covers(region, owners.get(source_of(x), [])) if region else owns(x, owners)
        return (own, x.get("publicationTime", ""), len(x.get("translations", {})))

    return rank(a) >= rank(b)


def deduplicated(bulletins, owners):
    """The bulletins with each told only once, and a line for every copy left out."""
    duplicates, by_id = [], {}
    for b in bulletins:
        kept = by_id.get(b["bulletinID"])
        if kept is None:
            by_id[b["bulletinID"]] = b
            continue
        stay, go = (kept, b) if better(kept, b, owners) else (b, kept)
        for lang, words in go.get("translations", {}).items():
            if lang != stay.get("lang"):
                stay.setdefault("translations", {}).setdefault(lang, words)
        by_id[b["bulletinID"]] = stay
        duplicates.append({"bulletinID": b["bulletinID"], "kept": source_of(stay), "dropped": source_of(go)})
        log(f"  ⧉ bulletin {b['bulletinID']}: {source_of(stay)} kept, {source_of(go)}'s copy left out")
    unique = list(by_id.values())
    holders = {}
    for b in unique:
        for r in b["regions"]:
            holders.setdefault(r["regionID"], []).append(b)
    for region, held in sorted(holders.items()):
        for i, a in enumerate(held):
            for other in held[i + 1 :]:
                if not overlaps(a, other) or not any(r["regionID"] == region for r in a["regions"]):
                    continue
                if not any(r["regionID"] == region for r in other["regions"]):
                    continue
                stay, go = (a, other) if better(a, other, owners, region) else (other, a)
                go["regions"] = [r for r in go["regions"] if r["regionID"] != region]
                duplicates.append(
                    {
                        "bulletinID": go["bulletinID"],
                        "regionID": region,
                        "kept": source_of(stay),
                        "dropped": source_of(go),
                    }
                )
                log(
                    f"  ⧉ region {region}: {source_of(stay)}'s {stay['bulletinID'][:8]} kept, "
                    f"left out of {source_of(go)}'s {go['bulletinID'][:8]}"
                )
    emptied = [b for b in unique if not b["regions"]]
    for b in emptied:
        log(f"  ⧉ bulletin {b['bulletinID']} of {source_of(b)}: every region told elsewhere, left out")
    return [b for b in unique if b["regions"]], duplicates


def by_region(bulletins):
    """The bulletins by their first micro-region's id, each one's regions in that order too."""
    for b in bulletins:
        b["regions"] = sorted(b["regions"], key=lambda r: r["regionID"])
    return sorted(bulletins, key=lambda b: (b["regions"][0]["regionID"], b["bulletinID"]))


def regional(doc, known=()):
    """Each micro-region's own collection: the bulletins naming it, the sources they come from.

    A region in `known` that no bulletin names any more keeps an empty collection.
    """
    held = {}
    for b in doc["bulletins"]:
        for r in b["regions"]:
            held.setdefault(r["regionID"], []).append(b)
    out = {}
    for region in sorted(set(held) | set(known)):
        bulletins = held.get(region, [])
        ids = {source_of(b) for b in bulletins}
        languages = {lang for b in bulletins for lang in [b.get("lang"), *b.get("translations", {})] if lang}
        out[region] = {
            "$schema": doc["$schema"],
            "version": doc["version"],
            "generatedAt": doc["generatedAt"],
            "region": region,
            "languages": sorted(languages),
            "sources": [s for s in doc["sources"] if s["id"] in ids],
            "bulletins": bulletins,
        }
    return out


def write_regional(doc, folder):
    """`<folder>/<region>.json` for every micro-region, the ones written before kept."""
    os.makedirs(folder, exist_ok=True)
    known = [n[: -len(".json")] for n in os.listdir(folder) if n.endswith(".json")]
    files = regional(doc, known)
    for region, part in files.items():
        with open(os.path.join(folder, f"{region}.json"), "w", encoding="utf-8") as f:
            f.write(json.dumps(part, ensure_ascii=False, indent=1) + "\n")
    return files


def placed(code, unknown):
    """The continent of a region or country code, or None with the code noted in `unknown`."""
    try:
        return continent_of(code)
    except UnknownCountry:
        unknown.add(code)
        return None


def by_continent(doc, served=()):
    """Each continent's own collection, and the region and country codes no continent holds.

    A continent in `served` or with a source gets a collection even without a bulletin.
    """
    unknown = set()
    sources = {}
    for s in doc["sources"]:
        for country in s.get("countries", []):
            sources.setdefault(placed(country, unknown), set()).add(s["id"])
    held = {}
    for b in doc["bulletins"]:
        keys = {placed(r["regionID"], unknown) for r in b["regions"]}
        for key in keys:
            held.setdefault(key, []).append(b)
    out = {}
    for key in continents():
        if key not in served and key not in sources and key not in held:
            continue
        bulletins = held.get(key, [])
        ids = sources.get(key, set()) | {source_of(b) for b in bulletins}
        told = {b["bulletinID"] for b in bulletins}
        languages = {lang for b in bulletins for lang in [b.get("lang"), *b.get("translations", {})] if lang}
        out[key] = {
            "$schema": doc["$schema"],
            "version": doc["version"],
            "generatedAt": doc["generatedAt"],
            "continent": key,
            "languages": sorted(languages),
            "sources": [s for s in doc["sources"] if s["id"] in ids],
            "duplicates": [
                d
                for d in doc.get("duplicates", [])
                if (placed(d["regionID"], unknown) == key if "regionID" in d else d["bulletinID"] in told)
            ],
            "bulletins": bulletins,
        }
    return out, sorted(unknown)


def served_continents(folder):
    """The continents the outlines' index offers, and those already given a bulletin.json."""
    index = previous_of(os.path.join(folder, "index.json"))
    entries = index.get("continents") if isinstance(index, dict) else None
    keys = {e.get("key") for e in entries or [] if isinstance(e, dict)}
    return keys | {k for k in continents() if os.path.exists(os.path.join(folder, k, "bulletin.json"))}


def write_continents(doc, folder):
    """`<folder>/<continent>/bulletin.json` for every continent; the files and the unplaced codes."""
    files, unknown = by_continent(doc, served_continents(folder))
    for code in unknown:
        log(f"::error::avalanche bulletin: no continent holds `{code}`, add its country to config/continents.json")
    for key, part in files.items():
        os.makedirs(os.path.join(folder, key), exist_ok=True)
        text = json.dumps(part, ensure_ascii=False, indent=1) + "\n"
        with open(os.path.join(folder, key, "bulletin.json"), "w", encoding="utf-8") as f:
            f.write(text)
        log(f"  {key}: {len(part['bulletins'])} bulletins, {len(text.encode()):,} B")
    return files, unknown


def continent_summary(files, unknown):
    """Markdown rows of what each continent's file holds."""
    lines = ["", "### By continent", "", "| Continent | Bulletins | Regions | Sources |", "|---|---|---|---|"]
    for key, part in files.items():
        regions = set()
        for b in part["bulletins"]:
            regions |= {r["regionID"] for r in b["regions"] if placed(r["regionID"], set()) == key}
        lines.append(f"| {key} | {len(part['bulletins'])} | {len(regions)} | {len(part['sources'])} |")
    if unknown:
        lines += ["", f"On no continent, only in bulletin.json: {', '.join(f'`{c}`' for c in unknown)}."]
    return "\n".join(lines) + "\n"


def max_danger(b):
    rated = [r["mainValue"] for r in b.get("dangerRatings", []) if caaml.danger_level(r.get("mainValue"))]
    return max(rated, key=caaml.danger_level) if rated else "–"


def summary(doc):
    """Markdown for the run's summary page."""
    lines = [
        "## Avalanche bulletin",
        "",
        f"Generated {doc['generatedAt']}: {len(doc['bulletins'])} bulletins, "
        f"languages {', '.join(doc['languages']) or 'none'}.",
        "",
    ]
    stale = [f"{s['id']} since {s['staleSince'][:10]}" for s in doc["sources"] if s.get("staleSince")]
    resting = [s["id"] for s in doc["sources"] if s["status"] == "out-of-season"]
    if stale:
        lines += [f"Stale (answering, nothing new for over {STALE_DAYS} days in season): {', '.join(stale)}.", ""]
    if resting:
        lines += [f"Out of season: {', '.join(resting)}.", ""]
    lines += [
        "| Source | Status | Language | Format | Bulletins | Note |",
        "|---|---|---|---|---|---|",
    ]
    for s in doc["sources"]:
        for d in s["documents"]:
            note = d.get("error", "") or (f"stale since {s['staleSince'][:10]}" if s.get("staleSince") else "")
            note = note.replace("|", "\\|")
            lines.append(
                f"| {s['id']} | {s['status']} | {d['language']} | {d['format']} | {d.get('bulletins', 0)} | {note} |"
            )
    if doc.get("duplicates"):
        lines += [
            "",
            f"{len(doc['duplicates'])} duplicates left out:",
            "",
            "| Bulletin | Region | Kept | Left out |",
            "|---|---|---|---|",
        ]
        for d in doc["duplicates"]:
            lines.append(f"| `{d['bulletinID'][:8]}` | {d.get('regionID', 'whole')} | {d['kept']} | {d['dropped']} |")
    lines += [
        "",
        "| Bulletin | Source | Highest danger | Regions | Languages | Valid until |",
        "|---|---|---|---|---|---|",
    ]
    for b in doc["bulletins"]:
        langs = ", ".join([b.get("lang", "?"), *b.get("translations", {})])
        lines.append(
            f"| `{b['bulletinID'][:8]}` | {source_of(b)} | {max_danger(b)} | {len(b['regions'])} | {langs} "
            f"| {(b.get('validTime') or {}).get('endTime', '–')} |"
        )
    return "\n".join(lines) + "\n"


def kept_map_layer(fetch, config, path):
    """`fetch`, writing NAC's map layer to `path`: the outlines its bulletins were read with."""
    addresses_of_nac = {
        doc["url"] for s in config["sources"] for doc in s.get("bulletins", []) if doc.get("format") == "nac-json"
    }

    def keeping(url):
        data = fetch(url)
        if url in addresses_of_nac:
            with open(path, "wb") as f:
                f.write(data)
        return data

    return keeping


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--config", default=os.path.join(_ROOT, "config", "avalanche-bulletins.json"))
    p.add_argument("--out", default=None, help="defaults to the config's `output`, in the repo's root")
    p.add_argument("--now", default=None, help="the run's time, UTC ISO 8601; defaults to now")
    p.add_argument("--map-layer", help="keep NAC's answer here, for regions.py --zones")
    args = p.parse_args(argv)
    with open(args.config, encoding="utf-8") as f:
        config = json.load(f)
    out = args.out or os.path.join(_ROOT, config.get("output", "bulletin.json"))
    log(f"Config {args.config}: {len(config['sources'])} sources → {out}")
    fetch = Fetcher(config.get("settings", {}))
    if args.map_layer:
        fetch = kept_map_layer(fetch, config, args.map_layer)
    doc, any_ok = build(config, fetch, previous_of(out), args.now)
    if not any_ok:
        log("::error::No source gave a bulletin; bulletin.json is left as it was.")
        return 1
    text = json.dumps(doc, ensure_ascii=False, indent=1) + "\n"
    with open(out, "w", encoding="utf-8") as f:
        f.write(text)
    log(
        f"Wrote {out}: {len(text.encode()):,} B, {len(doc['bulletins'])} bulletins, "
        f"{len(doc['duplicates'])} duplicates left out"
    )
    folder = os.path.join(os.path.dirname(os.path.abspath(out)), REGIONS_DIR)
    files = write_regional(doc, folder)
    empty = sum(1 for part in files.values() if not part["bulletins"])
    log(f"Wrote {len(files)} regions' bulletins to {folder}/, {empty} of them without a valid one")
    folder = os.path.join(os.path.dirname(os.path.abspath(out)), CONTINENTS_DIR)
    by_key, unknown = write_continents(doc, folder)
    log(f"Wrote {len(by_key)} continents' bulletins to {folder}/")
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            f.write(summary(doc) + continent_summary(by_key, unknown))
    return 0


if __name__ == "__main__":
    sys.exit(main())
