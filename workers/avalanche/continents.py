"""The continent an avalanche region belongs to, by its country, as maps-core's `Continent`."""

import functools
import json
import os

_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CONFIG = os.path.join(_ROOT, "config", "continents.json")


class UnknownCountry(ValueError):
    pass


@functools.cache
def countries(path=CONFIG):
    """Each country's continent, by its ISO 3166-1 code."""
    with open(path, encoding="utf-8") as f:
        return {code: continent for continent, codes in json.load(f).items() for code in codes}


def continents(path=CONFIG):
    """The continents' keys, in maps-core's order."""
    return list(dict.fromkeys(countries(path).values()))


def continent_of(region_id, path=CONFIG):
    """`europe` for `AT-07`, `north-america` for `US-NWAC-3030`; a region id starts with its country."""
    code, _, _ = str(region_id).partition("-")
    try:
        return countries(path)[code]
    except KeyError:
        raise UnknownCountry(f"region `{region_id}`: no continent holds the country `{code}`") from None
