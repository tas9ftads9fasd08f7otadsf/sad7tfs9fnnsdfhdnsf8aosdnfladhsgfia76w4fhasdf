"""669 A source out of season or standing still is told apart from one that failed."""

import io
import json
import os
import sys
import unittest
import urllib.error
from contextlib import redirect_stdout

from load import FIXTURES, worker

collect = worker("avalanche/collect.py")
MAPPED = os.path.join(FIXTURES, "avalanche", "mapped")
NORTH = ["11-01", "05-31"]
SOUTH = ["06-01", "10-31"]


def raw(name):
    with open(os.path.join(MAPPED, name), "rb") as f:
        return f.read()


def quiet(fn, *args, **kwargs):
    with redirect_stdout(io.StringIO()) as out:
        result = fn(*args, **kwargs)
    return result, out.getvalue()


def fetcher(pages, gone=(404,)):
    """Answers from `pages`; a missing page is the server's `gone[0]`, or a reset for None."""

    def fetch(url):
        if url in pages:
            return pages[url]
        if gone[0] is None:
            raise OSError(f"{url}: connection reset")
        raise OSError(f"{url}: HTTP Error {gone[0]}") from urllib.error.HTTPError(url, gone[0], "x", {}, None)

    return fetch


def source(sid, fmt, url, language="en", **extra):
    return {
        "id": sid,
        "primaryLanguage": language,
        "bulletins": [{"language": language, "format": fmt, "url": url}],
        **extra,
    }


UA = source("ua-ukrhmc", "ukrhmc-json", "https://ua.test/snigo.json")
IS = source("is-imo", "imo-json", "https://is.test/timeline")
AEMET = source("es-aemet", "aemet-xml", "https://ae.test/p18tarn1.xml", "es")
AT03 = source("at-03", "caaml6-json", "https://at03.test/latest/AT-03_de_CAAMLv6.json", "de")
TODAY = "2026-12-10T16:15:00Z"


def build(sources, pages, now=TODAY, season=NORTH, gone=(404,)):
    config = {"settings": {"season": season} if season else {}, "sources": sources}
    (doc, ok), log = quiet(collect.build, config, fetcher(pages, gone), now=now)
    return {s["id"]: s for s in doc["sources"]}, ok, log


class Season(unittest.TestCase):
    def test_in_season(self):
        # 669 a table of days: the north runs over New Year, the south does not
        cases = [
            (NORTH, "2026-12-10", True),
            (NORTH, "2026-11-01", True),
            (NORTH, "2026-05-31", True),
            (NORTH, "2026-06-01", False),
            (NORTH, "2026-10-31", False),
            (NORTH, "2027-01-01", True),
            (SOUTH, "2026-07-15", True),
            (SOUTH, "2026-06-01", True),
            (SOUTH, "2026-10-31", True),
            (SOUTH, "2026-12-10", False),
            (["03-01", "03-01"], "2026-03-01", True),
            (["03-01", "03-01"], "2026-03-02", False),
            (None, "2026-07-15", True),
            ([], "2026-07-15", True),
        ]
        for season, day, expected in cases:
            with self.subTest(season=season, day=day):
                self.assertEqual(collect.in_season(season, day), expected)

    def test_stale_since(self):
        # 669 seven days old is still fresh; a second more is stale
        self.assertIsNone(collect.stale_since("2026-12-03T16:15:00Z", TODAY))
        self.assertEqual(collect.stale_since("2026-12-03T16:14:59Z", TODAY), "2026-12-03T16:14:59Z")
        self.assertIsNone(collect.stale_since(None, TODAY))

    def test_newest_across_languages(self):
        # 669 the newest bulletin of any language, by publication, else by its start
        parsed = {
            "en": [{"publicationTime": "2026-12-01T10:00:00Z"}],
            "de": [{"validTime": {"startTime": "2026-12-02T10:00:00Z"}}, {}],
        }
        self.assertEqual(collect.newest(parsed), "2026-12-02T10:00:00Z")
        self.assertIsNone(collect.newest({}))
        self.assertIsNone(collect.newest({"en": [{}]}))


