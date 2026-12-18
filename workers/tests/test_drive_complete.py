import io
import os
import tempfile
import unittest
from unittest import mock

from load import worker

complete = worker("drive/complete.py", name="drive_complete")
raw = complete.raw

ROOT = "1ijMMNA52eyZlNzbYgDyntKF3f2ReQama"
BASE = "1N1nyiZdpzBpgMiIEUiiDwVNyV8le63-H"
FILES = [(n, f"https://s.test/{n}") for n in ("a.zip", "b.zip", "c.zip", "d.zip", "e.zip")]
WORKFLOW = os.path.join(os.path.dirname(__file__), "..", "..", ".github", "workflows", "lidar-aerial-check.yml")


def copy(fid, size):
    return {"id": fid, "size": size}


def source(key="t", **kw):
    return raw.Source(key, key.upper(), "Tland", ("P",), lambda: FILES, 4, 12, "n", **kw)


class Audit(unittest.TestCase):
    """How the files a source lists are sorted against the copies on Drive."""

    def test_every_kind_of_fault(self):
        # 731 a file missing, twice, empty or of another size is not whole; a stray one only noted
        copies = {
            "a.zip": [copy("1", 4)],
            "b.zip": [copy("2", 4), copy("3", 4)],
            "c.zip": [copy("4", 0)],
            "d.zip": [copy("5", 3)],
            "z.zip": [copy("6", 4)],
        }
        sizes = {n: 4 for n, _ in FILES}
        rep = complete.audit(source(), [n for n, _ in FILES], copies, sizes)
        self.assertEqual(
            (rep.expected, rep.whole, rep.missing, rep.twins, rep.empty, rep.wrong, rep.extra),
            (5, 1, ["e.zip"], ["b.zip"], ["c.zip"], ["d.zip"], ["z.zip"]),
        )
        self.assertFalse(rep.complete())
        self.assertEqual(rep.status(), "⏳ 4 to copy")

    def test_complete_with_a_stray_file(self):
        # 731 a file the source no longer lists leaves the source complete
        copies = {n: [copy(n, 4)] for n, _ in FILES} | {"old.zip": [copy("x", 4)]}
        rep = complete.audit(source(), [n for n, _ in FILES], copies)
        self.assertTrue(rep.complete())
        self.assertEqual((rep.whole, rep.extra, rep.status()), (5, ["old.zip"], "✅ complete"))

    def test_sizes_unknown_are_not_wrong(self):
        # 731 without sizes, or a file the source no longer serves, any non-empty copy is whole
        copies = {"a.zip": [copy("1", 3)], "b.zip": [copy("2", 3)]}
        self.assertEqual(complete.audit(source(), ["a.zip"], copies).wrong, [])
        self.assertEqual(complete.audit(source(), ["b.zip"], copies, {"b.zip": None}).wrong, [])

    def test_nothing_listed_is_complete(self):
        # 731 the edge of an empty list: nothing expected, nothing lacking
        rep = complete.audit(source(), [], {})
        self.assertEqual((rep.expected, rep.whole, rep.complete()), (0, 0, True))

    def test_a_vanished_source_file_has_no_size(self):
        # 731 a 404 at the source is noted as unknown, the other sizes still come
        def size_of(url):
            if url.endswith("b.zip"):
                raise SystemExit("::error::The source answers 404")
            return 7

        self.assertEqual(complete.source_sizes(FILES[:2], size_of), {"a.zip": 7, "b.zip": None})


class Check(unittest.TestCase):
    """One source checked against Drive, its folder found without making it."""

    def setUp(self):
        self.pool = mock.Mock()
        self.pool.accounts = [mock.Mock(creds="C")]

    def test_a_missing_folder_is_all_missing_and_made_by_nobody(self):
        # 731 before the import's first run the folder isn't there; the check must not make it
        with (
            mock.patch.object(complete.folder, "find_folder", return_value=None) as find,
            mock.patch.object(complete.folder, "ensure_path") as ensure,
            mock.patch.object(complete.folder, "listing") as listing,
        ):
            rep = complete.check(self.pool, source(), ROOT)
        self.assertEqual(len(rep.missing), 5)
        find.assert_called_once()
        ensure.assert_not_called()
        listing.assert_not_called()

    def test_the_folder_path_is_walked(self):
        # 731 <root>/<country>/<path>, or the source's own base with its path alone
        found = []

        def find(creds, parent, name):
            found.append((parent, name))
            return parent + "/" + name

        with mock.patch.object(complete.folder, "find_folder", find):
            self.assertEqual(complete.find_target("C", source(), ROOT), ROOT + "/Tland/P")
            self.assertEqual(complete.find_target("C", source(base=BASE), ROOT), BASE + "/P")
        self.assertEqual(found, [(ROOT, "Tland"), (ROOT + "/Tland", "P"), (BASE, "P")])

    def test_fix_deletes_empty_and_wrong_copies_only(self):
        # 731 a twin or a missing file is the import's to redo; a broken single copy is deleted
        files = [
            {"id": "1", "name": "a.zip", "path": "a.zip", "size": 0},
            {"id": "2", "name": "b.zip", "path": "b.zip", "size": 2},
            {"id": "3", "name": "c.zip", "path": "c.zip", "size": 4},
            {"id": "4", "name": "c.zip", "path": "c.zip", "size": 4},
        ]
        with (
            mock.patch.object(complete.folder, "find_folder", return_value="F"),
            mock.patch.object(complete.folder, "listing", return_value=(files, [])),
            mock.patch.object(complete, "source_sizes", return_value={n: 4 for n, _ in FILES}),
        ):
            rep = complete.check(self.pool, source(), ROOT, sizes=True, fix=True)
        self.assertEqual(sorted(c.args[0] for c in self.pool.delete.call_args_list), ["1", "2"])
        self.assertEqual(rep.fixed, 2)

    def test_a_grid_is_not_sized(self):
        # 731 a built cell has no size at the source, so its sizes are never asked
        grid = source(build=lambda *a: "")
        with (
            mock.patch.object(complete.folder, "find_folder", return_value="F"),
            mock.patch.object(complete.folder, "listing", return_value=([], [])),
            mock.patch.object(complete, "source_sizes") as sizes,
        ):
            complete.check(self.pool, grid, ROOT, sizes=True)
        sizes.assert_not_called()

    def test_a_source_that_fails_to_list_is_an_error_row(self):
        # 731 one source's server being down leaves the others checked
        def broken():
            raise SystemExit("::error::The source answers 503")

        bad = raw.Source("t", "T", "Tland", ("P",), broken, 4, 12, "n")
        rep = complete.check(self.pool, bad, ROOT)
        self.assertEqual(rep.status(), "❌ The source answers 503")
        self.assertFalse(rep.complete())


