import hashlib
import os
import shutil
import tempfile
import unittest

from load import worker

raw = worker("drive/raw.py", name="drive_raw")
grid50 = worker("drive/grid50.py", name="drive_grid50")
bavaria = worker("drive/bavaria.py", name="drive_bavaria")

CELL = grid50.cell_name("DE_DGM1", 2700000, 4400000)
BASE = "https://download1.bayernwolke.de/a/dgm/dgm1"
BODY = b"dgm1"


def metalink(*tiles, sha=hashlib.sha256(BODY).hexdigest()):
    files = "".join(
        f'<file name="{t}.tif"><size>{len(BODY)}</size><hash type="sha-256">{sha}</hash>'
        f"<url>{BASE}/{t}.tif</url><url>https://download2.bayernwolke.de/a/dgm/dgm1/{t}.tif</url></file>"
        for t in tiles
    )
    return f'<?xml version="1.0"?><metalink xmlns="urn:ietf:params:xml:ns:metalink">{files}</metalink>'


class Answer:
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def read(self):
        return "höhe".encode()


class Net:
    """The builder's tools, only written down."""

    def __init__(self, body=BODY):
        self.body, self.fetched, self.ran, self.warped = body, [], [], None

    def log(self, line):
        pass

    def fetch(self, url, dest, size):
        self.fetched.append((url, size))
        with open(dest, "wb") as f:
            f.write(self.body)

    def run(self, cmd):
        self.ran.append(cmd)
        with open(cmd[-1], "w") as f:
            f.write("<VRTDataset/>")

    def warp_cell(self, parts, dest, n, e, res, epsg):
        with open(parts[0]) as f:
            self.vrt = f.read()
        self.warped = ([os.path.basename(p) for p in parts], n, e, res, epsg)
        with open(dest, "wb"):
            pass
        return dest


