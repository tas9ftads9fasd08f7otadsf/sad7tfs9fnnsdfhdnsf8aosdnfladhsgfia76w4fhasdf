"""643 Every EAWS service from the outline, duplicates left out, bulletins by micro-region."""

import copy
import io
import json
import os
import sys
import unittest
import urllib.error
from contextlib import redirect_stdout
from unittest import mock

from load import FIXTURES, worker

collect = worker("avalanche/collect.py")
outline = worker("avalanche/outline.py")


def quiet(fn, *args, **kwargs):
    with redirect_stdout(io.StringIO()):
        return fn(*args, **kwargs)


def bulletin(
    bid,
    regions,
    lang="de",
    published="2026-12-05T16:00:00Z",
    start="2026-12-05T16:00:00Z",
    end="2026-12-06T16:00:00Z",
    **extra,
):
    return {
        "bulletinID": bid,
        "lang": lang,
        "publicationTime": published,
        "validTime": {"startTime": start, "endTime": end},
        "regions": [{"regionID": r, "name": r} for r in regions],
        "dangerRatings": [{"mainValue": "moderate"}],
        **extra,
    }


def document(*bulletins):
    return json.dumps({"bulletins": list(bulletins)}).encode()


def fake(pages):
    def fetch(url):
        if url not in pages:
            raise OSError(f"{url}: 404")
        return pages[url]

    return fetch


def feature(region, *services):
    return {"type": "Feature", "properties": {"id": region, "aws": list(services)}, "geometry": None}


SALZBURG = {
    "name": "LWD Salzburg",
    "url": {
        "de": "https://lawinen.test/de",
        "en": "https://lawinen.test/en",
        "api": "https://at05.test/latest/{region}_{lang}_CAAMLv6.json",
        "api:lang": ["en", "de"],
    },
}
CARABINIERI = {"name": "METEOMONT", "url": {"it": "https://mm.test", "api": "https://mm.test/api?data={date}"}}
ANM = {"name": "ANM", "url": {"ro": "https://anm.test/pdf", "api": "https://anm.test/report.json"}}
OUTLINE = {
    "type": "FeatureCollection",
    "features": [
        feature("AT-05", SALZBURG),
        feature("IT-21", CARABINIERI),
        feature("IT-25", CARABINIERI),
        feature("RO", ANM),
        feature(
            "SK",
            {
                "name": "SLP",
                "url": {"sk": "https://sk.test", "api": "https://sk.test/{lang}.json", "api:lang": ["sk", "en"]},
            },
        ),
        feature(
            "FR", {"name": "MF", "url": {"fr": "https://mf.test", "api": "https://mf.test/BRA_{micro_region}.xml"}}
        ),
        feature("ES", {"name": "AEMET", "url": {"es": "https://ae.test", "api": "http://ae.test/x.xml"}}),
        feature("LI", {"name": "SLF", "url": {"de": "https://slf.test"}}),
    ],
}
CONFIG = {
    "outline": {"url": "https://outline.test/outline.geojson"},
    "sources": [
        {
            "id": "laviny-sk",
            "regions": ["SK"],
            "primaryLanguage": "sk",
            "bulletins": [{"language": "sk", "url": "https://laviny.test/sk.xml"}],
        },
        {
            "id": "old-outline",
            "from": "outline",
            "regions": ["AT-05"],
            "primaryLanguage": "de",
            "bulletins": [{"language": "de", "url": "https://old.test"}],
        },
    ],
}
PAGES = {
    "https://at05.test/latest/AT-05_de_CAAMLv6.json": document(bulletin("s1", ["AT-05-01"])),
    "https://anm.test/report.json": document(bulletin("r1", ["RO-1"], lang="en")),
}


