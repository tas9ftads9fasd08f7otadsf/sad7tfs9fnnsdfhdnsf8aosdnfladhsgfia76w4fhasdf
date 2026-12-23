"""767 Avalanche Canada: its forecasts read as bulletins over sub-regions, those as outlines."""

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
avcan = worker("avalanche/avcan.py", "avcan")
collect = worker("avalanche/collect.py")
regions = worker("avalanche/regions.py")

API = "https://avcan-services-api.prod.avalanche.ca/forecasts"


def fixture(name):
    with open(os.path.join(FIXTURES, "avalanche", "mapped", name), "rb") as f:
        return f.read()


# the answers of 2026-12-22, five of 24 areas and their sub-regions, outlines thinned
EN = fixture("avcan-products-en.json")
FR = fixture("avcan-products-fr.json")
AREAS = fixture("avcan-areas.json")
SUBREGIONS = fixture("avcan-subregions.json")


def quiet(fn, *args, **kwargs):
    with redirect_stdout(io.StringIO()):
        return fn(*args, **kwargs)


def answers(url):
    if url.endswith("/areas"):
        return AREAS
    if url == avcan.AVCAN_SUBREGIONS:
        return SUBREGIONS
    return FR if "/fr/" in url else EN


def square(x, y, size=1.0):
    ring = [[x, y], [x + size, y], [x + size, y + size], [x, y + size], [x, y]]
    return {"type": "Polygon", "coordinates": [ring]}


def feature(fid, geometry, **props):
    return {"type": "Feature", "id": fid, "properties": props, "geometry": geometry}


def ratings(alp="considerable", tln="moderate", btl="low"):
    bands = {"alp": alp, "tln": tln, "btl": btl}
    return [{"ratings": {k: {"rating": {"value": v}} for k, v in bands.items() if v}}]


def product(area="a" * 64, **report):
    base = {
        "id": "11111111-2222-3333-4444-555555555555_x",
        "dateIssued": "2026-12-21T23:00:00Z",
        "validUntil": "2026-12-22T23:00:00Z",
        "dangerRatings": ratings(),
    }
    return {"area": {"id": area}, "owner": {"value": "avalanche-canada"}, "report": base | report}


def read(*products, areas=None, subregions=None):
    areas = [feature("a" * 64, square(0, 0, 3))] if areas is None else areas
    if subregions is None:
        subregions = [feature(None, square(1, 1), id="9c8757d5-a4f5", polygon_name="Blue River")]
    bundle = {"products": list(products), "areas": {"features": areas}, "subregions": {"features": subregions}}
    return quiet(avcan.avcan, json.dumps(bundle).encode(), "en")


def source():
    with open(os.path.join(collect._ROOT, "config", "avalanche-bulletins.json"), encoding="utf-8") as f:
        config = json.load(f)
    return config, next(s for s in config["sources"] if s["id"] == "ca-avalanche-canada")


def followed(url=f"{API}/en/products", data=EN):
    return caaml.follow(data, "avcan-json", url, answers)


