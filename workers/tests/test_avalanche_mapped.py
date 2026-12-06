"""644 Avalanche services without CAAML mapped to it, and the watch over their API."""

import copy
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
watch = worker("avalanche/watch.py")

HERE = os.path.join(FIXTURES, "avalanche", "mapped")


def read(fmt, name, lang):
    with open(os.path.join(HERE, name), "rb") as f:
        return caaml.parse(f.read(), fmt, lang)


def quiet(fn, *args, **kwargs):
    with redirect_stdout(io.StringIO()):
        return fn(*args, **kwargs)


def ids(bulletins):
    return [r["regionID"] for b in bulletins for r in b["regions"]]


def levels(bulletins):
    return [d["mainValue"] for b in bulletins for d in b["dangerRatings"]]


class Helpers(unittest.TestCase):
    def test_level_words(self):
        # 644 1–5 are EAWS's words; anything else is the given none
        self.assertEqual(mapped.level("3"), "considerable")
        self.assertEqual(mapped.level(5), "very_high")
        self.assertEqual(mapped.level("0"), "no_rating")
        self.assertEqual(mapped.level("6"), "no_rating")
        self.assertEqual(mapped.level("nolevel", "no_snow"), "no_snow")
        self.assertEqual(mapped.level(None), "no_rating")

    def test_text_turns_plain(self):
        # 644 html, doubly escaped entities and blank runs become plain text
        self.assertEqual(mapped.text("<div>A&amp;ouml;b</div><div>&nbsp;c</div>"), "Aöb\n c")
        self.assertIsNone(mapped.text("<p> </p>"))
        self.assertIsNone(mapped.comment(None))

    def test_local_time_to_utc(self):
        # 644 a service's local time, summer or winter, as UTC
        self.assertEqual(mapped.local("2026-12-06 08:00", "Europe/Stockholm"), "2026-12-06T07:00:00Z")
        self.assertEqual(mapped.local("2026-07-06 08:00", "Europe/Stockholm"), "2026-07-06T06:00:00Z")
        self.assertIsNone(mapped.local("", "Europe/Stockholm"))
        self.assertIsNone(mapped.local(None, "Europe/Stockholm"))

    def test_valid_a_day_without_end(self):
        # 644 a service that gives no end is valid a day
        self.assertEqual(
            mapped.valid("2026-12-05T17:00:00Z"),
            {"startTime": "2026-12-05T17:00:00Z", "endTime": "2026-12-06T17:00:00Z"},
        )
        self.assertEqual(mapped.valid(None), {})

    def test_every_mapping_is_a_format(self):
        # 644 the config may name each mapping as its documents' format
        for fmt in mapped.FORMATS:
            self.assertIn(fmt, caaml.FORMATS)

    def test_wrong_document_raises(self):
        # 644 an answer a mapping does not expect fails its document, named by format
        for fmt in mapped.FORMATS:
            with self.subTest(fmt), self.assertRaises(caaml.CaamlError):
                caaml.parse(b"<html><body>maintenance</body></html>", fmt, "en")


