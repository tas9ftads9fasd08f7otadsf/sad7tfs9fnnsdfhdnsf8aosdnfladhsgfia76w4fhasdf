"""765 Iceland from IMO's timeline: level words, days, regions, a feed empty or standing still."""

import json
import os
import unittest

from load import FIXTURES, WORKERS, worker

caaml = worker("avalanche/caaml.py", "caaml")
mapped = worker("avalanche/mapped.py", "mapped")
collect = worker("avalanche/collect.py")

HERE = os.path.join(FIXTURES, "avalanche", "mapped")
ROOT = os.path.dirname(WORKERS)
AREAS = ["AF", "EY", "SV", "TN", "VN"]
TODAY = "2026-12-22T10:00:00Z"


def raw(language):
    with open(os.path.join(HERE, f"imo-timeline-{language}.json"), "rb") as f:
        return f.read()


def parse(doc, language="en"):
    data = doc if isinstance(doc, bytes) else json.dumps(doc).encode()
    return caaml.parse(data, "imo-json", language)


def day(danger="Stable", key="2026-12-22T00:00:00Z", code="SV", **area):
    return {"timeline": {key: {code: {"danger": danger, **area}}}}


def configured():
    with open(os.path.join(ROOT, "config", "avalanche-bulletins.json"), encoding="utf-8") as f:
        config = json.load(f)
    return next(s for s in config["sources"] if s["id"] == "is-imo")


def build(pages, now=TODAY):
    """The configured source alone, run over `pages` by language."""
    source = configured()
    answers = {d["url"]: pages[d["language"]] for d in source["bulletins"]}
    doc, ok = collect.build({"sources": [dict(source, regionNames=None)]}, answers.__getitem__, now=now)
    return doc, doc["sources"][0], ok


class Levels(unittest.TestCase):
    def test_words_of_imos_scale(self):
        # 765 vedur.is's colour for each word, and its legend's name for the colour
        cases = [
            ("Stable", "low"),  # green, „Lítil hætta“
            ("StableToModerate", "moderate"),  # yellow, „Nokkur hætta“
            ("ModerateToPoor", "considerable"),  # orange, „Töluverð hætta“
            ("Poor", "high"),  # red, „Mikil hætta“
            ("Unstable", "very_high"),  # black, „Mjög mikil hætta“
        ]
        for word, level in cases:
            with self.subTest(word=word):
                self.assertEqual(parse(day(word))[0]["dangerRatings"], [{"mainValue": level}])

    def test_unknown_word_is_not_rated(self):
        # 765 a word the scale lacks is never guessed
        for word in ("Extreme", "stable", "", "  ", "3"):
            with self.subTest(word=word):
                found = parse(day(word))
                self.assertEqual([b["dangerRatings"][0]["mainValue"] for b in found], ["no_rating"])

    def test_no_forecast_and_no_word_give_no_bulletin(self):
        # 765 the grey „no forecast in force“ is not a bulletin, nor is an area without a word
        for word in ("NoForecast", None, 3, ["Poor"]):
            with self.subTest(word=word):
                self.assertEqual(parse(day(word)), [])


