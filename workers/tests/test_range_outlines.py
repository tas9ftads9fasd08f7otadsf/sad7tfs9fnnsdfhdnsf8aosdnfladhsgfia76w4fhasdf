import json
import math
import os
import unittest

from load import worker

outlines = worker("lib/range_outlines.py")
catalog = worker("deploy/catalog.py")
KEYS = sorted(name[:-8] for name in os.listdir(outlines.FOLDER) if name.endswith(".geojson"))


def points(polygons):
    return sum(len(ring) for poly in polygons for ring in poly)


def area(ring):
    return abs(sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(ring, ring[1:], strict=False))) / 2


def circle(count, radius=0.1):
    turn = [2 * math.pi * i / count for i in range(count)]
    ring = [[20 + radius * math.cos(t), 49 + radius * math.sin(t)] for t in turn]
    return [*ring, ring[0]]


class RangeOutlines(unittest.TestCase):
    # 811 the catalog had each range's box alone, though its outline was in the manifest
    def test_every_range_keeps_its_shape_in_few_points(self):
        self.assertGreater(len(KEYS), 10)
        for key in KEYS:
            whole, thin = outlines.read(key), outlines.for_catalog(key)
            self.assertEqual([len(p) for p in thin], [len(p) for p in whole], key)
            self.assertLessEqual(points(thin), outlines.MOST_POINTS, key)
            self.assertGreater(points(thin), 30, key)
            for before, after in zip(whole, thin, strict=True):
                self.assertEqual(after[0][0], after[0][-1], key)
                self.assertAlmostEqual(area(after[0]) / area(before[0]), 1, delta=0.01, msg=key)

    # 811
    def test_a_ring_of_thousands_is_thinned_and_stays_closed(self):
        thin = outlines.thinned([[circle(5000)]])
        self.assertLessEqual(points(thin), outlines.MOST_POINTS)
        self.assertEqual(thin[0][0][0], thin[0][0][-1])
        self.assertAlmostEqual(area(thin[0][0]) / area(circle(5000)), 1, delta=0.01)

    # 811
    def test_an_open_ring_is_closed_and_a_triangle_stays(self):
        self.assertEqual(
            outlines.thinned([[[[1, 2], [3, 2], [3, 4]]]]), [[[[1.0, 2.0], [3.0, 2.0], [3.0, 4.0], [1.0, 2.0]]]]
        )

    # 811 more islands than points: each keeps a triangle and the work ends
    def test_many_islands_end(self):
        islands = [[circle(12, 0.001)] for _ in range(200)]
        thin = outlines.thinned(islands)
        self.assertEqual(len(thin), 200)
        self.assertTrue(all(len(p[0]) >= 4 for p in thin))

    # 811
    def test_a_height_beside_a_point_is_left_out(self):
        self.assertEqual(
            outlines.thinned([[[[1, 2, 900], [3, 2, 900], [3, 4, 900], [1, 2, 900]]]])[0][0][0], [1.0, 2.0]
        )


class CatalogOutlines(unittest.TestCase):
    def named(self, **ranges):
        data = {"mountains": {"ranges": {key.replace("__", "-"): dict(node) for key, node in ranges.items()}}}
        catalog.name_range_outlines(data)
        return data["mountains"]["ranges"]

    # 811
    def test_old_and_new_keys_get_the_outline(self):
        got = self.named(vysoke_tatry_zapad={}, vysoke__tatry__zapad={})
        self.assertEqual(got["vysoke_tatry_zapad"], got["vysoke-tatry-zapad"])
        self.assertEqual(len(got["vysoke-tatry-zapad"]["outline"]), 1)

    # 811 850
    def test_a_box_and_a_quick_test_have_none(self):
        got = self.named(lomnicky__stit__demo={"outline": [[[]]]}, pieniny__test4km2={"outline": [[[]]]})
        self.assertEqual(got, {"lomnicky-stit-demo": {}, "pieniny-test4km2": {}})

    # 811
    def test_a_catalog_without_ranges_is_left_alone(self):
        for data in ({}, {"mountains": None}, {"mountains": {}}, {"slovakia": {"name": "x"}}):
            before = json.dumps(data)
            catalog.name_range_outlines(data)
            self.assertEqual(json.dumps(data), before)

    # 811 the published catalog takes them without a build, and a second time changes nothing
    def test_migrating_the_published_catalog_adds_the_outlines_alone(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with open(os.path.join(root, "maps.json"), encoding="utf-8") as file:
            data = json.load(file)
        before = json.loads(json.dumps(data))
        catalog.name_range_outlines(data)
        ranges = data["mountains"]["ranges"]
        self.assertGreater(sum("outline" in node for node in ranges.values()), 5)
        again = json.loads(json.dumps(data))
        catalog.name_range_outlines(again)
        self.assertEqual(again, data)
        for old, new in ((before, ranges),):
            for key, node in new.items():
                kept = {k: v for k, v in node.items() if k != "outline"}
                self.assertEqual(kept, {k: v for k, v in old["mountains"]["ranges"][key].items() if k != "outline"})


if __name__ == "__main__":
    unittest.main()
