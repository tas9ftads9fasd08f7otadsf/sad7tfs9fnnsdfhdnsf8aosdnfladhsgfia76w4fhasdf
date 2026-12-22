"""758 Japan Avalanche Network's six areas, read from its list and bulletin pages."""

import io
import json
import os
import re
import unittest
from contextlib import redirect_stdout
from unittest import mock

from load import FIXTURES, worker

caaml = worker("avalanche/caaml.py", "caaml")
collect = worker("avalanche/collect.py", "collect")
pages = worker("avalanche/pages.py", "pages")
regions = worker("avalanche/regions.py")

HERE = os.path.join(FIXTURES, "avalanche", "pages")
LIST = "https://data.nadare.jp/avalanche_informations?area_id={}&locale=en"


def raw(name):
    with open(os.path.join(HERE, f"{name}-2026-12-22.html"), "rb") as f:
        return f.read()


def configured():
    with open(os.path.join(collect._ROOT, "config", "avalanche-bulletins.json"), encoding="utf-8") as f:
        return next(s for s in json.load(f)["sources"] if s["id"] == "jp-jan")


def read(listed=None, page=None, area="6"):
    listed = listed or raw("jan-list-6")
    page = page or raw("jan-11563")
    found = caaml.follow(listed, "jan-html", LIST.format(area), lambda url: page)
    return caaml.parse(found, "jan-html", "en")


def page_with(old, new, count=0):
    text = raw("jan-11563").decode()
    assert re.search(old, text), old
    return re.sub(old, new, text, count=count).encode()


class Listed(unittest.TestCase):
    def test_newest_row_and_its_page(self):
        # 758 the first row's bulletin page is asked for, in English
        asked = []
        caaml.follow(raw("jan-list-6"), "jan-html", LIST.format(6), lambda url: asked.append(url) or b"")
        self.assertEqual(asked, ["https://data.nadare.jp/avalanche_informations/11563?locale=en"])

    def test_area_without_bulletin(self):
        # 758 an empty table is an area with nothing, no page asked
        listed = re.sub(rb"<tbody>.*</tbody>", b"<tbody>\n</tbody>", raw("jan-list-6"), flags=re.S)
        self.assertIsNone(caaml.follow(listed, "jan-html", LIST.format(6), self.fail))

    def test_redesigned_list_raises(self):
        # 758 no table, a row without three levels, or another area's rows fail loudly
        listed = raw("jan-list-6")
        cases = {
            "no JAN bulletin table": b"<html><body><ul></ul></body></html>",
            "three levels": listed.replace(b"/assets/icon_", b"/assets/level_"),
            "is not SW Hokkaido's": listed.replace(b"SW Hokkaido", b"Hakuba"),
        }
        for message, data in cases.items():
            with self.subTest(message), self.assertRaisesRegex(caaml.CaamlError, message):
                caaml.follow(data, "jan-html", LIST.format(6), self.fail)

    def test_unknown_area_and_bad_bytes(self):
        # 758
        for url, data in ((LIST.format(9), raw("jan-list-6")), (LIST.format(6), b"\xff\xfe")):
            with self.subTest(url=url), self.assertRaises(caaml.CaamlError):
                caaml.follow(data, "jan-html", url, self.fail)

    def test_other_formats_are_their_own_document(self):
        # 758 only a listing format leads anywhere
        self.assertEqual(caaml.follow(b"x", "topr-html", "https://x", self.fail), b"x")