class Main(unittest.TestCase):
    """The whole run: a table per source, the names in the log, and the exit code."""

    def run_main(self, sources, copies, argv):
        self.out = io.StringIO()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        out = os.path.join(tmp.name, "summary.md")
        files = [{"id": n, "name": n, "path": n, "size": 4} for n in copies]
        pool = mock.Mock()
        pool.accounts = [mock.Mock(creds="C")]
        for p in (
            mock.patch.object(raw, "SOURCES", sources),
            mock.patch.object(raw, "pool_or_die", return_value=pool),
            mock.patch.object(complete.folder, "find_folder", return_value="F"),
            mock.patch.object(complete.folder, "listing", return_value=(files, [])),
            mock.patch("sys.stdout", self.out),
        ):
            p.start()
            self.addCleanup(p.stop)
        code = complete.main([*argv, f"--root={ROOT}", "--aerial-root=A", f"--summary={out}"])
        with open(out, encoding="utf-8") as f:
            return code, f.read(), self.out.getvalue()

    def test_complete_passes(self):
        # 731 every file there once: the run is green and leaves no list
        code, text, log = self.run_main((source(),), [n for n, _ in FILES], ["--source=All sources"])
        self.assertEqual(code, 0)
        self.assertIn("| T | 5 | 5 | 0 | 0 | 0 | 0 | 0 | ✅ complete |", text)
        self.assertNotIn("::group::", log)

    def test_incomplete_fails_and_lists_the_missing(self):
        # 731 a source lacking files fails the run and names every missing file in the log
        code, text, log = self.run_main((source(), source("u")), ["a.zip"], ["--source=all"])
        self.assertEqual(code, 1)
        self.assertIn("| U | 5 | 1 | 4 | 0 | 0 | 0 | 0 | ⏳ 4 to copy |", text)
        self.assertIn("- Missing: b.zip, c.zip, d.zip, e.zip", text)
        self.assertIn("::group::T: 4 files to copy\nb.zip\nc.zip\nd.zip\ne.zip\n::endgroup::", log)

    def test_all_skips_a_source_nobody_reads(self):
        # 732 the raw Polish sheets aren't needed, so they don't keep "All sources" red
        self.assertFalse(raw.source_or_die("poland").wanted)
        code, text, _ = self.run_main((source(), source("u", wanted=False)), [n for n, _ in FILES], ["--source=all"])
        self.assertEqual(code, 0)
        self.assertNotIn("| U |", text)
        code, _, _ = self.run_main((source(), source("u", wanted=False)), ["a.zip"], ["--source=u"])
        self.assertEqual(code, 1)

    def test_one_source_by_label(self):
        # 731 a label from the dropdown checks that source alone
        code, text, _ = self.run_main((source(), source("u")), [n for n, _ in FILES], ["--source=U"])
        self.assertEqual(code, 0)
        self.assertNotIn("| T |", text)

    def test_long_lists_are_cut_in_the_summary(self):
        # 731 thousands of missing sheets would swamp the summary; the log keeps them all
        many = [(f"{i:04}.zip", "") for i in range(complete.SHOWN + 5)]
        big = raw.Source("t", "T", "Tland", ("P",), lambda: many, 4, 12, "n")
        _, text, _ = self.run_main((big,), [], ["--source=t"])
        self.assertIn("and 5 more in the run's log", text)


class Workflow(unittest.TestCase):
    """The check's dropdown offers every source the import has."""

    def test_every_source_is_offered(self):
        # 731 a source added to raw.py and not here would never be checked alone
        with open(WORKFLOW, encoding="utf-8") as f:
            text = f.read()
        for src in raw.SOURCES:
            self.assertIn(f'- "{src.label}"', text)
        self.assertIn('- "All sources"', text)


if __name__ == "__main__":
    unittest.main()
