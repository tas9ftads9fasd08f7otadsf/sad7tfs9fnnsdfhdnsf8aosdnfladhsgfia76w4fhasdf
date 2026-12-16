import io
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
italy = worker("drive/italy.py", name="drive_italy")
raw = worker("drive/raw.py", name="drive_raw")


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


def tn_row(e, n, size=8):
    name = f"5h{e // 100:04d}{n // 100:05d}_DTM.asc"
    return (
        f'<a href="{name}">{name}</a>   21-Jul-2016 12:35   {size}\n'
        f'<a href="{name}.aux.xml">{name}.aux.xml</a>   14-Oct-2025 12:56   486\n'
    )


class Response:
    def __init__(self, body, kind):
        self.body, self.headers = body, {"Content-Type": kind}

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def read(self):
        return self.body


class ItalyGrid(unittest.TestCase):
    def test_cells(self):
        # 704 the 13 cells Trentino's sheets and South Tyrol's model touch, each once
        names = italy.cell_names()
        self.assertEqual(len(names), 13)
        self.assertEqual(len(set(names)), 13)
        self.assertTrue(all(grid50.parse(n)[0] == "IT_DTM" for n in names))
        self.assertIn("IT_DTM_CRS3035RES50000mN2600000E4300000.tif", names)

    def test_tn_sheets(self):
        # 704 a sheet's name carries its south-west corner in hundreds of metres; aux files are skipped
        listing = '<a href="../">../</a>\n' + tn_row(612000, 5092500, 7987110) + tn_row(657500, 5078500)
        with mock.patch.object(italy, "TN_MIN_SHEETS", 2):
            got = italy.tn_sheets(listing)
        self.assertEqual(
            got,
            [
                {"name": "5h612050925_DTM.asc", "e": 612000, "n": 5092500, "size": 7987110},
                {"name": "5h657550785_DTM.asc", "e": 657500, "n": 5078500, "size": 8},
            ],
        )
        self.assertEqual(italy.tn_box(got[0]), (612000, 5092500, 612500, 5093000))

    def test_tn_sheets_short_listing(self):
        # 704 a listing with fewer sheets than the province has is broken, not smaller
        for listing in ("", tn_row(612000, 5092500), "<html>Service Unavailable</html>"):
            with self.subTest(listing[:20]), self.assertRaises(SystemExit):
                italy.tn_sheets(listing)

    def test_tiles(self):
        # 704 tiles sit on the side's lines and are cut to the box and the coverage's extent
        extent = (5.5, 0, 100, 100)
        self.assertEqual(
            italy.tiles((0, 0, 25, 15), extent, 10),
            [(5.5, 0, 10, 10), (10, 0, 20, 10), (20, 0, 25, 10), (5.5, 10, 10, 15), (10, 10, 20, 15), (20, 10, 25, 15)],
        )
        self.assertEqual(italy.tiles((10, 10, 20, 20), extent, 10), [(10, 10, 20, 20)])
        self.assertEqual(italy.tiles((200, 200, 300, 300), extent, 10), [])
        self.assertEqual(italy.tiles((0, 0, 5.5, 50), extent, 10), [])

    def test_wcs_url(self):
        # 704 a tile's bounds keep their decimals, so a cut edge is asked where it lies
        q = urllib.parse.parse_qs(
            urllib.parse.urlsplit(italy.wcs_url("c", (604998.75, 5120000, 605000, 5120002.5))).query
        )
        self.assertEqual(q["subset"], ["E(604998.75,605000)", "N(5120000,5120002.5)"])
        self.assertEqual((q["coverageId"], q["format"]), (["c"], ["image/tiff"]))

    def test_wcs_get(self):
        # 704 an XML answer and a drop are retried; the GeoTIFF that follows is kept
        answers = [OSError("reset"), Response(b"<ows:Exception/>", "application/xml"), Response(b"II*", "image/tiff")]

        def opener(req, timeout):
            got = answers.pop(0)
            if isinstance(got, Exception):
                raise got
            return got

        with tempfile.TemporaryDirectory() as d, mock.patch("sys.stdout", io.StringIO()):
            dest = italy.wcs_get("https://w.test", os.path.join(d, "t.tif"), opener, lambda s: None)
            with open(dest, "rb") as f:
                self.assertEqual(f.read(), b"II*")
            self.assertEqual(os.listdir(d), ["t.tif"])

    def test_wcs_get_gives_up(self):
        # 704 six answers without a GeoTIFF stop the run instead of warping a hole
        with (
            tempfile.TemporaryDirectory() as d,
            mock.patch("sys.stdout", io.StringIO()),
            self.assertRaises(SystemExit),
        ):
            italy.wcs_get(
                "https://w.test", os.path.join(d, "t.tif"), lambda r, timeout: Response(b"", ""), lambda s: None
            )

    def test_read_retries(self):
        # 704 a dropped listing read is tried again, and six drops stop the run
        calls = []

        def opener(req, timeout):
            calls.append(1)
            if len(calls) == 1:
                raise OSError("reset")
            return Response(b"ok", "text/html")

        with mock.patch("sys.stdout", io.StringIO()):
            self.assertEqual(italy.read("https://t.test", opener, lambda s: None), "ok")
            with self.assertRaises(SystemExit):
                italy.read("https://t.test", mock.Mock(side_effect=OSError("down")), lambda s: None)

    def test_to_tif(self):
        # 704 a source keeps its grid unless a resolution is given, which averages it; it is removed
        seen = []
        net = mock.Mock(run=seen.append)
        with tempfile.TemporaryDirectory() as d:
            for res in (None, 1):
                src = os.path.join(d, "s.asc")
                open(src, "w").close()
                self.assertEqual(italy.to_tif(src, os.path.join(d, "s.tif"), net, res), os.path.join(d, "s.tif"))
                self.assertFalse(os.path.exists(src))
        self.assertNotIn("-tr", seen[0])
        self.assertEqual(seen[1][seen[1].index("-tr") : seen[1].index("-tr") + 5], ["-tr", "1", "1", "-r", "average"])
        self.assertTrue(all(cmd[cmd.index("-a_srs") + 1] == "EPSG:25832" for cmd in seen))

    def test_to_tif_floats_integer_tiles(self):
        # 712 run 49914947141: a South Tyrol tile in integers failed PREDICTOR=3; every output is Float32
        seen = []
        net = mock.Mock(run=seen.append)
        with tempfile.TemporaryDirectory() as d:
            for res in (None, 1):
                src = os.path.join(d, "5h717551440_DTM.raw.tif")
                open(src, "w").close()
                italy.to_tif(src, os.path.join(d, "5h717551440_DTM.tif"), net, res)
        for cmd in seen:
            self.assertEqual(cmd[cmd.index("-ot") + 1], "Float32")
            self.assertIn("PREDICTOR=3", cmd)

    def build(self, box, listing):
        seen = {"wcs": [], "fetch": [], "tifs": [], "mosaics": [], "warp": None}

        class Net:
            @staticmethod
            def fetch(url, path, size):
                seen["fetch"].append((url, size))
                open(path, "w").close()

            @staticmethod
            def run(cmd):
                if cmd[0] == "gdal_translate":
                    res = cmd[cmd.index("-tr") + 1] if "-tr" in cmd else None
                    seen["tifs"].append((os.path.basename(cmd[-1]), res))
                else:
                    with open(cmd[-2]) as f:
                        seen["mosaics"].append((os.path.basename(cmd[-1]), len(f.read().split())))
                open(cmd[-1], "w").close()

            @staticmethod
            def warp_cell(parts, dest, n, e, res, epsg):
                seen["warp"] = ([os.path.basename(p) for p in parts], res, epsg)
                open(dest, "w").close()

            log = staticmethod(lambda msg: None)

        def wcs_get(url, dest):
            seen["wcs"].append(urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)["coverageId"][0][-4:])
            open(dest, "w").close()
            return dest

        with (
            tempfile.TemporaryDirectory() as work,
            mock.patch.object(italy.grid50, "envelope", return_value=box),
            mock.patch.object(italy, "read", return_value=listing),
            mock.patch.object(italy, "TN_MIN_SHEETS", 1),
            mock.patch.object(italy, "wcs_get", side_effect=wcs_get),
        ):
            italy.build_cell(italy.cell_names()[0], work, Net)
            self.assertEqual(os.listdir(work), [italy.cell_names()[0]])
        return seen

    def test_build_layers_in_order(self):
        # 704 2.5 m first, 0.5 m averaged over it, Trentino's sheets last; sheets off the cell stay out
        listing = tn_row(680000, 5160000, 9) + tn_row(612000, 5092500)
        seen = self.build((680000, 5160000, 685000, 5162500), listing)
        self.assertEqual(sorted(seen["wcs"]), ["0.5m", "0.5m", "2.5m"])
        self.assertEqual(seen["fetch"], [(italy.TN_INDEX + "5h680051600_DTM.asc", 9)])
        self.assertCountEqual(
            seen["tifs"], [("0.tif", None), ("0.tif", "1"), ("1.tif", "1"), ("5h680051600_DTM.tif", "1")]
        )
        self.assertEqual(seen["mosaics"], [("bz0.vrt", 1), ("bz1.vrt", 2), ("tn.vrt", 1)])
        self.assertEqual(seen["warp"], (["bz0.vrt", "bz1.vrt", "tn.vrt"], 1, 25832))

    def test_build_trentino_only(self):
        # 704 a cell outside South Tyrol asks its WCS nothing
        seen = self.build((612000, 5092000, 613000, 5093000), tn_row(612000, 5092500))
        self.assertEqual(seen["wcs"], [])
        self.assertEqual(seen["warp"], (["tn.vrt"], 1, 25832))

    def test_build_south_tyrol_only(self):
        # 704 a cell without Trentino sheets is built from the WCS alone
        seen = self.build((700000, 5200000, 702000, 5201000), tn_row(612000, 5092500))
        self.assertEqual(seen["fetch"], [])
        self.assertEqual(seen["warp"], (["bz0.vrt", "bz1.vrt"], 1, 25832))

    def test_build_no_data(self):
        # 704 a listed cell neither province reaches stops the run
        with (
            mock.patch.object(italy.grid50, "envelope", return_value=(0, 0, 1, 1)),
            mock.patch.object(italy, "read", return_value=tn_row(612000, 5092500)),
            mock.patch.object(italy, "TN_MIN_SHEETS", 1),
            self.assertRaises(SystemExit),
        ):
            italy.build_cell(italy.cell_names()[0], "w", object())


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

    def next_on(self, shard, shards, cells=5, done=(), build=True):
        """`--next` of one runner: its batch file and its key=value lines."""
        names = [(f"c{i}.tif", "") for i in range(1, cells + 1)]
        src = raw.Source("g", "G", "Gland", ("P",), lambda: names, 1, 2, "n", build=(lambda *a: "") if build else None)
        listing = [{"id": n, "name": n, "path": n, "size": 1} for n in done]
        with (
            tempfile.TemporaryDirectory() as d,
            mock.patch.object(raw, "SOURCES", (src,)),
            mock.patch.object(raw.auth, "from_env", return_value=object()),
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
        # 707 710 the workflow hands each runner its place, and every next run keeps the runner count
        path = os.path.join(os.path.dirname(__file__), "..", "..", ".github", "workflows", "raw-data-drive.yml")
        with open(path, encoding="utf-8") as f:
            text = f.read()
        self.assertIn('--shard="$SHARD" --shards="$SHARDS"', text)
        self.assertIn("fail-fast: false", text)
        self.assertEqual(text.count("/dispatches"), text.count('"inputs[parallel]=$PARALLEL"'))
        self.assertEqual(text.count("/dispatches"), 2)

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

    def test_run_failure(self):
        # 691 a tool failing raises with the tail of what it said
        with self.assertRaises(RuntimeError) as caught:
            raw.run(["python3", "-c", "import sys; print('boom', file=sys.stderr); sys.exit(3)"])
        self.assertIn("boom", str(caught.exception))
        self.assertEqual(raw.run(["python3", "-c", "print('ok')"]).strip(), "ok")


if __name__ == "__main__":
    unittest.main()