class Bulletin(unittest.TestCase):
    def test_levels_bands_and_times(self):
        # 758 ALP 3, TL 3, BTL 2 of 07:00 in Tokyo, ending at 22:00 as JAN's rules ask
        (b,) = read()
        self.assertEqual(b["regions"], [{"regionID": "JP-JAN-SW-HOKKAIDO", "name": "SW Hokkaido"}])
        self.assertEqual(
            b["dangerRatings"],
            [
                {"mainValue": "considerable", "elevation": {"lowerBound": "treeline"}},
                {"mainValue": "moderate", "elevation": {"upperBound": "treeline"}},
            ],
        )
        self.assertEqual(b["validTime"], {"startTime": "2026-12-21T22:00:00Z", "endTime": "2026-12-22T13:00:00Z"})
        self.assertEqual(
            b["customData"]["JAN"]["bands"],
            {"alpine": "considerable", "treeline": "considerable", "below_treeline": "moderate"},
        )
        self.assertEqual(b["customData"]["JAN"]["confidence"]["alpine"], "Fair")
        self.assertIn("not a forecast", b["highlights"])

    def test_issued_at_or_after_22_is_born_expired(self):
        # 771 22:00 ends the issue day, never the next one
        for hour, start in (("22:00", "2026-12-22T13:00:00Z"), ("23:00", "2026-12-22T14:00:00Z")):
            listed = raw("jan-list-6").replace(b"2026/12/22 07:00", f"2026/12/22 {hour}".encode())
            with self.subTest(hour=hour):
                self.assertEqual(read(listed)[0]["validTime"], {"startTime": start, "endTime": start})

    def test_notice_and_link(self):
        # 771 the card's text says what JAN asks, with the bulletin's own page
        url = "https://data.nadare.jp/avalanche_informations/11563?locale=en"
        (b,) = read()
        for said in (pages.JAN_CURRENT, "Not for use inside ski resorts.", "Issued 2026/12/22 07:00 JST", url):
            self.assertIn(said, b["highlights"])
        self.assertIn("valid until 22:00 JST", b["highlights"])
        self.assertEqual(b["customData"]["RIKI"]["provider"], {"name": pages.JAN_PROVIDER, "website": url})

    def test_notice_without_jans_sentence(self):
        # 771 the notice stands where the page drops its disclaimer
        (b,) = read(page=page_with("The danger rating posted is based on", "Posted on"))
        self.assertTrue(b["highlights"].startswith(pages.JAN_CURRENT))

    def test_level_words(self):
        # 758 every word of JAN's scale, and an unknown one fails
        for word, value in pages.JAN_LEVELS.items():
            listed = re.sub(rb'alt="(Considerable|Moderate)"', f'alt="{word}"'.encode(), raw("jan-list-6"))
            with self.subTest(word=word):
                self.assertEqual(read(listed)[0]["dangerRatings"], [{"mainValue": value}])
        with self.assertRaisesRegex(caaml.CaamlError, "unknown JAN danger level"):
            read(raw("jan-list-6").replace(b'alt="Moderate"', b'alt="Scary"'))

    def test_texts_and_photo(self):
        # 758 advice, the three summary cards and the bulletin's picture
        (b,) = read()
        self.assertTrue(b["travelAdvisory"]["comment"].startswith("Another significant storm"))
        self.assertTrue(b["avalancheActivity"]["comment"].startswith("On Dec 20"))
        self.assertTrue(b["snowpackStructure"]["comment"].startswith("Up to 50cm"))
        self.assertTrue(b["weatherForecast"]["comment"].startswith("Morning snow"))
        (photo,) = b["customData"]["ALBINA"]["bulletinPhotos"]
        self.assertTrue(photo["url"].endswith("/11563.png"))
        self.assertEqual(photo["microRegionId"], "JP-JAN-SW-HOKKAIDO")

    def test_without_picture(self):
        # 758
        (b,) = read(page=page_with("rails/active_storage", "gone"))
        self.assertNotIn("ALBINA", b["customData"])

    def test_problems(self):
        # 758 sectors, likelihood and sizes from the pictures' names
        storm, wind, loose = read()[0]["avalancheProblems"]
        self.assertEqual([p["problemType"] for p in (storm, wind, loose)], ["new_snow", "wind_slab", "new_snow"])
        self.assertEqual(storm["aspects"], list(caaml.ASPECTS))
        self.assertNotIn("elevation", storm)
        self.assertEqual(wind["aspects"], ["N", "NE", "E", "SE", "S"])
        self.assertEqual(wind["elevation"], {"lowerBound": "treeline"})
        self.assertEqual(wind["customData"]["JAN"]["likelihood"], "possible")
        self.assertEqual(wind["customData"]["JAN"]["size"], [1.0, 2.0])
        self.assertEqual(wind["customData"]["JAN"]["sectors"]["treeline"]["N"], "b")
        self.assertEqual((storm["avalancheSize"], loose["avalancheSize"]), (2, 1))
        self.assertTrue(wind["comment"].startswith("Fresh wind slabs"))

    def test_below_treeline_only_and_half_sizes(self):
        # 758 a problem under the trees alone, its size 2.5 cut to CAAML's 2
        page = raw("jan-11563").decode()
        # the storm slab's sixteen sectors come first
        page = re.sub(r"info2_(alp|tl)_", "none_", page, count=16).replace("size_25_off", "size_25_on", 1)
        storm = read(page=page.encode())[0]["avalancheProblems"][0]
        self.assertEqual(storm["elevation"], {"upperBound": "treeline"})
        self.assertEqual(storm["avalancheSize"], 2)

    def test_every_problem_name(self):
        # 758 JAN's names to EAWS's, and an unknown one fails
        for name, kind in pages.JAN_PROBLEMS.items():
            with self.subTest(name=name):
                wind = read(page=page_with("Wind slab", name.title()))[0]["avalancheProblems"][1]
                self.assertEqual(wind["problemType"], kind)
        with self.assertRaisesRegex(caaml.CaamlError, "unknown JAN avalanche problem"):
            read(page=page_with("Wind slab", "Ice fall"))

    def test_no_problems_and_no_rating(self):
        # 758 the season's closing bulletin: no rating, no problem, its advice kept
        (b,) = read(raw("jan-list-2"), raw("jan-10574"), "2")
        self.assertEqual(b["dangerRatings"], [{"mainValue": "no_rating"}])
        self.assertNotIn("avalancheProblems", b)
        self.assertNotIn("avalancheActivity", b)
        self.assertIn("season is", b["travelAdvisory"]["comment"])

    def test_page_layout_change_raises(self):
        # 758 a lost section, compass or likelihood is an error, never an empty bulletin
        cases = {
            "no 'Travel and Terrain Advice'": page_with("Travel and Terrain Advice", "Advice"),
            "no 'Avalanche Problem'": page_with(r"Avalanche Problem\b", "Problems"),
            "no '概要'": page_with("概要", "Summary"),
            "no aspect or likelihood": page_with("info2_", "rose_"),
            "names no aspect": page_with("_on-", "_lit-"),
            "is not SW Hokkaido's": page_with(r"SW Hokkaido\s*</h2>", "Hakuba</h2>"),
        }
        for message, data in cases.items():
            with self.subTest(message), self.assertRaisesRegex(caaml.CaamlError, message):
                read(page=data)


