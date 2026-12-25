"""757 Every provider's avalanche region outlines, one file a continent, and their index."""

import hashlib
import io
import json
import math
import os
import shutil
import sys
import tarfile
import tempfile
import unittest
from contextlib import redirect_stdout
from unittest import mock

from load import FIXTURES, needs, worker

regions = worker("avalanche/regions.py")
continents = worker("avalanche/continents.py")

EAWS = os.path.join(FIXTURES, "avalanche", "eaws")
TODAY = "2026-12-22"
NOW = "2026-12-22T07:00:00Z"
SOURCES = [
    {"provider": "SMA", "website": "https://meteo.ad", "countries": ["AD"]},
    {"provider": "AINEVA", "website": "https://aineva.it", "licence": "CC BY 4.0", "countries": ["IT", "SI"]},
    {"provider": "NAC", "website": "https://avalanche.org", "countries": ["US"]},
]


def archive(files):
    """757 GitLab's answer: a tar.gz of the folder under one top directory."""
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w:gz") as tar:
        for name, data in files.items():
            info = tarfile.TarInfo(f"eaws-regions-master-public-micro-regions/public/micro-regions/{name}")
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    return out.getvalue()


def fixtures():
    """757 the EAWS files of 2026-12-22, trimmed to a few features and points."""
    files = {}
    for name in sorted(os.listdir(EAWS)):
        with open(os.path.join(EAWS, name), "rb") as f:
            files[name] = f.read()
    return files


def quiet(fn, *args, **kwargs):
    with redirect_stdout(io.StringIO()) as out:
        result = fn(*args, **kwargs)
    return result, out.getvalue()


def square(x, y=46.0, size=0.5):
    ring = [[x, y], [x + size, y], [x + size, y + size], [x, y + size], [x, y]]
    return {"type": "MultiPolygon", "coordinates": [[ring]]}


def feature(rid, end=None, start="2000-01-01", geometry=None):
    props = {"id": rid, "start_date": start, "end_date": end}
    return {"type": "Feature", "properties": props, "geometry": geometry or square(10)}


