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


def ortho(sheet, date, link, colour="RGB", pixel="0.25", system="PL-1992"):
    stamp = f"<gugik:akt_data><gml:timePosition>{date}</gml:timePosition></gugik:akt_data>" if date else ""
    tags = f"<gugik:url_do_pobrania>{link}</gugik:url_do_pobrania>" if link else ""
    tags += f"<gugik:kolor>{colour}</gugik:kolor>" if colour is not None else ""
    tags += f"<gugik:piksel>{pixel}</gugik:piksel>" if pixel is not None else ""
    return (
        f"<wfs:member><gugik:SkorowidzOrtofomapy2024><gugik:godlo>{sheet}</gugik:godlo>"
        f"<gugik:uklad_xy>{system}</gugik:uklad_xy>{stamp}{tags}</gugik:SkorowidzOrtofomapy2024></wfs:member>"
    )


def tif(n, sheet):
    return f"https://opendata.geoportal.gov.pl/ortofotomapa/{n}/{n}_1_{sheet}.tif"


ORTHO_CAPS = "<Name>gugik:SkorowidzOrtofomapy2024</Name>"


def ortho_index(pages):
    """A fake index answering capabilities, then each (layer, box)'s pages from `pages(box, start)`."""

    def fetch(u):
        if "GetCapabilities" in u:
            return ORTHO_CAPS
        query = urllib.parse.parse_qs(urllib.parse.urlsplit(u).query)
        return page(pages(query["FILTER"][0], int(query["STARTINDEX"][0])))

    return fetch


class OrthoIndex(unittest.TestCase):
    def test_layers_whatever_the_spelling(self):
        # 837 every yearly orthophoto layer is read, oldest first, however GUGiK spells its name
        caps = (
            "<Name>gugik:SkorowidzOrtofomapy2024</Name><Name>gugik:SkorowidzOrtofotomapy2019</Name>"
            "<Name>gugik:SkorowidzNMT2024</Name><Name>gugik:SkorowidzOrtofomapy2024</Name>"
        )
        self.assertEqual(
            poland.ortho_layers(caps), ["gugik:SkorowidzOrtofotomapy2019", "gugik:SkorowidzOrtofomapy2024"]
        )

    def test_no_layers(self):
        # 837 an answer without orthophoto layers lists none
        self.assertEqual(poland.ortho_layers("<error/>"), [])

    def test_page_url_asks_for_the_box(self):
        # 837 a page asks one layer for sheets touching the box, northing first, with colour and pixel
        u = poland.ortho_page_url("gugik:SkorowidzOrtofomapy2024", 5000, (215000, 261000, 360000, 356000))
        query = urllib.parse.parse_qs(urllib.parse.urlsplit(u).query)
        self.assertTrue(u.startswith(poland.ORTHO_INDEX))
        self.assertEqual(query["STARTINDEX"], ["5000"])
        self.assertIn("<gml:lowerCorner>261000 215000</gml:lowerCorner>", query["FILTER"][0])
        self.assertIn("<gml:upperCorner>356000 360000</gml:upperCorner>", query["FILTER"][0])
        self.assertIn("kolor", query["PROPERTYNAME"][0])
        self.assertIn("piksel", query["PROPERTYNAME"][0])

    def test_colour_sheets_only(self):
        # 837 CIR, grey and sheets of no colour are left out; rgb in any case stays
        rows = poland.ortho_sheets_in(
            page(
                [
                    ortho("a", "2024-05-01", tif(1, "a")),
                    ortho("b", "2024-05-01", tif(2, "b"), colour="CIR"),
                    ortho("c", "2024-05-01", tif(3, "c"), colour="B/W"),
                    ortho("d", "2024-05-01", tif(4, "d"), colour=None),
                    ortho("e", "2024-05-01", tif(5, "e"), colour=" rgb "),
                ]
            )
        )
        self.assertEqual([r["sheet"] for r in rows], ["a", "e"])

    def test_no_address_skipped_without_shifting_the_rest(self):
        # 837 a sheet with no address is left out and the next keeps its own colour
        rows = poland.ortho_sheets_in(
            page([ortho("a", "2024-05-01", ""), ortho("b", "2024-05-01", tif(2, "b"), colour="CIR")])
        )
        self.assertEqual(rows, [])

    def test_pixels(self):
        # 837 a pixel reads with a dot or a comma; a missing or odd one sorts as the coarsest
        cases = [("0.25", 0.25), ("0,10", 0.1), ("0.05 m", 0.05), ("", float("inf")), ("n/a", float("inf"))]
        for text, want in cases:
            self.assertEqual(poland.pixel_of(text), want, text)
        self.assertEqual(
            poland.ortho_sheets_in(page([ortho("a", "", tif(1, "a"), pixel=None)]))[0]["pixel"], float("inf")
        )

    def test_empty_page(self):
        # 837 an empty page has no sheets
        self.assertEqual(poland.ortho_sheets_in(page([])), [])


