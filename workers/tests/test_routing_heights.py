import io
import json
import math
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from types import SimpleNamespace
from unittest import mock

from load import needs, worker


@needs("numpy")
class Heights(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import numpy as np

        cls.np = np
        cls.h = worker("routing/heights.py")
        cls.fmt = worker("routing/format.py", name="format")

    def test_bilinear(self):
        np = self.np
        grid = np.array([[0.0, 10.0], [20.0, 30.0]])
        got = self.h.bilinear(grid, np.array([0.0, 1.0, 0.0, 0.5]), np.array([0.0, 0.0, 1.0, 0.5]))
        self.assertEqual(got.tolist(), [0.0, 10.0, 20.0, 15.0])

    def test_bilinear_skips_nodata(self):
        np = self.np
        grid = np.array([[self.h.NODATA, 10.0], [self.h.NODATA, self.h.NODATA]])
        got = self.h.bilinear(grid, np.array([0.5, 0.0]), np.array([0.0, 1.0]))
        self.assertEqual(got[0], 10.0)
        self.assertTrue(math.isnan(got[1]))

    # 817 gdalwarp got `np.float64(19.96)`, so every network went out without heights
    def test_the_window_is_told_in_plain_numbers(self):
        np = self.np
        told = []

        def run(command, **_):
            told.extend(command)
            np.full((4, 5), 700, dtype="<f4").tofile(command[-1])
            with open(os.path.splitext(command[-1])[0] + ".hdr", "w") as header:
                header.write("samples = 5\nlines = 4\n")

        with tempfile.TemporaryDirectory() as folder, mock.patch.object(self.h.subprocess, "run", run):
            grid = self.h._grid(
                "all.vrt",
                os.path.join(folder, "cut.raw"),
                *np.array([19.5, 48.5, 20.5, 49.5]),
                np.float64(0.25),
                np.float64(0.25),
            )
        self.assertEqual(grid.shape, (4, 5))
        self.assertEqual(
            told[told.index("-te") + 1 : told.index("-r")], ["19.5", "48.5", "20.5", "49.5", "-tr", "0.25", "0.25"]
        )

    def test_fill_from_neighbours(self):
        heights = {1: 100}
        edges = [{"from": a, "to": b, "length_cm": 100} for a, b in ((1, 2), (2, 3), (8, 9))]
        missing = self.h.fill_from_neighbours(heights, edges, [1, 2, 3, 8, 9])
        self.assertEqual(heights, {1: 100, 2: 100, 3: 100})
        self.assertEqual(missing, 2)

    # 832 a corner of a neighbour's model gave its height to a whole region
    def test_a_height_goes_no_further_than_its_reach(self):
        edges = [
            {"from": 1, "to": 2, "length_cm": 300000},
            {"from": 2, "to": 3, "length_cm": 200000},
            {"from": 3, "to": 4, "length_cm": 100},
        ]
        heights = {1: 100}
        self.assertEqual(self.h.fill_from_neighbours(heights, edges, [1, 2, 3, 4], reach_m=5000.0), 1)
        self.assertEqual(heights, {1: 100, 2: 100, 3: 100})
        # a height that already came 1 km has 4 km left
        heights = {1: 100}
        self.assertEqual(self.h.fill_from_neighbours(heights, edges, [1, 2, 3, 4], {1: 1000.0}, 5000.0), 2)

    # 832 the nearest height wins, whatever the order of the edges
    def test_the_nearest_height_is_taken(self):
        edges = [{"from": 1, "to": 2, "length_cm": 90000}, {"from": 2, "to": 3, "length_cm": 1000}]
        for order in (edges, edges[::-1]):
            heights = {1: 100, 3: 500}
            self.assertEqual(self.h.fill_from_neighbours(heights, order, [1, 2, 3]), 0)
            self.assertEqual(heights[2], 500)

    def border(self, *lengths_m, step_m=100.0, reach_m=5000.0):
        """A road north from 48.0° in pieces; the model ends at 48.01°, 1.1 km on."""
        e7, at, nodes, edges = self.h.E7, 48.0, {0: (48.0 * self.h.E7, 19.0 * self.h.E7)}, []
        for i, metres in enumerate(lengths_m):
            at += metres / self.h.DEGREE_M
            nodes[i + 1] = (at * e7, 19.0 * e7)
            edges.append({"from": i, "to": i + 1, "geom": [], "length_cm": metres * 100, "tags": {}})
        restrictions = [{"edges": [(i, i + 1), (i + 1, i + 2)], "via": i + 1} for i in range(len(edges) - 1)]
        network = SimpleNamespace(nodes=nodes, edges=edges, restrictions=restrictions, heights={})
        model = lambda dem, lat, lon: self.np.where(lat < 48.01, 300 + 1000 * (lat - 48), self.np.nan)  # noqa: E731
        with mock.patch.object(self.h, "sample", model):
            return network, self.h.fill_with_profiles(network, None, step_m, reach_m)

    # 832 past the border a road stays level, and further on it isn't in the archive
    def test_a_road_over_the_border_never_climbs_falsely(self):
        network, _ = self.border(1000, 2000, 2000, 2000, 2000)
        self.assertEqual([(e["from"], e["to"]) for e in network.edges], [(0, 1), (1, 2), (2, 3)])
        self.assertEqual(network.beyond, 2)
        self.assertEqual(set(network.nodes), {0, 1, 2, 3})
        self.assertEqual(set(network.heights), {0, 1, 2, 3})
        self.assertTrue(all(309 <= network.heights[n] <= 311 for n in (1, 2, 3)), network.heights)
        self.assertEqual([r["via"] for r in network.restrictions], [1, 2])
        self.assertTrue(all("beyond" not in e and "taken" not in e for e in network.edges))

    def ridge(self, abroad):
        """A road up 1 km to a border on a ridge and 1 km down the far side, in 500 m pieces."""
        e7, deg = self.h.E7, self.h.DEGREE_M
        nodes = {i: ((48.0 + i * 500 / deg) * e7, 19.0 * e7) for i in range(5)}
        edges = [{"from": i, "to": i + 1, "geom": [], "length_cm": 50000, "tags": {}} for i in range(4)]
        network = SimpleNamespace(nodes=nodes, edges=edges, restrictions=[], heights={})
        np, border = self.np, 48.0 + 1000 / deg
        asked = []

        def model(dem, lat, lon):
            asked.append((dem, len(lat)))
            north = (lat - 48.0) * deg
            if dem == "own":
                return np.where(lat <= border, 600 + 0.2 * north, np.nan)
            # the neighbour lies half a metre off, and has the border strip too
            return np.where(north > 900, 800.5 - 0.2 * (north - 1000), np.nan)

        with mock.patch.object(self.h, "sample", model):
            self.h.fill_with_profiles(network, "own", 5.0, 5000.0, abroad)
        return network, asked

    # 833 past a border on a ridge the road stayed 221 m above the ground
    def test_a_road_over_a_ridge_border_comes_down(self):
        network, _ = self.ridge(["other"])
        self.assertEqual([network.heights[i] for i in (0, 1, 3)], [600, 700, 700])
        self.assertAlmostEqual(network.heights[2], 800, delta=1)
        self.assertAlmostEqual(network.heights[4], 600, delta=1)
        down = network.edges[3]["profile"]
        self.assertAlmostEqual((down[0] - down[-1]) / 10, 100, delta=1)
        climbs = [max(0, b - a) for e in network.edges[2:] for a, b in zip(e["profile"], e["profile"][1:])]
        self.assertLess(sum(climbs) / 10, 1, "the seam of two models is no hill")

    # 833
    def test_inside_the_own_model_nothing_changes(self):
        alone, _ = self.ridge([])
        both, asked = self.ridge(["other"])
        self.assertEqual(alone.edges[0]["profile"], both.edges[0]["profile"])
        self.assertEqual([alone.heights[i] for i in (0, 1)], [both.heights[i] for i in (0, 1)])
        self.assertEqual(alone.heights[4], alone.heights[2], "without the neighbour it stays level")
        self.assertLess(asked[1][1], asked[0][1], "only the points the own model lacks are asked for")

    # 833 the first neighbour that has the ground gives it, and none is asked in vain
    def test_neighbours_are_asked_in_turn(self):
        np = self.np
        has = {"own": [1, np.nan, np.nan, np.nan], "b": [9, 2, np.nan, np.nan], "c": [9, 9, 3, np.nan]}
        asked = []

        def model(dem, lat, lon):
            asked.append(dem)
            return np.array([has[dem][int(i)] for i in lat], dtype=float)

        at = np.arange(4.0)
        with mock.patch.object(self.h, "sample", model):
            got = self.h.sample_over_border("own", ["b", "c"], at, at)
            self.h.sample_over_border("own", ["b"], at[:1], at[:1])
        self.assertEqual(got[:3].tolist(), [1, 2, 3])
        self.assertTrue(np.isnan(got[3]))
        self.assertEqual(asked, ["own", "b", "c", "own"])

    def crossing(self, own, other=None, coarse=None, pieces=(500,) * 4, reach_m=5000.0, lone=False, back=math.inf):
        """A road north from 48.0° over a border 1 km on; each model is metres north → height."""
        np, deg, at = self.np, self.h.DEGREE_M, [0]
        for metres in pieces:
            at.append(at[-1] + metres)
        nodes = {i: ((48.0 + m / deg) * self.h.E7, 19.0 * self.h.E7) for i, m in enumerate(at)}
        edges = [{"from": i, "to": i + 1, "geom": [], "length_cm": m * 100, "tags": {}} for i, m in enumerate(pieces)]
        if lone:
            del edges[2]
        network = SimpleNamespace(nodes=nodes, edges=edges, restrictions=[], heights={})
        models = {"own": own, "other": other, "coarse": coarse}

        def model(dem, lat, lon):
            if dem == "broken":
                raise OSError("no answer")
            return np.array([models[dem]((x - 48.0) * deg) for x in lat], dtype=float)

        def past(lat, lon):
            north = (lat - 48.0) * deg
            return (north > 1000.5) & (north < back)

        with mock.patch.object(self.h, "sample", model), redirect_stdout(io.StringIO()) as said:
            result = self.h.fill_with_profiles(
                network, "own", 5.0, reach_m, ["other"] if other else [], past, "coarse" if coarse else None
            )
        return network, result, said.getvalue()

    def climb(self, network, start=0):
        """Metres climbed along the edges from `start` on, northwards."""
        return sum(max(0, b - a) for e in network.edges[start:] for a, b in zip(e["profile"], e["profile"][1:])) / 10

    # 834 our own model is bent past the border, and the neighbour's never had its turn
    def test_past_the_border_the_neighbour_comes_first(self):
        network, _, _ = self.crossing(lambda m: 300 if m < 1001 else 330, lambda m: 300.4 if m > 900 else math.nan)
        self.assertEqual([network.heights[i] for i in range(5)], [300] * 5)
        self.assertLess(self.climb(network), 0.6)

    # 834 the seam of two models was a step of their whole difference in 5 m
    def test_the_neighbour_joins_without_a_step(self):
        network, _, _ = self.crossing(lambda m: 300 if m < 1001 else math.nan, lambda m: 304 if m > 990 else math.nan)
        steps = [abs(b - a) for e in network.edges for a, b in zip(e["profile"], e["profile"][1:])]
        self.assertLessEqual(max(steps), 4, "in dm")
        self.assertEqual(network.heights[4], 304)

    # 834 past the Krkonoše ridge our own model rose 40 m where the ground falls
    def test_our_bent_end_moves_no_coarse_model(self):
        def own(m):
            return 300 if m < 1001 else 340 if m < 1300 else math.nan

        network, _, _ = self.crossing(own, coarse=lambda m: 320 - max(0, m - 1000) * 0.1)
        for i, height in enumerate((300, 300, 300, 250, 200)):
            self.assertAlmostEqual(network.heights[i], height, delta=1)
        self.assertLess(self.climb(network), 0.5)

    # 834 a road past the border that meets none from home has only our own model
    def test_a_lone_road_past_the_border_keeps_our_own(self):
        network, _, _ = self.crossing(lambda m: 300 + m / 100, coarse=lambda m: 500, lone=True)
        self.assertEqual([network.heights[i] for i in range(5)], [300, 305, 310, 315, 320])

    # 834 without a neighbour or a coarse model our own is what is left, bent or not
    def test_our_own_is_last_past_the_border(self):
        network, _, _ = self.crossing(lambda m: 300 + m / 100, lambda m: math.nan)
        self.assertEqual(network.heights[4], 320)

    # 834 a surface model stands on the trees: 20 m of them were a climb at the border
    def test_woods_at_the_border_are_no_climb(self):
        for reach_m in (5000.0, self.h.NO_LIMIT):
            with self.subTest(reach_m=reach_m):
                network, result, _ = self.crossing(
                    lambda m: 300 if m < 1001 else math.nan, coarse=lambda m: 320, reach_m=reach_m
                )
                self.assertEqual([network.heights[i] for i in range(5)], [300] * 5)
                self.assertEqual(self.climb(network), 0)
                self.assertEqual(result[2:], (0, 4, 0))
                self.assertGreater(network.coarse, 0)

    # 834 past the ridge towards Poland a road stayed 251 m above the ground
    def test_the_coarse_model_brings_a_road_down_from_a_ridge(self):
        def ground(m):
            return 800 + (m - 1000) * (0.2 if m < 1000 else -0.2)

        network, _, _ = self.crossing(
            lambda m: ground(m) if m < 1001 else math.nan, coarse=lambda m: ground(m) + 20, pieces=(700,) * 5
        )
        for i in range(6):
            self.assertAlmostEqual(network.heights[i], ground(700 * i), delta=2)
        self.assertLess(self.climb(network, 2), 1)
        self.assertTrue(all(e["profile"] for e in network.edges))
        for a, b in zip(network.edges, network.edges[1:]):
            self.assertEqual(a["profile"][-1], b["profile"][0])

    # 834 a road that leaves and comes back joins at both ends
    def test_a_road_that_comes_back_joins_at_both_ends(self):
        network, _, _ = self.crossing(
            lambda m: 300 if m < 1001 else 310 if m > 1500 else math.nan,
            coarse=lambda m: 330,
            pieces=(2000,),
            back=1500.5,
        )
        self.assertAlmostEqual(self.climb(network), 10, delta=0.3)

    # 834 the treetops of a surface model were waves: a third more climb on a road in the woods
    def test_treetops_along_a_road_are_no_climb(self):
        def trees(m):
            return 300 + 8 * math.sin(m / 60 * 2 * math.pi)

        for name, pieces in (("crossing inside an edge", (1300, 700, 700)), ("at a junction", (500, 500, 1700))):
            with self.subTest(name):
                network, _, _ = self.crossing(lambda m: 300 if m < 1001 else math.nan, coarse=trees, pieces=pieces)
                self.assertLess(self.climb(network), 60, "from 480 m")
                self.assertGreater(network.coarse, 0)

    # 834 one group of trees at the border moved the whole road beyond it
    def test_trees_right_at_the_border_move_no_road_beyond_it(self):
        network, _, _ = self.crossing(
            lambda m: 300 if m < 1001 else math.nan,
            coarse=lambda m: 320 if 985 < m < 1015 else 300,
            pieces=(1700, 700),
        )
        self.assertAlmostEqual(network.heights[1], 300, delta=3)

    # 834 smoothing must not flatten a pass
    def test_a_steep_climb_stays_whole(self):
        def ground(m):
            return 300 + 0.15 * (900 - abs(m - 1900) if m > 1000 else 0)

        network, _, _ = self.crossing(
            lambda m: ground(m) if m < 1001 else math.nan, coarse=lambda m: ground(m) + 20, pieces=(1000, 1800)
        )
        self.assertAlmostEqual(max(network.edges[1]["profile"]) / 10, 435, delta=8)
        self.assertAlmostEqual(self.climb(network), 135, delta=8)

    # 834
    def test_the_coarse_model_reaches_no_further_than_ours(self):
        pieces = (1000, 3000, 1500, 1500)
        network, _, _ = self.crossing(
            lambda m: 300 if m < 1001 else math.nan, coarse=lambda m: 300 + m, pieces=pieces, reach_m=self.h.NO_LIMIT
        )
        self.assertEqual(len(network.edges), 4, "without a limit no road goes")
        self.assertAlmostEqual(network.heights[3], 300 + 4500, delta=2)
        self.assertEqual(network.heights[4], network.heights[3], "past 5 km it stays level")
        network, _, _ = self.crossing(lambda m: 300 if m < 1001 else math.nan, coarse=lambda m: 300 + m, pieces=pieces)
        self.assertEqual(len(network.edges), 3)

    # 834
    def test_without_a_point_of_ours_nothing_is_joined(self):
        network, result, _ = self.crossing(lambda m: math.nan, coarse=lambda m: 300)
        self.assertEqual((network.heights, result[:3]), ({}, (0, 0, 5)))

    # 834 only past the border: a hole of ours at home is no place for a surface model
    def test_the_coarse_model_never_fills_a_hole_at_home(self):
        network, _, _ = self.crossing(
            lambda m: math.nan if 400 < m < 600 else 300 if m < 1001 else math.nan,
            coarse=lambda m: 370 if 450 < m < 550 else 320,
        )
        self.assertEqual({network.heights[i] for i in range(5)}, {300})
        self.assertEqual(self.climb(network), 0)

    # 834 a server that doesn't answer costs the ground past the border, not the build
    def test_a_coarse_model_that_does_not_answer_is_a_warning(self):
        with mock.patch.object(self.h, "sample", mock.Mock(side_effect=[self.np.full(3, math.nan), OSError("gone")])):
            with redirect_stdout(io.StringIO()) as said:
                at = self.np.arange(3.0)
                ground = self.h.Ground("own", [], lambda lat, lon: lat > 0, "coarse", at, at, [len(at)], 5.0)
        self.assertIn("::warning::coarse couldn't be read (gone)", said.getvalue())
        self.assertEqual(ground.used, 0)

    # 834 not one number at home may change
    def test_at_home_every_height_is_the_same(self):
        def own(m):
            return 300 + 30 * math.sin(m / 70) if m < 1001 else math.nan

        with_all, _, _ = self.crossing(own, lambda m: 250, lambda m: 400)
        alone, _, _ = self.crossing(own)
        self.assertEqual([e["profile"] for e in with_all.edges[:2]], [e["profile"] for e in alone.edges[:2]])
        self.assertEqual([with_all.heights[i] for i in range(3)], [alone.heights[i] for i in range(3)])
        self.assertNotEqual(with_all.heights[4], alone.heights[4])

    # 832 one long edge took its last height along all of it
    def test_a_long_edge_past_the_reach_goes(self):
        network, _ = self.border(1000, 8000)
        self.assertEqual([(e["from"], e["to"]) for e in network.edges], [(0, 1)])
        self.assertEqual(network.beyond, 1)

    # 832 Slovakia's regions lose no road: the limit is for a country's own model alone
    def test_without_a_limit_every_road_stays(self):
        network, result = self.border(1000, 8000, 2000, reach_m=self.h.NO_LIMIT)
        self.assertEqual([len(network.edges), len(network.restrictions), len(network.nodes)], [3, 2, 4])
        self.assertFalse(hasattr(network, "beyond"))
        self.assertEqual(set(network.heights), {0, 1, 2, 3})
        self.assertEqual(result[2], 0)

    # 832
    def test_a_network_inside_the_model_keeps_every_edge(self):
        network, result = self.border(300, 300, 300)
        self.assertEqual((len(network.edges), network.beyond, result[1:3]), (3, 0, (0, 0)))
        self.assertEqual(len(network.restrictions), 2)

    # 834
    @needs("shapely")
    def test_the_state_s_outline_says_what_is_past_it(self):
        ring = [[18, 48], [20, 48], [20, 50], [18, 50], [18, 48]]
        square = {"type": "Polygon", "coordinates": [ring]}
        shapes = (
            square,
            {"type": "Feature", "geometry": square},
            {"type": "FeatureCollection", "features": [{"type": "Feature", "geometry": square}]},
        )
        for shape in shapes:
            with self.subTest(shape=shape["type"]), tempfile.TemporaryDirectory() as folder:
                path = os.path.join(folder, "state.geojson")
                with open(path, "w") as f:
                    json.dump(shape, f)
                past = self.h.past_border(path)
                self.assertEqual(
                    past(self.np.array([49.0, 51.0, 49.0]), self.np.array([19.0, 19.0, 21.0])).tolist(),
                    [False, True, True],
                )

    def test_to_nodes_spreads_the_difference(self):
        edge = {"profile": [100, 100, 100, 100, 100]}
        self.h._to_nodes(edge, 120, 80)
        self.assertEqual(edge["profile"], [120, 110, 100, 90, 80])

    def test_profiles_meet_at_nodes(self):
        # fix 814: edges met a node at different heights
        e7 = self.h.E7
        nodes = {
            1: (48.0 * e7, 19.0 * e7),
            2: (48.001 * e7, 19.0 * e7),
            3: (48.002 * e7, 19.001 * e7),
            4: (48.0 * e7, 19.002 * e7),
        }
        edges = [
            {"from": 1, "to": 2, "geom": [], "length_cm": 11132, "tags": {}},
            {"from": 2, "to": 3, "geom": [], "length_cm": 13500, "tags": {"bridge": "yes"}},
            {"from": 2, "to": 4, "geom": [(48.0015 * e7, 19.001 * e7)], "length_cm": 30000, "tags": {}},
            {"from": 4, "to": 1, "geom": [], "length_cm": 14900, "tags": {}},
        ]
        network = SimpleNamespace(nodes=nodes, edges=edges, heights={})
        np = self.np
        node2 = np.array(nodes[2]) / e7

        def stub(dem, lat, lon):
            v = 300 + 5000 * (lat - 48) + 40 * np.sin(lon * 3000)
            # a hole at the node: each edge bridges it from its own samples
            near = np.hypot(lat - node2[0], lon - node2[1]) < 1e-4
            return np.where(near, np.nan, v)

        real, self.h.sample = self.h.sample, stub
        try:
            result = self.h.fill_with_profiles(network, dem=None)
        finally:
            self.h.sample = real
        self.assertEqual(result[3:], (4, 0))
        at_node = {}
        for e in edges:
            # the profile is laid out by the edge length, not a flat-plane distance
            self.assertEqual(len(e["profile"]), self.fmt.sample_count(e["length_cm"] / 100, self.h.STEP_M))
            at_node.setdefault(e["from"], set()).add(e["profile"][0])
            at_node.setdefault(e["to"], set()).add(e["profile"][-1])
        for node, ends in at_node.items():
            with self.subTest(node=node):
                self.assertEqual(len(ends), 1, ends)
        self.assertEqual(set(network.heights), set(nodes))


if __name__ == "__main__":
    unittest.main()
