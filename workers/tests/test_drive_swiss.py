import io
import json
import os
import unittest
import urllib.parse

from load import worker

swiss = worker("drive/swiss.py", name="drive_swiss")
raw = worker("drive/raw.py", name="drive_raw")

COLL = "ch.swisstopo.swissalti3d"


def item(year, tile, *assets):
    base = f"https://data.geo.admin.ch/{COLL}/swissalti3d_{year}_{tile}"
    return {
        "id": f"swissalti3d_{year}_{tile}",
        "assets": {a: {"href": f"{base}/{a}"} for a in assets},
    }


def alti(year, tile):
    return item(
        year, tile, f"swissalti3d_{year}_{tile}_0.5_2056_5728.tif", f"swissalti3d_{year}_{tile}_2_2056_5728.tif"
    )


class Api:
    """A STAC API serving `pages` of features per box, the next page by a cursor link."""

    def __init__(self, pages, fail=0):
        self.pages, self.fail, self.asked = pages, fail, []

    def __call__(self, req, timeout=None):
        self.asked.append(req.full_url)
        if self.fail:
            self.fail -= 1
            raise OSError("connection reset")
        query = urllib.parse.parse_qs(urllib.parse.urlparse(req.full_url).query)
        n = int(query.get("cursor", ["0"])[0])
        pages = self.pages(query["bbox"][0]) if callable(self.pages) else self.pages
        links = [{"rel": "next", "href": req.full_url.split("&cursor=")[0] + f"&cursor={n + 1}"}]
        body = {"features": pages[n], "links": links if n + 1 < len(pages) else []}
        return io.BytesIO(json.dumps(body).encode())


class Strips(unittest.TestCase):
    def test_strips_cover_the_box_side_by_side(self):
        # 747 the strips meet edge to edge from the box's west to its east
        got = swiss.strips((0, 0, 4, 1), 4)
        self.assertEqual(got, [(0, 0, 1, 1), (1, 0, 2, 1), (2, 0, 3, 1), (3, 0, 4, 1)])

    def test_one_strip_is_the_box(self):
        # 747 the smallest cut is the whole box
        self.assertEqual(swiss.strips((5.9, 45.8, 10.5, 47.9), 1), [(5.9, 45.8, 10.5, 47.9)])


class Newest(unittest.TestCase):
    def test_the_newest_year_of_a_tile_wins(self):
        # 747 a tile flown in 2019 and 2025 is copied once, from 2025
        got = swiss.newest([(i["id"], {k: v["href"] for k, v in i["assets"].items()}) for i in (
            alti("2019", "2600-1200"), alti("2025", "2600-1200"), alti("2021", "2600-1200"))], "_0.5_2056_5728.tif")  # fmt: skip
        self.assertEqual([n for n, _ in got], ["swissalti3d_2025_2600-1200_0.5_2056_5728.tif"])
        self.assertTrue(got[0][1].endswith("/swissalti3d_2025_2600-1200/swissalti3d_2025_2600-1200_0.5_2056_5728.tif"))

    def test_only_the_finest_grid_is_taken(self):
        # 747 the 2 m twin and the xyz zips are left out
        found = [
            (alti("2023", "2700-1100")["id"], {k: v["href"] for k, v in alti("2023", "2700-1100")["assets"].items()})
        ]
        self.assertEqual(
            [n for n, _ in swiss.newest(found, "_0.5_2056_5728.tif")], ["swissalti3d_2023_2700-1100_0.5_2056_5728.tif"]
        )

    def test_a_newer_year_without_the_asset_keeps_the_older(self):
        # 747 a year published only at 2 m doesn't hide the tile's 0.5 m of an earlier year
        newer = item("2026", "2600-1200", "swissalti3d_2026_2600-1200_2_2056_5728.tif")
        found = [(i["id"], {k: v["href"] for k, v in i["assets"].items()}) for i in (alti("2022", "2600-1200"), newer)]
        self.assertEqual(
            [n for n, _ in swiss.newest(found, "_0.5_2056_5728.tif")], ["swissalti3d_2022_2600-1200_0.5_2056_5728.tif"]
        )

    def test_listed_twice_on_a_seam_is_kept_once(self):
        # 747 an item crossing two strips comes back from both
        one = alti("2024", "2650-1150")
        pair = (one["id"], {k: v["href"] for k, v in one["assets"].items()})
        self.assertEqual(len(swiss.newest([pair, pair], "_0.5_2056_5728.tif")), 1)

    def test_odd_ids_and_nothing(self):
        # 747 an id without year and tile, or no items at all, gives nothing
        self.assertEqual(swiss.newest([], ".tif"), [])
        self.assertEqual(swiss.newest([("swissalti3d", {"a.tif": "u"})], ".tif"), [])

    def test_sorted_by_name(self):
        # 747 the same listing always gives the same order, so runners share files alike
        found = [
            (i["id"], {k: v["href"] for k, v in i["assets"].items()})
            for i in (alti("2023", "2700-1100"), alti("2021", "2500-1100"))
        ]
        names = [n for n, _ in swiss.newest(found, "_0.5_2056_5728.tif")]
        self.assertEqual(names, sorted(names))


