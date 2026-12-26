import contextlib
import hashlib
import io
import os
import tempfile
import unittest
from types import SimpleNamespace
from unittest import mock

from load import needs_cmd, worker

geoid = worker("drive/geoid.py")
dmr5 = worker("drive/dmr5.py")

GRID = b"the grid"


class Fetch(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.folder = os.path.join(work.name, "proj")
        sha = mock.patch.object(geoid, "SHA256", hashlib.sha256(GRID).hexdigest())
        sha.start()
        self.addCleanup(sha.stop)

    def fetch(self, answer):
        with mock.patch.object(geoid.urllib.request, "urlopen", side_effect=answer) as opened:
            return geoid.fetch(self.folder), opened.call_count

    # 812 the grid is downloaded once, then read from disk
    def test_downloaded_once(self):
        path, asked = self.fetch(lambda *a, **k: contextlib.closing(io.BytesIO(GRID)))
        self.assertEqual((os.path.basename(path), asked), (geoid.NAME, 1))
        self.assertEqual(self.fetch(AssertionError("asked twice")), (path, 0))

    def test_a_broken_file_is_replaced(self):
        os.makedirs(self.folder)
        path = os.path.join(self.folder, geoid.NAME)
        with open(path, "wb") as f:
            f.write(GRID[:3])
        self.fetch(lambda *a, **k: contextlib.closing(io.BytesIO(GRID)))
        with open(path, "rb") as f:
            self.assertEqual(f.read(), GRID)

    def test_another_file_stops_and_is_not_kept(self):
        with self.assertRaises(SystemExit) as caught:
            self.fetch(lambda *a, **k: contextlib.closing(io.BytesIO(b"an error page")))
        self.assertIn("sha256", str(caught.exception))
        self.assertEqual(os.listdir(self.folder), [])

    # 812 bug: with the grid out of reach the heights stayed 42 m too high, without an error
    def test_no_network_stops(self):
        with self.assertRaises(SystemExit) as caught:
            self.fetch(OSError("no route"))
        self.assertIn("no route", str(caught.exception))


class Environment(unittest.TestCase):
    def test_proj_keeps_its_own_folders(self):
        with mock.patch.object(geoid, "fetch"):
            env = geoid.add({"PROJ_DATA": "/usr/share/proj", "A": "1"}, "/work/proj")
        self.assertEqual(env, {"PROJ_DATA": os.pathsep.join(["/work/proj", "/usr/share/proj"]), "A": "1"})

    def test_folders_come_from_projinfo(self):
        with tempfile.TemporaryDirectory() as data:
            open(os.path.join(data, "proj.db"), "w").close()
            said = SimpleNamespace(stdout=f"/nowhere\n{data}\n")
            with mock.patch.object(geoid.subprocess, "run", return_value=said):
                self.assertEqual(geoid.proj_folders({}), [data])

    def test_no_proj_database_stops(self):
        with (
            mock.patch.object(geoid.subprocess, "run", return_value=SimpleNamespace(stdout="/nowhere\n")),
            self.assertRaises(SystemExit),
        ):
            geoid.proj_folders({})


class Check(unittest.TestCase):
    def check(self, height):
        with tempfile.TemporaryDirectory() as work:
            with mock.patch.object(geoid.subprocess, "run", return_value=SimpleNamespace(stdout=f"{height}\n")):
                return geoid.check(dmr5.cut.above_sea(), 3046, {}, work)

    def test_a_taken_off_geoid_passes(self):
        self.assertAlmostEqual(self.check(957.04), 42.96)

    # 812 bug: heights left as they were passed until the end of an hour's run
    def test_unchanged_heights_stop(self):
        for height in (1000.0, 1043.0):
            with self.assertRaises(SystemExit) as caught:
                self.check(height)
            self.assertIn("geoid is not taken off", str(caught.exception))

    @needs_cmd("gdal_create", "gdalwarp", "gdallocationinfo")
    def test_real_tools_without_the_grid_stop(self):
        with tempfile.TemporaryDirectory() as work:
            env = {**os.environ, "PROJ_NETWORK": "OFF"}
            with self.assertRaises(SystemExit):
                geoid.check(dmr5.cut.above_sea(), 3046, env, work)


class Order(unittest.TestCase):
    # 812 the grid is tried while the source is opened, before the long read
    def test_the_source_opens_with_the_checked_grid(self):
        tried = mock.Mock(side_effect=SystemExit("no grid"))
        args = SimpleNamespace(port=0, geoid="egm2008", work="work")
        with (
            mock.patch.object(dmr5, "serve_drive", return_value=("base", {}, {}, None)),
            mock.patch.object(dmr5.auth, "describe", return_value="owner"),
            mock.patch.object(dmr5, "geoid_env", tried),
            mock.patch.object(dmr5, "source_path") as opened,
            self.assertRaises(SystemExit),
        ):
            dmr5.open_source(args)
        tried.assert_called_once()
        opened.assert_not_called()


if __name__ == "__main__":
    unittest.main()
