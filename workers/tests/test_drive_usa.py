import json
import os
import tempfile
import unittest
import urllib.parse
from unittest import mock

from load import worker

raw = worker("drive/raw.py", name="drive_raw")
grid50 = worker("drive/grid50.py", name="drive_grid50")
usa = worker("drive/usa.py", name="drive_usa")
dmr5 = worker("drive/dmr5.py", name="drive_dmr5")

BASE = "https://prd-tnm.s3.amazonaws.com/StagedProducts/Elevation/1m/Projects"
CELL = grid50.cell_name("US_3DEP1M", 1850000, -900000, 6350)


def item(project, tile, date):
    return {"downloadURL": f"{BASE}/{project}/TIFF/USGS_1M_13_{tile}_{project}.tif", "publicationDate": date}


class Pages:
    """The National Map's answers, a page per offset, and the urls it was asked."""

    def __init__(self, items, page=2):
        self.items, self.page, self.asked = items, page, []

    def __call__(self, url):
        self.asked.append(url)
        offset = int(urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)["offset"][0])
        return json.dumps({"total": len(self.items), "items": self.items[offset : offset + self.page]})


class Net:
    def __init__(self):
        self.warped = None

    def log(self, line):
        pass

    def warp_cell(self, parts, dest, n, e, res, epsg, grid=3035):
        self.warped = (parts, os.path.basename(dest), n, e, res, epsg, grid)
        return dest


