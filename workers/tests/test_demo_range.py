import gzip
import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest import mock

from load import WORKERS, needs, worker

plan = worker("mountain/plan.py")
catalog = worker("deploy/catalog.py")
options = worker("plan/options.py")

KEY = "lomnicky-stit-demo"


class DemoRange(unittest.TestCase):
    def test_the_demo_is_a_square_kilometre_around_the_summit(self):
        # 800 a sample to try the mountains with, small enough to download anywhere
        w, s, e, n = (float(v) for v in plan.plan(KEY)["bbox"].split(","))
        self.assertAlmostEqual(plan.area.bbox_km2(w, s, e, n), 1.0, delta=0.05)
        self.assertAlmostEqual((w + e) / 2, 20.2131, places=3)
        self.assertAlmostEqual((s + n) / 2, 49.1953, places=3)

    def test_its_photos_reach_z18(self):
        # 800 the settings ask for it by themselves, whatever the category's default
        with open(os.path.join(os.path.dirname(WORKERS), "config", "map-settings.json"), encoding="utf-8") as f:
            ranges = json.load(f)["maps"]["mountains"]["ranges"]
        self.assertEqual(ranges[KEY]["settings"]["aerial_maxzoom"], 18)

    def test_it_is_published(self):
        # 806 the app offers it in debug mode alone since dev-0.26.15
        got, _ = options.resolve(options.load_settings(), {}, mountain=KEY)
        self.assertEqual(got["publish"], "true")

    def test_its_id_keeps_the_ending_the_app_reads(self):
        # 800 the app offers an id ending `_demo` in debug mode alone
        self.assertEqual(catalog.node_id({}, KEY, "mountains"), "mountains-lomnicky_stit_demo")

    def test_only_the_demo_ends_at_its_box(self):
        # 808 TestFlight AEjL: a real range meets its neighbour past the border, the demo has none
        for key in plan.ranges():
            self.assertEqual(plan.is_cut_out(key), key == KEY, key)
        box = plan.outline([1, 2, 3, 4])
        self.assertEqual(box["features"][0]["properties"], {}, "a real range's outline changed, and its caches with it")