class Archive(unittest.TestCase):
    def test_reads_every_outline_file(self):
        # 757 one request holds the whole folder; other files in it are left alone
        files = {**fixtures(), "package.json": b"{}"}
        ids = [f["properties"]["id"] for f in regions.eaws_features(archive(files))]
        self.assertEqual(ids, ["AD-01", "IT-25-BS-02", "IT-25-BS-02", "IT-25-BS-02", "SI4", "SI-4"])

    def test_bad_answers_are_refused(self):
        # 757 a rate limit page, a cut download or an empty folder writes nothing
        whole = archive(fixtures())
        cases = {
            "rate limit": b"Rate limit exceeded",
            "empty": b"",
            "cut": whole[: len(whole) // 2],
            "no outlines": archive({"package.json": b"{}"}),
            "no features": archive({"AD_micro-regions.geojson.json": b"{}"}),
        }
        for name, data in cases.items():
            with self.subTest(name), self.assertRaises(regions.RegionsError):
                regions.eaws_features(data)


class Rated(unittest.TestCase):
    # 801 regions rated on 2026-12-25 that no outline held
    RATED = ("CZ-07", "IS-EY", "IT-42", "IT-45", "IT-52", "IT-65", "IT-77", "SE-24") + tuple(
        f"US-CAIC-{zone}" for zone in (2628, 2702, 2738, 2742, 2750)
    )

    def test_italian_regions_are_read_from_eaws_outlines(self):
        # 801 meteomont's five regions had no outline, so the app could not place its bulletin
        def outline(rid):
            drawn = {"type": "Feature", "properties": {"id": rid, "aws": []}, "geometry": square(10)}
            return json.dumps({"type": "FeatureCollection", "features": [drawn]}).encode()

        out = io.BytesIO()
        with tarfile.open(fileobj=out, mode="w:gz") as tar:
            names = [f"outline/{rid}_outline" for rid in ("IT-42", "IT-77", "IT-21", "CZ")]
            for name in names:
                data = outline(name.split("/")[1].removesuffix("_outline"))
                info = tarfile.TarInfo(f"eaws-regions-master-public/public/{name}.geojson.json")
                info.size = len(data)
                tar.addfile(info, io.BytesIO(data))
        found = [f["properties"]["id"] for f in regions.eaws_features(out.getvalue())]
        self.assertEqual(found, ["IT-42", "IT-77"])

    def test_polish_tatra_is_read_from_its_eaws_outline(self):
        # 804 rated as one region that eaws had split, so its bulletin could not be placed
        for rid, read in (("PL-12", True), ("PL", False), ("PL-12-01", False)):
            with self.subTest(rid):
                name = f"/public/outline/{rid}_outline.geojson.json"
                self.assertEqual(bool(regions.EAWS_MEMBER.search(name)), read)

    def test_swedish_area_is_read_from_its_service(self):
        # 801 area 24 is rated and eaws has not drawn it
        ring = [[13.9, 63.9], [14.1, 63.9], [14.1, 64.0], [13.9, 63.9]]
        features = [
            {"properties": {"area_id": area}, "geometry": {"type": "Polygon", "coordinates": [ring]}}
            for area in (1, 24)
        ]
        found = regions.naturvardsverket(json.dumps({"features": features}).encode())
        self.assertEqual(list(found), ["SE-24"])
        for bad in (b"[]", b"{}", json.dumps({"features": features[:1] + [None]}).encode()):
            with self.subTest(bad[:20]), self.assertRaises(regions.RegionsError):
                regions.naturvardsverket(bad)

    def test_every_rated_region_has_a_source_or_a_reason(self):
        # 804 the last run's regions with no outline then: each is read now, or says why not
        with open(os.path.join(FIXTURES, "avalanche", "rated-regions.json"), encoding="utf-8") as f:
            run = json.load(f)
        self.assertLessEqual(set(run["unoutlined"]), set(run["rated"]))
        for rid in run["unoutlined"] + list(self.RATED):
            with self.subTest(rid):
                sourced = regions.EAWS_MEMBER.search(f"/public/outline/{rid}_outline.geojson.json")
                swedish = rid.startswith("SE-") and int(rid[3:]) in regions.SE_AREAS
                daily = rid.startswith(regions.ZONES)
                self.assertNotEqual(bool(sourced or swedish or daily), rid in regions.MISSING)


class Zones(unittest.TestCase):
    def test_colorado_takes_todays_zones_and_drops_old_ones(self):
        # 802 a zone drawn with today's forecast had no outline until the next monday
        held = [
            feature("US-CAIC-1", end="2026-12-01"),
            feature("US-CAIC-2", end="2026-12-24"),
            feature("US-CAIC-3"),
            feature("US-NWAC-9"),
        ]
        drawn = {"US-CAIC-4": square(20), "US-NWAC-7": square(30)}
        found = regions.zoned(held, drawn, "2026-12-25")
        said = [(f["properties"]["id"], f["properties"]["end_date"]) for f in found]
        self.assertEqual(
            said,
            [("US-CAIC-2", "2026-12-24"), ("US-CAIC-3", "2026-12-25"), ("US-CAIC-4", None), ("US-NWAC-9", None)],
        )
        self.assertEqual(found[2]["properties"]["start_date"], "2000-01-01")


class Merging(unittest.TestCase):
    def test_own_outline_beats_eaws(self):
        # 757 the service's drawing replaces every EAWS feature of that id, with a warning
        eaws = [feature("GE-MM-01", end="2026-01-01"), feature("GE-MM-01"), feature("AD-01")]
        own = [feature("GE-MM-01", geometry=square(44))]
        found, out = quiet(regions.combined, eaws, own)
        self.assertEqual(found, own + eaws[2:])
        self.assertEqual(out.count("::warning::"), 1)

    def test_own_features_include_hand_drawn_files(self):
        # 757 a file drawn by hand lies beside the services' and needs no code
        folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, folder)
        for file in ("US", "JP"):
            with open(regions.path_of(folder, file), "w", encoding="utf-8") as f:
                f.write(regions.dumps([feature(f"{file}-A")]))
        self.assertEqual([f["properties"]["id"] for f in regions.own_features(folder)], ["JP-A", "US-A"])

    def test_year_old_features_go(self):
        # 757 the app gets no bulletin that old; a year to the day is kept
        kept = [feature("A", None), feature("B", "2025-12-22"), feature("C", "2027-01-01")]
        self.assertEqual(regions.recent(kept + [feature("D", "2025-12-21")], TODAY), kept)
        self.assertEqual(regions.year_before("2028-02-29"), "2027-02-28")

    def test_current_ids(self):
        # 757 a region ending today is no longer current
        features = [feature("A"), feature("B", TODAY), feature("C", "2026-12-23")]
        self.assertEqual(regions.current_ids(features, TODAY), {"A", "C"})

    def test_providers_by_continent(self):
        # 757 only continents with a bulletin service, each provider once
        found = regions.served(SOURCES + [SOURCES[0]])
        self.assertEqual(list(found), ["europe", "north-america"])
        self.assertEqual(found["europe"]["countries"], ["AD", "IT", "SI"])
        self.assertEqual([p["name"] for p in found["europe"]["providers"]], ["AINEVA", "SMA"])
        self.assertEqual(found["europe"]["providers"][0]["licence"], "CC BY 4.0")

    def test_a_source_awaiting_permission_is_not_offered(self):
        # 757 a source switched off: neither its country, itself nor its continent
        jan = {"provider": "JAN", "countries": ["JP"], "awaits": "a permission"}
        self.assertEqual(regions.served(SOURCES + [jan]), regions.served(SOURCES))
        ge = {"provider": "Avalanche Georgia", "countries": ["GE"]}
        asia = regions.served([ge, jan])["asia"]
        self.assertEqual((asia["countries"], [p["name"] for p in asia["providers"]]), (["GE"], ["Avalanche Georgia"]))
        self.assertEqual(regions.served([jan]), {})

    def test_unknown_country_of_a_source(self):
        # 757 never a silent drop
        with self.assertRaises(regions.UnknownCountry):
            regions.served([{"provider": "x", "countries": ["ZZ"]}])