class Bulletins(unittest.TestCase):
    def parsed(self):
        bulletins = quiet(caaml.parse, followed(), "avcan-json", "en")
        return {b["customData"]["AVCAN"]["title"]: b for b in bulletins}

    def test_areas_name_their_subregions(self):
        # 767 each area names exactly the sub-regions of its title; unforecast Bighorn in none
        got = self.parsed()
        self.assertEqual(len(got), 5)
        for title, b in got.items():
            with self.subTest(title):
                names = [r["name"] for r in b["regions"]]
                # names hold hyphens themselves, so both sides are split alike
                self.assertEqual(sorted("-".join(names).split("-")), sorted(title.split("-")))
                self.assertTrue(all(r["regionID"].startswith("CA-AVCAN-") for r in b["regions"]))
        self.assertEqual(len(got["Bull-Elkford East-Elkford West"]["regions"]), 3)

    def test_parks_waterton_in_full(self):
        # 767 the first day's bands: alpine above treeline, the higher of the others below
        b = self.parsed()["Waterton"]
        self.assertEqual(b["validTime"], {"startTime": "2026-12-21T23:00:00Z", "endTime": "2026-12-24T23:00:00Z"})
        self.assertEqual(
            b["dangerRatings"],
            [
                {"mainValue": "high", "elevation": {"lowerBound": "treeline"}},
                {"mainValue": "considerable", "elevation": {"upperBound": "treeline"}},
            ],
        )
        own = b["customData"]["AVCAN"]
        self.assertEqual(own["bands"], {"alpine": "high", "treeline": "considerable", "below_treeline": "considerable"})
        self.assertEqual((own["owner"], own["confidence"]), ("parks-waterton", "low"))
        self.assertTrue(own["confidenceStatements"])
        for key in ("avalancheActivity", "snowpackStructure", "weatherForecast"):
            self.assertNotIn("<", b[key]["comment"])
        self.assertEqual(len(b["avalancheProblems"]), 3)

    def test_problems_map_to_eaws(self):
        # 767 the North American nine as EAWS's (D4); an unknown one is left out
        cases = {
            "stormslab": "new_snow",
            "dryloose": "new_snow",
            "windslab": "wind_slab",
            "persistentslab": "persistent_weak_layers",
            "deeppersistentslab": "persistent_weak_layers",
            "wetslab": "wet_snow",
            "wetloose": "wet_snow",
            "glide": "gliding_snow",
            "cornice": "cornices",
            "sluff": None,
            "": None,
        }
        for value, kind in cases.items():
            with self.subTest(value):
                (b,) = read(product(problems=[{"type": {"value": value, "display": "X"}}]))
                got = [p["problemType"] for p in b["avalancheProblems"]]
                self.assertEqual(got, [kind] if kind else [])

    def test_problem_details(self):
        # 767 aspects in compass order, the elevation by band, the size from the range's top
        cases = (
            (["alp"], "2.5", {"lowerBound": "treeline"}, 2),
            (["alp", "tln"], "5.0", {"lowerBound": "treeline"}, 5),
            (["btl"], "0.5", {"upperBound": "treeline"}, None),
            (["alp", "tln", "btl"], "x", None, None),
            ([], None, None, None),
        )
        for bands, largest, elevation, size in cases:
            with self.subTest(bands):
                data = {
                    "elevations": [{"value": v} for v in bands],
                    "aspects": [{"value": "s"}, {"value": "n"}, {"value": "zz"}],
                    "expectedSize": {"min": "1.0", "max": largest},
                }
                problem = {"type": {"value": "windslab"}, "data": data, "comment": "<p>a</p>"}
                (b,) = read(product(problems=[problem]))
                (p,) = b["avalancheProblems"]
                self.assertEqual(
                    (p["aspects"], p.get("elevation"), p.get("avalancheSize")), (["N", "S"], elevation, size)
                )
                self.assertEqual(p["comment"], "a")

    def test_danger_words(self):
        # 767 the five words; norating, earlyseason and anything else are no rating (D2)
        cases = {
            "low": "low",
            "moderate": "moderate",
            "considerable": "considerable",
            "high": "high",
            "extreme": "very_high",
            "norating": "no_rating",
            "earlyseason": "no_rating",
            "spring": "no_rating",
            None: "no_rating",
        }
        for value, word in cases.items():
            with self.subTest(value):
                (b,) = read(product(dangerRatings=ratings(value, value, value)))
                self.assertEqual({r["mainValue"] for r in b["dangerRatings"]}, {word})

    def test_lower_band_is_the_higher_one(self):
        # 767 treeline or below, whichever is worse; a rated one beats an unrated one
        cases = (("low", "high", "high"), ("high", "low", "high"), ("norating", "low", "low"))
        for tln, btl, lower in cases:
            with self.subTest((tln, btl)):
                (b,) = read(product(dangerRatings=ratings("high", tln, btl)))
                self.assertEqual(b["dangerRatings"][1]["mainValue"], lower)

    def test_bands_have_the_names_the_app_reads(self):
        # 774 written as alp, tln and btl, the card never showed Canada's three bands
        (b,) = read(product(dangerRatings=ratings("high", "moderate", "low")))
        named = {"alpine": "high", "treeline": "moderate", "below_treeline": "low"}
        self.assertEqual(b["customData"]["AVCAN"]["bands"], named)
        (b,) = read(product(dangerRatings=ratings("high", None, "low")))
        self.assertEqual(b["customData"]["AVCAN"]["bands"], named | {"treeline": "no_rating"})

    def test_early_season_answer(self):
        # 767 Newfoundland's early season: no rating, valid until its forecasts begin
        b = self.parsed()["Corner Brook-Gros Morne-Northern Peninsula"]
        self.assertEqual({r["mainValue"] for r in b["dangerRatings"]}, {"no_rating"})
        self.assertEqual(b["validTime"]["endTime"], "2027-01-29T19:30:00Z")
        self.assertNotIn("confidence", b["customData"]["AVCAN"])

    def test_product_without_danger_ratings(self):
        # 767 none, empty or odd ratings are no rating, not an error
        for days in (None, [], [{}], [None], [{"ratings": None}]):
            with self.subTest(days):
                (b,) = read(product(dangerRatings=days))
                unrated = dict.fromkeys(("alpine", "treeline", "below_treeline"), "no_rating")
                self.assertEqual(b["customData"]["AVCAN"]["bands"], unrated)

    def test_products_that_give_no_bulletin(self):
        # 767 no issue time or report id: left out without an error
        for report in ({"dateIssued": None}, {"dateIssued": "soon"}, {"id": None}):
            with self.subTest(report):
                self.assertEqual(read(product(**report)), [])
        self.assertEqual(read(), [])

    def test_validity_edges(self):
        # 767 no end or one before the start is a day
        for end in (None, "bad", "2026-12-20T00:00:00Z"):
            with self.subTest(end):
                (b,) = read(product(validUntil=end))
                self.assertEqual(b["validTime"]["endTime"], "2026-12-22T23:00:00Z")

    def test_missing_area_polygon(self):
        # 767 an area without a polygon loses its forecast alone; all without fail the source
        other = product(area="b" * 64)
        self.assertEqual(len(read(product(), other)), 1)
        for areas in ([], [feature("a" * 64, None)], [feature("a" * 64, square(50, 50))]):
            with self.subTest(areas), self.assertRaises(mapped.MappingError):
                read(product(), areas=areas)

    def test_texts(self):
        # 767 HTML to lines, styles dropped, empty advice left out
        said = "<style>p{}</style><ul><li>one</li><li>two</li></ul>"
        (b,) = read(product(highlights=said, terrainAndTravelAdvice=["a", None, "b"]))
        self.assertEqual(b["highlights"], "one\ntwo")
        self.assertEqual(b["travelAdvisory"], {"comment": "a\nb"})
        (b,) = read(product(terrainAndTravelAdvice=[]))
        self.assertIsNone(b["travelAdvisory"])

    def test_bad_answers_are_refused(self):
        # 767 unreadable or misshapen documents are the service's fault
        for data in (b"<html>", b"[]", b'{"products": {}}', b'{"products": [], "areas": {}}'):
            with self.subTest(data), self.assertRaises(caaml.CaamlError):
                caaml.parse(data, "avcan-json", "en")
        with self.assertRaises(caaml.CaamlError):
            followed(data=b"<html>")


