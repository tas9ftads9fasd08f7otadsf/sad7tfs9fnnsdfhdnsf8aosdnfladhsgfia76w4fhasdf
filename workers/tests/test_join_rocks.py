import gzip
import json
import os
import tempfile
import unittest
import zipfile
from contextlib import redirect_stdout
from io import StringIO
from unittest import mock

from load import needs, worker

J = worker("contours-rocks/join-rocks.py")
ROCKS = J.region_rocks

EXTENT = 4096


def square(x0, y0, x1, y1, area=10):
    ring = [[x0, y0], [x1, y0], [x1, y1], [x0, y1], [x0, y0]]
    return {"geometry": {"type": "Polygon", "coordinates": [ring]}, "properties": {"class": "steep", "area": area}}


@needs("shapely", "mapbox_vector_tile", "pmtiles")
class JoinRocks(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.dir = folder.name

    def archive(self, name, tiles, top=14, gz=True, lon=(17, 18)):
        """An archive of `{(z, x, y): [features]}`; returns its path."""
        import mapbox_vector_tile
        from pmtiles.tile import Compression, TileType, zxy_to_tileid
        from pmtiles.writer import Writer

        path = os.path.join(self.dir, name)
        with open(path, "wb") as f:
            writer = Writer(f)
            for zxy in sorted(tiles, key=lambda t: zxy_to_tileid(*t)):
                raw = mapbox_vector_tile.encode(
                    [{"name": "rock", "features": tiles[zxy]}],
                    default_options={"extents": EXTENT, "y_coord_down": True},
                )
                writer.write_tile(zxy_to_tileid(*zxy), gzip.compress(raw, mtime=0) if gz else raw)
            header = {
                "tile_type": TileType.MVT,
                "tile_compression": Compression.GZIP if gz else Compression.NONE,
                "min_zoom": 11,
                "max_zoom": top,
                "min_lon_e7": lon[0] * 10**7,
                "min_lat_e7": 48 * 10**7,
                "max_lon_e7": lon[1] * 10**7,
                "max_lat_e7": 49 * 10**7,
                "center_zoom": 11,
                "center_lon_e7": 0,
                "center_lat_e7": 0,
            }
            writer.finalize(header, {"vector_layers": [{"id": "rock"}]})
        return path

    def join(self, *paths):
        """`(answer of join, {tile: bytes}, header)` of the joined archive."""
        from pmtiles.reader import MmapSource, Reader, all_tiles

        out = os.path.join(self.dir, "out.pmtiles")
        answer = J.join(paths, out)
        with open(out, "rb") as f:
            reader = Reader(MmapSource(f))
            return answer, dict(all_tiles(reader.get_bytes)), reader.header()

    def shapes(self, data):
        import mapbox_vector_tile
        from shapely.geometry import shape

        layers = mapbox_vector_tile.decode(gzip.decompress(data), default_options={"y_coord_down": True})
        return [(shape(f["geometry"]), f["properties"]) for f in layers["rock"]["features"]]

    def test_nothing_twice_and_nothing_missing_at_a_border(self):
        # 828 each region reaches 100 m past its border, so both hold the rock lying on it
        both = (14, 9000, 5600)
        west = self.archive("w", {both: [square(1000, 100, 2100, 400, 90), square(10, 10, 60, 60)]})
        east = self.archive("e", {both: [square(2000, 100, 3000, 400, 70), square(3500, 10, 3600, 60)]})
        (tiles, seams, top), got, _ = self.join(west, east)
        self.assertEqual((tiles, seams, top), (1, 1, 14))
        shapes = self.shapes(got[both])
        self.assertEqual(len(shapes), 3, "the rock on the border is one")
        self.assertEqual(sorted(g.area for g, _ in shapes), [50 * 50, 100 * 50, 2000 * 300])
        on_border = max(shapes, key=lambda s: s[0].area)
        self.assertEqual(on_border[1]["area"], 90, "the larger piece says what the rock is")

    def test_tiles_of_one_region_stay_byte_for_byte(self):
        # 828
        from pmtiles.reader import MmapSource, Reader

        a, b = (14, 9000, 5600), (14, 9001, 5600)
        west, east = self.archive("w", {a: [square(0, 0, 50, 50)]}), self.archive("e", {b: [square(0, 0, 70, 70)]})
        (tiles, seams, _), got, _ = self.join(west, east)
        self.assertEqual((tiles, seams, set(got)), (2, 0, {a, b}))
        for path, zxy in ((west, a), (east, b)):
            with open(path, "rb") as f:
                self.assertEqual(Reader(MmapSource(f)).get(*zxy), got[zxy])

    def test_rocks_of_one_region_are_never_merged(self):
        # 828 two classes of one region may overlap on purpose
        both = (14, 9000, 5600)
        west = self.archive("w", {both: [square(0, 0, 100, 100), square(50, 50, 150, 150)]})
        east = self.archive("e", {both: [square(3000, 0, 3100, 100)]})
        _, got, _ = self.join(west, east)
        self.assertEqual(len(self.shapes(got[both])), 3)

    def test_the_shallowest_region_sets_the_depth_and_the_bounds_hold_all(self):
        # 828 one archive has one depth; deeper tiles of one region would leave holes in another
        a, b, deep = (14, 9000, 5600), (14, 9001, 5600), (15, 18000, 11200)
        west = self.archive("w", {a: [square(0, 0, 9, 9)], deep: [square(0, 0, 9, 9)]}, top=15, lon=(16, 18))
        east = self.archive("e", {b: [square(0, 0, 9, 9)]}, top=14, lon=(18, 23))
        (tiles, _, top), got, header = self.join(west, east)
        self.assertEqual((tiles, top, set(got)), (2, 14, {a, b}))
        self.assertEqual((header["max_zoom"], header["center_zoom"]), (14, 11))
        self.assertEqual((header["min_lon_e7"], header["max_lon_e7"]), (16 * 10**7, 23 * 10**7))

    def test_an_unpacked_archive_is_packed(self):
        # 828 the header promises gzip for every tile
        a, b = (14, 9000, 5600), (14, 9001, 5600)
        west = self.archive("w", {a: [square(0, 0, 50, 50)]}, gz=False)
        east = self.archive("e", {b: [square(0, 0, 70, 70)]})
        _, got, header = self.join(west, east)
        self.assertEqual([len(self.shapes(got[t])) for t in (a, b)], [1, 1])
        self.assertEqual(header["tile_compression"].name, "GZIP")

    def test_a_shape_broken_by_tile_rounding_survives(self):
        # 828 a bow tie would make the union raise
        both = (14, 9000, 5600)
        tie = {"type": "Polygon", "coordinates": [[[0, 0], [100, 100], [100, 0], [0, 100], [0, 0]]]}
        bad = [{"geometry": tie, "properties": {"class": "steep", "area": 1}}]
        got = J.joined_features([bad, [square(90, 0, 200, 100)]])
        self.assertEqual(len(got), 1, both)
        self.assertTrue(J.joined_features([[], []]) == [])

    def test_the_whole_run_from_packages_on_drive(self):
        # 828 what `site.sh` reads stands beside the archive, and a zip goes once used
        a, b = (14, 9000, 5600), (14, 9001, 5600)
        made = {
            "ke": self.archive("ke", {a: [square(0, 0, 50, 50)]}),
            "po": self.archive("po", {b: [square(0, 0, 50, 50)]}),
        }
        seen = []

        def fetch(_pool, item, dest, _progress):
            seen.append(dest)
            with zipfile.ZipFile(dest, "w") as z:
                z.write(made[item["key"]], f"{item['key']}-rocks/tiles/{item['key']}-rocks.pmtiles")
                z.writestr(f"{item['key']}-rocks/contents.json", "{}")

        found = {k: {"key": k, "id": k, "size": 1, "name": "", "slope": 50, "source": "dmr5"} for k in made}
        drive = mock.Mock(fetch=fetch)
        out, maps = os.path.join(self.dir, "contours-out"), os.path.join(self.dir, "maps.json")
        with open(maps, "w", encoding="utf-8") as f:
            json.dump({}, f)
        load = J._load
        with (
            mock.patch.object(J, "_load", lambda name, path: drive if name == "drive_folder" else load(name, path)),
            mock.patch.object(ROCKS, "published", return_value=(found, [])),
            mock.patch("sys.argv", ["join-rocks.py", "--region=sk", f"--maps={maps}", f"--out={out}"]),
            redirect_stdout(StringIO()) as said,
        ):
            self.assertEqual(J.main(), 0)
        self.assertIn("Rocks of 2 regions joined: 2 tiles to z14, 0 of them on a border", said.getvalue())
        facts = {}
        for name in ("rock-maxzoom", "rock-slope", "rock-source", "dem-source"):
            with open(os.path.join(out, name + ".txt"), encoding="utf-8") as f:
                facts[name] = f.read().strip()
        self.assertEqual(facts, {"rock-maxzoom": "14", "rock-slope": "50", "rock-source": "dmr5", "dem-source": "dmr5"})
        self.assertFalse([p for p in seen if os.path.exists(p)])

    def test_a_package_without_rocks_stops_the_run(self):
        # 828
        path = os.path.join(self.dir, "ke.zip")
        with zipfile.ZipFile(path, "w") as z:
            z.writestr("ke-rocks/contents.json", "{}")
        with self.assertRaisesRegex(SystemExit, "The rocks package of ke holds 0 files"):
            J.unpack(path, "ke", self.dir)


class RegionRocks(unittest.TestCase):
    REGIONS = {
        "sk": {"country": "sk"},
        "ke": {"country": "sk", "osmfr": {"parent": "sk"}},
        "po": {"country": "sk", "osmfr": {"parent": "sk"}},
        "at": {"country": "at"},
    }
    LINK = "https://drive.google.com/uc?export=download&id=" + "b" * 25

    def entry(self, source="dmr5", slope=50, **package):
        rocks = {"download": self.LINK, "size": 7, **package}
        return {"rock_source": source, "rock_slope": slope, "maps": {"rocks": rocks}}

    def published(self, **regions):
        return ROCKS.published({"sk": {"regions": regions}}, self.REGIONS, "sk")

    def test_every_region_with_a_package_is_found(self):
        # 828 the ZIP is read from its own format, else from the top as older entries have it
        zipped = {"rock_source": "dmr5", "maps": {"rocks": {"formats": {"zip": {"link": self.LINK, "size": 5}}}}}
        found, missing = self.published(ke=self.entry(), po=zipped)
        self.assertEqual((missing, [f["size"] for f in found.values()]), ([], [7, 5]))
        self.assertEqual({f["id"] for f in found.values()}, {"b" * 25})

    def test_a_region_without_rocks_is_named(self):
        # 828 no entry, no link, no size, no source: each would leave a hole
        for bad in ({}, self.entry(download=""), self.entry(size=0), self.entry(source=None)):
            self.assertEqual(self.published(ke=self.entry(), po=bad)[1], ["po"])
        self.assertEqual(ROCKS.published({}, self.REGIONS, "sk"), ({}, ["ke", "po"]))
        self.assertEqual(ROCKS.published({}, self.REGIONS, "at"), ({}, []))

    def test_the_country_says_what_most_regions_say(self):
        # 828
        found = {n: {"slope": s, "source": d} for n, (s, d) in enumerate([(50, "a"), (40, "b"), (50, "b")])}
        self.assertEqual(ROCKS.facts(found), {"slope": 50, "source": "b"})