class Usa(unittest.TestCase):
    def test_cells(self):
        # 788 the lower 48's cells with lidar in an avalanche region, each once, in EPSG:6350
        names = usa.cell_names()
        self.assertEqual((len(names), len(set(names))), (234, 234))
        self.assertTrue(all(grid50.crs_of(n) == 6350 and grid50.parse(n)[0] == "US_3DEP1M" for n in names))
        # breckenridge's cell is in, wichita's isn't
        self.assertIn(CELL, names)
        self.assertNotIn(grid50.cell_name("US_3DEP1M", 1600000, -150000, 6350), names)

    def test_the_query(self):
        # 788 the 1 m dataset over the box in degrees, a page at a time
        query = urllib.parse.parse_qs(urllib.parse.urlsplit(usa.page_url((-106.6, 39.2, -105.9, 39.7), 500)).query)
        self.assertEqual(query["datasets"], ["Digital Elevation Model (DEM) 1 meter"])
        self.assertEqual(
            (query["bbox"], query["offset"], query["max"]), (["-106.6,39.2,-105.9,39.7"], ["500"], ["500"])
        )

    def test_products_follow_the_pages_and_keep_each_tile_once(self):
        # 788 every page is read until the total; a repeated or non-tif product is dropped
        items = [
            item("CO_A_2016", "x41y438", "2020-03-30"),
            item("CO_B_2023", "x41y438", "2026-03-20"),
            item("CO_A_2016", "x41y438", "2020-03-30"),
            {"downloadURL": f"{BASE}/CO_A_2016/metadata.xml", "publicationDate": "2020-03-30"},
            item("CO_A_2016", "x42y438", "2020-03-30"),
        ]
        pages = Pages(items)
        got = usa.products((0, 0, 1, 1), pages)
        self.assertEqual(
            [p["url"].split("/")[-1] for p in got],
            [
                "USGS_1M_13_x41y438_CO_A_2016.tif",
                "USGS_1M_13_x41y438_CO_B_2023.tif",
                "USGS_1M_13_x42y438_CO_A_2016.tif",
            ],
        )
        self.assertEqual(len(pages.asked), 3)

    def test_an_empty_page_is_asked_for_again(self):
        # 822 a busy server's empty or broken answer stopped a cell that has 81 tiles
        items = [item("CO_A_2016", f"x4{i}y438", "2020-03-30") for i in range(3)]
        for bad in ('{"total": 0, "items": []}', '{"total": 3, "items": []}', "", "<html>busy</html>"):
            for at in (1, 2):
                pages, asked, waits = Pages(items), [], []

                def fetch(url, pages=pages, asked=asked, bad=bad, at=at):
                    asked.append(url)
                    return bad if len(asked) == at else pages(url)

                self.assertEqual(len(usa.products((0, 0, 1, 1), fetch, waits.append)), 3, (bad, at))
                self.assertEqual((len(asked), waits), (3, [2]))

    def test_a_list_that_breaks_off_stops(self):
        # 822 half a list would build and keep a cell with tiles missing; it doesn't loop either
        items = [item("CO_A_2016", f"x4{i}y438", "2020-03-30") for i in range(3)]
        pages, waits = Pages(items), []

        def fetch(url):
            return pages(url) if not pages.asked else '{"total": 0, "items": []}'

        with self.assertRaisesRegex(SystemExit, "0 of 9"):
            usa.products((0, 0, 1, 1), lambda url: json.dumps({"total": 9, "items": []}), waits.append)
        self.assertEqual(len(waits), usa.TRIES - 1)
        with self.assertRaisesRegex(SystemExit, "2 of 3"):
            usa.products((0, 0, 1, 1), fetch, waits.append)

    def test_a_cell_paints_the_newest_project_last(self):
        # 788 every project's tiles are read over range, oldest first, into the cell's own crs
        items = [item("CO_B_2023", "x41y438", "2026-03-20"), item("CO_A_2016", "x41y438", "2020-03-30")]
        net = Net()
        with tempfile.TemporaryDirectory() as work, mock.patch.dict(os.environ):
            os.environ.pop("GDAL_DISABLE_READDIR_ON_OPEN", None)
            usa.build_cell(CELL, work, net, Pages(items), lambda n, e, epsg, grid: (0, 0, 1, 1))
            self.assertEqual(os.environ["GDAL_DISABLE_READDIR_ON_OPEN"], "EMPTY_DIR")
        parts, dest, n, e, res, epsg, grid = net.warped
        self.assertEqual([p.split("_")[-2] for p in parts], ["A", "B"])
        self.assertTrue(all(p.startswith(f"/vsicurl/{BASE}/") for p in parts))
        self.assertEqual((dest, n, e, res, epsg, grid), (CELL, 1850000, -900000, 1, None, 6350))

    def test_a_cell_without_tiles_stops(self):
        # 788 a cell the list names but no tile reaches is an error, not an empty cell
        with self.assertRaisesRegex(SystemExit, "no 3DEP 1 m tile"):
            usa.build_cell(CELL, "/tmp", Net(), Pages([]), lambda n, e, epsg, grid: (0, 0, 1, 1), lambda s: None)

    def test_a_cell_of_another_grid_is_refused(self):
        # 788 a cell of the EPSG:3035 grid would be read from the wrong place
        with self.assertRaisesRegex(SystemExit, "no EPSG:6350 cell"):
            usa.build_cell(grid50.cell_name("US_3DEP1M", 1850000, -900000), "/tmp", Net(), Pages([]))

    def test_read_retries_then_gives_up(self):
        # 788 a dropped connection is asked again, TRIES times at most
        calls = []

        def dead(url, timeout):
            calls.append(url)
            raise OSError("reset")

        with self.assertRaises(SystemExit):
            usa.read("http://x", dead, lambda s: None)
        self.assertEqual(len(calls), usa.TRIES)

    def test_the_source_and_the_model(self):
        # 788 the dropdown's label reaches the builder; the builds read the cells in EPSG:6350
        src = raw.source_or_die("USA · USGS 3DEP 1 m → grid")
        self.assertEqual(
            (src.key, src.country, src.path, src.build), ("usa-grid", "USA", ("3DEP 1 m grid",), usa.build_cell)
        )
        self.assertEqual([n for n, _ in src.files()], usa.cell_names())
        m = dmr5.MODELS["us3dep"]
        self.assertEqual((m.epsg, m.heights, m.tile_prefix, m.tiles), (6350, "orthometric", "US_3DEP1M_", 234))
        self.assertEqual((m.place, m.env), ((dmr5.ROOT_ID, ("USA", "3DEP 1 m grid")), "US3DEP_FOLDER"))


if __name__ == "__main__":
    unittest.main()
