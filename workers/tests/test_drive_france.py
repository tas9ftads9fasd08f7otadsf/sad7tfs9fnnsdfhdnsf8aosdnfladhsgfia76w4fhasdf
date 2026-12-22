import json
import os
import shutil
import subprocess
import tempfile
import unittest
import urllib.parse

from load import needs_cmd, worker

raw = worker("drive/raw.py", name="drive_raw")
grid50 = worker("drive/grid50.py", name="drive_grid50")
france = worker("drive/france.py", name="drive_france")

CELL = "FR_LIDARHD_CRS3035RES50000mN2500000E4050000.tif"
BLOCK = "BDORTHO_20cm_E1000_N6540.tif"


def query(url):
    return {k: v[0] for k, v in urllib.parse.parse_qs(urllib.parse.urlsplit(url).query).items()}


def index(*tiles, system="LAMB93"):
    return json.dumps(
        {"features": [{"properties": {"coordonnees_nw": t, "systeme_planimetrique": system}} for t in tiles]}
    ).encode()


class Answer:
    def __init__(self, body):
        self.body = body

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def read(self):
        return self.body


class Net:
    """The builder's tools, only written down; every output is an empty file."""

    def __init__(self):
        self.cmds, self.lines, self.warped, self.listed = [], [], None, []

    def log(self, line):
        self.lines.append(line)

    def run(self, cmd):
        self.cmds.append(cmd)
        if cmd[0] == "gdalbuildvrt":
            with open(cmd[cmd.index("-input_file_list") + 1], encoding="utf-8") as f:
                self.listed = f.read().split()
        out = cmd[cmd.index("-o") + 1] if "-o" in cmd else cmd[-1]
        france.save(b"", out)

    def warp_cell(self, parts, dest, n, e, res, epsg):
        self.warped = (parts, n, e, res, epsg)
        return france.save(b"", dest)


