import os
import shutil
import tempfile
import unittest

from load import worker

raw = worker("drive/raw.py", name="drive_raw")
grid50 = worker("drive/grid50.py", name="drive_grid50")
norway = worker("drive/norway.py", name="drive_norway")

CELL = norway.cell_names()[0]
# the 50 km cell each lies in, and whether it is a mountain one
PLACES = (
    ("galdhøpiggen", 4250000, 4200000, True),
    ("lyngen", 5150000, 4700000, True),
    ("lofoten", 5000000, 4450000, True),
    ("oslo", 4050000, 4350000, False),
    ("vardø", 5350000, 5100000, False),
)
BASE = "https://nedlasting.geonorge.no/hoydedata/DTM1"


def feed(*names):
    return "".join(
        f"<entry><id>https://nedlasting.geonorge.no/geonorge/ATOM/hoydedata/DTM1/{n}.tif</id>"
        f'<link href="{BASE}/{n}.tif" rel="section" length="5"/></entry>\n'
        for n in names
    )


class Answer:
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def read(self):
        return "høyde".encode()


class Net:
    """The builder's tools, only written down."""

    def __init__(self):
        self.fetched, self.warped = [], None

    def log(self, line):
        pass

    def remote_size(self, url):
        return 7

    def fetch(self, url, dest, size):
        self.fetched.append((url, size))
        with open(dest, "wb"):
            pass

    def warp_cell(self, parts, dest, n, e, res, epsg):
        self.warped = ([os.path.basename(p) for p in parts], n, e, res, epsg)
        with open(dest, "wb"):
            pass
        return dest


class Norway(unittest.TestCase):
    def setUp(self):
        self.work = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.work)
        self.addCleanup(setattr, norway, "MIN_TILES", norway.MIN_TILES)
        norway.MIN_TILES = 1

    def test_cells(self):
        # 762 each cell once, on the shared grid
        names = norway.cell_names()
        self.assertEqual((len(names), len(set(names))), (154, 154))
        self.assertTrue(all(grid50.parse(n)[0] == "NO_DTM1" for n in names))

    def test_only_mountains(self):
        # 768 galdhøpiggen, the lyngen alps and lofoten are in; oslo and the varanger coast aren't
        names = norway.cell_names()
        for place, n, e, there in PLACES:
            with self.subTest(place):
                self.assertEqual(grid50.cell_name("NO_DTM1", n, e) in names, there)

    def test_tile_box(self):
        # 762 the corner is the real file's; the entry's id is no download and isn't taken
        got = norway.tiles(feed("33-107-122"))
        self.assertEqual(got, {f"{BASE}/33-107-122.tif": (5425, 6755995, 20435, 6771005)})

    def test_a_short_feed_stops(self):
        # 762 a feed cut short would leave holes in the cells
        norway.MIN_TILES = 3
        self.assertEqual(len(norway.tiles(feed("33-1-1", "33-1-2", "33-1-3"))), 3)
        for text in (feed("33-1-1", "33-1-2"), ""):
            with self.subTest(text), self.assertRaisesRegex(SystemExit, "at least 3"):
                norway.tiles(text)

    def test_read_retries_then_gives_up(self):
        # 762 a dropped connection is asked again, TRIES times at most
        drops = [OSError("reset")]

        def opener(url, timeout):
            if drops:
                raise drops.pop()
            return Answer()

        self.assertEqual(norway.read("http://x", opener, lambda s: None), "høyde")
        calls = []

        def dead(url, timeout):
            calls.append(url)
            raise OSError("reset")

        with self.assertRaises(SystemExit):
            norway.read("http://x", dead, lambda s: None)
        self.assertEqual(len(calls), norway.TRIES)

    def test_a_cell_is_warped_from_the_tiles_touching_it(self):
        # 762 the neighbours count, a tile only meeting the edge or away doesn't; sizes are the server's
        net = Net()
        text = feed("33-107-122", "33-108-122", "33-109-122", "33-150-122")
        box = (6000, 6756000, 35425, 6770000)
        dest = norway.build_cell(CELL, self.work, net, lambda url: text, lambda n, e, epsg: box)
        _prefix, n, e = grid50.parse(CELL)
        self.assertEqual(net.warped, (["33-107-122.tif", "33-108-122.tif"], n, e, 1, 25833))
        self.assertEqual({size for _url, size in net.fetched}, {7})
        self.assertEqual(dest, os.path.join(self.work, CELL))
        self.assertEqual(os.listdir(os.path.join(self.work, "dtm1")), [])

    def test_a_cell_without_tiles_stops(self):
        # 762 a cell of the list the feed no longer covers is an error, not an empty file
        with self.assertRaisesRegex(SystemExit, "no DTM1 tile"):
            norway.build_cell(CELL, self.work, Net(), lambda url: feed("33-1-1"), lambda n, e, epsg: (0, 0, 1, 1))

    def test_source(self):
        # 762 built, so a `grid` the workflow installs GDAL for
        source = raw.source_or_die("norway-grid")
        self.assertEqual((source.kind, source.country, source.path), ("lidar", "Norway", ("DTM1 1 m grid",)))
        self.assertTrue(source.build and source.label.endswith("grid"))


if __name__ == "__main__":
    unittest.main()
