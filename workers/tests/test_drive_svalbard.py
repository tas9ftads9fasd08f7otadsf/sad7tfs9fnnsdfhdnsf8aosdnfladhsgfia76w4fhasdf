import os
import unittest

from load import worker

raw = worker("drive/raw.py", name="drive_raw")
svalbard = worker("drive/svalbard.py", name="drive_svalbard")

BASE = "/kartdata/S0_Terrengmodell/Delmodell/"


def listing(*names):
    rows = "".join(f'<br> 12/1/2020  4:32 PM 1406128 <A HREF="{BASE}{n}">{n}</A>' for n in names)
    return f'<html><body><pre><A HREF="/kartdata/S0_Terrengmodell/">[To Parent Directory]</A>{rows}</pre></body></html>'


class Svalbard(unittest.TestCase):
    def setUp(self):
        self.floor, svalbard.MIN_ZIPS = svalbard.MIN_ZIPS, 1
        self.addCleanup(setattr, svalbard, "MIN_ZIPS", self.floor)

    def test_every_model_of_the_directory_is_copied_under_its_own_name(self):
        # 852 the 2 m, 2.5 m and 5 m models go as published; the coverage pictures stay behind
        page = listing(
            "NP_S0_DTM5_2010_13920_35.zip",
            "NP_S0_DTM2_5_2011_25162_33_Longyearbyenomr.zip",
            "Dekningsoversikt_CoverageIndex.png",
            "NP_S0_DTM2_2009_13819_33.zip",
        )
        got = svalbard.files(lambda url: page)
        self.assertEqual(
            [n for n, _ in got],
            [
                "NP_S0_DTM2_2009_13819_33.zip",
                "NP_S0_DTM2_5_2011_25162_33_Longyearbyenomr.zip",
                "NP_S0_DTM5_2010_13920_35.zip",
            ],
        )
        self.assertEqual(
            got[0][1],
            "https://publicdatasets.data.npolar.no/kartdata/S0_Terrengmodell/Delmodell/NP_S0_DTM2_2009_13819_33.zip",
        )

    def test_a_model_listed_twice_is_copied_once(self):
        # 852 a directory page repeating a row must not send a file to Drive twice
        got = svalbard.files(lambda url: listing("NP_S0_DTM5_2021_00000_33.zip", "NP_S0_DTM5_2021_00000_33.zip"))
        self.assertEqual(len(got), 1)

    def test_a_short_listing_stops(self):
        # 852 a cut page would leave most of Svalbard off Drive with every run green
        svalbard.MIN_ZIPS = self.floor
        with self.assertRaises(SystemExit):
            svalbard.files(lambda url: listing("NP_S0_DTM5_2021_00000_33.zip"))

    def test_the_source_copies_to_norway_and_both_workflows_offer_it(self):
        # 852 the ZIPs go beside Norway's terrain grid, copied as they are, nothing built
        src = raw.source_or_die("svalbard")
        self.assertEqual(
            (src.kind, src.country, src.path, src.build), ("lidar", "Norway", ("Svalbard DTM 2-5 m",), None)
        )
        self.assertIs(src.files, svalbard.files)
        for name in ("lidar-aerial-drive.yml", "lidar-aerial-check.yml"):
            path = os.path.join(os.path.dirname(__file__), "..", "..", ".github", "workflows", name)
            with open(path, encoding="utf-8") as f:
                self.assertIn(f'- "{src.label}"', f.read(), name)


if __name__ == "__main__":
    unittest.main()