class Geometry(unittest.TestCase):
    def test_inner_point_of_concave_shape(self):
        # 767 a U's centroid is in its gap; the point taken is in an arm
        u = [[0, 0], [3, 0], [3, 3], [2, 3], [2, 1], [1, 1], [1, 3], [0, 3], [0, 0]]
        shape = {"type": "Polygon", "coordinates": [u]}
        self.assertTrue(avcan.holds(shape, avcan.inner_point(shape)))
        self.assertFalse(avcan.holds(shape, (1.5, 2)))

    def test_holes_and_nothing(self):
        # 767 a hole is outside; no polygon holds nothing
        ring = square(0, 0, 4)["coordinates"][0]
        holed = {"type": "MultiPolygon", "coordinates": [[ring, square(1, 1, 2)["coordinates"][0]]]}
        self.assertFalse(avcan.holds(holed, (2, 2)))
        self.assertTrue(avcan.holds(holed, (0.5, 2)))
        for geometry in (None, {}, {"type": "Polygon", "coordinates": []}):
            self.assertIsNone(avcan.inner_point(geometry))
            self.assertFalse(avcan.holds(geometry, (0, 0)))

    def test_region_ids(self):
        # 767 eight hex signs of the sub-region's id, upper case; none for a short or missing id
        self.assertEqual(avcan.avcan_region("9c8757d5-a4f5-4373"), "CA-AVCAN-9C8757D5")
        for value in (None, "", "abc"):
            self.assertIsNone(avcan.avcan_region(value))


