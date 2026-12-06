"""650 Liechtenstein, which SLF's data carries, counted as read by SLF and not unsupported."""

import unittest

from load import worker

outline = worker("avalanche/outline.py")

SLF = {
    "de": "https://whiterisk.ch/de/conditions",
    "api": "https://aws.slf.ch/api/bulletin/caaml/{lang}/json",
    "api:lang": ["en", "de", "it", "fr"],
}


def feature(region, *services):
    return {"properties": {"id": region, "aws": list(services)}}


class Liechtenstein(unittest.TestCase):
    def test_region_without_api_joins_service_of_its_name(self):
        # 650 bug: LI, named SLF without an API, was listed unsupported beside SLF's CH
        found = outline.services(
            {
                "features": [
                    feature("CH", {"name": "SLF", "url": SLF}),
                    feature("LI", {"name": "SLF", "url": {"de": "https://whiterisk.ch/de/conditions"}}),
                ]
            }
        )
        self.assertEqual([(s["name"], s["regions"]) for s in found], [("SLF", ["CH", "LI"])])

    def test_no_api_anywhere_stays_unread(self):
        # 650 a service with no API in any region is still unsupported
        found = outline.services({"features": [feature("IT-21", {"name": "METEOMONT Esercito", "url": {}})]})
        self.assertEqual(found[0]["regions"], ["IT-21"])
        self.assertEqual(outline.why_not(found[0]["docs"]), "the outline names no API")

    def test_other_name_is_not_joined(self):
        # 650 METEOMONT Esercito does not join METEOMONT Carabinieri
        found = outline.services(
            {
                "features": [
                    feature("IT-42", {"name": "METEOMONT Carabinieri", "url": {"api": "https://x.test/a.json"}}),
                    feature("IT-21", {"name": "METEOMONT Esercito", "url": {"it": "https://x.test"}}),
                ]
            }
        )
        self.assertEqual(sorted(s["name"] for s in found), ["METEOMONT Carabinieri", "METEOMONT Esercito"])


if __name__ == "__main__":
    unittest.main()
