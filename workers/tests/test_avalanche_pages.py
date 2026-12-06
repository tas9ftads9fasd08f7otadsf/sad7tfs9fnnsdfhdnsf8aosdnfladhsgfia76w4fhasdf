"""646 Avalanche services that publish only a web page or a picture, mapped to CAAML."""

import datetime
import os
import unittest

from load import FIXTURES, worker

caaml = worker("avalanche/caaml.py", "caaml")
pages = worker("avalanche/pages.py", "pages")
outline = worker("avalanche/outline.py", "outline")

HERE = os.path.join(FIXTURES, "avalanche", "pages")


def raw(name):
    with open(os.path.join(HERE, name), "rb") as f:
        return f.read()


class Topr(unittest.TestCase):
    def test_level_dates_and_tendency(self):
        # 646 Warsaw times in UTC; a class ending in -icon is not the tendency
        (b,) = caaml.parse(raw("topr-pl.html"), "topr-html", "pl")
        self.assertEqual(b["regions"], [{"regionID": "PL-12"}])
        self.assertEqual(b["dangerRatings"], [{"mainValue": "low"}])
        self.assertEqual(b["publicationTime"], "2026-12-05T17:03:00Z")
        self.assertEqual(b["validTime"]["endTime"], "2026-12-06T19:00:00Z")
        self.assertEqual(b["tendency"], [{"tendencyType": "steady"}])
        self.assertTrue(b["avalancheActivity"]["comment"].startswith("Niedawne opady"))
        self.assertNotIn("Komentarz", b["avalancheActivity"]["comment"])

    def test_languages_share_ids(self):
        # 646 Polish and English pages are one bulletin, merged as translations
        pl = caaml.parse(raw("topr-pl.html"), "topr-html", "pl")
        en = caaml.parse(raw("topr-en.html"), "topr-html", "en")
        self.assertEqual([b["bulletinID"] for b in pl], [b["bulletinID"] for b in en])
        self.assertEqual(en[0]["tendency"], [{"tendencyType": "steady"}])

    def test_no_distinct_problem_has_no_aspects(self):
        # 646 its compass is all lit, which says no aspect
        (b,) = caaml.parse(raw("topr-pl.html"), "topr-html", "pl")
        self.assertEqual(b["avalancheProblems"], [{"problemType": "no_distinct_avalanche_problem"}])

    def test_problem_aspects_from_compass(self):
        # 646 a wind slab lit on N and E only
        page = raw("topr-pl.html").decode().replace("no_distinct_avalanche_problem", "wind_slab")
        lit = page.split('class="exposure-active"')
        page = lit[0] + "".join(
            ('class="exposure-active"' if i in (0, 2) else 'class="exposure-inactive"') + part
            for i, part in enumerate(lit[1:])
        )
        (b,) = caaml.parse(page.encode(), "topr-html", "pl")
        self.assertEqual(b["avalancheProblems"], [{"problemType": "wind_slab", "aspects": ["N", "E"]}])

    def test_level_words_and_no_level(self):
        # 646 the number before the dash, no_rating without one
        page = raw("topr-pl.html").decode().replace("<strong>1 – niski</strong>", "<strong>4 – wysoki</strong>")
        self.assertEqual(caaml.parse(page.encode(), "topr-html", "pl")[0]["dangerRatings"], [{"mainValue": "high"}])
        page = page.replace("<strong>4 – wysoki</strong>", "<strong>brak</strong>")
        self.assertEqual(
            caaml.parse(page.encode(), "topr-html", "pl")[0]["dangerRatings"], [{"mainValue": "no_rating"}]
        )

    def test_page_without_bulletin_raises(self):
        # 646 a redesigned page fails loudly, not with no bulletin
        with self.assertRaises(caaml.CaamlError):
            caaml.parse(b"<html><body><p>Lawiny</p></body></html>", "topr-html", "pl")


