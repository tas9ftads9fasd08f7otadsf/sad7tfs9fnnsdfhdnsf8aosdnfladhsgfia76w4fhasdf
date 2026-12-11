"""673 NZ Avalanche Advisory: its forecasts read as bulletins in metre bands, its regions as outlines."""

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

FORECAST = "https://www.avalanche.net.nz/api/forecast/1"
REGION = "https://www.avalanche.net.nz/api/region"

# the answers of 2026-12-11 19:30 in Auckland: Aoraki/Mt Cook and Aspiring open, the rest closed
with open(os.path.join(FIXTURES, "avalanche", "mapped", "nzaa-forecast.json"), "rb") as f:
    ANSWER = f.read()
with open(os.path.join(FIXTURES, "avalanche", "nzaa-regions.json"), "rb") as f:
    REGIONS = f.read()


def quiet(fn, *args, **kwargs):
    with redirect_stdout(io.StringIO()):
        return fn(*args, **kwargs)


def band(rating, low=None, high=None):
    out = {"rating": rating}
    if low is not None:
        out["altitudeFrom"] = low
    if high is not None:
        out["altitudeTo"] = high
    return out


def forecast(fid=1, region=7, created="2026-12-11 18:16:36", bands=None, **more):
    bands = bands if bands is not None else [band(3, 2000), band(2, 1500, 2000), band(1, 1500)]
    return {"id": fid, "regionId": region, "created": created, "validPeriod": "24hrs", "altitudeDanger": bands} | more


def answer(*forecasts):
    return json.dumps({"forecasts": list(forecasts)}).encode()


def problem(title, aspects=None, size=2):
    return {"character": {"title": title}, "aspects": aspects or {}, "size": size, "description": "<p>x</p>"}


def source():
    with open(os.path.join(collect._ROOT, "config", "avalanche-bulletins.json"), encoding="utf-8") as f:
        config = json.load(f)
    return config, next(s for s in config["sources"] if s["id"] == "nz-avalanche-advisory")