class Bavaria(unittest.TestCase):
    def setUp(self):
        self.work = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.work)
        self.addCleanup(setattr, bavaria, "MIN_TILES", bavaria.MIN_TILES)
        bavaria.MIN_TILES = 1

    def test_cells(self):
        # 783 the cells of the ten DE-BY avalanche regions, each once, on the shared grid
        names = bavaria.cell_names()
        self.assertEqual((len(names), len(set(names))), (9, 9))
        self.assertTrue(all(grid50.parse(n)[0] == "DE_DGM1" for n in names))
        # zugspitze, watzmann and the allgäu alps are in; munich isn't
        for place, n, e, there in (
            ("zugspitze", 2700000, 4400000, True),
            ("watzmann", 2700000, 4500000, True),
            ("allgäu", 2700000, 4300000, True),
            ("munich", 2750000, 4400000, False),
        ):
            with self.subTest(place):
                self.assertEqual(grid50.cell_name("DE_DGM1", n, e) in names, there)

    def test_the_source_is_a_grid_under_germany(self):
        # 783 the dropdown's label reaches the builder, and its cells go to Germany/DGM1 1 m grid
        src = raw.source_or_die("Germany, Bavarian Alps · LDBV DGM1 → 1 m grid")
        self.assertEqual(
            (src.key, src.country, src.path, src.build),
            ("bavaria-grid", "Germany", ("DGM1 1 m grid",), bavaria.build_cell),
        )
        self.assertEqual([n for n, _ in src.files()], bavaria.cell_names())

    def test_tiles(self):
        # 783 the name is the lower-left corner in km; size, sha256 and the first mirror are taken
        got = bavaria.tiles(metalink("650_5260"))
        self.assertEqual(
            got,
            [
                {
                    "name": "650_5260.tif",
                    "url": f"{BASE}/650_5260.tif",
                    "size": len(BODY),
                    "sha256": hashlib.sha256(BODY).hexdigest(),
                    "box": (650000, 5260000, 651000, 5261000),
                }
            ],
        )

    def test_a_short_metalink_stops(self):
        # 783 a list cut short would leave holes in the cells
        bavaria.MIN_TILES = 2
        self.assertEqual(len(bavaria.tiles(metalink("1_1", "1_2"))), 2)
        for text in (metalink("1_1"), metalink()):
            with self.subTest(text), self.assertRaisesRegex(SystemExit, "at least 2"):
                bavaria.tiles(text)

    def test_read_retries_then_gives_up(self):
        # 783 a dropped connection is asked again, TRIES times at most
        drops = [OSError("reset")]

        def opener(url, timeout):
            if drops:
                raise drops.pop()
            return Answer()

        self.assertEqual(bavaria.read("http://x", opener, lambda s: None), "höhe")
        calls = []

        def dead(url, timeout):
            calls.append(url)
            raise OSError("reset")

        with self.assertRaises(SystemExit):
            bavaria.read("http://x", dead, lambda s: None)
        self.assertEqual(len(calls), bavaria.TRIES)

    def test_a_cell_is_warped_from_the_tiles_touching_it(self):
        # 783 tiles inside or across the edge count, one only meeting it doesn't; all go in one vrt
        net = Net()
        text = metalink("650_5260", "651_5260", "652_5260", "700_5300")
        box = (650500, 5260000, 652000, 5261000)
        dest = bavaria.build_cell(CELL, self.work, net, lambda url: text, lambda n, e, epsg: box)
        self.assertEqual(sorted(u for u, _ in net.fetched), [f"{BASE}/650_5260.tif", f"{BASE}/651_5260.tif"])
        self.assertEqual(net.ran[0][:2], ["gdalbuildvrt", "-q"])
        self.assertEqual(net.warped, (["dgm1.vrt"], 2700000, 4400000, 1, 25832))
        self.assertEqual(net.vrt, "<VRTDataset/>")
        self.assertEqual(dest, os.path.join(self.work, CELL))
        self.assertEqual(os.listdir(os.path.join(self.work, "dgm1")), [])
        self.assertEqual(sorted(os.listdir(self.work)), sorted(["dgm1", CELL]))

    def test_a_tile_with_the_wrong_sha256_stops_the_cell(self):
        # 783 a tile of the right size but other bytes isn't warped in
        net = Net(body=b"DGM1")
        with self.assertRaisesRegex(RuntimeError, "sha256"):
            bavaria.build_cell(
                CELL,
                self.work,
                net,
                lambda url: metalink("650_5260"),
                lambda n, e, epsg: (650000, 5260000, 651000, 5261000),
            )
        self.assertIsNone(net.warped)
        self.assertEqual(os.listdir(os.path.join(self.work, "dgm1")), [])

    def test_a_cell_without_tiles_stops(self):
        # 783 a cell the list names but no tile reaches is an error, not an empty cell
        with self.assertRaisesRegex(SystemExit, "no DGM1 tile"):
            bavaria.build_cell(
                CELL, self.work, Net(), lambda url: metalink("700_5300"), lambda n, e, epsg: (0, 0, 1, 1)
            )


DOP_BLOCK = "DE_DOP20_E650_N5260.tif"


def dop_metalink(*tiles, sha=hashlib.sha256(BODY).hexdigest()):
    files = "".join(
        f'<file name="{t}.tif"><size>{len(BODY)}</size><hash type="sha-256">{sha}</hash>'
        f"<url>https://download1.bayernwolke.de/a/dop20/data/{t}.tif</url></file>"
        for t in tiles
    )
    return f'<?xml version="1.0"?><metalink xmlns="urn:ietf:params:xml:ns:metalink">{files}</metalink>'


