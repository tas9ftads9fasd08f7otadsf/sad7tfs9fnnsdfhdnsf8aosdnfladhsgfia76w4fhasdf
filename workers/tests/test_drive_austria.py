import io
import os
import tempfile
import unittest
import urllib.error
from unittest import mock

from load import worker

copy = worker("drive/austria.py", name="drive_austria")

DATA = b"0123456789" * 3
URL = "https://bev.test/t.tif"


class Resp(io.BytesIO):
    def __init__(self, body, status=200, headers=None):
        super().__init__(body)
        self.status, self.headers = status, headers or {}

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


class Server:
    """BEV serving DATA; `script` says what each request gets instead, in order."""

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


class Tiles(unittest.TestCase):
    def test_fifty_five_distinct_tiles(self):
        # 682 BEV publishes 55 tiles of 50 km; a lost or doubled cell would skip or copy twice
        self.assertEqual(len(copy.TILES), 55)
        self.assertEqual(len(set(copy.TILES)), 55)

    def test_tile_url(self):
        # 682 BEV's download path carries the release date before the tile's name
        self.assertEqual(
            copy.tile_url("20250915", copy.TILES[0]),
            "https://data.bev.gv.at/download/ALS/DTM/20250915/ALS_DTM_CRS3035RES50000mN2550000E4650000.tif",
        )

    def test_unknown_tile_is_an_error(self):
        # 682 a typo must not read as a missing tile
        with self.assertRaises(SystemExit):
            copy.known_or_die("ALS_DTM_CRS3035RES50000mN0E0.tif")
        self.assertEqual(copy.known_or_die(copy.TILES[3]), copy.TILES[3])


class Pick(unittest.TestCase):
    SIZES = {n: 100 + i for i, n in enumerate(copy.TILES)}

    def test_nothing_copied_starts_at_the_first(self):
        # 682 an empty folder starts the chain at the first tile with all 55 left
        self.assertEqual(copy.pick(self.SIZES, {}), (copy.TILES[0], 55))

    def test_copied_tiles_are_skipped(self):
        # 682 a tile on Drive with BEV's size is done
        done = {n: self.SIZES[n] for n in copy.TILES[:3]}
        self.assertEqual(copy.pick(self.SIZES, done), (copy.TILES[3], 52))

    def test_a_short_copy_is_copied_again(self):
        # 682 a broken upload of another size must not count as copied
        done = {n: self.SIZES[n] for n in copy.TILES}
        done[copy.TILES[10]] -= 1
        self.assertEqual(copy.pick(self.SIZES, done), (copy.TILES[10], 1))

    def test_all_copied_ends_the_chain(self):
        # 682 nothing left gives an empty name, which stops the next run
        done = dict(self.SIZES)
        self.assertEqual(copy.pick(self.SIZES, done), ("", 0))

    def test_foreign_files_are_ignored(self):
        # 682 other files in the folder neither count nor break the pick
        done = {"notes.txt": 5, copy.TILES[0]: self.SIZES[copy.TILES[0]]}
        self.assertEqual(copy.pick(self.SIZES, done), (copy.TILES[1], 54))


class CopiedSizes(unittest.TestCase):
    @staticmethod
    def f(name, size, path=None):
        return {"name": name, "size": size, "path": path or name}

    def test_empty_folder(self):
        # 682 an empty release folder has nothing copied
        self.assertEqual(copy.copied_sizes([]), {})

    def test_one_file_a_name(self):
        # 682 a single file of a name gives its size
        self.assertEqual(copy.copied_sizes([self.f("a.tif", 7)]), {"a.tif": 7})

    def test_a_name_twice_is_not_copied(self):
        # 682 Drive allows twins; which one is good can't be told, so copy again
        self.assertEqual(copy.copied_sizes([self.f("a.tif", 7), self.f("a.tif", 7)]), {})

    def test_subfolders_do_not_count(self):
        # 682 a tile in a subfolder is not where the build looks for it
        self.assertEqual(copy.copied_sizes([self.f("a.tif", 7, "old/a.tif")]), {})


class Verify(unittest.TestCase):
    def test_the_same_file(self):
        # 682 one file of the size and md5 is a good copy
        self.assertEqual(copy.verify([{"size": 5, "md5": "ab"}], 5, "ab"), "")

    def test_missing(self):
        # 682 an upload that left nothing fails
        self.assertIn("0 files", copy.verify([], 5, "ab"))

    def test_twins(self):
        # 682 two files of the name fail, the clobber should have left one
        self.assertIn("2 files", copy.verify([{"size": 5, "md5": "ab"}] * 2, 5, "ab"))

    def test_other_size(self):
        # 682 a truncated copy fails on size
        self.assertIn("4 bytes", copy.verify([{"size": 4, "md5": "ab"}], 5, "ab"))

    def test_other_md5(self):
        # 682 a copy of the right size with other bytes fails on md5
        self.assertIn("md5", copy.verify([{"size": 5, "md5": "cd"}], 5, "ab"))

    def test_no_md5_from_drive(self):
        # 682 Drive answering no md5 is not taken as a match
        self.assertIn("(none)", copy.verify([{"size": 5, "md5": ""}], 5, "ab"))


