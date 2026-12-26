import json
import os
import unittest

from load import WORKERS, worker

plan = worker("mountain/plan.py")
catalog = worker("deploy/catalog.py")
options = worker("plan/options.py")

KEY = "lomnicky-stit-demo"


class DemoRange(unittest.TestCase):
    def test_the_demo_is_a_square_kilometre_around_the_summit(self):
        # 800 a sample to try the mountains with, small enough to download anywhere
        w, s, e, n = (float(v) for v in plan.plan(KEY)["bbox"].split(","))
        self.assertAlmostEqual(plan.area.bbox_km2(w, s, e, n), 1.0, delta=0.05)
        self.assertAlmostEqual((w + e) / 2, 20.2131, places=3)
        self.assertAlmostEqual((s + n) / 2, 49.1953, places=3)

    def test_its_photos_reach_z18(self):
        # 800 the settings ask for it by themselves, whatever the category's default
        with open(os.path.join(os.path.dirname(WORKERS), "config", "map-settings.json"), encoding="utf-8") as f:
            ranges = json.load(f)["maps"]["mountains"]["ranges"]
        self.assertEqual(ranges[KEY]["settings"]["aerial_maxzoom"], 18)

    def test_it_is_published(self):
        # 806 the app offers it in debug mode alone since dev-0.26.15
        got, _ = options.resolve(options.load_settings(), {}, mountain=KEY)
        self.assertEqual(got["publish"], "true")

    def test_its_id_keeps_the_ending_the_app_reads(self):
        # 800 the app offers an id ending `_demo` in debug mode alone
        self.assertEqual(catalog.node_id({}, KEY, "mountains"), "mountains-lomnicky_stit_demo")


if __name__ == "__main__":
    unittest.main()