class Stale(unittest.TestCase):
    def test_ukraine_stands_since_december_2024(self):
        # 669 meteo.gov.ua's map as of 2026-12-10 still says UPD 23.12.2024: answering, standing still
        sources, ok, log = build([UA], {UA["bulletins"][0]["url"]: raw("ukrhmc.json")})
        ua = sources["ua-ukrhmc"]
        self.assertEqual(ua["status"], "ok")
        self.assertEqual(ua["staleSince"], "2024-12-23T11:00:00Z")
        self.assertIn("::warning::ua-ukrhmc: stale since 2024-12-23", log)

    def test_iceland_stands_since_december_2025(self):
        # 765 669 a timeline that never moves on from a year-old day says since when
        frozen = b'{"timeline": {"2025-12-15T00:00:00Z": {"SV": {"danger": "Stable"}}}}'
        sources, _, _ = build([IS], {IS["bulletins"][0]["url"]: frozen})
        self.assertEqual(sources["is-imo"]["staleSince"], "2025-12-15T00:00:00Z")

    def test_out_of_season_old_bulletins_are_no_news(self):
        # 669 in summer a winter service's last bulletin is old by nature: no warning
        sources, _, log = build([UA], {UA["bulletins"][0]["url"]: raw("ukrhmc.json")}, now="2026-07-01T16:15:00Z")
        self.assertNotIn("staleSince", sources["ua-ukrhmc"])
        self.assertNotIn("::warning::", log)

    def test_source_season_wins_over_the_settings(self):
        # 669 a southern source in December is out of its season, whatever the north says
        south = dict(UA, season=SOUTH)
        sources, _, _ = build([south], {UA["bulletins"][0]["url"]: raw("ukrhmc.json")})
        self.assertNotIn("staleSince", sources["ua-ukrhmc"])

    def test_no_season_anywhere_is_all_year(self):
        # 669 a config without seasons still tells a standing feed
        sources, _, _ = build([UA], {UA["bulletins"][0]["url"]: raw("ukrhmc.json")}, season=None)
        self.assertEqual(sources["ua-ukrhmc"]["staleSince"], "2024-12-23T11:00:00Z")


class OutOfSeason(unittest.TestCase):
    def test_latest_missing_in_season_is_out_of_season(self):
        # 669 the bug: AT-03 and AT-04 showed `failed` before their season's first bulletin
        sources, ok, log = build([AT03], {})
        self.assertEqual(sources["at-03"]["status"], "out-of-season")
        self.assertTrue(ok)
        self.assertNotIn("::warning::", log)

    def test_gone_410_is_out_of_season(self):
        # 669 410 says the same as 404
        sources, _, _ = build([AT03], {}, gone=(410,))
        self.assertEqual(sources["at-03"]["status"], "out-of-season")

    def test_aemet_season_over_notice(self):
        # 669 AEMET's end-of-season notice answers without a bulletin: out of season, not failed
        sources, _, log = build([AEMET], {AEMET["bulletins"][0]["url"]: raw("aemet-season-over.xml")})
        self.assertEqual(sources["es-aemet"]["status"], "out-of-season")
        self.assertNotIn("::warning::", log)

    def test_network_failure_in_season_still_fails(self):
        # 669 a reset says nothing about the season: still `failed`, with its warning
        sources, ok, log = build([AT03], {}, gone=(None,))
        self.assertEqual(sources["at-03"]["status"], "failed")
        self.assertFalse(ok)
        self.assertIn("::warning::at-03", log)

    def test_server_error_in_season_still_fails(self):
        # 669 a 500 is the server's trouble, not the season's
        sources, _, _ = build([AT03], {}, gone=(500,))
        self.assertEqual(sources["at-03"]["status"], "failed")

    def test_any_failure_outside_the_season(self):
        # 669 off season even a reset is no news
        sources, _, log = build([AT03], {}, now="2026-07-01T16:15:00Z", gone=(None,))
        self.assertEqual(sources["at-03"]["status"], "out-of-season")
        self.assertNotIn("::warning::", log)

    def test_one_language_missing_one_broken_fails(self):
        # 669 out of season needs every document to have said so
        two = dict(
            AT03,
            bulletins=[*AT03["bulletins"], {"language": "en", "format": "caaml6-json", "url": "https://at03.test/en"}],
        )
        pages = {"https://at03.test/en": b"<html>"}
        sources, _, _ = build([two], pages)
        self.assertEqual(sources["at-03"]["status"], "failed")

    def test_documents_carry_no_inner_flag(self):
        # 669 what the run told itself about a document stays out of bulletin.json
        sources, _, _ = build([AT03], {})
        self.assertNotIn("nothing", sources["at-03"]["documents"][0])


class Summary(unittest.TestCase):
    def test_summary_names_stale_and_resting_sources(self):
        # 669 the run's page says which feeds stand still and which rest
        pages = {UA["bulletins"][0]["url"]: raw("ukrhmc.json")}
        config = {"settings": {"season": NORTH}, "sources": [UA, AT03]}
        (doc, _), _ = quiet(collect.build, config, fetcher(pages), now=TODAY)
        text = collect.summary(doc)
        self.assertIn("ua-ukrhmc since 2024-12-23", text)
        self.assertIn("Out of season: at-03.", text)
        self.assertIn("| ua-ukrhmc | ok | en | ukrhmc-json | 5 | stale since 2024-12-23 |", text)


class Config(unittest.TestCase):
    def test_config_season_is_the_north(self):
        # 669 every source of the config takes the northern winter unless it names its own
        with open(os.path.join(collect._ROOT, "config", "avalanche-bulletins.json"), encoding="utf-8") as f:
            config = json.load(f)
        self.assertEqual(config["settings"]["season"], NORTH)
        for s in config["sources"]:
            for day in s.get("season", []):
                with self.subTest(s["id"]):
                    self.assertRegex(day, r"^(0[1-9]|1[0-2])-(0[1-9]|[12]\d|3[01])$")


if __name__ == "__main__":
    sys.exit(unittest.main())
