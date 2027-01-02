import io
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from contextlib import closing, redirect_stdout
from unittest import mock

from load import WORKERS, needs, needs_cmd, worker

drive = worker("mountain/aerial-drive.py")
aerial = worker("mountain/aerial.py")
REPO = os.path.dirname(WORKERS)
BOX = [11.18, 47.25, 11.78, 47.52]


def square(w, s, e, n):
    return [(w, s), (e, s), (e, n), (w, n)]


class AerialDrive(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp)

    def test_the_grid_is_whole_tiles_of_the_zoom(self):
        # 735 gdalwarp's -te: tile 0 of zoom 0 is the whole world, a deeper one its share
        r = drive.R
        self.assertEqual(drive.grid(0, 0, 1, 1, 0), (-r, -r, r, r))
        w, s, e, n = drive.grid(2, 1, 3, 2, 2)
        self.assertAlmostEqual(e - w, r / 2)
        self.assertAlmostEqual(n - s, r / 2)
        self.assertEqual((w, n), (0.0, r / 2))
        self.assertAlmostEqual((e - w) / drive.SIZE, drive.resolution(2))

    def test_only_the_mosaics_over_the_box_are_read(self):
        # 735 a block that touches the box is read, one beside it is not
        extents = {
            "2023350_Mosaik_RGB.tif": square(11.0, 47.0, 11.5, 47.4),
            "2024450_Mosaik_RGB.tif": square(11.7, 47.5, 12.2, 47.9),
            "2022150_Mosaik_RGB.tif": square(9.5, 47.0, 10.0, 47.5),
        }
        self.assertEqual(drive.pick(extents, BOX), ["2023350_Mosaik_RGB.tif", "2024450_Mosaik_RGB.tif"])
        self.assertEqual(drive.pick({}, BOX), [])

    def test_a_point_no_mosaic_covers_is_named(self):
        # 735 a block missing on drive would leave the photos black there
        extents = {"a": square(11.0, 47.0, 11.5, 47.6), "b": square(11.5, 47.0, 12.0, 47.4)}
        points = [(11.2, 47.3), (11.7, 47.3), (11.7, 47.5)]
        self.assertEqual(drive.uncovered(extents, points), [(11.7, 47.5)])
        self.assertEqual(drive.uncovered({}, points), points)
        self.assertEqual(drive.uncovered(extents, []), [])

    def test_the_point_in_a_ring_is_even_odd(self):
        # 735 a tilted mosaic outline, as gdalinfo gives it for lambert austria
        ring = [(11.35, 47.30), (11.36, 46.94), (11.89, 46.95), (11.88, 47.31)]
        self.assertTrue(drive.inside((11.6, 47.1), ring))
        self.assertFalse(drive.inside((11.6, 47.32), ring))
        self.assertFalse(drive.inside((11.34, 47.1), ring))

    def test_mbtiles_rows_become_xyz_tiles(self):
        # 735 mbtiles counts rows from the south, the cache from the north
        mb = os.path.join(self.tmp, "w.mbtiles")
        with closing(sqlite3.connect(mb)) as db, db:
            db.execute("CREATE TABLE tiles (zoom_level, tile_column, tile_row, tile_data BLOB)")
            db.executemany("INSERT INTO tiles VALUES (?, ?, ?, ?)", [(3, 5, 0, b"a"), (3, 5, 7, b"b")])
        cache = os.path.join(self.tmp, "c")
        self.assertEqual(drive.unpack(mb, cache), 2)
        with open(drive.tile_path(cache, 3, 5, 7), "rb") as f:
            self.assertEqual(f.read(), b"a")
        with open(drive.tile_path(cache, 3, 5, 0), "rb") as f:
            self.assertEqual(f.read(), b"b")
        self.assertEqual(drive.tile_path(cache, 3, 5, 0), aerial.Fetcher("", cache).path(3, 5, 0))

    def test_an_empty_mbtiles_gives_nothing(self):
        # 735 a box with no photo writes no tile
        mb = os.path.join(self.tmp, "w.mbtiles")
        with closing(sqlite3.connect(mb)) as db, db:
            db.execute("CREATE TABLE tiles (zoom_level, tile_column, tile_row, tile_data BLOB)")
        self.assertEqual(drive.unpack(mb, os.path.join(self.tmp, "c")), 0)

    @needs("PIL")
    def test_a_parent_is_its_four_children(self):
        # 735 a shallower zoom from the deepest; a missing child stays black, none at all no tile
        from PIL import Image

        cache = os.path.join(self.tmp, "c")
        colours = {(4, 6): (200, 0, 0), (5, 6): (0, 200, 0), (4, 7): (0, 0, 200)}
        for (x, y), colour in colours.items():
            path = drive.tile_path(cache, 3, x, y)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            Image.new("RGB", (256, 256), colour).save(path, "JPEG")
        made = drive.pyramid(cache, 3, 1, [(2, 2, 3), (2, 0, 0), (1, 1, 1)])
        self.assertEqual(made, 2)
        self.assertFalse(os.path.exists(drive.tile_path(cache, 2, 0, 0)))
        with Image.open(drive.tile_path(cache, 2, 2, 3)) as img:
            px = img.convert("RGB")
            for (x, y), (r, g, b) in [((64, 64), (200, 0, 0)), ((192, 64), (0, 200, 0)), ((64, 192), (0, 0, 200))]:
                got = px.getpixel((x, y))
                self.assertTrue(all(abs(a - c) < 30 for a, c in zip(got, (r, g, b))), (x, y, got))
            self.assertTrue(all(v < 30 for v in px.getpixel((192, 192))))
        self.assertTrue(os.path.isfile(drive.tile_path(cache, 1, 1, 1)))
        self.assertEqual(drive.pyramid(cache, 3, 1, []), 0)

    @needs("PIL")
    def test_a_full_cache_reads_no_drive(self):
        # 735 a second run of the same range builds from the cache alone
        from PIL import Image

        cache = os.path.join(self.tmp, "c")
        wanted = [(2, 1, 1), (3, 2, 2), (3, 3, 3)]
        for z, x, y in wanted[1:]:
            path = drive.tile_path(cache, z, x, y)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            Image.new("RGB", (256, 256), (9, 9, 9)).save(path, "JPEG")
        with mock.patch.object(drive, "warp") as warp, redirect_stdout(io.StringIO()):
            drive.render({"drive": ["Austria"]}, BOX, 2, 3, cache, wanted, None, aerial.tile_range)
        warp.assert_not_called()
        self.assertTrue(os.path.isfile(drive.tile_path(cache, 2, 1, 1)))

    def test_a_missing_deep_tile_reads_drive(self):
        # 735 one deepest tile short and the box is warped again; with nothing shallower, PIL isn't needed
        cache = os.path.join(self.tmp, "c")
        with mock.patch.object(drive, "warp") as warp, redirect_stdout(io.StringIO()):
            drive.render({"drive": ["Austria"]}, BOX, 2, 3, cache, [(3, 2, 2)], None, aerial.tile_range)
        warp.assert_called_once()

    def test_a_source_names_its_own_way_from_its_datum(self):
        # 829 S-JTSK by PROJ's own choice put Slovak photos up to 1.6 m off; others warp as before
        self.assertEqual(drive.conversion({"drive": ["Austria"]}), [])
        self.assertEqual(drive.conversion({"pipeline": ["+proj=pipeline", "+step"]}), ["-ct", "+proj=pipeline +step"])

    def test_a_fresh_runner_has_no_cache_folder(self):
        # 738 karwendel-west crashed: mkdtemp beside aerial-cache/summer before aerial-cache existed
        cache = os.path.join(self.tmp, "aerial-cache", "summer")
        with drive.scratch(cache) as tmp:
            self.assertEqual(os.path.dirname(tmp), os.path.join(self.tmp, "aerial-cache"))
        self.assertFalse(os.path.exists(tmp))
        self.assertFalse(os.path.exists(cache))

    def test_an_existing_cache_folder_is_kept(self):
        # 738 a second run finds the folder and its tiles there
        cache = os.path.join(self.tmp, "aerial-cache", "summer")
        os.makedirs(cache)
        with drive.scratch(cache):
            pass
        self.assertTrue(os.path.isdir(cache))

    def test_a_bare_cache_name_sits_in_the_working_folder(self):
        # 738 a cache given without a folder still has a parent to make the scratch in
        with mock.patch("os.getcwd", return_value=self.tmp), drive.scratch("cache") as tmp:
            self.assertEqual(os.path.dirname(tmp), self.tmp)

    def test_without_the_root_folder_it_stops(self):
        # 735 the drive folder of aerial photos is a variable of the job
        with mock.patch.dict(os.environ, {drive.ROOT_ENV: ""}), self.assertRaises(SystemExit) as cm:
            drive.warp({"drive": ["Austria"]}, BOX, 18, self.tmp, None, aerial.tile_range)
        self.assertIn(drive.ROOT_ENV, str(cm.exception))

    @needs_cmd("gdal_create", "gdalwarp")
    def test_gdal_warps_a_lambert_mosaic_into_tiles(self):
        # 735 the same gdalwarp call on a small block in epsg:31287, as bev's dop is
        src = os.path.join(self.tmp, "m.tif")
        subprocess.run(
            ["gdal_create", "-of", "GTiff", "-outsize", "400", "400", "-bands", "3", "-burn", "90", "-burn", "140",
             "-burn", "60", "-a_srs", "EPSG:31287", "-a_ullr", "250000", "380000", "290000", "340000", src],
            check=True, capture_output=True,
        )  # fmt: skip
        box = [11.4, 47.0, 11.6, 47.2]
        x0, y0, x1, y1 = aerial.tile_range(box, 12)
        mb = os.path.join(self.tmp, "w.mbtiles")
        res = repr(drive.resolution(12))
        subprocess.run(
            ["gdalwarp", "-q", "-t_srs", "EPSG:3857", "-te", *map(repr, drive.grid(x0, y0, x1, y1, 12)),
             "-tr", res, res, "-of", "MBTiles", "-co", "TILE_FORMAT=JPEG", src, mb],
            check=True, capture_output=True,
        )  # fmt: skip
        cache = os.path.join(self.tmp, "c")
        drive.unpack(mb, cache)
        for x in range(x0, x1):
            for y in range(y0, y1):
                self.assertTrue(os.path.isfile(drive.tile_path(cache, 12, x, y)), (x, y))


