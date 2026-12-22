import io
import json
import math
import os
import shutil
import subprocess
import tempfile
import unittest
import urllib.parse

from load import needs_cmd, worker

grid50 = worker("drive/grid50.py", name="drive_grid50")
swiss = worker("drive/swiss.py", name="drive_swiss")
raw = worker("drive/raw.py", name="drive_raw")

COLL = "ch.swisstopo.swissalti3d"


def item(year, tile, *assets):
    base = f"https://data.geo.admin.ch/{COLL}/swissalti3d_{year}_{tile}"
    return {
        "id": f"swissalti3d_{year}_{tile}",
        "assets": {a: {"href": f"{base}/{a}"} for a in assets},
    }


def alti(year, tile):
    return item(
        year, tile, f"swissalti3d_{year}_{tile}_0.5_2056_5728.tif", f"swissalti3d_{year}_{tile}_2_2056_5728.tif"
    )


class Api:
    """A STAC API serving `pages` of features per box, the next page by a cursor link."""

    def __init__(self, pages, fail=0):
        self.pages, self.fail, self.asked = pages, fail, []

    def __call__(self, req, timeout=None):
        self.asked.append(req.full_url)
        if self.fail:
            self.fail -= 1
            raise OSError("connection reset")
        query = urllib.parse.parse_qs(urllib.parse.urlparse(req.full_url).query)
        n = int(query.get("cursor", ["0"])[0])
        pages = self.pages(query["bbox"][0]) if callable(self.pages) else self.pages
        links = [{"rel": "next", "href": req.full_url.split("&cursor=")[0] + f"&cursor={n + 1}"}]
        body = {"features": pages[n], "links": links if n + 1 < len(pages) else []}
        return io.BytesIO(json.dumps(body).encode())


class Strips(unittest.TestCase):
    def test_strips_cover_the_box_side_by_side(self):
        # 747 the strips meet edge to edge from the box's west to its east
        got = swiss.strips((0, 0, 4, 1), 4)
        self.assertEqual(got, [(0, 0, 1, 1), (1, 0, 2, 1), (2, 0, 3, 1), (3, 0, 4, 1)])

    def test_one_strip_is_the_box(self):
        # 747 the smallest cut is the whole box
        self.assertEqual(swiss.strips((5.9, 45.8, 10.5, 47.9), 1), [(5.9, 45.8, 10.5, 47.9)])


class Newest(unittest.TestCase):
    def test_the_newest_year_of_a_tile_wins(self):
        # 747 a tile flown in 2019 and 2025 is copied once, from 2025
        got = swiss.newest([(i["id"], {k: v["href"] for k, v in i["assets"].items()}) for i in (
            alti("2019", "2600-1200"), alti("2025", "2600-1200"), alti("2021", "2600-1200"))], "_0.5_2056_5728.tif")  # fmt: skip
        self.assertEqual([n for n, _ in got], ["swissalti3d_2025_2600-1200_0.5_2056_5728.tif"])
        self.assertTrue(got[0][1].endswith("/swissalti3d_2025_2600-1200/swissalti3d_2025_2600-1200_0.5_2056_5728.tif"))

    def test_only_the_finest_grid_is_taken(self):
        # 747 the 2 m twin and the xyz zips are left out
        found = [
            (alti("2023", "2700-1100")["id"], {k: v["href"] for k, v in alti("2023", "2700-1100")["assets"].items()})
        ]
        self.assertEqual(
            [n for n, _ in swiss.newest(found, "_0.5_2056_5728.tif")], ["swissalti3d_2023_2700-1100_0.5_2056_5728.tif"]
        )

    def test_a_newer_year_without_the_asset_keeps_the_older(self):
        # 747 a year published only at 2 m doesn't hide the tile's 0.5 m of an earlier year
        newer = item("2026", "2600-1200", "swissalti3d_2026_2600-1200_2_2056_5728.tif")
        found = [(i["id"], {k: v["href"] for k, v in i["assets"].items()}) for i in (alti("2022", "2600-1200"), newer)]
        self.assertEqual(
            [n for n, _ in swiss.newest(found, "_0.5_2056_5728.tif")], ["swissalti3d_2022_2600-1200_0.5_2056_5728.tif"]
        )

    def test_listed_twice_on_a_seam_is_kept_once(self):
        # 747 an item crossing two strips comes back from both
        one = alti("2024", "2650-1150")
        pair = (one["id"], {k: v["href"] for k, v in one["assets"].items()})
        self.assertEqual(len(swiss.newest([pair, pair], "_0.5_2056_5728.tif")), 1)

    def test_odd_ids_and_nothing(self):
        # 747 an id without year and tile, or no items at all, gives nothing
        self.assertEqual(swiss.newest([], ".tif"), [])
        self.assertEqual(swiss.newest([("swissalti3d", {"a.tif": "u"})], ".tif"), [])

    def test_sorted_by_name(self):
        # 747 the same listing always gives the same order, so runners share files alike
        found = [
            (i["id"], {k: v["href"] for k, v in i["assets"].items()})
            for i in (alti("2023", "2700-1100"), alti("2021", "2500-1100"))
        ]
        names = [n for n, _ in swiss.newest(found, "_0.5_2056_5728.tif")]
        self.assertEqual(names, sorted(names))