class Outline(unittest.TestCase):
    def imported(self, pages=PAGES):
        return quiet(outline.imported, copy.deepcopy(CONFIG), OUTLINE, fake(pages))

    def test_language_template_gives_one_address_each(self):
        # 643 `{region}` and `{lang}` fill in for every language the API lists
        docs = outline.addresses(SALZBURG["url"], "AT-05")
        self.assertEqual(
            docs,
            {
                "en": "https://at05.test/latest/AT-05_en_CAAMLv6.json",
                "de": "https://at05.test/latest/AT-05_de_CAAMLv6.json",
            },
        )

    def test_own_language_addresses_win(self):
        # 643 `api:xx` names one language's address; the bare one goes to the language left
        url = {
            "en": "https://i.test",
            "is": "https://i.test/is",
            "api": "https://i.test/a?en",
            "api:is": "https://i.test/a?is",
        }
        self.assertEqual(outline.addresses(url, "IS"), {"is": "https://i.test/a?is", "en": "https://i.test/a?en"})

    def test_api_is_not_a_language(self):
        # 643 the bug: `api` passed for a language, so one-language sites had none
        self.assertEqual(outline.site_languages(ANM["url"]), ["ro"])

    def test_primary_is_the_site_first_not_english(self):
        # 643 the service's own language is kept whole; English only where nothing else is
        self.assertEqual(outline.primary_language(["en", "de"], ["en", "de"]), "de")
        self.assertEqual(outline.primary_language(["en"], ["en", "fr"]), "en")
        self.assertEqual(outline.primary_language(["it"], ["en", "fr"]), "en")
        self.assertIsNone(outline.primary_language(["it"], []))

    def test_one_service_over_many_regions_is_one_source(self):
        # 643 a service sharing its address over regions is listed once, with all of them
        found = [s for s in outline.services(OUTLINE) if s["name"] == "METEOMONT"]
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0]["regions"], ["IT-21", "IT-25"])

    def test_readable_services_become_sources(self):
        # 643 CAAML services become sources; the config's own stay, the outline's old ones go
        config = self.imported()
        ids = [s["id"] for s in config["sources"]]
        self.assertEqual(ids, ["laviny-sk", "at-05-lwd-salzburg", "ro-anm"])
        salzburg = config["sources"][1]
        self.assertEqual(salzburg["primaryLanguage"], "de")
        self.assertEqual(salzburg["regions"], ["AT-05"])
        self.assertEqual(salzburg["from"], "outline")
        self.assertEqual(salzburg["website"], "https://lawinen.test/de")
        self.assertEqual([d["language"] for d in salzburg["bulletins"]], ["de", "en"])

    def test_own_api_is_the_outline_s_where_it_lists_the_service(self):
        # 730 the outline names the API of a service a source of the config's own reads
        config = copy.deepcopy(CONFIG)
        config["sources"][0]["api"] = ["https://laviny.test/old"]
        config["sources"].insert(1, {"id": "elsewhere", "regions": ["GE"], "api": ["https://ge.test/api"]})
        out = quiet(outline.imported, config, OUTLINE, fake(PAGES))
        api = {s["id"]: s.get("api") for s in out["sources"]}
        self.assertEqual(api["laviny-sk"], ["https://sk.test/{lang}.json"])
        # one the outline does not list keeps the API it noted
        self.assertEqual(api["elsewhere"], ["https://ge.test/api"])

    def test_one_address_takes_the_document_language(self):
        # 643 Romania's site is Romanian, its API English: the document decides
        ro = self.imported()["sources"][2]
        self.assertEqual(ro["primaryLanguage"], "en")
        self.assertEqual(
            ro["bulletins"], [{"language": "en", "format": "caaml6-json", "url": "https://anm.test/report.json"}]
        )

    def test_unreadable_services_wait_for_a_mapping(self):
        # 643 each unreadable service is listed with its regions, API and why
        why = {u["id"]: u["reason"] for u in self.imported()["unsupported"]}
        self.assertEqual(why["fr-mf"], "its API takes one micro-region at a time")
        self.assertEqual(why["es-aemet"], "its API is not HTTPS")
        self.assertEqual(why["li-slf"], "the outline names no API")
        self.assertTrue(why["it-21-meteomont"].startswith("unreachable"))
        self.assertNotIn("sk-slp", why)

    def test_unreachable_caaml_address_stays_a_source(self):
        # 643 a CAAML file absent today is off season, not unsupported
        config = self.imported({"https://anm.test/report.json": PAGES["https://anm.test/report.json"]})
        self.assertIn("at-05-lwd-salzburg", [s["id"] for s in config["sources"]])

    def test_foreign_region_ids_are_unsupported(self):
        # 643 a document whose regions are no EAWS micro-region of the service waits for a mapping
        pages = dict(PAGES, **{"https://anm.test/report.json": document(bulletin("r1", ["RKRK"], lang="en"))})
        why = {u["id"]: u["reason"] for u in self.imported(pages)["unsupported"]}
        self.assertIn("RKRK", why["ro-anm"])

    def test_not_caaml_is_unsupported(self):
        # 643 an answer without bulletins is no CAAML
        pages = dict(PAGES, **{"https://anm.test/report.json": b'{"MAP": "snigo"}'})
        why = {u["id"]: u["reason"] for u in self.imported(pages)["unsupported"]}
        self.assertTrue(why["ro-anm"].startswith("not CAAML"))

    def test_ids_lose_accents_not_letters(self):
        # 643 the bug: "LWD Kärnten" became at-02-lwd-k-rnten
        self.assertEqual(outline.slug("AT-02 LWD Kärnten"), "at-02-lwd-karnten")
        self.assertEqual(outline.slug("ES-AR Centro de Aludes de Aragón"), "es-ar-centro-de-aludes-de-aragon")

    def test_slf_weather_series_is_dropped(self):
        # 643 SLF repeats an hourly weather series in each bulletin; its other data stays
        custom = outline.caaml._custom({"CH": {"weather": [{"wind": 1}], "aggregation": {"x": 1}}})
        self.assertEqual(custom, {"CH": {"aggregation": {"x": 1}}})

    def test_config_is_written_one_document_a_line(self):
        # 643 the written config keeps each document and each unsupported service on one line
        text = outline.dumps(self.imported())
        self.assertIn('{"language": "de", "format": "caaml6-json", "url": ', text)
        self.assertEqual(json.loads(text)["outline"], CONFIG["outline"])