@needs("shapely")
class Thinning(unittest.TestCase):
    def test_close_points_go_and_five_decimals_stay(self):
        # 757, 786 about 20 m: a point a metre off the line is dropped, five decimals kept
        ring = [[10, 46], [10.5, 46.00001], [11, 46], [11, 47.123456789], [10, 47], [10, 46]]
        out = regions.thinned({"type": "Polygon", "coordinates": [ring]})
        points = out["coordinates"][0][0]
        self.assertEqual(out["type"], "MultiPolygon")
        self.assertFalse(any(abs(x - 10.5) < 0.01 for x, _ in points))
        self.assertTrue(all(p == [round(p[0], 5), round(p[1], 5)] for p in points))

    def test_holes_stay_and_specks_go(self):
        # 757 topology kept: a hole stays a hole; one smaller than the rounding is dropped
        outer = square(10, size=1)["coordinates"][0][0]
        hole = square(10.2, 46.2, 0.2)["coordinates"][0][0]
        speck = square(10.6, 46.6, 0.000001)["coordinates"][0][0]
        out = regions.thinned({"type": "Polygon", "coordinates": [outer, hole, speck]})
        self.assertEqual(len(out["coordinates"][0]), 2)

    def test_nothing_to_draw(self):
        # 757 no polygon, or one smaller than the rounding
        for bad in (None, {"type": "Point", "coordinates": [1, 2]}, square(10, size=0.000001)):
            with self.subTest(str(bad)):
                self.assertIsNone(regions.thinned(bad))

    def test_a_feature_keeps_eaws_properties_only(self):
        # 757 `id_alt` is left out; a missing date is null, as maps-core reads it
        raw = {"type": "Feature", "properties": {"id": "AD-01", "id_alt": "x"}, "geometry": square(1)}
        self.assertEqual(regions.published(raw)["properties"], {"id": "AD-01", "start_date": None, "end_date": None})
        found, out = quiet(regions.published, {"properties": {}, "geometry": square(1)})
        self.assertIsNone(found)
        self.assertIn("::warning::", out)


def metres(a, b):
    """Metres between two points, by the same flat frame at their latitude."""
    lat = math.radians((a[1] + b[1]) / 2)
    return math.hypot((a[0] - b[0]) * 111_320 * math.cos(lat), (a[1] - b[1]) * 111_320)


def shape_of(geometry):
    from shapely.geometry import shape

    return shape(geometry)


