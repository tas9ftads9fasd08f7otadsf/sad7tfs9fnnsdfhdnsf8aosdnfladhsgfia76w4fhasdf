#!/usr/bin/env python3
"""What changed in the avalanche services since the config was written, as a report for an issue.

outline.geojson now  ─┐
config's `api`        ├─► a service whose API changed, a new one, one gone
bulletin.json         ┘   a document that no longer reads as its format
  → --report=<file>       markdown, empty when nothing changed

python3 workers/avalanche/watch.py [--config=…] [--bulletins=bulletin.json] [--report=watch.md]
"""

import argparse
import json
import os
import sys

from collect import Fetcher, log
from outline import api_of, owners, replaced, services

_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
# an answer that did not come is the network's or the season's; one that came and does not read is a change
# an empty answer is a season over, not a changed format
UNREACHABLE = ("HTTP Error", "urlopen error", "timed out", "Connection", "Remote end", "404", "no bulletins in the")


def recorded(service, config):
    """Where the config keeps the service: a source or an unsupported entry, and the API it noted."""
    regions = sorted(service["regions"])
    for s in config["sources"]:
        if s.get("from") == "outline" and s.get("name") == service["name"] and s.get("regions") == regions:
            return f"source `{s['id']}`", set(s.get("api", []))
    for u in config.get("unsupported", []):
        if u.get("name") == service["name"] and u.get("regions") == regions:
            return f"unsupported `{u['id']}`", set(u.get("api", []))
    own = [s for s in config["sources"] if s.get("from") != "outline"]
    if replaced(service, own):
        found = owners(service, own)
        return ", ".join(f"source `{s['id']}`" for s in found), {a for s in found for a in s.get("api", [])}
    return None, set()


def api_changes(config, outline):
    """A line for each service whose API changed, each new service and each gone."""
    lines, seen = [], set()
    for service in sorted(services(outline), key=lambda s: (sorted(s["regions"])[0], s["name"])):
        label = f"{', '.join(sorted(service['regions']))} – {service['name']}"
        where, noted = recorded(service, config)
        now = set(api_of(service))
        if where is None:
            lines.append(f"- **new** {label}: {', '.join(sorted(now)) or 'no API'}")
            continue
        seen.add((service["name"], tuple(sorted(service["regions"]))))
        if not now <= noted:
            added = ", ".join(f"`{a}`" for a in sorted(now - noted))
            lines.append(f"- **changed** {label} ({where}): now {added}")
    for entry in [s for s in config["sources"] if s.get("from") == "outline"] + config.get("unsupported", []):
        if (entry.get("name"), tuple(entry.get("regions", []))) not in seen:
            lines.append(f"- **gone** {', '.join(entry.get('regions', []))} – {entry.get('name')} (`{entry['id']}`)")
    return lines


def broken_documents(bulletins):
    """A line for each document that answered but no longer reads as its format."""
    lines = []
    for s in (bulletins or {}).get("sources", []):
        for d in s.get("documents", []):
            error = d.get("error", "")
            if d.get("status") == "failed" and error and not any(word in error for word in UNREACHABLE):
                lines.append(f"- **unreadable** `{s['id']}` {d['language']} ({d['format']}): {error}")
    return lines


def report(config, outline, bulletins):
    """The markdown an issue says, or an empty string when nothing changed."""
    changes, broken = api_changes(config, outline), broken_documents(bulletins)
    if not changes and not broken:
        return ""
    parts = ["The avalanche services changed since `config/avalanche-bulletins.json` was written.", ""]
    if changes:
        parts += ["### API in regions.avalanches.org's outline", "", *changes, ""]
        parts += [
            "Run `python3 workers/avalanche/outline.py`, and change the mapping where a source is the config's own.",
            "",
        ]
    if broken:
        parts += ["### Answers that no longer read", "", *broken, ""]
        parts += ["The service changed its format: fix its reader in `workers/avalanche/caaml.py` or `mapped.py`.", ""]
    return "\n".join(parts)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--config", default=os.path.join(_ROOT, "config", "avalanche-bulletins.json"))
    p.add_argument("--bulletins", default=os.path.join(_ROOT, "bulletin.json"))
    p.add_argument("--report", default=None, help="the markdown's file; printed when absent")
    args = p.parse_args(argv)
    with open(args.config, encoding="utf-8") as f:
        config = json.load(f)
    try:
        with open(args.bulletins, encoding="utf-8") as f:
            bulletins = json.load(f)
    except (OSError, ValueError):
        bulletins = None
    fetch = Fetcher(config.get("settings", {}))
    text = report(config, json.loads(fetch(config["outline"]["url"])), bulletins)
    log(text or "Nothing changed.")
    if args.report:
        with open(args.report, "w", encoding="utf-8") as f:
            f.write(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
