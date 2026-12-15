import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from unittest import mock

from load import worker

move = worker("drive/move.py", name="drive_move")
layout = move.layout
folder = move.folder
OLD, NEW = layout.ROOT_ID, layout.PUBLISHED_ID
FOLDER = folder.FOLDER_MIME


class FakeDrive:
    """Files and folders by parent, with the calls the move makes."""

    def __init__(self):
        self.items = {
            OLD: {"name": "Maps", "parent": None, "mime": FOLDER},
            NEW: {"name": "Published", "parent": None, "mime": FOLDER},
        }
        self.links, self.copies, self.deleted, self.made = set(), [], [], []
        self.n = 0

    def add(self, name, parent, mime="application/zip", created="2026-01-01", shortcut=False):
        self.n += 1
        fid = f"id{self.n:030d}"
        self.items[fid] = {"name": name, "parent": parent, "mime": mime, "created": created, "shortcut": shortcut}
        return fid

    def path(self, root, parts):
        for p in parts:
            root = self.find(None, root, p)
        return root

    def kids(self, parent):
        return {i: v for i, v in self.items.items() if v["parent"] == parent}

    def find(self, creds, parent, name):
        return next((i for i, v in self.kids(parent).items() if v["name"] == name and v["mime"] == FOLDER), None)

    def ensure(self, creds, parent, name):
        hit = self.find(creds, parent, name)
        if hit:
            return hit
        self.made.append(name)
        return self.add(name, parent, FOLDER)

    def listing(self, creds, fid, depth=0, prefix="", extra=""):
        out = []
        for i, v in sorted(self.kids(fid).items(), key=lambda kv: kv[1]["name"]):
            if v["mime"] == FOLDER:
                out += self.listing(creds, i, prefix=f"{prefix}{v['name']}/")[0]
            else:
                raw = {"shortcutDetails": {"targetId": "x"}} if v["shortcut"] else {}
                out.append({"id": i, "name": v["name"], "path": prefix + v["name"], "size": 10, "raw": raw})
        return out, []

    def files_named(self, creds, parent, name):
        return [
            {"id": i, "createdTime": v["created"]}
            for i, v in self.kids(parent).items()
            if v["name"] == name and v["mime"] != FOLDER
        ]

    def api_get(self, creds, path):
        fid = path.split("/drive/v3/files/")[1].split("?")[0].split("/")[0]
        if "/permissions" in path:
            return {"permissions": [{"id": "a", "type": "anyone"}] if fid in self.links else []}
        return {"id": fid, "name": self.items[fid]["name"]}

    def api_call(self, creds, method, path, body=None, **kw):
        fid = path.split("/drive/v3/files/")[1].split("?")[0].split("/")[0]
        if path.split("?")[0].endswith("/copy"):
            new = self.add(body["name"], body["parents"][0], created="2026-12-15")
            self.copies.append((fid, new))
            return {"id": new}
        if path.split("?")[0].endswith("/permissions") and method == "POST":
            self.links.add(fid)
        return {}

    def api_delete(self, creds, fid):
        self.deleted.append(fid)
        for kid in list(self.kids(fid)):
            self.api_delete(creds, kid)
        self.items.pop(fid, None)

    def __enter__(self):
        self._p = [
            mock.patch.object(folder, "find_folder", self.find),
            mock.patch.object(folder, "ensure_folder", self.ensure),
            mock.patch.object(folder, "listing", self.listing),
            mock.patch.object(folder, "files_named", self.files_named),
            mock.patch.object(move.auth, "api_get", self.api_get),
            mock.patch.object(move.auth, "api_call", self.api_call),
            mock.patch.object(move.auth, "api_delete", self.api_delete),
        ]
        for p in self._p:
            p.start()
        return self

    def __exit__(self, *exc):
        for p in self._p:
            p.stop()


def published():
    """The old root as builds left it: a region and a range."""
    d = FakeDrive()
    region = d.path(OLD, [])
    for part in ("countries", "slovakia", "bratislavsky"):
        region = d.add(part, region, FOLDER)
    zip_ = d.add("bratislavsky.zip", region)
    aar = d.add("bratislavsky.aar", region)
    rng = d.add("pieniny", d.add("mountains", OLD, FOLDER), FOLDER)
    ski = d.add("pieniny-ski.zip", rng)
    return d, {"zip": zip_, "aar": aar, "ski": ski}


def entry(fid):
    return {"link": folder.file_link(fid), "download": folder.download_link(fid), "size": 1}


