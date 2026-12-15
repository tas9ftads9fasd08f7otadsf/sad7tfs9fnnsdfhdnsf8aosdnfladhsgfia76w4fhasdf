import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from unittest import mock

from load import needs_cmd, worker

watch = worker("lib/watch.py")
cell = worker("lib/cell.py")
blocks = worker("lib/contour-blocks.py")


class Format(unittest.TestCase):
    def test_hms(self):
        self.assertEqual(watch.hms(0), "0:00:00")
        self.assertEqual(watch.hms(3725.9), "1:02:05")

    def test_gb(self):
        self.assertEqual(watch.gb(512), "512 MB")
        self.assertEqual(watch.gb(1536), "1.5 GB")

    def test_percent(self):
        self.assertEqual(watch.percent(b"0...10...20"), 20.0)
        self.assertEqual(watch.percent(b"0...10.."), 15.0)
        self.assertEqual(watch.percent(b"0...10...20...30...40...50...60...70...80...90...100"), 100.0)
        self.assertIsNone(watch.percent(b"..."))


class RunWatched(unittest.TestCase):
    def run_quiet(self, cmd, **kw):
        out = io.StringIO()
        with redirect_stdout(out):
            watch.run_watched(cmd, "t", every=1, **kw)
        return out.getvalue()

    def test_success(self):
        self.assertIn("✔ t: done", self.run_quiet(["true"]))

    def test_exit_code_passes_through(self):
        with self.assertRaises(subprocess.CalledProcessError) as err:
            self.run_quiet([sys.executable, "-c", "raise SystemExit(3)"])
        self.assertEqual(err.exception.returncode, 3)

    def test_time_cap_stops_it(self):
        with self.assertRaises(TimeoutError):
            self.run_quiet(["sleep", "30"], max_s=1)

    def test_progress_and_messages_relayed(self):
        script = (
            "import sys,time\n"
            "print('Warning 1: odd pixel', flush=True)\n"
            "for p in '0...10...20...30...40...50...60...70...80...90...100 - done.':\n"
            "    sys.stdout.write(p); sys.stdout.flush()\n"
            "print()\n"
        )
        out = self.run_quiet([sys.executable, "-c", script])
        self.assertIn("t: Warning 1: odd pixel", out)
        for ten in range(10, 100, 10):
            self.assertIn(f"… t: {ten} %", out)


class Cell(unittest.TestCase):
    def test_terrain_zoom(self):
        self.assertEqual(cell.terrain_zoom_for(20), 13)
        self.assertEqual(cell.terrain_zoom_for(5), 15)

    def test_terrain_zoom_clamped(self):
        self.assertEqual(cell.terrain_zoom_for(10_000), 8)
        self.assertEqual(cell.terrain_zoom_for(10_000, lo=5), 5)
        self.assertEqual(cell.terrain_zoom_for(0.01), 16)
        self.assertEqual(cell.terrain_zoom_for(0.01, hi=14), 14)


class CellMetres(unittest.TestCase):
    def measure(self, wkt, step=0.000013739492018):
        info = {"geoTransform": [19.9, step, 0, 49.25, 0, -step], "coordinateSystem": {"wkt": wkt}}
        done = subprocess.CompletedProcess([], 0, stdout=json.dumps(info))
        with mock.patch.object(cell.subprocess, "run", return_value=done):
            return cell.dem_cell_metres("dem.tif", 49.17)

    def test_geographic_in_metres(self):
        dx, dy = self.measure('GEOGCRS["WGS 84",DATUM["World Geodetic System 1984"]]')
        self.assertAlmostEqual(dx, 1.0, delta=0.05)
        self.assertAlmostEqual(dy, 1.52, delta=0.05)

    def test_compound_with_egm2008_in_metres(self):
        dx, _ = self.measure(
            'COMPOUNDCRS["WGS 84 + EGM2008 height",\n'
            '    GEOGCRS["WGS 84",DATUM["World Geodetic System 1984"]],\n'
            '    VERTCRS["EGM2008 height"]]'
        )
        self.assertAlmostEqual(dx, 1.0, delta=0.05)
        self.assertEqual(cell.resampling(cell.tile_m_per_px(16, 49.17), dx), "cubicspline")

    def test_wkt1_compound_in_metres(self):
        dx, _ = self.measure('COMPD_CS["WGS 84 + EGM2008 height",GEOGCS["WGS 84"],VERT_CS["EGM2008"]]')
        self.assertAlmostEqual(dx, 1.0, delta=0.05)

    def test_projected_kept(self):
        dx, dy = self.measure('PROJCRS["ETRS89 / LAEA Europe"]', step=5.0)
        self.assertEqual((dx, dy), (5.0, 5.0))


