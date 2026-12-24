import io
import os
import tempfile
import unittest
from unittest import mock

from load import worker

dmr5 = worker("drive/dmr5.py")
target = worker("dem/target.py")

AT = "1AustriaReleaseFolderXXXXXXXXXX"


def tile(n, path=None):
    name = f"ALS_DTM_CRS3035RES50000mN{n}E4600000.tif"
    return {"id": f"id{n}", "name": name, "path": path or name, "size": 9, "owned": True}


class Models(unittest.TestCase):
    def tearDown(self):
        dmr5.use_model("dmr5")

    def test_use_model_sets_the_crs(self):
        # 690 the cut reads BEV's tiles in EPSG:3035 and DMR 5.0 in EPSG:3046
        dmr5.use_model("bev")
        self.assertEqual((dmr5.SRC_EPSG, dmr5.cut.SRC_EPSG, dmr5.MODEL.key), (3035, 3035, "bev"))
        dmr5.use_model("dmr5")
        self.assertEqual((dmr5.SRC_EPSG, dmr5.cut.SRC_EPSG), (3046, 3046))

    def test_unknown_model(self):
        # 690 a typo is an error naming the models
        with self.assertRaises(SystemExit) as caught:
            dmr5.use_model("dmr6")
        self.assertIn("bev", str(caught.exception))

    def test_heights(self):
        # 690 BEV's orthometric heights pass through; DMR 5.0's ellipsoidal ones lose the geoid
        self.assertEqual(dmr5.MODELS["bev"].heights, "orthometric")
        self.assertEqual(dmr5.MODELS["dmr5"].heights, "ellipsoidal")
        self.assertIn("orthometric", dmr5.heights_label("none"))
        self.assertIn("EGM2008", dmr5.heights_label("egm2008"))
        self.assertIn("ellipsoidal", dmr5.heights_label("ellipsoid"))

    def test_asset_prefixes_differ(self):
        # 690 a range's Austrian cut-out must not take the Slovak one's name
        self.assertNotEqual(dmr5.MODELS["bev"].asset_prefix, dmr5.MODELS["dmr5"].asset_prefix)


class AustriaFiles(unittest.TestCase):
    def setUp(self):
        dmr5.use_model("bev")
        self.addCleanup(dmr5.use_model, "dmr5")

    def test_release_folder(self):
        # 690 the tiles are in the release's subfolder of Austria's LiDAR folder
        with (
            mock.patch.dict(os.environ, {"BEV_FOLDER": ""}),
            mock.patch.object(dmr5.folder, "find_folder", return_value=AT) as find,
        ):
            self.assertEqual(dmr5.tiles_folder(object()), AT)
        # 693 the folder path comes from the model's place, Austria's release under its folder
        self.assertEqual(find.call_args.args[1:], (dmr5.AUSTRIA_FOLDER, dmr5.AUSTRIA_RELEASE))

    def test_override(self):
        # 690 BEV_FOLDER points elsewhere without a lookup
        with (
            mock.patch.dict(os.environ, {"BEV_FOLDER": AT}),
            mock.patch.object(dmr5.folder, "find_folder") as find,
        ):
            self.assertEqual(dmr5.tiles_folder(object()), AT)
        find.assert_not_called()

    def test_no_release_folder(self):
        # 690 710 714 a release not copied yet stops the run with what to do
        with (
            mock.patch.dict(os.environ, {"BEV_FOLDER": ""}),
            mock.patch.object(dmr5.folder, "find_folder", return_value=None),
            self.assertRaises(SystemExit) as caught,
        ):
            dmr5.tiles_folder(object())
        self.assertIn("LiDAR and aerial import to Drive", str(caught.exception))

    def ids(self, files):
        with (
            mock.patch.object(dmr5, "tiles_folder", return_value=AT),
            mock.patch.object(dmr5.folder, "listing", return_value=(files, [])),
            mock.patch("sys.stdout", io.StringIO()) as out,
        ):
            return dmr5.tile_ids(object()), out.getvalue()

    def test_only_tiles_directly_in(self):
        # 690 BEV's tiles count; notes and a subfolder's copies don't
        other = {"id": "x", "name": "notes.txt", "path": "notes.txt", "size": 1, "owned": True}
        got, _ = self.ids([tile(1), tile(2), other, tile(3, path="old/" + tile(3)["name"])])
        self.assertEqual(sorted(got.values()), ["id1", "id2"])

    def test_fewer_than_all_warns(self):
        # 690 a half-copied Austria still builds, with a warning that places read as no data
        _, said = self.ids([tile(1)])
        self.assertIn("::warning::", said)

    def test_none_fails(self):
        # 690 a folder without one tile stops the run
        with self.assertRaises(SystemExit):
            self.ids([])

    def test_signed_out(self):
        # 690 Austria's tiles can't be listed anonymously
        with self.assertRaises(SystemExit):
            dmr5.tile_ids(None)

    def test_model_ids_follow_the_model(self):
        # 690 the shim serves BEV's tiles for bev and DMR 5.0's two files for dmr5
        with mock.patch.object(dmr5, "tile_ids", return_value={"a.tif": "A"}):
            self.assertEqual(dmr5.model_ids(object()), {"a.tif": "A"})
        dmr5.use_model("dmr5")
        with mock.patch.object(dmr5, "resolve_ids", return_value=("T", "O")):
            self.assertEqual(dmr5.model_ids(object()), {dmr5.TIF_NAME: "T", dmr5.OVR_NAME: "O"})
        with mock.patch.object(dmr5, "resolve_ids", return_value=("T", None)):
            self.assertEqual(dmr5.model_ids(object()), {dmr5.TIF_NAME: "T"})