class Items(unittest.TestCase):
    def test_pages_are_followed_to_the_end(self):
        # 747 the api gives 100 items a page and a next link until the last
        api = Api([[alti("2020", "2600-1200")], [alti("2021", "2601-1200")], [alti("2022", "2602-1200")]])
        got = swiss.items(COLL, (1, 2, 3, 4), api, sleep=lambda s: None)
        self.assertEqual(
            [i for i, _ in got],
            ["swissalti3d_2020_2600-1200", "swissalti3d_2021_2601-1200", "swissalti3d_2022_2602-1200"],
        )
        self.assertIn("bbox=1%2C2%2C3%2C4", api.asked[0])
        self.assertIn("limit=100", api.asked[0])

    def test_an_empty_box(self):
        # 747 a strip over no tile is one empty page
        self.assertEqual(swiss.items(COLL, (0, 0, 1, 1), Api([[]]), sleep=lambda s: None), [])

    def test_a_dropped_page_is_asked_again(self):
        # 747 a reset connection costs a retry, not the listing
        api = Api([[alti("2020", "2600-1200")]], fail=2)
        self.assertEqual(len(swiss.items(COLL, (0, 0, 1, 1), api, sleep=lambda s: None)), 1)
        self.assertEqual(len(api.asked), 3)

    def test_a_page_that_never_comes_stops(self):
        # 747 an api down for every try is an error, not a short listing
        with self.assertRaises(SystemExit) as cm:
            swiss.items(COLL, (0, 0, 1, 1), Api([[]], fail=swiss.TRIES), sleep=lambda s: None)
        self.assertIn("STAC", str(cm.exception))


class Files(unittest.TestCase):
    def test_a_short_listing_is_an_error(self):
        # 747 a broken api must not read as a smaller country
        with self.assertRaises(SystemExit) as cm:
            swiss.files((COLL, "_0.5_2056_5728.tif", 3), Api([[alti("2020", "2600-1200")]]), sleep=lambda s: None)
        self.assertIn("1 tiles", str(cm.exception))

    def test_every_strip_is_listed(self):
        # 747 each strip of the box has its own tiles, all of them in the listing
        def pages(bbox):
            west = int(float(bbox.split(",")[0]) * 100)
            return [[alti("2025", f"{west:04d}-1200")]]

        got = swiss.files((COLL, "_0.5_2056_5728.tif", swiss.STRIPS), Api(pages), sleep=lambda s: None)
        self.assertEqual(len(got), swiss.STRIPS)


def image(year, e, n):
    return f"swissimage-dop10_{year}_{e}-{n}_0.1_2056.tif"


def listed(*tiles):
    return [(image(y, e, n), f"https://data.geo.admin.ch/x/{image(y, e, n)}") for y, e, n in tiles]