class Bulletins(unittest.TestCase):
    def test_answer_gives_the_open_regions(self):
        # 673 the newest forecast of each region; the eleven closed in every band give none
        bulletins = caaml.parse(ANSWER, "nzaa-json", "en")
        self.assertEqual([b["regions"][0]["regionID"] for b in bulletins], ["NZ-MSC-07", "NZ-MSC-15"])
        self.assertEqual([b["bulletinID"] for b in bulletins], ["nzaa-29869", "nzaa-29868"])

    def test_aoraki_in_full(self):
        # 673 Auckland's summer time to UTC, 48 hours valid, three bands top down, two problems
        b = caaml.parse(ANSWER, "nzaa-json", "en")[0]
        self.assertEqual(b["regions"], [{"regionID": "NZ-MSC-07", "name": "Aoraki/Mt Cook"}])
        self.assertEqual(b["validTime"], {"startTime": "2026-12-11T05:16:36Z", "endTime": "2026-12-13T05:16:36Z"})
        self.assertEqual(b["publicationTime"], "2026-12-11T05:27:12Z")
        self.assertEqual(
            b["dangerRatings"],
            [
                {"mainValue": "high", "elevation": {"lowerBound": "2000"}},
                {"mainValue": "considerable", "elevation": {"lowerBound": "1500", "upperBound": "2000"}},
                {"mainValue": "no_snow", "elevation": {"upperBound": "1500"}},
            ],
        )
        storm, wet = b["avalancheProblems"]
        self.assertEqual((storm["problemType"], storm["avalancheSize"]), ("new_snow", 2))
        self.assertEqual(storm["aspects"], list(mapped.ASPECTS))
        self.assertEqual(
            storm["customData"]["NZAA"], {"name": "Storm Slab", "likelihood": 4, "size": 2, "trend": "Increasing"}
        )
        self.assertEqual((wet["problemType"], wet["aspects"]), ("wet_snow", ["N", "NE", "W", "NW"]))
        self.assertIn("storm slab hazard", b["highlights"])
        self.assertIn("Mt Cook village", b["snowpackStructure"]["comment"])
        self.assertIn("ice axe", b["travelAdvisory"]["comment"])
        self.assertEqual(b["customData"]["NZAA"]["confidence"], "Low")

    def test_levels(self):
        # 673 1–5 are EAWS's words, −2 no snow, −1 and odd values no rating, −3 a band left out
        cases = {1: "low", 5: "very_high", -1: "no_rating", 0: "no_rating", 6: "no_rating", -2: "no_snow"}
        for value, word in cases.items():
            with self.subTest(value):
                (b,) = mapped.nzaa(answer(forecast(bands=[band(value, 1500)])), "en")
                self.assertEqual(b["dangerRatings"][0]["mainValue"], word)
        (b,) = mapped.nzaa(answer(forecast(bands=[band(-3, 2000), band(2, 1500, 2000), band("x", 1500)])), "en")
        self.assertEqual(
            b["dangerRatings"], [{"mainValue": "moderate", "elevation": {"lowerBound": "1500", "upperBound": "2000"}}]
        )

    def test_forecasts_that_give_no_bulletin(self):
        # 673 closed everywhere, no bands, a region without a number we know, or no creation time
        cases = {
            "closed": forecast(bands=[band(-3, 2000), band(-3, 1500, 2000), band(-3, 1500)]),
            "no bands": forecast(bands=[]),
            "bands not a list": forecast(bands={"rating": 3}),
            "outside forecast region": forecast(region=14),
            "unknown region": forecast(region=99),
            "no time": forecast(created=None),
            "bad time": forecast(created="yesterday"),
        }
        for name, item in cases.items():
            with self.subTest(name):
                self.assertEqual(mapped.nzaa(answer(item), "en"), [])

    def test_newest_wins_whatever_the_order(self):
        # 673 the answer lists past forecasts too; the newest of a region is read, in either order
        old, new = forecast(1, created="2026-12-10 18:00:00"), forecast(2, created="2026-12-11 18:00:00")
        for items in ((old, new), (new, old)):
            (b,) = mapped.nzaa(answer(*items), "en")
            self.assertEqual(b["bulletinID"], "nzaa-2")

    def test_validity(self):
        # 673 `validPeriod` in hours, else a day
        for period, end in (
            ("24hrs", "2026-12-12T05:16:36Z"),
            ("72hrs", "2026-12-14T05:16:36Z"),
            (None, "2026-12-12T05:16:36Z"),
            ("soon", "2026-12-12T05:16:36Z"),
        ):
            with self.subTest(period):
                (b,) = mapped.nzaa(answer(forecast(validPeriod=period)), "en")
                self.assertEqual(b["validTime"]["endTime"], end)

    def test_winter_time(self):
        # 673 in the southern winter Auckland is UTC+12
        (b,) = mapped.nzaa(answer(forecast(created="2026-07-01 07:00:00")), "en")
        self.assertEqual(b["validTime"]["startTime"], "2026-06-30T19:00:00Z")

    def test_problem_names(self):
        # 673 North American names to EAWS's types; an unknown one is left out
        cases = {
            "Storm Slab": "new_snow",
            "Loose Dry": "new_snow",
            "Dry Loose": "new_snow",
            "Wind Slab": "wind_slab",
            "Persistent Slab": "persistent_weak_layers",
            "Deep Persistent Slab": "persistent_weak_layers",
            "Wet Slab": "wet_snow",
            "Loose Wet": "wet_snow",
            "Glide Avalanches": "gliding_snow",
            "Cornice": "cornices",
            "Cornices": "cornices",
            "Mystery": None,
            "": None,
        }
        for title, kind in cases.items():
            with self.subTest(title):
                (b,) = mapped.nzaa(answer(forecast(avalancheDangers=[problem(title)])), "en")
                self.assertEqual([p["problemType"] for p in b.get("avalancheProblems", [])], [kind] if kind else [])

    def test_problem_edges(self):
        # 673 aspects from both bands' keys, a half size kept aside, broken entries left out
        aspects = {"a": {"n": 0, "ne": 1}, "ha": {"sw": 0}, "x": "bad"}
        (b,) = mapped.nzaa(
            answer(forecast(avalancheDangers=[problem("Wind Slab", aspects, 1.5), "bad", {"character": "x"}])), "en"
        )
        (p,) = b["avalancheProblems"]
        self.assertEqual(p["aspects"], ["N", "NE", "SW"])
        self.assertIsNone(p.get("avalancheSize"))
        self.assertEqual(p["customData"]["NZAA"]["size"], 1.5)

    def test_bad_answers_are_refused(self):
        # 673 an answer without a forecasts list is the service's fault
        for data in (b"<html>", b"[]", b"{}", b'{"forecasts": {}}'):
            with self.subTest(data), self.assertRaises(caaml.CaamlError):
                caaml.parse(data, "nzaa-json", "en")
        self.assertEqual(caaml.parse(answer(), "nzaa-json", "en"), [])
        self.assertEqual(caaml.parse(answer("bad", None, 3), "nzaa-json", "en"), [])


