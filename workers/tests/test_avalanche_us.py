"""671 avalanche.org: its map layer's zones, read as bulletins and as outlines."""

import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stdout

from load import FIXTURES, worker

caaml = worker("avalanche/caaml.py", "caaml")
mapped = worker("avalanche/mapped.py", "mapped")
collect = worker("avalanche/collect.py")
regions = worker("avalanche/regions.py")

MAP_LAYER = "https://api.avalanche.org/v2/public/products/map-layer"

with open(os.path.join(FIXTURES, "avalanche", "mapped", "nac.json"), "rb") as f:
    # nine of the 92 zones of 2026-12-11 05:58 UTC, each as the service gave it
    ANSWER = f.read()


def quiet(fn, *args, **kwargs):
    with redirect_stdout(io.StringIO()):
        return fn(*args, **kwargs)


def zone(fid=7, center="NWAC", **props):
    base = {
        "name": "Mt Hood",
        "center": "Northwest Avalanche Center",
        "center_id": center,
        "danger_level": 3,
        "travel_advice": "Careful.",
        "link": "https://nwac.test/hood",
        "start_date": "2026-12-11T02:00:00",
        "end_date": "2026-12-12T02:00:00",
        "off_season": False,
        "warning": {"product": None},
    }
    square = [[[-121, 45], [-120, 45], [-120, 46], [-121, 46], [-121, 45]]]
    return {
        "type": "Feature",
        "id": fid,
        "properties": base | props,
        "geometry": {"type": "Polygon", "coordinates": square},
    }


def layer(*features):
    return json.dumps({"type": "FeatureCollection", "features": list(features)}).encode()


def source():
    with open(os.path.join(collect._ROOT, "config", "avalanche-bulletins.json"), encoding="utf-8") as f:
        config = json.load(f)
    return config, next(s for s in config["sources"] if s["id"] == "us-avalanche-org")


class Bulletins(unittest.TestCase):
    def test_answer_gives_a_bulletin_per_issued_zone(self):
        # 671 the 2026-12-11 answer: six issued zones; unissued Southern Oregon and BAC, off-season NY none
        bulletins = caaml.parse(ANSWER, "nac-json", "en")
        got = {b["regions"][0]["regionID"]: b["dangerRatings"][0]["mainValue"] for b in bulletins}
        self.assertEqual(
            got,
            {
                "US-COAA-2470": "considerable",
                "US-IPAC-3019": "no_rating",
                "US-UAC-1741": "low",
                "US-VAC-1611": "considerable",
                "US-WAC-2985": "no_rating",
                "US-WAC-2984": "moderate",
            },
        )
        self.assertTrue(all(b["lang"] == "en" for b in bulletins))

    def test_central_cascades_in_full(self):
        # 671 the times name no zone and are UTC: COAA issues at 19 h Pacific, 03 UTC
        (b,) = [b for b in caaml.parse(ANSWER, "nac-json", "en") if b["regions"][0]["regionID"] == "US-COAA-2470"]
        self.assertEqual(b["regions"], [{"regionID": "US-COAA-2470", "name": "Central Cascades"}])
        self.assertEqual(b["publicationTime"], "2026-12-11T03:00:00Z")
        self.assertEqual(b["validTime"], {"startTime": "2026-12-11T03:00:00Z", "endTime": "2026-12-12T03:00:00Z"})
        self.assertEqual(b["dangerRatings"], [{"mainValue": "considerable"}])
        self.assertIn("Dangerous avalanche conditions", b["travelAdvisory"]["comment"])
        self.assertNotIn("avalancheProblems", b)
        self.assertEqual(
            b["customData"]["NAC"],
            {
                "center": "Central Oregon Avalanche Center",
                "centerID": "COAA",
                "centerLink": "http://www.coavalanche.org/",
                "forecast": "https://coavalanche.org/pages/forecasts/#/central-cascades",
            },
        )

    def test_danger_levels(self):
        # 671 the North American scale's 1–5 are EAWS's words; −1, 0 and anything else no rating
        cases = {
            1: "low",
            2: "moderate",
            3: "considerable",
            4: "high",
            5: "very_high",
            -1: "no_rating",
            0: "no_rating",
            6: "no_rating",
            None: "no_rating",
            "high": "no_rating",
        }
        for value, word in cases.items():
            with self.subTest(value):
                (b,) = mapped.nac(layer(zone(danger_level=value)), "en")
                self.assertEqual(b["dangerRatings"], [{"mainValue": word}])

    def test_validity_edges(self):
        # 671 no end is a day; an end before the start is a day too; an offset time turns UTC
        cases = (
            ({"end_date": None}, "2026-12-12T02:00:00Z"),
            ({"end_date": "2026-12-10T00:00:00"}, "2026-12-12T02:00:00Z"),
            ({"end_date": "not a time"}, "2026-12-12T02:00:00Z"),
            ({"end_date": "2027-05-01T11:00:00"}, "2027-05-01T11:00:00Z"),
            ({"end_date": "2026-12-11T20:00:00-08:00"}, "2026-12-12T04:00:00Z"),
        )
        for props, end in cases:
            with self.subTest(props):
                (b,) = mapped.nac(layer(zone(**props)), "en")
                self.assertEqual(b["validTime"]["endTime"], end)

    def test_zones_that_give_no_bulletin(self):
        # 671 unissued, unreadable start, off season, no center or id: no bulletin, no error
        cases = {
            "no start": zone(start_date=None),
            "bad start": zone(start_date="soon"),
            "off season": zone(off_season=True),
            "no center": zone(center=""),
            "id a string": zone(fid="7"),
            "id a bool": zone(fid=True),
            "not a feature": [1, 2],
        }
        for name, feature in cases.items():
            with self.subTest(name):
                self.assertEqual(mapped.nac(layer(feature), "en"), [])

    def test_warning_and_odd_names(self):
        # 671 a warning product is flagged; a center id with odd signs and a non-ASCII name are kept usable
        (b,) = mapped.nac(layer(zone(center="ew-yaix", name="Šumava ", warning={"product": {"id": 1}})), "en")
        self.assertEqual(b["regions"], [{"regionID": "US-EWYAIX-7", "name": "Šumava"}])
        self.assertTrue(b["customData"]["NAC"]["warning"])
        (b,) = mapped.nac(layer(zone(warning="yes")), "en")
        self.assertNotIn("warning", b["customData"]["NAC"])

    def test_bad_answers_are_refused(self):
        # 671 an answer that is no FeatureCollection is the service's fault, told by watch.py
        for data in (b"<html>", b"[]", b'{"type": "FeatureCollection"}', b'{"features": {}}'):
            with self.subTest(data), self.assertRaises(caaml.CaamlError):
                caaml.parse(data, "nac-json", "en")
        self.assertEqual(caaml.parse(layer(), "nac-json", "en"), [])


