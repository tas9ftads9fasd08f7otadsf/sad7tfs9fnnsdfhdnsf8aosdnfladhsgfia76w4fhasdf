import os
import shutil
import tempfile
import unittest

from load import WORKERS, needs, needs_cmd, worker

aerial = worker("mountain/aerial.py")
manifest = worker("mountain/manifest.py")


class Aerial(unittest.TestCase):
    def test_the_zoom_is_taken_with_or_without_its_z(self):
        self.assertEqual([aerial.zoom(v, 17) for v in ("z18", "18", "", " Z16 ")], [18, 18, 17, 16])

    def test_every_tile_over_the_box_shallow_first(self):
        got = aerial.wanted([20.16, 49.17, 20.17, 49.175], 14, 15)
        self.assertEqual(got[0][0], 14)
        self.assertEqual({z for z, _x, _y in got}, {14, 15})
        self.assertEqual(len(got), len(set(got)))

    def test_a_tile_inside_the_box_is_whole(self):
        x, y = (int(v) for v in aerial.lonlat_to_tile(20.1, 49.2, 14))
        self.assertIsNone(aerial.window([19.9, 49.09, 20.32, 49.32], 14, x, y, 256))

    def test_a_tile_on_the_edge_keeps_only_the_box(self):
        left, top, right, bottom = aerial.window([19.9, 49.09, 20.32, 49.32], 8, 142, 87, 256)
        self.assertTrue(0 < left < right < 256 and 0 < top < bottom < 256)

    @needs("PIL")
    def test_beyond_the_box_is_clear(self):
        from PIL import Image

        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp)
        bbox = [19.9, 49.09, 20.32, 49.32]
        jpeg = os.path.join(tmp, "t.jpg")
        Image.new("RGB", (256, 256), (40, 90, 40)).save(jpeg, "JPEG")
        x, y = (int(v) for v in aerial.lonlat_to_tile(20.1, 49.2, 14))
        self.assertEqual(aerial.cut(jpeg, bbox, 14, x, y), jpeg)
        left, top, right, bottom = aerial.window(bbox, 8, 142, 87, 256)
        with Image.open(aerial.cut(jpeg, bbox, 8, 142, 87)) as got:
            self.assertEqual(got.format, "WEBP")
            alpha = got.getchannel("A")
            self.assertEqual(alpha.getpixel((0, 0)), 0)
            self.assertEqual(alpha.getpixel(((left + right) // 2, (top + bottom) // 2)), 255)

    @needs("PIL")
    def test_photos_follow_the_outline(self):
        from PIL import Image

        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp)
        # 665 the western high tatras, popradské pleso in, the box's north-east corner out; 679 dashed key
        bbox = [19.95, 49.12, 20.18, 49.23]
        rings = aerial._mask.rings_from_geojson(os.path.join(WORKERS, "data", "outlines", "vysoke-tatry-zapad.geojson"))
        jpeg = os.path.join(tmp, "t.jpg")
        Image.new("RGB", (256, 256), (40, 90, 40)).save(jpeg, "JPEG")
        pleso = (int(v) for v in aerial.lonlat_to_tile(20.0763, 49.1534, 14))
        self.assertEqual(aerial.cut(jpeg, bbox, 14, *pleso, rings), jpeg)
        corner = (int(v) for v in aerial.lonlat_to_tile(20.17, 49.225, 15))
        self.assertIsNone(aerial.cut(jpeg, bbox, 15, *corner, rings), "in the box, beyond the micro-region")
        with Image.open(aerial.cut(jpeg, bbox, 8, 142, 87, rings)) as got:
            alpha = got.getchannel("A")

            def px(lon, lat):
                return tuple(int((v - o) * 256) for v, o in zip(aerial.lonlat_to_tile(lon, lat, 8), (142, 87)))

            self.assertEqual(alpha.getpixel(px(20.0763, 49.1534)), 255)
            self.assertEqual(alpha.getpixel(px(20.17, 49.225)), 0)

    class _Cache:
        def __init__(self, root):
            self.root = root

        def path(self, z, x, y):
            return os.path.join(self.root, str(z), str(x), f"{y}.jpg")

    def marker(self, cache, z, x, y):
        os.makedirs(os.path.dirname(cache.path(z, x, y)), exist_ok=True)
        open(cache.path(z, x, y), "wb").close()

    @needs("PIL")
    def test_a_404_inside_the_parks_is_asked_again(self):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp)
        cache = self._Cache(tmp)
        # 665 the western high tatras, popradské pleso in, the box's north-east corner out; 679 dashed key
        bbox = [19.95, 49.12, 20.18, 49.23]
        rings = aerial._mask.rings_from_geojson(os.path.join(WORKERS, "data", "outlines", "vysoke-tatry-zapad.geojson"))
        pleso = tuple(int(v) for v in aerial.lonlat_to_tile(20.0763, 49.1534, 15))
        corner = tuple(int(v) for v in aerial.lonlat_to_tile(20.17, 49.225, 15))
        for x, y in (pleso, corner):
            self.marker(cache, 15, x, y)
        x0, y0 = min(pleso[0], corner[0]), min(pleso[1], corner[1])
        x1, y1 = max(pleso[0], corner[0]) + 1, max(pleso[1], corner[1]) + 1
        asked = aerial.ask_again(cache, 15, x0, y0, x1, y1, lambda z, x, y: aerial.needed(bbox, z, x, y, rings))
        self.assertEqual(asked, 1)
        self.assertFalse(os.path.exists(cache.path(15, *pleso)), "AGgE: a hole stays a hole")
        self.assertTrue(os.path.exists(cache.path(15, *corner)), "beyond the micro-region is asked every run")

    @needs("PIL")
    def test_a_tile_the_server_lacks_is_its_parent_enlarged(self):
        from PIL import Image

        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp)
        cache = self._Cache(tmp)
        parent = Image.new("RGB", (256, 256), (200, 0, 0))
        parent.paste((0, 0, 200), (128, 128, 256, 256))
        os.makedirs(os.path.dirname(cache.path(12, 10, 20)))
        parent.save(cache.path(12, 10, 20), "JPEG")
        self.marker(cache, 13, 21, 41)
        with Image.open(aerial.from_parent(cache, 13, 21, 41, 8)) as got:
            self.assertEqual(got.size, (256, 256))
            r, _g, b = got.getpixel((128, 128))
            self.assertTrue(b > 150 and r < 60, "the wrong quarter of the parent")
        self.assertIsNone(aerial.from_parent(cache, 13, 0, 0, 8), "no parent, no stand-in")

    def test_summer_has_a_source(self):
        self.assertTrue(aerial.source("ofmozaika_sk", "summer")["url"].endswith("{z}/{x}/{y}.jpg"))
        self.assertEqual(aerial.source("", "winter"), {})
        with self.assertRaises(SystemExit):
            aerial.source("ofmozaika_sk", "winter")

    def test_the_archive_is_jpeg_with_its_zooms(self):
        try:
            from pmtiles.reader import MmapSource, Reader
        except ImportError:
            self.skipTest("pmtiles isn't installed")
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp)
        jpeg = os.path.join(tmp, "t.jpg")
        with open(jpeg, "wb") as f:
            f.write(b"\xff\xd8\xff" + bytes(20))
        out = os.path.join(tmp, "x-aerial_summer.pmtiles")
        aerial.write(out, {(8, 145, 89): jpeg, (9, 290, 178): jpeg}, [20, 49, 20.3, 49.2], 8, 9, "x-aerial_summer")
        with open(out, "rb") as f:
            reader = Reader(MmapSource(f))
            head = reader.header()
            self.assertEqual((head["min_zoom"], head["max_zoom"]), (8, 9))
            self.assertEqual(head["tile_type"].name, "JPEG")
            self.assertEqual(reader.get(9, 290, 178)[:3], b"\xff\xd8\xff")
        self.assertEqual(manifest.pmtiles_zooms(out), (8, 9))