class ContourBlocks(unittest.TestCase):
    def test_plan_covers_exactly(self):
        for w, h, b in ((1000, 700, 256), (512, 512, 256), (10, 10, 256)):
            with self.subTest(size=(w, h, b)):
                covered = set()
                for x0, y0 in blocks.plan(w, h, b):
                    for x in range(x0, min(x0 + b, w)):
                        for y in range(y0, min(y0 + b, h)):
                            self.assertNotIn((x, y), covered)
                            covered.add((x, y))
                self.assertEqual(len(covered), w * h)

    def seq(self, coords):
        f = tempfile.NamedTemporaryFile("w", suffix=".geojsonl", delete=False)
        self.addCleanup(os.remove, f.name)
        f.write(json.dumps({"type": "Feature", "geometry": {"type": "Polygon", "coordinates": [coords]}}) + "\n")
        f.close()
        return f.name

    def test_check_metric_catches_degrees(self):
        with self.assertRaises(RuntimeError):
            blocks.check_metric(self.seq([[19.1, 49.1], [19.2, 49.1], [19.2, 49.2], [19.1, 49.1]]))
        self.assertTrue(
            blocks.check_metric(self.seq([[400000, 5400000], [400100, 5400000], [400100, 5400100], [400000, 5400000]]))
        )
        self.assertTrue(blocks.check_metric("/nonexistent.geojsonl"))

    def test_touches(self):
        geom = {"type": "Polygon", "coordinates": [[[5, 5], [10, 5], [10, 10], [5, 5]]]}
        self.assertTrue(blocks._touches(geom, 0, 0, 10, 20, 0.5))
        self.assertFalse(blocks._touches(geom, 0, 0, 20, 20, 0.5))

    def test_area_with_hole(self):
        geom = {
            "type": "Polygon",
            "coordinates": [[[0, 0], [10, 0], [10, 10], [0, 10], [0, 0]], [[2, 2], [4, 2], [4, 4], [2, 4], [2, 2]]],
        }
        self.assertEqual(blocks._area(geom), 96)


# metric corner of the synthetic slope raster, 2 m cells
OX, OY, RES = 4500000.0, 2600000.0, 2.0


