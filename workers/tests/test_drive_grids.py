import io
import json
import os
import tempfile
import unittest
import urllib.parse
import zipfile
from unittest import mock

from load import worker

grid50 = worker("drive/grid50.py", name="drive_grid50")
czech = worker("drive/czech.py", name="drive_czech")
poland = worker("drive/poland.py", name="drive_poland")
raw = worker("drive/raw.py", name="drive_raw")


def unlimited(creds, now=None):
    # 720 a signed-in account with nothing uploaded today and no storage limit
    return raw.accounts.Account(creds, "owner@example.com", 0, None)


def identity(points, src, dst):
    return list(points)


class Grid(unittest.TestCase):
    def test_name_round_trip(self):
        # 691 a cell's name carries its south-west corner, as BEV names Austria's tiles
        name = grid50.cell_name("CZ_DMR5G", 2950000, 4600000)
        self.assertEqual(name, "CZ_DMR5G_CRS3035RES50000mN2950000E4600000.tif")
        self.assertEqual(grid50.parse(name), ("CZ_DMR5G", 2950000, 4600000))
        self.assertEqual(grid50.parse("ALS_DTM_CRS3035RES50000mN2600000E4300000.tif")[0], "ALS_DTM")

    def test_bad_name(self):
        # 691 a name off the grid is an error, not a cell at zero
        for bad in ("N49E019.tif", "CZ_DMR5G_CRS3035RES50000mN2950000.tif", ""):
            with self.assertRaises(SystemExit):
                grid50.parse(bad)

    def test_expand(self):
        # 691 rows of east ranges become every cell, south to north, west to east
        got = grid50.expand({3000000: [(4500000, 4600000)], 2950000: [(4550000, 4550000)]})
        self.assertEqual(got, [(2950000, 4550000), (3000000, 4500000), (3000000, 4550000), (3000000, 4600000)])
        self.assertEqual(grid50.expand({}), [])

    def test_envelope(self):
        # 691 a cell's extent elsewhere is the box around its sampled edges, grown by a buffer
        self.assertEqual(grid50.envelope(100, 200, 3035, transform=identity), (200, 100, 50200, 50100))
        self.assertEqual(grid50.envelope(100, 200, 3035, buffer=10, transform=identity), (190, 90, 50210, 50110))

    def test_a_cell_in_another_projection(self):
        # 785 a cell outside europe names its crs, west of the false origin its easting is negative
        name = grid50.cell_name("CA_HRDEM", 450000, -1500000, 3979)
        self.assertEqual(name, "CA_HRDEM_CRS3979RES50000mN450000E-1500000.tif")
        self.assertEqual((grid50.parse(name), grid50.crs_of(name)), (("CA_HRDEM", 450000, -1500000), 3979))
        self.assertEqual(grid50.crs_of(grid50.cell_name("CZ_DMR5G", 2950000, 4600000)), 3035)
        with self.assertRaises(SystemExit):
            grid50.crs_of("N49E019.tif")

    def test_envelope_from_another_grid(self):
        # 785 the cell's edges are read in the grid's own crs, not always in EPSG:3035
        seen = []

        def spy(points, src, dst):
            seen.append((src, dst))
            return points

        grid50.envelope(0, 0, 4326, transform=spy, grid=3979)
        grid50.envelope(0, 0, 25832, transform=spy)
        self.assertEqual(seen, [(3979, 4326), (3035, 25832)])

    def test_intersects(self):
        # 691 boxes overlap only with area; touching edges don't count
        self.assertTrue(grid50.intersects((0, 0, 2, 2), (1, 1, 3, 3)))
        self.assertFalse(grid50.intersects((0, 0, 2, 2), (2, 0, 4, 2)))
        self.assertFalse(grid50.intersects((0, 0, 2, 2), (5, 5, 6, 6)))


