"""756 The bulletins cut by continent: empty, spanning two, an unknown country."""

import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stdout

from load import FIXTURES, worker

collect = worker("avalanche/collect.py")

NOW = "2026-12-05T17:15:00Z"


def quiet(fn, *args, **kwargs):
    with redirect_stdout(io.StringIO()) as out:
        return fn(*args, **kwargs), out.getvalue()


def bulletin(bid, source, *regions, lang="en", translations=None):
    out = {
        "bulletinID": bid,
        "lang": lang,
        "regions": [{"regionID": r} for r in regions],
        "customData": {"RIKI": {"sourceID": source}},
    }
    if translations:
        out["translations"] = translations
    return out


def source(sid, *countries):
    return {"id": sid, "countries": list(countries), "status": "ok", "documents": []}


def document(sources, bulletins, duplicates=()):
    return {
        "$schema": collect.SCHEMA,
        "version": collect.VERSION,
        "generatedAt": NOW,
        "languages": ["en", "sk"],
        "sources": sources,
        "duplicates": list(duplicates),
        "bulletins": bulletins,
    }


class Cut(unittest.TestCase):
    def test_each_continent_has_its_own(self):
        # 756 bulletins, sources, languages and duplicates stay with their continent
        doc = document(
            [source("sk", "SK"), source("us", "US")],
            [bulletin("a", "sk", "SK-01", lang="sk"), bulletin("b", "us", "US-NWAC-1")],
            [
                {"bulletinID": "a", "kept": "sk", "dropped": "x"},
                {"bulletinID": "z", "regionID": "US-NWAC-1", "kept": "us", "dropped": "y"},
            ],
        )
        (files, unknown), _ = quiet(collect.by_continent, doc)
        self.assertEqual(list(files), ["europe", "north-america"])
        self.assertEqual(unknown, [])
        europe = files["europe"]
        self.assertEqual(europe["continent"], "europe")
        self.assertEqual(europe["version"], 1)
        self.assertEqual(europe["generatedAt"], NOW)
        self.assertEqual(europe["languages"], ["sk"])
        self.assertEqual([s["id"] for s in europe["sources"]], ["sk"])
        self.assertEqual([b["bulletinID"] for b in europe["bulletins"]], ["a"])
        self.assertEqual([d["bulletinID"] for d in europe["duplicates"]], ["a"])
        self.assertEqual([d["bulletinID"] for d in files["north-america"]["duplicates"]], ["z"])
        self.assertNotIn("continent", doc)

    def test_bulletin_on_two_continents_is_in_both(self):
        # 756 whole in each, with its source and every language
        both = bulletin("a", "x", "AT-07", "GE-MM-01", "AT-08", translations={"de": {}})
        (files, _), _ = quiet(collect.by_continent, document([source("x", "AT")], [both]))
        self.assertEqual(list(files), ["europe", "asia"])
        for key in files:
            with self.subTest(key):
                self.assertEqual(files[key]["bulletins"], [both])
                self.assertEqual(files[key]["languages"], ["de", "en"])
                self.assertEqual([s["id"] for s in files[key]["sources"]], ["x"])

    def test_continent_without_a_bulletin_keeps_its_sources(self):
        # 756 out of season: the file says "nothing today", not an error
        doc = document([source("nz", "NZ")], [])
        (files, _), _ = quiet(collect.by_continent, doc, served={"asia"})
        self.assertEqual(list(files), ["asia", "oceania"])
        self.assertEqual(files["asia"]["sources"], [])
        self.assertEqual(files["oceania"]["bulletins"], [])
        self.assertEqual(files["oceania"]["languages"], [])
        self.assertEqual([s["id"] for s in files["oceania"]["sources"]], ["nz"])

    def test_nothing_at_all(self):
        # 756
        self.assertEqual(quiet(collect.by_continent, document([], []))[0], ({}, []))

    def test_unknown_country_is_named(self):
        # 756 placed by its known regions, the unknown ones reported
        doc = document([source("x", "ZZ")], [bulletin("a", "x", "ZZ-1", "SK-01"), bulletin("b", "x", "QQ-2")])
        (files, unknown), _ = quiet(collect.by_continent, doc)
        self.assertEqual(unknown, ["QQ-2", "ZZ", "ZZ-1"])
        self.assertEqual(list(files), ["europe"])
        self.assertEqual([b["bulletinID"] for b in files["europe"]["bulletins"]], ["a"])


