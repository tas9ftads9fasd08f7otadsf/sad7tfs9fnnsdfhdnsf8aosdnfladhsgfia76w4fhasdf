import io
import json
import unittest
from types import SimpleNamespace as Obj

from load import needs, worker


def way(tags, flipped=False, route="mtb"):
    """The properties `Ways` writes for one way of one route."""
    routes = worker("trails/routes.py")
    info = dict.fromkeys(("colour", "hex", "network", "name", "ref", "mark", "mark_bg", "mark_fg"), "")
    info.update(route=route, tier="local", rel=1)
    out = io.StringIO()
    nodes = [Obj(location=Obj(valid=lambda: True), lon=17.0 + i / 1000, lat=48.0) for i in range(2)]
    ways = routes.Ways({5: [info]}, out, {5} if flipped else set())
    ways.way(Obj(id=5, nodes=nodes, tags=[Obj(k=k, v=v) for k, v in tags.items()]))
    return json.loads(out.getvalue())["properties"]


@needs("osmium")
class OneWay(unittest.TestCase):
    def test_tags(self):
        # 761 the arrow points the way bikes ride
        routes = worker("trails/routes.py")
        for tags, want in (
            ({"oneway": "yes"}, 1),
            ({"oneway": "-1"}, -1),
            ({}, 0),
            ({"oneway": "no"}, 0),
            ({"oneway": "yes", "oneway:bicycle": "no"}, 0),
            ({"oneway": "no", "oneway:bicycle": "yes"}, 1),
        ):
            with self.subTest(tags=tags):
                self.assertEqual(routes.one_way(tags), want)

    def test_a_way_turned_for_its_lane_turns_the_arrow(self):
        # 761 the geometry is reversed, so "as drawn" flips with it
        self.assertEqual(way({"oneway": "yes"})["oneway"], 1)
        self.assertEqual(way({"oneway": "yes"}, flipped=True)["oneway"], -1)
        self.assertEqual(way({"oneway": "-1"}, flipped=True)["oneway"], 1)

    def test_only_wheeled_kinds_are_arrowed(self):
        # 761 Mapy puts no arrows on a walking route
        self.assertNotIn("oneway", way({"oneway": "yes"}, route="hiking"))
        self.assertNotIn("oneway", way({}))
        self.assertIn("oneway", way({"oneway": "yes"}, route="bicycle"))


if __name__ == "__main__":
    unittest.main()