def gone(pages):
    """Like `fake`, but a page it lacks is a 404 from the server, not a network failure."""

    def fetch(url):
        if url not in pages:
            raise OSError(f"{url}: 404") from urllib.error.HTTPError(url, 404, "Not Found", {}, None)
        return pages[url]

    return fetch


with open(os.path.join(FIXTURES, "avalanche", "aragon-es.caaml6.json"), "rb") as f:
    ARAGON_ES = f.read()
ARAGON = {
    "name": "Centro de Aludes de Aragón",
    "url": {
        "es": "https://aludes.test/",
        "api": "https://ar.test/latest/{region}_{lang}_CAAMLv6.json",
        "api:date": "https://ar.test/{date}/{date}_{region}_{lang}_CAAMLv6.json",
        "api:lang": ["en", "de", "it", "fr", "es", "ca", "oc"],
    },
}
LIVIGNO = {
    "name": "AINEVA",
    "url": {
        "it": "https://aineva.test",
        "en": "https://aineva-en.test",
        "api": "https://aineva.test/latest/{region}_{lang}_CAAMLv6.json",
        "api:date": "https://aineva.test/{date}/{date}_{region}_{lang}_CAAMLv6.json",
    },
}
TODAY = outline.datetime.date(2026, 12, 10)


def latest(*langs):
    return {f"https://ar.test/latest/ES-AR_{lang}_CAAMLv6.json": ARAGON_ES for lang in langs}


def ago(days):
    return (TODAY - outline.datetime.timedelta(days=days)).isoformat()


def on(day, *langs):
    return {f"https://ar.test/{day}/{day}_ES-AR_{lang}_CAAMLv6.json": ARAGON_ES for lang in langs}


