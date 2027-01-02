import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from unittest import mock

from load import FIXTURES, needs, worker

outline = worker("mountain/outline.py")


@needs("shapely")
class Outline(unittest.TestCase):
    def square(self, w, s, e, n):
        return {"type": "Polygon", "coordinates": [[[w, s], [e, s], [e, n], [w, n], [w, s]]]}

    def test_two_parks_become_one_edge_inside_the_box(self):
        parks = [
            self.square(19.8, 49.0, 20.1, 49.25),
            self.square(20.1, 49.1, 20.4, 49.3),
            self.square(20.2, 49.299, 20.201, 49.3),
        ]
        got = outline.outline(parks, [19.9, 49.09, 20.32, 49.32], [1, 2, 3])
        geom = got["features"][0]["geometry"]
        self.assertEqual(geom["type"], "Polygon", "joined, the islet dropped")
        lons = [x for x, _ in geom["coordinates"][0]]
        self.assertEqual((min(lons), max(lons)), (19.9, 20.32))
        self.assertEqual(got["features"][0]["properties"]["osm_relations"], [1, 2, 3])

    def test_nothing_in_the_box_stops(self):
        with self.assertRaises(SystemExit):
            outline.outline([self.square(10, 10, 11, 11)], [19.9, 49.09, 20.32, 49.32], [1])

    def test_a_range_ends_where_its_model_does(self):
        slovakia = self.square(19.0, 48.0, 20.2, 49.25)
        got = outline.outline([], [19.9, 49.09, 20.32, 49.32], [], coverage=slovakia)
        lons = [x for x, _ in got["features"][0]["geometry"]["coordinates"][0]]
        lats = [y for _, y in got["features"][0]["geometry"]["coordinates"][0]]
        self.assertEqual((max(lons), max(lats)), (20.2, 49.25))
        self.assertEqual(got["features"][0]["properties"]["model"], "dmr5")

    def test_a_box_wholly_in_its_model_is_kept(self):
        slovakia = self.square(19.0, 48.0, 21.0, 50.0)
        self.assertIsNone(outline.outline([], [19.9, 49.09, 20.32, 49.32], [], coverage=slovakia))

    def eaws(self, *regions):
        return {"features": [{"properties": {"id": i}, "geometry": g} for i, g in regions]}

    def test_microregions_come_in_the_order_named_one_file_a_country(self):
        # 665 a range takes the shapes of its avalanche micro-regions
        east, west = self.square(20.1, 49.1, 20.3, 49.3), self.square(19.9, 49.1, 20.1, 49.3)
        asked = []

        def load(url):
            asked.append(url)
            return self.eaws(("SK-01", east), ("SK-02", west), ("SK-03", self.square(0, 0, 1, 1)))

        self.assertEqual(outline.microregions(["SK-02", "SK-01"], load), [west, east])
        self.assertEqual(asked, [outline.MICROREGIONS.format(country="SK")])

    def test_microregions_of_two_countries_are_two_files(self):
        # 665 a range across a border reads each country's file
        asked = []

        def load(url):
            asked.append(url)
            return self.eaws(("PL-12", self.square(0, 0, 1, 1)), ("SK-01", self.square(1, 0, 2, 1)))

        self.assertEqual(len(outline.microregions(["SK-01", "PL-12"], load)), 2)
        self.assertEqual(asked, [outline.MICROREGIONS.format(country=c) for c in ("PL", "SK")])

    def test_a_microregion_eaws_lacks_stops(self):
        # 665 a renamed or dropped micro-region is an error, not a quietly smaller range
        cases = [
            ("unknown id", self.eaws(("SK-01", self.square(0, 0, 1, 1)))),
            ("no geometry", self.eaws(("SK-09", None))),
            ("empty file", {}),
        ]
        for name, doc in cases:
            with self.subTest(name), self.assertRaises(SystemExit):
                outline.microregions(["SK-09"], lambda _url, doc=doc: doc)

    def test_a_microregion_past_its_box_is_named(self):
        # 665 lúčanská malá fatra lay mostly outside malá fatra's box
        bbox = [19.0, 49.0, 20.0, 50.0]
        cases = [
            ("inside", self.square(19.2, 49.2, 19.8, 49.8), []),
            ("on the edge", self.square(19.0, 49.0, 20.0, 50.0), []),
            ("a hair past", self.square(19.2, 49.2, 20.001, 49.8), []),
            ("half past", self.square(19.5, 49.2, 20.5, 49.8), ["X-1"]),
            ("wholly outside", self.square(21.0, 49.0, 22.0, 50.0), ["X-1"]),
        ]
        for name, region, want in cases:
            with self.subTest(name):
                self.assertEqual(outline.spilled([region], ["X-1"], bbox), want)

    @needs("shapely")
    def test_an_osm_area_gives_up_another_ranges_microregion(self):
        # 850 slovenský raj's osm range reached into nízke tatry's micro-region
        area, taken = self.square(20.0, 49.1, 20.2, 49.2), self.square(20.0, 49.1, 20.1, 49.2)
        mountains = {"a": {"area": "a", "outline": [1]}, "b": {"area": "b", "eaws": "SK-01"}}
        areas = {"a": {"bbox": [19.9, 49.0, 20.3, 49.3]}}
        with (
            mock.patch.object(outline, "read", return_value=self.eaws(("SK-01", taken))),
            mock.patch.object(outline, "fetch", return_value=area),
        ):
            got = outline.shaped("a", mountains, areas, None)
        xs = [x for x, _ in got["features"][0]["geometry"]["coordinates"][0]]
        self.assertEqual((min(xs), max(xs)), (20.1, 20.2))

    def test_the_eaws_id_is_written_as_such(self):
        # 665 the file names its micro-region, not OSM relations; 679 as one `eaws` id
        got = outline.outline([self.square(19.95, 49.1, 20.3, 49.3)], [19.9, 49.09, 20.32, 49.32], [], eaws="SK-01")
        props = got["features"][0]["properties"]
        self.assertEqual(props["eaws"], "SK-01")
        self.assertNotIn("osm_relations", props)
        self.assertNotIn("microregions", props)

    def test_a_range_is_shaped_from_its_settings(self):
        # 665 micro-regions win over `outline`; 679 read from the vendored file
        mountains = {"a": {"area": "a", "eaws": "SK-01", "outline": [1]}}
        areas = {"a": {"bbox": [19.9, 49.09, 20.32, 49.32]}}
        doc = self.eaws(("SK-01", self.square(19.95, 49.1, 20.3, 49.3)))
        with (
            mock.patch.object(outline, "read", return_value=doc),
            mock.patch.object(outline, "fetch", side_effect=AssertionError("no OSM")),
        ):
            got = outline.shaped("a", mountains, areas, None)
        lons = [x for x, _ in got["features"][0]["geometry"]["coordinates"][0]]
        self.assertEqual((min(lons), max(lons)), (19.95, 20.3))

    @needs("shapely")
    def test_neighbours_keep_their_shared_border(self):
        # 665 simplified one by one, the halves of the high tatras overlapped by 1700 m²
        from shapely.geometry import shape  # noqa: PLC0415

        with open(os.path.join(FIXTURES, "mountain", "eaws-sk-01-02.geojson"), encoding="utf-8") as f:
            doc = json.load(f)
        halves = [
            shape(outline.outline([g], [19.9, 49.09, 20.33, 49.32], [], eaws=i)["features"][0]["geometry"])
            for i, g in zip(["SK-01", "SK-02"], outline.microregions(["SK-01", "SK-02"], lambda _url: doc))
        ]
        self.assertLess(halves[0].intersection(halves[1]).area, 1e-9)

    def test_the_vendored_regions_are_read_without_the_network(self):
        # 679 the outlines come from config/eaws, so a build needs no EAWS server
        with mock.patch.object(outline, "get", side_effect=AssertionError("no network")):
            found = outline.microregions(["SK-03", "SK-01"])
        self.assertEqual([g["type"] for g in found], ["MultiPolygon", "MultiPolygon"])

    def test_an_eaws_country_not_vendored_stops(self):
        # 679 a range in a country whose file is not vendored is an error, never an empty edge
        with self.assertRaises(SystemExit) as stop:
            outline.microregions(["XX-01"])
        self.assertIn("isn't vendored", str(stop.exception))

    def test_a_vendored_file_the_micro_region_lacks_stops(self):
        # 679 SK-99 does not exist in EAWS's file
        with self.assertRaises(SystemExit):
            outline.microregions(["SK-01", "SK-99"])

    def test_a_range_is_cut_to_its_own_model(self):
        # 734 karwendel ends where BEV does, the tatras where DMR 5.0 does
        settings = {
            "defaults": {"shading_source": "dmr5"},
            "maps": {
                "mountains": {
                    "settings": {"shading_source": "sonny"},
                    "ranges": {
                        "own": {"settings": {"shading_source": "bev"}},
                        "category": {"settings": {}},
                        "bare": {},
                    },
                }
            },
        }
        cases = [("its own", "own", settings, "bev"), ("its category's", "category", settings, "sonny")]
        bare = {"defaults": {"shading_source": "dmr35"}, "maps": {"mountains": {"ranges": {"bare": {}}}}}
        cases += [("the defaults'", "bare", bare, "dmr35"), ("none anywhere", "bare", {}, outline.MODEL)]
        for name, key, given, want in cases:
            with self.subTest(name):
                self.assertEqual(outline.model_of(key, given), want)
        self.assertEqual((outline.model_of("karwendel-west"), outline.model_of("pieniny")), ("bev", "dmr5"))

    def test_each_model_is_fetched_once_and_none_without_coverage(self):
        # 734 two ranges of one model fetch its border once; a model naming none has none
        settings = {"sources": {"dem": {"bev": {"coverage_osm": 16239}, "sonny": {}}}}
        cache = {}
        with mock.patch.object(outline, "fetch", return_value={"type": "Polygon"}) as fetch:
            for model in ("bev", "bev", "sonny", "unknown"):
                outline.coverage_of(model, cache, settings)
        fetch.assert_called_once_with(16239)
        self.assertEqual(cache, {"bev": {"type": "Polygon"}, "sonny": None, "unknown": None})

    def test_main_cuts_each_range_to_its_model(self):
        # 734 a run over both countries writes each edge with the model it was cut to
        written = {}
        with (
            mock.patch.object(outline, "coverage_of", side_effect=lambda model, cache: model),
            mock.patch.object(outline, "shaped", side_effect=lambda key, m, a, cov, model: (cov, model)),
            mock.patch.object(outline, "write", side_effect=lambda key, data, model: written.update({key: data})),
            mock.patch("sys.argv", ["outline.py", "--mountain=karwendel-ost"]),
        ):
            outline.main()
        self.assertEqual(written, {"karwendel-ost": ("bev", "bev")})

    def test_a_box_kept_names_its_model(self):
        # 734 the line says which model holds the box
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(outline, "OUTLINES", tmp):
            with redirect_stdout(io.StringIO()) as out:
                outline.write("r", None, "bev")
        self.assertIn("r: its box, wholly inside bev", out.getvalue())

    def test_old_ranges_lose_their_outlines(self):
        # 665 belianske tatry, pieniny and the whole ranges are no longer built
        with tempfile.TemporaryDirectory() as tmp:
            for name in ("kept.geojson", "gone.geojson", "notes.txt"):
                open(os.path.join(tmp, name), "w").close()
            with mock.patch.object(outline, "OUTLINES", tmp), redirect_stdout(io.StringIO()) as out:
                outline.retire({"kept": {}})
            self.assertEqual(sorted(os.listdir(tmp)), ["kept.geojson", "notes.txt"])
            self.assertIn("gone: no longer a range", out.getvalue())
            with mock.patch.object(outline, "OUTLINES", os.path.join(tmp, "none")):
                outline.retire({})


