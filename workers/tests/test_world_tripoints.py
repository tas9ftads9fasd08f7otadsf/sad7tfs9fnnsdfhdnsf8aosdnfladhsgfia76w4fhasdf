import io
import json
import os
import tempfile
import unittest
import unittest.mock
from contextlib import redirect_stdout

from load import worker

tripoints = worker("world/tripoints.py")
world = worker("world/sources.py")

# Natural Earth's Czech, German and Austrian tri-point, and OSM's node 11285202188
NE = (13.815725, 48.76643)
OSM = (13.8395522, 48.7716181)


def line(left, right, *points):
    return {
        "type": "Feature",
        "geometry": {"type": "LineString", "coordinates": [list(p) for p in points]},
        "properties": {"ADM0_A3_L": left, "ADM0_A3_R": right, "FEATURECLA": "International boundary (verify)"},
    }


def borders():
    """The three borders meeting on Šumava, as Natural Earth draws them."""
    return [
        line("DEU", "CZE", (13.80, 48.80), NE),
        line("CZE", "AUT", NE, (13.90, 48.75)),
        line("DEU", "AUT", NE, (13.80, 48.70)),
    ]


def overpass(node=11285202188, at=OSM, states=("AUT", "CZE", "DEU")):
    """Overpass's answer: one way per state's border through the node, each with its state."""
    elements = []
    for i, state in enumerate(states):
        elements.append(
            {
                "type": "way",
                "id": i,
                "nodes": [100 + i, node],
                "geometry": [{"lon": at[0] + 0.01 * (i + 1), "lat": at[1]}, {"lon": at[0], "lat": at[1]}],
            }
        )
        elements.append({"type": "relation", "id": 50 + i, "tags": {"ISO3166-1:alpha3": state}})
    # a union of states shares the ways but is no state
    elements.append({"type": "relation", "id": 99, "tags": {"name": "union"}})
    return elements


