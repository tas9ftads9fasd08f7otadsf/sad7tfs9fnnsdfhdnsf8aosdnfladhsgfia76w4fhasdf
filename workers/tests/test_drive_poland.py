import io
import unittest
import urllib.parse
from unittest import mock

from load import worker

poland = worker("drive/poland.py", name="drive_poland")


def member(sheet, date, url, system="PL-1992"):
    stamp = f"<gugik:akt_data><gml:timePosition>{date}</gml:timePosition></gugik:akt_data>" if date else ""
    link = f"<gugik:url_do_pobrania>{url}</gugik:url_do_pobrania>" if url else ""
    return (
        f"<wfs:member><gugik:SkorowidzNMT2024><gugik:godlo>{sheet}</gugik:godlo>"
        f"<gugik:uklad_xy>{system}</gugik:uklad_xy>{stamp}{link}</gugik:SkorowidzNMT2024></wfs:member>"
    )


def page(members):
    return "<wfs:FeatureCollection>" + "".join(members) + "</wfs:FeatureCollection>"


def url(n, sheet):
    return f"https://opendata.geoportal.gov.pl/NumDaneWys/NMT/{n}/{n}_1_{sheet}.asc"


class Index(unittest.TestCase):
    def test_layers(self):
        # 688 every yearly layer the service lists is read, sorted, so a new year comes in by itself
        caps = (
            "<Name>gugik:SkorowidzNMT2026</Name><Name>gugik:SkorowidzNMT2018</Name><Name>gugik:SkorowidzNMT2026</Name>"
        )
        self.assertEqual(poland.layers(caps), ["gugik:SkorowidzNMT2018", "gugik:SkorowidzNMT2026"])

    def test_no_layers(self):
        # 688 an answer without layers lists none
        self.assertEqual(poland.layers("<error/>"), [])

    def test_page_url(self):
        # 688 a page asks for LiDAR 1 m sheets only, without geometry, from its start
        query = urllib.parse.parse_qs(urllib.parse.urlsplit(poland.page_url("gugik:SkorowidzNMT2024", 5000)).query)
        self.assertEqual(query["TYPENAMES"], ["gugik:SkorowidzNMT2024"])
        self.assertEqual(query["STARTINDEX"], ["5000"])
        self.assertEqual(query["COUNT"], [str(poland.PAGE)])
        self.assertIn("Skaning laserowy", query["FILTER"][0])
        self.assertIn("1.00 m", query["FILTER"][0])
        self.assertNotIn("msGeometry", query["PROPERTYNAME"][0])

    def test_sheets_in(self):
        # 688 a page's sheets with their system, date and address
        got = poland.sheets_in(page([member("M-34-66-B-b-2-2", "2019-02-16", url(1, "a"))]))
        self.assertEqual(
            got, [{"sheet": "M-34-66-B-b-2-2", "system": "PL-1992", "date": "2019-02-16", "url": url(1, "a")}]
        )

    def test_sheet_without_address_skipped(self):
        # 688 a sheet with no download address can't be copied and is left out
        self.assertEqual(poland.sheets_in(page([member("a", "2020-01-01", "")])), [])

    def test_sheet_without_date(self):
        # 688 a missing date reads as the oldest, not as an error
        self.assertEqual(poland.sheets_in(page([member("a", "", url(1, "a"))]))[0]["date"], "")

    def test_empty_page(self):
        # 688 an empty page has no sheets
        self.assertEqual(poland.sheets_in(page([])), [])


class Paging(unittest.TestCase):
    def test_pages_until_short(self):
        # 688 a full page asks for the next; a short one ends the layer
        asked = []

        def fetch(u):
            start = int(urllib.parse.parse_qs(urllib.parse.urlsplit(u).query)["STARTINDEX"][0])
            asked.append(start)
            n = 2 if start == 0 else 1
            return page([member(f"s{start + i}", "2020-01-01", url(start + i, "x")) for i in range(n)])

        with mock.patch.object(poland, "PAGE", 2):
            got = poland.layer_sheets("gugik:SkorowidzNMT2020", fetch)
        self.assertEqual(asked, [0, 2])
        self.assertEqual(len(got), 3)


class Newest(unittest.TestCase):
    def test_newest_date_wins(self):
        # 688 a sheet flown twice keeps its newest version
        old = {"sheet": "a", "system": "PL-1992", "date": "2012-05-01", "url": url(1, "a")}
        new = {"sheet": "a", "system": "PL-1992", "date": "2023-07-01", "url": url(2, "a")}
        self.assertEqual(poland.newest([new, old]), [new])
        self.assertEqual(poland.newest([old, new]), [new])

    def test_same_date_takes_one(self):
        # 688 two versions of one date give one sheet, the same whichever comes first
        a = {"sheet": "a", "system": "PL-1992", "date": "2020-01-01", "url": url(1, "a")}
        b = {**a, "url": url(2, "a")}
        self.assertEqual(poland.newest([a, b]), poland.newest([b, a]))
        self.assertEqual(len(poland.newest([a, b])), 1)

    def test_systems_apart(self):
        # 688 the same name in another coordinate system is another sheet
        a = {"sheet": "a", "system": "PL-1992", "date": "2020-01-01", "url": url(1, "a")}
        b = {**a, "system": "PL-2000:S6", "url": url(2, "a")}
        self.assertEqual(len(poland.newest([a, b])), 2)

    def test_empty(self):
        # 688 no sheets give none
        self.assertEqual(poland.newest([]), [])


class Files(unittest.TestCase):
    def fetch(self, layers):
        def fetch(u):
            if "GetCapabilities" in u:
                return "".join(f"<Name>gugik:SkorowidzNMT{y}</Name>" for y in layers)
            layer = urllib.parse.parse_qs(urllib.parse.urlsplit(u).query)["TYPENAMES"][0]
            year = int(layer[-4:])
            return page([member("a", f"{year}-01-01", url(year, "a")), member(f"only{year}", "", url(year, "b"))])

        return fetch

    def test_files(self):
        # 688 the newest version of each sheet across the years, named as GUGiK names the file
        with mock.patch.object(poland, "MIN_SHEETS", 1):
            got = poland.files(self.fetch([2019, 2024]))
        self.assertEqual(
            got,
            sorted(
                [
                    ("2024_1_a.asc", url(2024, "a")),
                    ("2019_1_b.asc", url(2019, "b")),
                    ("2024_1_b.asc", url(2024, "b")),
                ]
            ),
        )

    def test_short_index(self):
        # 688 an index far below the country's sheets stops the run instead of copying a part
        with self.assertRaises(SystemExit):
            poland.files(self.fetch([2024]))

    def test_no_layers(self):
        # 688 a service listing no layers stops the run
        with self.assertRaises(SystemExit):
            poland.files(lambda u: "<error/>")


class Read(unittest.TestCase):
    def test_retries(self):
        # 688 a dropped index read is retried
        answers = [OSError("reset"), io.BytesIO(b"<ok/>")]

        def opener(req, timeout=None):
            answer = answers.pop(0)
            if isinstance(answer, Exception):
                raise answer
            return answer

        with mock.patch("sys.stdout", io.StringIO()):
            self.assertEqual(poland.read("https://x.test/", opener, sleep=lambda s: None), "<ok/>")

    def test_gives_up(self):
        # 688 an index that never answers stops the run
        def opener(req, timeout=None):
            raise OSError("reset")

        with mock.patch("sys.stdout", io.StringIO()), self.assertRaises(SystemExit):
            poland.read("https://x.test/", opener, sleep=lambda s: None)


if __name__ == "__main__":
    unittest.main()
