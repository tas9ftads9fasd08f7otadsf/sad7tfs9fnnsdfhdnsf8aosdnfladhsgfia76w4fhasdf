import contextlib
import io
import os
import re
import subprocess
import tempfile
import unittest

from load import needs_cmd, worker

check = worker("terrain/check-heights.py")
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
KOSICE = {"name": "Kosice square", "lon": 21.2578, "lat": 48.7205, "height": 208}


class CheckHeights(unittest.TestCase):
    # 809 region heights were ellipsoidal, some 42 m high
    def test_an_ellipsoidal_height_is_a_miss(self):
        checked, missed = check.misses([KOSICE], lambda point: 248.0)
        self.assertEqual(checked, ["Kosice square"])
        self.assertIn("+40 m", missed[0])

    def test_the_height_above_the_sea_passes_up_to_the_tolerance(self):
        for height in (208.0, 218.0, 198.0):
            self.assertEqual(check.misses([KOSICE], lambda point, h=height: h)[1], [])
        self.assertEqual(len(check.misses([KOSICE], lambda point: 218.5)[1]), 1)

    def test_a_place_without_a_height_is_not_checked(self):
        self.assertEqual(check.misses([KOSICE], lambda point: None), ([], []))

    def test_every_known_place_is_complete(self):
        for point in check.known():
            self.assertTrue(16 < point["lon"] < 23 and 47 < point["lat"] < 50, point["name"])
            self.assertTrue(100 < point["height"] < 2700, point["name"])

    def test_tile_of_the_known_tile(self):
        x, y = check.tile_of(20.19, 49.25, 13)
        self.assertEqual((int(x), int(y)), (4555, 2804))


@needs_cmd("bash")
class ReuseKeys(unittest.TestCase):
    def keys(self, **given):
        script = os.path.join(ROOT, "workers/plan/cache-keys.sh")
        with open(script, encoding="utf-8") as file:
            names = set(re.findall(r"\$\{?([A-Z][A-Z0-9_]+)", file.read()))
        env = {name: "1" for name in names - {"GITHUB_OUTPUT", "TERRAIN_CUTOUT", "DEM_FILL"}}
        env.update({"PATH": os.environ["PATH"], **given})
        with tempfile.NamedTemporaryFile("r") as out:
            env["GITHUB_OUTPUT"] = out.name
            subprocess.run(["bash", script], cwd=ROOT, env=env, capture_output=True, check=True)
            return dict(line.split("=", 1) for line in out.read().splitlines() if "=" in line)

    # 809 a whole region never reuses a layer built from ellipsoidal heights
    def test_a_whole_region_on_dmr5_is_marked(self):
        keys = self.keys(OPT_CONTOUR_SOURCE="dmr5", OPT_SHADING_SOURCE="dmr5")
        for name in ("contours_done", "terrain_done", "contours", "terrain"):
            self.assertIn("-egm2008", keys[name], name)

    def test_a_cut_out_and_another_model_keep_their_keys(self):
        for given in ({"TERRAIN_CUTOUT": "true", "OPT_CONTOUR_SOURCE": "dmr5", "OPT_SHADING_SOURCE": "dmr5"},
                      {"OPT_CONTOUR_SOURCE": "sonny", "OPT_SHADING_SOURCE": "sonny"}):
            keys = self.keys(**given)
            self.assertNotIn("-egm2008", keys["contours"] + keys["terrain"])