class CzechGrid(unittest.TestCase):
    def test_cells(self):
        # 691 the 49 cells DMR 5G's sheets touch, each once
        names = czech.cell_names()
        self.assertEqual(len(names), 49)
        self.assertEqual(len(set(names)), 49)
        self.assertTrue(all(grid50.parse(n)[0] == "CZ_DMR5G" for n in names))

    def test_sheet_box(self):
        # 691 a sheet's name is its 2 km square in EPSG:3045
        self.assertEqual(czech.sheet_box("566_5482"), (566000, 5482000, 568000, 5484000))

    def test_blocks_cover_on_the_grid(self):
        # 691 blocks start on the grid's lines and cover the whole box
        got = czech.blocks((1001, 3, 15000, 9000), side=10000, step=2)
        self.assertEqual(got[0][:2], (1000, 2))
        self.assertEqual(len(got), 2)
        self.assertGreaterEqual(max(b[2] for b in got), 15000)
        self.assertGreaterEqual(max(b[3] for b in got), 9000)

    def test_pipeline(self):
        # 691 the block's sheets merged, cropped with an overlap, triangulated and rasterised on the block
        stages = czech.pipeline(["a.laz", "b.laz"], (1000, 2000, 1100, 2100), "out.tif", res=2, overlap=50)
        kinds = [s["type"] for s in stages]
        self.assertEqual(
            kinds,
            [
                "readers.las",
                "readers.las",
                "filters.merge",
                "filters.crop",
                "filters.delaunay",
                "filters.faceraster",
                "writers.raster",
            ],
        )
        self.assertEqual(stages[2]["inputs"], ["r0", "r1"])
        self.assertEqual(stages[0]["override_srs"], "EPSG:3045")
        self.assertEqual(stages[3]["bounds"], "([950,1150],[1950,2150])")
        face = stages[5]
        self.assertEqual((face["origin_x"], face["origin_y"], face["width"], face["height"]), (1000, 2000, 50, 50))
        self.assertEqual((stages[6]["filename"], stages[6]["nodata"]), ("out.tif", -9999))

    def build(self, sheets, fail_blocks=(), silent_blocks=()):
        calls = {"fetched": [], "pdal": [], "warp": None, "log": []}

        class Net:
            @staticmethod
            def remote_size(url):
                return 1

            @staticmethod
            def fetch(url, path, size):
                calls["fetched"].append(os.path.basename(path))
                with zipfile.ZipFile(path, "w") as z:
                    z.writestr(os.path.basename(path)[:-4] + ".laz", b"LASF")

            @staticmethod
            def run(cmd):
                if "--metadata" in cmd:
                    # 819 a failed block's points are counted: these border blocks hold two
                    with open(cmd[-1], "w") as f:
                        json.dump({"stages": {"filters.stats": {"statistic": [{"count": 2}]}}}, f)
                    return
                calls["pdal"].append(cmd[2])
                if any(f"block-{i}.json" in cmd[2] for i in fail_blocks):
                    raise RuntimeError("pdal failed: Not enough points to triangulate")
                if any(f"block-{i}.json" in cmd[2] for i in silent_blocks):
                    return
                with open(cmd[2].replace(".json", ".tif"), "wb"):
                    pass

            @staticmethod
            def warp_cell(parts, dest, n, e, res, epsg):
                calls["warp"] = (len(parts), n, e, res, epsg)
                with open(dest, "wb"):
                    pass

            @staticmethod
            def log(msg):
                calls["log"].append(msg)

        name = czech.cell_names()[0]
        with (
            tempfile.TemporaryDirectory() as work,
            mock.patch.object(czech.grid50, "envelope", return_value=(0, 0, 20000, 10000)),
            mock.patch.object(czech, "read_feed", return_value=""),
            mock.patch.object(czech, "sheets_in", return_value=sheets),
        ):
            dest = czech.build_cell(name, work, Net)
            left = sorted(os.listdir(os.path.join(work, "laz")))
            self.assertTrue(os.path.exists(dest))
        return calls, left

    def test_build(self):
        # 691 only the cell's sheets are fetched, every block with points is gridded, then warped at 2 m
        calls, left = self.build(["0_0", "12_4", "99_99"])
        self.assertEqual(sorted(calls["fetched"]), ["0_0.zip", "12_4.zip"])
        self.assertEqual(len(calls["pdal"]), 2)
        self.assertEqual(calls["warp"][0], 2)
        self.assertEqual(calls["warp"][3:], (2, 3045))
        self.assertEqual(left, [])

    def test_block_failing_is_left_empty(self):
        # 691 a border block too thin to triangulate warns and leaves a hole, the cell still builds
        calls, _ = self.build(["0_0", "12_4"], fail_blocks=(0,))
        self.assertEqual(calls["warp"][0], 1)
        self.assertTrue(any("::warning::" in m for m in calls["log"]))

    def test_block_without_points_is_left_out(self):
        # 695 run 49481794071 failed: PDAL wrote no raster for a pointless block and gdalwarp missed block-23.tif
        calls, _ = self.build(["0_0", "12_4"], silent_blocks=(1,))
        self.assertEqual(calls["warp"][0], 1)
        self.assertTrue(any("no point" in m for m in calls["log"]))

    def test_every_block_failing(self):
        # 691 a cell with no block gridded stops the run
        with self.assertRaises(SystemExit):
            self.build(["0_0"], fail_blocks=(0, 1))

    def test_no_sheets(self):
        # 691 a listed cell without one sheet stops the run instead of uploading nothing
        with self.assertRaises(SystemExit):
            self.build(["99_99"])