class Items(unittest.TestCase):
    def test_pages_are_followed_to_the_end(self):
        # 747 the api gives 100 items a page and a next link until the last
        api = Api([[alti("2020", "2600-1200")], [alti("2021", "2601-1200")], [alti("2022", "2602-1200")]])
        got = swiss.items(COLL, (1, 2, 3, 4), api, sleep=lambda s: None)
        self.assertEqual(
            [i for i, _ in got],
            ["swissalti3d_2020_2600-1200", "swissalti3d_2021_2601-1200", "swissalti3d_2022_2602-1200"],
        )
        self.assertIn("bbox=1%2C2%2C3%2C4", api.asked[0])
        self.assertIn("limit=100", api.asked[0])

    def test_an_empty_box(self):
        # 747 a strip over no tile is one empty page
        self.assertEqual(swiss.items(COLL, (0, 0, 1, 1), Api([[]]), sleep=lambda s: None), [])

    def test_a_dropped_page_is_asked_again(self):
        # 747 a reset connection costs a retry, not the listing
        api = Api([[alti("2020", "2600-1200")]], fail=2)
        self.assertEqual(len(swiss.items(COLL, (0, 0, 1, 1), api, sleep=lambda s: None)), 1)
        self.assertEqual(len(api.asked), 3)

    def test_a_page_that_never_comes_stops(self):
        # 747 an api down for every try is an error, not a short listing
        with self.assertRaises(SystemExit) as cm:
            swiss.items(COLL, (0, 0, 1, 1), Api([[]], fail=swiss.TRIES), sleep=lambda s: None)
        self.assertIn("STAC", str(cm.exception))


class Files(unittest.TestCase):
    def test_a_short_listing_is_an_error(self):
        # 747 a broken api must not read as a smaller country
        with self.assertRaises(SystemExit) as cm:
            swiss.files((COLL, "_0.5_2056_5728.tif", 3), Api([[alti("2020", "2600-1200")]]), sleep=lambda s: None)
        self.assertIn("1 tiles", str(cm.exception))

    def test_every_strip_is_listed(self):
        # 747 each strip of the box has its own tiles, all of them in the listing
        def pages(bbox):
            west = int(float(bbox.split(",")[0]) * 100)
            return [[alti("2025", f"{west:04d}-1200")]]

        got = swiss.files((COLL, "_0.5_2056_5728.tif", swiss.STRIPS), Api(pages), sleep=lambda s: None)
        self.assertEqual(len(got), swiss.STRIPS)


class Sources(unittest.TestCase):
    def test_terrain_and_photos_are_sources(self):
        # 747 swissALTI3D under the LiDAR root, SWISSIMAGE under the aerial one, both in Switzerland/
        alt, img = raw.source_or_die("switzerland"), raw.source_or_die("switzerland-aerial")
        self.assertEqual((alt.kind, alt.country, alt.path), ("lidar", "Switzerland", ("swissALTI3D 0.5 m",)))
        self.assertEqual((img.kind, img.country, img.path), ("aerial", "Switzerland", ("SWISSIMAGE 10 cm",)))

    def test_both_stream_past_the_disk(self):
        # 747 a run's share is far over its largest tile, so every run copies files
        for key in ("switzerland", "switzerland-aerial"):
            src = raw.source_or_die(key)
            self.assertGreater(src.stream_bytes, 100 * src.largest)
            self.assertEqual(src.streams, 16)

    def test_the_check_offers_them(self):
        # 747 the completeness check can be asked about Switzerland alone
        path = os.path.join(os.path.dirname(__file__), "..", "..", ".github", "workflows", "lidar-aerial-check.yml")
        with open(path, encoding="utf-8") as f:
            text = f.read()
        for key in ("switzerland", "switzerland-aerial"):
            self.assertIn(f'- "{raw.source_or_die(key).label}"', text)


if __name__ == "__main__":
    unittest.main()
