import io
import os
import tempfile
import unittest
import urllib.error
from unittest import mock

from load import worker

lidar = worker("drive/lidar.py", name="drive_lidar")

DATA = b"0123456789" * 3
URL = "https://source.test/t.tif"
ROOT = "1ijMMNA52eyZlNzbYgDyntKF3f2ReQama"
FOLDER = {
    "name": "LiDAR",
    "mimeType": "application/vnd.google-apps.folder",
    "trashed": False,
    "capabilities": {"canAddChildren": True},
}


class Resp(io.BytesIO):
    def __init__(self, body, status=200, headers=None):
        super().__init__(body)
        self.status, self.headers = status, headers or {}

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


class Server:
    """A source serving DATA; `script` says what each request gets instead, in order."""

    def __init__(self, script=(), ranges=True):
        self.script, self.ranges, self.asked = list(script), ranges, []

    def __call__(self, req, timeout=None):
        rng = req.get_header("Range")
        self.asked.append(rng)
        step = self.script.pop(0) if self.script else None
        if step == "drop":
            raise OSError("connection reset")
        start = int(rng.split("=")[1].rstrip("-")) if rng and self.ranges else 0
        body = DATA[start:]
        if step == "half":
            body = body[: len(body) // 2]
        return Resp(body, 206 if rng and self.ranges else 200)


def quiet():
    return mock.patch("sys.stdout", io.StringIO())


class Sources(unittest.TestCase):
    def test_by_key_and_label(self):
        # 687 the dropdown's label and the short key name the same source
        for src in lidar.SOURCES:
            self.assertIs(lidar.source_or_die(src.key), src)
            self.assertIs(lidar.source_or_die(src.label), src)

    def test_unknown_source(self):
        # 687 a typo is an error naming the sources there are
        with self.assertRaises(SystemExit) as caught:
            lidar.source_or_die("Hungary")
        self.assertIn("Czechia", str(caught.exception))

    def test_distinct_sources(self):
        # 687 two sources sharing a key, label or folder would overwrite each other's files
        keys = [s.key for s in lidar.SOURCES]
        labels = [s.label for s in lidar.SOURCES]
        places = [(s.base, s.country, s.path) for s in lidar.SOURCES]
        for seen in (keys, labels, places):
            self.assertEqual(len(seen), len(set(seen)))

    def test_workflow_offers_every_source(self):
        # 687 a source missing from the dropdown could never be picked
        path = os.path.join(os.path.dirname(__file__), "..", "..", ".github", "workflows", "dem-drive.yml")
        with open(path, encoding="utf-8") as f:
            text = f.read()
        for src in lidar.SOURCES:
            self.assertIn(f'- "{src.label}"', text)

    def test_czechia_takes_dmr5g(self):
        # 686 Czechia copies DMR 5G alone, the more precise model
        self.assertEqual(lidar.source_or_die("czechia").path, ("DMR5G",))


class Target(unittest.TestCase):
    def test_root_country_product(self):
        # 687 a source without a folder of its own goes to <root>/<country>/<product>
        src = lidar.source_or_die("czechia")
        with mock.patch.object(lidar.folder, "ensure_path", return_value="F") as ensure:
            self.assertEqual(lidar.target(object(), src, ROOT), "F")
        self.assertEqual(ensure.call_args.args[1:], (ROOT, ["Czech", "DMR5G"]))

    def test_own_folder(self):
        # 687 Austria keeps the folder its tiles are in, so nothing is copied twice
        src = lidar.source_or_die("austria")
        with mock.patch.object(lidar.folder, "ensure_path", return_value="F") as ensure:
            lidar.target(object(), src, ROOT)
        self.assertEqual(ensure.call_args.args[1:], (src.base, ["20250915"]))
        self.assertEqual(lidar.base_of(src, ROOT), src.base)


class Plan(unittest.TestCase):
    NAMES = ["a", "b", "c", "d", "e"]

    @staticmethod
    def one(size=1):
        return [{"id": "x", "size": size, "md5": ""}]

    def test_nothing_on_drive(self):
        # 687 an empty folder starts at the first file
        self.assertEqual(lidar.plan(self.NAMES, {}, 2), (["a", "b"], 5))

    def test_copied_skipped(self):
        # 687 a file on Drive once is not copied again: 44 of 55 done carries on with the 45th
        self.assertEqual(lidar.plan(self.NAMES, {"a": self.one(), "c": self.one()}, 2), (["b", "d"], 3))

    def test_twins_copied_again(self):
        # 687 a name held twice is copied again, which leaves one
        copies = {n: self.one() for n in self.NAMES}
        copies["d"] = self.one() * 2
        self.assertEqual(lidar.plan(self.NAMES, copies, 9), (["d"], 1))

    def test_all_on_drive(self):
        # 687 nothing left gives an empty batch
        self.assertEqual(lidar.plan(self.NAMES, {n: self.one() for n in self.NAMES}, 2), ([], 0))

    def test_foreign_files_ignored(self):
        # 687 other files in the folder neither count nor break the plan
        self.assertEqual(lidar.plan(self.NAMES, {"notes.txt": self.one()}, 1), (["a"], 5))


class Cut(unittest.TestCase):
    def test_within_budget(self):
        # 687 small files fill the batch up to the byte budget
        sized = [("a", "u", 4), ("b", "u", 4), ("c", "u", 4)]
        self.assertEqual([n for n, _, _ in lidar.cut(sized, 8)], ["a", "b"])

    def test_one_file_over_budget(self):
        # 687 a file larger than the budget still goes alone, or the chain would stall
        self.assertEqual([n for n, _, _ in lidar.cut([("big", "u", 20), ("b", "u", 1)], 8)], ["big"])

    def test_empty(self):
        # 687 nothing to copy cuts to nothing
        self.assertEqual(lidar.cut([], 8), [])


class CopiesIn(unittest.TestCase):
    @staticmethod
    def f(name, size, md5="m", path=None):
        return {"id": name + "-id", "name": name, "path": path or name, "size": size, "raw": {"md5Checksum": md5}}

    def test_twins_and_subfolders(self):
        # 687 files directly in the folder, twins kept apart; a subfolder's don't count
        got = lidar.copies_in([self.f("a", 3), self.f("a", 3), self.f("b", 1, path="old/b")])
        self.assertEqual(len(got["a"]), 2)
        self.assertNotIn("b", got)
        self.assertEqual(got["a"][0], {"id": "a-id", "size": 3, "md5": "m"})

    def test_empty(self):
        # 687 an empty folder holds no copies
        self.assertEqual(lidar.copies_in([]), {})


class Outputs(unittest.TestCase):
    def test_more_while_files_remain(self):
        # 687 the chain goes on while files remain after this batch, and ends with the last
        self.assertEqual(lidar.outputs(2, 5), ["count=2", "left=5", "more=true"])
        self.assertEqual(lidar.outputs(5, 5), ["count=5", "left=5", "more=false"])
        self.assertEqual(lidar.outputs(0, 0), ["count=0", "left=0", "more=false"])

    def test_limits_below_one(self):
        # 687 a batch of nothing would chain forever without copying
        for bad in (["--max-files=0"], ["--max-bytes=0"]):
            with self.assertRaises(SystemExit):
                lidar.main(["--next", "--source=austria", *bad])


class Verify(unittest.TestCase):
    def test_the_same_file(self):
        # 682 one file of the size and md5 is a good copy
        self.assertEqual(lidar.verify([{"size": 5, "md5": "ab"}], 5, "ab"), "")

    def test_missing(self):
        # 682 an upload that left nothing fails
        self.assertIn("0 files", lidar.verify([], 5, "ab"))

    def test_twins(self):
        # 682 two files of the name fail
        self.assertIn("2 files", lidar.verify([{"size": 5, "md5": "ab"}] * 2, 5, "ab"))

    def test_other_size(self):
        # 682 a truncated copy fails on size
        self.assertIn("4 bytes", lidar.verify([{"size": 4, "md5": "ab"}], 5, "ab"))

    def test_other_md5(self):
        # 682 a copy of the right size with other bytes fails on md5
        self.assertIn("md5", lidar.verify([{"size": 5, "md5": "cd"}], 5, "ab"))

    def test_no_md5_from_drive(self):
        # 682 Drive answering no md5 is not taken as a match
        self.assertIn("(none)", lidar.verify([{"size": 5, "md5": ""}], 5, "ab"))


class Fetch(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.dest = os.path.join(self.dir.name, "sub", "t.tif")

    def fetch(self, server, size=len(DATA)):
        with quiet():
            return lidar.fetch(URL, self.dest, size, opener=server, sleep=lambda s: None)

    def read(self):
        with open(self.dest, "rb") as f:
            return f.read()

    def test_whole_file(self):
        # 682 one clean request gives the file under its own name, no `.part`
        self.fetch(Server())
        self.assertEqual(self.read(), DATA)
        self.assertFalse(os.path.exists(self.dest + ".part"))

    def test_resumes_after_a_short_read(self):
        # 682 a stream ending early goes on from the bytes it has
        server = Server(["half"])
        self.fetch(server)
        self.assertEqual(self.read(), DATA)
        self.assertEqual(server.asked, [None, f"bytes={len(DATA) // 2}-"])

    def test_retries_a_dropped_connection(self):
        # 682 a reset connection is retried, not fatal
        self.fetch(Server(["drop", "drop"]))
        self.assertEqual(self.read(), DATA)

    def test_server_ignoring_range_starts_over(self):
        # 682 a 200 to a Range request is the whole file; appending would double bytes
        self.fetch(Server(["half"], ranges=False))
        self.assertEqual(self.read(), DATA)

    def test_resumes_a_part_left_before(self):
        # 682 a `.part` from before is kept and finished
        os.makedirs(os.path.dirname(self.dest))
        with open(self.dest + ".part", "wb") as f:
            f.write(DATA[:12])
        server = Server()
        self.fetch(server)
        self.assertEqual(self.read(), DATA)
        self.assertEqual(server.asked, ["bytes=12-"])

    def test_oversized_part_is_thrown_away(self):
        # 682 a `.part` larger than the file is from another file and starts over
        os.makedirs(os.path.dirname(self.dest))
        with open(self.dest + ".part", "wb") as f:
            f.write(DATA + b"junk")
        server = Server()
        self.fetch(server)
        self.assertEqual(self.read(), DATA)
        self.assertEqual(server.asked, [None])

    def test_size_other_than_the_source_says_fails(self):
        # 682 a download that never reaches the source's size is an error, not a file
        with self.assertRaises(SystemExit):
            self.fetch(Server(), size=len(DATA) + 1)
        self.assertFalse(os.path.exists(self.dest))

    def test_every_attempt_dropped_fails(self):
        # 682 a server that never answers ends the run after TRIES attempts
        server = Server(["drop"] * lidar.TRIES)
        with self.assertRaises(SystemExit):
            self.fetch(server)
        self.assertEqual(len(server.asked), lidar.TRIES)


class RemoteSize(unittest.TestCase):
    def test_content_length(self):
        # 682 the file's size comes from the source's HEAD answer
        def opener(req, timeout=None):
            self.assertEqual(req.get_method(), "HEAD")
            return Resp(b"", headers={"Content-Length": "123"})

        self.assertEqual(lidar.remote_size(URL, opener), 123)

    def test_missing_file_is_an_error(self):
        # 682 a 404 stops the run instead of reading as an empty file
        def opener(req, timeout=None):
            raise urllib.error.HTTPError(URL, 404, "Not Found", {}, None)

        with self.assertRaises(SystemExit):
            lidar.remote_size(URL, opener)


class Md5(unittest.TestCase):
    def test_md5_of_a_file(self):
        # 682 the local md5 is what Drive's md5Checksum is compared with
        with tempfile.NamedTemporaryFile(delete=False) as f:
            f.write(b"abc")
        self.addCleanup(os.remove, f.name)
        self.assertEqual(lidar.md5_of(f.name), "900150983cd24fb0d6963f7d28e17f72")


class Access(unittest.TestCase):
    def test_writable_folder(self):
        # 683 a folder the account may add files to passes
        self.assertEqual(lidar.access_problem(FOLDER), "")

    def test_a_file_is_not_a_folder(self):
        # 683 a link to a file instead of the folder fails before any download
        self.assertIn("not a folder", lidar.access_problem({**FOLDER, "mimeType": "image/tiff"}))

    def test_trashed_folder(self):
        # 683 a trashed folder would swallow the files unseen
        self.assertIn("trash", lidar.access_problem({**FOLDER, "trashed": True}))

    def test_read_only_share(self):
        # 683 a folder shared as viewer fails with the fix in the message
        self.assertIn("editor", lidar.access_problem({**FOLDER, "capabilities": {"canAddChildren": False}}))

    def test_no_capabilities(self):
        # 683 an answer without capabilities is not taken as writable
        self.assertIn("editor", lidar.access_problem({k: v for k, v in FOLDER.items() if k != "capabilities"}))


class Space(unittest.TestCase):
    def test_free_bytes(self):
        # 683 free space is the limit less the usage; no limit is None
        self.assertEqual(lidar.free_bytes({"limit": "100", "usage": "30"}), 70)
        self.assertEqual(lidar.free_bytes({"limit": "100"}), 100)
        self.assertIsNone(lidar.free_bytes({"usage": "5"}))

    def test_levels(self):
        # 687 each source's own sizes: room for all passes, for one warns, for none fails
        for src in lidar.SOURCES:
            self.assertEqual(lidar.space_problem(None, src.largest, src.total), ("", ""))
            self.assertEqual(lidar.space_problem(src.total, src.largest, src.total), ("", ""))
            self.assertEqual(lidar.space_problem(src.largest, src.largest, src.total)[0], "warning")
            self.assertEqual(lidar.space_problem(src.largest - 1, src.largest, src.total)[0], "error")
            self.assertEqual(lidar.space_problem(-5, src.largest, src.total)[0], "error")


class Check(unittest.TestCase):
    ABOUT = {"user": {"emailAddress": "owner@example.com"}, "storageQuota": {}}

    def run_check(self, about, info, source="czechia"):
        paths = []

        def api_get(creds, path):
            paths.append(path)
            answer = about if path.startswith("/drive/v3/about") else info
            if isinstance(answer, Exception):
                raise answer
            return answer

        out = io.StringIO()
        with (
            mock.patch.object(lidar.auth, "from_env", return_value=object()),
            mock.patch.object(lidar.auth, "api_get", api_get),
            mock.patch("sys.stdout", out),
        ):
            code = lidar.main(["--check", f"--source={source}", f"--root={ROOT}"])
        return code, out.getvalue(), paths

    def test_good_folder(self):
        # 683 a signed-in account with a writable folder passes
        code, out, paths = self.run_check(self.ABOUT, FOLDER)
        self.assertEqual(code, 0)
        self.assertIn("is writable", out)
        self.assertTrue(any(ROOT in p for p in paths))

    def test_own_folder_checked(self):
        # 687 a source with a folder of its own checks that folder, not the root
        code, _, paths = self.run_check(self.ABOUT, FOLDER, source="austria")
        self.assertEqual(code, 0)
        self.assertTrue(any(lidar.source_or_die("austria").base in p for p in paths))

    def test_folder_unseen(self):
        # 683 a folder the account can't open fails naming the account to share it with
        code, out, _ = self.run_check(self.ABOUT, lidar.auth.AuthError("HTTP 404"))
        self.assertEqual(code, 1)
        self.assertIn("owner@example.com as editor", out)

    def test_read_only(self):
        # 683 a viewer share fails the check
        code, _, _ = self.run_check(self.ABOUT, {**FOLDER, "capabilities": {"canAddChildren": False}})
        self.assertEqual(code, 1)

    def test_full_drive(self):
        # 683 a Drive without room for a file fails the check
        code, out, _ = self.run_check({**self.ABOUT, "storageQuota": {"limit": "100", "usage": "100"}}, FOLDER)
        self.assertEqual(code, 1)
        self.assertIn("::error::", out)

    def test_no_sign_in(self):
        # 683 no secret fails at once
        with mock.patch.object(lidar.auth, "from_env", return_value=None), self.assertRaises(SystemExit):
            lidar.main(["--check", "--source=austria", f"--root={ROOT}"])


class Runs(unittest.TestCase):
    FILES = [("a.zip", "https://s.test/a.zip"), ("b.zip", "https://s.test/b.zip"), ("c.zip", "https://s.test/c.zip")]

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.batch = os.path.join(self.dir.name, "batch.tsv")
        self.output = os.path.join(self.dir.name, "out.txt")
        self.src = lidar.Source("test", "Test", "Testland", ("P",), lambda: self.FILES, 10, 100, "test")

    def start(self, patches):
        def ensure_path(creds, root, parts):
            print(f'    folder "{parts[-1]}" made')
            return "P1"

        patches += [
            mock.patch.object(lidar, "SOURCES", (self.src,)),
            mock.patch.object(lidar.auth, "from_env", return_value=object()),
            mock.patch.object(lidar.folder, "ensure_path", ensure_path),
            quiet(),
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)

    @staticmethod
    def listing(names, md5="900150983cd24fb0d6963f7d28e17f72", size=3):
        return (
            [{"id": n + "-id", "name": n, "path": n, "size": size, "raw": {"md5Checksum": md5}} for n in names],
            [],
        )

    def test_next(self):
        # 684 run 49289694451 failed: a folder message reached GITHUB_OUTPUT; only key=value lines go there
        self.start(
            [
                mock.patch.object(lidar.folder, "listing", return_value=self.listing(["a.zip"])),
                mock.patch.object(lidar, "remote_size", return_value=4),
            ]
        )
        code = lidar.main(
            ["--next", "--source=test", f"--root={ROOT}", f"--batch-file={self.batch}", f"--output={self.output}"]
        )
        self.assertEqual(code, 0)
        with open(self.output) as f:
            self.assertEqual(f.read().splitlines(), ["count=2", "left=2", "more=false"])
        with open(self.batch) as f:
            self.assertEqual(f.read(), "b.zip\thttps://s.test/b.zip\t4\nc.zip\thttps://s.test/c.zip\t4\n")

    def test_next_cut_by_bytes(self):
        # 687 a batch stops at the byte budget, and the chain goes on with the rest
        self.start(
            [
                mock.patch.object(lidar.folder, "listing", return_value=self.listing([])),
                mock.patch.object(lidar, "remote_size", return_value=4),
            ]
        )
        lidar.main(
            [
                "--next",
                "--source=test",
                f"--root={ROOT}",
                "--max-bytes=9",
                f"--batch-file={self.batch}",
                f"--output={self.output}",
            ]
        )
        with open(self.output) as f:
            self.assertEqual(f.read().splitlines(), ["count=2", "left=3", "more=true"])

    def run_copy(self, after_md5, before=()):
        with open(self.batch, "w") as f:
            f.write("a.zip\thttps://s.test/a.zip\t3\nb.zip\thttps://s.test/b.zip\t3\n")
        uploads, deleted = [], []

        def fetch(url, path, size):
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "wb") as f:
                f.write(b"abc")

        listings = [self.listing(before), self.listing(["a.zip", "b.zip"], md5=after_md5)]
        self.start(
            [
                mock.patch.object(lidar, "fetch", fetch),
                mock.patch.object(lidar.folder, "listing", side_effect=lambda *a, **k: listings.pop(0)),
                mock.patch.object(lidar.folder, "upload", lambda c, p, n, parent, d="": uploads.append((n, "new"))),
                mock.patch.object(
                    lidar.folder, "upload_clobber", lambda c, p, n, parent, d="": uploads.append((n, "clobber"))
                ),
                mock.patch.object(lidar.auth, "api_delete", lambda c, fid: deleted.append(fid)),
            ]
        )
        code = lidar.main(
            ["--copy", "--source=test", f"--root={ROOT}", f"--batch-file={self.batch}", f"--out={self.dir.name}/dl"]
        )
        return code, uploads, deleted

    def test_copy(self):
        # 687 each file is uploaded, its local copy removed, then checked on Drive
        code, uploads, deleted = self.run_copy("900150983cd24fb0d6963f7d28e17f72")
        self.assertEqual(code, 0)
        self.assertEqual(uploads, [("a.zip", "new"), ("b.zip", "new")])
        self.assertEqual(deleted, [])
        self.assertEqual(os.listdir(f"{self.dir.name}/dl"), [])

    def test_twin_is_overwritten(self):
        # 687 a name Drive already holds is overwritten in place, leaving one copy
        code, uploads, _ = self.run_copy("900150983cd24fb0d6963f7d28e17f72", before=["a.zip", "a.zip"])
        self.assertEqual(code, 0)
        self.assertEqual(uploads[0], ("a.zip", "clobber"))

    def test_bad_copy_deleted(self):
        # 687 a copy failing its check is deleted, so the next run copies it again instead of skipping it
        code, _, deleted = self.run_copy("ffff")
        self.assertEqual(code, 1)
        self.assertEqual(deleted, ["a.zip-id", "b.zip-id"])


if __name__ == "__main__":
    unittest.main()
