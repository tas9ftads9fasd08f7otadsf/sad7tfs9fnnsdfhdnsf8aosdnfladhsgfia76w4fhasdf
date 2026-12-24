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


if __name__ == "__main__":
    unittest.main()
