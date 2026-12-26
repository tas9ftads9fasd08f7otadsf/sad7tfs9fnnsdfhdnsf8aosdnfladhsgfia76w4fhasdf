"""The Czech grid run by the real PDAL on made-up points (`check-pdal.yml`): `python3 workers/tests/pdal_czech.py`."""

import json
import os
import shutil
import subprocess
import tempfile
import unittest
import zipfile
from unittest import mock

from load import worker

czech = worker("drive/czech.py")
raw = worker("drive/raw.py")

# two blocks of 100 m, and the sheets that hold each one's points
SHEETS = ("500_5480", "502_5480")
BLOCKS = [(500_900, 5_481_000, 501_000, 5_481_100), (503_000, 5_481_000, 503_100, 5_481_100)]


def ground(block, step):
    """Points every `step` metres over a block, on a slope."""
    x0, y0, x1, y1 = block
    return [(x, y, 200 + (x - x0) / 10) for x in range(x0 + 1, x1, step) for y in range(y0 + 1, y1, step)]


def sheet(points, path):
    """The points as a compressed LAS file, written by PDAL as ČÚZK's sheets are read by it."""
    text = f"{path}.txt"
    with open(text, "w") as f:
        f.write("X,Y,Z\n" + "".join(f"{x},{y},{z}\n" for x, y, z in points))
    stages = [
        {"type": "readers.text", "filename": text},
        {"type": "writers.las", "filename": path, "compression": "laszip", "a_srs": f"EPSG:{czech.SRC_EPSG}"},
    ]
    subprocess.run(["pdal", "pipeline", "--stdin"], input=json.dumps(stages), text=True, check=True)


def highest(raster):
    """A raster's highest value; one of holes alone has the nodata."""
    stages = [
        {"type": "readers.gdal", "filename": raster, "header": "Z"},
        {"type": "filters.stats", "dimensions": "Z"},
        {"type": "writers.null"},
    ]
    meta = f"{raster}.meta"
    command = ["pdal", "pipeline", "--stdin", "--metadata", meta]
    subprocess.run(command, input=json.dumps(stages), text=True, check=True)
    with open(meta) as f:
        return json.load(f)["stages"]["filters.stats"]["statistic"][0]["maximum"]


class Net:
    """`raw.py`'s side of a build: PDAL for real, the download and the warp made up."""

    def __init__(self, points):
        self.points, self.warped, self.said, self.highest = points, [], [], {}

    run = staticmethod(raw.run)

    def remote_size(self, url):
        return 1

    def fetch(self, url, path, size):
        name = os.path.basename(path).removesuffix(".zip")
        laz = path.replace(".zip", ".laz")
        sheet(self.points[SHEETS.index(name)], laz)
        with zipfile.ZipFile(path, "w") as z:
            z.write(laz, f"{name}.laz")

    def warp_cell(self, parts, *_):
        self.warped = [os.path.basename(p) for p in parts]
        self.highest = {os.path.basename(p): highest(p) for p in parts}

    def log(self, message):
        self.said.append(message)
        print(message, flush=True)


# outside both blocks, so the sheet is a file with a point and the crop is empty
FAR = [(501_900, 5_480_100, 200.0)]


class Points(unittest.TestCase):
    def setUp(self):
        self.work = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.work)

    def count(self, points):
        laz = os.path.join(self.work, "sheet.laz")
        sheet(points, laz)
        stages = czech.pipeline([laz], BLOCKS[0], os.path.join(self.work, "out.tif"))
        return czech.points_in(stages, os.path.join(self.work, "spec.json"), Net([]))

    # 820 a wrong key in PDAL's answer would read as no point, and every failure as a thin border
    def test_the_count_is_the_crops(self):
        dense = ground(BLOCKS[0], 5)
        self.assertEqual(len(dense), 400)
        self.assertEqual(self.count(dense), 400)
        self.assertEqual(self.count(dense + FAR), 400, "a point beyond the overlap is not the block's")

    # 820
    def test_few_and_none(self):
        self.assertEqual(self.count(ground(BLOCKS[0], 5)[:3] + FAR), 3)
        self.assertEqual(self.count(FAR), 0)


class Cell(unittest.TestCase):
    def build(self, first, blocked=False):
        """A cell whose first block has the points `first`; `blocked` gives its raster no place."""
        net = Net([first, ground(BLOCKS[1], 5)])
        with (
            tempfile.TemporaryDirectory() as work,
            mock.patch.object(czech.grid50, "envelope", return_value=(500_000, 5_480_000, 504_000, 5_482_000)),
            mock.patch.object(czech, "read_feed", return_value=""),
            mock.patch.object(czech, "sheets_in", return_value=list(SHEETS)),
            mock.patch.object(czech, "blocks", return_value=BLOCKS),
        ):
            if blocked:
                os.makedirs(os.path.join(work, "block-0.tif", "in-the-way"))
            czech.build_cell(czech.cell_names()[0], work, net)
        return net

    # 820
    def test_enough_points_make_a_raster(self):
        net = self.build(ground(BLOCKS[0], 5))
        self.assertEqual(net.warped, ["block-0.tif", "block-1.tif"])
        self.assertGreater(min(net.highest.values()), 200)

    # 820 PDAL makes two points a raster of holes and no fault: the warp paints nothing with it
    def test_too_few_points_give_no_height(self):
        net = self.build(ground(BLOCKS[0], 5)[:2] + FAR)
        self.assertEqual(net.highest["block-0.tif"], -9999)
        self.assertGreater(net.highest["block-1.tif"], 200)

    # 820 a block beyond the state has no raster at all, and says so
    def test_no_point_leaves_the_block_out(self):
        net = self.build(FAR)
        self.assertEqual(net.warped, ["block-1.tif"])
        self.assertTrue(any("block 0 has no point" in said for said in net.said), net.said)

    # 820 any other fault of a block full of points stops the cell before it is stored
    def test_a_fault_with_enough_points_stops_the_cell(self):
        with self.assertRaisesRegex(RuntimeError, "pdal failed"):
            self.build(ground(BLOCKS[0], 5), blocked=True)


if __name__ == "__main__":
    unittest.main(verbosity=2)
