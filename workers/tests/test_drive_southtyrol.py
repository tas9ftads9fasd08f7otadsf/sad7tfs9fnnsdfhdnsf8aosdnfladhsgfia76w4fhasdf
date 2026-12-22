import io
import json
import os
import shutil
import subprocess
import tempfile
import unittest
import urllib.parse

from load import needs_cmd, worker

st = worker("drive/southtyrol.py", name="drive_southtyrol")
raw = worker("drive/raw.py", name="drive_raw")

BLOCK = "BZ_ORTHO2023_20cm_E660_N5140.tif"
URL = "https://wms.test/ows?REQUEST=GetMap"


class Reply(io.BytesIO):
    def __init__(self, body, kind):
        super().__init__(body)
        self.headers = {"Content-Type": kind}

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class Wms:
    """A WMS answering each GetMap with `make(bbox)`, after `fail` dropped or XML answers."""

    def __init__(self, make=lambda bbox: b"webp", fail=(), kind="image/webp"):
        self.make, self.fail, self.kind, self.asked = make, list(fail), kind, []

    def __call__(self, req, timeout=None):
        self.asked.append(req.full_url)
        if self.fail:
            what = self.fail.pop(0)
            if what == "drop":
                raise OSError("connection reset")
            return Reply(b"<ServiceException>busy</ServiceException>", "application/vnd.ogc.se_xml")
        query = urllib.parse.parse_qs(urllib.parse.urlparse(req.full_url).query)
        bbox = tuple(int(v) for v in query.get("BBOX", ["0,0,0,0"])[0].split(","))
        return Reply(self.make(bbox), self.kind)


def no_sleep(_s):
    pass


class Blocks(unittest.TestCase):
    def test_the_province_has_37_blocks_listed_once_and_sorted(self):
        # 763 every 20 km block with a pixel of the 2023 orthophoto, each named once
        got = st.block_files()
        self.assertEqual(len(got), 37)
        self.assertEqual(got, sorted(set(got)))
        self.assertIn((BLOCK, ""), got)
        self.assertTrue(all(url == "" for _name, url in got))

    def test_a_block_is_20_km_from_its_corner(self):
        # 763 the name's kilometres are the south-west corner in EPSG:25832
        self.assertEqual(st.block_box(BLOCK), (660_000, 5_140_000, 680_000, 5_160_000))

    def test_a_wrong_block_name_stops(self):
        # 763 a name of another source or a cut name is refused
        for name in ("SWISSIMAGE_20cm_E2600_N1200.tif", "BZ_ORTHO2023_20cm_E660_N514.tif", BLOCK + ".part"):
            with self.subTest(name), self.assertRaises(SystemExit):
                st.block_box(name)

    def test_a_block_is_2500_tiles_of_400_m(self):
        # 763 tiles meet edge to edge and cover the block from its south-west to its north-east
        got = st.tiles(st.block_box(BLOCK))
        self.assertEqual(len(got), 2500)
        self.assertEqual(got[0], (660_000, 5_140_000, 660_400, 5_140_400))
        self.assertEqual(got[1], (660_400, 5_140_000, 660_800, 5_140_400))
        self.assertEqual(got[-1], (679_600, 5_159_600, 680_000, 5_160_000))

    def test_a_tile_is_asked_at_20_cm_with_alpha(self):
        # 763 2000 px over 400 m in EPSG:25832, as webp with transparency
        q = urllib.parse.parse_qs(urllib.parse.urlparse(st.tile_url((1, 2, 401, 402))).query)
        self.assertEqual((q["WIDTH"], q["HEIGHT"], q["BBOX"]), (["2000"], ["2000"], ["1,2,401,402"]))
        self.assertEqual((q["SRS"], q["FORMAT"], q["TRANSPARENT"]), (["EPSG:25832"], ["image/webp"], ["true"]))
        self.assertEqual(q["LAYERS"], ["Aerial-2023-RGB"])


class Fetch(unittest.TestCase):
    def setUp(self):
        self.work = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.work)
        self.dest = os.path.join(self.work, "t.webp")

    def test_an_image_is_written(self):
        # 763 a webp answer lands under its name, with no part file left
        st.fetch(URL, self.dest, Wms(), no_sleep)
        with open(self.dest, "rb") as f:
            self.assertEqual(f.read(), b"webp")
        self.assertEqual(os.listdir(self.work), ["t.webp"])

    def test_a_drop_and_an_xml_error_are_asked_again(self):
        # 763 mapproxy's service exception is no image, so it is retried like a dropped read
        wms = Wms(fail=["drop", "xml"])
        st.fetch(URL, self.dest, wms, no_sleep)
        self.assertEqual(len(wms.asked), 3)
        self.assertTrue(os.path.exists(self.dest))

    def test_an_empty_image_is_asked_again(self):
        # 763 a webp header with no body is a broken answer
        wms = Wms(make=lambda bbox: b"")
        with self.assertRaises(SystemExit):
            st.fetch(URL, self.dest, wms, no_sleep)
        self.assertEqual(len(wms.asked), st.TRIES)

    def test_an_image_that_never_comes_stops(self):
        # 763 after every try fails the run stops, naming the url, and leaves no file
        wms = Wms(fail=["xml"] * st.TRIES)
        with self.assertRaises(SystemExit) as caught:
            st.fetch(URL, self.dest, wms, no_sleep)
        self.assertIn(URL, str(caught.exception))
        self.assertEqual(os.listdir(self.work), [])