class Collected(unittest.TestCase):
    def config(self, **changed):
        return {"settings": {"season": ["11-01", "05-31"]}, "sources": [configured() | changed]}

    def build(self, config, answers, now="2026-12-22T09:00:00Z", previous=None):
        with redirect_stdout(io.StringIO()) as log, mock.patch.object(collect.time, "sleep") as sleep:
            doc, _ = collect.build(config, answers, previous, now=now)
        return doc, log.getvalue(), sleep

    def answers(self, url):
        if "/avalanche_informations/" in url:
            return raw("jan-11563")
        if "area_id=6&" in url:
            return raw("jan-list-6")
        # every other area's table is empty here
        return b"<table><tbody></tbody></table>"

    def test_areas_without_bulletin_are_left_out(self):
        # 758 five areas with nothing do not fail the sixth, and requests keep the crawl delay
        doc, _, sleep = self.build(self.config(), self.answers)
        self.assertEqual([b["bulletinID"] for b in doc["bulletins"]], ["jan-11563"])
        self.assertEqual(doc["sources"][0]["status"], "ok")
        self.assertEqual(sleep.call_args_list, [mock.call(1)] * 7)

    def test_nothing_anywhere_is_no_failure_out_of_season(self):
        # 758
        doc, _, _ = self.build(self.config(), lambda url: b"<tbody></tbody>")
        self.assertEqual(doc["sources"][0]["status"], "out-of-season")

    def test_layout_change_fails_the_source(self):
        # 758
        doc, _, _ = self.build(self.config(), lambda url: b"<html></html>")
        self.assertEqual(doc["sources"][0]["status"], "failed")
        self.assertIn("no JAN bulletin table", doc["sources"][0]["documents"][0]["error"])

    def test_full_bulletin_in_the_standard_format(self):
        # 771 as configured: levels, texts, problems and picture, named and linked like any other
        doc, _, _ = self.build({"settings": {}, "sources": [configured()]}, self.answers)
        (b,) = doc["bulletins"]
        url = "https://data.nadare.jp/avalanche_informations/11563?locale=en"
        self.assertEqual(b["source"]["provider"], {"name": pages.JAN_PROVIDER, "website": url})
        self.assertEqual(configured()["provider"], pages.JAN_PROVIDER)
        self.assertEqual(b["customData"]["RIKI"], {"sourceID": "jp-jan"})
        self.assertEqual(b["publicationTime"], "2026-12-21T22:00:00Z")
        self.assertEqual(b["validTime"]["endTime"], "2026-12-22T13:00:00Z")
        self.assertEqual([r["mainValue"] for r in b["dangerRatings"]], ["considerable", "moderate"])
        self.assertEqual(len(b["customData"]["JAN"]["bands"]), 3)
        for key in ("travelAdvisory", "avalancheActivity", "snowpackStructure", "weatherForecast"):
            self.assertTrue(b[key]["comment"], key)
        self.assertEqual(len(b["avalancheProblems"]), 3)
        self.assertEqual(len(b["customData"]["ALBINA"]["bulletinPhotos"]), 1)

    def test_no_rating_band_stays_no_rating(self):
        # 771 one unrated band is told as such, never as a level
        listed = raw("jan-list-6").replace(b'alt="Moderate"', b'alt="No rating"')

        def answers(url):
            return listed if "area_id=6&" in url else self.answers(url)

        (b,) = self.build(self.config(), answers)[0]["bulletins"]
        self.assertEqual(b["customData"]["JAN"]["bands"]["below_treeline"], "no_rating")
        self.assertEqual(b["dangerRatings"][1]["mainValue"], "no_rating")

    def test_stays_after_22_until_the_next_one(self):
        # 771 ended at 22:00 JST, still published at the season's run hours with its own end
        previous = None
        for now in ("12-22T13:00:00", "12-22T14:15:00", "12-22T18:15:00", "12-22T22:00:00", "12-23T18:15:00"):
            with self.subTest(now=now):
                previous, _, _ = self.build(self.config(), self.answers, f"2026-{now}Z", previous)
                (b,) = previous["bulletins"]
                self.assertEqual(b["validTime"]["endTime"], "2026-12-22T13:00:00Z")
                self.assertEqual(len(collect.by_continent(previous)[0]["asia"]["bulletins"]), 1)

    def test_next_morning_replaces_it(self):
        # 771
        listed = raw("jan-list-6").replace(b"2026/12/22 07:00", b"2026/12/23 07:00")

        def answers(url):
            return listed if "area_id=6&" in url else self.answers(url)

        previous, _, _ = self.build(self.config(), self.answers)
        doc, _, _ = self.build(self.config(), answers, "2026-12-22T22:15:00Z", previous)
        (b,) = doc["bulletins"]
        self.assertEqual(b["publicationTime"], "2026-12-22T22:00:00Z")

    def test_a_source_awaiting_permission_is_not_fetched(self):
        # 771 not one request, nothing of theirs published
        fake = {"id": "xx-fake", "awaits": "a permission", "bulletins": [{"language": "en", "url": "https://x"}]}
        doc, log, _ = self.build({"settings": {}, "sources": [fake]}, self.fail)
        self.assertEqual((doc["sources"], doc["bulletins"]), ([], []))
        self.assertIn("xx-fake: left out, awaits a permission", log)