class OrthoNewest(unittest.TestCase):
    def row(self, sheet, date, pixel, n, system="PL-1992"):
        return {"sheet": sheet, "system": system, "date": date, "url": tif(n, sheet), "pixel": pixel}

    def test_newest_wins(self):
        # 837 of a sheet's flights the newest is kept, whatever order they come in
        rows = [self.row("a", "2024-05-01", 0.25, 2), self.row("a", "2019-06-01", 0.1, 1)]
        self.assertEqual(poland.newest_ortho(rows)[0]["url"], tif(2, "a"))
        self.assertEqual(poland.newest_ortho(rows[::-1])[0]["url"], tif(2, "a"))

    def test_finer_wins_the_same_day(self):
        # 837 two photos of one day: the finer pixel is kept
        rows = [self.row("a", "2024-05-01", 0.25, 1), self.row("a", "2024-05-01", 0.1, 2)]
        self.assertEqual(poland.newest_ortho(rows)[0]["url"], tif(2, "a"))

    def test_sheet_is_name_in_system(self):
        # 837 one name in two coordinate systems is two sheets
        rows = [self.row("a", "2024-05-01", 0.25, 1), self.row("a", "2024-05-01", 0.25, 2, "PL-2000:S7")]
        self.assertEqual(len(poland.newest_ortho(rows)), 2)

    def test_none(self):
        # 837 no rows, no sheets
        self.assertEqual(poland.newest_ortho([]), [])


class OrthoFiles(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch.object(poland, "MIN_ORTHO_SHEETS", 2)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_every_box_and_page_read_once_each_sheet(self):
        # 837 every box is paged to its end; a sheet in two boxes is copied once, under its file name
        boxes = {"west": (0, 0, 10, 10), "east": (10, 0, 20, 10)}
        asked = []

        def pages(where, start):
            asked.append(("west" if "0 0</gml:lower" in where else "east", start))
            if start == 0:
                return [ortho(f"s{i}", "2024-05-01", tif(i, f"s{i}")) for i in range(2)]
            return [ortho("s9", "2024-05-01", tif(9, "s9"))]

        with mock.patch.object(poland, "PAGE", 2):
            got = poland.ortho_files(ortho_index(pages), boxes)
        self.assertEqual(sorted(asked), [("east", 0), ("east", 2), ("west", 0), ("west", 2)])
        self.assertEqual([n for n, _ in got], ["0_1_s0.tif", "1_1_s1.tif", "9_1_s9.tif"])

    def test_short_list_is_a_broken_index(self):
        # 837 fewer sheets than the mountains hold stop the run instead of copying a part
        with self.assertRaises(SystemExit) as caught:
            poland.ortho_files(ortho_index(lambda w, s: [ortho("a", "2024-05-01", tif(1, "a"))]), {"x": (0, 0, 1, 1)})
        self.assertIn("expecting over", str(caught.exception))

    def test_no_layer_stops(self):
        # 837 an index without orthophoto layers stops with its address
        with self.assertRaises(SystemExit) as caught:
            poland.ortho_files(lambda u: "<error/>", {"x": (0, 0, 1, 1)})
        self.assertIn(poland.ORTHO_INDEX, str(caught.exception))

    def test_two_sheets_one_file_name_stop(self):
        # 837 two sheets GUGiK names alike would overwrite each other on Drive, so the run stops
        same = "https://opendata.geoportal.gov.pl/ortofotomapa/{}/x.tif"
        rows = [ortho("a", "2024-05-01", same.format(1)), ortho("b", "2024-05-01", same.format(2))]
        with self.assertRaises(SystemExit) as caught:
            poland.ortho_files(ortho_index(lambda w, s: rows), {"x": (0, 0, 1, 1)})
        self.assertIn("x.tif", str(caught.exception))

    def test_mountain_boxes(self):
        # 837 each box lies in Poland's EPSG:2180 extent, west before east and south before north
        for name, (x0, y0, x1, y1) in poland.MOUNTAINS.items():
            self.assertTrue(140000 <= x0 < x1 <= 880000 and 120000 <= y0 < y1 <= 790000, name)

    def test_source_registered(self):
        # 837 the source copies the mountains' sheets into Poland's aerial folder
        sources = worker("drive/sources.py", name="drive_sources")
        src = next(s for s in sources.SOURCES if s.key == "poland-mountains-aerial")
        self.assertEqual(
            (src.kind, src.country, src.label), ("aerial", "Poland", "Poland mountains · GUGiK orthophoto (aerial)")
        )
        self.assertGreater(src.stream_bytes, 0)