class Lists(unittest.TestCase):
    def test_cells(self):
        # 762 each cell once, on the shared grid
        names = france.cell_names()
        self.assertEqual((len(names), len(set(names))), (91, 91))
        self.assertTrue(all(grid50.parse(n)[0] == "FR_LIDARHD" for n in names))
        self.assertIn(CELL, names)

    def test_blocks(self):
        # 762 each block once, every name one that build_block takes
        names = [n for n, url in france.block_files() if url == ""]
        self.assertEqual((len(names), len(set(names))), (297, 297))
        self.assertTrue(all(france._BLOCK.match(n) for n in names))
        self.assertIn(BLOCK, names)

    def test_only_mountains(self):
        # 762 mont blanc, the vignemale and monte cinto are in; paris and the landes aren't
        blocks = {n for n, _ in france.block_files()}
        for e, n, there in (
            (1000, 6520, True),
            (440, 6180, True),
            (1180, 6160, True),
            (640, 6860, False),
            (380, 6340, False),
        ):
            with self.subTest(e=e, n=n):
                self.assertEqual(france.block_name(e, n) in blocks, there)

    def test_mountain_blocks_have_their_terrain(self):
        # 762 a block without the cells under it would have photos and no heights
        cells = set(france.cell_names())
        # the centres of mont blanc's and the vignemale's blocks in EPSG:3035
        for x, y in ((4086957, 2525432), (3498526, 2239456)):
            with self.subTest(x=x, y=y):
                self.assertIn(grid50.cell_name("FR_LIDARHD", y // 50_000 * 50_000, x // 50_000 * 50_000), cells)


class Read(unittest.TestCase):
    def test_names_itself(self):
        # 762 IGN answers 403 to urllib's own client name
        seen = []

        def opener(req, timeout):
            seen.append(req.get_header("User-agent"))
            return Answer(b"ok")

        self.assertEqual(france.read("http://x", opener=opener), b"ok")
        self.assertEqual(seen, [france.UA])

    def test_retries_a_drop_and_a_wrong_answer(self):
        # 762 a dropped connection and an XML error are both asked again
        answers = [OSError("reset"), b"<ServiceException/>", b"II*\x00"]

        def opener(_req, timeout):
            got = answers.pop(0)
            if isinstance(got, Exception):
                raise got
            return Answer(got)

        got = france.read("http://x", lambda b: b[:4] in france._TIFF, opener, lambda s: None)
        self.assertEqual((got, answers), (b"II*\x00", []))

    def test_gives_up(self):
        # 762 an answer that never comes right stops the build after TRIES, saying what came
        calls = []

        def opener(_req, timeout):
            calls.append(1)
            return Answer(b"<error/>")

        with self.assertRaisesRegex(SystemExit, "<error/>"):
            france.read("http://x", lambda b: False, opener, lambda s: None)
        self.assertEqual(len(calls), france.TRIES)

    def test_whole(self):
        # 762 a picture cut short is no picture
        good = france.whole(10, 3, 1)
        self.assertTrue(good(b"II*\x00" + bytes(300)))
        self.assertFalse(good(b"II*\x00" + bytes(200)))
        self.assertFalse(good(b"<ServiceExceptionReport>" + bytes(300)))


class Terrain(unittest.TestCase):
    def setUp(self):
        self.work = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.work)

    def test_tiles_by_their_south_west_corner(self):
        # 762 the index names the north-west corner; overseas tiles share the numbers, not the system
        got = france.tiles((0, 0, 1, 1), lambda url, good: index("0371-6389", "1002-6540"))
        self.assertEqual(got, {(371, 6388), (1002, 6539)})
        self.assertEqual(france.tiles((0, 0, 1, 1), lambda url, good: index("0371-2389", system="RGR92UTM40S")), set())

    def test_tiles_page_after_page(self):
        # 762 a full page has another after it, and an exactly full last one an empty one
        pages = {0: ("0001-0002", "0002-0002"), 2: ("0003-0002", "0004-0002"), 4: ()}
        starts = []
        self.addCleanup(setattr, france, "PAGE", france.PAGE)
        france.PAGE = 2

        def fetch(url, good):
            starts.append(int(query(url)["STARTINDEX"]))
            return index(*pages[starts[-1]])

        self.assertEqual(len(france.tiles((1, 2, 3, 4), fetch)), 4)
        self.assertEqual(starts, [0, 2, 4])
        self.assertEqual(query(france.index_url((1, 2, 3, 4), 0))["CQL_FILTER"], "BBOX(geom,1,2,3,4,'EPSG:2154')")

    def test_squares(self):
        # 762 four tiles of one square are asked once, a lone tile brings its square
        self.assertEqual(france.squares({(10, 20), (11, 20), (10, 21), (11, 21), (13, 23)}), [(10, 20), (12, 22)])
        self.assertEqual(france.squares(set()), [])

    def test_native_grid(self):
        # 762 half-metre pixels on IGN's own quarter-metre edge, so nothing is resampled there
        q = query(france.terrain_url(980, 6538))
        self.assertEqual(q["BBOX"], "979999.75,6538000.25,981999.75,6540000.25")
        self.assertEqual((q["WIDTH"], q["HEIGHT"], q["CRS"]), ("4000", "4000", "EPSG:2154"))

    def build(self, tiles):
        net, asked = Net(), []

        def fetch(url, good):
            if "GetFeature" in url:
                return index(*tiles)
            asked.append(query(url)["BBOX"])
            return b"II*\x00"

        dest = france.build_cell(CELL, self.work, net, fetch, lambda n, e, epsg: (n, e, epsg, 0))
        return net, asked, dest

    def test_a_cell_is_warped_from_its_squares(self):
        # 762 one request a square, the cell's own grid at 1 m, nothing left on the disk but it
        net, asked, dest = self.build(("1002-6537", "1003-6537", "1004-6539"))
        self.assertEqual(len(asked), 2)
        self.assertEqual(net.warped[1:], (2500000, 4050000, 1, None))
        self.assertEqual(len(net.listed), 2)
        self.assertEqual(dest, os.path.join(self.work, CELL))
        self.assertEqual(os.listdir(os.path.join(self.work, "squares")), [])

    def test_a_cell_without_tiles_stops(self):
        # 762 a cell of the list the index no longer knows is an error, not an empty file
        with self.assertRaisesRegex(SystemExit, "no LiDAR HD tile"):
            self.build(())
        self.assertEqual(os.listdir(self.work), [])


class Photos(unittest.TestCase):
    def setUp(self):
        self.work = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.work)

    def test_url(self):
        # 762 a square kilometre at 20 cm, from the layer that has it: the plain one is 50 cm
        q = query(france.photo_url(998, 6538))
        self.assertEqual(q["LAYERS"], "HR.ORTHOIMAGERY.ORTHOPHOTOS")
        self.assertEqual((q["BBOX"], q["WIDTH"]), ("998000,6538000,999000,6539000", "5000"))

    def test_blank(self):
        # 762 white all over is beyond the border; one other pixel makes it a photo
        head, white = bytes(1024), b"\xff" * 3000
        self.assertTrue(france.blank(head + white + head))
        self.assertFalse(france.blank(head + white + b"\xfe" + white + head))

    def test_a_block_of_white_stops(self):
        # 762 a block with no photo at all is an error
        with self.assertRaisesRegex(SystemExit, "no photo"):
            france.build_block(BLOCK, self.work, Net(), lambda url, good: b"\xff" * 4096)

    def test_a_wrong_name_stops(self):
        # 762 only the blocks' own names are built
        for name in ("", "BDORTHO_20cm_E100_N6540.tif", CELL):
            with self.subTest(name), self.assertRaises(SystemExit):
                france.build_block(name, self.work, Net(), None)

    def test_a_block_asks_each_kilometre(self):
        # 762 400 squares are asked, the white ones left out of the mosaic
        net, asked = Net(), []

        def fetch(url, good):
            asked.append(query(url)["BBOX"])
            return b"\xff" * 4096 if asked[-1].startswith("1000000,") else bytes(4096)

        france.build_block(BLOCK, self.work, net, fetch)
        self.assertEqual((len(asked), len(set(asked)), len(net.listed)), (400, 400, 380))
        self.assertEqual(os.listdir(os.path.join(self.work, "photos")), [])

    @needs_cmd("gdal_create", "gdal_translate", "gdalbuildvrt", "nearblack")
    def test_snow_stays_and_the_border_is_masked(self):
        # 762 IGN's nodata of 255 hid the photo under its own mask; white inside a photo is snow
        for name, value in (("BLOCK_KM", 1), ("IMAGE_RES", 10)):
            self.addCleanup(setattr, france, name, getattr(france, name))
            setattr(france, name, value)
        grid = [[60] * 100 for _ in range(100)]
        for y in range(100):
            for x in range(100):
                if x >= 70 or (20 <= x < 40 and 20 <= y < 40):
                    grid[y][x] = 255
        pgm, tif = os.path.join(self.work, "a.ppm"), os.path.join(self.work, "a.tif")
        with open(pgm, "wb") as f:
            f.write(b"P6 100 100 255\n" + bytes(v for row in grid for v in row for _ in range(3)))
        subprocess.run(
            ["gdal_translate", "-q", "-a_nodata", "255", "-a_srs", "EPSG:2154",
             "-a_ullr", "1000000", "6541000", "1001000", "6540000", pgm, tif],
            check=True, capture_output=True,
        )  # fmt: skip
        with open(tif, "rb") as f:
            body = f.read()
        dest = france.build_block(BLOCK, self.work, raw, lambda url, good: body)
        mask = os.path.join(self.work, "m.pgm")
        subprocess.run(["gdal_translate", "-q", "-of", "PNM", "-b", "mask", dest, mask], check=True)
        with open(mask, "rb") as f:
            seen = f.read()[-10_000:]
        self.assertEqual({seen[y * 100 + x] for y in range(100) for x in range(70)}, {255})
        self.assertEqual({seen[y * 100 + x] for y in range(100) for x in range(70, 100)}, {0})


class Sources(unittest.TestCase):
    def test_sources(self):
        # 762 both are built, so both are a `grid` the workflow installs GDAL for
        cell, block = raw.source_or_die("france-grid"), raw.source_or_die("france-aerial")
        self.assertEqual((cell.kind, cell.country, cell.path), ("lidar", "France", ("LiDAR HD 1 m grid",)))
        self.assertEqual((block.kind, block.country, block.path), ("aerial", "France", ("BD ORTHO 20 cm",)))
        self.assertTrue(cell.build and block.build and cell.label.endswith("grid") and block.label.endswith("grid"))


if __name__ == "__main__":
    unittest.main()