class Configured(unittest.TestCase):
    def test_every_area_is_asked(self):
        # 758
        source = configured()
        self.assertEqual(sorted(source["microRegions"]), sorted(pages.JAN_AREAS))
        self.assertEqual(source["crawlDelaySeconds"], 1)


# a summit each of JAN's area maps names, lon lat
SUMMITS = {
    "JP-JAN-TATEYAMA": (137.617, 36.576),
    "JP-JAN-HAKUBA": (137.759, 36.759),
    "JP-JAN-MYOKO": (138.114, 36.891),
    "JP-JAN-KAGURA": (138.930, 36.837),
    "JP-JAN-SW-HOKKAIDO": (140.811, 42.827),
    "JP-JAN-CENTRAL-HOKKAIDO": (142.854, 43.664),
}


def inside(point, ring):
    x, y, within = *point, False
    for (ax, ay), (bx, by) in zip(ring, ring[1:]):
        if (ay > y) != (by > y) and x < (bx - ax) * (y - ay) / (by - ay) + ax:
            within = not within
    return within


class Outlines(unittest.TestCase):
    def setUp(self):
        self.path = regions.path_of(os.path.join(regions._ROOT, "avalanche-regions"), "JP")

    def test_one_outline_an_area_around_its_summit(self):
        # 758 drawn by hand: each holds its own summit and no other's
        features = regions.existing(self.path)
        self.assertEqual(
            sorted(f["properties"]["id"] for f in features), sorted(rid for rid, _ in pages.JAN_AREAS.values())
        )
        for f in features:
            rid = f["properties"]["id"]
            (ring,) = f["geometry"]["coordinates"][0]
            self.assertEqual(ring[0], ring[-1])
            self.assertEqual([r for r, p in SUMMITS.items() if inside(p, ring)], [rid])

    def test_written_as_the_other_outlines(self):
        # 758 one feature a line, as regions.py writes, so AVK can merge it
        with open(self.path, encoding="utf-8") as f:
            self.assertEqual(f.read(), regions.dumps(regions.existing(self.path)))


if __name__ == "__main__":
    unittest.main()