class PolandGrid(unittest.TestCase):
    def test_cells(self):
        # 691 the 161 cells holding LiDAR 1 m sheets, each once
        names = poland.cell_names()
        self.assertEqual(len(names), 161)
        self.assertEqual(len(set(names)), 161)

    def test_cell_filter(self):
        # 691 the cell's query keeps the LiDAR 1 m filter and adds its box, northing first as EPSG:2180 is
        where = poland.cell_filter((100, 200, 300, 400))
        self.assertIn("Skaning laserowy", where)
        self.assertIn("1.00 m", where)
        self.assertIn("<gml:lowerCorner>200 100</gml:lowerCorner>", where)
        self.assertIn("<gml:upperCorner>400 300</gml:upperCorner>", where)
        self.assertEqual(where.count("<fes:And>"), 1)

    def test_page_url_takes_the_filter(self):
        # 691 a page asks with the filter given
        query = urllib.parse.parse_qs(urllib.parse.urlsplit(poland.page_url("gugik:SkorowidzNMT2024", 0, "<x/>")).query)
        self.assertEqual(query["FILTER"], ["<x/>"])

    def test_epsg(self):
        # 691 each sheet system has its own EPSG code; an unknown one is an error
        self.assertEqual(poland.epsg_of("PL-1992"), 2180)
        self.assertEqual(poland.epsg_of("PL-2000:S7"), 2178)
        with self.assertRaises(SystemExit):
            poland.epsg_of("PL-1965")

    def test_inner(self):
        # 691 a zipped grid is opened inside its zip, a plain one as it is
        self.assertEqual(poland.inner("/x/a.asc"), "/x/a.asc")
        with tempfile.TemporaryDirectory() as d:
            z = os.path.join(d, "s.xyz.zip")
            with zipfile.ZipFile(z, "w") as f:
                f.writestr("readme.txt.md", b"")
                f.writestr("s.xyz", b"")
            self.assertEqual(poland.inner(z), f"/vsizip/{z}/s.xyz")

    def test_build_newest_on_top(self):
        # 691 sheets are warped oldest first, each with its own CRS, so the newest wins an overlap
        rows = [
            {"sheet": "a", "system": "PL-2000:S6", "date": "2024-01-01", "url": "https://o.test/2_a.asc"},
            {"sheet": "b", "system": "PL-1992", "date": "2012-01-01", "url": "https://o.test/1_b.asc"},
        ]
        seen = {"translate": [], "warp": None}

        class Net:
            remote_size = staticmethod(lambda url: 1)

            @staticmethod
            def fetch(url, path, size):
                open(path, "wb").close()

            @staticmethod
            def run(cmd):
                seen["translate"].append(cmd[cmd.index("-a_srs") + 1])
                open(cmd[-1], "wb").close()

            @staticmethod
            def warp_cell(parts, dest, n, e, res, epsg):
                seen["warp"] = ([os.path.basename(p) for p in parts], res, epsg)
                open(dest, "wb").close()

            log = staticmethod(lambda msg: None)

        with (
            tempfile.TemporaryDirectory() as work,
            mock.patch.object(poland.grid50, "envelope", return_value=(0, 0, 1, 1)),
            mock.patch.object(poland, "cell_sheets", return_value=rows),
        ):
            poland.build_cell(poland.cell_names()[0], work, Net)
        # 706 each sheet reaches the warp as a GeoTIFF
        self.assertEqual(seen["warp"], (["1_b.asc.tif", "2_a.asc.tif"], 1, None))
        self.assertEqual(sorted(seen["translate"]), ["EPSG:2177", "EPSG:2180"])

    def xyz(self, text, name="s.xyz", zipped=False):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        path = os.path.join(d.name, name + (".zip" if zipped else ""))
        if zipped:
            with zipfile.ZipFile(path, "w") as z:
                z.writestr(name, text)
        else:
            with open(path, "w") as f:
                f.write(text)
        with open(poland.xyz_grid(path, path + ".asc")) as f:
            return f.read()

    def test_xyz_grid_partial_sheet(self):
        # 702 GUGiK's partial sheet: points by column, Y rising mid-column, a hole; GDAL refused it
        text = "10.5 21.5 3.1\n11.5 22.5 3.2\n11.5 21.5 3.3\n11.5 20.5 3.4\n12.5 22.5 3.5\n12.5 20.5 3.6\n"
        self.assertEqual(
            self.xyz(text),
            "ncols 3\nnrows 3\nxllcorner 10.0\nyllcorner 20.0\ncellsize 1\nNODATA_value -9999\n"
            "-9999 3.2 3.5\n3.1 3.3 -9999\n-9999 3.4 3.6\n",
        )

    def test_xyz_grid_cases(self):
        # 702 one point, blank lines, a zipped sheet, a repeated point (the last wins)
        head = "ncols 1\nnrows 1\nxllcorner 0.0\nyllcorner 0.0\ncellsize 1\nNODATA_value -9999\n"
        for name, text, zipped, body in [
            ("one point", "0.5 0.5 7\n", False, "7\n"),
            ("blank lines", "\n0.5 0.5 7\n\n", False, "7\n"),
            ("zipped", "0.5 0.5 7\n", True, "7\n"),
            ("repeated", "0.5 0.5 7\n0.5 0.5 8\n", False, "8\n"),
            ("no newline", "0.5 0.5 -1.25", False, "-1.25\n"),
        ]:
            with self.subTest(name):
                self.assertEqual(self.xyz(text, zipped=zipped), head + body)

    def test_xyz_grid_refuses(self):
        # 702 an empty sheet, a broken line and a point off the 1 m grid stop the run
        for name, text in [
            ("empty", ""),
            ("blank only", "\n\n"),
            ("two columns", "1.5 2.5\n"),
            ("not a number", "1.5 2.5 x\n"),
            ("off the grid", "0.5 0.5 1\n1.0 0.5 1\n"),
        ]:
            with self.subTest(name), self.assertRaises(SystemExit):
                self.xyz(text)

    def build_one(self, url, fails):
        """build_cell on one sheet whose first translation `fails` decides; the inputs translated."""
        seen = []

        class Net:
            remote_size = staticmethod(lambda url: 1)

            @staticmethod
            def fetch(url, path, size):
                with zipfile.ZipFile(path, "w") as z:
                    z.writestr("s.xyz", "0.5 1.5 1\n0.5 0.5 2\n")

            @staticmethod
            def run(cmd):
                seen.append(os.path.basename(cmd[-2]))
                if fails and len(seen) == 1:
                    raise RuntimeError("gdal_translate failed (1): Ungridded dataset")
                open(cmd[-1], "wb").close()

            warp_cell = staticmethod(lambda parts, dest, n, e, res, epsg: open(dest, "wb").close())
            log = staticmethod(lambda msg: None)

        rows = [{"sheet": "a", "system": "PL-2000:S6", "date": "2019-01-01", "url": url}]
        with (
            tempfile.TemporaryDirectory() as work,
            mock.patch.object(poland.grid50, "envelope", return_value=(0, 0, 1, 1)),
            mock.patch.object(poland, "cell_sheets", return_value=rows),
        ):
            poland.build_cell(poland.cell_names()[0], work, Net)
        return seen

    def test_build_regrids_a_refused_xyz(self):
        # 702 an XYZ sheet GDAL refuses is gridded here and translated again; one it reads is not
        self.assertEqual(self.build_one("https://o.test/1_a.xyz.zip", True), ["s.xyz", "1_a.xyz.zip.asc"])
        self.assertEqual(self.build_one("https://o.test/1_a.xyz.zip", False), ["s.xyz"])

    def test_build_keeps_only_tiffs(self):
        # 706 a sheet's text and its regridded copy go once its compressed GeoTIFF is written
        left, cmds = [], []

        class Net:
            remote_size = staticmethod(lambda url: 1)

            @staticmethod
            def fetch(url, path, size):
                with zipfile.ZipFile(path, "w") as z:
                    z.writestr("s.xyz", "0.5 0.5 1\n")

            @staticmethod
            def run(cmd):
                cmds.append(cmd)
                if len(cmds) == 1:
                    raise RuntimeError("gdal_translate failed (1): Ungridded dataset")
                open(cmd[-1], "wb").close()

            @staticmethod
            def warp_cell(parts, dest, n, e, res, epsg):
                left.extend(sorted(os.listdir(os.path.dirname(parts[0]))))
                open(dest, "wb").close()

            log = staticmethod(lambda msg: None)

        rows = [{"sheet": "a", "system": "PL-1992", "date": "2019-01-01", "url": "https://o.test/1_a.xyz.zip"}]
        with (
            tempfile.TemporaryDirectory() as work,
            mock.patch.object(poland.grid50, "envelope", return_value=(0, 0, 1, 1)),
            mock.patch.object(poland, "cell_sheets", return_value=rows),
        ):
            poland.build_cell(poland.cell_names()[0], work, Net)
        self.assertEqual(left, ["1_a.xyz.zip.tif"])
        for cmd in cmds:
            self.assertNotIn("VRT", cmd)
            self.assertIn("COMPRESS=DEFLATE", cmd)

    def test_build_other_failure_stops(self):
        # 702 a refused ASCII grid is no XYZ to regrid, so its failure stops the run
        with mock.patch.object(poland, "inner", return_value="/x/a.asc"), self.assertRaises(RuntimeError):
            self.build_one("https://o.test/1_a.asc", True)

    def test_build_no_sheets(self):
        # 691 a listed cell the index finds empty stops the run
        with (
            mock.patch.object(poland.grid50, "envelope", return_value=(0, 0, 1, 1)),
            mock.patch.object(poland, "cell_sheets", return_value=[]),
            self.assertRaises(SystemExit),
        ):
            poland.build_cell(poland.cell_names()[0], "w", object())

    def test_cell_sheets_pages_and_keeps_newest(self):
        # 691 every layer is paged with the cell's filter and each sheet keeps its newest version
        def member(sheet, date, url):
            return (
                f"<wfs:member><gugik:godlo>{sheet}</gugik:godlo><gugik:uklad_xy>PL-1992</gugik:uklad_xy>"
                f"<gml:timePosition>{date}</gml:timePosition><gugik:url_do_pobrania>{url}</gugik:url_do_pobrania></wfs:member>"
            )

        asked = []

        def fetch(u):
            if "GetCapabilities" in u:
                return "gugik:SkorowidzNMT2019 gugik:SkorowidzNMT2024"
            q = urllib.parse.parse_qs(urllib.parse.urlsplit(u).query)
            asked.append((q["TYPENAMES"][0], q["STARTINDEX"][0], "BBOX" in q["FILTER"][0]))
            year = q["TYPENAMES"][0][-4:]
            return member("a", f"{year}-01-01", f"https://o.test/{year}_a.asc")

        got = poland.cell_sheets((0, 0, 1, 1), fetch)
        self.assertEqual([r["url"] for r in got], ["https://o.test/2024_a.asc"])
        self.assertTrue(all(bbox for _, _, bbox in asked))
        self.assertEqual(len(asked), 2)


