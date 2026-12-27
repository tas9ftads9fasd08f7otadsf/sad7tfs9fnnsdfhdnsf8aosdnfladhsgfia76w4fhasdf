import datetime
import gzip
import io
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from types import SimpleNamespace
from unittest import mock

from load import needs, worker

profile = worker("routing/profile.py")


def grid(n):
    """An n×n street grid as a network: nodes in e7, edges between neighbours."""
    nodes = {
        r * n + c + 1: (int((48 + r * 0.001) * 1e7), int((17 + c * 0.001) * 1e7)) for r in range(n) for c in range(n)
    }
    edges = []
    for r in range(n):
        for c in range(n):
            u = r * n + c + 1
            if c + 1 < n:
                edges.append({"from": u, "to": u + 1})
            if r + 1 < n:
                edges.append({"from": u, "to": u + n})

    def neighbours():
        out = {u: set() for u in nodes}
        for h in edges:
            out[h["from"]].add(h["to"])
            out[h["to"]].add(h["from"])
        return out

    return SimpleNamespace(nodes=nodes, edges=edges, neighbours=neighbours)


PROFILES = {
    "modes": {
        "auto": {
            "options": ["avoid_motorway", "top_speed", "vignettes", "surface"],
            "costing": {"valhalla": "auto", "graphhopper": "car"},
        },
        "bus": {"options": [], "costing": {"valhalla": "bus"}, "needs_gtfs": True},
    },
    "options": {
        "avoid_motorway": {
            "name": "a",
            "type": "switch",
            "valhalla": {"set": {"use_highways": 0}},
            "graphhopper": {"priority": [{"if": "road_class == MOTORWAY", "multiply_by": "0"}]},
        },
        "top_speed": {
            "name": "t",
            "type": "speed",
            "range": [30, 160],
            "valhalla": {"set_value": "top_speed"},
            "graphhopper": {"speed": [{"if": "true", "limit_to": "{value}"}]},
        },
        "surface": {
            "name": "s",
            "type": "enum",
            "values": ["paved", "any"],
            "valhalla": {"unsupported": ["no such knob"]},
            "graphhopper": {},
        },
        "vignettes": {
            "name": "v",
            "type": "switch",
            "valhalla": {"unsupported": ["no vignettes"]},
            "graphhopper": {"priority_template": [{"if": "country == {alpha3} && ({classes})", "multiply_by": "0"}]},
        },
    },
    "engines": {"valhalla": {}, "graphhopper": {}},
}
VIGNETTES = {
    "countries": {
        "SK": {"sells_vignette": True, "alpha3": "SVK", "required_on": ["motorway"], "state": "verified"},
        "AT": {"sells_vignette": True, "alpha3": "AUT", "required_on": ["motorway", "trunk"], "state": "unverified"},
        "PL": {"sells_vignette": False},
    }
}
TRIP = datetime.date(2026, 9, 1)


class Profile(unittest.TestCase):
    def setUp(self):
        self.p = profile.Profile(PROFILES, VIGNETTES)

    def test_coerce(self):
        self.assertIs(self.p.coerce("avoid_motorway", "ano"), True)
        self.assertEqual(self.p.coerce("top_speed", "110"), 110.0)
        self.assertEqual(self.p.coerce("surface", "paved"), "paved")
        for key, text in (("avoid_motorway", "maybe"), ("top_speed", "200"), ("surface", "gravel")):
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.p.coerce(key, text)

    def test_options_must_be_offered(self):
        self.p.check_option("auto", "top_speed")
        with self.assertRaises(ValueError):
            self.p.check_option("bus", "top_speed")
        with self.assertRaises(ValueError):
            self.p.check_mode("plane")

    def test_vignettes(self):
        avoid, notes = self.p.vignette_state({"SK": "2026-08-31"}, TRIP)
        self.assertEqual(sorted(avoid), ["AT", "SK"], "unsaid and expired are avoided")
        self.assertTrue(any("valid until" in n for n in notes))
        self.assertTrue(any("UNVERIFIED" in n and "AT" in n for n in notes))
        avoid, _ = self.p.vignette_state({"SK": "yes", "AT": "2027-01-01"}, TRIP)
        self.assertEqual(avoid, {})

    def test_valhalla_says_what_it_cant(self):
        out = self.p.compile(
            "auto",
            {"avoid_motorway": True, "top_speed": 110.0, "surface": "paved", "vignettes": True},
            {"SK": "no"},
            TRIP,
            "valhalla",
        )
        self.assertEqual(out["costing_options"]["auto"], {"use_highways": 0, "top_speed": 110.0})
        self.assertEqual(sorted(m["option"] for m in out["_unsupported"]), ["surface", "vignettes"])

    def test_graphhopper_model(self):
        out = self.p.compile(
            "auto",
            {"top_speed": 110.0, "avoid_motorway": False, "vignettes": True},
            {"SK": "no", "AT": "yes"},
            TRIP,
            "graphhopper",
        )
        self.assertEqual(out["custom_model"]["speed"], [{"if": "true", "limit_to": "110"}])
        self.assertEqual(
            out["custom_model"]["priority"], [{"if": "country == SVK && (road_class == MOTORWAY)", "multiply_by": "0"}]
        )
        self.assertTrue(out["ch.disable"])

    def test_missing_costing_and_gtfs_note(self):
        with self.assertRaises(ValueError):
            self.p.compile("bus", {}, {}, TRIP, "graphhopper")
        self.assertTrue(any("GTFS" in n for n in self.p.compile("bus", {}, {}, TRIP, "valhalla")["_notes"]))

    def test_coverage(self):
        rows = {r["option"]: r for r in self.p.coverage()}
        self.assertEqual((rows["surface"]["valhalla"], rows["surface"]["graphhopper"]), ("no", "missing"))
        self.assertEqual(rows["top_speed"]["graphhopper"], "yes")

    def test_real_lookup_loads(self):
        real = profile.Profile()
        for mode, spec in real.modes.items():
            for key in spec["options"]:
                with self.subTest(mode=mode, option=key):
                    real.check_option(mode, key)

    def test_as_text(self):
        self.assertEqual((profile.as_text(110.0), profile.as_text(0.5), profile.as_text(3)), ("110", "0.5", "3"))