class Served(unittest.TestCase):
    def test_index_and_earlier_files(self):
        # 756 the index's continents and any already written, so none freezes with old bulletins
        with tempfile.TemporaryDirectory() as tmp:
            with open(os.path.join(tmp, "index.json"), "w") as f:
                json.dump({"version": 1, "continents": [{"key": "asia"}, {"key": "europe"}]}, f)
            os.makedirs(os.path.join(tmp, "oceania"))
            with open(os.path.join(tmp, "oceania", "bulletin.json"), "w") as f:
                f.write("{}")
            self.assertEqual(collect.served_continents(tmp), {"asia", "europe", "oceania"})

    def test_missing_or_broken_index(self):
        # 756 before the first weekly run, or a cut-off file
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(collect.served_continents(tmp), set())
            for text in ("", '{"continents":', "[]", '{"continents": null}', '{"continents": [1]}'):
                with self.subTest(text):
                    with open(os.path.join(tmp, "index.json"), "w") as f:
                        f.write(text)
                    self.assertEqual(collect.served_continents(tmp) - {None}, set())


class Run(unittest.TestCase):
    def run_main(self, tmp, pages, countries=("SK",)):
        config = {
            "settings": {"retries": 1},
            "sources": [
                {
                    "id": "s",
                    "countries": list(countries),
                    "primaryLanguage": "sk",
                    "bulletins": [{"language": "sk", "format": "caaml5-xml", "url": "https://x.test/sk.xml"}],
                }
            ],
        }
        path = os.path.join(tmp, "c.json")
        with open(path, "w") as f:
            json.dump(config, f)

        def fetch(_, url):
            if url not in pages:
                raise OSError(f"{url}: 404")
            return pages[url]

        original = collect.Fetcher.__call__
        collect.Fetcher.__call__ = fetch
        os.environ["GITHUB_STEP_SUMMARY"] = os.path.join(tmp, "summary.md")
        try:
            args = [f"--config={path}", f"--out={os.path.join(tmp, 'bulletin.json')}", f"--now={NOW}"]
            return quiet(collect.main, args)
        finally:
            collect.Fetcher.__call__ = original
            del os.environ["GITHUB_STEP_SUMMARY"]

    def read(self, *path):
        with open(os.path.join(*path), encoding="utf-8") as f:
            return f.read()

    def test_writes_continents_beside_the_root_file(self):
        # 756 the root file stays, each continent of the index gets one, the summary lists them
        with open(os.path.join(FIXTURES, "avalanche", "laviny-sk.caaml5.xml"), "rb") as f:
            pages = {"https://x.test/sk.xml": f.read()}
        with tempfile.TemporaryDirectory() as tmp:
            os.makedirs(os.path.join(tmp, "avalanche"))
            with open(os.path.join(tmp, "avalanche", "index.json"), "w") as f:
                json.dump({"version": 1, "continents": [{"key": "europe"}, {"key": "oceania"}]}, f)
            code, _ = self.run_main(tmp, pages)
            self.assertEqual(code, 0)
            root = json.loads(self.read(tmp, "bulletin.json"))
            europe = json.loads(self.read(tmp, "avalanche", "europe", "bulletin.json"))
            oceania = json.loads(self.read(tmp, "avalanche", "oceania", "bulletin.json"))
            self.assertNotIn("continent", root)
            self.assertEqual(europe["bulletins"], root["bulletins"])
            self.assertEqual(europe["sources"], root["sources"])
            self.assertEqual(oceania["bulletins"], [])
            text = self.read(tmp, "summary.md")
            self.assertIn("### By continent", text)
            self.assertIn(f"| europe | {len(root['bulletins'])} |", text)
            self.assertIn("| oceania | 0 | 0 | 0 |", text)

    def test_unknown_country_errors_and_still_publishes(self):
        # 756 `::error::` in the run, the bulletins still go out
        with open(os.path.join(FIXTURES, "avalanche", "laviny-sk.caaml5.xml"), "rb") as f:
            pages = {"https://x.test/sk.xml": f.read()}
        with tempfile.TemporaryDirectory() as tmp:
            code, out = self.run_main(tmp, pages, countries=("ZZ", "SK"))
            self.assertEqual(code, 0)
            self.assertIn("::error::avalanche bulletin: no continent holds `ZZ`", out)
            self.assertTrue(os.path.exists(os.path.join(tmp, "bulletin.json")))
            self.assertIn("On no continent", self.read(tmp, "summary.md"))


if __name__ == "__main__":
    sys.exit(unittest.main())
