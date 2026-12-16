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


class Ortho(unittest.TestCase):
    def test_thirty_two_blocks_once(self):
        # 710 BEV's coverage table has 32 blocks; a doubled one would copy twice, a lost one leave a hole
        names = [n for n, _ in austria.ortho_files()]
        self.assertEqual(len(names), 32)
        self.assertEqual(len(set(names)), 32)

    def test_url_ends_with_name(self):
        # 710 each mosaic is fetched from its release folder under the name it gets on Drive
        for name, url in austria.ortho_files():
            with self.subTest(name=name):
                self.assertRegex(name, r"^20\d{5}_Mosaik_RGB\.tif$")
                self.assertRegex(url, r"^https://data\.bev\.gv\.at/download/DOP/\d{8}/")
                self.assertTrue(url.endswith("/" + name))

    def test_first_and_last(self):
        # 710 the oldest flight first, Wien's 2024 flight last, as BEV's download paths name them
        files = austria.ortho_files()
        self.assertEqual(files[0][1], "https://data.bev.gv.at/download/DOP/20221027/2021160_Mosaik_RGB.tif")
        self.assertEqual(files[-1][0], "2024470_Mosaik_RGB.tif")


if __name__ == "__main__":
    unittest.main()