class Blocks(unittest.TestCase):
    def test_a_tile_lies_in_its_20_km_block(self):
        # 749 blocks by the south-west corner in lv95 km, edges included
        for (e, n), want in (
            ((2600, 1200), "SWISSIMAGE_20cm_E2600_N1200.tif"),
            ((2619, 1219), "SWISSIMAGE_20cm_E2600_N1200.tif"),
            ((2620, 1200), "SWISSIMAGE_20cm_E2620_N1200.tif"),
            ((2485, 1075), "SWISSIMAGE_20cm_E2480_N1060.tif"),
            ((2833, 1295), "SWISSIMAGE_20cm_E2820_N1280.tif"),
        ):
            with self.subTest(e=e, n=n):
                self.assertEqual(swiss.block_of(image("2024", e, n)), want)

    def test_a_name_without_a_tile_stops(self):
        # 749 a file that isn't a swisstopo tile can't be placed in a block
        for name in ("", "swissimage.tif", "swissimage-dop10_2024_260-120_0.1_2056.tif"):
            with self.subTest(name=name), self.assertRaises(SystemExit):
                swiss.block_of(name)

    def test_blocks_are_listed_once_and_sorted(self):
        # 749 many tiles of a block give one block, in a stable order for the runners
        got = swiss.block_files(listed(("2024", 2621, 1200), ("2023", 2600, 1200), ("2025", 2601, 1201)))
        self.assertEqual(got, [("SWISSIMAGE_20cm_E2600_N1200.tif", ""), ("SWISSIMAGE_20cm_E2620_N1200.tif", "")])
        self.assertEqual(swiss.block_files([]), [])

    def test_the_tiles_of_a_block(self):
        # 749 only the block's own tiles go into its mosaic
        listing = listed(("2024", 2600, 1200), ("2024", 2620, 1200), ("2023", 2619, 1219))
        got = swiss.tiles_in(listing, "SWISSIMAGE_20cm_E2600_N1200.tif")
        self.assertEqual(got, [listing[0][1], listing[2][1]])
        self.assertEqual(swiss.tiles_in(listing, "SWISSIMAGE_20cm_E2700_N1100.tif"), [])

    def test_a_wrong_block_name_stops(self):
        # 749 a name off the block pattern is an error, not an empty mosaic
        for name in ("SWISSIMAGE_10cm_E2600_N1200.tif", "SWISSIMAGE_20cm_E2600_N1200", "x.tif"):
            with self.subTest(name=name), self.assertRaises(SystemExit):
                swiss.tiles_in([], name)


class Net:
    def __init__(self):
        self.cmds, self.lines = [], []

    def log(self, line):
        self.lines.append(line)

    def run(self, cmd):
        self.cmds.append(cmd)
        if cmd[0] == "gdalbuildvrt":
            with open(cmd[cmd.index("-input_file_list") + 1], encoding="utf-8") as f:
                self.inputs = f.read().split()
        with open(cmd[-1], "w", encoding="utf-8"):
            pass
        return ""


class Build(unittest.TestCase):
    def setUp(self):
        self.work = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.work)

    def test_a_block_is_warped_to_20_cm_from_its_tiles(self):
        # 749 the vrt holds the block's tiles over http, the cog is 20 cm jpeg with a mask
        net, name = Net(), "SWISSIMAGE_20cm_E2600_N1200.tif"
        listing = listed(("2024", 2600, 1200), ("2024", 2601, 1200), ("2024", 2640, 1200))
        dest = swiss.build_block(name, self.work, net, listing)
        self.assertEqual(dest, os.path.join(self.work, name))
        self.assertEqual(net.inputs, ["/vsicurl/" + listing[0][1], "/vsicurl/" + listing[1][1]])
        vrt, cog = net.cmds
        self.assertIn("-addalpha", vrt)
        self.assertEqual(cog[cog.index("-tr") + 1 : cog.index("-tr") + 3], ["0.2", "0.2"])
        self.assertIn("COMPRESS=JPEG", cog)
        self.assertEqual(cog[-1], dest)
        self.assertEqual(os.listdir(self.work), [name])
        self.assertIn("2 tiles", net.lines[0])

    def test_a_block_without_tiles_stops(self):
        # 749 a block the listing no longer has is an error before gdal runs
        net = Net()
        with self.assertRaises(SystemExit):
            swiss.build_block("SWISSIMAGE_20cm_E2700_N1100.tif", self.work, net, listed(("2024", 2600, 1200)))
        self.assertEqual(net.cmds, [])

    @needs_cmd("gdalbuildvrt", "gdal_translate", "gdal_create")
    def test_gdal_builds_a_masked_cog_at_20_cm(self):
        # 749 two 10 m squares of 10 cm pixels, diagonal, become one 20 cm cog masked off the other two
        tiles = []
        for i, (e, n) in enumerate(((2600, 1200), (2601, 1201))):
            path = os.path.join(self.work, image("2024", e, n))
            x, y = 2_600_000 + 10 * i, 1_200_000 + 10 * i
            subprocess.run(
                ["gdal_create", "-of", "GTiff", "-outsize", "100", "100", "-bands", "3", "-burn", str(50 + 100 * i),
                 "-a_srs", "EPSG:2056", "-a_ullr", str(x), str(y + 10), str(x + 10), str(y), path],
                check=True, capture_output=True,
            )  # fmt: skip
            tiles.append((os.path.basename(path), path))
        out = os.path.join(self.work, "out")
        os.makedirs(out)
        dest = swiss.build_block("SWISSIMAGE_20cm_E2600_N1200.tif", out, VsiLocal(Net()), tiles)
        info = json.loads(
            subprocess.run(["gdalinfo", "-json", dest], check=True, capture_output=True, text=True).stdout
        )
        self.assertEqual(info["geoTransform"][1], 0.2)
        self.assertEqual(info["size"], [100, 100])
        self.assertEqual(info["bands"][0]["mask"]["flags"], ["PER_DATASET"])