class Microregions(unittest.TestCase):
    """The committed outlines against the settings that made them."""

    def setUp(self):
        self.ranges = outline.registry("mountains")
        self.areas = outline.registry("areas")

    def outline(self, key):
        with open(outline.path_for(key), encoding="utf-8") as f:
            return json.load(f)["features"][0]

    def test_every_range_is_one_microregion_with_its_outline(self):
        # 665 one package a micro-region: the user downloads high, west tatras… apart
        # 679 ten ranges under dashed ids, the eight micro-regions with their EAWS id
        ids = {k: v.get("eaws") for k, v in self.ranges.items()}
        self.assertEqual(
            ids,
            {
                "vysoke-tatry-vychod": "SK-01",
                "vysoke-tatry-zapad": "SK-02",
                "zapadne-tatry": "SK-03",
                "nizke-tatry-vychod": "SK-04",
                "nizke-tatry-zapad": "SK-05",
                "velka-fatra": "SK-06",
                "krivanska-mala-fatra": "SK-07",
                "lucanska-mala-fatra": "SK-08",
                "slovensky-raj": None,
                "pieniny": None,
                # 734 tirol's two halves of the karwendel
                "karwendel-west": "AT-07-04-01",
                "karwendel-ost": "AT-07-04-02",
                # 781 one swiss, one south tyrolean
                "kandersteg": "CH-1231",
                "grodner-dolomiten": "IT-32-BZ-18-02",
                # 800 a sample inside sk-01, no region of its own
                "lomnicky-stit-demo": None,
            },
        )
        for key, named in ids.items():
            with self.subTest(key):
                self.assertEqual(self.ranges[key]["area"], key.replace("-", "_"), "a cut-out of its own")
                if named:
                    self.assertEqual(self.outline(key)["properties"]["eaws"], named)
                    self.assertNotIn("microregions", self.ranges[key])

    def test_a_range_key_is_dashed_and_used_once(self):
        # 679 an underscored key could meet a region's, which is the ABVy shared record
        regions = outline.registry("regions")
        for key in self.ranges:
            with self.subTest(key):
                self.assertRegex(key, r"^[a-z0-9]+(-[a-z0-9]+)*$")
                self.assertNotIn(key, regions)
        self.assertEqual(len(self.ranges), len(set(self.ranges)))

    def test_belianske_tatry_is_no_range(self):
        # 679 it lies inside SK-01, so vysoke-tatry-vychod holds it
        self.assertNotIn("belianske-tatry", self.ranges)
        self.assertNotIn("belianske_tatry", self.ranges)
        self.assertFalse(os.path.exists(outline.path_for("belianske_tatry")))

    @needs("shapely")
    def test_the_outlines_are_the_vendored_regions(self):
        # 679 each EAWS range's edge is its vendored micro-region, cut to its box and the model
        # 734 on a national border it loses slivers, up to ~400 m where EAWS and OSM draw it apart
        from shapely.geometry import shape  # noqa: PLC0415

        shapes = {
            f["properties"]["id"]: shape(f["geometry"])
            for country in ("SK", "AT", "CH", "IT")  # 781
            for f in outline.read(outline.MICROREGIONS.format(country=country))["features"]
        }
        for key, entry in self.ranges.items():
            if not entry.get("eaws"):
                continue
            with self.subTest(key):
                edge, eaws = shape(self.outline(key)["geometry"]), shapes[entry["eaws"]]
                lost = eaws.difference(edge)
                self.assertLess(edge.difference(eaws).area, 1e-6, "nothing outside the micro-region")
                self.assertLess(lost.area, 2e-3 * eaws.area, "all but the model's coverage")
                # 781 a model without `coverage_osm` cuts nothing off
                along = lost.is_empty or edge.boundary.buffer(0.005).contains(lost)
                self.assertTrue(along, "lost only along its edge")

    def test_the_names_are_the_eaws_names(self):
        # 679 a range is named as the EAWS names its micro-region (its dash typeset as ours)
        # 734 in its country's names file, tirol's in german
        for key, entry in self.ranges.items():
            if entry.get("eaws"):
                country = entry["eaws"].split("-")[0].lower()
                with open(os.path.join(outline.EAWS, f"{country}-names.json"), encoding="utf-8") as f:
                    names = json.load(f)
                with self.subTest(key):
                    self.assertEqual(self.areas[entry["area"]]["name"], names[entry["eaws"]].replace(" - ", " – "))

    def test_the_licence_is_recorded_and_credited(self):
        # 679 the EAWS regions are CC0 1.0 (gitlab.com/eaws/eaws-regions LICENSE), vendored with their source
        with open(os.path.join(outline.EAWS, "source.json"), encoding="utf-8") as f:
            source = json.load(f)
        self.assertEqual(source["license"], "CC0 1.0")
        self.assertEqual(source["license_url"], "https://creativecommons.org/publicdomain/zero/1.0/")
        import hashlib  # noqa: PLC0415

        # 734 tirol's file beside slovakia's, each with its digest
        for name in ("SK_micro-regions.geojson.json", "AT_micro-regions.geojson.json"):
            with open(os.path.join(outline.EAWS, name), "rb") as f:
                self.assertEqual(hashlib.sha256(f.read()).hexdigest(), source["sha256"][name], name)
        self.assertTrue(source["AT"]["source"].endswith("/AT-07_micro-regions.geojson.json"))
        credit = worker("lib/map_settings.py").credits()["eaws"]
        self.assertEqual((credit["license"], credit["license_url"]), (source["license"], source["license_url"]))
        self.assertIn(source["fetched"], credit["work"])

    def test_no_outline_runs_along_its_box(self):
        # 850 the bug: a range without a micro-region had rectangle borders
        for key, entry in self.ranges.items():
            if key.endswith("-demo"):
                continue
            w, s, e, n = self.areas[entry["area"]]["bbox"]
            geom = self.outline(key)["geometry"]
            polys = [geom["coordinates"]] if geom["type"] == "Polygon" else geom["coordinates"]
            with self.subTest(key):
                for ring in (r for poly in polys for r in poly):
                    for (x1, y1), (x2, y2) in zip(ring, ring[1:]):
                        flat = any(abs(x1 - v) < 2e-6 and abs(x2 - v) < 2e-6 for v in (w, e))
                        flat = flat or any(abs(y1 - v) < 2e-6 and abs(y2 - v) < 2e-6 for v in (s, n))
                        self.assertFalse(flat, f"an edge on its box at {x1},{y1}")

    def test_every_outline_lies_in_its_box(self):
        # 665 the boxes grew to hold the micro-regions, so the download covers what is drawn
        for key in self.ranges:
            if not os.path.exists(outline.path_for(key)):
                continue
            w, s, e, n = self.areas[self.ranges[key]["area"]]["bbox"]
            feature = self.outline(key)
            geom = feature["geometry"]
            polys = [geom["coordinates"]] if geom["type"] == "Polygon" else geom["coordinates"]
            with self.subTest(key):
                self.assertEqual(feature["properties"]["bbox"], [w, s, e, n], "made from today's box")
                for x, y in (p for poly in polys for p in poly[0]):
                    self.assertTrue(w <= x <= e and s <= y <= n, (key, x, y))

    @needs("shapely")
    def test_no_two_ranges_overlap(self):
        # 665 the app draws each range in its outline, so an overlap is drawn twice
        from shapely.geometry import shape  # noqa: PLC0415

        shapes = {k: shape(self.outline(k)["geometry"]) for k in self.ranges if os.path.exists(outline.path_for(k))}
        keys = sorted(shapes)
        for i, a in enumerate(keys):
            for b in keys[i + 1 :]:
                with self.subTest(f"{a} {b}"):
                    self.assertLess(shapes[a].intersection(shapes[b]).area, 1e-9)


if __name__ == "__main__":
    unittest.main()