@needs("shapely")
class Widening(unittest.TestCase):
    def wide(self, geometry):
        from shapely.geometry import shape

        return shape(regions.thinned(geometry))

    def test_reaches_200_m_past_the_border_at_any_latitude(self):
        # 786 east, west, north and south alike, in Spain as in Svalbard: in at 180 m, out at 220 m
        from shapely.geometry import Point

        for lat in (-45, 0, 37, 46, 60, 78):
            with self.subTest(lat):
                g = self.wide(square(10, lat, 0.1))
                step = 1 / (111_320 * math.cos(math.radians(lat)))
                self.assertTrue(g.contains(Point(10 - 180 * step, lat + 0.05)))
                self.assertFalse(g.contains(Point(10 - 220 * step, lat + 0.05)))
                self.assertTrue(g.contains(Point(10.1 + 180 * step, lat + 0.05)))
                self.assertTrue(g.contains(Point(10.05, lat - 180 / 111_320)))
                self.assertFalse(g.contains(Point(10.05, lat + 0.1 + 220 / 111_320)))

    def test_neighbours_overlap_by_400_m(self):
        # 786 both sides of a shared border reach over it, so a slope on the ridge is in both
        west, east = self.wide(square(10, 46, 0.1)), self.wide(square(10.1, 46, 0.1))
        both = west.intersection(east)
        x0, _, x1, _ = both.bounds
        self.assertAlmostEqual(metres((x0, 46.05), (x1, 46.05)), 400, delta=25)

    def test_holes_shrink_and_small_ones_close(self):
        # 786 a hole is the border too: 200 m less around it, and one narrower than 400 m is gone
        outer = square(10, 46, 1)["coordinates"][0][0]
        hole = square(10.2, 46.2, 0.2)["coordinates"][0][0]
        narrow = square(10.6, 46.6, 0.003)["coordinates"][0][0]
        out = regions.thinned({"type": "Polygon", "coordinates": [outer, hole, narrow]})
        self.assertEqual(len(out["coordinates"]), 1)
        self.assertEqual(len(out["coordinates"][0]), 2)

    def test_parts_closer_than_400_m_join(self):
        # 786 two parts 300 m apart grow into one; parts far apart stay two
        gap = 300 / (111_320 * math.cos(math.radians(46.05)))
        near = {
            "type": "MultiPolygon",
            "coordinates": [square(10, 46, 0.1)["coordinates"][0], square(10.1 + gap, 46, 0.1)["coordinates"][0]],
        }
        far = {
            "type": "MultiPolygon",
            "coordinates": [square(10, 46, 0.1)["coordinates"][0], square(11, 46, 0.1)["coordinates"][0]],
        }
        self.assertEqual(len(regions.thinned(near)["coordinates"]), 1)
        self.assertEqual(len(regions.thinned(far)["coordinates"]), 2)

    def test_a_speck_is_not_widened_into_a_blob(self):
        # 786 a polygon below the rounding is still nothing, not a 400 m circle
        self.assertIsNone(regions.thinned(square(10, 46, 0.000001)))

    def test_corners_stay_square(self):
        # 786 a right angle stays four corners, about 283 m out on the diagonal, no arc of points
        out = regions.thinned(square(10, 46, 0.1))
        ring = out["coordinates"][0][0]
        self.assertEqual(len(ring), 5)
        corner = min(ring, key=lambda p: p[0] + p[1])
        self.assertAlmostEqual(metres(corner, (10, 46)), 283, delta=10)

    def test_a_sharp_spike_is_cut_short(self):
        # 786 a needle-thin tip reaches no further than twice the margin past it
        from shapely.geometry import Point

        tip = (10.2, 46.01)
        needle = {"type": "Polygon", "coordinates": [[[10, 46], [10, 46.02], [*tip], [10, 46]]]}
        g = shape_of(regions.thinned(needle))
        step = 1 / (111_320 * math.cos(math.radians(46.01)))
        self.assertFalse(g.contains(Point(tip[0] + 410 * step, tip[1])))

    def test_ids_and_dates_untouched(self):
        # 786 only the polygon grows
        raw = {
            "type": "Feature",
            "properties": {"id": "AT-07-01", "start_date": "2024-11-01", "end_date": None},
            "geometry": square(11, 47, 0.1),
        }
        from shapely.geometry import shape

        out = regions.published(raw)
        self.assertEqual(out["properties"], raw["properties"])
        self.assertGreater(shape(out["geometry"]).area, shape(raw["geometry"]).area)


