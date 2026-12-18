#!/usr/bin/env python3
"""Whether every LiDAR and aerial source is whole on Drive: each file there once and not broken.

python3 workers/drive/complete.py --source=all --root=<id> --aerial-root=<id> --summary=s.md
python3 workers/drive/complete.py --source=czechia-aerial --root=<id> --aerial-root=<id> --sizes --fix
"""

import argparse
import importlib.util
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field

_HERE = os.path.dirname(os.path.abspath(__file__))


def _load(name, path):
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, os.path.join(_HERE, path))
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


raw = _load("drive_raw", "raw.py")
auth, folder = raw.auth, raw.folder

# source sizes are asked by HEAD, each a round trip to a slow server
HEADS = 16
# names listed in the summary per kind of fault; the artifact holds all
SHOWN = 20


@dataclass
class Report:
    """What one source lacks on Drive, by kind of fault."""

    src: object
    expected: int = 0
    whole: int = 0
    missing: list = field(default_factory=list)
    twins: list = field(default_factory=list)
    empty: list = field(default_factory=list)
    wrong: list = field(default_factory=list)
    extra: list = field(default_factory=list)
    error: str = ""
    fixed: int = 0

    def complete(self):
        return not (self.error or self.missing or self.twins or self.empty or self.wrong)

    def status(self):
        if self.error:
            return "❌ " + self.error
        if self.complete():
            return "✅ complete"
        return f"⏳ {self.expected - self.whole} to copy"


def audit(src, names, copies, sizes=None):
    """A Report of `names` against Drive's `{name: [{id, size}]}`; `sizes` are the source's bytes."""
    rep = Report(src, expected=len(names))
    for name in names:
        found = copies.get(name, [])
        if not found:
            rep.missing.append(name)
        elif len(found) > 1:
            rep.twins.append(name)
        elif found[0]["size"] == 0:
            rep.empty.append(name)
        elif sizes and sizes.get(name) is not None and sizes[name] != found[0]["size"]:
            rep.wrong.append(name)
        else:
            rep.whole += 1
    wanted = set(names)
    rep.extra = sorted(n for n in copies if n not in wanted)
    return rep


def source_sizes(files, size_of=None):
    """`{name: bytes}` from the source; a file it no longer serves is None, not a failure."""
    size_of = size_of or raw.remote_size

    def one(item):
        try:
            return item[0], size_of(item[1])
        except SystemExit:
            return item[0], None

    with ThreadPoolExecutor(HEADS) as heads:
        return dict(heads.map(one, files))


def find_target(creds, src, root):
    """The source's folder on Drive, or None while the import hasn't made it; nothing is created."""
    fid = folder.folder_id(raw.base_of(src, root))
    for part in list(src.path) if src.base else [src.country, *src.path]:
        fid = folder.find_folder(creds, fid, part)
        if not fid:
            return None
    return fid


def check(pool, src, root, sizes=False, fix=False):
    """The Report of one source; `fix` deletes empty and wrong-sized copies so the import redoes them."""
    creds = pool.accounts[0].creds
    try:
        files = src.files()
        fid = find_target(creds, src, root)
        copies = raw.copies_in(folder.listing(creds, fid)[0]) if fid else {}
        known = source_sizes(files) if sizes and not src.build else None
    except (SystemExit, RuntimeError, OSError, auth.AuthError) as exc:
        return Report(src, error=str(exc).removeprefix("::error::"))
    rep = audit(src, [n for n, _ in files], copies, known)
    if fix:
        for name in rep.empty + rep.wrong:
            for copy in copies[name]:
                pool.delete(copy["id"])
                rep.fixed += 1
    return rep


def summary(reports, fixed=False):
    """A Markdown table of every source, then the names at fault in each incomplete one."""
    lines = [
        "## LiDAR and aerial on Drive",
        "",
        "| Source | Expected | Whole | Missing | Twice | Empty | Wrong size | Not expected | Status |",
        "|---|--:|--:|--:|--:|--:|--:|--:|---|",
    ]
    for r in reports:
        counts = (r.expected, r.whole, len(r.missing), len(r.twins), len(r.empty), len(r.wrong), len(r.extra))
        lines.append(f"| {r.src.label} | " + " | ".join(str(c) for c in counts) + f" | {r.status()} |")
    for r in reports:
        if r.complete() and not r.extra:
            continue
        lines += ["", f"### {r.src.label}"]
        for title, names in (
            ("Missing", r.missing),
            ("Twice on Drive (the import replaces them)", r.twins),
            ("Empty", r.empty),
            ("Not the source's size", r.wrong),
            ("On Drive but not in the source's list", r.extra),
        ):
            if names:
                more = f", and {len(names) - SHOWN} more in the artifact" if len(names) > SHOWN else ""
                lines.append(f"- {title}: " + ", ".join(names[:SHOWN]) + more)
        if fixed and r.fixed:
            lines.append(f"- Deleted {r.fixed} broken copies; the import copies them again.")
    return lines


def write_lists(reports, out):
    """Each incomplete source's names at fault, a file per source, for the run's artifact."""
    os.makedirs(out, exist_ok=True)
    for r in reports:
        names = r.missing + r.twins + r.empty + r.wrong
        if names or r.error:
            with open(os.path.join(out, f"{r.src.key}.txt"), "w", encoding="utf-8") as f:
                f.write("".join(n + "\n" for n in names or [r.error]))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--source", default="all", help='a key, the import\'s label, or "all"')
    ap.add_argument("--root", default="", help="the Drive folder of LiDAR's countries")
    ap.add_argument("--aerial-root", default="", help="the Drive folder of aerial photos' countries")
    ap.add_argument("--sizes", action="store_true", help="compare each copied file's size with the source's")
    ap.add_argument("--fix", action="store_true", help="delete empty and wrong-sized copies")
    ap.add_argument("--summary", default="", help="the Markdown file the table is added to")
    ap.add_argument("--lists", default="", help="the folder each source's faulty names go in")
    args = ap.parse_args(argv)
    every = args.source.strip().lower() in ("all", "all sources")
    sources = raw.SOURCES if every else (raw.source_or_die(args.source),)
    pool = raw.pool_or_die()
    reports = []
    for src in sources:
        raw.log(f"{src.label}: checking")
        rep = check(pool, src, raw.root_of(src, args), args.sizes, args.fix)
        raw.log(f"  {rep.whole} of {rep.expected} whole, {rep.status()}")
        reports.append(rep)
    lines = summary(reports, args.fix)
    for line in lines:
        raw.log(line)
    if args.summary:
        with open(args.summary, "a", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")
    if args.lists:
        write_lists(reports, args.lists)
    return 0 if all(r.complete() for r in reports) else 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (auth.AuthError, RuntimeError) as exc:
        print(f"::error::{exc}")
        sys.exit(1)