class Photos(unittest.TestCase):
    def setUp(self):
        self.work = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.work)
        self.floor, bavaria.MIN_DOP_TILES = bavaria.MIN_DOP_TILES, 1
        self.addCleanup(setattr, bavaria, "MIN_DOP_TILES", self.floor)

    def test_a_tiles_name_is_its_zone_and_corner(self):
        # 851 32650_5261 is zone 32, km 650 east and 5261 north, one km a side
        got = bavaria.dop_tiles([dop_metalink("32650_5261", "dop_readme")])
        self.assertEqual(
            [(t["name"], t["box"]) for t in got], [("32650_5261.tif", (650_000, 5_261_000, 651_000, 5_262_000))]
        )

    def test_a_tile_in_both_districts_is_listed_once(self):
        # 851 Oberbayern and Schwaben share border tiles, which a block must not fetch twice
        got = bavaria.dop_tiles([dop_metalink("32650_5261"), dop_metalink("32650_5261", "32651_5261")])
        self.assertEqual([t["name"] for t in got], ["32650_5261.tif", "32651_5261.tif"])

    def test_a_short_list_stops(self):
        # 851 a list cut short would leave holes in the Alps nobody sees
        bavaria.MIN_DOP_TILES = self.floor
        with self.assertRaises(SystemExit):
            bavaria.dop_tiles([dop_metalink("32650_5261")])

    def test_blocks_are_10_km_named_by_their_corner(self):
        # 851 the name gives the south-west corner in km of EPSG:25832
        self.assertEqual(bavaria.dop_block_box(DOP_BLOCK), (650_000, 5_260_000, 660_000, 5_270_000))
        names = [n for n, _ in bavaria.dop_block_files()]
        self.assertEqual(len(names), 93)
        self.assertIn(DOP_BLOCK, names)
        self.assertEqual(names, sorted(set(names)))
        for bad in ("DE_DOP20_E650.tif", "DE_DGM1_E650_N5260.tif", DOP_BLOCK + ".part"):
            with self.subTest(bad), self.assertRaises(SystemExit):
                bavaria.dop_block_box(bad)

    def test_a_block_takes_only_its_own_tiles_checked_by_sha256(self):
        # 851 a tile just past the block's edge belongs to the next block
        net = Net()
        lists = [dop_metalink("32650_5260", "32659_5269", "32660_5260", "32649_5265")]
        dest = bavaria.build_dop_block(DOP_BLOCK, self.work, net, lambda url: lists[0])
        self.assertEqual(sorted(u.rsplit("/", 1)[1] for u, _ in net.fetched), ["32650_5260.tif", "32659_5269.tif"])
        self.assertEqual([c[0] for c in net.ran], ["gdalbuildvrt", "gdal_translate"])
        self.assertIn("-addalpha", net.ran[0])
        self.assertIn("COMPRESS=JPEG", net.ran[1])
        self.assertEqual(dest, os.path.join(self.work, DOP_BLOCK))
        self.assertEqual(os.listdir(self.work), [DOP_BLOCK])

    def test_a_tile_whose_sha256_differs_stops_the_block(self):
        # 851 a swapped tile would go to Drive as if it were the state's
        net = Net(body=b"other")
        with self.assertRaises(RuntimeError):
            bavaria.build_dop_block(DOP_BLOCK, self.work, net, lambda url: dop_metalink("32650_5260"))

    def test_a_block_without_tiles_stops(self):
        # 851 an empty block would go to Drive as a photo of nothing
        with self.assertRaises(SystemExit):
            bavaria.build_dop_block(DOP_BLOCK, self.work, Net(), lambda url: dop_metalink("32700_5300"))

    def test_the_photos_are_an_aerial_source_beside_the_terrain(self):
        # 851 the blocks go under the aerial root, on split runners, offered by both workflows
        src = raw.source_or_die("bavaria-aerial")
        self.assertEqual((src.kind, src.country, src.path), ("aerial", "Germany", ("DOP20 20 cm",)))
        self.assertIs(src.build, bavaria.build_dop_block)
        self.assertTrue(src.label.endswith("grid"))
        for name in ("lidar-aerial-drive.yml", "lidar-aerial-check.yml"):
            path = os.path.join(os.path.dirname(__file__), "..", "..", ".github", "workflows", name)
            with open(path, encoding="utf-8") as f:
                self.assertIn(f'- "{src.label}"', f.read(), name)


if __name__ == "__main__":
    unittest.main()
