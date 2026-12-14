import unittest

from load import worker

austria = worker("drive/austria.py", name="drive_austria")


class Tiles(unittest.TestCase):
    def test_fifty_five_distinct_tiles(self):
        # 682 BEV publishes 55 tiles of 50 km; a lost or doubled cell would skip or copy twice
        self.assertEqual(len(austria.TILES), 55)
        self.assertEqual(len(set(austria.TILES)), 55)

    def test_tile_url(self):
        # 682 BEV's download path carries the release date before the tile's name
        self.assertEqual(
            austria.tile_url("20250915", austria.TILES[0]),
            "https://data.bev.gv.at/download/ALS/DTM/20250915/ALS_DTM_CRS3035RES50000mN2550000E4650000.tif",
        )

    def test_files(self):
        # 687 the adapter hands the engine every tile with its address, in a fixed order
        files = austria.files("20250915")
        self.assertEqual([n for n, _ in files], list(austria.TILES))
        self.assertEqual(files[3][1], austria.tile_url("20250915", austria.TILES[3]))


if __name__ == "__main__":
    unittest.main()
