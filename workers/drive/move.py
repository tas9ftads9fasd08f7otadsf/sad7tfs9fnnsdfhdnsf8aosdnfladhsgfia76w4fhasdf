#!/usr/bin/env python3
"""Move the published maps once from the root's `countries/` and `mountains/` to `PUBLISHED_ID`.

    python3 workers/drive/move.py [--dry-run] [--maps=maps.json,maps-test.json]
    python3 workers/drive/move.py --delete-old --maps=<the catalogs the branch holds>

Files are copied on Drive's side, so they get new ids: the catalogs are rewritten to them.
A second run copies nothing and rewrites nothing. `--delete-old` deletes the old files only
when no catalog given links to them any more.
"""

import argparse
import importlib.util
import json
import os
import sys
import urllib.parse

_HERE = os.path.dirname(os.path.abspath(__file__))
_WORKERS = os.path.dirname(_HERE)


def load(name, path):
    """workers/*.py can't be imported normally because of the dash in the name."""
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, os.path.join(_HERE, path))
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


auth = load("drive_auth", "auth.py")
folder = load("drive_folder", "folder.py")
layout = load("drive_layout", "layout.py")

LINKS = {"link": folder.file_link, "download": folder.download_link}


def log(msg):
    print(msg, flush=True)


def sources(creds, root=None):
    """Files under the old `countries/` and `mountains/`, paths starting with that folder."""
    root = root or layout.ROOT_ID
    out, skipped = [], []
    for top in layout.SHARED:
        fid = folder.find_folder(creds, root, top)
        if not fid:
            continue
        items, skip = folder.listing(creds, fid, prefix=f"{top}/")
        # a shortcut's id is its target's, which another folder holds
        out += [i for i in items if not i["raw"].get("shortcutDetails")]
        skipped += skip + [i["path"] for i in items if i["raw"].get("shortcutDetails")]
    return out, skipped


class Folders:
    """Folder ids under the new root by path; a dry run only looks, never makes."""

    def __init__(self, creds, root, dry_run):
        self.creds, self.root, self.dry_run = creds, root, dry_run
        self.ids = {(): root}

    def get(self, parts):
        parts = tuple(parts)
        if parts in self.ids:
            return self.ids[parts]
        parent = self.get(parts[:-1])
        if parent is None:
            fid = None
        elif self.dry_run:
            fid = folder.find_folder(self.creds, parent, parts[-1])
        else:
            fid = folder.ensure_folder(self.creds, parent, parts[-1])
        self.ids[parts] = fid
        return fid


def copy(creds, fid, name, parent):
    """A copy made on Drive's side, nothing downloaded; returns its id."""
    path = f"/drive/v3/files/{urllib.parse.quote(fid)}/copy?supportsAllDrives=true&fields=id"
    return auth.api_call(creds, "POST", path, {"name": name, "parents": [parent]})["id"]


def present(creds, parent, name):
    """The id a file of `name` has in `parent`, the oldest of twins as `upload_clobber` keeps it."""
    if parent is None:
        return None
    same = sorted(folder.files_named(creds, parent, name), key=lambda f: f.get("createdTime") or "")
    return same[0]["id"] if same else None


def copy_all(creds, items, dest, dry_run=False):
    """`{old id: new id}`, copying what the new root lacks; a dry run maps those to None."""
    folders = Folders(creds, dest, dry_run)
    ids, copied = {}, 0
    for item in items:
        parts = item["path"].split("/")[:-1]
        parent = folders.get(parts)
        # a build publishing meanwhile already put a newer one there
        new = present(creds, parent, item["name"])
        if not new:
            copied += 1
            log(f"  copy {item['path']} ({folder.human(item['size'])})")
            new = None if dry_run else copy(creds, item["id"], item["name"], parent)
        ids[item["id"]] = new
    log(f"{len(items)} files, {copied} copied, {len(items) - copied} already there.")
    return ids


def relink(node, ids):
    """Point every `link` and `download` at an old id to its new id; returns how many."""
    count = 0
    if isinstance(node, list):
        return sum(relink(n, ids) for n in node)
    if not isinstance(node, dict):
        return 0
    for key, value in node.items():
        if key in LINKS and isinstance(value, str):
            new = ids.get(folder.id_from_link(value))
            if new:
                node[key] = LINKS[key](new)
                count += 1
        else:
            count += relink(value, ids)
    return count


def rewrite(path, ids, dry_run=False):
    """Rewrite a catalog's links; `<path>.base` keeps it as found, for `catalog.sh`."""
    catalog = load("deploy_catalog", os.path.join(_WORKERS, "deploy", "catalog.py"))
    with open(path) as f:
        data = json.load(f)
    if not dry_run:
        with open(catalog.write_base(path), "w") as f:
            json.dump(data, f, ensure_ascii=False, sort_keys=True)
    count = relink(data, ids)
    log(f"{path}: {count} links {'to rewrite' if dry_run else 'rewritten'}.")
    if count and not dry_run:
        catalog.write(path, data, "links point to the new folder.")
    return count


def still_linked(paths, ids):
    """Old ids a catalog still links to – they must not be deleted."""
    found = set()
    for path in paths:
        with open(path) as f:
            text = f.read()
        found |= {i for i in ids if i in text}
    return found


def delete_old(creds, ids, catalogs, root=None):
    """Delete old files that have a copy and no catalog link; 1 = stopped, nothing deleted."""
    linked = still_linked(catalogs, ids)
    missing = [i for i, new in ids.items() if not new]
    if linked or missing:
        log(
            f"::error::Not deleting: {len(linked)} old files are still in the catalog, "
            f"{len(missing)} have no copy. Commit the rewritten catalog first."
        )
        return 1
    for old in ids:
        auth.api_delete(creds, old)
    log(f"{len(ids)} old files deleted.")
    root = root or layout.ROOT_ID
    for top in layout.SHARED:
        fid = folder.find_folder(creds, root, top)
        if fid and folder.listing(creds, fid) == ([], []):
            auth.api_delete(creds, fid)
            log(f"The old {top}/ is empty – deleted.")
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dry-run", action="store_true", help="only list what would be copied")
    ap.add_argument("--delete-old", action="store_true", help="delete the old files, which nothing links to")
    ap.add_argument("--maps", default="maps.json,maps-test.json", help="catalogs, comma separated")
    ap.add_argument("--dest", default=layout.PUBLISHED_ID, help="the new root (URL or id)")
    args = ap.parse_args(argv)
    catalogs = [p for p in (s.strip() for s in args.maps.split(",")) if p and os.path.exists(p)]
    creds = auth.from_env()
    if creds is None:
        log("::error::Moving maps on Drive needs the owner's token (GDRIVE_CREDENTIALS or DRIVE_*).")
        return 1
    try:
        if not args.dry_run and auth.can_write(creds) is False:
            log(f"::error::{auth.scope_hint()}")
            return 1
        dest = folder.folder_id(args.dest)
        where = layout.info(creds, dest)
        log(f'New root: "{where.get("name")}" ({dest})')
        items, skipped = sources(creds)
        for s in skipped:
            log(f"::warning::Not moved: {s}")
        ids = copy_all(creds, items, dest, args.dry_run or args.delete_old)
        if args.delete_old:
            return 0 if args.dry_run else delete_old(creds, ids, catalogs)
        if not args.dry_run:
            for top in layout.SHARED:
                layout.share_by_link(creds, folder.ensure_folder(creds, dest, top))
        for path in catalogs:
            rewrite(path, ids, args.dry_run)
        return 0
    except auth.AuthError as exc:
        log(f"::error::{exc}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
