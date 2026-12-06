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
        # 642, 649, 652 ADkB: GIVE_UP silent queries in a row and the build goes on without it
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

        _, out = self.quietly(tripoints.table, many, self.cache, ask=down, pause=0, batch=1)
        self.assertLessEqual(len(asked), tripoints.GIVE_UP)
        self.assertIn("::warning::", out)

    def test_a_busy_overpass_is_waited_out(self):
        # 649, 652 ADkB: run 47657787167 gave up after three 502s and placed 30 of 177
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

        places, _ = self.quietly(tripoints.table, many, self.cache, ask=busy, pause=0, batch=1)
        self.assertEqual(places.get(NE), OSM)

    def test_the_lookup_stops_at_its_budget(self):
        # 649, 652 ADkB: a dead Overpass must not hold the world build for hours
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
            tripoints.table, many, self.cache, ask=slow, pause=0, budget=250, clock=lambda: next(ticks), batch=1
        )
        self.assertLess(len(asked), 5 * len(tripoints.RADII))
        self.assertIn("took its", out)

    def test_the_mirror_that_answered_last_week_is_asked_first(self):
        # 653 ADkB: run 47669732191 placed 34 of 177; only mail.ru's Overpass answered
        self.assertIn("maps.mail.ru", tripoints.MIRRORS[0])
        self.assertGreaterEqual(tripoints.BUDGET, 177 * 15)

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
        # 651, 652 ADkB: a build stopped mid-lookup still hands what it found to the next one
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
            self.quietly(tripoints.table, many, self.cache, ask=then_stop, pause=0, batch=1)
        with open(self.cache, encoding="utf-8") as f:
            kept = json.load(f)
        self.assertEqual([tuple(row["osm"]) for row in kept], [OSM])


def tripoint(x):
    """Three made-up states meeting at (x, 0), as Natural Earth draws them."""
    return [
        line("AAA", "BBB", (x, 0), (x, 1)),
        line("BBB", "CCC", (x, 0), (x, -1)),
        line("CCC", "AAA", (x, 0), (x + 0.5, 0)),
    ]


def answer(*places):
    """Overpass's answer for several tri-points: (node, (lon, lat), states) each."""
    elements = []
    for node, at, states in places:
        for element in overpass(node, at, states):
            # each place's ways and relations are its own, as Overpass's ids are
            element["id"] += node * 1000
            if element["type"] == "way":
                element["nodes"] = [node * 1000 + n if n != node else n for n in element["nodes"]]
            elements.append(element)
    return elements