class Livigno(unittest.TestCase):
    def test_bands_problem_and_texts(self):
        # 646 alpine 2, treeline 1, below 1: above and below the treeline
        (b,) = caaml.parse(raw("livigno-en.html"), "livigno-html", "en")
        self.assertEqual(
            b["dangerRatings"],
            [
                {"mainValue": "moderate", "elevation": {"lowerBound": "treeline"}},
                {"mainValue": "low", "elevation": {"upperBound": "treeline"}},
            ],
        )
        self.assertEqual(b["publicationTime"], "2026-12-06T07:00:00Z")
        self.assertEqual(
            b["avalancheProblems"], [{"problemType": "persistent_weak_layers", "aspects": ["N", "NE", "E", "W", "NW"]}]
        )
        self.assertIn("persistent weak layers", b["avalancheActivity"]["comment"])
        self.assertIn("Off-piste", b["travelAdvisory"]["comment"])
        self.assertIn("wind-affected", b["snowpackStructure"]["comment"])
        self.assertIn("Clear sky", b["weatherForecast"]["comment"])

    def test_same_bands_one_rating(self):
        # 646 one level everywhere is one rating without elevation
        bands = {"alpine": "low", "treeline": "low", "below_treeline": "low"}
        self.assertEqual(pages._bands(bands), [{"mainValue": "low"}])

    def test_treeline_counts_above(self):
        # 646 a higher treeline than alpine level is the level above
        bands = {"alpine": "low", "treeline": "considerable", "below_treeline": "moderate"}
        self.assertEqual(pages._bands(bands)[0], {"mainValue": "considerable", "elevation": {"lowerBound": "treeline"}})

    def test_italian_page_and_month(self):
        # 646 Italian month names, the same ID as the English page
        it = raw("livigno-it.html")
        self.assertEqual(
            caaml.parse(it, "livigno-html", "it")[0]["bulletinID"],
            caaml.parse(raw("livigno-en.html"), "livigno-html", "en")[0]["bulletinID"],
        )
        (b,) = caaml.parse(it.replace(b"06 DEC 2026", b"06 DIC 2026"), "livigno-html", "it")
        self.assertEqual(b["publicationTime"], "2026-12-06T07:00:00Z")

    def test_without_issue_date_raises(self):
        # 646 no date is no bulletin to trust
        with self.assertRaises(caaml.CaamlError):
            caaml.parse(raw("livigno-en.html").replace(b"previsione", b"x"), "livigno-html", "en")


class Fmi(unittest.TestCase):
    NOW = datetime.datetime(2026, 12, 6, 9, 0, tzinfo=datetime.timezone.utc)

    def test_each_area_with_its_pictures(self):
        # 646 six areas, each with its graph and the map in the bulletin's language
        found = pages.fmi(raw("fmi.png"), "sv", self.NOW)
        self.assertEqual([b["regions"][0]["regionID"] for b in found], [f"FI-0{i}" for i in range(1, 7)])
        photos = found[1]["customData"]["ALBINA"]["bulletinPhotos"]
        self.assertEqual(photos[0]["url"], pages.FMI + "show-graph.php?location=Saariselk%C3%A4")
        self.assertEqual(photos[0]["microRegionId"], "FI-02")
        self.assertEqual(photos[1]["url"], pages.FMI + "show-map.php?lang=sv")
        self.assertEqual(found[0]["dangerRatings"], [{"mainValue": "no_rating"}])

    def test_valid_the_helsinki_day(self):
        # 646 22:30 UTC is already the next day in Helsinki
        late = datetime.datetime(2026, 12, 6, 22, 30, tzinfo=datetime.timezone.utc)
        (b, *_) = pages.fmi(raw("fmi.png"), "fi", late)
        self.assertEqual(b["validTime"], {"startTime": "2026-12-06T22:00:00Z", "endTime": "2026-12-07T22:00:00Z"})
        self.assertEqual(b["bulletinID"], "fmi-FI-01-2026-12-07")

    def test_photos_survive_parsing(self):
        # 646 the app reads them from ALBINA's bulletinPhotos
        found = caaml.parse(raw("fmi.png"), "fmi-png", "en")
        self.assertEqual(len(found[0]["customData"]["ALBINA"]["bulletinPhotos"]), 2)

    def test_not_a_png_raises(self):
        # 646 an error page instead of the map is no bulletin
        with self.assertRaises(caaml.CaamlError):
            caaml.parse(b"<html>gone</html>", "fmi-png", "en")


class Formats(unittest.TestCase):
    def test_every_page_format_is_parsed(self):
        # 646 the config's validator and the collector know them
        for fmt in pages.FORMATS:
            self.assertIn(fmt, caaml.FORMATS)

    def test_page_source_replaces_by_name_only(self):
        # 646 Livigno's page must not hide AINEVA's CAAML for the same region
        page = {"name": "ALPSOLUT", "regions": ["IT-25-SO-LI"], "bulletins": [{"format": "livigno-html"}]}
        aineva = {"name": "AINEVA", "regions": ["IT-25-SO-LI"]}
        self.assertFalse(outline.replaced(aineva, [page]))
        self.assertTrue(outline.replaced({"name": "ALPSOLUT", "regions": ["IT-25-SO-LI"]}, [page]))

    def test_caaml_source_still_replaces_by_regions(self):
        # 646 a source with data stands in for a service it covers
        own = {"name": "Górskie OPR", "regions": ["PL"], "bulletins": [{"format": "gopr-json"}]}
        self.assertTrue(outline.replaced({"name": "Other", "regions": ["PL"]}, [own]))
        self.assertFalse(outline.from_pages({"bulletins": []}))


if __name__ == "__main__":
    unittest.main()