@needs("shapely")
class Publishing(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.folder)

    def publish(self, features, now=NOW):
        (rows, sound), _ = quiet(regions.publish, features, SOURCES, self.folder, TODAY, now)
        return {r["continent"]: r for r in rows}, sound

    def read(self, *path):
        with open(os.path.join(self.folder, *path), "rb") as f:
            return f.read()

    def europe(self, count):
        return [feature(f"AD-{n:02d}", geometry=square(n)) for n in range(count)]

    def test_one_file_a_continent_one_line_a_feature(self):
        # 757 sorted by id and start date, so a redrawn region is a small diff
        features = [feature("US-A"), feature("SI-4", start="2025-08-01"), feature("AD-01")]
        features.append(feature("SI-4", end="2026-02-01", start=None))
        rows, sound = self.publish(features)
        self.assertTrue(sound)
        text = self.read("europe", "regions.geojson.json").decode()
        self.assertEqual(len(text.splitlines()), 5)
        held = [(f["properties"]["id"], f["properties"]["start_date"]) for f in json.loads(text)["features"]]
        self.assertEqual(held, [("AD-01", "2000-01-01"), ("SI-4", None), ("SI-4", "2025-08-01")])
        self.assertEqual((rows["europe"]["regions"], rows["europe"]["added"]), (2, 2))
        self.assertEqual(rows["north-america"]["regions"], 1)

    def test_index_names_each_file(self):
        # 757 the app fetches outlines again only when the sha256 changes
        self.publish([feature("US-A"), feature("AD-01")])
        index = json.loads(self.read("index.json"))
        self.assertEqual((index["version"], index["generatedAt"]), (1, NOW))
        self.assertEqual([c["key"] for c in index["continents"]], ["europe", "north-america"])
        for entry in index["continents"]:
            data = self.read(entry["outlines"]["path"])
            self.assertEqual(entry["outlines"]["sha256"], hashlib.sha256(data).hexdigest())
            self.assertEqual(entry["outlines"]["size"], len(data))
            self.assertEqual(entry["regions"], 1)

    def test_a_second_run_changes_no_byte(self):
        # 757 committed only on a change, so the time alone is not one
        self.publish([feature("AD-01")])
        before = self.read("index.json")
        rows, _ = self.publish([feature("AD-01")], now="2026-12-29T03:17:00Z")
        self.assertEqual(self.read("index.json"), before)
        self.assertEqual((rows["europe"]["added"], rows["europe"]["ended"]), (0, 0))

    def test_a_tenth_may_go(self):
        # 757 exactly 10 % fewer is written
        self.publish(self.europe(10))
        rows, sound = self.publish(self.europe(9))
        self.assertTrue(sound)
        self.assertEqual((rows["europe"]["regions"], rows["europe"]["ended"]), (9, 1))

    def test_more_than_a_tenth_gone_leaves_the_file(self):
        # 757 a source's outage must not take the app's regions; other continents go on
        self.publish(self.europe(10) + [feature("US-A")])
        before = self.read("europe", "regions.geojson.json")
        for name, fewer in {"two gone": self.europe(8), "all gone": []}.items():
            with self.subTest(name):
                rows, sound = self.publish(fewer + [feature("US-A"), feature("US-B")])
                self.assertFalse(sound)
                self.assertEqual(self.read("europe", "regions.geojson.json"), before)
                self.assertEqual(rows["europe"]["regions"], 10)
                self.assertEqual(rows["north-america"]["regions"], 2)
                entry = json.loads(self.read("index.json"))["continents"][0]
                self.assertEqual(entry["outlines"]["sha256"], hashlib.sha256(before).hexdigest())

    def test_unknown_country_writes_nothing(self):
        # 757 the run errors before any file
        with self.assertRaises(regions.UnknownCountry):
            self.publish([feature("AD-01"), feature("ZZ-1")])
        self.assertEqual(os.listdir(self.folder), [])


