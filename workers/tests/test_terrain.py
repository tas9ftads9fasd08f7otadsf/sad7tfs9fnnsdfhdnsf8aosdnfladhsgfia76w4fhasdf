import io
import json
import math
import os
import subprocess
import tempfile
import time
import unittest
import unittest.mock
from concurrent.futures import ThreadPoolExecutor

from load import needs, needs_cmd, worker

rmask = worker("lib/region-mask.py")
SQUARE = [([(19.0, 49.0), (20.0, 49.0), (20.0, 50.0), (19.0, 50.0)], False)]
WITH_HOLE = SQUARE + [([(19.4, 49.4), (19.6, 49.4), (19.6, 49.6), (19.4, 49.6)], True)]


class RegionMask(unittest.TestCase):
    def test_inside_with_hole(self):
        self.assertTrue(rmask.inside(WITH_HOLE, 19.2, 49.2))
        self.assertFalse(rmask.inside(WITH_HOLE, 19.5, 49.5))
        self.assertFalse(rmask.inside(WITH_HOLE, 20.5, 49.5))

    def test_touches(self):
        m = rmask.Mask(SQUARE, (18.0, 48.0, 21.0, 51.0), cells=64)
        self.assertTrue(m.touches(19.9, 49.9, 20.1, 50.1))
        self.assertFalse(m.touches(20.2, 49.0, 20.4, 49.5))
        self.assertFalse(m.touches(30.0, 49.0, 31.0, 50.0))
        self.assertAlmostEqual(m.pct, 100 / 9, delta=1)

    @needs("numpy")
    def test_a_fine_outline_masks_in_seconds(self):
        # 586 a full-detail region outline kept the terrain job in its mask for minutes
        ring = [
            (19.5 + 0.4 * math.cos(2 * math.pi * k / 20000), 49.5 + 0.4 * math.sin(2 * math.pi * k / 20000))
            for k in range(20000)
        ]
        started = time.monotonic()
        m = rmask.Mask([(ring, False)], (19.0, 49.0, 20.0, 50.0), cells=2048)
        self.assertLess(time.monotonic() - started, 20)
        self.assertAlmostEqual(m.pct, 100 * math.pi * 0.4**2, delta=0.5)

    def test_numpy_and_plain_masks_agree(self):
        # 586 the scanline grid must flag the cells the ray cast does, holes included
        bbox = (18.0, 48.0, 21.0, 51.0)
        fast = rmask._grid(WITH_HOLE, bbox, 48, 48)
        plain = bytearray(48 * 48)
        for j in range(48):
            for i in range(48):
                plain[j * 48 + i] = rmask.inside(WITH_HOLE, 18.0 + (i + 0.5) / 16, 48.0 + (j + 0.5) / 16)
        self.assertEqual(fast, plain)

    def tile_at(self, z, lon, lat):
        n = 2**z
        x = int((lon + 180) / 360 * n)
        y = int((1 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2 * n)
        return x, y

    def test_tile_outside_the_border(self):
        # fix 1160: hillshading and rocks ran past the county border
        z = 12
        m = rmask.Mask(SQUARE, (18.0, 48.0, 21.0, 51.0), cells=512)
        x, y = self.tile_at(z, 19.5, 49.5)
        self.assertTrue(rmask.tile_touches(m, z, x, y))
        east_x, _ = self.tile_at(z, 20.0, 49.5)
        self.assertGreater(rmask.tile_box(z, east_x + 1, y)[0], 20.0)
        self.assertTrue(rmask.tile_touches(m, z, east_x + 1, y), "half a tile may overhang")
        self.assertFalse(rmask.tile_touches(m, z, east_x + 1, y, grow=0))
        self.assertFalse(rmask.tile_touches(m, z, east_x + 2, y))

    def test_tile_box(self):
        w, s, e, n = rmask.tile_box(1, 1, 0)
        self.assertEqual((w, e), (0.0, 180.0))
        self.assertAlmostEqual(n, 85.0511, places=3)
        self.assertEqual(s, 0.0)

    @needs("numpy")
    def test_pixel_mask(self):
        box = (18.0, 48.0, 21.0, 51.0)
        mask = rmask.pixel_mask(WITH_HOLE, box, 30, 30)
        self.assertEqual(int(mask.sum()), 100 - 4)
        self.assertTrue(mask[12, 12])
        self.assertFalse(mask[0, 0])
        self.assertFalse(mask[15, 15], "in the hole")
        grown = rmask.pixel_mask(SQUARE, box, 30, 30, grow=1)
        self.assertEqual(int(grown.sum()), 12 * 12)
        shrunk = rmask.pixel_mask(SQUARE, box, 30, 30, grow=-1)
        self.assertEqual(int(shrunk.sum()), 8 * 8)
        inner = rmask.pixel_mask(SQUARE, (19.2, 49.2, 19.8, 49.8), 6, 6, grow=-1)
        self.assertTrue(inner.all(), "a strip's own edge isn't the region's")


@needs("numpy")
class Height(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import numpy as np

        cls.np = np
        cls.h = worker("terrain/height.py")

    def test_linear_between_two_sides(self):
        np = self.np
        g = np.array([[10.0, 0, 0, 0, 50.0]])
        got = self.h.fill_nodata(g, g == 0)
        self.assertEqual(got.tolist(), [[10.0, 20.0, 30.0, 40.0, 50.0]])

    def test_corner_without_a_neighbour_in_its_row(self):
        np = self.np
        g = np.array([[0.0, 0.0], [7.0, 9.0]])
        got = self.h.fill_nodata(g, g == 0)
        self.assertEqual(got.tolist(), [[7.0, 9.0], [7.0, 9.0]])

    def test_all_missing_unchanged(self):
        np = self.np
        g = np.full((3, 3), self.h.NODATA)
        self.assertIs(self.h.fill_nodata(g, np.ones_like(g, dtype=bool)), g)

    def test_edge_height_takes_the_rim(self):
        np = self.np
        g = np.full((5, 5), 100.0)
        g[2, 2] = 900.0
        known = np.ones((5, 5), dtype=bool)
        self.assertEqual(self.h.edge_height(g, known), 100.0)

    def test_nothing_is_shaded_past_the_border(self):
        # fix 2052: the app draws no `outside` fill, so the plane's wall showed past the border
        np = self.np
        box = (18.0, 48.0, 21.0, 51.0)
        known = rmask.pixel_mask(SQUARE, box, 30, 30)
        keep = rmask.pixel_mask(SQUARE, box, 30, 30, grow=self.edge())
        terrain = np.random.default_rng(7).uniform(0.0, 2000.0, (30, 30))
        g = np.pad(self.h.flatten_outside(terrain, keep, 500.0), 1, mode="edge")
        # hillshade reads a pixel's 3 × 3 neighbourhood
        rough = np.zeros((30, 30))
        for dy in (0, 1, 2):
            for dx in (0, 1, 2):
                rough = np.maximum(rough, np.abs(g[dy : dy + 30, dx : dx + 30] - g[1:31, 1:31]))
        self.assertEqual(float(rough[~known].max()), 0.0)
        self.assertGreater(float(rough[known].max()), 0.0)

    def edge(self):
        import re

        with open(os.path.join(os.path.dirname(__file__), "..", "terrain", "tiles.py")) as f:
            src = f.read()
        return int(re.search(r'"--edge",\s*type=int,\s*default=(-?\d+)', src).group(1))

    def test_only_a_whole_region_goes_abroad(self):
        # 579 a range is cut to its box and `DEM_FILL` already goes past it
        with open(os.path.join(os.path.dirname(__file__), "..", "terrain", "build.sh")) as f:
            src = f.read()
        self.assertIn('if [ "$CUT_KEY" = whole ] && [ -s data/state.geojson ]; then', src)
        self.assertIn('"${ABROAD[@]}"', src)

    def test_a_range_runs_past_its_box(self):
        with open(os.path.join(os.path.dirname(__file__), "..", "terrain", "build.sh")) as f:
            src = f.read()
        self.assertIn('[ "$CUT_KEY" != whole ] && EDGE=1', src)
        self.assertIn('--edge="$EDGE"', src)

    def test_ground_steps_off_the_plane(self):
        # Riki Maps AEXu: a meadow at the plane's height read as no ground and drew squares
        np = self.np
        g = np.array([[928.0, 928.001], [928.0, 950.0]])
        ground = np.array([[True, True], [False, True]])
        out = self.h.off_the_plane(g, ground, 928.0, 8)
        self.assertEqual(out.tolist(), [[928.0 + 1 / 256, 928.0 + 1 / 256], [928.0, 950.0]])
        self.assertIs(self.h.off_the_plane(g, ground, None, 8), g)

    def test_mountains_go_on_past_the_state_border(self):
        # 579 beyond the state the abroad model, over a neighbouring region still the plane
        np = self.np
        box = (18.0, 48.0, 21.0, 51.0)
        state = [([(18.0, 48.0), (20.0, 48.0), (20.0, 51.0), (18.0, 51.0)], False)]
        region = [([(19.0, 48.0), (20.0, 48.0), (20.0, 49.5), (19.0, 49.5)], False)]
        keep = rmask.pixel_mask(region, box, 30, 30, grow=self.edge())
        home = rmask.pixel_mask(state, box, 30, 30, grow=self.edge())
        terrain = np.full((30, 30), 700.0)
        fill = np.full((30, 30), 1800.0)
        missing = np.zeros((30, 30), dtype=bool)
        missing[:, -1] = True
        g, ground = self.h.fill_abroad(self.h.flatten_outside(terrain, keep, 500.0), keep, home, fill, missing)
        self.assertEqual(g[25, 15], 700.0, "the region keeps its own model")
        self.assertEqual(g[5, 15], 500.0, "a neighbouring region in the state is the plane")
        self.assertEqual(g[25, 22], 1800.0, "beyond the state border")
        self.assertEqual(g[25, 29], 500.0, "no abroad height: the plane")
        self.assertEqual(set(g[25, 11:25].tolist()), {700.0, 1800.0}, "no plane between the region and abroad")
        self.assertTrue(ground[25, 22])
        self.assertFalse(ground[5, 15] or ground[25, 29])

    def test_no_gap_between_the_region_and_abroad(self):
        # 845 the region's line ran a hair inside the state's: 670 m pits on 2,000 m ridges
        np = self.np
        keep = np.zeros((12, 12), dtype=bool)
        keep[6:, :] = True
        home = keep.copy()
        for x in (1, 4, 5, 6):
            keep[6, x] = False
        home[:, :2] = True
        grid = self.h.flatten_outside(np.full((12, 12), 2000.0), keep, 670.0)
        nothing = np.zeros((12, 12), dtype=bool)
        g, ground = self.h.fill_abroad(grid, keep, home, np.full((12, 12), 1900.0), nothing)
        self.assertTrue(all(1900.0 <= g[6, x] <= 2000.0 for x in (4, 5, 6)), g[6].tolist())
        self.assertTrue(ground[6, 4:7].all())
        self.assertTrue((g[:5, 0] == 670.0).all(), "a neighbouring region in the state is the plane")
        self.assertFalse(ground[:5, 0].any())

    def test_wide_gaps_are_no_slivers(self):
        # 845 a neighbouring region, a corner of it, and no ground at all stay the plane
        np = self.np
        for cut in (np.s_[:, 5:], np.s_[:3, :3], np.s_[4:8, 4:8], np.s_[:, :], np.s_[0:0, 0:0]):
            ground = np.ones((12, 12), dtype=bool)
            ground[cut] = False
            grid = np.where(ground, 2000.0, 670.0)
            g, still = self.h.close_slivers(grid, ground)
            self.assertEqual(g.tolist(), grid.tolist())
            self.assertEqual(still.tolist(), ground.tolist())

    def test_flatten_outside(self):
        np = self.np
        g = np.array([[1.0, 2.0], [3.0, 4.0]])
        known = np.array([[True, False], [False, True]])
        self.assertEqual(self.h.flatten_outside(g, known, 0.5).tolist(), [[1.0, 0.5], [0.5, 4.0]])


@needs("numpy", "PIL")
class TerrainTiles(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import numpy as np

        cls.np = np
        cls.t = worker("terrain/tiles.py")

    def decode(self, rgb):
        rgb = rgb.astype(self.np.float64)
        return rgb[..., 0] * 256 + rgb[..., 1] + rgb[..., 2] / 256 - 32768

    def test_terrarium_round_trip(self):
        np = self.np
        heights = np.array([[-430.3, 0.0, 132.71], [2654.987, 8848.1, 1.0 / 3]])
        for bits in (0, 3, 6):
            with self.subTest(bits=bits):
                back = self.decode(self.t.terrarium(heights, bits))
                self.assertLessEqual(float(np.abs(back - heights).max()), 0.5 / 2**bits + 1e-9)

    def test_tile_range(self):
        self.assertEqual(self.t.tile_range(0, -180, -85, 180, 85), (0, 0, 0, 0))
        for z, lon, lat in ((14, 17.1, 48.142), (12, 22.53, 49.1), (8, -74.0, -3.5)):
            n = 2**z
            x = int((lon + 180) / 360 * n)
            y = int((1 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2 * n)
            self.assertEqual(self.t.tile_range(z, lon, lat, lon, lat), (x, x, y, y))
        x0, x1, y0, y1 = self.t.tile_range(10, 17.0, 47.7, 22.6, 49.6)
        self.assertLess(x0, x1)
        self.assertLess(y0, y1, "y grows southwards")

    def test_mercator(self):
        self.assertEqual(self.t.merc_x(0), 0)
        self.assertAlmostEqual(self.t.merc_x(180), self.t.ORIGIN)
        self.assertAlmostEqual(self.t.merc_y(85.05112878), self.t.ORIGIN, delta=1)
        self.assertEqual(self.t.merc_y(90), self.t.merc_y(89))

    def test_is_flat(self):
        np = self.np
        self.assertTrue(self.t.is_flat(np.zeros((4, 4)), 10))
        hill = np.zeros((4, 4))
        hill[2, 2] = 5
        self.assertFalse(self.t.is_flat(hill, 10))
        self.assertFalse(self.t.is_flat(np.zeros((1, 4)), 10))

    @needs_cmd("gdalwarp")
    def test_a_failed_warp_says_why(self):
        # 586 a failed warp in CI exited 1 with no word; its message must reach the log
        with self.assertRaises(RuntimeError) as err:
            self.t.warp_level("/nonexistent/all.vrt", os.devnull, 0, 0, 10, 10, 2, 2, "average")
        self.assertIn("failed with exit", str(err.exception))
        self.assertIn("/nonexistent/all.vrt", str(err.exception))

    def test_png_reads_back(self):
        from PIL import Image

        np = self.np
        rng = np.random.default_rng(1)
        arr = rng.integers(0, 256, (37, 23, 3), dtype=np.uint8)
        back = np.asarray(Image.open(io.BytesIO(self.t.png_rgb(arr))).convert("RGB"))
        self.assertTrue((back == arr).all())


class Abroad(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.a = worker("terrain/abroad.py")

    def test_tile_names(self):
        # 579 Copernicus names a tile by its south-west corner
        self.assertEqual(self.a.tile_name(49, 20), "Copernicus_DSM_COG_10_N49_00_E020_00_DEM")
        self.assertEqual(self.a.tile_name(-4, -74), "Copernicus_DSM_COG_10_S04_00_W074_00_DEM")

    def test_the_bbox_is_padded(self):
        # 579 low zooms reach past the region; the abroad model must too
        urls = self.a.tile_urls(20.0, 48.7, 22.6, 49.6, pad=1.0)
        self.assertEqual(len(urls), 5 * 4)
        self.assertIn(
            "/vsicurl/https://copernicus-dem-30m.s3.amazonaws.com/"
            "Copernicus_DSM_COG_10_N50_00_E023_00_DEM/"
            "Copernicus_DSM_COG_10_N50_00_E023_00_DEM.tif",
            urls,
        )
        self.assertNotIn("N51", " ".join(urls))


@needs("PIL", "pmtiles")
class TerrainPlane(unittest.TestCase):
    """The plane's height, which the app leaves out where it cuts or merges heights."""

    @classmethod
    def setUpClass(cls):
        cls.p = worker("terrain/plane.py")

    def tile(self, plane_share):
        from PIL import Image

        image = Image.new("RGB", (256, 256), (131, 229, 0))  # 997 m
        hill = int(256 * (1 - plane_share) ** 0.5)
        for x in range(hill):
            for y in range(hill):
                image.putpixel((x, y), (131, (x * 7 + y) % 256, x % 256))
        out = io.BytesIO()
        image.save(out, "WEBP", lossless=True)
        return out.getvalue()

    def test_the_commonest_height_is_the_plane(self):
        self.assertEqual(self.p.plane_of(self.tile(0.9)), 997)

    def test_ground_alone_has_no_plane(self):
        self.assertIsNone(self.p.plane_of(self.tile(0.1)))

    def test_read_from_the_archive(self):
        import tempfile

        from pmtiles.tile import Compression, TileType, zxy_to_tileid
        from pmtiles.writer import Writer

        folder = tempfile.mkdtemp()
        path = os.path.join(folder, "r-terrain.pmtiles")
        z, x, y = 5, 17, 10
        with open(path, "wb") as f:
            writer = Writer(f)
            writer.write_tile(zxy_to_tileid(z, x, y), self.tile(0.9))
            writer.finalize(
                {
                    "tile_type": TileType.WEBP,
                    "tile_compression": Compression.NONE,
                    "min_zoom": z,
                    "max_zoom": z,
                    "min_lon_e7": int(19.0e7),
                    "min_lat_e7": int(49.0e7),
                    "max_lon_e7": int(20.0e7),
                    "max_lat_e7": int(49.5e7),
                    "center_zoom": z,
                    "center_lon_e7": int(19.5e7),
                    "center_lat_e7": int(49.25e7),
                },
                {},
            )
        self.assertEqual(self.p.plane(path), 997)
        self.assertIsNone(self.p.plane(os.path.join(folder, "none.pmtiles")))


if __name__ == "__main__":
    unittest.main()


class AdvancedSite(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.a = worker("terrain/advanced-site.py")

    def site(self, root, manifest=True, archive=True):
        os.makedirs(os.path.join(root, "tiles"))
        if manifest:
            with open(os.path.join(root, "tiles", "manifest.json"), "w") as f:
                json.dump({"regions": {"bratislavsky": {"pmtiles": "tiles/bratislavsky.pmtiles"}}}, f)
        if archive:
            head = bytearray(127)
            head[:7] = b"PMTiles"
            head[7] = 3
            head[100], head[101] = 5, 16
            with open(os.path.join(root, "tiles", "bratislavsky-terrain-advanced.pmtiles"), "wb") as f:
                f.write(head)

    def region(self, root):
        return json.load(open(os.path.join(root, "tiles", "manifest.json")))["regions"]["bratislavsky"]

    def test_the_manifest_names_the_advanced_file(self):
        # 590 the advanced model joins `_site` after the Pages deploy, so packaging needs its key
        with tempfile.TemporaryDirectory() as root:
            self.site(root)
            self.assertEqual(self.a.add(root, "bratislavsky"), 16)
            reg = self.region(root)
            self.assertEqual(reg["terrain_advanced"], "tiles/bratislavsky-terrain-advanced.pmtiles")
            self.assertEqual(reg["terrain_advanced_maxzoom"], 16)
            self.assertEqual(reg["pmtiles"], "tiles/bratislavsky.pmtiles")

    def test_a_regeneration_without_a_manifest_gets_one(self):
        # 590 regenerating the package alone has no `site.sh` manifest to add to
        with tempfile.TemporaryDirectory() as root:
            self.site(root, manifest=False)
            self.assertEqual(self.a.add(root, "bratislavsky"), 16)
            self.assertEqual(self.region(root)["terrain_advanced_maxzoom"], 16)

    def test_without_the_file_the_manifest_stays(self):
        # 590 a region without the advanced model must not point at a missing file
        with tempfile.TemporaryDirectory() as root:
            self.site(root, archive=False)
            self.assertIsNone(self.a.add(root, "bratislavsky"))
            self.assertNotIn("terrain_advanced", self.region(root))


# 600 bug: with GDAL_DISABLE_READDIR_ON_OPEN=EMPTY_DIR gdalwarp lost its ENVI header, exit 1 unsaid
class WarpWithoutListing(unittest.TestCase):
    @needs("numpy")
    def test_the_warp_never_gets_empty_dir(self):
        tiles = worker("terrain/tiles.py")
        with unittest.mock.patch.dict(os.environ, {"GDAL_DISABLE_READDIR_ON_OPEN": "EMPTY_DIR"}):
            self.assertEqual(tiles.warp_env()["GDAL_DISABLE_READDIR_ON_OPEN"], "TRUE")
        with unittest.mock.patch.dict(os.environ, {"GDAL_DISABLE_READDIR_ON_OPEN": "NO"}):
            self.assertEqual(tiles.warp_env()["GDAL_DISABLE_READDIR_ON_OPEN"], "NO")

    def test_the_build_exports_no_empty_dir(self):
        with open(os.path.join(os.path.dirname(__file__), "..", "terrain", "build.sh")) as f:
            exports = [line for line in f if line.strip().startswith("export")]
        self.assertFalse([line for line in exports if "EMPTY_DIR" in line])

    @needs("numpy")
    @needs_cmd("gdalwarp", "gdal_translate")
    def test_a_warp_to_envi_works_under_empty_dir(self):
        import numpy as np

        tiles = worker("terrain/tiles.py")
        with tempfile.TemporaryDirectory() as d:
            src = os.path.join(d, "src.raw")
            (np.arange(200 * 100, dtype="<f4").reshape(100, 200) % 500).tofile(src)
            with open(os.path.join(d, "src.hdr"), "w") as f:
                f.write(
                    "ENVI\nsamples = 200\nlines = 100\nbands = 1\nheader offset = 0\n"
                    "file type = ENVI Standard\ndata type = 4\ninterleave = bsq\nbyte order = 0\n"
                    "map info = {Geographic Lat/Lon, 1, 1, 17.0, 48.6, 0.01, 0.01, WGS-84}\n"
                )
            dem = os.path.join(d, "dem.tif")
            subprocess.run(["gdal_translate", "-q", "-of", "GTiff", src, dem], check=True)
            out = os.path.join(d, "edge.raw")
            minx, maxx = tiles.merc_x(17.2), tiles.merc_x(18.8)
            miny, maxy = tiles.merc_y(47.8), tiles.merc_y(48.4)
            with unittest.mock.patch.dict(os.environ, {"GDAL_DISABLE_READDIR_ON_OPEN": "EMPTY_DIR"}):
                tiles.warp_level(dem, out, minx, miny, maxx, maxy, 64, 32, "average")
            self.assertEqual(os.path.getsize(out), 64 * 32 * 4)


# 611 the advanced height model took 85–107 min a region on one of four cores
class TilesOnEveryCore(unittest.TestCase):
    @needs("numpy")
    def test_threaded_fill_matches_serial(self):
        import numpy as np

        height = worker("terrain/height.py")
        rng = np.random.default_rng(611)
        grid = (300 + 50 * rng.random((300, 400))).astype("<f4")
        missing = np.zeros(grid.shape, bool)
        missing[:, 350:] = True
        missing[250:, :] = True
        missing[rng.random(grid.shape) < 0.05] = True
        serial = height.fill_nodata(grid, missing)
        with ThreadPoolExecutor(4) as pool:
            threaded = height.fill_nodata(grid, missing, pool)
        np.testing.assert_array_equal(serial, threaded)
        self.assertFalse((threaded <= height.NODATA + 1).any())
        np.testing.assert_array_equal(threaded[~missing], grid[~missing])

    @needs("numpy")
    def test_the_warp_uses_every_core(self):
        tiles = worker("terrain/tiles.py")
        done = subprocess.CompletedProcess([], 0, "", "")
        with unittest.mock.patch.object(tiles.subprocess, "run", return_value=done) as run:
            tiles.warp_level("dem.tif", "/tmp/x.raw", 0, 0, 1, 1, 8, 8, "average")
        cmd = run.call_args.args[0]
        self.assertIn("-multi", cmd)
        self.assertEqual(cmd[cmd.index("-wo") + 1], "NUM_THREADS=ALL_CPUS")

    # 816 a model that names its geoid was lifted 42 m on the way to the map's projection
    @needs("numpy")
    def test_the_warp_never_shifts_heights(self):
        tiles = worker("terrain/tiles.py")
        done = subprocess.CompletedProcess([], 0, "", "")
        with unittest.mock.patch.object(tiles.subprocess, "run", return_value=done) as run:
            tiles.warp_level("dem.tif", "/tmp/x.raw", 0, 0, 1, 1, 8, 8, "average")
        self.assertIn("-novshift", run.call_args.args[0])

    @needs("numpy", "PIL")
    def test_a_tile_is_written_with_its_size(self):
        import numpy as np

        tiles = worker("terrain/tiles.py")
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "16", "3", "5.webp")
            heights = np.full((tiles.TILE, tiles.TILE), 412.5, "<f4")
            size = tiles.write_tile((path, heights, None), tiles.webp_rgb, None, 6)
            self.assertEqual(os.path.getsize(path), size)