class Live(unittest.TestCase):
    def imported(self, fetch, *services):
        out = {"type": "FeatureCollection", "features": [feature("ES-AR", *services)]}
        config = {"outline": CONFIG["outline"], "sources": []}
        return quiet(outline.imported, config, out, fetch, TODAY)

    def languages(self, fetch):
        config = self.imported(fetch, ARAGON)
        self.assertEqual(config["unsupported"], [])
        return [d["language"] for d in config["sources"][0]["bulletins"]]

    def test_aragon_keeps_only_the_languages_it_publishes(self):
        # 664 the bug: Aragón promised seven languages, served three, and the run was partial
        self.assertEqual(self.languages(gone(latest("es", "en", "fr"))), ["en", "es", "fr"])

    def test_out_of_season_the_newest_dated_day_decides(self):
        # 664 no `latest` off season: the last day the primary answered tells the languages
        pages = {**on(ago(280), "es", "de", "en"), **on(ago(287), "it"), **on(ago(270), "fr")}
        self.assertEqual(self.languages(gone(pages)), ["de", "en", "es"])

    def test_dated_walk_reaches_back_a_year_not_more(self):
        # 664 a day 364 days back still counts; one beyond the year does not
        self.assertEqual(self.languages(gone(on(ago(364), "es", "fr"))), ["es", "fr"])
        why = self.imported(gone(on(ago(371), "es")), ARAGON)["unsupported"][0]["reason"]
        self.assertEqual(why, "no language answers, at latest or on any day of the past year")

    def test_a_service_that_never_answers_is_unsupported(self):
        # 664 AINEVA has no CAAML for Livigno: 404 at latest and every day, so it waits, with why
        out = {"type": "FeatureCollection", "features": [feature("IT-25-SO-LI", LIVIGNO)]}
        config = quiet(outline.imported, {"outline": CONFIG["outline"], "sources": []}, out, gone({}), TODAY)
        self.assertEqual(config["sources"], [])
        [u] = config["unsupported"]
        self.assertEqual(u["id"], "it-25-so-li-aineva")
        self.assertEqual(u["reason"], "no language answers, at latest or on any day of the past year")

    def test_network_failure_drops_no_language(self):
        # 664 only the server's own 404 counts: a language unreachable now is kept
        def fetch(url):
            if "_es_" in url:
                raise OSError("connection reset")
            return gone({})(url)

        self.assertEqual(self.languages(fetch), ["ca", "de", "en", "es", "fr", "it", "oc"])

    def test_network_failure_while_walking_back_drops_nothing(self):
        # 664 a day that cannot be fetched ends the walk with every language kept
        def fetch(url):
            if "/2026-11-" in url:
                raise OSError("timed out")
            return gone({})(url)

        self.assertEqual(len(self.languages(fetch)), 7)

    def test_dead_primary_hands_over_to_a_live_language(self):
        # 664 Spanish gone, English left: the language kept whole is the one that answers
        config = self.imported(gone(latest("en")), ARAGON)
        self.assertEqual(config["sources"][0]["primaryLanguage"], "en")
        self.assertEqual([d["language"] for d in config["sources"][0]["bulletins"]], ["en"])

    def test_without_dated_api_a_silent_latest_is_kept(self):
        # 664 no `api:date` to look back with: off season cannot be told from gone
        url = {k: v for k, v in ARAGON["url"].items() if k != "api:date"}
        config = self.imported(gone({}), {**ARAGON, "url": url})
        self.assertEqual(len(config["sources"][0]["bulletins"]), 7)

    def test_dated_addresses(self):
        # 664 `api:date` per language, for a lone language without `{lang}`, else none
        self.assertEqual(
            outline.dated(ARAGON["url"], "ES-AR", ["de"]),
            {"de": "https://ar.test/{date}/{date}_ES-AR_de_CAAMLv6.json"},
        )
        self.assertEqual(
            outline.dated({"api:date": "https://a.test/{date}"}, "X", ["sk"]), {"sk": "https://a.test/{date}"}
        )
        self.assertEqual(outline.dated({"api:date": "https://a.test/{date}"}, "X", ["sk", "en"]), {})
        self.assertEqual(outline.dated({}, "X", ["sk"]), {})


