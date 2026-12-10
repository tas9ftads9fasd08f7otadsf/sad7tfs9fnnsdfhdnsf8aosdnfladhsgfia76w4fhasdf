"""668 Outlines of avalanche regions outside EAWS, written in EAWS's shape for the app."""

import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stdout

from load import FIXTURES, worker

regions = worker("avalanche/regions.py")

with open(os.path.join(FIXTURES, "avalanche", "avalanche-ge-regions.json"), "rb") as f:
    GE = f.read()


def quiet(fn, *args, **kwargs):
    with redirect_stdout(io.StringIO()):
        return fn(*args, **kwargs)


def square(x, size=1):
    return {
        "type": "Polygon",
        "coordinates": [[[x, 42], [x + size, 42], [x + size, 43], [x, 43], [x, 42]]],
    }


def collection(**drawn):
    features = [
        {"type": "Feature", "properties": {"regionID": rid.replace("_", "-")}, "geometry": g}
        for rid, g in drawn.items()
    ]
    return json.dumps({"type": "FeatureCollection", "features": features}).encode()


def answering(data):
    def fetch(url):
        if isinstance(data, Exception):
            raise data
        return data

    return fetch


class Reading(unittest.TestCase):
    def test_avalanche_ge_gives_gudauri(self):
        # 668 avalanche.ge's answer of 2026-12-10: one region, as its bulletins name it
        drawn = regions.avalanche_ge(GE)
        self.assertEqual(list(drawn), ["GE-MM-01"])
        geometry = drawn["GE-MM-01"]
        self.assertEqual(geometry["type"], "MultiPolygon")
        points = [p for polygon in geometry["coordinates"] for ring in polygon for p in ring]
        self.assertTrue(all(44.3 < lon < 44.8 and 42.3 < lat < 42.7 for lon, lat in points))

    def test_id_wins_over_region_id(self):
        # 668 EAWS's `id` is read first, avalanche.ge's `regionID` where it is missing
        data = json.dumps(
            {
                "type": "FeatureCollection",
                "features": [
                    {"type": "Feature", "properties": {"id": "GE-A", "regionID": "GE-B"}, "geometry": square(44)},
                    {"type": "Feature", "properties": {"name": "nameless"}, "geometry": square(45)},
                ],
            }
        ).encode()
        self.assertEqual(list(regions.avalanche_ge(data)), ["GE-A"])

    def test_bad_answers_are_refused(self):
        # 668 an answer without a region to draw is an error, never an empty file
        cases = {
            "not json": b"<html>",
            "a list": b"[]",
            "no features": b'{"type": "FeatureCollection"}',
            "empty": b'{"type": "FeatureCollection", "features": []}',
            "points only": collection(GE_MM_01={"type": "Point", "coordinates": [44, 42]}),
        }
        for name, data in cases.items():
            with self.subTest(name), self.assertRaises((ValueError, regions.RegionsError)):
                regions.avalanche_ge(data)

    def test_geometries(self):
        # 668 a Polygon becomes a MultiPolygon; open, short or broken rings are left out
        self.assertEqual(regions.multipolygon(square(44))["coordinates"], [square(44)["coordinates"]])
        self.assertEqual(
            regions.multipolygon({"type": "MultiPolygon", "coordinates": [square(44)["coordinates"]]}),
            regions.multipolygon(square(44)),
        )
        short = {"type": "Polygon", "coordinates": [[[44, 42], [45, 42], [44, 42]]]}
        for bad in (
            None,
            {},
            short,
            {"type": "Point", "coordinates": [1, 2]},
            {"type": "Polygon", "coordinates": [[["a", 1]] * 4]},
        ):
            with self.subTest(str(bad)):
                self.assertIsNone(regions.multipolygon(bad))

    def test_coordinates_round_to_ten_centimetres(self):
        # 668 a service's float noise would otherwise redraw a region every run
        g = regions.multipolygon({"type": "Polygon", "coordinates": [[[44.1234567891, 42.0000001]] * 4]})
        self.assertEqual(g["coordinates"][0][0][0], [44.123457, 42.0])


