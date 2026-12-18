import re
import unittest
from pathlib import Path

WF = Path(__file__).resolve().parents[2] / ".github/workflows/dem-layers.yml"


def setting(name):
    m = re.search(rf'^\s*{name}:\s*"?([^"\s#]+)"?', WF.read_text(), re.M)
    return m.group(1) if m else None


class AngularRocks(unittest.TestCase):
    def test_walls_are_simplified_not_rounded(self):
        # 725 Mapy's rock walls are angular: rounding off, a 1.5 m simplification
        self.assertEqual(setting("ROCK_SMOOTH"), "0")
        self.assertEqual(float(setting("ROCK_SIMPLIFY")), 1.5)

    def test_simplification_is_neither_stairs_nor_crude(self):
        # 725 under 1 m the grid's stairs stay; from 3 m the walls turn crude polygons
        self.assertGreaterEqual(float(setting("ROCK_SIMPLIFY")), 1.0)
        self.assertLess(float(setting("ROCK_SIMPLIFY")), 3.0)

    def test_stored_rounded_rocks_are_not_reused(self):
        # 725 the stored asset's name has no shape settings, only the algorithm version
        self.assertGreaterEqual(int(setting("ROCK_ALGO").lstrip("v")), 6)


if __name__ == "__main__":
    unittest.main()
