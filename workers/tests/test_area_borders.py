import gzip
import io
import math
import os
import tempfile
import unittest
from contextlib import redirect_stderr
from unittest import mock

from load import needs, worker
from test_lift_landcover import pmtiles

# the base map's 8 px buffer at 512 px, in tile units
CUT = 64
# the area: x from 1000 to 3000 in tile (14, 0, 0), y from 1000 across the seam into (14, 0, 1)
TOP = f"POLYGON((1000 1000, 3000 1000, 3000 {4096 + CUT}, 1000 {4096 + CUT}, 1000 1000))"
BOTTOM = f"POLYGON((1000 {-CUT}, 3000 {-CUT}, 3000 2000, 1000 2000, 1000 {-CUT}))"


def tile(wkt):
    import mapbox_vector_tile as mvt

    return mvt.encode(
        [
            {
                "name": "park",
                "features": [{"geometry": wkt, "id": 7, "properties": {"class": "chránená_krajinná_oblasť"}}],
            },
            {
                "name": "landuse",
                "features": [
                    {"geometry": wkt, "id": 8, "properties": {"class": "military"}},
                    {"geometry": wkt, "id": 9, "properties": {"class": "residential"}},
                ],
            },
            {"name": "water", "features": [{"geometry": "POINT(5 5)", "properties": {"class": "lake"}}]},
        ],
        default_options={"y_coord_down": True},
    )


class ParkBorder(unittest.TestCase):
    @needs("pmtiles", "mapbox_vector_tile", "shapely")
    def setUp(self):
        import mapbox_vector_tile as mvt
        from pmtiles.reader import MmapSource, Reader

        border = worker("tiles/area-borders.py")
        path = os.path.join(tempfile.mkdtemp(), "r.pmtiles")
        pmtiles(path, {(14, 0, 0): tile(TOP), (14, 0, 1): tile(BOTTOM)})
        with mock.patch("sys.argv", ["area-borders.py", path]), redirect_stderr(io.StringIO()):
            self.assertEqual(border.main(), 0)
        with open(path, "rb") as f:
            self.top = mvt.decode(
                gzip.decompress(Reader(MmapSource(f)).get(14, 0, 0)), default_options={"y_coord_down": True}
            )

    def lines(self):
        from shapely.geometry import shape

        feats = self.top["park_border"]["features"]
        self.assertEqual([f["properties"] for f in feats], [{"class": "chránená_krajinná_oblasť"}])
        geom = shape(feats[0]["geometry"])
        return list(getattr(geom, "geoms", [geom]))

    # 564 the band along the polygon's cut edge striped the tile seam inside a park
    def test_the_cut_edge_at_the_tile_seam_is_no_border(self):
        for line in self.lines():
            for (_, y0), (_, y1) in zip(line.coords, line.coords[1:]):
                self.assertFalse(y0 == y1 and y0 > 4096, f"a segment along y={y0}")

    # 564 the band is offset to the right of the line, so the area must lie there
    def test_the_border_runs_clockwise_with_the_area_on_its_right(self):
        top_edge = [
            (a, b) for line in self.lines() for a, b in zip(line.coords, line.coords[1:]) if a[1] == b[1] == 1000
        ]
        self.assertTrue(top_edge)
        for (x0, _), (x1, _) in top_edge:
            self.assertLess(x0, x1, "eastward along the top: south, the inside, is on the right")

    # 564 a 22 px band needs the border beyond the 8 px buffer of the base map
    def test_the_border_reaches_past_the_base_maps_buffer(self):
        lowest = max(y for line in self.lines() for _, y in line.coords)
        self.assertGreater(lowest, 4096 + CUT, "it came from the tile below")
        self.assertLessEqual(lowest, 4096 + 32 * 8)

    def test_other_layers_stay(self):
        self.assertEqual(self.top["water"]["features"][0]["properties"], {"class": "lake"})
        self.assertIn("park", self.top)


if __name__ == "__main__":
    unittest.main()


class MilitaryBorder(unittest.TestCase):
    # 567 bug: Mapy's band inside a military area is up to 15 px, past the base map's 8 px buffer
    @needs("pmtiles", "mapbox_vector_tile", "shapely")
    def test_a_military_area_gets_its_border_and_a_town_none(self):
        import mapbox_vector_tile as mvt
        from pmtiles.reader import MmapSource, Reader
        from shapely.geometry import shape

        borders = worker("tiles/area-borders.py")
        path = os.path.join(tempfile.mkdtemp(), "r.pmtiles")
        pmtiles(path, {(14, 0, 0): tile(TOP), (14, 0, 1): tile(BOTTOM)})
        with mock.patch("sys.argv", ["area-borders.py", path]), redirect_stderr(io.StringIO()):
            self.assertEqual(borders.main(), 0)
        with open(path, "rb") as f:
            top = mvt.decode(
                gzip.decompress(Reader(MmapSource(f)).get(14, 0, 0)), default_options={"y_coord_down": True}
            )
        feats = top["military_border"]["features"]
        self.assertEqual([f["properties"] for f in feats], [{"class": "military"}])
        geom = shape(feats[0]["geometry"])
        lowest = max(y for line in getattr(geom, "geoms", [geom]) for _, y in line.coords)
        self.assertGreater(lowest, 4096 + CUT, "it came from the tile below")
        self.assertEqual(len(top["landuse"]["features"]), 2, "the land use itself stays")


