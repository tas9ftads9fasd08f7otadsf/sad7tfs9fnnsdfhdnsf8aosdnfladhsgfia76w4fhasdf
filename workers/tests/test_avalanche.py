"""640 The avalanche bulletin: CAAML in its three formats, merged languages, a failing source."""

import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stdout

from load import FIXTURES, worker

caaml = worker("avalanche/caaml.py", "caaml")
collect = worker("avalanche/collect.py")

HERE = os.path.join(FIXTURES, "avalanche")
EUREGIO = "ed4af80e-e0bf-46e5-85f8-3dcdea223abd"
TATRAS = "7f86144b-9344-4e64-b9ea-2d3dbc690447"


def fixture(name):
    with open(os.path.join(HERE, name), "rb") as f:
        return f.read()


def quiet(fn, *args, **kwargs):
    with redirect_stdout(io.StringIO()):
        return fn(*args, **kwargs)


SOURCES = {
    "id": "laviny-sk",
    "name": "Lavíny.sk",
    "provider": "SLP HZS",
    "website": "https://www.laviny.sk",
    "primaryLanguage": "sk",
    "bulletins": [
        {"language": "sk", "format": "caaml5-xml", "url": "https://x.test/sk.xml"},
        {"language": "en", "format": "caaml5-xml", "url": "https://x.test/en.xml"},
    ],
    "regionNames": "https://x.test/names/{language}.json",
}
EUREGIO_SOURCE = {
    "id": "avalanche-report",
    "name": "Avalanche.report",
    "primaryLanguage": "en",
    "bulletins": [
        {"language": "de", "format": "caaml6-json", "url": "https://x.test/de.json"},
        {"language": "en", "format": "caaml6-xml", "url": "https://x.test/en.xml"},
    ],
}
NAMES = {
    "sk": {"SK-01": "Vysoké Tatry - východ", "SK-02": "Vysoké Tatry - západ"},
    "en": {"SK-01": "High Tatras - East"},
}


def fake(pages):
    """A fetcher answering from `pages`, raising OSError for anything else."""

    def fetch(url):
        if url not in pages:
            raise OSError(f"{url}: 404")
        page = pages[url]
        return page if isinstance(page, bytes) else json.dumps(page).encode()

    return fetch


def laviny_pages():
    return {
        "https://x.test/sk.xml": fixture("laviny-sk.caaml5.xml"),
        "https://x.test/en.xml": fixture("laviny-en.caaml5.xml"),
        "https://x.test/names/sk.json": NAMES["sk"],
        "https://x.test/names/en.json": NAMES["en"],
    }