class Fetch(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.dest = os.path.join(self.dir.name, "sub", "t.tif")

    def fetch(self, server, size=len(DATA)):
        return copy.fetch(URL, self.dest, size, opener=server, sleep=lambda s: None)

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
        server = Server(["half"], ranges=False)
        self.fetch(server)
        self.assertEqual(self.read(), DATA)

    def test_resumes_a_part_left_by_a_cancelled_run(self):
        # 682 a `.part` from before is kept and finished
        os.makedirs(os.path.dirname(self.dest))
        with open(self.dest + ".part", "wb") as f:
            f.write(DATA[:12])
        server = Server()
        self.fetch(server)
        self.assertEqual(self.read(), DATA)
        self.assertEqual(server.asked, ["bytes=12-"])

    def test_oversized_part_is_thrown_away(self):
        # 682 a `.part` larger than the tile is from another file and starts over
        os.makedirs(os.path.dirname(self.dest))
        with open(self.dest + ".part", "wb") as f:
            f.write(DATA + b"junk")
        server = Server()
        self.fetch(server)
        self.assertEqual(self.read(), DATA)
        self.assertEqual(server.asked, [None])

    def test_size_other_than_bev_says_fails(self):
        # 682 a download that never reaches BEV's size is an error, not a tile
        with self.assertRaises(SystemExit):
            self.fetch(Server(), size=len(DATA) + 1)
        self.assertFalse(os.path.exists(self.dest))

    def test_every_attempt_dropped_fails(self):
        # 682 a server that never answers ends the run after TRIES attempts
        server = Server(["drop"] * copy.TRIES)
        with self.assertRaises(SystemExit):
            self.fetch(server)
        self.assertEqual(len(server.asked), copy.TRIES)


class RemoteSize(unittest.TestCase):
    def test_content_length(self):
        # 682 the tile's size comes from BEV's HEAD answer
        def opener(req, timeout=None):
            self.assertEqual(req.get_method(), "HEAD")
            return Resp(b"", headers={"Content-Length": "123"})

        self.assertEqual(copy.remote_size(URL, opener), 123)

    def test_missing_release_is_an_error(self):
        # 682 a wrong release date answers 404, which must stop the run
        def opener(req, timeout=None):
            raise urllib.error.HTTPError(URL, 404, "Not Found", {}, None)

        with self.assertRaises(SystemExit):
            copy.remote_size(URL, opener)


class Md5(unittest.TestCase):
    def test_md5_of_a_file(self):
        # 682 the local md5 is what Drive's md5Checksum is compared with
        with tempfile.NamedTemporaryFile(delete=False) as f:
            f.write(b"abc")
        self.addCleanup(os.remove, f.name)
        self.assertEqual(copy.md5_of(f.name), "900150983cd24fb0d6963f7d28e17f72")


FOLDER = {
    "name": "Austria",
    "mimeType": "application/vnd.google-apps.folder",
    "trashed": False,
    "capabilities": {"canAddChildren": True},
}


class Access(unittest.TestCase):
    def test_writable_folder(self):
        # 683 a folder the account may add files to passes
        self.assertEqual(copy.access_problem(FOLDER), "")

    def test_a_file_is_not_a_folder(self):
        # 683 a link to a file instead of the folder fails before any download
        self.assertIn("not a folder", copy.access_problem({**FOLDER, "mimeType": "image/tiff"}))

    def test_trashed_folder(self):
        # 683 a trashed folder would swallow the tiles unseen
        self.assertIn("trash", copy.access_problem({**FOLDER, "trashed": True}))

    def test_read_only_share(self):
        # 683 a folder shared as viewer fails with the fix in the message
        self.assertIn("editor", copy.access_problem({**FOLDER, "capabilities": {"canAddChildren": False}}))

    def test_no_capabilities(self):
        # 683 an answer without capabilities is not taken as writable
        self.assertIn("editor", copy.access_problem({k: v for k, v in FOLDER.items() if k != "capabilities"}))


class Space(unittest.TestCase):
    def test_no_limit(self):
        # 683 an account without a limit has no free-space problem
        self.assertIsNone(copy.free_bytes({"usage": "5"}))
        self.assertEqual(copy.space_problem(None), ("", ""))

    def test_free_bytes(self):
        # 683 free space is the limit less the usage
        self.assertEqual(copy.free_bytes({"limit": "100", "usage": "30"}), 70)
        self.assertEqual(copy.free_bytes({"limit": "100"}), 100)

    def test_room_for_all(self):
        # 683 room for every tile passes quietly
        self.assertEqual(copy.space_problem(copy.ALL_TILES), ("", ""))

    def test_room_for_some(self):
        # 683 room for the largest tile but not all warns, the chain may still run
        self.assertEqual(copy.space_problem(copy.ALL_TILES - 1)[0], "warning")
        self.assertEqual(copy.space_problem(copy.LARGEST_TILE)[0], "warning")

    def test_no_room_for_a_tile(self):
        # 683 less than the largest tile fails before the download
        self.assertEqual(copy.space_problem(copy.LARGEST_TILE - 1)[0], "error")
        self.assertEqual(copy.space_problem(0)[0], "error")
        self.assertEqual(copy.space_problem(-5)[0], "error")


class Check(unittest.TestCase):
    ABOUT = {"user": {"emailAddress": "owner@example.com"}, "storageQuota": {}}

    def run_check(self, answers):
        def api_get(creds, path):
            answer = answers["about" if path.startswith("/drive/v3/about") else "file"]
            if isinstance(answer, Exception):
                raise answer
            return answer

        out = io.StringIO()
        with (
            mock.patch.object(copy.auth, "from_env", return_value=object()),
            mock.patch.object(copy.auth, "api_get", api_get),
            mock.patch("sys.stdout", out),
        ):
            code = copy.main(
                ["--check", "--folder=https://drive.google.com/drive/folders/1N1nyiZdpzBpgMiIEUiiDwVNyV8le63-H"]
            )
        return code, out.getvalue()

    def test_good_folder(self):
        # 683 a signed-in account with a writable folder passes
        code, out = self.run_check({"about": self.ABOUT, "file": FOLDER})
        self.assertEqual(code, 0)
        self.assertIn("is writable", out)

    def test_folder_unseen(self):
        # 683 a folder the account can't open fails naming the account to share it with
        code, out = self.run_check({"about": self.ABOUT, "file": copy.auth.AuthError("HTTP 404")})
        self.assertEqual(code, 1)
        self.assertIn("owner@example.com as editor", out)

    def test_read_only(self):
        # 683 a viewer share fails the check
        ro = {**FOLDER, "capabilities": {"canAddChildren": False}}
        code, out = self.run_check({"about": self.ABOUT, "file": ro})
        self.assertEqual(code, 1)

    def test_full_drive(self):
        # 683 a Drive without room for a tile fails the check
        about = {**self.ABOUT, "storageQuota": {"limit": "100", "usage": "100"}}
        code, out = self.run_check({"about": about, "file": FOLDER})
        self.assertEqual(code, 1)
        self.assertIn("::error::", out)

    def test_no_sign_in(self):
        # 683 no secret fails at once instead of after the disk cleanup
        with mock.patch.object(copy.auth, "from_env", return_value=None), self.assertRaises(SystemExit):
            copy.main(["--check", "--folder=1N1nyiZdpzBpgMiIEUiiDwVNyV8le63-H"])


class NextOutputs(unittest.TestCase):
    def run_next(self, copied):
        def ensure_folder(creds, parent, name):
            print(f'    folder "{name}" made')
            return "R1"

        listing = [{"name": n, "path": n, "size": 7} for n in copied]
        out = tempfile.NamedTemporaryFile("w+", delete=False)
        out.close()
        self.addCleanup(os.remove, out.name)
        with (
            mock.patch.object(copy.auth, "from_env", return_value=object()),
            mock.patch.object(copy.folder, "ensure_folder", ensure_folder),
            mock.patch.object(copy.folder, "listing", return_value=(listing, [])),
            mock.patch.object(copy, "remote_size", return_value=7),
            mock.patch("sys.stdout", io.StringIO()),
        ):
            code = copy.main(["--next", "--folder=1N1nyiZdpzBpgMiIEUiiDwVNyV8le63-H", f"--output={out.name}"])
        with open(out.name, encoding="utf-8") as f:
            return code, f.read().splitlines()

    def test_folder_message_stays_out_of_the_outputs(self):
        # 684 run 49289694451 failed: `folder "20250915" made` reached GITHUB_OUTPUT
        code, lines = self.run_next([])
        self.assertEqual(code, 0)
        self.assertEqual(lines, [f"tile={copy.TILES[0]}", "size=7", "left=55", "total_gb=0.0"])

    def test_all_copied(self):
        # 684 with every tile on Drive the outputs name no tile and none left
        code, lines = self.run_next(copy.TILES)
        self.assertEqual(lines[:3], ["tile=", "size=0", "left=0"])

    def test_outputs_are_key_value(self):
        # 684 every line GitHub reads is one key=value
        for line in copy.next_outputs("t.tif", 5, 3, 2e9):
            self.assertRegex(line, r"^[a-z_]+=[^\n]*$")


if __name__ == "__main__":
    unittest.main()
