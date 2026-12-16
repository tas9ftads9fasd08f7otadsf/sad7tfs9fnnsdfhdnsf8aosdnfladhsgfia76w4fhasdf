import io
import os
import tempfile
import unittest
import urllib.parse
from unittest import mock

from load import worker

grid50 = worker("drive/grid50.py", name="drive_grid50")
italy = worker("drive/italy.py", name="drive_italy")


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


if __name__ == "__main__":
    unittest.main()