class Services(unittest.TestCase):
    def test_hscr(self):
        # 644 Czech regions by their number; 6 is not assessed
        b = read("hscr-json", "hscr.json", "cs")
        self.assertEqual(ids(b), ["CZ-06", "CZ-04"])
        self.assertEqual(levels(b), ["no_rating", "no_rating"])
        self.assertEqual(b[0]["lang"], "cs")
        self.assertIn("Jeseníkách", b[0]["avalancheActivity"]["comment"])

    def test_sais(self):
        # 644 Scottish areas by number; the level is said in the stability text
        b = read("sais-json", "sais.json", "en")
        self.assertEqual(ids(b), ["GB-SCT-3", "GB-SCT-2"])
        self.assertEqual(levels(b), ["low", "low"])
        self.assertEqual(b[0]["validTime"]["startTime"], "2026-12-05T18:00:00Z")

    def test_sais_without_level_said(self):
        # 644 a forecast that names no hazard is not rated
        record = {"ID": "1", "DatePublished": "2026-12-05", "Region": "7", "SnowStability": "Patchy."}
        b = caaml.parse(json.dumps([record]).encode(), "sais-json", "en")
        self.assertEqual(levels(b), ["no_rating"])

    def test_imo(self):
        # 644 Icelandic areas by code, the country's snowpack beside each
        b = read("imo-xml", "imo.xml", "en")
        self.assertEqual(sorted(ids(b)), ["IS-AF", "IS-SV", "IS-TN", "IS-VN"])
        self.assertIn("persistant weak layer", b[0]["snowpackStructure"]["comment"])
        self.assertIn("Eyjafjörður", b[0]["snowpackStructure"]["comment"])

    def test_icgc_languages_share_ids(self):
        # 644 Catalan zones by number, the same id in each language, Aran left to Lauegi
        ca, en = read("icgc-json", "icgc-ca.json", "ca"), read("icgc-json", "icgc-en.json", "en")
        self.assertEqual([x["bulletinID"] for x in ca], [x["bulletinID"] for x in en])
        self.assertEqual(ids(ca), ["ES-CT-RF", "ES-CT-PA", "ES-CT-PP", "ES-CT-VN", "ES-CT-PR", "ES-CT-TF"])
        self.assertEqual(ca[0]["validTime"]["endTime"], "2026-12-10T13:00:00Z")

    def test_sma_date_is_month_first(self):
        # 644 the bug: Andorra's 12/06/2026 read as the twelfth of June
        b = read("sma-xml", "sma.xml", "en")
        self.assertEqual(ids(b), ["AD-01", "AD-02", "AD-03"])
        self.assertEqual(b[0]["validTime"]["startTime"], "2026-12-06T15:00:00Z")
        self.assertEqual(levels(b), ["no_rating"] * 3)

    def test_gopr_picks_its_language_and_eaws_regions(self):
        # 644 one document holds Polish and English; regions without an EAWS id are left out
        pl, en = read("gopr-json", "gopr.json", "pl"), read("gopr-json", "gopr.json", "en")
        self.assertEqual(ids(pl), ["PL-01", "PL-02"])
        self.assertEqual({x["lang"] for x in pl}, {"pl"})
        self.assertEqual({x["lang"] for x in en}, {"en"})
        self.assertEqual(levels(pl), ["no_rating", "low"])
        self.assertEqual(pl[0]["validTime"]["startTime"], "2026-12-05T16:15:08Z")
        self.assertIn("Karkonoszy", pl[0]["highlights"])

    def test_naturvardsverket(self):
        # 644 Swedish areas by number, their html assessment as plain text
        b = read("naturvardsverket-json", "naturvardsverket.json", "sv")
        self.assertEqual(ids(b), ["SE-01", "SE-02"])
        self.assertNotIn("<div>", b[0]["avalancheActivity"]["comment"])
        self.assertEqual(b[0]["validTime"]["endTime"], "2026-12-15T17:00:00Z")

    def test_nve_days_and_problems(self):
        # 644 one Norwegian region's warned days; the day not warned yet is left out
        b = read("nve-json", "nve.json", "en")
        self.assertEqual([x["bulletinID"] for x in b], ["nve-472494", "nve-472569"])
        self.assertEqual(levels(b), ["moderate", "moderate"])
        problem = b[0]["avalancheProblems"][0]
        self.assertEqual(problem["problemType"], "persistent_weak_layers")
        self.assertEqual(problem["aspects"], ["N", "NE", "SW", "W", "NW"])
        self.assertEqual(problem["avalancheSize"], 2)

    def test_nve_problem_band(self):
        # 644 above, below, or no band where NVE gives height 0
        base = {"AvalancheProblemTypeName": "Wind slab", "ValidExpositions": "10000000"}
        self.assertEqual(
            mapped._nve_problem(base | {"ExposedHeight1": 800, "ExposedHeightFill": 1})["elevation"],
            {"lowerBound": "800"},
        )
        self.assertEqual(
            mapped._nve_problem(base | {"ExposedHeight1": 800, "ExposedHeightFill": 2})["elevation"],
            {"upperBound": "800"},
        )
        self.assertIsNone(mapped._nve_problem(base | {"ExposedHeight1": 0, "ExposedHeightFill": 1})["elevation"])
        self.assertIsNone(mapped._nve_problem({"AvalancheProblemTypeName": "Something else"}))

    def test_meteomont_highest_per_region(self):
        # 644 the highest sub-sector of a region alone METEOMONT warns for; AINEVA's regions are left
        b = read("meteomont-json", "meteomont.json", "it")
        self.assertEqual(ids(b), ["IT-42", "IT-52"])
        self.assertEqual(levels(b)[1], "no_snow")

    def test_meteomont_highest_wins(self):
        # 644 a moderate sub-sector raises its region above the others' low
        rows = [
            {"regione": "TOSCANA", "colorePericolo1": c, "dataRif": "2026-12-05T00:00:00", "quotaN": "1500"}
            for c in ("01", "02", "00")
        ]
        b = caaml.parse(json.dumps({"giorno0": {"previsioneValanga": rows}}).encode(), "meteomont-json", "it")
        self.assertEqual(levels(b), ["moderate"])

    def test_ukrhmc(self):
        # 644 Ukrainian areas by number; no level is not rated
        b = read("ukrhmc-json", "ukrhmc.json", "en")
        self.assertEqual(ids(b), ["UA-01", "UA-02", "UA-03", "UA-04", "UA-05"])
        self.assertEqual(set(levels(b)), {"no_rating"})