class BorderClass(unittest.TestCase):
    # 709 713 CHKO Malé Karpaty came from Planetiler as `conservation` and lost its band;
    # the worker imports its tile libraries first, which the stdlib job lacks
    @needs("pmtiles", "mapbox_vector_tile", "shapely")
    def test_the_title_in_the_name_names_the_border(self):
        border = worker("tiles/area-borders.py")
        cases = [
            ("conservation", "Chránená krajinná oblasť Malé Karpaty", "chránená_krajinná_oblasť"),
            ("conservation", "CHKO Záhorie", "chránená_krajinná_oblasť"),
            ("conservation", "Chráněná krajinná oblast Pálava", "chráněná_krajinná_oblast"),
            ("conservation", "Park Krajobrazowy Beskidu Małego", "park_krajobrazowy"),
            ("national_park", "Ochranné pásmo národného parku Muránska planina", "ochranné_pásmo"),
            ("national_park", "Národný park Nízke Tatry", "national_park"),
            ("conservation", "Domica", "conservation"),
            ("conservation", "Chránená  krajinná   oblasť  Poľana", "chránená_krajinná_oblasť"),
            ("conservation", "Chránená krajinná oblasť", "conservation"),
            ("conservation", "CHKOvisko", "conservation"),
            ("conservation", "", "conservation"),
            ("conservation", None, "conservation"),
            ("Národná prírodná rezervácia", "Roštún", "Národná prírodná rezervácia"),
            (None, None, ""),
        ]
        for cls, name, want in cases:
            props = {k: v for k, v in (("class", cls), ("name", name)) if v is not None}
            with self.subTest(name=name):
                self.assertEqual(border.border_class(props), want)

    # 709 the archive's border line carries the title, so the style draws the CHKO band
    @needs("pmtiles", "mapbox_vector_tile", "shapely")
    def test_a_chko_from_planetiler_gets_its_title_on_the_border(self):
        import mapbox_vector_tile as mvt
        from pmtiles.reader import MmapSource, Reader

        def chko(wkt):
            return mvt.encode(
                [
                    {
                        "name": "park",
                        "features": [
                            {
                                "geometry": wkt,
                                "id": 7,
                                "properties": {
                                    "class": "conservation",
                                    "name": "Chránená krajinná oblasť Malé Karpaty",
                                    "name:de": "Landschaftsschutzgebiet Kleine Karpaten",
                                    "subclass": "nature_reserve",
                                },
                            }
                        ],
                    }
                ],
                default_options={"y_coord_down": True},
            )

        border = worker("tiles/area-borders.py")
        path = os.path.join(tempfile.mkdtemp(), "r.pmtiles")
        pmtiles(path, {(14, 0, 0): chko(TOP), (14, 0, 1): chko(BOTTOM)})
        with mock.patch("sys.argv", ["area-borders.py", path]), redirect_stderr(io.StringIO()):
            self.assertEqual(border.main(), 0)
        with open(path, "rb") as f:
            top = mvt.decode(gzip.decompress(Reader(MmapSource(f)).get(14, 0, 0)))
        karpaty = {
            "class": "chránená_krajinná_oblasť",
            "name": "Chránená krajinná oblasť Malé Karpaty",
            "name:de": "Landschaftsschutzgebiet Kleine Karpaten",
        }
        self.assertEqual(
            [f["properties"] for f in top["park_border"]["features"]],
            [karpaty, {**karpaty, "label": 1}],
        )

    # 711 713 the CHKO's name is written along its band, so the border carries the area's names
    @needs("pmtiles", "mapbox_vector_tile", "shapely")
    def test_the_border_keeps_only_the_class_and_the_names(self):
        border = worker("tiles/area-borders.py")
        cases = [
            (
                {"class": "conservation", "name": "Chránená krajinná oblasť Záhorie", "name:sk": "Záhorie"},
                {"class": "chránená_krajinná_oblasť", "name": "Chránená krajinná oblasť Záhorie", "name:sk": "Záhorie"},
            ),
            ({"class": "military", "subclass": "range", "rank": 3}, {"class": "military"}),
            ({"name_int": "X", "named": "y", "class": "national_park"}, {"class": "national_park"}),
            ({}, {"class": ""}),
        ]
        for props, want in cases:
            with self.subTest(props=props):
                self.assertEqual(border.border_properties(props), want)


def sharpest(lines, outward_only=False):
    """The largest turn, in degrees, between two segments of `lines`; or around the area only."""
    worst = 0
    for line in lines.geoms:
        c = list(line.coords)
        for (ax, ay), (bx, by), (cx, cy) in zip(c, c[1:], c[2:]):
            turn = (math.degrees(math.atan2(cy - by, cx - bx) - math.atan2(by - ay, bx - ax)) + 180) % 360 - 180
            # with the area on the right on screen, y down, a bend around it turns clockwise
            worst = max(worst, turn if outward_only else abs(turn))
    return worst