class VsiLocal:
    """The builder's net with /vsicurl/ taken off, so gdal reads the local test tiles."""

    def __init__(self, net):
        self.net = net

    def log(self, line):
        self.net.log(line)

    def run(self, cmd):
        if cmd[0] == "gdalbuildvrt":
            path = cmd[cmd.index("-input_file_list") + 1]
            with open(path, encoding="utf-8") as f:
                text = f.read().replace("/vsicurl/", "")
            with open(path, "w", encoding="utf-8") as f:
                f.write(text)
        return raw.run(cmd)


CELL = "CH_ALTI3D_CRS3035RES50000mN2600000E4150000.tif"


def height(e, n):
    return f"swissalti3d_2024_{e}-{n}_0.5_2056_5728.tif"


class CellNet:
    """The cell builder's tools, only written down; every output is an empty file."""

    def __init__(self):
        self.cmds, self.warped = [], None

    def log(self, line):
        pass

    def run(self, cmd):
        self.cmds.append(cmd)
        with open(cmd[-1], "wb"):
            pass

    def warp_cell(self, parts, dest, n, e, res, epsg):
        self.warped = (n, e, res, epsg)
        with open(dest, "wb"):
            pass
        return dest


class Cells(unittest.TestCase):
    def setUp(self):
        self.work = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.work)

    def test_names(self):
        # 762 each cell once, on the shared grid
        names = swiss.cell_names()
        self.assertEqual((len(names), len(set(names))), (34, 34))
        self.assertTrue(all(grid50.parse(n)[0] == "CH_ALTI3D" for n in names))
        self.assertIn(CELL, names)

    def test_tile_box(self):
        # 762 the name holds the south-west corner in kilometres; another name is an error
        self.assertEqual(swiss.tile_box(height(2643, 1155)), (2643000, 1155000, 2644000, 1156000))
        with self.assertRaises(SystemExit):
            swiss.tile_box("swissalti3d.tif")

    def test_a_cell_reads_the_tiles_touching_it(self):
        # 762 from the full 0.5 m grid, not the file's overview; a tile only meeting the edge stays out
        net = CellNet()
        listing = [(height(e, 1155), f"https://x/{e}") for e in (2642, 2643, 2644, 2645)]
        dest = swiss.build_cell(CELL, self.work, net, listing, lambda n, e, epsg: (2643000, 1155000, 2644500, 1156000))
        reads = [c for c in net.cmds if c[0] == "gdal_translate"]
        self.assertEqual(sorted(c[-2] for c in reads), ["/vsicurl/https://x/2643", "/vsicurl/https://x/2644"])
        self.assertTrue(all(c[c.index("-ovr") + 1] == "NONE" for c in reads))
        self.assertEqual(net.warped, (2600000, 4150000, 1, 2056))
        self.assertEqual(dest, os.path.join(self.work, CELL))
        self.assertEqual(os.listdir(os.path.join(self.work, "alti3d")), [])

    def test_a_cell_without_tiles_stops(self):
        # 762 a cell of the list swisstopo no longer covers is an error, not an empty file
        for listing in ([], [(height(2500, 1100), "u")]):
            with self.subTest(listing), self.assertRaisesRegex(SystemExit, "no swissALTI3D tile"):
                swiss.build_cell(CELL, self.work, CellNet(), listing, lambda n, e, epsg: (0, 0, 1, 1))

    @needs_cmd("gdal_translate", "gdalbuildvrt", "gdalwarp", "gdaltransform")
    def test_heights_are_averaged_past_the_overview(self):
        # 762 rows of 100 and 200 average to 150, where a picked cell would say 100 or 200
        n0, e0 = 2_600_000, 4_150_000
        ((x, y),) = grid50.gdaltransform([(e0 + 25_000, n0 + 25_000)], 3035, 2056)
        tile = height(int(x // 1000), int(y // 1000))
        w, s, e, n = swiss.tile_box(tile)
        asc = os.path.join(self.work, "t.asc")
        with open(asc, "w", encoding="utf-8") as f:
            # a leading decimal makes the grid float, as swisstopo's is
            f.write(f"ncols 200\nnrows 200\nxllcorner {w}\nyllcorner {s}\ncellsize 5\nNODATA_value -9999\n")
            f.writelines(" ".join(["100.0" if r % 2 else "200.0"] * 200) + "\n" for r in range(200))
        self.addCleanup(setattr, swiss, "GRID_M", swiss.GRID_M)
        swiss.GRID_M = 10

        class Local:
            log = staticmethod(lambda line: None)
            warp_cell = staticmethod(raw.warp_cell)

            @staticmethod
            def run(cmd):
                raw.run([c.replace("/vsicurl/", "") for c in cmd])

        dest = swiss.build_cell(CELL, self.work, Local, [(tile, asc)])
        info = json.loads(
            subprocess.run(["gdalinfo", "-json", "-stats", dest], check=True, capture_output=True, text=True).stdout
        )
        band = info["bands"][0]
        self.assertEqual(info["size"], [5000, 5000])
        self.assertTrue(math.isclose(band["minimum"], 150, abs_tol=0.01), band["minimum"])
        self.assertTrue(math.isclose(band["maximum"], 150, abs_tol=0.01), band["maximum"])


class Sources(unittest.TestCase):
    def test_terrain_cells_are_a_source(self):
        # 762 built with gdal, so the label ends in grid, beside the 0.5 m files
        src = raw.source_or_die("swissalti3d-grid")
        self.assertEqual((src.kind, src.country, src.path), ("lidar", "Switzerland", ("swissALTI3D 1 m grid",)))
        self.assertIs(src.build, swiss.build_cell)
        self.assertTrue(src.label.endswith("grid"))

    def test_terrain_and_photos_are_sources(self):
        # 747 749 swissALTI3D under the LiDAR root, SWISSIMAGE at 20 cm under the aerial one
        alt, img = raw.source_or_die("switzerland"), raw.source_or_die("switzerland-aerial")
        self.assertEqual((alt.kind, alt.country, alt.path), ("lidar", "Switzerland", ("swissALTI3D 0.5 m",)))
        self.assertEqual((img.kind, img.country, img.path), ("aerial", "Switzerland", ("SWISSIMAGE 20 cm",)))

    def test_terrain_streams_past_the_disk(self):
        # 747 a run's share is far over its largest tile, so every run copies files
        src = raw.source_or_die("switzerland")
        self.assertGreater(src.stream_bytes, 100 * src.largest)
        self.assertEqual(src.streams, 16)

    def test_photos_are_built_on_split_runners(self):
        # 749 a block is built with gdal, so the workflow's label ends in grid: gdal, disk, runners
        img = raw.source_or_die("switzerland-aerial")
        self.assertIs(img.build, swiss.build_block)
        self.assertEqual(img.stream_bytes, 0)
        self.assertTrue(img.label.endswith("grid"))
        self.assertNotIn("10 cm", img.label)

    def test_the_check_offers_them(self):
        # 747 the completeness check can be asked about Switzerland alone
        path = os.path.join(os.path.dirname(__file__), "..", "..", ".github", "workflows", "lidar-aerial-check.yml")
        with open(path, encoding="utf-8") as f:
            text = f.read()
        for key in ("switzerland", "switzerland-aerial"):
            self.assertIn(f'- "{raw.source_or_die(key).label}"', text)


if __name__ == "__main__":
    unittest.main()