ktx2 = worker("mountain/aerial-ktx2.py")
KTX2_MAGIC = b"\xabKTX 20\xbb\r\n\x1a\n"


class AerialKTX2(unittest.TestCase):
    def photo(self, tmp, name, fmt):
        from PIL import Image  # noqa: PLC0415

        path = os.path.join(tmp, name)
        Image.new("RGB", (256, 256), (90, 120, 60)).save(path, fmt)
        return path

    # 587 a tile goes to the archive as KTX2, which the app's GPU keeps compressed
    @needs("PIL")
    @needs_cmd("basisu")
    def test_a_tile_becomes_ktx2(self):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp)
        for name, fmt in (("t.jpg", "JPEG"), ("t.webp", "WEBP")):
            out = aerial.as_ktx2(self.photo(tmp, name, fmt))
            with open(out, "rb") as f:
                self.assertEqual(f.read(12), KTX2_MAGIC, name)

    # 587 an archive of JPEG tiles becomes one of KTX2 tiles with the same zooms and bounds
    @needs("PIL", "pmtiles")
    @needs_cmd("basisu")
    def test_an_archive_is_converted(self):
        from pmtiles.reader import MmapSource, Reader  # noqa: PLC0415

        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp)
        jpeg = self.photo(tmp, "t.jpg", "JPEG")
        src, out = os.path.join(tmp, "a.pmtiles"), os.path.join(tmp, "b.pmtiles")
        aerial.write(src, {(8, 145, 89): jpeg, (9, 290, 178): jpeg}, [20, 49, 20.3, 49.2], 8, 9, "x")
        self.assertEqual(ktx2.convert(src, out, jobs=2), 2)
        with open(out, "rb") as f:
            reader = Reader(MmapSource(f))
            head = reader.header()
            self.assertEqual(head["tile_type"].name, "UNKNOWN")
            self.assertEqual((head["min_zoom"], head["max_zoom"], head["min_lon_e7"]), (8, 9, 200000000))
            self.assertEqual(reader.metadata()["format"], "ktx2")
            self.assertEqual(reader.get(9, 290, 178)[:12], KTX2_MAGIC)


if __name__ == "__main__":
    unittest.main()