@needs("shapely")
class Run(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.root)
        self.config = os.path.join(self.root, "config.json")
        with open(self.config, "w", encoding="utf-8") as f:
            json.dump({"sources": SOURCES}, f)

    def run_main(self, answer, *flags):
        asked = []

        def fetch(url):
            asked.append(url)
            if url != regions.EAWS_ARCHIVE:
                raise OSError("down")
            if isinstance(answer, Exception):
                raise answer
            return answer

        args = [f"--config={self.config}", f"--out={self.root}/own", f"--avalanche={self.root}/avalanche"]
        summary = os.path.join(self.root, "summary.md")
        with mock.patch.object(regions, "Fetcher", lambda settings: fetch):
            with mock.patch.dict(os.environ, {"GITHUB_STEP_SUMMARY": summary}):
                status, out = quiet(regions.main, args + [f"--today={TODAY}", *flags])
        return status, out, asked

    def test_weekly_run(self):
        # 757 fixtures of the day through the whole run; SI4, ended over a year ago, is gone
        status, _, _ = self.run_main(archive(fixtures()), "--continents")
        self.assertEqual(status, 0)
        with open(f"{self.root}/avalanche/europe/regions.geojson.json", encoding="utf-8") as f:
            ids = [f["properties"]["id"] for f in json.load(f)["features"]]
        self.assertEqual(ids, ["AD-01", "IT-25-BS-02", "SI-4"])
        with open(f"{self.root}/summary.md", encoding="utf-8") as f:
            self.assertIn("| europe | 3 | 3 | 0 |", f.read())

    def test_archive_down_leaves_the_continents(self):
        # 757 no archive, no file written and the run fails
        for bad in (OSError("reset"), b"Rate limit exceeded"):
            with self.subTest(str(bad)):
                status, out, _ = self.run_main(bad, "--continents")
                self.assertEqual(status, 1)
                self.assertIn("::error::", out)
                self.assertFalse(os.path.exists(f"{self.root}/avalanche"))

    def test_zones_run_writes_north_america(self):
        # 802 the daily run puts today's zone into both files and the index, asking no one
        layer = os.path.join(self.root, "layer.json")
        ring = square(-106, 39)["coordinates"][0]
        drawn = {"id": 2750, "properties": {"center_id": "CAIC"}, "geometry": {"type": "Polygon", "coordinates": ring}}
        with open(layer, "w", encoding="utf-8") as f:
            json.dump({"type": "FeatureCollection", "features": [drawn]}, f)
        status, _, asked = self.run_main(b"", f"--zones={layer}")
        self.assertEqual((status, asked), (0, []))
        for path in (f"{self.root}/own/US_micro-regions.geojson.json", f"{self.root}/avalanche/north-america"):
            path = path if path.endswith(".json") else f"{path}/regions.geojson.json"
            with open(path, encoding="utf-8") as f:
                self.assertEqual([x["properties"]["id"] for x in json.load(f)["features"]], ["US-CAIC-2750"])
        with open(f"{self.root}/avalanche/index.json", encoding="utf-8") as f:
            self.assertEqual([c["key"] for c in json.load(f)["continents"]], ["north-america"])

    def test_without_the_flag_eaws_is_not_asked(self):
        # 757 the daily run keeps updating the services' own files alone
        status, _, asked = self.run_main(archive(fixtures()))
        self.assertEqual(status, 0)
        self.assertNotIn(regions.EAWS_ARCHIVE, asked)


class Committed(unittest.TestCase):
    def test_index_matches_the_files(self):
        # 757 the app trusts the sha256; each region lies in its continent's file
        folder = os.path.join(regions._ROOT, "avalanche")
        with open(os.path.join(folder, "index.json"), encoding="utf-8") as f:
            index = json.load(f)
        self.assertTrue(index["continents"])
        for entry in index["continents"]:
            with self.subTest(entry["key"]):
                with open(os.path.join(folder, entry["outlines"]["path"]), "rb") as f:
                    data = f.read()
                self.assertEqual(entry["outlines"]["sha256"], hashlib.sha256(data).hexdigest())
                for region in json.loads(data)["features"]:
                    self.assertEqual(continents.continent_of(region["properties"]["id"]), entry["key"])


if __name__ == "__main__":
    sys.exit(unittest.main())
