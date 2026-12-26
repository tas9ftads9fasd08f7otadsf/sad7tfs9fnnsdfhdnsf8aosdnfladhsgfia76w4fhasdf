import json
import os
import subprocess
import sys
import tempfile
import unittest
import unittest.mock

from geo import hill, write_dem
from load import needs_cmd, worker

BBOX = (19.95, 49.15, 20.05, 49.25)


class SlopeWarp(unittest.TestCase):
    # 816 a geoid's own lean went into the slope of a model that names it
    def test_the_warp_never_shifts_heights(self):
        slope = worker("contours-rocks/slope-chunks.py")
        failed = subprocess.CompletedProcess([], 1, "", "stop here")
        with (
            tempfile.TemporaryDirectory() as tmp,
            unittest.mock.patch.object(slope.subprocess, "run", return_value=failed) as run,
        ):
            with self.assertRaises(RuntimeError):
                slope.slope_chunk("dem.vrt", (0, 0, 0, 0, 10, 10), 5.0, os.path.join(tmp, "out.tif"), tmp)
        cmd = run.call_args_list[0].args[0]
        self.assertEqual(cmd[0], "gdalwarp")
        self.assertIn("-novshift", cmd)


@needs_cmd("gdaltransform", "gdalwarp", "gdaldem", "gdal_translate")
class RockPlan(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.plan = worker("contours-rocks/rock-plan.py")
        cls.slope = worker("contours-rocks/slope-chunks.py")

    def test_chunks_cover_the_extent(self):
        res = 5.0
        x0, y0, x1, y1 = self.plan.to_metric(BBOX)
        keep, total, cells, (nx, ny, sx, sy, wm, hm) = self.plan.chunk_plan(x0, y0, x1, y1, res, 4e6, BBOX)
        self.assertEqual(total, nx * ny)
        self.assertGreater(total, 1)
        area = 0.0
        for i, a in enumerate(keep):
            area += (a[4] - a[2]) * (a[5] - a[3])
            for b in keep[i + 1 :]:
                overlap = min(a[4], b[4]) - max(a[2], b[2]) > 0 and min(a[5], b[5]) - max(a[3], b[3]) > 0
                self.assertFalse(overlap, (a, b))
        self.assertAlmostEqual(cells, area / res / res)
        self.assertLessEqual(area, wm * hm + 1e-6)
        self.assertGreater(area, (x1 - x0) * (y1 - y0) * 0.5)

    def test_chunk_grid_is_absolute(self):
        res, px = 5.0, 512
        side = res * px
        chunks = self.slope.chunk_grid(BBOX, res, px)
        self.assertTrue(chunks)
        names = {self.slope.chunk_name(ix, iy, res) for ix, iy, *_ in chunks}
        self.assertEqual(len(names), len(chunks))
        for ix, iy, x0, y0, x1, y1 in chunks:
            self.assertEqual((x0, y0, x1 - x0, y1 - y0), (ix * side, iy * side, side, side))
        self.assertEqual(self.slope.chunk_name(-3, 2, 1.5), "slope-r1.5-W0003N0002.tif")

    def test_vec_res(self):
        self.assertEqual(self.plan.pick_vec_res(1.0), 2.0)
        self.assertEqual(self.plan.pick_vec_res(5.0), 5.0)
        self.assertEqual(self.plan.pick_vec_res(30.0), 30.0)

    def test_failed_chunk_is_not_done(self):
        chunk = self.slope.chunk_grid(BBOX, 5.0, 256)[0]
        with tempfile.TemporaryDirectory() as tmp:
            out = os.path.join(tmp, "slope.tif")
            with self.assertRaises(RuntimeError):
                self.slope.slope_chunk(os.path.join(tmp, "missing.tif"), chunk, 5.0, out, tmp)
            self.assertEqual(sorted(os.listdir(tmp)), [])
            store = self.slope.Store(tmp, "dem-slope", use_store=False)
            self.assertIsNone(store.local("slope.tif"))

    def test_chunk_from_a_hill(self):
        with tempfile.TemporaryDirectory() as tmp:
            dem = write_dem(os.path.join(tmp, "dem.tif"), hill(100), BBOX)
            chunks = self.slope.chunk_grid(BBOX, 10.0, 256)
            x0, y0, x1, y1 = self.plan.to_metric(BBOX)
            middle = min(
                chunks, key=lambda c: abs((c[2] + c[4]) / 2 - (x0 + x1) / 2) + abs((c[3] + c[5]) / 2 - (y0 + y1) / 2)
            )
            out = os.path.join(tmp, "chunk.tif")
            self.slope.slope_chunk(dem, middle, 10.0, out, tmp)
            self.assertFalse(os.path.exists(out + ".part"))
            info = json.loads(self.plan.run(["gdalinfo", "-json", "-stats", out]).stdout)
        band = info["bands"][0]
        self.assertEqual((info["size"], band["type"]), ([256, 256], "Int16"))
        # hundredths of a degree: a 300 m hill over ~5 km has a few degrees of slope
        self.assertGreater(band["maximum"], 100)
        self.assertLess(band["maximum"], 90 * self.slope.SCALE)


@needs_cmd("gdaltransform", "gdal_translate", "gdalbuildvrt", "gdal_contour", "ogr2ogr", "ogrinfo")
class RockAreas(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.plan = worker("contours-rocks/rock-plan.py")

    def test_slope_levels_are_closed(self):
        # 696 GDAL 3.12 traced nothing from one level, so the last level is above any slope
        cases = [
            ((50, 65, 1), ["5000.0", "9001.0"]),
            ((50, 65, 0), ["5000.0", "6500.0", "9001.0"]),
            ((0, 90, 0), ["0.0", "9000.0", "9001.0"]),
            ((89.99, 90, 1), ["8999.0", "9001.0"]),
        ]
        for (slope, cliff, solid), want in cases:
            with self.subTest(slope=slope, cliff=cliff, solid=solid):
                levels = self.plan.slope_levels(slope, cliff, solid)
                self.assertEqual([round(float(v), 6) for v in levels], [float(v) for v in want])
                self.assertGreater(float(levels[-1]), 90 * self.plan.SCALE)

    def slope_mosaic(self, tmp, steep):
        """An Int16 slope mosaic in metres with a 60° square when `steep`, else 10° all over."""
        x0, y0, x1, y1 = self.plan.to_metric(BBOX)
        res, n = 10.0, 300
        ox, oy = round((x0 + x1) / 2) - n * res / 2, round((y0 + y1) / 2) - n * res / 2
        asc = os.path.join(tmp, "slope.asc")
        with open(asc, "w") as f:
            f.write(f"ncols {n}\nnrows {n}\nxllcorner {ox}\nyllcorner {oy}\ncellsize {res}\nNODATA_value -9999\n")
            for r in range(n):
                row = []
                for c in range(n):
                    v = 6000 if steep and 100 <= r < 200 and 100 <= c < 200 else 1000
                    row.append(str(-9999 if c < 5 else v))
                f.write(" ".join(row) + "\n")
        tif = os.path.join(tmp, "slope.tif")
        self.plan.run(["gdal_translate", "-q", "-ot", "Int16", "-a_srs", self.plan.METRIC, asc, tif])
        vrt = os.path.join(tmp, "slope.vrt")
        self.plan.run(["gdalbuildvrt", "-q", vrt, tif])
        # the bbox of the raster itself, so the clip keeps all of it
        out = self.plan.run(
            ["gdaltransform", "-s_srs", self.plan.METRIC, "-t_srs", "EPSG:4326"],
            input=f"{ox} {oy}\n{ox + n * res} {oy + n * res}\n",
        ).stdout.split()
        return vrt, f"{out[0]},{out[1]},{out[3]},{out[4]}"

    def rock_areas(self, tmp, steep):
        vrt, bbox = self.slope_mosaic(tmp, steep)
        out = os.path.join(tmp, "rock.gpkg")
        script = os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "contours-rocks", "rock-areas.py"
        )
        r = subprocess.run(
            [
                sys.executable,
                script,
                "--slope-vrt",
                vrt,
                "--bbox",
                bbox,
                "--res",
                "10",
                "--out",
                out,
                "--block-px",
                "128",
                "--smooth",
                "0",
            ],
            capture_output=True,
            text=True,
        )
        return r, out

    def test_steep_square_becomes_a_rock(self):
        # 696 Tirol got `432 blocks → 0 shapes` under GDAL 3.12 and no rocks
        with tempfile.TemporaryDirectory() as tmp:
            r, out = self.rock_areas(tmp, steep=True)
            self.assertEqual(r.returncode, 0, r.stdout[-3000:] + r.stderr[-3000:])
            info = self.plan.run(["ogrinfo", "-so", "-al", out]).stdout
        self.assertRegex(info, r"Feature Count: [1-9]")

    def test_flat_region_ends_without_a_traceback(self):
        # 696 no shape at all crashed ogr2ogr on an empty file instead of saying so
        with tempfile.TemporaryDirectory() as tmp:
            r, out = self.rock_areas(tmp, steep=False)
            self.assertFalse(os.path.exists(out))
        self.assertEqual(r.returncode, 1, r.stdout[-3000:] + r.stderr[-3000:])
        self.assertIn("Not a single area over", r.stdout)
        self.assertNotIn("Traceback", r.stderr)


if __name__ == "__main__":
    unittest.main()