class Formats(unittest.TestCase):
    def test_sniff_tells_the_three_apart(self):
        # 640 by the first bytes and the root, not the URL
        cases = [
            ("laviny-sk.caaml5.xml", "caaml5-xml"),
            ("laviny-sk.caaml6.xml", "caaml6-xml"),
            ("euregio-en.caaml6.xml", "caaml6-xml"),
            ("laviny-sk.caaml6.json", "caaml6-json"),
            ("euregio-en.caaml6.json", "caaml6-json"),
        ]
        for name, expected in cases:
            with self.subTest(name):
                self.assertEqual(caaml.sniff(fixture(name)), expected)

    def test_one_bulletin_reads_the_same_in_each_format(self):
        # 640 laviny.sk publishes the Tatras in v5 XML, v6 XML and v6 JSON
        v5, v6x, v6j = (
            next(b for b in caaml.parse(fixture(n)) if b["bulletinID"] == TATRAS)
            for n in ("laviny-sk.caaml5.xml", "laviny-sk.caaml6.xml", "laviny-sk.caaml6.json")
        )
        for b in (v5, v6x, v6j):
            self.assertEqual(b["lang"], "sk")
            self.assertEqual([r["regionID"] for r in b["regions"]], ["SK-01", "SK-02", "SK-03", "SK-05"])
            self.assertEqual(b["validTime"]["endTime"], "2026-12-06T23:00:00Z")
            ratings = sorted((r["mainValue"], json.dumps(r["elevation"])) for r in b["dangerRatings"])
            self.assertEqual(ratings, [("low", '{"upperBound": "1600"}'), ("moderate", '{"lowerBound": "1600"}')])
            problem = b["avalancheProblems"][0]
            self.assertEqual(problem["problemType"], "persistent_weak_layers")
            self.assertEqual(sorted(problem["aspects"]), ["E", "N", "NE", "NW", "W"])
            self.assertTrue(b["avalancheActivity"]["highlights"].startswith("Pozor"))
        self.assertEqual(v6x["avalancheProblems"][0]["avalancheSize"], 2)

    def test_euregio_xml_reads_as_its_json(self):
        # 640 avalanche.report's XML mirrors its JSON element for element
        xml = caaml.parse(fixture("euregio-en.caaml6.xml"))
        js = caaml.parse(fixture("euregio-en.caaml6.json"))
        for b in js:
            b.pop("customData", None)
            for p in b.get("avalancheProblems", []):
                p.pop("customData", None)
        self.assertEqual(xml, js)

    def test_v5_treeline_and_unknown_level(self):
        # 640 `ElevationRange_TreelineHi` and a 0 that rates nothing
        head, tail = fixture("laviny-sk.caaml5.xml").rsplit(b"<mainValue>1</mainValue>", 1)
        b = next(b for b in caaml.parse(head + b"<mainValue>0</mainValue>" + tail) if b["bulletinID"] != TATRAS)
        self.assertEqual(b["dangerRatings"][0], {"mainValue": "low", "elevation": {"lowerBound": "treeline"}})
        self.assertEqual(b["dangerRatings"][1], {"mainValue": "no_rating", "elevation": {"upperBound": "treeline"}})

    def test_texts_lose_markup(self):
        # 640 Euregio writes `<br/>` and entities in its texts
        cases = [
            ("a <br/> <br/> b", "a\n\nb"),
            ("a<BR>b", "a\nb"),
            ("<p>a</p><p>b</p>", "a\n\nb"),
            ("x &amp; y &lt;3", "x & y <3"),
            ("  ", None),
            ("", None),
            (None, None),
            (5, None),
            ("Žiadne lavíny ❄", "Žiadne lavíny ❄"),
        ]
        for raw, expected in cases:
            with self.subTest(raw=raw):
                self.assertEqual(caaml.clean_text(raw), expected)

    def test_bad_documents_raise(self):
        # 640 each failure names itself instead of writing an empty file
        cases = [
            b"",
            b"   ",
            b"{not json",
            b"<bulletins><bulletin",
            b"<html><body>404</body></html>",
            b'{"something": 1}',
            b"\x89PNG",
            fixture("laviny-sk.caaml6.xml")[:500],
        ]
        for data in cases:
            with self.subTest(data=data[:20]):
                with self.assertRaises(caaml.CaamlError):
                    caaml.parse(data)

    def test_unknown_format_named(self):
        # 640 a config typo is not read as some format
        with self.assertRaisesRegex(caaml.CaamlError, "unknown format"):
            caaml.parse(fixture("laviny-sk.caaml6.json"), "caaml7-json")

    def test_empty_bulletin_list_gives_none(self):
        # 640 the off season's `{"bulletins": []}`
        self.assertEqual(caaml.parse(b'{"bulletins": []}'), [])

    def test_customdata_keeps_photos_drops_week(self):
        # 640 the app shows photos; the week of levels is 4 KB a bulletin and unread
        b = caaml.parse(fixture("euregio-en.caaml6.json"))[0]
        self.assertIn("ALBINA", b["customData"])
        self.assertNotIn("tendencyProgression", b["customData"]["ALBINA"])

    def test_danger_level(self):
        cases = [("low", 1), ("very_high", 5), ("no_snow", None), ("no_rating", None), (None, None), ("x", None)]
        for value, level in cases:
            with self.subTest(value):
                self.assertEqual(caaml.danger_level(value), level)