class Timeline(unittest.TestCase):
    def test_answer_of_the_day(self):
        # 765 three days of five regions, each a day from Iceland's midnight
        found = parse(raw("en"))
        self.assertEqual(len(found), 15)
        self.assertEqual(sorted({r["regionID"] for b in found for r in b["regions"]}), [f"IS-{a}" for a in AREAS])
        first = found[0]
        self.assertEqual(first["bulletinID"], "imo-AF-2026-12-22")
        self.assertEqual(first["regions"], [{"regionID": "IS-AF", "name": "Austfirðir"}])
        self.assertEqual(first["validTime"], {"startTime": "2026-12-22T00:00:00Z", "endTime": "2026-12-23T00:00:00Z"})
        self.assertEqual(first["dangerRatings"], [{"mainValue": "low"}])
        self.assertIn("snow that fell on Monday", first["snowpackStructure"]["comment"])
        self.assertNotIn("publicationTime", first)

    def test_missing_region_and_broken_area(self):
        # 765 a region the day leaves out, or gives as no object, is simply not told
        doc = json.loads(raw("en"))
        areas = doc["timeline"]["2026-12-22T00:00:00Z"]
        del areas["EY"]
        areas["TN"] = None
        self.assertEqual(len(parse(doc)), 13)

    def test_area_without_name_or_snowpack(self):
        # 765 only the word is needed
        found = parse(day())[0]
        self.assertEqual(found["regions"], [{"regionID": "IS-SV"}])
        self.assertFalse(found.get("snowpackStructure"))

    def test_days_that_are_none(self):
        # 765 a key that is no day, or a day without areas, is passed over
        for doc in (day(key="today"), day(key=""), {"timeline": {"2026-12-22T00:00:00Z": []}}, {"timeline": {}}):
            with self.subTest(doc=doc):
                self.assertEqual(parse(doc), [])

    def test_not_a_timeline(self):
        # 765 an error page or another shape fails instead of reading as a quiet day
        for data in (b"<html>", b"[]", b'{"statusCode": 404}', b'{"timeline": []}', raw("en")[:200]):
            with self.subTest(data=data[:30]):
                with self.assertRaises(caaml.CaamlError):
                    parse(data)


class Run(unittest.TestCase):
    def test_both_languages_make_one_bulletin(self):
        # 765 Icelandic whole, English as its translation
        doc, entry, ok = build({"is": raw("is"), "en": raw("en")})
        self.assertEqual((entry["status"], ok, len(doc["bulletins"])), ("ok", True, 15))
        self.assertNotIn("staleSince", entry)
        first = doc["bulletins"][0]
        self.assertEqual(first["lang"], "is")
        self.assertIn("nýr snjór", first["snowpackStructure"]["comment"])
        self.assertIn("snow", first["translations"]["en"]["snowpackStructure"]["comment"])

    def test_empty_timeline(self):
        # 765 nothing forecast rests the source instead of passing as read
        empty = json.dumps({"timeline": {}}).encode()
        doc, entry, ok = build({"is": empty, "en": empty})
        self.assertEqual((entry["status"], ok, doc["bulletins"]), ("out-of-season", True, []))

    def test_day_past_validity_is_dropped(self):
        # 765 a day ended over two days ago is no longer shown
        doc, _, _ = build({"is": raw("is"), "en": raw("en")}, now="2026-12-26T10:00:00Z")
        self.assertEqual({b["validTime"]["startTime"][:10] for b in doc["bulletins"]}, {"2026-12-24"})

    def test_standing_timeline_is_stale(self):
        # 765 a feed still on the same days a week later says since when
        doc, entry, _ = build({"is": raw("is"), "en": raw("en")}, now="2027-01-02T10:00:00Z")
        self.assertEqual(entry["staleSince"], "2026-12-24T00:00:00Z")
        self.assertEqual(doc["bulletins"], [])

    def test_summer_is_no_news(self):
        # 765 out of IMO's season old days are not reported stale
        _, entry, _ = build({"is": raw("is"), "en": raw("en")}, now="2027-07-01T10:00:00Z")
        self.assertNotIn("staleSince", entry)


class Regions(unittest.TestCase):
    def test_outlines_of_eaws(self):
        # 765 four of IMO's areas are EAWS micro-regions; its newer EY has no outline yet
        with open(os.path.join(ROOT, "avalanche", "europe", "regions.geojson.json"), encoding="utf-8") as f:
            outlined = {p["properties"]["id"] for p in json.load(f)["features"]}
        ours = {f"IS-{a}" for a in AREAS}
        self.assertEqual({r for r in outlined if r.startswith("IS")}, ours - {"IS-EY"})


if __name__ == "__main__":
    unittest.main()