class Fetching(unittest.TestCase):
    def fetch(self, *errors):
        calls = []

        def urlopen(req, timeout):
            calls.append(req.full_url)
            raise errors[len(calls) - 1]

        fetcher = outline.Fetcher({"retries": 3, "retryDelaySeconds": 0})
        with mock.patch("urllib.request.urlopen", urlopen), self.assertRaises(OSError) as raised:
            quiet(fetcher, "https://a.test/x")
        return calls, raised.exception

    def test_missing_document_is_not_retried(self):
        # 664 a 404 will not heal in seconds; it is told apart from the network by its cause
        for code in (404, 410):
            with self.subTest(code):
                calls, exc = self.fetch(urllib.error.HTTPError("u", code, "gone", {}, None))
                self.assertEqual(len(calls), 1)
                self.assertTrue(outline.missing(exc))

    def test_server_and_network_errors_are_retried(self):
        # 664 a 500 or a reset may pass: retried, and never taken for a missing document
        for error in (urllib.error.HTTPError("u", 500, "boom", {}, None), urllib.error.URLError("reset")):
            with self.subTest(str(error)):
                calls, exc = self.fetch(error, error, error)
                self.assertEqual(len(calls), 3)
                self.assertFalse(outline.missing(exc))


OWNERS = {"tirol": ["AT-07"], "carinthia": ["AT-02"], "slf": ["CH"]}


def held(bid, source, regions, **kw):
    b = bulletin(bid, regions, **kw)
    b["customData"] = {"RIKI": {"sourceID": source}}
    return b