class Net:
    def __init__(self):
        self.cmds, self.lines = [], []

    def log(self, line):
        self.lines.append(line)

    def run(self, cmd):
        self.cmds.append(cmd)
        with open(cmd[-1], "w", encoding="utf-8"):
            pass
        return ""


class Build(unittest.TestCase):
    def setUp(self):
        self.work = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.work)

    def small(self, box):
        """A block of 4 tiles, so the test asks the fake WMS 4 times."""
        orig = st.block_box
        st.block_box = lambda name: box
        self.addCleanup(setattr, st, "block_box", orig)

    def test_a_block_is_made_from_its_tiles(self):
        # 763 every tile is placed rgba by its box, then one jpeg cog; only the block is left
        self.small((0, 0, 800, 800))
        net, wms = Net(), Wms()
        dest = st.build_block(BLOCK, self.work, net, wms, no_sleep)
        self.assertEqual(dest, os.path.join(self.work, BLOCK))
        self.assertEqual(len(wms.asked), 4)
        places = [c for c in net.cmds if c[:4] == ["gdal_translate", "-q", "-of", "VRT"]]
        boxes = sorted(c[c.index("-a_ullr") + 1 : c.index("-a_ullr") + 5] for c in places)
        self.assertEqual(boxes, [["0", "400", "400", "0"], ["0", "800", "400", "400"],
                                 ["400", "400", "800", "0"], ["400", "800", "800", "400"]])  # fmt: skip
        self.assertTrue(all(["-b", "mask"] == c[c.index("mask") - 1 : c.index("mask") + 1] for c in places))
        cog = net.cmds[-1]
        self.assertEqual(net.cmds[-2][0], "gdalbuildvrt")
        self.assertIn("COMPRESS=JPEG", cog)
        self.assertEqual(cog[-1], dest)
        self.assertEqual(os.listdir(self.work), [BLOCK])
        self.assertIn("4 tiles", net.lines[0])

    def test_a_tile_that_never_comes_stops_the_block(self):
        # 763 a block with a hole is never uploaded: the run stops before gdal builds it
        self.small((0, 0, 400, 400))
        net = Net()
        with self.assertRaises(SystemExit):
            st.build_block(BLOCK, self.work, net, Wms(fail=["drop"] * st.TRIES), no_sleep)
        self.assertNotIn("gdalbuildvrt", [c[0] for c in net.cmds])

    @needs_cmd("gdalbuildvrt", "gdal_translate", "gdal_create")
    def test_gdal_masks_outside_the_province(self):
        # 763 an opaque rgb tile and a transparent rgba one make a cog masked only over the second
        self.small((0, 5_000_000, 20, 5_000_010))
        src = os.path.join(self.work, "src")
        os.makedirs(src)

        def make(bbox):
            # the west tile is opaque grey without alpha, the east one wholly transparent
            bands, burn = ("3", "120") if bbox[0] == 0 else ("4", "0")
            path = os.path.join(src, f"{bbox[0]}.webp")
            subprocess.run(
                ["gdal_create", "-of", "WEBP", "-co", "LOSSLESS=YES", "-outsize", "50", "50",
                 "-bands", bands, "-burn", burn, path],
                check=True, capture_output=True,
            )  # fmt: skip
            with open(path, "rb") as f:
                return f.read()

        orig = st.TILE_M
        st.TILE_M = 10
        self.addCleanup(setattr, st, "TILE_M", orig)
        out = os.path.join(self.work, "out")
        os.makedirs(out)
        dest = st.build_block(BLOCK, out, raw, Wms(make), no_sleep)
        info = json.loads(
            subprocess.run(["gdalinfo", "-json", "-stats", dest], check=True, capture_output=True, text=True).stdout
        )
        self.assertEqual(info["geoTransform"], [0.0, 0.2, 0.0, 5_000_010.0, 0.0, -0.2])
        self.assertEqual(info["size"], [100, 50])
        self.assertEqual(info["bands"][0]["mask"]["flags"], ["PER_DATASET"])
        mask = subprocess.run(
            ["gdal_translate", "-q", "-b", "mask", "-of", "XYZ", dest, "/vsistdout/"],
            check=True,
            capture_output=True,
            text=True,
        ).stdout.split("\n")
        opaque = {float(line.split()[0]) < 10 for line in mask if line and line.split()[2] != "0"}
        self.assertEqual(opaque, {True})


class Sources(unittest.TestCase):
    def test_the_photos_are_an_aerial_source_of_italy(self):
        # 763 the blocks go under the aerial root, beside Italy's terrain grid
        src = raw.source_or_die("south-tyrol-aerial")
        self.assertEqual((src.kind, src.country, src.path), ("aerial", "Italy", ("South Tyrol orthophoto 2023 20 cm",)))
        self.assertIs(src.build, st.build_block)
        self.assertIs(src.files, st.block_files)

    def test_blocks_are_built_on_split_runners(self):
        # 763 the workflow installs gdal and splits runners for a label ending in grid
        src = raw.source_or_die("south-tyrol-aerial")
        self.assertTrue(src.label.endswith("grid"))
        self.assertEqual(src.stream_bytes, 0)

    def test_both_workflows_offer_it(self):
        # 763 the import and the completeness check can be asked about South Tyrol's photos
        label = raw.source_or_die("south-tyrol-aerial").label
        for name in ("lidar-aerial-drive.yml", "lidar-aerial-check.yml"):
            path = os.path.join(os.path.dirname(__file__), "..", "..", ".github", "workflows", name)
            with open(path, encoding="utf-8") as f:
                self.assertIn(f'- "{label}"', f.read(), name)


if __name__ == "__main__":
    unittest.main()
