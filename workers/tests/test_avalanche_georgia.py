"""661 Avalanche Georgia: its CAAML v6 JSON answer, read and collected from the config's source."""

import io
import json
import os
import sys
import unittest
from contextlib import redirect_stdout

from load import FIXTURES, worker

caaml = worker("avalanche/caaml.py", "caaml")
collect = worker("avalanche/collect.py")

LATEST = "https://avalanche.ge/api/v1/bulletins/latest"


def answer():
    with open(os.path.join(FIXTURES, "avalanche", "avalanche-ge-en.caaml6.json"), "rb") as f:
        return f.read()


def source():
    with open(os.path.join(collect._ROOT, "config", "avalanche-bulletins.json"), encoding="utf-8") as f:
        config = json.load(f)
    return config, next(s for s in config["sources"] if s["id"] == "ge-avalanche-georgia")


class Georgia(unittest.TestCase):
    def test_answer_reads_as_caaml6_json(self):
        # 661 the answer of 2026-12-08: the pre-season note for Gudauri, unrated at each elevation
        bulletins = caaml.parse(answer(), "caaml6-json", "en")
        self.assertEqual(len(bulletins), 1)
        b = bulletins[0]
        self.assertEqual(b["regions"], [{"regionID": "GE-MM-01", "name": "Gudauri Backcountry"}])
        self.assertEqual([r["mainValue"] for r in b["dangerRatings"]], ["no_rating"] * 3)
        self.assertEqual(b["validTime"]["endTime"], "2026-12-19T14:00:00Z")
        self.assertIn("Gudauri", b["avalancheActivity"]["comment"])

    def test_source_covers_georgia_only(self):
        # 661 its own source, not the EAWS outline's, and nothing else claims GE
        config, ge = source()
        self.assertNotIn("from", ge)
        self.assertEqual(ge["regions"], ["GE"])
        self.assertEqual(ge["bulletins"], [{"language": "en", "format": "caaml6-json", "url": LATEST}])
        others = [s["id"] for s in config["sources"] if s is not ge and collect.covers("GE-MM-01", s["regions"])]
        self.assertEqual(others, [])

    def test_collected_named_and_owned(self):
        # 661 the bulletin keeps its own region name, so no EAWS names table is asked
        config, ge = source()
        asked = []

        def fetch(url):
            asked.append(url)
            if url == LATEST:
                return answer()
            raise OSError(f"{url}: 404")

        with redirect_stdout(io.StringIO()):
            doc, ok = collect.build({"sources": [ge]}, fetch, now="2026-12-08T17:15:00Z")
        self.assertTrue(ok)
        self.assertEqual(asked, [LATEST])
        self.assertEqual(doc["sources"][0]["status"], "ok")
        (b,) = doc["bulletins"]
        self.assertEqual(b["customData"]["RIKI"], {"sourceID": "ge-avalanche-georgia"})
        self.assertEqual(b["source"]["provider"], {"name": "Avalanche Georgia", "website": "https://avalanche.ge"})
        self.assertEqual(doc["duplicates"], [])

    def test_failed_answer_keeps_the_note_until_it_ends(self):
        # 661 avalanche.ge down: the last valid bulletin stays, marked stale, and goes once it ends
        _, ge = source()
        with redirect_stdout(io.StringIO()):
            first, _ = collect.build({"sources": [ge]}, lambda url: answer(), now="2026-12-08T17:15:00Z")

            def down(url):
                raise OSError("unreachable")

            kept, _ = collect.build({"sources": [ge]}, down, previous=first, now="2026-12-10T17:15:00Z")
            gone, _ = collect.build({"sources": [ge]}, down, previous=first, now="2026-12-20T17:15:00Z")
        self.assertEqual(kept["sources"][0]["status"], "stale")
        self.assertTrue(kept["bulletins"][0]["customData"]["RIKI"]["stale"])
        self.assertEqual(gone["bulletins"], [])
        self.assertEqual(gone["sources"][0]["status"], "failed")

    def test_config_round_trips(self):
        # 661 the config stays in outline.py's own layout with the new source in it
        path = os.path.join(collect._ROOT, "config", "avalanche-bulletins.json")
        with open(path, encoding="utf-8") as f:
            text = f.read()
        outline = worker("avalanche/outline.py", "outline")
        self.assertEqual(outline.dumps(json.loads(text)), text)


if __name__ == "__main__":
    sys.exit(unittest.main())