class Merging(unittest.TestCase):
    def test_languages_merge_into_one_bulletin(self):
        # 640 the primary language whole, the others' words under `translations`
        doc, ok = quiet(collect.build, {"sources": [SOURCES]}, fake(laviny_pages()), now="2026-12-05T17:15:00Z")
        self.assertTrue(ok)
        self.assertEqual(doc["languages"], ["en", "sk"])
        self.assertEqual(len(doc["bulletins"]), 2)
        b = next(b for b in doc["bulletins"] if b["bulletinID"] == TATRAS)
        self.assertEqual(b["lang"], "sk")
        self.assertEqual(b["customData"]["RIKI"], {"sourceID": "laviny-sk"})
        self.assertEqual(b["source"]["provider"], {"name": "SLP HZS", "website": "https://www.laviny.sk"})
        self.assertEqual(list(b["translations"]), ["en"])
        en = b["translations"]["en"]
        self.assertNotEqual(en["avalancheActivity"]["highlights"], b["avalancheActivity"]["highlights"])
        self.assertEqual(en["regions"], {"SK-01": "High Tatras - East"})

    def test_v5_regions_take_eaws_names(self):
        # 640 CAAML v5 names no region, so the card would show bare ids
        doc, _ = quiet(collect.build, {"sources": [SOURCES]}, fake(laviny_pages()), now="2026-12-05T17:15:00Z")
        b = next(b for b in doc["bulletins"] if b["bulletinID"] == TATRAS)
        self.assertEqual(b["regions"][0], {"regionID": "SK-01", "name": "Vysoké Tatry - východ"})
        self.assertEqual(b["regions"][2], {"regionID": "SK-03"})

    def test_formats_mix_within_a_source(self):
        # 640 German as JSON, English as XML, merged by bulletin id
        pages = {
            "https://x.test/de.json": fixture("euregio-de.caaml6.json"),
            "https://x.test/en.xml": fixture("euregio-en.caaml6.xml"),
        }
        doc, _ = quiet(collect.build, {"sources": [EUREGIO_SOURCE]}, fake(pages), now="2026-12-05T17:15:00Z")
        [b] = doc["bulletins"]
        self.assertEqual((b["bulletinID"], b["lang"]), (EUREGIO, "en"))
        de = b["translations"]["de"]
        self.assertIn("Altschnee", de["avalancheActivity"]["highlights"])
        self.assertEqual(de["regions"]["AT-07-20"], "Weißkugelgruppe")
        self.assertEqual(doc["sources"][0]["status"], "ok")

    def test_primary_missing_takes_the_next_language(self):
        # 640 English failing leaves German as the bulletin, not nothing
        pages = {"https://x.test/de.json": fixture("euregio-de.caaml6.json")}
        doc, ok = quiet(collect.build, {"sources": [EUREGIO_SOURCE]}, fake(pages), now="2026-12-05T17:15:00Z")
        self.assertTrue(ok)
        [b] = doc["bulletins"]
        self.assertEqual(b["lang"], "de")
        self.assertNotIn("translations", b)
        self.assertEqual(doc["sources"][0]["status"], "partial")
        failed = [d for d in doc["sources"][0]["documents"] if d["status"] == "failed"]
        self.assertEqual([d["language"] for d in failed], ["en"])
        self.assertIn("404", failed[0]["error"])

    def test_names_asked_only_when_missing(self):
        # 640 v6 names its regions, so the EAWS tables are not fetched
        asked = []
        pages = {
            "https://x.test/de.json": fixture("euregio-de.caaml6.json"),
            "https://x.test/en.xml": fixture("euregio-en.caaml6.xml"),
        }
        base = fake(pages)

        def fetch(url):
            asked.append(url)
            return base(url)

        source = EUREGIO_SOURCE | {"regionNames": "https://x.test/names/{language}.json"}
        quiet(collect.build, {"sources": [source]}, fetch, now="2026-12-05T17:15:00Z")
        self.assertEqual(sorted(asked), ["https://x.test/de.json", "https://x.test/en.xml"])

    def test_problem_comments_translated_by_place(self):
        # 640 problems keep their order across languages
        b = {"avalancheProblems": [{"problemType": "wet_snow"}, {"problemType": "new_snow", "comment": "Neuschnee"}]}
        self.assertEqual(collect.translation(b, {}), {"avalancheProblems": [{}, {"comment": "Neuschnee"}]})
        self.assertEqual(collect.translation({"avalancheProblems": [{"problemType": "x"}]}, {}), {})


class Failing(unittest.TestCase):
    def test_failed_source_keeps_its_valid_bulletins_stale(self):
        # 640 a down server must not blank Slovakia while its bulletin still holds
        before, _ = quiet(collect.build, {"sources": [SOURCES]}, fake(laviny_pages()), now="2026-12-05T17:15:00Z")
        doc, ok = quiet(collect.build, {"sources": [SOURCES]}, fake({}), previous=before, now="2026-12-06T08:00:00Z")
        self.assertTrue(ok)
        self.assertEqual(doc["sources"][0]["status"], "stale")
        self.assertEqual(len(doc["bulletins"]), 2)
        self.assertTrue(all(b["customData"]["RIKI"]["stale"] for b in doc["bulletins"]))
        self.assertNotIn("stale", before["bulletins"][0]["customData"]["RIKI"])

    def test_expired_bulletins_are_not_kept(self):
        # 640 past its endTime a bulletin is gone, never shown as current
        before, _ = quiet(collect.build, {"sources": [SOURCES]}, fake(laviny_pages()), now="2026-12-05T17:15:00Z")
        doc, ok = quiet(collect.build, {"sources": [SOURCES]}, fake({}), previous=before, now="2026-12-07T00:00:00Z")
        self.assertFalse(ok)
        self.assertEqual(doc["bulletins"], [])
        self.assertEqual(doc["sources"][0]["status"], "failed")

    def test_one_failed_source_leaves_the_other(self):
        # 640 two sources, one down: the run still writes
        doc, ok = quiet(
            collect.build, {"sources": [EUREGIO_SOURCE, SOURCES]}, fake(laviny_pages()), now="2026-12-05T17:15:00Z"
        )
        self.assertTrue(ok)
        self.assertEqual([s["status"] for s in doc["sources"]], ["failed", "ok"])

    def test_nothing_at_all_leaves_the_file(self):
        # 640 644 every source down and no file before: exit 1, nothing written, at a pinned time
        with tempfile.TemporaryDirectory() as tmp:
            config = os.path.join(tmp, "c.json")
            out = os.path.join(tmp, "bulletin.json")
            with open(config, "w") as f:
                json.dump(
                    {
                        "settings": {"retries": 1, "retryDelaySeconds": 0, "timeoutSeconds": 1},
                        "sources": [SOURCES | {"bulletins": [{"language": "sk", "url": "http://127.0.0.1:9/x"}]}],
                    },
                    f,
                )
            code = quiet(collect.main, [f"--config={config}", f"--out={out}", "--now=2026-12-05T17:15:00Z"])
            self.assertEqual(code, 1)
            self.assertFalse(os.path.exists(out))