class Crosscheck(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.c = worker("routing/crosscheck.py")

    def test_pairs_within_distance(self):
        net = grid(10)
        net.edges = [dict(h, tags=[("highway", sorted(self.c.SHARED)[0])]) for h in net.edges]
        got = self.c.pairs(net, 20, seed=1, min_m=300, max_m=800)
        self.assertEqual(len(got), 20)
        self.assertTrue(all(a != b and 300 <= d <= 800 for a, b, d in got))
        self.assertEqual(got, self.c.pairs(net, 20, seed=1, min_m=300, max_m=800))

    def test_air_m(self):
        self.assertAlmostEqual(self.c.air_m((480000000, 170000000), (490000000, 170000000)), 111195, delta=5)


@needs("numpy")
class AskedHeights(unittest.TestCase):
    """818: heights that couldn't be sampled were a warning and the network went out flat."""

    @classmethod
    def setUpClass(cls):
        cls.tiles = worker("routing/tiles.py")
        cls.heights = worker("routing/heights.py", name="heights")

    def sample(self, network, **stub):
        with mock.patch.multiple(self.heights, **stub), redirect_stdout(io.StringIO()):
            self.tiles.sample_heights(network, "all.vrt", 5.0)

    def test_a_failed_sampling_is_an_error(self):
        with self.assertRaisesRegex(SystemExit, "::error::.*gdalwarp"):
            self.sample(grid(2), fill_with_profiles=mock.Mock(side_effect=OSError("gdalwarp")))

    def test_no_node_with_a_height_is_an_error(self):
        with self.assertRaisesRegex(SystemExit, "::error::.*none of 4 nodes"):
            self.sample(grid(2), fill_with_profiles=lambda *_: (0, 0, 4, 0, 4))

    def test_some_nodes_without_a_height_go_out(self):
        self.sample(grid(2), fill_with_profiles=lambda *_: (1, 2, 1, 3, 1))

    # 832 a model that lacks a part of the region stops the archive, a few border roads don't
    def test_a_region_the_model_leaves_out_is_an_error(self):
        def beyond(count):
            def fill(network, *_):
                network.beyond = count
                return (190, 2, 4, 199, 1)

            return fill

        network = SimpleNamespace(nodes=dict.fromkeys(range(200)), edges=[{}] * 200)
        self.sample(network, fill_with_profiles=beyond(2))
        with self.assertRaisesRegex(SystemExit, "::error::3 of 200 edges"):
            self.sample(network, fill_with_profiles=beyond(3))

    # 832
    def test_only_a_country_s_own_model_has_a_reach(self):
        for own, reach in ((False, self.heights.NO_LIMIT), (True, self.heights.REACH_M)):
            fill = mock.Mock(return_value=(4, 0, 0, 4, 0))
            with mock.patch.object(self.heights, "fill_with_profiles", fill), redirect_stdout(io.StringIO()):
                self.tiles.sample_heights(grid(2), "all.vrt", 5.0, own)
            self.assertEqual(fill.call_args.args[3], reach)

    # 834 the licence asks for its own words wherever the data went in
    def test_the_archive_can_name_copernicus(self):
        credit = self.tiles.copernicus_credit()
        self.assertIn("produced using Copernicus WorldDEM-30 © DLR e.V. 2010-2014", credit)
        self.assertIn("do not incur any liability", credit)

    def test_an_area_without_a_road_needs_no_height(self):
        self.sample(SimpleNamespace(nodes={}, edges=[]), fill_with_profiles=lambda *_: (0, 0, 0, 0, 0))


@needs("pmtiles")
class Fixture(unittest.TestCase):
    def test_archives_read_back(self):
        from pmtiles.reader import MmapSource, Reader, all_tiles

        fixture = worker("routing/fixture.py")
        fmt = fixture.fmt
        with tempfile.TemporaryDirectory() as tmp:
            with redirect_stdout(io.StringIO()):
                argv, sys.argv = sys.argv, ["fixture.py", f"--out={tmp}"]
                try:
                    self.assertEqual(fixture.main(), 0)
                finally:
                    sys.argv = argv
            names = sorted(n for n in os.listdir(tmp) if n.endswith(".pmtiles"))
            self.assertEqual(len(names), 6)
            orders, splits = {}, {}
            for path in [os.path.join(tmp, n) for n in names] + [
                os.path.join(tmp, "other-order", "routing-fixture-east.pmtiles")
            ]:
                with open(path, "r+b") as f:
                    reader = Reader(MmapSource(f))
                    graph = reader.metadata()["graph"]
                    bodies = [fmt.read(gzip.decompress(d)) for _, d in all_tiles(reader.get_bytes)]
                self.assertEqual(len(bodies), graph["tiles"], path)
                self.assertTrue(all(b["edges"] for b in bodies), path)
                orders[path] = graph["order"]
                splits[os.path.basename(path)] = graph["split"]
            self.assertGreater(splits["routing-fixture.pmtiles"], 0, "the dense part splits")
            self.assertEqual(len(set(orders.values())), 2, "one shared order, one deliberately other")


if __name__ == "__main__":
    unittest.main()