class SourcePath(unittest.TestCase):
    def tearDown(self):
        dmr5.use_model("dmr5")

    def test_dmr5_one_file(self):
        # 690 DMR 5.0 is opened as its one file through the shim
        dmr5.use_model("dmr5")
        self.assertEqual(
            dmr5.source_path("http://127.0.0.1:1", {}, "w", {}), f"/vsicurl/http://127.0.0.1:1/{dmr5.TIF_NAME}"
        )

    def test_bev_mosaic(self):
        # 690 BEV's tiles are opened as one mosaic over every served tile
        dmr5.use_model("bev")
        with tempfile.TemporaryDirectory() as work, mock.patch.object(dmr5, "run") as run:
            path = dmr5.source_path("http://127.0.0.1:1", {"b.tif": 2, "a.tif": 1}, work, {})
        self.assertEqual(path, os.path.join(work, "bev.vrt"))
        cmd = run.call_args.args[0]
        self.assertEqual(cmd[:3], ["gdalbuildvrt", "-q", path])
        self.assertEqual(cmd[3:], ["/vsicurl/http://127.0.0.1:1/a.tif", "/vsicurl/http://127.0.0.1:1/b.tif"])


class Heights(unittest.TestCase):
    def test_none_keeps_heights(self):
        # 690 an orthometric model is warped without a vertical shift and without the ellipsoid warning
        dmr5.use_model("bev")
        self.addCleanup(dmr5.use_model, "dmr5")
        with (
            tempfile.TemporaryDirectory() as work,
            mock.patch.object(
                dmr5.cut, "run", side_effect=lambda cmd, *a, **k: cmd[0] == "gdalwarp" and open(cmd[-1], "wb").close()
            ) as run,
            mock.patch.object(dmr5.cut, "log") as log,
        ):
            dmr5.cut.to_wgs84(["a.tif"], os.path.join(work, "x.tif"), (16.0, 47.0, 16.1, 47.1), 1.0, work, {}, "none")
        warp = next(c.args[0] for c in run.call_args_list if c.args[0][0] == "gdalwarp")
        self.assertIn("EPSG:3035", warp)
        self.assertNotIn("ERROR_ON_MISSING_VERT_SHIFT=YES", warp)
        self.assertFalse(any("ellipsoidal" in str(c) for c in log.call_args_list))


class Target(unittest.TestCase):
    def test_bev_tiles(self):
        # 690 a region in Austria reads 5 m 1° tiles from dem-bev
        got = target.target("bev", "whole", (16.2, 48.1, 16.5, 48.3))
        self.assertEqual((got["form"], got["store"], got["assets"]), ("tiles", "dem-bev", "N48E016.tif"))

    def test_bev_cutout(self):
        # 690 a range in Austria is one 1 m cut-out bev-<range> in dem-bev-area
        got = target.target("bev", "vysoke_tatry", (20.0, 49.1, 20.3, 49.25))
        self.assertEqual((got["form"], got["store"], got["assets"]), ("area", "dem-bev-area", "bev-vysoke_tatry.tif"))

    def test_dmr5_unchanged(self):
        # 690 DMR 5.0's cut-outs keep their ugkk- names in dem-ugkk
        got = target.target("dmr5", "vysoke_tatry", (20.0, 49.1, 20.3, 49.25))
        self.assertEqual((got["store"], got["assets"]), ("dem-ugkk", "ugkk-vysoke_tatry.tif"))

    def test_env_overrides(self):
        # 690 BEV_STORE and BEV_AREA_STORE redirect a build to test stores
        with mock.patch.dict(os.environ, {"BEV_STORE": "t-bev", "BEV_AREA_STORE": "t-bev-area"}):
            self.assertEqual(target.target("bev", "whole", (16.2, 48.1, 16.5, 48.3))["store"], "t-bev")
            self.assertEqual(target.target("bev", "x", (16.2, 48.1, 16.5, 48.3))["store"], "t-bev-area")


