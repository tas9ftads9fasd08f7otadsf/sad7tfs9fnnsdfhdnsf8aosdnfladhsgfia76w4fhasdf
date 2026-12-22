"""757 Which continent an avalanche region is on, as maps-core's `Continent` says."""

import json
import os
import re
import sys
import unittest

from load import FIXTURES, worker

continents = worker("avalanche/continents.py")


def swift_continents():
    """757 maps-core's `Continent.swift`, a fixture both repos' PRs refresh: key → countries."""
    with open(os.path.join(FIXTURES, "avalanche", "Continent.swift"), encoding="utf-8") as f:
        source = f.read()
    keys = {name: raw or name for name, raw in re.findall(r'^    case (\w+)(?: = "([^"]+)")?$', source, re.M)}
    body = source[source.index("public var countries") : source.index("public static func of")]
    found = {
        keys[name]: (block or line).replace("\\", " ").split()
        for name, block, line in re.findall(r'case \.(\w+):\s*codes = (?:"""(.*?)"""|"([^"]*)")', body, re.S)
    }
    return {key: found[key] for key in keys.values()}


class Table(unittest.TestCase):
    def test_config_is_maps_core_s(self):
        # 757 same keys, countries and order as `Continent`
        with open(continents.CONFIG, encoding="utf-8") as f:
            config = json.load(f)
        self.assertEqual(config, swift_continents())
        self.assertEqual(list(config), list(swift_continents()))
        self.assertEqual(continents.continents(), list(config))

    def test_every_country_once(self):
        # 757 a country on two continents would split its bulletins by chance
        codes = [code for held in swift_continents().values() for code in held]
        self.assertEqual(len(codes), len(set(codes)))


class Lookup(unittest.TestCase):
    def test_regions(self):
        # 757 the plan's examples (§3.1) and a bare country
        cases = {
            "AT-07": "europe",
            "IT-MeteoMont": "europe",
            "IS-SV": "europe",
            "UA-1": "europe",
            "GE-MM-01": "asia",
            "JP-JAN-HAKUBA": "asia",
            "US-NWAC-3030": "north-america",
            "AR-CIAV-01": "south-america",
            "NZ-MSC-07": "oceania",
            "AD": "europe",
            "SI4": "europe",
        }
        for region, continent in cases.items():
            with self.subTest(region):
                self.assertEqual(continents.continent_of(region), continent)

    def test_unknown_country_is_an_error(self):
        # 757 never a silent drop
        for region in ("ZZ-1", "", "A", "at-07", "-07", None):
            with self.subTest(region), self.assertRaises(continents.UnknownCountry):
                continents.continent_of(region)


if __name__ == "__main__":
    sys.exit(unittest.main())