def quiet(fn, *a, **kw):
    with redirect_stdout(io.StringIO()):
        return fn(*a, **kw)


class Publishing(unittest.TestCase):
    def test_builds_publish_to_the_new_folder(self):
        # 697 packages go to the moved folder, the cache stays under the old root
        publish = worker("deploy/publish-map.py")
        self.assertEqual(publish.FOLDER_ID, "1c7SIfEggXU3IOGntirtEbMf97uzCT9ww")
        self.assertEqual(layout.package_folder.__defaults__, (NEW,))
        self.assertNotEqual(layout.ROOT_ID, NEW)


class Relink(unittest.TestCase):
    def test_links_and_downloads_take_the_new_id(self):
        # 697 the app downloads by `download`, people open `link`
        data = {"a": {"maps": {"x": dict(entry("old1"), formats={"aar": entry("old2")})}}}
        self.assertEqual(move.relink(data, {"old1": "new1", "old2": "new2"}), 4)
        self.assertEqual(data["a"]["maps"]["x"]["download"], folder.download_link("new1"))
        self.assertEqual(data["a"]["maps"]["x"]["link"], folder.file_link("new1"))
        self.assertEqual(data["a"]["maps"]["x"]["formats"]["aar"]["link"], folder.file_link("new2"))

    def test_other_links_stay(self):
        # 697 licence links and unmoved files aren't Drive files of the move
        data = {"credits": [{"license_url": "https://x"}], "m": entry("other"), "n": {"link": 3}}
        before = json.dumps(data)
        self.assertEqual(move.relink(data, {"old": "new"}), 0)
        self.assertEqual(json.dumps(data), before)

    def test_a_dry_run_mapping_changes_nothing(self):
        # 697 a dry run knows no new ids
        data = {"m": entry("old")}
        self.assertEqual(move.relink(data, {"old": None}), 0)
        self.assertEqual(move.relink({}, {}), 0)
        self.assertEqual(move.relink([], {"old": "new"}), 0)


class Copy(unittest.TestCase):
    def test_copies_the_tree_under_the_new_root(self):
        # 697
        d, f = published()
        with d:
            items, skipped = move.sources(None)
            ids = quiet(move.copy_all, None, items, NEW)
        self.assertEqual(skipped, [])
        self.assertEqual(sorted(ids), sorted(f.values()))
        self.assertEqual(len(d.copies), 3)
        target = d.path(NEW, ["countries", "slovakia", "bratislavsky"])
        self.assertEqual(d.items[ids[f["zip"]]]["parent"], target)
        self.assertEqual(d.items[ids[f["ski"]]]["parent"], d.path(NEW, ["mountains", "pieniny"]))
        self.assertIn(f["zip"], d.items)

    def test_a_second_run_copies_nothing(self):
        # 697 the move is safe to start again after it broke
        d, _f = published()
        with d:
            first = quiet(move.copy_all, None, move.sources(None)[0], NEW)
            again = quiet(move.copy_all, None, move.sources(None)[0], NEW)
        self.assertEqual(first, again)
        self.assertEqual(len(d.copies), 3)

    def test_a_newer_build_in_the_new_folder_wins(self):
        # 697 a build published there before the move, so its file stays and is linked
        d, f = published()
        target = d.ensure(None, d.ensure(None, d.ensure(None, NEW, "countries"), "slovakia"), "bratislavsky")
        newer = d.add("bratislavsky.zip", target, created="2026-12-01")
        d.add("bratislavsky.zip", target, created="2026-12-02")
        with d:
            ids = quiet(move.copy_all, None, move.sources(None)[0], NEW)
        self.assertEqual(ids[f["zip"]], newer)
        self.assertEqual(len(d.copies), 2)

    def test_a_dry_run_makes_nothing(self):
        # 697
        d, f = published()
        with d:
            ids = quiet(move.copy_all, None, move.sources(None)[0], NEW, dry_run=True)
        self.assertEqual(ids, {i: None for i in f.values()})
        self.assertEqual((d.copies, d.made), ([], []))

    def test_shortcuts_and_a_missing_folder_are_left(self):
        # 697 a shortcut's target lies elsewhere; an empty old root moves nothing
        d = FakeDrive()
        c = d.add("countries", OLD, FOLDER)
        d.add("link.zip", c, shortcut=True)
        with d:
            items, skipped = move.sources(None)
            ids = quiet(move.copy_all, None, items, NEW)
        self.assertEqual((items, ids), ([], {}))
        self.assertEqual(skipped, ["countries/link.zip"])


