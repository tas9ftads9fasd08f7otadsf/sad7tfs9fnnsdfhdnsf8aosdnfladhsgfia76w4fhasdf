import math
import os
import tempfile
import unittest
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
