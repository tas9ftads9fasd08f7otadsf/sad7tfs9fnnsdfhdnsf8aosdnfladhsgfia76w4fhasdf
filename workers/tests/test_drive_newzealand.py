import unittest

from load import worker

raw = worker("drive/raw.py", name="drive_raw")
newzealand = worker("drive/newzealand.py", name="drive_newzealand")
dmr5 = worker("drive/dmr5.py", name="drive_dmr5")


class NewZealand(unittest.TestCase):
    def test_sheets(self):
        # 784 the 66 sheets the avalanche regions touch, each once, the southern alps' among them
        files = newzealand.files()
        self.assertEqual((len(files), len({n for n, _ in files})), (66, 66))
        names = {n for n, _ in files}
        for sheet in ("BX15", "CC11"):
            with self.subTest(sheet):
                self.assertIn(f"NZ_DEM1_{sheet}.tif", names)
        # auckland's sheet has no avalanche region
        self.assertNotIn("NZ_DEM1_BA31.tif", names)

    def test_a_sheet_keeps_linz_name_behind_the_prefix(self):
        # 784 the bucket's .tiff goes to Drive as .tif with the prefix the builds read by
        self.assertIn(
            (
                "NZ_DEM1_BX15.tif",
                "https://nz-elevation.s3.ap-southeast-2.amazonaws.com/new-zealand/new-zealand/dem_1m/2193/BX15.tiff",
            ),
            newzealand.files(),
        )

    def test_the_source_streams_to_new_zealand(self):
        # 784 the dropdown's label reaches it; sheets stream past the disk, nothing is built
        src = raw.source_or_die("New Zealand mountains · LINZ LiDAR 1 m DEM")
        self.assertEqual(
            (src.key, src.country, src.path, src.build), ("new-zealand", "New Zealand", ("LiDAR 1 m DEM",), None)
        )
        self.assertGreater(src.stream_bytes, src.largest)
        self.assertEqual(src.files(), newzealand.files())

    def test_the_model_reads_the_sheets_in_nztm(self):
        # 784 a tiled model off the 50 km grid: LINZ's own CRS, every sheet, its own folder
        m = dmr5.MODELS["nzdem"]
        self.assertEqual(
            (m.epsg, m.heights, m.tile_prefix, m.tiles),
            (2193, "orthometric", newzealand.PREFIX, len(newzealand.SHEETS)),
        )
        self.assertEqual((m.place, m.env), ((dmr5.ROOT_ID, ("New Zealand", "LiDAR 1 m DEM")), "NZDEM_FOLDER"))
        self.assertEqual(dmr5.use_model("nzdem").epsg, dmr5.SRC_EPSG)
        dmr5.use_model("dmr5")


if __name__ == "__main__":
    unittest.main()