class Duplicates(unittest.TestCase):
    def dedupe(self, *bulletins):
        return quiet(collect.deduplicated, [copy.deepcopy(b) for b in bulletins], OWNERS)

    def test_same_bulletin_twice_keeps_the_region_service(self):
        # 643 Tirol's file carries Carinthia's bulletin too; Carinthia's own copy stays
        tirol = held("b1", "tirol", ["AT-02-01"], translations={"it": {"highlights": "x"}})
        carinthia = held("b1", "carinthia", ["AT-02-01"])
        kept, dups = self.dedupe(tirol, carinthia)
        self.assertEqual([collect.source_of(b) for b in kept], ["carinthia"])
        self.assertEqual(dups, [{"bulletinID": "b1", "kept": "carinthia", "dropped": "tirol"}])
        self.assertEqual(kept[0]["translations"], {"it": {"highlights": "x"}})

    def test_newer_copy_wins_where_no_service_owns_it(self):
        # 643 neither source warns there: the newer publication stays
        old = held("b1", "tirol", ["XX-01"], published="2026-12-05T08:00:00Z")
        new = held("b1", "slf", ["XX-01"], published="2026-12-05T17:00:00Z")
        kept, _ = self.dedupe(old, new)
        self.assertEqual(collect.source_of(kept[0]), "slf")

    def test_region_in_two_bulletins_stays_with_its_service(self):
        # 643 one region told by two services at once: the other's bulletin loses only it
        tirol = held("t1", "tirol", ["AT-02-01", "AT-07-01"])
        carinthia = held("c1", "carinthia", ["AT-02-01", "AT-02-02"])
        kept, dups = self.dedupe(tirol, carinthia)
        regions = {b["bulletinID"]: [r["regionID"] for r in b["regions"]] for b in kept}
        self.assertEqual(regions, {"t1": ["AT-07-01"], "c1": ["AT-02-01", "AT-02-02"]})
        self.assertEqual(dups, [{"bulletinID": "t1", "regionID": "AT-02-01", "kept": "carinthia", "dropped": "tirol"}])

    def test_bulletin_with_every_region_elsewhere_goes(self):
        # 643 a bulletin left with no region is left out whole
        tirol = held("t1", "tirol", ["AT-02-01"])
        carinthia = held("c1", "carinthia", ["AT-02-01"])
        kept, _ = self.dedupe(tirol, carinthia)
        self.assertEqual([b["bulletinID"] for b in kept], ["c1"])

    def test_morning_and_afternoon_are_no_duplicates(self):
        # 643 the same region at times that do not overlap is told once each
        am = held("a", "tirol", ["AT-07-01"], end="2026-12-06T04:00:00Z")
        pm = held("p", "tirol", ["AT-07-01"], start="2026-12-06T04:00:00Z")
        kept, dups = self.dedupe(am, pm)
        self.assertEqual(len(kept), 2)
        self.assertEqual(dups, [])

    def test_open_ended_validity_overlaps(self):
        # 643 a bulletin with no end time still counts as valid
        a = held("a", "carinthia", ["AT-02-01"], end=None)
        b = held("b", "tirol", ["AT-02-01"])
        kept, dups = self.dedupe(a, b)
        self.assertEqual([x["bulletinID"] for x in kept], ["a"])
        self.assertEqual(len(dups), 1)

    def test_sorted_by_micro_region(self):
        # 643 bulletins go by their first micro-region, their regions in the same order
        out = collect.by_region(
            [
                held("z", "slf", ["CH-2", "CH-1"]),
                held("y", "tirol", ["AT-07-09"]),
                held("x", "carinthia", ["AT-02-05", "AT-02-01"]),
            ]
        )
        self.assertEqual([b["bulletinID"] for b in out], ["x", "y", "z"])
        self.assertEqual([r["regionID"] for r in out[2]["regions"]], ["CH-1", "CH-2"])

    def test_build_leaves_duplicates_out_and_lists_them(self):
        # 643 the whole run: two sources telling one bulletin give it once, listed in `duplicates`
        b = bulletin("b1", ["AT-02-01"])
        config = {
            "sources": [
                {
                    "id": "tirol",
                    "regions": ["AT-07"],
                    "primaryLanguage": "de",
                    "bulletins": [{"language": "de", "format": "caaml6-json", "url": "https://t.test/{date}.json"}],
                },
                {
                    "id": "carinthia",
                    "regions": ["AT-02"],
                    "primaryLanguage": "de",
                    "bulletins": [{"language": "de", "format": "caaml6-json", "url": "https://c.test/de.json"}],
                },
            ]
        }
        pages = {"https://t.test/2026-12-05.json": document(b), "https://c.test/de.json": document(b)}
        doc, ok = quiet(collect.build, config, fake(pages), now="2026-12-05T17:15:00Z")
        self.assertTrue(ok)
        self.assertEqual([collect.source_of(x) for x in doc["bulletins"]], ["carinthia"])
        self.assertEqual(doc["duplicates"][0]["dropped"], "tirol")
        self.assertEqual(doc["sources"][0]["regions"], ["AT-07"])
        self.assertIn("1 duplicates left out", collect.summary(doc))


class Config(unittest.TestCase):
    def test_config_regions_and_unsupported(self):
        # 643 every source names its regions; every unsupported service says why
        with open(os.path.join(collect._ROOT, "config", "avalanche-bulletins.json"), encoding="utf-8") as f:
            config = json.load(f)
        self.assertTrue(config["outline"]["url"].startswith("https://"))
        for s in config["sources"]:
            with self.subTest(s["id"]):
                self.assertTrue(s["regions"])
        ids = [u["id"] for u in config["unsupported"]] + [s["id"] for s in config["sources"]]
        self.assertEqual(len(ids), len(set(ids)))
        for u in config["unsupported"]:
            with self.subTest(u["id"]):
                self.assertTrue(u["reason"])


if __name__ == "__main__":
    sys.exit(unittest.main())