class Collected(unittest.TestCase):
    def test_source_covers_new_zealand_all_year(self):
        # 673 its own source; Aoraki/Mt Cook issues in December, so the season is the whole year
        config, nz = source()
        self.assertNotIn("from", nz)
        self.assertEqual(nz["regions"], ["NZ"])
        self.assertEqual(nz["bulletins"], [{"language": "en", "format": "nzaa-json", "url": FORECAST}])
        self.assertTrue(all(collect.in_season(nz["season"], f"2026-{m:02d}-15") for m in range(1, 13)))
        others = [s["id"] for s in config["sources"] if s is not nz and collect.covers("NZ-MSC-07", s["regions"])]
        self.assertEqual(others, [])

    def test_collected(self):
        # 673 the run asks once and owns both bulletins
        _, nz = source()
        asked = []

        def fetch(url):
            asked.append(url)
            return ANSWER

        doc, ok = quiet(collect.build, {"sources": [nz]}, fetch, now="2026-12-11T06:30:00Z")
        self.assertTrue(ok)
        self.assertEqual(asked, [FORECAST])
        self.assertEqual(doc["sources"][0]["status"], "ok")
        self.assertEqual({b["customData"]["RIKI"]["sourceID"] for b in doc["bulletins"]}, {"nz-avalanche-advisory"})

    def test_all_closed_is_out_of_season(self):
        # 673 every region closed, as from November to June, is out of season, not a failure
        _, nz = source()
        closed = answer(forecast(bands=[band(-3, 1500)]))
        doc, _ = quiet(collect.build, {"sources": [nz]}, lambda url: closed, now="2026-12-11T06:30:00Z")
        self.assertEqual(doc["sources"][0]["status"], "out-of-season")
        self.assertEqual(doc["bulletins"], [])


class Outlines(unittest.TestCase):
    def test_answer_gives_thirteen_regions(self):
        # 673 the 2026-12-11 answer: every region but "Outside Forecast Region", in New Zealand
        drawn = regions.avalanche_net_nz(REGIONS)
        self.assertEqual(sorted(drawn), sorted(mapped.nzaa_region(n) for n in mapped.NZAA_REGIONS))
        for rid, geometry in drawn.items():
            with self.subTest(rid):
                points = [p for polygon in geometry["coordinates"] for ring in polygon for p in ring]
                self.assertTrue(all(len(p) == 2 and 166 < p[0] < 179 and -47 < p[1] < -34 for p in points))

    def test_ids_match_the_bulletins(self):
        # 673 every bulletin's region has an outline of the same id
        named = {r["regionID"] for b in caaml.parse(ANSWER, "nzaa-json", "en") for r in b["regions"]}
        self.assertLessEqual(named, set(regions.avalanche_net_nz(REGIONS)))

    def test_odd_regions_are_left_out(self):
        # 673 no geometry, unreadable text, no layers or polygons: that region alone is left out
        square = {"type": "Polygon", "coordinates": [[[170, -44], [171, -44], [171, -43], [170, -43], [170, -44]]]}
        good = {"id": 7, "geometry": json.dumps({"layers": [{"type": "Feature", "geometry": square}]})}
        odd = [
            {"id": 1, "geometry": None},
            {"id": 2, "geometry": "{"},
            {"id": 4, "geometry": "[]"},
            {"id": 5, "geometry": json.dumps({"layers": "x"})},
            {"id": 6, "geometry": json.dumps({"layers": [None, {"geometry": {"type": "Point"}}]})},
            {"id": 14, "geometry": good["geometry"]},
            "bad",
        ]
        drawn = regions.avalanche_net_nz(json.dumps({"regions": [good, *odd]}).encode())
        self.assertEqual(list(drawn), ["NZ-MSC-07"])

    def test_bad_answers_are_refused(self):
        # 673 no region to draw is an error, so the committed file stays
        for data in (b"<html>", b"[]", b"{}", b'{"regions": []}', b'{"regions": [{"id": 1}]}'):
            with self.subTest(data), self.assertRaises((ValueError, regions.RegionsError)):
                regions.avalanche_net_nz(data)

    def test_writes_the_nz_file(self):
        # 673 written in EAWS's shape, then left alone while the regions stay
        out = tempfile.mkdtemp()
        service = regions.OUTLINES["NZ"]
        self.assertEqual(service["url"], REGION)
        self.assertTrue(quiet(regions.update, "NZ", service, out, lambda url: REGIONS, "2026-12-11"))
        self.assertFalse(quiet(regions.update, "NZ", service, out, lambda url: REGIONS, "2026-12-12"))


if __name__ == "__main__":
    sys.exit(unittest.main())