class Catalog(unittest.TestCase):
    def write(self, data):
        fd, path = tempfile.mkstemp(suffix=".json")
        with os.fdopen(fd, "w") as f:
            json.dump(data, f)
        self.addCleanup(lambda: [os.remove(p) for p in (path, path + ".base") if os.path.exists(p)])
        return path

    def test_rewrites_and_keeps_the_base(self):
        # 697 catalog.sh merges from the base, so other jobs' writes survive
        path = self.write({"m": entry("old")})
        self.assertEqual(quiet(move.rewrite, path, {"old": "new"}), 2)
        with open(path) as f:
            self.assertEqual(json.load(f)["m"]["download"], folder.download_link("new"))
        with open(path + ".base") as f:
            self.assertEqual(json.load(f)["m"]["download"], folder.download_link("old"))

    def test_a_dry_run_writes_nothing(self):
        # 697
        path = self.write({"m": entry("old")})
        with open(path) as f:
            before = f.read()
        self.assertEqual(quiet(move.rewrite, path, {"old": "new"}, dry_run=True), 2)
        with open(path) as f:
            self.assertEqual(f.read(), before)
        self.assertFalse(os.path.exists(path + ".base"))


class Delete(unittest.TestCase):
    def moved(self):
        d, f = published()
        with d:
            ids = quiet(move.copy_all, None, move.sources(None)[0], NEW)
        return d, f, ids

    def catalog(self, data):
        fd, path = tempfile.mkstemp(suffix=".json")
        with os.fdopen(fd, "w") as fh:
            json.dump(data, fh)
        self.addCleanup(os.remove, path)
        return path

    def test_deletes_what_nothing_links_and_the_empty_folders(self):
        # 697
        d, f, ids = self.moved()
        path = self.catalog({"m": entry(ids[f["zip"]])})
        with d:
            self.assertEqual(quiet(move.delete_old, None, ids, [path]), 0)
        self.assertTrue(all(i not in d.items for i in f.values()))
        self.assertIsNone(d.find(None, OLD, "countries"))
        self.assertTrue(all(i in d.items for i in ids.values()))

    def test_refuses_while_a_catalog_links_an_old_file(self):
        # 697 the app would download a deleted file
        d, f, ids = self.moved()
        path = self.catalog({"m": entry(f["aar"])})
        with d:
            self.assertEqual(quiet(move.delete_old, None, ids, [path]), 1)
        self.assertEqual(d.deleted, [])

    def test_refuses_an_old_file_without_a_copy(self):
        # 697
        d, f, ids = self.moved()
        with d:
            self.assertEqual(quiet(move.delete_old, None, dict(ids, **{f["ski"]: None}), []), 1)
        self.assertEqual(d.deleted, [])

    def test_keeps_an_old_folder_still_holding_files(self):
        # 697 a shortcut wasn't moved, so its folder stays
        d, f, ids = self.moved()
        d.add("kept.zip", d.find(None, OLD, "mountains"), shortcut=True)
        with d:
            quiet(move.delete_old, None, ids, [])
        self.assertIsNotNone(d.find(None, OLD, "mountains"))
        self.assertIsNone(d.find(None, OLD, "countries"))


class Main(unittest.TestCase):
    def test_without_a_token_it_stops(self):
        # 697
        with mock.patch.object(move.auth, "from_env", return_value=None):
            self.assertEqual(quiet(move.main, ["--dry-run"]), 1)

    def test_a_run_shares_the_new_folders_and_relinks(self):
        # 697
        d, f = published()
        fd, path = tempfile.mkstemp(suffix=".json")
        with os.fdopen(fd, "w") as fh:
            json.dump({"m": entry(f["zip"])}, fh)
        self.addCleanup(lambda: [os.remove(p) for p in (path, path + ".base")])
        with (
            d,
            mock.patch.object(move.auth, "from_env", return_value=object()),
            mock.patch.object(move.auth, "can_write", return_value=True),
        ):
            self.assertEqual(quiet(move.main, [f"--maps={path}"]), 0)
        self.assertEqual(d.links, {d.find(None, NEW, "countries"), d.find(None, NEW, "mountains")})
        with open(path) as fh:
            self.assertNotIn(f["zip"], fh.read())


if __name__ == "__main__":
    unittest.main()