class Collecting(unittest.TestCase):
    def test_micro_regions_fetched_singly(self):
        # 644 an API taking one micro-region at a time is asked for each, its answers joined
        self.assertEqual(
            collect.addresses("https://x.test/{micro_region}/2/", ["3003", "3006"]),
            ["https://x.test/3003/2/", "https://x.test/3006/2/"],
        )
        self.assertEqual(collect.addresses("https://x.test/a", ["3003"]), ["https://x.test/a"])
        self.assertEqual(collect.addresses("https://x.test/{micro_region}", None), [])

    def test_long_expired_left_out(self):
        # 644 a bulletin that ended over two days ago is left out; one ending yesterday stays
        old = {"bulletinID": "a", "validTime": {"endTime": "2024-12-24T11:00:00Z"}}
        recent = {"bulletinID": "b", "validTime": {"endTime": "2026-12-04T18:00:00Z"}}
        open_ended = {"bulletinID": "c", "validTime": {"startTime": "2024-01-01T00:00:00Z"}}
        kept = quiet(collect.current, [old, recent, open_ended], "2026-12-05T17:15:00Z")
        self.assertEqual([b["bulletinID"] for b in kept], ["b", "c"])

    def test_nve_source_reads_each_region(self):
        # 644 the whole run over a source of micro-regions
        with open(os.path.join(HERE, "nve.json"), "rb") as f:
            page = f.read()
        source = {
            "id": "no-nve",
            "regions": ["NO"],
            "primaryLanguage": "en",
            "microRegions": ["3003", "3006"],
            "bulletins": [{"language": "en", "format": "nve-json", "url": "https://n.test/{micro_region}/2/"}],
        }
        pages = {"https://n.test/3003/2/": page, "https://n.test/3006/2/": page}
        doc, ok = quiet(collect.build, {"sources": [source]}, lambda u: pages[u], now="2026-12-06T08:00:00Z")
        self.assertTrue(ok)
        self.assertEqual(len(doc["bulletins"]), 2)
        self.assertEqual(doc["sources"][0]["documents"][0]["bulletins"], 4)