class NameLine(unittest.TestCase):
    # 711 713 a CHKO's name wasn't placed on its jagged border, past the label's maximum angle
    @needs("pmtiles", "mapbox_vector_tile", "shapely")
    def test_the_name_line_is_straighter_and_close_to_the_border(self):
        from shapely.geometry import Polygon

        border = worker("tiles/area-borders.py")
        teeth = [(x * 64, 2000 + (80 if x % 2 else 0)) for x in range(0, 64)]
        jagged = Polygon([(0, 4000), *teeth, (4032, 4000)])
        true, straight = (
            border.border(jagged, 4096, (0, 0, 0)),
            border.border(jagged, 4096, border.LABEL_SHAPE),
        )
        self.assertGreater(sharpest(true), 60)
        self.assertLess(sharpest(straight), 30, "the label's maximum angle")
        near = (border.LABEL_SHAPE[0] + border.LABEL_SHAPE[2]) * 4096 / border.TILE_PX
        self.assertLessEqual(straight.hausdorff_distance(true), near, "simplified, then corners cut")

    # 711 only a named park gets a name line; a military area and a nameless park don't
    @needs("pmtiles", "mapbox_vector_tile", "shapely")
    def test_only_a_named_park_gets_a_name_line(self):
        import mapbox_vector_tile as mvt
        from pmtiles.reader import MmapSource, Reader

        def areas(name):
            park = {"class": "national_park", **({"name": name} if name else {})}
            return mvt.encode(
                [
                    {"name": "park", "features": [{"geometry": TOP, "id": 3, "properties": park}]},
                    {
                        "name": "landuse",
                        "features": [
                            {"geometry": TOP, "id": 4, "properties": {"class": "military", "name": "Záhorie"}}
                        ],
                    },
                ],
                default_options={"y_coord_down": True},
            )

        border = worker("tiles/area-borders.py")
        for name, want in (("Národný park Muránska planina", [None, 1]), ("", [None]), (None, [None])):
            with self.subTest(name=name):
                path = os.path.join(tempfile.mkdtemp(), "r.pmtiles")
                pmtiles(path, {(14, 0, 0): areas(name)})
                with mock.patch("sys.argv", ["area-borders.py", path]), redirect_stderr(io.StringIO()):
                    self.assertEqual(border.main(), 0)
                with open(path, "rb") as f:
                    top = mvt.decode(gzip.decompress(Reader(MmapSource(f)).get(14, 0, 0)))
                parks = [f["properties"].get("label") for f in top["park_border"]["features"]]
                self.assertEqual(parks, want)
                military = [f["properties"] for f in top["military_border"]["features"]]
                self.assertEqual(military, [{"class": "military", "name": "Záhorie"}])


def folds(area, band_px=9):
    """Whether a `band_px` band inside `area` overlaps itself: some bend is tighter than it."""
    r = band_px * 4096 / 512
    return area.difference(area.buffer(-r, quad_segs=8).buffer(r, quad_segs=8)).area > 0.0002 * area.area


class BandShape(unittest.TestCase):
    # 715 bug: the band's translucent sides overlapped in a dark wedge where the border bent sharply
    @needs("shapely")
    def test_a_banded_area_bends_no_tighter_than_its_band_a_reserve_keeps_its_shape(self):
        from shapely.geometry import Polygon

        border = worker("tiles/area-borders.py")
        spiky = Polygon([(500, 500), (3500, 500), (3500, 3500), (2000, 1200), (500, 3500)])
        notch = Polygon([(500, 500), (3500, 500), (3500, 3500), (2000, 3500), (2000, 2000), (500, 2000)])
        for polygon in (spiky, notch):
            self.assertTrue(folds(polygon))
            for cls, kept in (
                ("chránená_krajinná_oblasť", False),
                ("national_park", False),
                ("prírodná_rezervácia", True),
            ):
                with self.subTest(cls=cls):
                    area = border.opened(polygon, 4096) if border.banded(cls) else polygon
                    self.assertEqual(folds(area), kept)
        inner_corner = Polygon([(2001, 2001), (2050, 2001), (2001, 2050)])
        self.assertTrue(border.opened(notch, 4096).contains(inner_corner), "the area keeps its inside")
        outer_corner = Polygon([(1999, 2001), (1990, 2001), (1999, 2010)])
        self.assertTrue(border.opened(notch, 4096).contains(outer_corner), "a bend into the area is rounded too")

    # 715 a straight border stays where it is, an area thinner than the band keeps its border
    @needs("shapely")
    def test_a_straight_side_stays_and_a_thin_area_keeps_its_border(self):
        from shapely.geometry import Polygon

        border = worker("tiles/area-borders.py")
        wide = Polygon([(-500, 1000), (5000, 1000), (5000, 5000), (-500, 5000)])
        band = border.border(border.opened(wide, 4096), 4096, (0, 0, 0))
        self.assertEqual({round(y) for line in band.geoms for _, y in line.coords}, {1000})
        thin = Polygon([(500, 1000), (3500, 1000), (3500, 1080), (500, 1080)])
        self.assertEqual(border.opened(thin, 4096), thin)