class Collected(unittest.TestCase):
    def collect(self, fetch):
        _, ca = source()
        return quiet(collect.build, {"sources": [ca]}, fetch, now="2026-12-22T09:00:00Z")

    def test_both_languages_merge_with_the_owner_as_provider(self):
        # 767 english first, french words beside; each forecast credits who wrote it
        doc, ok = self.collect(answers)
        self.assertTrue(ok)
        self.assertEqual(doc["sources"][0]["status"], "ok")
        self.assertEqual(len(doc["bulletins"]), 5)
        providers = {b["source"]["provider"]["name"] for b in doc["bulletins"]}
        self.assertEqual(providers, {"Avalanche Canada", "Parks Canada", "Kananaskis", "Avalanche Québec"})
        for b in doc["bulletins"]:
            self.assertEqual((b["lang"], list(b["translations"])), ("en", ["fr"]))
            self.assertEqual(b["customData"]["RIKI"], {"sourceID": "ca-avalanche-canada"})
        self.assertEqual(doc["duplicates"], [])

    def test_french_missing(self):
        # 767 without french the english stands and the source is partial
        def fetch(url):
            if url == f"{API}/fr/products":
                raise OSError("down")
            return answers(url)

        doc, ok = self.collect(fetch)
        self.assertEqual((doc["sources"][0]["status"], len(doc["bulletins"])), ("partial", 5))
        self.assertNotIn("translations", doc["bulletins"][0])

    def test_subregions_down_fails_the_source(self):
        # 767 without the sub-regions no forecast can be placed
        def fetch(url):
            if url == avcan.AVCAN_SUBREGIONS:
                raise OSError("down")
            return answers(url)

        doc, _ = self.collect(fetch)
        self.assertEqual((doc["sources"][0]["status"], doc["bulletins"]), ("failed", []))

    def test_source_covers_canada_only(self):
        # 767 its own source in both languages, no other claiming a Canadian region
        config, ca = source()
        self.assertEqual([d["url"] for d in ca["bulletins"]], [f"{API}/en/products", f"{API}/fr/products"])
        self.assertEqual(ca["regions"], ["CA"])
        others = [
            s["id"] for s in config["sources"] if s is not ca and collect.covers("CA-AVCAN-9C8757D5", s["regions"])
        ]
        self.assertEqual(others, [])


class Outlines(unittest.TestCase):
    def test_every_bulletin_region_has_an_outline(self):
        # 767 the ids the bulletins name are the outlines' own
        drawn = regions.avalanche_canada(SUBREGIONS)
        self.assertEqual(len(drawn), 14)
        bulletins = quiet(caaml.parse, followed(), "avcan-json", "en")
        self.assertLessEqual({r["regionID"] for b in bulletins for r in b["regions"]}, set(drawn))

    def test_committed_file_holds_them(self):
        # 767 the file in the repo draws every sub-region of the fixture
        with open(regions.path_of(os.path.join(collect._ROOT, "avalanche-regions"), "CA"), encoding="utf-8") as f:
            held = {x["properties"]["id"] for x in json.load(f)["features"]}
        self.assertLessEqual(set(regions.avalanche_canada(SUBREGIONS)), held)

    def test_bad_answers_are_refused(self):
        # 767 nothing to draw is an error, so the committed file is left as it was
        bad = (b"<html>", b"[]", b'{"features": 1}', b'{"features": [1, {}]}', b'{"features": [{"properties": {}}]}')
        for data in bad:
            with self.subTest(data), self.assertRaises((ValueError, regions.RegionsError)):
                regions.avalanche_canada(data)

    def test_update_writes_once(self):
        # 767 written in EAWS's shape, then left alone while the outlines stay
        out = tempfile.mkdtemp()
        service = regions.OUTLINES["CA"]
        self.assertEqual(service["url"], avcan.AVCAN_SUBREGIONS)
        self.assertTrue(quiet(regions.update, "CA", service, out, lambda url: SUBREGIONS, "2026-12-22"))
        self.assertFalse(quiet(regions.update, "CA", service, out, lambda url: SUBREGIONS, "2026-12-23"))


if __name__ == "__main__":
    sys.exit(unittest.main())