SERVICE = {"name": "NVE", "url": {"en": "https://varsom.test", "api": "https://nve.test/v6/{micro_region}/2/"}}
OUTLINE = {"features": [{"properties": {"id": "NO", "aws": [SERVICE]}}]}
CONFIG = {
    "sources": [{"id": "no-nve", "name": "NVE", "regions": ["NO"], "api": ["https://nve.test/v6/{micro_region}/2/"]}],
    "unsupported": [],
}


class Watching(unittest.TestCase):
    def test_nothing_changed_says_nothing(self):
        # 644 the outline as the config noted it gives an empty report
        self.assertEqual(watch.report(CONFIG, OUTLINE, None), "")

    def test_changed_api_is_reported(self):
        # 644 a service moving its API is named with its new address
        outline = copy.deepcopy(OUTLINE)
        outline["features"][0]["properties"]["aws"][0]["url"]["api"] = "https://nve.test/v7/{micro_region}/2/"
        text = watch.report(CONFIG, outline, None)
        self.assertIn("**changed** NO – NVE (source `no-nve`)", text)
        self.assertIn("v7", text)

    def test_new_and_gone_services_are_reported(self):
        # 644 a service the outline adds and one it drops
        outline = {
            "features": [{"properties": {"id": "XX", "aws": [{"name": "New", "url": {"api": "https://n.test"}}]}}]
        }
        config = copy.deepcopy(CONFIG)
        config["unsupported"] = [{"id": "yy-old", "name": "Old", "regions": ["YY"], "api": [], "reason": "x"}]
        text = watch.report(config, outline, None)
        self.assertIn("**new** XX – New", text)
        self.assertIn("**gone** YY – Old (`yy-old`)", text)

    def test_unreadable_answer_reported_unreachable_not(self):
        # 644 a document that answered but no longer reads is a change; a 404 or timeout is not
        bulletins = {
            "sources": [
                {
                    "id": "cz-hs-cr",
                    "documents": [
                        {
                            "language": "cs",
                            "format": "hscr-json",
                            "status": "failed",
                            "error": "hscr-json: JSON can't be read",
                        },
                        {
                            "language": "en",
                            "format": "hscr-json",
                            "status": "failed",
                            "error": "x: HTTP Error 404: Not Found",
                        },
                        {
                            "language": "de",
                            "format": "hscr-json",
                            "status": "failed",
                            "error": "<urlopen error timed out>",
                        },
                    ],
                }
            ]
        }
        text = watch.report(CONFIG, OUTLINE, bulletins)
        self.assertIn("**unreadable** `cz-hs-cr` cs (hscr-json)", text)
        self.assertNotIn(" en (", text)
        self.assertNotIn(" de (", text)

    def test_off_season_empty_answer_is_no_change(self):
        # 648 bug: AEMET's end-of-season notice, no bulletin, was reported as a changed format
        doc = {"language": "es", "format": "aemet-xml", "status": "failed", "error": "no bulletins in the document"}
        bulletins = {"sources": [{"id": "es-aemet", "documents": [doc]}]}
        self.assertNotIn("es-aemet", watch.report(CONFIG, OUTLINE, bulletins))

    def test_main_writes_the_report(self):
        # 644 the report goes to --report, empty when nothing changed
        with tempfile.TemporaryDirectory() as tmp:
            config, report = os.path.join(tmp, "c.json"), os.path.join(tmp, "r.md")
            with open(config, "w") as f:
                json.dump(CONFIG | {"outline": {"url": "https://o.test"}}, f)
            original = watch.Fetcher.__call__
            watch.Fetcher.__call__ = lambda self, url: json.dumps(OUTLINE).encode()
            try:
                code = quiet(watch.main, [f"--config={config}", f"--report={report}", "--bulletins=/nonexistent"])
            finally:
                watch.Fetcher.__call__ = original
            self.assertEqual(code, 0)
            with open(report) as f:
                self.assertEqual(f.read(), "")


if __name__ == "__main__":
    sys.exit(unittest.main())