class Batches(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.cache = os.path.join(self.tmp.name, "tripoints.json")

    def table(self, features, ask, **kwargs):
        with redirect_stdout(io.StringIO()) as out:
            return tripoints.table(features, self.cache, ask=ask, pause=0, **kwargs), out.getvalue()

    def test_a_query_asks_for_every_point_of_its_batch(self):
        # 652 ADkB: one query for many points, each looked for around its own place
        text = tripoints.query([(13.8, 48.7), (16.9, 48.6)], 4000)
        self.assertIn("way(around:4000,48.7,13.8)", text)
        self.assertIn("way(around:4000,48.6,16.9)", text)
        self.assertEqual(text.count("foreach"), 1)

    def test_one_answer_places_every_point_of_the_batch(self):
        # 652 ADkB: run 47662948999 placed 36 of 177 points, one query each, in 45 minutes
        asked = []

        def both(text):
            asked.append(text)
            return answer((1, (0.001, 0.001), ("AAA", "BBB", "CCC")), (2, (3.001, 0.001), ("AAA", "BBB", "CCC")))

        places, _ = self.table(tripoint(0) + tripoint(3), both)
        self.assertEqual(len(asked), 1)
        self.assertEqual(places, {(0, 0): (0.001, 0.001), (3, 0): (3.001, 0.001)})

    def test_the_wider_look_asks_only_for_the_points_not_found(self):
        # 652 ADkB: the 15 km query would else fetch the borders of the whole batch again
        asked = []

        def nearer_first(text):
            asked.append(text)
            if len(asked) == 1:
                return answer((1, (0.001, 0.001), ("AAA", "BBB", "CCC")))
            return answer((2, (3.05, 0), ("AAA", "BBB", "CCC")))

        places, _ = self.table(tripoint(0) + tripoint(3), nearer_first)
        self.assertEqual(len(asked), 2)
        self.assertNotIn(",0,0)", asked[1])
        self.assertIn(",0,3)", asked[1])
        self.assertEqual(places, {(0, 0): (0.001, 0.001), (3, 0): (3.05, 0)})

    def test_a_node_beyond_the_radius_belongs_to_another_point(self):
        # 652 ADkB: the same states may meet twice; a batch's answer holds both places
        found = tripoints.meeting(answer((7, (0.2, 0), ("AAA", "BBB", "CCC"))))
        self.assertIsNone(tripoints.pick((0, 0), ["AAA", "BBB", "CCC"], found, within=4000))
        self.assertIsNotNone(tripoints.pick((0, 0), ["AAA", "BBB", "CCC"], found, within=30000))

    def test_the_nearer_of_two_same_meetings_is_taken(self):
        # 652 ADkB: neighbours in a batch can be meetings of the very same states
        found = tripoints.meeting(answer((1, (0.01, 0), ("AAA", "BBB", "CCC")), (2, (0.02, 0), ("AAA", "BBB", "CCC"))))
        self.assertEqual(tripoints.pick((0, 0), ["AAA", "BBB", "CCC"], found, within=4000)[0], 1)

    def test_a_quadripoint_takes_a_node_of_all_four_states_first(self):
        # 652, 654 ADkB: Natural Earth has two points where four states meet
        found = tripoints.meeting(
            answer((1, (0.001, 0), ("AAA", "BBB", "CCC")), (2, (0.002, 0), ("AAA", "BBB", "CCC", "DDD")))
        )
        self.assertEqual(tripoints.pick((0, 0), ["AAA", "BBB", "CCC", "DDD"], found)[0], 2)

    def test_points_found_before_overpass_fails_are_kept(self):
        # 652 ADkB: a 502 on the wider look must not lose what the first one found
        answers = iter([answer((1, (0.001, 0.001), ("AAA", "BBB", "CCC"))), None])
        places, out = self.table(tripoint(0) + tripoint(3), lambda text: next(answers))
        self.assertEqual(places, {(0, 0): (0.001, 0.001)})
        # not found is not the same as not asked: the next build asks again
        self.assertNotIn("::warning::AAA-BBB-CCC at (3, 0)", out)
        self.assertIn("(3, 0): Overpass didn't answer", out)

    def test_a_point_nowhere_in_osm_is_named(self):
        # 652 ADkB: Western Sahara has no state in OSM, so its tri-points find no node
        places, out = self.table(tripoint(0), lambda text: [])
        self.assertEqual(places, {})
        self.assertIn("::warning::AAA-BBB-CCC at (0, 0): no OSM node joins those states", out)

    def test_the_whole_world_takes_a_few_queries(self):
        # 652 ADkB: 177 points in batches of BATCH, at most one wider look for each
        many = [f for x in range(177) for f in tripoint(x)]
        asked = []

        def none_found(text):
            asked.append(text)
            return []

        self.table(many, none_found)
        batches = -(-177 // tripoints.BATCH)
        self.assertEqual(len(asked), batches * len(tripoints.RADII))

    def test_empty_and_partial_batches(self):
        # 652 ADkB: no junction asks nothing; a last, smaller batch is asked too
        places, _ = self.table([], lambda text: self.fail("asked"))
        self.assertEqual(places, {})
        asked = []

        def count(text):
            asked.append(text.count("around"))
            return []

        self.table([f for x in range(5) for f in tripoint(x)], count, batch=2)
        self.assertEqual(asked, [2, 2, 2, 2, 1, 1])


class Remaining(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.cache = os.path.join(self.tmp.name, "tripoints.json")

    def table(self, features, ask):
        with redirect_stdout(io.StringIO()) as out:
            return tripoints.table(features, self.cache, ask=ask, pause=0), out.getvalue()

    def fetch(self, *answers):
        """`fetch` against one mirror answering each of `answers` in turn."""
        answers = iter(answers)

        def urlopen(request, timeout):
            return io.BytesIO(json.dumps(next(answers)).encode())

        with unittest.mock.patch.object(tripoints, "_mirror", [0]), unittest.mock.patch("sys.stderr", io.StringIO()):
            return tripoints.fetch("q", ("https://one.test/api",), urlopen, sleep=lambda s: None)

    def test_an_answer_cut_short_by_overpass_is_no_answer(self):
        # 654 ADkB: out of memory, Overpass answers 200 with part of the elements and a remark
        cut = {"elements": overpass()[:2], "remark": 'runtime error: Query ran out of memory in "query"'}
        self.assertEqual(self.fetch(cut, {"elements": overpass()}), overpass())

    def test_cut_short_every_time_is_not_answered(self):
        # 654 ADkB: the points are retried by the next build, not reported missing from OSM
        cut = {"elements": [], "remark": "runtime error: Query timed out"}
        self.assertIsNone(self.fetch(*[cut] * (len(tripoints.BACKOFF) + 1)))

    def test_a_remark_without_an_error_is_an_answer(self):
        # 654 ADkB: only an error makes the elements partial
        self.assertEqual(self.fetch({"elements": overpass(), "remark": "note"}), overpass())

    def test_four_states_meeting_as_two_tri_points_take_the_nearer(self):
        # 654 ADkB: run 47674230116 found no node of BWA-NAM-ZMB-ZWE; OSM has two 150 m apart
        found = tripoints.meeting(
            answer((1, (0.001, 0), ("BWA", "ZMB", "ZWE")), (2, (0.0025, 0), ("BWA", "NAM", "ZMB")))
        )
        self.assertEqual(tripoints.pick((0, 0), ["BWA", "NAM", "ZMB", "ZWE"], found, within=4000)[0], 1)

    def test_a_tri_point_never_takes_a_node_of_two_of_its_states(self):
        # 654 ADkB: the fallback is for four states; a tri-point of others would join wrong borders
        found = tripoints.meeting(answer((1, (0.001, 0), ("AAA", "BBB", "DDD"))))
        self.assertIsNone(tripoints.pick((0, 0), ["AAA", "BBB", "CCC"], found, within=4000))

    def test_a_quadripoint_takes_no_node_of_two_of_its_states(self):
        # 654 ADkB: two of four states meet all along their border
        found = tripoints.meeting(answer((1, (0.001, 0), ("AAA", "BBB", "XXX"))))
        self.assertIsNone(tripoints.pick((0, 0), ["AAA", "BBB", "CCC", "DDD"], found, within=4000))

    def test_meeting_counts_from_least(self):
        # 654 ADkB: the log looks at nodes of one and two states too
        elements = answer((1, (0.001, 0), ("AAA", "BBB")))
        self.assertEqual(tripoints.meeting(elements), {})
        self.assertEqual(set(tripoints.meeting(elements, least=2)), {1})
        self.assertEqual(len(tripoints.meeting(elements, least=1)), 3)

    def test_a_point_not_found_says_what_osm_has_there(self):
        # 654 ADkB: run 47674230116 found none of Russia's ten tri-points, and the log said not why
        def russia_by_another_code(text):
            return answer((1, (0.001, 0), ("AAA", "BBB", "RU")))

        _, out = self.table(tripoint(0), russia_by_another_code)
        self.assertIn("OSM names AAA, BBB, RU within 15 km; AAA-BBB meet 111 m off", out)

    def test_a_point_with_nothing_near_says_so(self):
        # 654 ADkB: no border of those states at all, as Western Sahara's in OSM
        _, out = self.table(tripoint(0), lambda text: [])
        self.assertIn("(OSM names no state within 15 km)", out)

    def test_what_lies_beyond_the_radius_is_not_named(self):
        # 654 ADkB: a batch's answer holds the borders around its other points too
        _, out = self.table(tripoint(0), lambda text: answer((1, (1, 0), ("DDD", "EEE", "FFF"))))
        self.assertIn("(OSM names no state within 15 km)", out)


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