class AerialOnDrive(unittest.TestCase):
    def run_aerial(self, *args):
        cmd = [sys.executable, os.path.join(WORKERS, "mountain", "aerial.py"), "--bbox=11.18,47.25,11.78,47.52"]
        return subprocess.run([*cmd, "--out=-", *args], capture_output=True, text=True, cwd=REPO)

    def test_the_job_asks_whether_a_source_reads_drive(self):
        # 735 only a source with `drive` needs gdal on the runner
        self.assertEqual(self.run_aerial("--season=summer", "--source=bev_dop", "--on-drive").returncode, 0)
        self.assertEqual(self.run_aerial("--season=summer", "--source=basemap_at", "--on-drive").returncode, 1)
        self.assertEqual(self.run_aerial("--season=winter", "--source=", "--on-drive").returncode, 1)
        given = self.run_aerial("--season=summer", "--source=bev_dop", "--url=https://x/{z}/{x}/{y}.jpg", "--on-drive")
        self.assertEqual(given.returncode, 1)

    def test_bev_dop_is_on_drive_and_credited(self):
        # 735 karwendel's summer photos come from bev's dop on drive, credited to bev
        with open(os.path.join(REPO, "config", "map-settings.json"), encoding="utf-8") as f:
            settings = json.load(f)
        src = settings["sources"]["aerial"]["bev_dop"]
        self.assertEqual(src["drive"], ["Austria", "BEV DOP 20 cm"])
        self.assertNotIn("url", src)
        self.assertEqual((src["season"], src["covers"], src["credits"]), ("summer", ["AT"], ["bev_dop"]))
        self.assertIn("Orthophoto", settings["credits"]["bev_dop"]["work"])
        for key in ("karwendel-west", "karwendel-ost"):
            self.assertEqual(settings["maps"]["mountains"]["ranges"][key]["settings"]["aerial_summer"], "bev_dop")

    def test_bavarias_photos_are_where_the_import_puts_them(self):
        # 851 the settings entry and the import name one folder, credited to Bavaria's survey
        with open(os.path.join(REPO, "config", "map-settings.json"), encoding="utf-8") as f:
            settings = json.load(f)
        src = settings["sources"]["aerial"]["de_dop20"]
        sources = worker("drive/sources.py", name="drive_sources")
        found = next(s for s in sources.SOURCES if s.key == "bavaria-aerial")
        self.assertEqual(src["drive"], [found.country, *found.path])
        self.assertEqual((src["season"], src["covers"]), ("summer", ["DE"]))
        self.assertIn("DOP20", settings["credits"][src["credits"][0]]["work"])

    def test_south_tyrols_photos_are_where_the_import_puts_them(self):
        # 781 a folder spelled otherwise would leave the range without photos
        with open(os.path.join(REPO, "config", "map-settings.json"), encoding="utf-8") as f:
            settings = json.load(f)
        src = settings["sources"]["aerial"]["bz_ortho2023"]
        self.assertEqual(src["drive"], ["Italy", "South Tyrol orthophoto 2023 20 cm"])
        self.assertEqual((src["season"], src["covers"]), ("summer", ["IT"]))
        self.assertIn(src["credits"][0], settings["credits"])

    def test_slovakias_photos_are_where_the_import_puts_them(self):
        # 829 the import and the maps read one entry, and a missing shift grid stops the warp
        with open(os.path.join(REPO, "config", "map-settings.json"), encoding="utf-8") as f:
            settings = json.load(f)
        src = settings["sources"]["aerial"]["ofmozaika_sk_drive"]
        sources = worker("drive/sources.py", name="drive_sources")
        found = next(s for s in sources.SOURCES if s.key == "slovakia-aerial")
        self.assertEqual(src["drive"], [found.country, *found.path])
        self.assertEqual((src["season"], src["covers"], src["credits"]), ("summer", ["SK"], ["ortofoto"]))
        way = drive.conversion(src)[1]
        self.assertIn("+grids=sk_gku_JTSK03_to_JTSK.tif +step", way)
        self.assertTrue(way.startswith("+proj=pipeline") and "+proj=webmerc" in way)

    def test_every_slovak_cycle_is_where_its_import_puts_it(self):
        # 830 each cycle's entry matches its source's folder and warps by the same shift grid
        with open(os.path.join(REPO, "config", "map-settings.json"), encoding="utf-8") as f:
            settings = json.load(f)
        aerial = settings["sources"]["aerial"]
        sources = worker("drive/sources.py", name="drive_sources")
        keys = {
            "ofmozaika_sk_2017_drive": "slovakia-aerial-2017",
            "ofmozaika_sk_drive": "slovakia-aerial",
            "ofmozaika_sk_2023_drive": "slovakia-aerial-2023",
        }
        for entry, key in keys.items():
            src, found = aerial[entry], next(s for s in sources.SOURCES if s.key == key)
            self.assertEqual(src["drive"], [found.country, *found.path], entry)
            self.assertEqual((src["season"], src["covers"], src["credits"]), ("summer", ["SK"], ["ortofoto"]))
            self.assertEqual(src["pipeline"], aerial["ofmozaika_sk_drive"]["pipeline"], entry)
            self.assertEqual((found.kind, found.build), ("aerial", sources.slovakia.build_block))

    @needs_cmd("cs2cs", "cct")
    def test_slovakias_helmert_step_is_projs_own(self):
        # 829 a sign turned in the settings would shift every photo by hundreds of metres
        with open(os.path.join(REPO, "config", "map-settings.json"), encoding="utf-8") as f:
            steps = json.load(f)["sources"]["aerial"]["ofmozaika_sk_drive"]["pipeline"]
        way = " ".join(s for s in steps if "hgridshift" not in s).split()
        point = "-443000 -1172000 0\n"
        ours = subprocess.run(["cct", *way], input=point, capture_output=True, text=True, check=True).stdout.split()
        theirs = subprocess.run(
            ["cs2cs", "EPSG:8353", "EPSG:3857"], input=point, capture_output=True, text=True, check=True
        ).stdout.split()
        for a, b in zip(ours[:2], theirs[:2]):
            self.assertAlmostEqual(float(a), float(b), delta=0.1)