class TriPoints(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.cache = os.path.join(self.tmp.name, "tripoints.json")

    def quietly(self, fn, *args, **kwargs):
        with redirect_stdout(io.StringIO()) as out:
            return fn(*args, **kwargs), out.getvalue()

    def test_three_states_sharing_a_vertex_make_a_junction(self):
        # 642 ADkB: the vertex of three borders, with each state once
        self.assertEqual(tripoints.junctions(borders()), [(NE, ["AUT", "CZE", "DEU"])])

    def test_junctions_name_iso_codes_not_natural_earths(self):
        # 642 ADkB: Natural Earth's own codes (SDS) would match no OSM state
        found = tripoints.junctions(borders(), {"DEU": "XDE"})
        self.assertEqual(found, [(NE, ["AUT", "CZE", "XDE"])])

    def test_the_node_naming_all_three_states_is_picked(self):
        # 642 ADkB: OSM's node, not one of the ways' other ends
        found = tripoints.meeting(overpass())
        self.assertEqual(
            tripoints.pick(NE, ["AUT", "CZE", "DEU"], found), (11285202188, (OSM[0], OSM[1], {"AUT", "CZE", "DEU"}))
        )

    def test_a_node_of_other_states_is_not_taken(self):
        # 642 ADkB: snapping onto another tri-point would join the wrong borders
        found = tripoints.meeting(overpass(states=("AUT", "CZE", "SVK")))
        self.assertIsNone(tripoints.pick(NE, ["AUT", "CZE", "DEU"], found))

    def test_snapping_moves_every_line_onto_osms_node(self):
        # 642 ADkB: Natural Earth's tri-point is 1.8 km from OSM's, so regions met it nowhere
        features = borders()
        places, _ = self.quietly(tripoints.table, features, self.cache, ask=lambda query: overpass(), pause=0)
        self.assertEqual(tripoints.snap(features, places), 3)
        ends = [f["geometry"]["coordinates"][i] for f, i in zip(features, (-1, 0, 0))]
        self.assertEqual(ends, [list(OSM)] * 3)

    def test_the_cache_spares_overpass(self):
        # 642 ADkB: a rebuild asks Overpass only for points it hasn't placed
        self.quietly(tripoints.table, borders(), self.cache, ask=lambda query: overpass(), pause=0)

        def unasked(query):
            raise AssertionError("asked Overpass again")

        places, _ = self.quietly(tripoints.table, borders(), self.cache, ask=unasked, pause=0)
        self.assertEqual(places, {NE: OSM})

    def test_overpass_down_keeps_natural_earths_place(self):
        # 642 ADkB: a world map with borders a little off beats no world map
        places, out = self.quietly(tripoints.table, borders(), self.cache, ask=lambda query: None, pause=0)
        self.assertEqual(places, {})
        features = borders()
        self.assertEqual(tripoints.snap(features, places), 0)
        self.assertEqual(features[0]["geometry"]["coordinates"][-1], list(NE))

    def test_overpass_down_for_good_stops_asking(self):
        # 642, 649 ADkB: GIVE_UP silent points in a row and the build goes on without it
        many = []
        for i in range(tripoints.GIVE_UP + 2):
            many += [
                line("AAA", "BBB", (i, 0), (i, 1)),
                line("BBB", "CCC", (i, 0), (i, -1)),
                line("CCC", "AAA", (i, 0), (i + 0.5, 0)),
            ]
        asked = []

        def down(query):
            asked.append(query)
            return None

        _, out = self.quietly(tripoints.table, many, self.cache, ask=down, pause=0)
        self.assertLessEqual(len(asked), tripoints.GIVE_UP)
        self.assertIn("::warning::", out)

    def test_a_busy_overpass_is_waited_out(self):
        # 649 ADkB: run 47657787167 gave up after three 502s and placed 30 of 177
        answers = iter([None] * (tripoints.GIVE_UP - 1) + [overpass()])
        many = []
        for i in range(tripoints.GIVE_UP):
            many += [
                line("AAA", "BBB", (i, 0), (i, 1)),
                line("BBB", "CCC", (i, 0), (i, -1)),
                line("CCC", "AAA", (i, 0), (i + 0.5, 0)),
            ]
        many += borders()
        asked = []

        def busy(query):
            asked.append(query)
            return next(answers, overpass())

        places, _ = self.quietly(tripoints.table, many, self.cache, ask=busy, pause=0)
        self.assertEqual(places.get(NE), OSM)

    def test_the_lookup_stops_at_its_budget(self):
        # 649 ADkB: a dead Overpass must not hold the world build for hours
        ticks = iter(range(0, 10_000, 100))
        asked = []

        def slow(query):
            asked.append(query)
            return overpass()

        many = []
        for i in range(5):
            many += [
                line("AAA", "BBB", (i, 0), (i, 1)),
                line("BBB", "CCC", (i, 0), (i, -1)),
                line("CCC", "AAA", (i, 0), (i + 0.5, 0)),
            ]
        _, out = self.quietly(
            tripoints.table, many, self.cache, ask=slow, pause=0, budget=250, clock=lambda: next(ticks)
        )
        self.assertLess(len(asked), 5 * len(tripoints.RADII))
        self.assertIn("took its", out)

    def test_a_mirror_answers_when_overpass_api_de_does_not(self):
        # 651 ADkB: run 47662948999 met 502s at overpass-api.de and placed 36 of 156
        asked = []

        def urlopen(request, timeout):
            asked.append(request.full_url)
            if "first" in request.full_url:
                raise OSError("HTTP Error 502: Bad Gateway")
            return io.BytesIO(json.dumps({"elements": overpass()}).encode())

        mirrors = ("https://first.test/api", "https://second.test/api")
        with unittest.mock.patch.object(tripoints, "_mirror", [0]), redirect_stdout(io.StringIO()):
            with unittest.mock.patch("sys.stderr", io.StringIO()):
                first = tripoints.fetch("q", mirrors, urlopen, sleep=lambda s: self.fail("waited"))
                again = tripoints.fetch("q", mirrors, urlopen, sleep=lambda s: self.fail("waited"))
        self.assertEqual(first, overpass())
        self.assertEqual(again, overpass())
        # the mirror that answered is asked first the next time
        self.assertEqual(asked, [mirrors[0], mirrors[1], mirrors[1]])

    def test_finds_are_kept_before_the_lookup_ends(self):
        # 651 ADkB: a build stopped mid-lookup still hands what it found to the next one
        # points are asked west to east, so this one comes after Šumava
        many = borders() + [
            line("AAA", "BBB", (50, 0), (50, 1)),
            line("BBB", "CCC", (50, 0), (50, -1)),
            line("CCC", "AAA", (50, 0), (50.5, 0)),
        ]
        cut = RuntimeError("the step's time ran out")

        def then_stop(query):
            if "48.7" in query:
                return overpass()
            raise cut

        with self.assertRaises(RuntimeError):
            self.quietly(tripoints.table, many, self.cache, ask=then_stop, pause=0)
        with open(self.cache, encoding="utf-8") as f:
            kept = json.load(f)
        self.assertEqual([tuple(row["osm"]) for row in kept], [OSM])


class BorderSides(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def write(self, name, features):
        path = os.path.join(self.tmp.name, name)
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"type": "FeatureCollection", "features": features}, f)
        return path

    def test_each_border_names_its_two_states_by_the_shapes_codes(self):
        # 642 ADkB: the app hides the lines of a state whose own borders it draws
        src = self.write("lines.geojson", borders() + [line("ESB", "CYP", (33.0, 35.0), (33.1, 35.0))])
        out = os.path.join(self.tmp.name, "boundaries.geojson")
        codes = {"DEU": "DE", "CZE": "CZ", "AUT": "AT", "CYP": "CY"}
        with unittest.mock.patch.dict(world.MINIMUM, {"boundaries": 1}), redirect_stdout(io.StringIO()):
            world.prepare_boundaries(src, out, codes=codes)
        with open(out, encoding="utf-8") as f:
            sides = [f["properties"] for f in json.load(f)["features"]]
        self.assertEqual(
            sides[:3],
            [
                {"kind": "country", "left": "DE", "right": "CZ"},
                {"kind": "country", "left": "CZ", "right": "AT"},
                {"kind": "country", "left": "DE", "right": "AT"},
            ],
        )
        # a base with no ISO code has no side to name
        self.assertEqual(sides[3], {"kind": "country", "right": "CY"})

    def test_state_codes_read_the_countries_file(self):
        # 642 ADkB: France has no ISO_A2 in Natural Earth, only ISO_A2_EH
        src = self.write(
            "countries.geojson",
            [
                {
                    "type": "Feature",
                    "geometry": None,
                    "properties": {
                        "ADM0_A3": "FRA",
                        "ISO_A2": "-99",
                        "ISO_A2_EH": "FR",
                        "ISO_A3": "-99",
                        "ISO_A3_EH": "FRA",
                    },
                },
                {
                    "type": "Feature",
                    "geometry": None,
                    "properties": {"ADM0_A3": "SDS", "ISO_A2_EH": "SS", "ISO_A3_EH": "SSD"},
                },
            ],
        )
        a2, a3 = world.state_codes(src)
        self.assertEqual(a2, {"FRA": "FR", "SDS": "SS"})
        self.assertEqual(a3, {"FRA": "FRA", "SDS": "SSD"})


if __name__ == "__main__":
    unittest.main()