class GridModels(unittest.TestCase):
    def tearDown(self):
        dmr5.use_model("dmr5")

    def test_czech_and_polish_grids(self):
        # 693 Czechia's and Poland's grids are tiled models in EPSG:3035 under the root, heights kept
        for key, prefix, parts, tiles in (
            ("dmr5g", "CZ_DMR5G_", ("Czech", "DMR5G 2 m grid"), 49),
            ("nmtpl", "PL_NMT_", ("Poland", "NMT 1 m grid"), 161),
        ):
            m = dmr5.MODELS[key]
            self.assertEqual((m.epsg, m.heights, m.tile_prefix, m.tiles), (3035, "orthometric", prefix, tiles))
            self.assertEqual(m.place, (dmr5.ROOT_ID, parts))

    def test_grid_names_match_the_converter(self):
        # 693 a model's prefix is the one Data · LiDAR and aerial import to Drive names its cells with
        czech = worker("drive/czech.py", name="drive_czech")
        poland = worker("drive/poland.py", name="drive_poland")
        self.assertTrue(czech.cell_names()[0].startswith(dmr5.MODELS["dmr5g"].tile_prefix))
        self.assertTrue(poland.cell_names()[0].startswith(dmr5.MODELS["nmtpl"].tile_prefix))
        self.assertEqual(len(czech.cell_names()), dmr5.MODELS["dmr5g"].tiles)
        self.assertEqual(len(poland.cell_names()), dmr5.MODELS["nmtpl"].tiles)

    def test_folder_walks_the_path(self):
        # 693 a grid's folder is found part by part below the root
        dmr5.use_model("dmr5g")
        with (
            mock.patch.dict(os.environ, {"DMR5G_FOLDER": ""}),
            mock.patch.object(dmr5.folder, "find_folder", side_effect=["CZ", "GRID"]) as find,
        ):
            self.assertEqual(dmr5.tiles_folder(object()), "GRID")
        self.assertEqual([c.args[1:] for c in find.call_args_list], [(dmr5.ROOT_ID, "Czech"), ("CZ", "DMR5G 2 m grid")])

    def test_grid_not_built_yet(self):
        # 693 710 714 a grid not built yet stops the run naming the workflow that builds it
        dmr5.use_model("nmtpl")
        with (
            mock.patch.dict(os.environ, {"NMTPL_FOLDER": ""}),
            mock.patch.object(dmr5.folder, "find_folder", side_effect=["PL", None]),
            self.assertRaises(SystemExit) as caught,
        ):
            dmr5.tiles_folder(object())
        self.assertIn("LiDAR and aerial import to Drive", str(caught.exception))

    def test_only_the_models_tiles(self):
        # 693 a folder's other tiles don't join the model's mosaic
        dmr5.use_model("dmr5g")
        files = [
            {"id": "c", "name": "CZ_DMR5G_CRS3035RES50000mN1E2.tif", "path": "CZ_DMR5G_CRS3035RES50000mN1E2.tif"},
            {"id": "a", "name": "ALS_DTM_CRS3035RES50000mN1E2.tif", "path": "ALS_DTM_CRS3035RES50000mN1E2.tif"},
        ]
        with (
            mock.patch.object(dmr5, "tiles_folder", return_value="F"),
            mock.patch.object(dmr5.folder, "listing", return_value=(files, [])),
            mock.patch("sys.stdout", io.StringIO()),
        ):
            self.assertEqual(list(dmr5.tile_ids(object()).values()), ["c"])

    def test_targets(self):
        # 693 each grid has its own tile store and cut-out store and name
        for key in ("dmr5g", "nmtpl"):
            tiles = target.target(key, "whole", (14.5, 50.0, 14.7, 50.1))
            cut = target.target(key, "krkonose", (15.5, 50.6, 15.8, 50.8))
            self.assertEqual(
                (tiles["store"], cut["store"], cut["assets"]), (f"dem-{key}", f"dem-{key}-area", f"{key}-krkonose.tif")
            )

    def test_italian_grid(self):
        # 705 Italy's grid is a tiled model under the root: the 13 cells italy.py (704) names IT_DTM_
        m = dmr5.MODELS["itdtm"]
        self.assertEqual((m.epsg, m.heights, m.tile_prefix, m.tiles), (3035, "orthometric", "IT_DTM_", 13))
        self.assertEqual((m.place, m.env), ((dmr5.ROOT_ID, ("Italy", "DTM 1 m grid")), "ITDTM_FOLDER"))

    def test_italian_targets(self):
        # 705 Italy's grid has its own stores, and a test store can stand in for each
        tiles = target.target("itdtm", "whole", (11.0, 46.0, 11.2, 46.1))
        cut = target.target("itdtm", "dolomiti", (11.7, 46.4, 11.9, 46.6))
        self.assertEqual(
            (tiles["store"], cut["store"], cut["assets"]), ("dem-itdtm", "dem-itdtm-area", "itdtm-dolomiti.tif")
        )
        with mock.patch.dict(os.environ, {"ITDTM_STORE": "t-it", "ITDTM_AREA_STORE": "t-it-area"}):
            self.assertEqual(target.target("itdtm", "whole", (11.0, 46.0, 11.2, 46.1))["store"], "t-it")
            self.assertEqual(target.target("itdtm", "x", (11.0, 46.0, 11.2, 46.1))["store"], "t-it-area")

    def test_italian_settings(self):
        # 705 the settings name the model's stores and credit both provinces
        meta = target.map_settings.dem_sources(None)["itdtm"]
        self.assertEqual((meta["store"], meta["store_area"], meta["cell_m_area"]), ("dem-itdtm", "dem-itdtm-area", 1))
        self.assertEqual(meta["credits"], ["itdtm_tn", "itdtm_bz"])

    def test_grids_of_france_norway_and_switzerland(self):
        # 762 each is a tiled model under the root, holding every cell its adapter names
        for key, prefix, place, env, adapter in (
            ("lidarhd", "FR_LIDARHD_", ("France", "LiDAR HD 1 m grid"), "LIDARHD_FOLDER", "france"),
            ("nodtm", "NO_DTM1_", ("Norway", "DTM1 1 m grid"), "NODTM_FOLDER", "norway"),
            ("alti3d", "CH_ALTI3D_", ("Switzerland", "swissALTI3D 1 m grid"), "ALTI3D_FOLDER", "swiss"),
        ):
            with self.subTest(key):
                m = dmr5.MODELS[key]
                names = worker(f"drive/{adapter}.py", name=f"drive_{adapter}").cell_names()
                self.assertEqual((m.epsg, m.heights, m.place, m.env), (3035, "orthometric", (dmr5.ROOT_ID, place), env))
                self.assertEqual((m.tile_prefix, m.tiles), (prefix, len(names)))
                self.assertTrue(all(n.startswith(prefix) for n in names))

    def test_targets_of_france_norway_and_switzerland(self):
        # 762 each has its own stores, which the settings name, and a test store can stand in
        for key, env in (("lidarhd", "LIDARHD"), ("nodtm", "NODTM"), ("alti3d", "ALTI3D")):
            with self.subTest(key):
                tiles = target.target(key, "whole", (6.0, 61.0, 6.2, 61.1))
                cut = target.target(key, "x", (6.0, 61.0, 6.2, 61.1))
                self.assertEqual((tiles["store"], cut["store"]), (f"dem-{key}", f"dem-{key}-area"))
                self.assertEqual(cut["assets"], f"{key}-x.tif")
                meta = target.map_settings.dem_sources(None)[key]
                self.assertEqual((meta["store"], meta["store_area"]), (tiles["store"], cut["store"]))
                self.assertEqual(meta["credits"], [key])
                with mock.patch.dict(os.environ, {f"{env}_STORE": "t", f"{env}_AREA_STORE": "t-area"}):
                    self.assertEqual(target.target(key, "whole", (6.0, 61.0, 6.2, 61.1))["store"], "t")
                    self.assertEqual(target.target(key, "x", (6.0, 61.0, 6.2, 61.1))["store"], "t-area")

    def test_bavarian_grid(self):
        # 783 a tiled model under the root with every cell its adapter names, and its own stores
        m = dmr5.MODELS["dedgm"]
        names = worker("drive/bavaria.py", name="drive_bavaria").cell_names()
        self.assertEqual(
            (m.epsg, m.heights, m.place, m.env),
            (3035, "orthometric", (dmr5.ROOT_ID, ("Germany", "DGM1 1 m grid")), "DEDGM_FOLDER"),
        )
        self.assertEqual((m.tile_prefix, m.tiles), ("DE_DGM1_", len(names)))
        tiles = target.target("dedgm", "whole", (10.9, 47.4, 11.1, 47.5))
        cut = target.target("dedgm", "x", (10.9, 47.4, 11.1, 47.5))
        self.assertEqual((tiles["store"], cut["store"], cut["assets"]), ("dem-dedgm", "dem-dedgm-area", "dedgm-x.tif"))
        meta = target.map_settings.dem_sources(None)["dedgm"]
        self.assertEqual(
            (meta["store"], meta["store_area"], meta["credits"]), ("dem-dedgm", "dem-dedgm-area", ["dedgm"])
        )
        with mock.patch.dict(os.environ, {"DEDGM_STORE": "t", "DEDGM_AREA_STORE": "t-area"}):
            self.assertEqual(target.target("dedgm", "whole", (10.9, 47.4, 11.1, 47.5))["store"], "t")
            self.assertEqual(target.target("dedgm", "x", (10.9, 47.4, 11.1, 47.5))["store"], "t-area")

    def test_new_zealand_targets(self):
        # 784 new zealand's sheets have their own stores, which the settings name and credit
        tiles = target.target("nzdem", "whole", (170.0, -43.6, 170.2, -43.5))
        cut = target.target("nzdem", "x", (170.0, -43.6, 170.2, -43.5))
        self.assertEqual((tiles["store"], cut["store"], cut["assets"]), ("dem-nzdem", "dem-nzdem-area", "nzdem-x.tif"))
        meta = target.map_settings.dem_sources(None)["nzdem"]
        self.assertEqual(
            (meta["store"], meta["store_area"], meta["credits"]), ("dem-nzdem", "dem-nzdem-area", ["nzdem"])
        )
        with mock.patch.dict(os.environ, {"NZDEM_STORE": "t", "NZDEM_AREA_STORE": "t-area"}):
            self.assertEqual(target.target("nzdem", "whole", (170.0, -43.6, 170.2, -43.5))["store"], "t")
            self.assertEqual(target.target("nzdem", "x", (170.0, -43.6, 170.2, -43.5))["store"], "t-area")

    def test_canadian_targets(self):
        # 785 canada's grid has its own stores, which the settings name and credit
        box = (-117.3, 51.2, -117.1, 51.3)
        tiles, cut = target.target("cahrdem", "whole", box), target.target("cahrdem", "x", box)
        self.assertEqual(
            (tiles["store"], cut["store"], cut["assets"]), ("dem-cahrdem", "dem-cahrdem-area", "cahrdem-x.tif")
        )
        meta = target.map_settings.dem_sources(None)["cahrdem"]
        self.assertEqual(
            (meta["store"], meta["store_area"], meta["credits"]), ("dem-cahrdem", "dem-cahrdem-area", ["cahrdem"])
        )
        with mock.patch.dict(os.environ, {"CAHRDEM_STORE": "t", "CAHRDEM_AREA_STORE": "t-area"}):
            self.assertEqual(
                (target.target("cahrdem", "whole", box)["store"], target.target("cahrdem", "x", box)["store"]),
                ("t", "t-area"),
            )

    def test_us_targets(self):
        # 788 the usa's grid has its own stores, which the settings name and credit
        box = (-106.1, 39.4, -105.9, 39.5)
        tiles, cut = target.target("us3dep", "whole", box), target.target("us3dep", "x", box)
        self.assertEqual(
            (tiles["store"], cut["store"], cut["assets"]), ("dem-us3dep", "dem-us3dep-area", "us3dep-x.tif")
        )
        meta = target.map_settings.dem_sources(None)["us3dep"]
        self.assertEqual(
            (meta["store"], meta["store_area"], meta["credits"]), ("dem-us3dep", "dem-us3dep-area", ["us3dep"])
        )
        with mock.patch.dict(os.environ, {"US3DEP_STORE": "t", "US3DEP_AREA_STORE": "t-area"}):
            self.assertEqual(
                (target.target("us3dep", "whole", box)["store"], target.target("us3dep", "x", box)["store"]),
                ("t", "t-area"),
            )


if __name__ == "__main__":
    unittest.main()
