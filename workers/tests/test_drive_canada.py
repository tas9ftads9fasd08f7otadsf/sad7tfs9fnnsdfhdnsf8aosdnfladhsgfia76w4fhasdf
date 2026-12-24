import os
import tempfile
import unittest
from unittest import mock

from load import worker

raw = worker("drive/raw.py", name="drive_raw")
grid50 = worker("drive/grid50.py", name="drive_grid50")
canada = worker("drive/canada.py", name="drive_canada")
dmr5 = worker("drive/dmr5.py", name="drive_dmr5")


class Net:
    """The builder's tools, only written down."""

    def __init__(self):
        self.warped = None

    def log(self, line):
        pass

    def warp_cell(self, parts, dest, n, e, res, epsg, grid=3035):
        self.warped = (parts, os.path.basename(dest), n, e, res, epsg, grid)
        return dest


class Canada(unittest.TestCase):
    def test_cells(self):
        # 785 the cells where avalanche canada's regions have lidar, each once, in EPSG:3979
        names = canada.cell_names()
        self.assertEqual((len(names), len(set(names))), (131, 131))
        self.assertTrue(all(grid50.crs_of(n) == 3979 and grid50.parse(n)[0] == "CA_HRDEM" for n in names))

    def test_every_cell_lies_in_one_mosaic(self):
        # 785 the 500 km squares are named column_row from their corner; a cell never straddles two
        self.assertEqual(canada.mosaic_of(500000, -2000000), "2_4")
        self.assertEqual(canada.mosaic_of(950000, -1550000), "2_4")
        self.assertEqual(canada.mosaic_of(1000000, -1500000), "3_5")
        mosaics = {canada.mosaic_of(*grid50.parse(n)[1:]) for n in canada.cell_names()}
        self.assertLessEqual(
            mosaics, {"1_3", "1_4", "1_5", "1_6", "2_3", "2_4", "2_5", "3_3", "3_4", "10_3", "10_4", "11_4"}
        )

    def test_a_cell_is_cut_from_its_mosaic(self):
        # 785 the mosaic is read over http range where the cell lies, kept in its own crs at 1 m
        net, name = Net(), grid50.cell_name("CA_HRDEM", 650000, -1750000, 3979)
        with tempfile.TemporaryDirectory() as work, mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("GDAL_DISABLE_READDIR_ON_OPEN", None)
            canada.build_cell(name, work, net)
            self.assertEqual(os.environ["GDAL_DISABLE_READDIR_ON_OPEN"], "EMPTY_DIR")
        url = "https://canelevation-dem.s3.ca-central-1.amazonaws.com/hrdem-mosaic-1m/2_4-mosaic-1m-dtm.tif"
        self.assertEqual(net.warped, ([f"/vsicurl/{url}"], name, 650000, -1750000, 1, 3979, 3979))

    def test_a_european_cell_is_refused(self):
        # 785 a cell of the EPSG:3035 grid would be cut from the wrong place
        with self.assertRaisesRegex(SystemExit, "no EPSG:3979 cell"):
            canada.build_cell(grid50.cell_name("CA_HRDEM", 650000, -1750000), "/tmp", Net())

    def test_the_source_and_the_model(self):
        # 785 the dropdown's label reaches the builder; the builds read the cells in EPSG:3979
        src = raw.source_or_die("Canada · NRCan HRDEM → 1 m grid")
        self.assertEqual(
            (src.key, src.country, src.path, src.build),
            ("canada-grid", "Canada", ("HRDEM 1 m grid",), canada.build_cell),
        )
        self.assertEqual([n for n, _ in src.files()], canada.cell_names())
        m = dmr5.MODELS["cahrdem"]
        self.assertEqual((m.epsg, m.heights, m.tile_prefix, m.tiles), (3979, "orthometric", "CA_HRDEM_", 131))
        self.assertEqual((m.place, m.env), ((dmr5.ROOT_ID, ("Canada", "HRDEM 1 m grid")), "CAHRDEM_FOLDER"))


if __name__ == "__main__":
    unittest.main()
