#!/usr/bin/env python3
"""Every configured avalanche bulletin, in all its languages, gathered into one bulletin.json.

config/avalanche-bulletins.json
  → each source's documents, one per language (CAAML v5 XML, v6 XML or v6 JSON)
  → caaml.py                 one shape, CAAML v6 JSON's
  → merged by bulletin       the primary language's bulletin, the others' words in `translations`
  → EAWS region names        for documents that name no region (CAAML v5)
  → bulletin.json            a CAAML v6 collection any v6 reader takes, with the run's sources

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

VERSION = 1
_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TEXT_KEYS = ("highlights", *caaml.TEXT_GROUPS)
SCHEMA = "https://raw.githubusercontent.com/skifahrer/schemas/master/schema/v1/avalanche-bulletin.schema.json"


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
                if attempt < self.retries:
                    time.sleep(self.delay)
        raise OSError(f"{url}: {last}")


def fetch_documents(source, fetch):
    """Each language's bulletins of a source, and what each fetch did."""
    documents, parsed = [], {}
    for doc in source.get("bulletins", []):
        lang, fmt, url = doc["language"], doc.get("format"), doc["url"]
        entry = {"language": lang, "format": fmt or "auto", "url": url}
        try:
            data = fetch(url)
            bulletins = caaml.parse(data, fmt, lang)
            if not bulletins:
                raise caaml.CaamlError("no bulletins in the document")
            parsed[lang] = bulletins
            entry.update(status="ok", bulletins=len(bulletins))
            log(f"    ✔ {lang}: {len(bulletins)} bulletins ({fmt or caaml.sniff(data)})")
        except (OSError, caaml.CaamlError) as exc:
            entry.update(status="failed", error=str(exc)[:300])
            log(f"::warning::{source['id']} {lang}: {exc}")
        documents.append(entry)
    return parsed, documents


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
    provider = {k: v for k, v in (("name", source.get("provider")), ("website", source.get("website"))) if v}
    if provider:
        out["source"] = {"provider": provider}
    custom = dict(b.get("customData") or {})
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
        started = time.monotonic()
        log(f"::group::{source['id']} – {source.get('name', '')}")
        parsed, documents = fetch_documents(source, fetch)
        ok = [d["language"] for d in documents if d["status"] == "ok"]
        entry = {k: source[k] for k in ("id", "name", "provider", "website", "licence", "countries") if k in source}
        if ok:
            names = region_names(source, ok, fetch) if needs_names(parsed) else {}
            found = merge(source, parsed, names)
            entry["status"] = "ok" if len(ok) == len(documents) else "partial"
            bulletins += found
            regions = {r["regionID"] for b in found for r in b["regions"]}
            unnamed = sorted({r["regionID"] for b in found for r in b["regions"] if not r.get("name")})
            if unnamed:
                log(f"::warning::{source['id']}: no name for {', '.join(unnamed)}")
            log(f"  {len(found)} bulletins over {len(regions)} regions, languages {', '.join(ok)}")
        else:
            kept = carry_over(previous, source["id"], now)
            entry["status"] = "stale" if kept else "failed"
            bulletins += kept
            log(f"::error::{source['id']}: every document failed; kept {len(kept)} still valid from before")
        entry.update(languages=ok, documents=documents)
        sources.append(entry)
        log(f"  done in {time.monotonic() - started:.1f} s")
        log("::endgroup::")
    languages = sorted({lang for b in bulletins for lang in [b.get("lang"), *b.get("translations", {})] if lang})
    doc = {
        "$schema": SCHEMA,
        "version": VERSION,
        "generatedAt": now,
        "languages": languages,
        "sources": sources,
        "bulletins": sorted(bulletins, key=lambda b: (source_of(b) or "", b["bulletinID"])),
    }
    return doc, any(s["status"] != "failed" for s in sources)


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
        "| Source | Status | Language | Format | Bulletins | Note |",
        "|---|---|---|---|---|---|",
    ]
    for s in doc["sources"]:
        for d in s["documents"]:
            note = d.get("error", "").replace("|", "\\|")
            lines.append(
                f"| {s['id']} | {s['status']} | {d['language']} | {d['format']} | {d.get('bulletins', 0)} | {note} |"
            )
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


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--config", default=os.path.join(_ROOT, "config", "avalanche-bulletins.json"))
    p.add_argument("--out", default=None, help="defaults to the config's `output`, in the repo's root")
    args = p.parse_args(argv)
    with open(args.config, encoding="utf-8") as f:
        config = json.load(f)
    out = args.out or os.path.join(_ROOT, config.get("output", "bulletin.json"))
    log(f"Config {args.config}: {len(config['sources'])} sources → {out}")
    doc, any_ok = build(config, Fetcher(config.get("settings", {})), previous_of(out))
    if not any_ok:
        log("::error::No source gave a bulletin; bulletin.json is left as it was.")
        return 1
    text = json.dumps(doc, ensure_ascii=False, indent=1) + "\n"
    with open(out, "w", encoding="utf-8") as f:
        f.write(text)
    log(f"Wrote {out}: {len(text.encode()):,} B, {len(doc['bulletins'])} bulletins")
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            f.write(summary(doc))
    return 0


if __name__ == "__main__":
    sys.exit(main())