class Engine(unittest.TestCase):
    def test_grid_sources(self):
        # 691 the two grids are built, one cell a run, into their own folders
        # 704 and Italy's, the third
        for key, country in (("czechia-grid", "Czech"), ("poland-grid", "Poland"), ("italy-grid", "Italy")):
            src = raw.source_or_die(key)
            self.assertTrue(callable(src.build))
            self.assertEqual((src.country, src.per_run), (country, 1))
            self.assertTrue(all(url == "" for _, url in src.files()))

    def test_next_builds_without_sizes(self):
        # 691 a built source picks its cells without asking any server for a size
        src = raw.Source(
            "g", "G", "Gland", ("P",), lambda: [("c1.tif", ""), ("c2.tif", "")], 1, 2, "n", build=lambda *a: ""
        )
        with (
            tempfile.TemporaryDirectory() as d,
            mock.patch.object(raw, "SOURCES", (src,)),
            mock.patch.object(raw.auth, "from_env", return_value=object()),
            mock.patch.object(raw.accounts, "measure", unlimited),
            mock.patch.object(raw.folder, "ensure_path", return_value="F"),
            mock.patch.object(raw.folder, "listing", return_value=([], [])),
            mock.patch.object(raw, "remote_size") as size,
            mock.patch("sys.stdout", io.StringIO()),
        ):
            batch, out = os.path.join(d, "b.tsv"), os.path.join(d, "o.txt")
            raw.main(
                [
                    "--next",
                    "--source=g",
                    "--root=1ijMMNA52eyZlNzbYgDyntKF3f2ReQama",
                    f"--batch-file={batch}",
                    f"--output={out}",
                ]
            )
            with open(batch) as f:
                self.assertEqual(f.read(), "c1.tif\t\t0\n")
            with open(out) as f:
                self.assertEqual(f.read().splitlines(), ["count=1", "left=2", "more=true"])
        size.assert_not_called()

    def next_on(self, shard, shards, cells=5, done=(), build=True, during=(), since="2026-12-22T15:00:00Z"):
        """`--next` of one runner: its batch file and its key=value lines."""
        names = [(f"c{i}.tif", "") for i in range(1, cells + 1)]
        src = raw.Source("g", "G", "Gland", ("P",), lambda: names, 1, 2, "n", build=(lambda *a: "") if build else None)
        listing = [
            {"id": n, "name": n, "path": n, "size": 1, "raw": {"createdTime": f"2026-12-22T{at}:00.000Z"}}
            for names, at in ((done, "14:59"), (during, "15:32"))
            for n in names
        ]
        with (
            tempfile.TemporaryDirectory() as d,
            mock.patch.object(raw, "SOURCES", (src,)),
            mock.patch.object(raw.auth, "from_env", return_value=object()),
            mock.patch.object(raw.accounts, "measure", unlimited),
            mock.patch.object(raw.folder, "ensure_path", return_value="F"),
            mock.patch.object(raw.folder, "listing", return_value=(listing, [])),
            mock.patch.object(raw, "remote_size", return_value=1),
            mock.patch("sys.stdout", io.StringIO()),
        ):
            batch, out = os.path.join(d, "b.tsv"), os.path.join(d, "o.txt")
            raw.main(
                [
                    "--next",
                    "--source=g",
                    "--root=1ijMMNA52eyZlNzbYgDyntKF3f2ReQama",
                    f"--batch-file={batch}",
                    f"--output={out}",
                    f"--shard={shard}",
                    f"--shards={shards}",
                    f"--since={since}",
                ]
            )
            with open(batch) as f, open(out) as g:
                return f.read(), g.read().splitlines()

    def test_runners_take_their_own_cells(self):
        # 707 each runner of a run builds a cell of its own, and none builds one twice
        got = [self.next_on(i, 3) for i in range(3)]
        self.assertEqual([b for b, _ in got], ["c1.tif\t\t0\n", "c2.tif\t\t0\n", "c3.tif\t\t0\n"])
        # every runner says the same of the run: 5 left, 3 taken on, so another run follows
        self.assertEqual({tuple(o) for _, o in got}, {("count=1", "left=5", "more=true")})

    def test_a_cell_done_meanwhile_shifts_nobody(self):
        # 772 a runner done while others started made two of them build one Swiss photo block
        for shard, cell in ((1, "c2.tif"), (2, "c3.tif")):
            with self.subTest(shard=shard):
                got = self.next_on(shard, 3, during=["c1.tif"])
                self.assertEqual(got, (f"{cell}\t\t0\n", ["count=1", "left=5", "more=true"]))

    def test_a_cell_done_meanwhile_isnt_built_again(self):
        # 772 a runner started again finds its own cell on Drive and ends, without waiting
        self.assertEqual(self.next_on(0, 3, during=["c1.tif"]), ("", ["count=0", "left=5", "more=true"]))

    def test_without_a_start_drive_counts_as_it_is(self):
        # 772 --next by hand gives no start
        self.assertEqual(self.next_on(0, 3, during=["c1.tif"], since="")[0], "c2.tif\t\t0\n")

    def test_runners_past_the_last_cell(self):
        # 707 a runner with no cell left builds nothing, and the chain ends once the run covers all
        self.assertEqual(
            self.next_on(2, 4, done=["c1.tif", "c2.tif", "c3.tif"]), ("", ["count=0", "left=2", "more=false"])
        )
        self.assertEqual(
            self.next_on(1, 4, done=["c1.tif", "c2.tif", "c3.tif"])[1], ["count=1", "left=2", "more=false"]
        )
        self.assertEqual(self.next_on(0, 2, cells=0), ("", ["count=0", "left=0", "more=false"]))

    def test_runners_only_for_a_grid(self):
        # 707 a copied source keeps one runner, as its batch is cut by bytes, not by cell
        with self.assertRaises(SystemExit):
            self.next_on(0, 2, build=False)
        self.assertEqual(self.next_on(0, 1, cells=2, build=False)[1], ["count=2", "left=2", "more=false"])

    def test_workflow_runs_runners(self):
        # 707 710 714 the workflow hands each runner its place, and every next run keeps the runner count
        # 720 the start after a wait for Drive's daily limit too
        # 772 and all of a run's runners split the files by its one start
        path = os.path.join(os.path.dirname(__file__), "..", "..", ".github", "workflows", "lidar-aerial-drive.yml")
        with open(path, encoding="utf-8") as f:
            text = f.read()
        self.assertIn('--shard="$SHARD" --shards="$SHARDS" --since="$SINCE"', text)
        self.assertIn("SINCE: ${{ needs.plan.outputs.since }}", text)
        self.assertIn("since: ${{ steps.n.outputs.since }}", text)
        self.assertIn("fail-fast: false", text)
        self.assertEqual(text.count("/dispatches"), text.count('"inputs[parallel]=$PARALLEL"'))
        self.assertEqual(text.count("/dispatches"), 3)

    def test_shard_out_of_range(self):
        # 707 a runner's place outside the run is an error, not a silent empty batch
        for shard, shards in ((2, 2), (-1, 2), (0, 0)):
            with self.subTest(shard=shard, shards=shards), self.assertRaises(SystemExit):
                self.next_on(shard, shards)

    def test_copy_uploads_what_was_built(self):
        # 691 a built cell is uploaded and checked like a downloaded file
        built = []

        def build(name, work, net):
            path = os.path.join(work, name)
            with open(path, "wb") as f:
                f.write(b"abc")
            built.append(net is raw)
            return path

        src = raw.Source("g", "G", "Gland", ("P",), lambda: [], 1, 2, "n", build=build)
        listing = [
            {
                "id": "x",
                "name": "c1.tif",
                "path": "c1.tif",
                "size": 3,
                "raw": {"md5Checksum": "900150983cd24fb0d6963f7d28e17f72"},
            }
        ]
        uploads = []
        with (
            tempfile.TemporaryDirectory() as d,
            mock.patch.object(raw, "SOURCES", (src,)),
            mock.patch.object(raw.auth, "from_env", return_value=object()),
            mock.patch.object(raw.accounts, "measure", unlimited),
            mock.patch.object(raw.folder, "ensure_path", return_value="F"),
            mock.patch.object(raw.folder, "listing", side_effect=[([], []), (listing, [])]),
            mock.patch.object(raw.folder, "upload", lambda c, p, n, parent, desc="": uploads.append(n)),
            mock.patch("sys.stdout", io.StringIO()),
        ):
            batch = os.path.join(d, "b.tsv")
            with open(batch, "w") as f:
                f.write("c1.tif\t\t0\n")
            code = raw.main(
                [
                    "--copy",
                    "--source=g",
                    "--root=1ijMMNA52eyZlNzbYgDyntKF3f2ReQama",
                    f"--batch-file={batch}",
                    f"--out={d}/dl",
                ]
            )
        self.assertEqual((code, uploads, built), (0, ["c1.tif"], [True]))

    def test_warp_cell(self):
        # 691 a cell is warped onto its exact 50 km square in EPSG:3035, as one COG
        with mock.patch.object(raw, "run") as run:
            raw.warp_cell(["a.tif", "b.tif"], "out.tif", 2950000, 4600000, 2, 3045)
        cmd = run.call_args.args[0]
        te = cmd.index("-te")
        self.assertEqual(cmd[te + 1 : te + 5], ["4600000", "2950000", "4650000", "3000000"])
        self.assertEqual(cmd[cmd.index("-s_srs") + 1], "EPSG:3045")
        self.assertEqual(cmd[-3:], ["a.tif", "b.tif", "out.tif"])
        self.assertIn("COG", cmd)
        with mock.patch.object(raw, "run") as run:
            raw.warp_cell(["a.vrt"], "o.tif", 0, 0, 1, None)
        self.assertNotIn("-s_srs", run.call_args.args[0])

    def test_warp_cell_onto_another_grid(self):
        # 785 a grid outside europe is warped into its own crs; europe's stays EPSG:3035
        with mock.patch.object(raw, "run") as run:
            raw.warp_cell(["a.tif"], "o.tif", 450000, -1500000, 1, 3979, 3979)
        cmd = run.call_args.args[0]
        self.assertEqual(cmd[cmd.index("-t_srs") + 1], "EPSG:3979")
        te = cmd.index("-te")
        self.assertEqual(cmd[te + 1 : te + 5], ["-1500000", "450000", "-1450000", "500000"])
        with mock.patch.object(raw, "run") as run:
            raw.warp_cell(["a.tif"], "o.tif", 0, 0, 1, None)
        self.assertEqual(run.call_args.args[0][run.call_args.args[0].index("-t_srs") + 1], "EPSG:3035")

    def test_run_failure(self):
        # 691 a tool failing raises with the tail of what it said
        with self.assertRaises(RuntimeError) as caught:
            raw.run(["python3", "-c", "import sys; print('boom', file=sys.stderr); sys.exit(3)"])
        self.assertIn("boom", str(caught.exception))
        self.assertEqual(raw.run(["python3", "-c", "print('ok')"]).strip(), "ok")


if __name__ == "__main__":
    unittest.main()