@needs_cmd("gdal_translate", "gdalbuildvrt", "gdal_contour")
class ContourBlocksTraced(unittest.TestCase):
    """699: blocks traced several at a time, as Tirol needs to end within GitHub's 6 h."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp)
        w, h = 120, 80
        rows = [[0] * w for _ in range(h)]
        # steep squares lying across block edges, so blocks share areas
        for x0, y0, size in ((20, 20, 30), (70, 10, 40), (5, 60, 15)):
            for y in range(y0, min(h, y0 + size)):
                for x in range(x0, min(w, x0 + size)):
                    rows[y][x] = 6000
        asc = os.path.join(self.tmp, "slope.asc")
        with open(asc, "w") as f:
            f.write(f"ncols {w}\nnrows {h}\nxllcorner {OX}\nyllcorner {OY - h * RES}\ncellsize {RES}\n")
            f.write("NODATA_value -9999\n")
            f.writelines(" ".join(map(str, r)) + "\n" for r in rows)
        tif = os.path.join(self.tmp, "slope.tif")
        subprocess.run(["gdal_translate", "-q", "-ot", "Int16", asc, tif], check=True)
        self.vrt = os.path.join(self.tmp, "slope.vrt")
        subprocess.run(["gdalbuildvrt", "-q", self.vrt, tif], check=True)

    def trace(self, name, **kw):
        out = os.path.join(self.tmp, name)
        with redirect_stdout(io.StringIO()):
            blocks.by_blocks(
                self.vrt, out, ["5000.0", "9001.0"], ["-amin", "smin", "-amax", "smax"], 32, (OX, OY, RES), **kw
            )
        return out

    def contents(self, out):
        got = {}
        for n in sorted(os.listdir(out)):
            with open(os.path.join(out, n)) as f:
                got[n] = f.read()
        return got

    def test_parallel_blocks_match_one_at_a_time(self):
        # 699 the same files, seams marked alike, whatever order blocks finish in
        one = self.contents(self.trace("one", jobs=1))
        four = self.contents(self.trace("four", jobs=4))
        self.assertEqual(len(one), 12, "4 × 3 blocks of 32 px, no window or part left over")
        self.assertEqual(one, four)
        self.assertIn('"seam":1', "".join(four.values()))

    def test_a_budget_keeps_the_finished_blocks(self):
        # 699 blocks cut short by the budget are redone by the next run, no part is left
        out = os.path.join(self.tmp, "cut")
        with redirect_stdout(io.StringIO()), self.assertRaises(TimeoutError):
            blocks.by_blocks(
                self.vrt,
                out,
                ["5000.0", "9001.0"],
                ["-amin", "smin", "-amax", "smax"],
                32,
                (OX, OY, RES),
                budget_s=1e-9,
                jobs=2,
            )
        left = os.listdir(out)
        self.assertTrue(0 < len(left) < 12, left)
        self.assertTrue(all(n.endswith(".geojsonl") for n in left), left)
        self.assertEqual(self.contents(self.trace("cut", jobs=2)), self.contents(self.trace("whole", jobs=1)))

    def test_a_failing_block_stops_the_run(self):
        # 699 a gdal_contour failure in a worker is raised, with its stderr printed
        out = io.StringIO()
        with redirect_stdout(out), self.assertRaises(subprocess.CalledProcessError):
            blocks.by_blocks(self.vrt, os.path.join(self.tmp, "bad"), ["5000.0"], ["-amin"], 32, (OX, OY, RES), jobs=3)
        self.assertIn("gdal_contour:", out.getvalue())


@needs_cmd("ogr2ogr")
class SeamStitching(unittest.TestCase):
    def test_a_degenerate_ring_does_not_spoil_the_union(self):
        # 699 Kärnten's seams: RTTOPO gave up on a too-short ring, every area stayed cut
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp)

        def square(x, y, d=100):
            return [
                [OX + x, OY + y],
                [OX + x + d, OY + y],
                [OX + x + d, OY + y + d],
                [OX + x, OY + y + d],
                [OX + x, OY + y],
            ]

        stub = [[OX + 20, OY + 20], [OX + 40, OY + 20], [OX + 20, OY + 20]]
        apart = [[OX + 300, OY + 20], [OX + 320, OY + 20], [OX + 300, OY + 20]]
        shapes = [[square(0, 0)], [square(100, 0), stub], [apart]]
        seq = os.path.join(tmp, "blocks.geojsonl")
        with open(seq, "w") as f:
            for rings in shapes:
                props = {"smin": 5000, "smax": 9001, "seam": 1}
                f.write(
                    json.dumps(
                        {"type": "Feature", "properties": props, "geometry": {"type": "Polygon", "coordinates": rings}}
                    )
                    + "\n"
                )
        with redirect_stdout(io.StringIO()) as out:
            got = blocks.stitch_seams(seq, tmp)
        self.assertNotIn("::warning::", out.getvalue())
        with open(got) as f:
            geoms = [json.loads(line)["geometry"] for line in f if line.strip()]
        self.assertEqual([g["type"] for g in geoms], ["Polygon"], "one area, no stray line")
        self.assertEqual(blocks._area(geoms[0]), 20000)


if __name__ == "__main__":
    unittest.main()