@needs("shapely", "mapbox_vector_tile", "pmtiles")
class DemoClip(unittest.TestCase):
    """808 TestFlight AEjL: paths, lift, names and land ran 100 m past the photos."""

    def clipped(self, key):
        """`(west, south, east, north, corner)` of a wide area cut to the range, in degrees, and its box."""
        import mapbox_vector_tile
        from pmtiles.reader import MmapSource, Reader, all_tiles
        from pmtiles.tile import Compression, TileType, zxy_to_tileid
        from pmtiles.writer import write
        from shapely.geometry import box, mapping, shape

        clip = worker("lib/clip-tiles.py")
        with tempfile.TemporaryDirectory() as tmp:
            archive, region = os.path.join(tmp, "a.pmtiles"), os.path.join(tmp, "r.geojson")
            args = ["plan.py", f"--mountain={key}", f"--geojson={region}", f"--poly={os.path.join(tmp, 'r.poly')}"]
            with mock.patch("sys.argv", args), redirect_stdout(io.StringIO()):
                plan.main()
            w, s, e, n = (float(v) for v in plan.plan(key)["bbox"].split(","))
            z = 14
            x0, y0 = self.tile_at(z, w - 0.01, n + 0.01)
            x1, y1 = self.tile_at(z, e + 0.01, s - 0.01)
            tiles = [(x, y) for x in range(x0, x1 + 1) for y in range(y0, y1 + 1)]
            features = [
                {"geometry": mapping(box(-64, -64, 4160, 4160)), "properties": {}},
                *({"geometry": f"LINESTRING(-64 {i}, 4160 {i})", "properties": {}} for i in range(0, 4096, 256)),
                *({"geometry": f"LINESTRING({i} -64, {i} 4160)", "properties": {}} for i in range(0, 4096, 256)),
                *(
                    {"geometry": f"POINT({i} {j})", "properties": {}}
                    for i in range(0, 4096, 64)
                    for j in range(0, 4096, 64)
                ),
            ]
            raw = gzip.compress(
                mapbox_vector_tile.encode(
                    [{"name": "a", "features": features}], default_options={"extents": 4096, "y_coord_down": True}
                )
            )
            with write(archive) as writer:
                for tile_id in sorted(zxy_to_tileid(z, *t) for t in tiles):
                    writer.write_tile(tile_id, raw)
                writer.finalize(
                    {
                        "tile_type": TileType.MVT,
                        "tile_compression": Compression.GZIP,
                        "min_lon_e7": 0,
                        "min_lat_e7": 0,
                        "max_lon_e7": 0,
                        "max_lat_e7": 0,
                        "center_zoom": 0,
                        "center_lon_e7": 0,
                        "center_lat_e7": 0,
                    },
                    {},
                )
            with (
                mock.patch("sys.argv", ["clip-tiles.py", archive, f"--region={region}"]),
                redirect_stderr(io.StringIO()),
            ):
                clip.main()
            found = {"Point": [], "LineString": [], "Polygon": []}
            with open(archive, "rb") as f:
                for (tz, x, y), data in all_tiles(Reader(MmapSource(f)).get_bytes):
                    decoded = mapbox_vector_tile.decode(gzip.decompress(data), default_options={"y_coord_down": True})
                    tw, ts, te, tn = clip.tile_bounds(tz, x, y)
                    for feature in decoded["a"]["features"]:
                        # what a tile holds past its own edge is never drawn
                        geom = shape(feature["geometry"]).intersection(box(0, 0, 4096, 4096))
                        if geom.is_empty:
                            continue
                        a, b, c, d = geom.bounds
                        kind = feature["geometry"]["type"].replace("Multi", "")
                        found[kind].append(
                            (
                                tw + a / 4096 * (te - tw),
                                tn - d / 4096 * (tn - ts),
                                tw + c / 4096 * (te - tw),
                                tn - b / 4096 * (tn - ts),
                            )
                        )
            ends = {}
            for kind, parts in found.items():
                west, south, east, north = zip(*parts)
                ends[kind] = (min(west), min(south), max(east), max(north))
            return ends, (w, s, e, n)

    @staticmethod
    def tile_at(z, lon, lat):
        import math

        n = 2**z
        y = (1 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2 * n
        return int((lon + 180) / 360 * n), int(y)

    def test_points_lines_and_areas_end_at_the_box(self):
        got, (w, s, e, n) = self.clipped(KEY)
        metre = 1 / 111_320
        for kind, (a, b, c, d) in got.items():
            self.assertGreaterEqual(a, w - 2 * metre, kind)
            self.assertGreaterEqual(b, s - 2 * metre, kind)
            self.assertLessEqual(c, e + 2 * metre, kind)
            self.assertLessEqual(d, n + 2 * metre, kind)
        for had, wanted in zip(got["Polygon"], (w, s, e, n)):
            self.assertAlmostEqual(had, wanted, delta=2 * metre, msg="the area stops short of the box")

    def test_a_real_range_still_reaches_past_its_border(self):
        clip = worker("lib/clip-tiles.py")
        with tempfile.TemporaryDirectory() as tmp:
            region = os.path.join(tmp, "r.geojson")
            with open(region, "w") as f:
                json.dump(plan.outline([20, 49, 20.1, 49.1]), f)
            grown, margin = clip.region_polygon(region)
            self.assertEqual(margin, 100)
            self.assertGreater(grown.bounds[2], 20.1 + 90 / 111_320)
            self.assertEqual(clip.region_polygon(region, 0)[0].bounds, (20, 49, 20.1, 49.1))

    def test_the_demos_corners_stay_square(self):
        clip = worker("lib/clip-tiles.py")
        with tempfile.TemporaryDirectory() as tmp:
            region = os.path.join(tmp, "r.geojson")
            with open(region, "w") as f:
                json.dump(plan.shape(KEY, [20, 49, 20.1, 49.1], 0), f)
            cut, margin = clip.region_polygon(region)
        self.assertEqual(margin, 0)
        self.assertEqual(len(cut.exterior.coords), 5)


if __name__ == "__main__":
    unittest.main()