class Writing(unittest.TestCase):
    def setUp(self):
        self.out = tempfile.mkdtemp()
        self.path = regions.path_of(self.out, "GE")

    def run_on(self, data, today):
        service = {"url": "https://ge.test/regions", "read": regions.avalanche_ge}
        return quiet(regions.update, "GE", service, self.out, answering(data), today)

    def features(self):
        with open(self.path, encoding="utf-8") as f:
            return json.load(f)["features"]

    def dates(self):
        return [
            (f["properties"]["id"], f["properties"]["start_date"], f["properties"]["end_date"]) for f in self.features()
        ]

    def test_first_run_writes_eaws_shape(self):
        # 668 the file maps-core reads as it reads EAWS's: id, start_date, end_date null
        self.assertTrue(self.run_on(GE, "2026-12-10"))
        self.assertTrue(self.path.endswith("GE_micro-regions.geojson.json"))
        [feature] = self.features()
        self.assertEqual(feature["properties"], {"id": "GE-MM-01", "start_date": "2000-01-01", "end_date": None})
        self.assertEqual(feature["geometry"]["type"], "MultiPolygon")

    def test_same_drawing_writes_nothing(self):
        # 668 committed only on a change: a second run leaves the file byte for byte
        self.run_on(GE, "2026-12-10")
        with open(self.path, "rb") as f:
            before = f.read()
        self.assertFalse(self.run_on(GE, "2026-12-11"))
        with open(self.path, "rb") as f:
            self.assertEqual(f.read(), before)

    def test_redrawn_region_ends_and_starts_today(self):
        # 668 bulletins of past days keep the outline they were issued on
        self.run_on(collection(GE_A=square(44)), "2026-12-10")
        self.assertTrue(self.run_on(collection(GE_A=square(44, 2)), "2026-12-20"))
        self.assertEqual(self.dates(), [("GE-A", "2000-01-01", "2026-12-20"), ("GE-A", "2026-12-20", None)])

    def test_gone_region_ends_and_may_return(self):
        # 668 a region the service drops ends today; drawn again, it starts on that day
        self.run_on(collection(GE_A=square(44), GE_B=square(46)), "2026-12-10")
        self.run_on(collection(GE_A=square(44)), "2026-12-12")
        self.assertEqual(self.dates(), [("GE-A", "2000-01-01", None), ("GE-B", "2000-01-01", "2026-12-12")])
        self.run_on(collection(GE_A=square(44), GE_B=square(46)), "2026-12-14")
        self.assertIn(("GE-B", "2026-12-14", None), self.dates())

    def test_new_region_in_a_known_file_starts_long_ago(self):
        # 668 a region first seen today was drawn on a day we cannot know
        self.run_on(collection(GE_A=square(44)), "2026-12-10")
        self.run_on(collection(GE_A=square(44), GE_C=square(47)), "2026-12-15")
        self.assertIn(("GE-C", "2000-01-01", None), self.dates())

    def test_failing_service_leaves_the_file(self):
        # 668 a network failure or a broken answer never ends the regions
        self.run_on(GE, "2026-12-10")
        before = self.dates()
        for bad in (OSError("reset"), b"<html>", b'{"type": "FeatureCollection", "features": []}'):
            with self.subTest(str(bad)):
                self.assertFalse(self.run_on(bad, "2026-12-11"))
                self.assertEqual(self.dates(), before)

    def test_failing_service_writes_no_file(self):
        # 668 no answer on the first run: no file at all, so the app keeps asking nothing
        self.assertFalse(self.run_on(OSError("reset"), "2026-12-10"))
        self.assertFalse(os.path.exists(self.path))

    def test_one_feature_a_line(self):
        # 668 a redrawn region shows as its own lines in the commit
        text = regions.dumps(
            regions.merged(
                [], {"GE-A": regions.multipolygon(square(44)), "GE-B": regions.multipolygon(square(46))}, "2026-12-10"
            )
        )
        self.assertEqual(len(text.splitlines()), 4)
        self.assertEqual(json.loads(text)["type"], "FeatureCollection")

    def test_merging_changes_no_input(self):
        # 668 the features read from the file stay as read
        old = regions.merged([], {"GE-A": regions.multipolygon(square(44))}, "2026-12-10")
        kept = json.dumps(old)
        regions.merged(old, {}, "2026-12-11")
        self.assertEqual(json.dumps(old), kept)


class Committed(unittest.TestCase):
    def test_every_listed_file_is_in_the_repo(self):
        # 668 maps-core asks maptiles for each file `elsewhere` names; each must be there
        for file in regions.OUTLINES:
            with self.subTest(file):
                path = regions.path_of(os.path.join(regions._ROOT, "avalanche-regions"), file)
                with open(path, encoding="utf-8") as f:
                    features = json.load(f)["features"]
                self.assertTrue(features)
                for feature in features:
                    self.assertTrue(feature["properties"]["id"].startswith(file + "-"))


if __name__ == "__main__":
    sys.exit(unittest.main())