class Writing(unittest.TestCase):
    def test_main_writes_file_and_summary(self):
        # 640 644 the file at --out and the run's summary table, at a pinned time
        with tempfile.TemporaryDirectory() as tmp:
            out = os.path.join(tmp, "bulletin.json")
            summary = os.path.join(tmp, "summary.md")
            live = {
                "https://static.laviny.sk/bulletins/latest/sk.xml": fixture("laviny-sk.caaml5.xml"),
                "https://static.laviny.sk/bulletins/latest/en.xml": fixture("laviny-en.caaml5.xml"),
                "https://regions.avalanches.org/micro-regions_names/sk.json": NAMES["sk"],
                "https://regions.avalanches.org/micro-regions_names/en.json": NAMES["en"],
            }
            original = collect.Fetcher.__call__
            collect.Fetcher.__call__ = lambda self, url: fake(live)(url)
            os.environ["GITHUB_STEP_SUMMARY"] = summary
            try:
                config = os.path.join(collect._ROOT, "config", "avalanche-bulletins.json")
                with open(config, encoding="utf-8") as f:
                    only = json.load(f)
                only["sources"] = [s for s in only["sources"] if s["id"] == "laviny-sk"]
                cfg = os.path.join(tmp, "c.json")
                with open(cfg, "w", encoding="utf-8") as f:
                    json.dump(only, f)
                code = quiet(collect.main, [f"--config={cfg}", f"--out={out}", "--now=2026-12-05T17:15:00Z"])
            finally:
                collect.Fetcher.__call__ = original
                del os.environ["GITHUB_STEP_SUMMARY"]
            self.assertEqual(code, 0)
            with open(out, encoding="utf-8") as f:
                doc = json.load(f)
            self.assertEqual(doc["version"], 1)
            self.assertEqual(len(doc["bulletins"]), 2)
            with open(summary, encoding="utf-8") as f:
                text = f.read()
            self.assertIn("| laviny-sk | ok | sk | caaml5-xml | 2 |", text)
            self.assertIn("| `7f86144b` | laviny-sk | moderate | 4 | sk, en |", text)

    def test_config_is_well_formed(self):
        # 640 every source has an id, a primary language among its documents and known formats
        with open(os.path.join(collect._ROOT, "config", "avalanche-bulletins.json"), encoding="utf-8") as f:
            config = json.load(f)
        ids = [s["id"] for s in config["sources"]]
        self.assertEqual(len(ids), len(set(ids)))
        for s in config["sources"]:
            with self.subTest(s["id"]):
                langs = [d["language"] for d in s["bulletins"]]
                self.assertEqual(len(langs), len(set(langs)))
                self.assertIn(s["primaryLanguage"], langs)
                for d in s["bulletins"]:
                    self.assertIn(d["format"], caaml.FORMATS)
                    self.assertTrue(d["url"].startswith("https://"))


class KeptMapLayer(unittest.TestCase):
    def test_only_nacs_answer_is_kept(self):
        # 802 the outlines must be the ones the bulletins were read with
        config = {"sources": [{"bulletins": [{"format": "nac-json", "url": "nac"}, {"format": "caaml", "url": "x"}]}]}
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "layer.json")
            fetch = collect.kept_map_layer(lambda url: url.encode(), config, path)
            self.assertEqual(fetch("x"), b"x")
            self.assertFalse(os.path.exists(path))
            self.assertEqual(fetch("nac"), b"nac")
            with open(path, "rb") as f:
                self.assertEqual(f.read(), b"nac")


if __name__ == "__main__":
    sys.exit(unittest.main())