class Collected(unittest.TestCase):
    def test_source_covers_the_us_only(self):
        # 671 its own source reads the documented map layer, and no other claims a US zone
        config, us = source()
        self.assertNotIn("from", us)
        self.assertEqual(us["regions"], ["US"])
        self.assertEqual(us["bulletins"], [{"language": "en", "format": "nac-json", "url": MAP_LAYER}])
        others = [s["id"] for s in config["sources"] if s is not us and collect.covers("US-NWAC-3030", s["regions"])]
        self.assertEqual(others, [])

    def test_collected_and_owned(self):
        # 671 the run asks the map layer once and keeps the zones' own names
        _, us = source()
        asked = []

        def fetch(url):
            asked.append(url)
            return ANSWER

        doc, ok = quiet(collect.build, {"sources": [us]}, fetch, now="2026-12-11T06:00:00Z")
        self.assertTrue(ok)
        self.assertEqual(asked, [MAP_LAYER])
        self.assertEqual(doc["sources"][0]["status"], "ok")
        self.assertEqual(len(doc["bulletins"]), 6)
        b = doc["bulletins"][0]
        self.assertEqual(b["customData"]["RIKI"], {"sourceID": "us-avalanche-org"})
        self.assertIn("NAC", b["customData"])
        self.assertEqual(doc["duplicates"], [])


class Outlines(unittest.TestCase):
    def test_answer_gives_every_zone(self):
        # 671 the 2026-12-11 answer: all nine zones, issued or not, as MultiPolygons in the US
        drawn = regions.avalanche_org(ANSWER)
        self.assertEqual(len(drawn), 9)
        self.assertIn("US-NYSAC-3017", drawn)
        self.assertIn("US-SOAIX-1369", drawn)
        for rid, geometry in drawn.items():
            with self.subTest(rid):
                self.assertEqual(geometry["type"], "MultiPolygon")
                points = [p for polygon in geometry["coordinates"] for ring in polygon for p in ring]
                self.assertTrue(all(-180 < lon < -60 and 25 < lat < 72 for lon, lat in points))

    def test_ids_match_the_bulletins(self):
        # 671 every bulletin's region has an outline of the same id, so the app can draw it
        drawn = regions.avalanche_org(ANSWER)
        named = {r["regionID"] for b in caaml.parse(ANSWER, "nac-json", "en") for r in b["regions"]}
        self.assertLessEqual(named, set(drawn))

    def test_bad_answers_are_refused(self):
        # 671 no zone to draw is an error, so the committed file is left as it was
        for data in (b"<html>", b"[]", b'{"features": 1}', layer(), layer(zone(center="")), layer([1])):
            with self.subTest(data), self.assertRaises((ValueError, regions.RegionsError)):
                regions.avalanche_org(data)

    def test_first_run_writes_the_us_file(self):
        # 671 written in EAWS's shape beside GE's, then left alone while the zones stay
        out = tempfile.mkdtemp()
        service = regions.OUTLINES["US"]
        self.assertEqual(service["url"], MAP_LAYER)
        self.assertTrue(quiet(regions.update, "US", service, out, lambda url: ANSWER, "2026-12-11"))
        self.assertFalse(quiet(regions.update, "US", service, out, lambda url: ANSWER, "2026-12-12"))
        with open(regions.path_of(out, "US"), encoding="utf-8") as f:
            features = json.load(f)["features"]
        self.assertEqual(len(features), 9)
        self.assertEqual(features[0]["properties"], {"id": "US-BAC-3004", "start_date": "2000-01-01", "end_date": None})


if __name__ == "__main__":
    sys.exit(unittest.main())