class SettingsLintDrive(unittest.TestCase):
    def lint(self, change):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp)
        shutil.copytree(os.path.join(REPO, "config"), os.path.join(tmp, "config"))
        for name in ("workers", ".github"):
            os.symlink(os.path.join(REPO, name), os.path.join(tmp, name))
        path = os.path.join(tmp, "config", "map-settings.json")
        with open(path, encoding="utf-8") as f:
            settings = json.load(f)
        change(settings["sources"]["aerial"]["bev_dop"])
        with open(path, "w", encoding="utf-8") as f:
            json.dump(settings, f, indent=2, ensure_ascii=False)
        lint = os.path.join(tmp, "workers", "lint", "settings.py")
        return subprocess.run([sys.executable, lint], capture_output=True, text=True, cwd=tmp)

    @needs("yaml")
    def test_a_source_names_a_url_or_a_drive_path(self):
        # 735 a photo source is read from a server or from drive, never neither or both
        self.assertEqual(self.lint(lambda s: None).returncode, 0)
        neither = self.lint(lambda s: s.pop("drive"))
        self.assertIn("needs a `url` or a `drive` path", neither.stdout)
        both = self.lint(lambda s: s.update(url="https://x/{z}/{x}/{y}.jpg"))
        self.assertIn("needs a `url` or a `drive` path", both.stdout)
        flat = self.lint(lambda s: s.update(drive="Austria/BEV DOP 20 cm"))
        self.assertIn("not a list of folder names", flat.stdout)

    @needs("yaml")
    def test_zips_and_a_pipeline_are_lists_of_a_drive_source(self):
        # 829 a text instead of a list would be read letter by letter
        self.assertEqual(self.lint(lambda s: s.update(zips=["https://x/a.zip"], pipeline=["+proj"])).returncode, 0)
        for field in ("zips", "pipeline"):
            with self.subTest(field):
                self.assertIn("not a list of texts", self.lint(lambda s: s.update({field: "+proj"})).stdout)
                self.assertIn("not a list of texts", self.lint(lambda s: s.update({field: [""]})).stdout)

        def served(s):
            s.pop("drive")
            s.update(url="https://x/{z}/{x}/{y}.jpg", zips=["https://x/a.zip"])

        self.assertIn("only a source on `drive` reads", self.lint(served).stdout)


if __name__ == "__main__":
    unittest.main()
