import io
import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from contextlib import redirect_stdout
from unittest import mock

from load import WORKERS, needs, needs_cmd, worker

ROOT = os.path.dirname(WORKERS)
plan = worker("mountain/plan.py")
manifest = worker("mountain/manifest.py")
outline = worker("mountain/outline.py")
names = worker("deploy/names.py")
catalog = worker("deploy/catalog.py")

CLEAR = {
    k: ""
    for k in ("REGION_KEY", "AREA_KEY", "CUSTOM_PBF_URL", "CUSTOM_NAME", "TEST_KM2", "MAP_LAYERS", "MOUNTAIN_COUNTRY")
}


def env(**kw):
    return mock.patch.dict(os.environ, {**CLEAR, **kw})


def registry(name):
    """`regions`, `areas` or `mountains` of the settings, as the old files held them."""
    return getattr(worker("lib/map_settings.py"), name)()


class Registry(unittest.TestCase):
    def test_every_mountain_has_a_country_and_a_cut_out(self):
        areas, regions = registry("areas"), registry("regions")
        for key, entry in registry("mountains").items():
            if key.startswith("_"):
                continue
            self.assertEqual(regions[entry["country"]]["admin_level"], 2, key)
            self.assertIn(entry["area"], areas, key)

    def test_the_form_offers_every_mountain(self):
        import yaml

        with open(os.path.join(ROOT, ".github", "workflows", "mountain.yml")) as f:
            flow = yaml.safe_load(f)
        on = flow.get("on") or flow.get(True)
        offered = on["workflow_dispatch"]["inputs"]["mountain"]["options"]
        known = [k for k in registry("mountains") if not k.startswith("_")]
        # 479 every range, then `all`
        self.assertEqual(offered[-1], "all")
        self.assertEqual(sorted(offered[:-1]), sorted(known))

    def test_all_starts_every_range_with_the_form(self):
        # 479 `all` builds what each range by hand would, none left out
        self.assertEqual(plan.ranges(), [k for k in registry("mountains") if not k.startswith("_")])
        with open(os.path.join(WORKERS, "mountain", "all.sh")) as f:
            script = f.read()
        for field in ("mountain", "rebuild", "test"):
            self.assertIn(f"-f {field}=", script)

    def test_all_runs_no_build_job_itself(self):
        # 479 the fan-out run must not build a range of its own
        import yaml

        with open(os.path.join(ROOT, ".github", "workflows", "mountain.yml")) as f:
            jobs = yaml.safe_load(f)["jobs"]
        self.assertIn("inputs.mountain == 'all'", jobs["all"]["if"])
        self.assertIn("inputs.mountain != 'all'", jobs["plan"]["if"])
        for name, job in jobs.items():
            if name not in ("settings", "all", "plan"):
                self.assertIn("plan", job.get("needs") or [], name)

    def test_the_range_build_makes_and_publishes_settlements(self):
        # 501 built from the range's PBF, clipped to it, and named to the packer
        import yaml

        with open(os.path.join(ROOT, ".github", "workflows", "mountain.yml")) as f:
            jobs = yaml.safe_load(f)["jobs"]
        job = jobs["settlements"]
        self.assertEqual(job["uses"], "./.github/workflows/buildings.yml")
        self.assertEqual(job["needs"], ["plan", "osm"])
        self.assertEqual(job["with"]["region_clip"], "${{ 'true' }}")
        self.assertIn("opt_buildings_maxzoom", jobs["plan"]["outputs"])
        for name in ("publish", "apple-archive"):
            with self.subTest(job=name):
                self.assertIn("settlements", jobs[name]["needs"])
                self.assertIn("needs.settlements.outputs.enabled", jobs[name]["env"]["BUILDINGS_ENABLED"])
        self.assertIn("needs.settlements.result == 'success'", jobs["publish"]["if"])
        self.assertIn("settlements", names.MOUNTAIN_PACKAGES)

    def test_the_range_build_makes_and_publishes_its_trails(self):
        # 504 built from the range's PBF, clipped to it, and waited for by both packers
        import yaml

        with open(os.path.join(ROOT, ".github", "workflows", "mountain.yml")) as f:
            jobs = yaml.safe_load(f)["jobs"]
        steps = {s["name"]: s for s in jobs["trails"]["steps"]}
        build = steps["Trails from OSM relations → PMTiles"]
        self.assertEqual(build["run"], "workers/trails/build.sh")
        self.assertEqual(build["env"]["OPT_REGION_CLIP"], "true")
        self.assertEqual(jobs["trails"]["needs"], ["plan", "osm"])
        for name in ("publish", "apple-archive"):
            with self.subTest(job=name):
                self.assertIn("trails", jobs[name]["needs"])
        self.assertIn("needs.trails.result == 'success'", jobs["publish"]["if"])
        self.assertIn("trails", names.MOUNTAIN_PACKAGES)
        self.assertFalse(hasattr(names, "MOUNTAIN_RETIRED"), "trails are no longer retired")

    def test_a_range_has_contours_every_five_metres(self):
        opts = worker("plan/options.py")
        settings, regions = opts.load_settings(), registry("regions")
        for key in registry("mountains"):
            if key.startswith("_"):
                continue
            got, _ = opts.resolve(settings, regions, mountain=key)
            self.assertEqual((got["contour_interval"], got["contour_source"]), ("5", "dmr5"), key)

    def test_only_the_high_tatras_take_photos_to_z18(self):
        opts = worker("plan/options.py")
        settings, regions = opts.load_settings(), registry("regions")
        for key in registry("mountains"):
            if key.startswith("_"):
                continue
            got, _ = opts.resolve(settings, regions, mountain=key)
            self.assertEqual(got["aerial_maxzoom"], "18" if key == "vysoke_tatry" else "", key)

    def test_exaggeration_is_the_styles(self):
        with open(os.path.join(ROOT, "poc", "web", "themes.js"), encoding="utf-8") as f:
            found = re.search(r"DEFAULT_TERRAIN_EXAGGERATION = ([\d.]+)", f.read())
        self.assertEqual(float(found.group(1)), manifest.TERRAIN_EXAGGERATION)


class Plan(unittest.TestCase):
    def test_a_range_resolves_to_its_country_and_cut_out(self):
        got = plan.plan("vysoke_tatry")
        self.assertEqual(
            (got["key"], got["country"], got["area"], got["area_key"]),
            ("vysoke_tatry", "slovensko", "vysoke_tatry", "vysoke_tatry"),
        )
        self.assertEqual(got["name"], "Vysoké Tatry")
        self.assertEqual(got["bbox"], "19.9,49.09,20.32,49.32")
        self.assertEqual(got["bboxkey"], "19_9_49_09_20_32_49_32")

    def test_a_test_never_shares_keys_with_the_real_one(self):
        got = plan.plan("vysoke_tatry", test_km2=4)
        self.assertEqual((got["key"], got["area_key"]), ("vysoke_tatry_test4", "vysoke_tatry_test4"))
        self.assertEqual(names.strip_test(got["key"]), "vysoke_tatry")
        self.assertLess(float(got["km2"]), 5)

    def test_unknown_range(self):
        with self.assertRaises(SystemExit):
            plan.plan("alpy")

    def test_outline_is_the_bbox(self):
        ring = plan.outline([1, 2, 3, 4])["features"][0]["geometry"]["coordinates"][0]
        self.assertEqual(ring, [[1, 2], [3, 2], [3, 4], [1, 4], [1, 2]])

    def test_poly_closes_the_bbox_for_osmium(self):
        lines = plan.poly(plan.outline([1, 2, 3, 4])).splitlines()
        self.assertEqual(lines[:2], ["mountain", "1"])
        self.assertEqual(lines[2].split(), lines[6].split())
        self.assertEqual(lines[-2:], ["END", "END"])

    def test_poly_marks_a_hole(self):
        square = [[0, 0], [4, 0], [4, 4], [0, 4], [0, 0]]
        hole = [[1, 1], [2, 1], [2, 2], [1, 1]]
        fc = {"features": [{"geometry": {"type": "Polygon", "coordinates": [square, hole]}}]}
        lines = plan.poly(fc).splitlines()
        self.assertIn("!2", lines)

    def test_the_high_tatras_follow_their_microregions(self):
        # 665 the avalanche micro-regions, no longer TANAP
        drawn = plan.shape("vysoke_tatry", [19.9, 49.09, 20.32, 49.32])
        rings = plan.rings(drawn)
        self.assertEqual([hole for _, hole in rings], [False])
        self.assertGreater(len(rings[0][0]), 100, "the micro-regions' edge, not the box's four corners")
        lons = [x for x, _ in rings[0][0]]
        lats = [y for _, y in rings[0][0]]
        self.assertTrue(
            19.9 <= min(lons) and max(lons) <= 20.32 and 49.09 <= min(lats) and max(lats) <= 49.32, "inside the box"
        )

    def test_an_outline_has_a_key_of_its_own(self):
        got = plan.plan("vysoke_tatry")
        self.assertTrue(got["shapekey"].startswith(got["bboxkey"] + "_o"))
        # 665 veľká fatra has its micro-region now; slovenský raj keeps its box
        self.assertEqual(plan.plan("slovensky_raj")["shapekey"], plan.plan("slovensky_raj")["bboxkey"])
        self.assertEqual(
            plan.plan("vysoke_tatry", test_km2=4)["shapekey"],
            plan.plan("vysoke_tatry", test_km2=4)["bboxkey"],
            "a test square is a box",
        )

    def test_the_high_tatras_end_where_the_lidar_does(self):
        got = plan.plan("vysoke_tatry")
        self.assertEqual(got["countries"], "SK")
        self.assertEqual(
            got["osm"].split(), ["https://download.openstreetmap.fr/extracts/europe/slovakia-latest.osm.pbf"]
        )
        rings = plan.rings(plan.shape("vysoke_tatry", [19.9, 49.09, 20.32, 49.32]))
        lats_at_morskie_oko = [y for x, y in rings[0][0] if abs(x - 20.071) < 0.01]
        self.assertTrue(
            lats_at_morskie_oko and max(lats_at_morskie_oko) < 49.195,
            "the border runs south of Morskie Oko, so the range does too",
        )

    def test_every_range_crossing_the_border_has_an_outline(self):
        for key in ("vysoke_tatry", "zapadne_tatry", "pieniny"):
            self.assertIsNotNone(plan.outline_file(key), key)
        # 665 veľká fatra has its micro-region now; slovenský raj keeps its box
        self.assertIsNone(plan.outline_file("slovensky_raj"), "wholly in Slovakia, its box")

    def test_the_tatras_ranges_are_cut_to_their_outlines(self):
        # 655 testflight abvy: boxes of belianske, západné and nízke tatry lay as rectangles over vysoké
        # 665 západné and nízke tatry's boxes grew to hold their micro-regions
        boxes = {
            "belianske_tatry": [20.18, 49.19, 20.38, 49.3],
            "zapadne_tatry": [19.55, 49.1, 20.02, 49.32],
            "nizke_tatry": [19.05, 48.79, 20.25, 49.08],
        }
        for key, bbox in boxes.items():
            self.assertIsNotNone(plan.outline_file(key), key)
            self.assertNotEqual(plan.plan(key)["shapekey"], plan.plan(key)["bboxkey"], key)
            lons = [x for ring in plan.rings(plan.shape(key, bbox)) for x, _ in ring[0]]
            self.assertTrue(bbox[0] <= min(lons) and max(lons) <= bbox[2], f"{key} inside its box")

    def test_a_range_without_extracts_takes_its_countrys(self):
        mountains = {"x": {"country": "slovensko", "area": "pieniny"}}
        self.assertEqual(
            plan.plan("x", mountains=mountains)["osm"],
            "https://download.openstreetmap.fr/extracts/europe/slovakia-latest.osm.pbf",
        )

    def test_every_range_names_its_countries_and_extracts(self):
        for key, entry in registry("mountains").items():
            if key.startswith("_"):
                continue
            self.assertIn("SK", entry["countries"], key)
            self.assertEqual(len(entry["osm"]), len(entry["countries"]), key)


class Manifest(unittest.TestCase):
    def site(self, *kinds):
        site = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, site)
        os.makedirs(os.path.join(site, "tiles"))
        for kind in kinds:
            open(os.path.join(site, "tiles", f"vysoke_tatry-{kind}.pmtiles"), "wb").close()
        return site

    def test_says_what_the_layers_really_are(self):
        site = self.site("contours", "rocks", "terrain")
        with env(
            REGION_KEY="vysoke_tatry",
            AREA_BBOX="19.9,49.09,20.32,49.25",
            CONTOUR_INTERVAL="2.5",
            CONTOURS_MAXZOOM="16",
            ROCKS_MAXZOOM="16",
            ROCK_SLOPE="50",
            ROCKS_SOURCE="dmr5",
            CONTOURS_SOURCE="dmr5",
            TERRAIN_MAXZOOM="16",
            TERRAIN_SOURCE="dmr5",
            MOUNTAIN_NAME="Vysoké Tatry",
        ):
            got = manifest.manifest(site)
        reg = got["regions"]["vysoke_tatry"]
        self.assertEqual(reg["contour_interval"], 2.5)
        self.assertEqual(reg["bbox"], [19.9, 49.09, 20.32, 49.25])
        self.assertEqual(reg["contours"], "tiles/vysoke_tatry-contours.pmtiles")
        self.assertEqual(
            (got["dem"], got["dem_maxzoom"], got["terrain_3d"]), ("tiles/vysoke_tatry-terrain.pmtiles", 16, True)
        )
        self.assertEqual(catalog.tiles_paths(got, reg)["terrain"], "tiles/vysoke_tatry-terrain.pmtiles")
        self.assertIsNone(got["dem_plane"], "an empty archive has no plane")

    def test_borders_and_nature_are_the_boundaries_package(self):
        site = self.site("range-boundaries")
        with env(REGION_KEY="vysoke_tatry", AREA_BBOX="19.9,49.09,20.32,49.32", BOUNDARIES_MAXZOOM="14"):
            got = manifest.manifest(site)
        reg = got["regions"]["vysoke_tatry"]
        self.assertEqual(
            (reg["boundaries"], reg["boundaries_maxzoom"]), ("tiles/vysoke_tatry-range-boundaries.pmtiles", 14)
        )
        self.assertEqual(catalog.tiles_paths(got, reg)["boundaries"], "tiles/vysoke_tatry-range-boundaries.pmtiles")

    def test_the_app_gets_the_outline(self):
        site = self.site("terrain")
        with env(REGION_KEY="vysoke_tatry", AREA_BBOX="19.9,49.09,20.32,49.32"):
            reg = manifest.manifest(site)["regions"]["vysoke_tatry"]
        self.assertEqual(len(reg["outline"]), 1, "one polygon")
        self.assertGreater(len(reg["outline"][0][0]), 100)
        # 665 veľká fatra has its micro-region now; slovenský raj keeps its box
        with env(REGION_KEY="slovensky_raj", AREA_BBOX="20.2,48.85,20.55,49.0"):
            self.assertNotIn("outline", manifest.manifest(site)["regions"]["slovensky_raj"])

    def test_roads_paths_and_photos(self):
        site = self.site("transport", "paths")
        with open(os.path.join(site, "tiles", "vysoke_tatry-aerial_summer.pmtiles"), "wb") as f:
            f.write(b"PMTiles\x03" + bytes(92) + bytes([8, 17]))
        open(os.path.join(site, "tiles", "vysoke_tatry-roadsigns.png"), "wb").close()
        open(os.path.join(site, "tiles", "vysoke_tatry-regulations.json"), "wb").close()
        for kind in ("trails", "water", "points"):
            open(os.path.join(site, "tiles", f"vysoke_tatry-{kind}.pmtiles"), "wb").close()
        with env(
            REGION_KEY="vysoke_tatry",
            AREA_BBOX="1,2,3,4",
            TRANSPORT_MAXZOOM="14",
            COUNTRIES="SK,PL",
            WATER_MAXZOOM="14",
            AERIAL_SUMMER_SOURCE="ofmozaika_sk",
            AERIAL_WINTER_SOURCE="nobody",
        ):
            reg = manifest.manifest(site)["regions"]["vysoke_tatry"]
        # 504 a range carries its waymarked trails again; it has no base map to hold them
        self.assertEqual((reg["trails"], reg["trails_maxzoom"]), ("tiles/vysoke_tatry-trails.pmtiles", 14))
        self.assertEqual((reg["water"], reg["water_maxzoom"]), ("tiles/vysoke_tatry-water.pmtiles", 14))
        self.assertEqual((reg["points"], reg["points_maxzoom"]), ("tiles/vysoke_tatry-points.pmtiles", 15))
        self.assertEqual(reg["countries"], ["SK", "PL"])
        self.assertEqual((reg["transport"], reg["paths_maxzoom"]), ("tiles/vysoke_tatry-transport.pmtiles", 14))
        self.assertEqual(reg["road_sign_sprite"], ["tiles/vysoke_tatry-roadsigns.png"])
        self.assertEqual(reg["regulations"], "tiles/vysoke_tatry-regulations.json")
        self.assertEqual(
            (reg["aerial_summer"], reg["aerial_summer_maxzoom"], reg["aerial_summer_source"]),
            ("tiles/vysoke_tatry-aerial_summer.pmtiles", 17, "ofmozaika_sk"),
        )
        self.assertNotIn("aerial_winter", reg)
        self.assertNotIn("aerial_winter_source", reg, "no photos, so no source to credit")
        self.assertEqual(catalog.region_models({}, reg)["aerial_summer"], "ofmozaika_sk")

    def test_settlements_are_the_buildings_file(self):
        # 501 a range carries its buildings and place names
        site = self.site("buildings")
        with env(REGION_KEY="vysoke_tatry", AREA_BBOX="1,2,3,4", BUILDINGS_MAXZOOM="14"):
            got = manifest.manifest(site)
            with redirect_stdout(io.StringIO()):
                self.assertEqual(manifest.main([site]), 0, "settlements alone are a package")
        reg = got["regions"]["vysoke_tatry"]
        self.assertEqual((reg["buildings"], reg["buildings_maxzoom"]), ("tiles/vysoke_tatry-buildings.pmtiles", 14))
        self.assertEqual(catalog.tiles_paths(got, reg)["buildings"], "tiles/vysoke_tatry-buildings.pmtiles")

    def test_a_missing_layer_is_left_out(self):
        site = self.site("contours")
        with env(REGION_KEY="vysoke_tatry", AREA_BBOX="1,2,3,4", CONTOUR_INTERVAL="5"):
            got = manifest.manifest(site)
        self.assertNotIn("rocks", got["regions"]["vysoke_tatry"])
        self.assertNotIn("dem", got)
        self.assertEqual(got["regions"]["vysoke_tatry"]["contour_interval"], 5)

    def test_nothing_to_package_fails(self):
        site = self.site()
        with (
            env(REGION_KEY="vysoke_tatry", AREA_BBOX="1,2,3,4"),
            redirect_stdout(io.StringIO()),
            self.assertRaises(SystemExit),
        ):
            manifest.main([site])


class Names(unittest.TestCase):
    def test_drive_folder_is_in_the_mountains_category(self):
        with env(REGION_KEY="vysoke_tatry", AREA_KEY="whole", MOUNTAIN_COUNTRY="slovensko"):
            self.assertEqual(names.drive_path({}), ["mountains", "vysoke_tatry"])
            self.assertEqual(names.file_name("contours"), "vysoke_tatry-contours.zip")

    def test_a_test_gets_its_own_node(self):
        with env(REGION_KEY="vysoke_tatry_test4", AREA_KEY="whole", TEST_KM2="4", MOUNTAIN_COUNTRY="slovensko"):
            parts = names.drive_path({})
            self.assertEqual(parts, ["mountains", "vysoke_tatry"])
            self.assertEqual(names.catalog_path(parts)[-1], "vysoke_tatry_test4km2")
            self.assertEqual(names.file_name("rocks"), "vysoke_tatry-test4km2-rocks.zip")

    def test_a_region_is_untouched(self):
        with env(REGION_KEY="presovsky", AREA_KEY="whole"):
            self.assertEqual(names.drive_path({"presovsky": {"country": "slovensko"}}), ["slovensko", "presovsky"])


class Catalog(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp)
        self.path = os.path.join(self.tmp, "maps.json")
        self.regions = registry("regions")
        with open(self.path, "w") as f:
            json.dump({"slovensko": {"name": "Slovakia", "regions": {"presovsky": {"maps": {}}}}}, f)

    def write(self, parts, man, uploaded, **kw):
        with redirect_stdout(io.StringIO()):
            catalog.write_catalog(self.path, parts, self.regions, uploaded, man, owns=[k for k, *_ in uploaded], **kw)
        with open(self.path) as f:
            return json.load(f)

    def mountain(self):
        man = {
            "default_region": "vysoke_tatry",
            "dem": "tiles/vysoke_tatry-terrain.pmtiles",
            "dem_maxzoom": 16,
            "dem_source": "dmr5",
            "regions": {
                "vysoke_tatry": {
                    "bbox": [19.9, 49.09, 20.32, 49.25],
                    "contours": "tiles/vysoke_tatry-contours.pmtiles",
                    "contours_maxzoom": 16,
                    "contour_interval": 2.5,
                }
            },
        }
        uploaded = [
            ("contours", "vysoke_tatry-contours.zip", 10, "id1", "zip", "a" * 64),
            ("terrain", "vysoke_tatry-terrain.zip", 20, "id2", "zip", "b" * 64),
        ]
        with env(MOUNTAIN_COUNTRY="slovensko"):
            return self.write(["mountains", "vysoke_tatry"], man, uploaded)

    def test_a_mountain_sits_in_its_own_category(self):
        data = self.mountain()
        self.assertEqual((data["mountains"]["id"], data["mountains"]["name"]), ("mountains", "Mountains"))
        node = data["mountains"]["ranges"]["vysoke_tatry"]
        self.assertEqual((node["id"], node["name"]), ("mountains-vysoke_tatry", "Vysoké Tatry"))
        self.assertEqual((node["country"], node["drive"]), ("slovensko", "mountains/vysoke_tatry"))
        self.assertNotIn("mountains", data["slovensko"])
        self.assertEqual(node["contour_interval"], 2.5)
        self.assertEqual(node["terrain_maxzoom"], 16)
        self.assertEqual(sorted(node["maps"]), ["contours", "terrain"])
        self.assertNotIn("area_bbox", node)
        self.assertNotIn("vysoke_tatry", data["slovensko"]["regions"])

    def test_a_country_build_keeps_its_mountains(self):
        self.mountain()
        man = {"default_region": "slovensko", "regions": {"slovensko": {"bbox": [16, 47, 23, 50]}}}
        data = self.write(["slovensko"], man, [("", "slovensko.zip", 5, "id3", "zip", "c" * 64)])
        self.assertIn("vysoke_tatry", data["mountains"]["ranges"])
        self.assertIn("presovsky", data["slovensko"]["regions"])

    def test_a_mountain_under_its_country_moves_to_the_category(self):
        with open(self.path, "w") as f:
            json.dump(
                {
                    "slovensko": {
                        "name": "Slovakia",
                        "regions": {},
                        "mountains": {"pieniny": {"name": "Pieniny", "maps": {}}},
                    }
                },
                f,
            )
        data = self.mountain()
        self.assertEqual(sorted(data["mountains"]["ranges"]), ["pieniny", "vysoke_tatry"])
        self.assertEqual(data["mountains"]["ranges"]["pieniny"]["country"], "slovensko")
        self.assertNotIn("mountains", data["slovensko"])


class Publish(unittest.TestCase):
    def test_a_mountain_publishes_its_layers_and_no_base_map(self):
        site = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, site)
        os.makedirs(os.path.join(site, "tiles"))
        # 490 ski and the range's boundaries were built, then left out of the publish
        # 501 settlements are published too
        for kind in (
            "contours",
            "rocks",
            "terrain",
            "transport",
            "paths",
            "trails",
            "water",
            "points",
            "aerial_summer",
            "ski",
            "range-boundaries",
            "buildings",
        ):
            with open(os.path.join(site, "tiles", f"vysoke_tatry-{kind}.pmtiles"), "wb") as f:
                f.write(b"x")
        with open(os.path.join(site, "tiles", "manifest.json"), "w") as f:
            json.dump({"default_region": "vysoke_tatry", "regions": {"vysoke_tatry": {}}}, f)
        run = subprocess.run(
            ["python3", os.path.join(WORKERS, "deploy", "publish-map.py"), f"--site={site}", "--maps=", "--dry-run"],
            capture_output=True,
            text=True,
            env={
                **os.environ,
                **CLEAR,
                "REGION_KEY": "vysoke_tatry",
                "AREA_KEY": "whole",
                "MOUNTAIN_COUNTRY": "slovensko",
            },
        )
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
        listed = re.findall(r"^\s+(vysoke_tatry\S*\.zip) .* \d+ files", run.stdout, re.M)
        self.assertIn("vysoke_tatry-aerial_winter.zip", run.stdout)
        self.assertEqual(
            sorted(listed),
            [
                "vysoke_tatry-aerial_summer.zip",
                "vysoke_tatry-boundaries.zip",
                "vysoke_tatry-contours.zip",
                "vysoke_tatry-paths.zip",
                "vysoke_tatry-points.zip",
                "vysoke_tatry-roads.zip",
                "vysoke_tatry-rocks.zip",
                "vysoke_tatry-settlements.zip",
                "vysoke_tatry-ski.zip",
                "vysoke_tatry-terrain.zip",
                "vysoke_tatry-trails.zip",
                "vysoke_tatry-water.zip",
            ],
        )
        # 504 the trails are published again, not deleted as a retired package
        self.assertNotRegex(run.stdout, r"vysoke_tatry-trails\.zip .* NOT IN THIS BUILD")
        self.assertIn("mountains/vysoke_tatry", run.stdout)


OSM = """<?xml version='1.0' encoding='UTF-8'?>
<osm version="0.6" generator="test">
{}
</osm>
"""
NODE = '<node id="{}" version="{}" timestamp="2026-01-01T00:00:00Z" lat="{}" lon="{}"/>'


@needs_cmd("osmium", "curl")
class Extracts(unittest.TestCase):
    def extract(self, folder, name, nodes):
        xml = os.path.join(folder, name + ".osm")
        with open(xml, "w") as f:
            f.write(
                OSM.format("\n".join(NODE.format(i, v, lat, lon) for i, lat, lon, v in ((n + (1,))[:4] for n in nodes)))
            )
        pbf = os.path.join(folder, name + ".osm.pbf")
        subprocess.run(["osmium", "cat", "-o", pbf, xml], check=True)
        return "file://" + pbf

    def test_extracts_are_cut_to_the_box_and_merged_once(self):
        work = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, work)
        # node 2 lies on the border and is in both countries' extracts
        sk = self.extract(work, "sk", [(1, 49.15, 20.1), (2, 49.2, 20.1), (5, 48.0, 20.1)])
        pl = self.extract(work, "pl", [(2, 49.2, 20.1), (3, 49.3, 20.0)])
        run = subprocess.run(
            ["bash", os.path.join(WORKERS, "mountain", "pbf.sh")],
            cwd=work,
            capture_output=True,
            text=True,
            env={**os.environ, "OSM_URLS": f"{sk} {pl}", "MOUNTAIN_BBOX": "19.9,49.09,20.32,49.32"},
        )
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
        ids = subprocess.run(
            ["osmium", "cat", "-f", "opl", os.path.join(work, "data", "region.osm.pbf")],
            capture_output=True,
            text=True,
            check=True,
        ).stdout.split()
        self.assertEqual(sorted(i for i in ids if i.startswith("n")), ["n1", "n2", "n3"])

    def test_an_object_in_both_extracts_at_two_versions_is_kept_once(self):
        work = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, work)
        sk = self.extract(work, "sk", [(1, 49.15, 20.1), (2, 49.2, 20.1)])
        pl = self.extract(work, "pl", [(2, 49.2, 20.1, 4), (3, 49.3, 20.0)])
        run = subprocess.run(
            ["bash", os.path.join(WORKERS, "mountain", "pbf.sh")],
            cwd=work,
            capture_output=True,
            text=True,
            env={**os.environ, "OSM_URLS": f"{sk} {pl}", "MOUNTAIN_BBOX": "19.9,49.09,20.32,49.32"},
        )
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
        pbf = os.path.join(work, "data", "region.osm.pbf")
        lines = subprocess.run(
            ["osmium", "cat", "-f", "opl", pbf], capture_output=True, text=True, check=True
        ).stdout.splitlines()
        self.assertEqual([line.split()[:2] for line in lines], [["n1", "v1"], ["n2", "v4"], ["n3", "v1"]])
        # what water's region cut runs on it
        subprocess.run(
            [
                "osmium",
                "extract",
                "-s",
                "smart",
                "-b",
                "19.9,49.09,20.32,49.32",
                "-o",
                os.path.join(work, "cut.osm.pbf"),
                pbf,
            ],
            check=True,
        )

    def test_the_extract_of_the_day_is_taken_not_downloaded(self):
        work = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, work)
        sk = self.extract(work, "sk", [(1, 49.15, 20.1), (2, 49.2, 20.1)])
        os.makedirs(os.path.join(work, "extracts"))
        shutil.move(sk[len("file://") :], os.path.join(work, "extracts", "sk.osm.pbf"))
        run = subprocess.run(
            ["bash", os.path.join(WORKERS, "mountain", "pbf.sh")],
            cwd=work,
            capture_output=True,
            text=True,
            env={**os.environ, "OSM_URLS": sk, "MOUNTAIN_BBOX": "19.9,49.09,20.32,49.32"},
        )
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
        self.assertIn("Extract of the day: sk.osm.pbf", run.stdout)

    def test_a_cached_pbf_holding_an_object_twice_is_cut_again(self):
        work = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, work)
        sk = self.extract(work, "sk", [(1, 49.15, 20.1), (2, 49.2, 20.1)])
        pl = self.extract(work, "pl", [(2, 49.2, 20.1, 4), (3, 49.3, 20.0)])
        os.makedirs(os.path.join(work, "data"))
        pbf = os.path.join(work, "data", "region.osm.pbf")
        # the broken cache: osmium merge keeps both versions
        subprocess.run(["osmium", "merge", "-o", pbf, sk[len("file://") :], pl[len("file://") :]], check=True)
        run = subprocess.run(
            ["bash", os.path.join(WORKERS, "mountain", "pbf.sh")],
            cwd=work,
            capture_output=True,
            text=True,
            env={**os.environ, "OSM_URLS": f"{sk} {pl}", "MOUNTAIN_BBOX": "19.9,49.09,20.32,49.32"},
        )
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
        self.assertIn("cut again", run.stdout)
        twice = subprocess.run(
            ["osmium", "fileinfo", "-e", "-g", "data.multiple_versions", pbf],
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
        self.assertEqual(twice, "no")


@needs("shapely")
class Outline(unittest.TestCase):
    def square(self, w, s, e, n):
        return {"type": "Polygon", "coordinates": [[[w, s], [e, s], [e, n], [w, n], [w, s]]]}

    def test_two_parks_become_one_edge_inside_the_box(self):
        parks = [
            self.square(19.8, 49.0, 20.1, 49.25),
            self.square(20.1, 49.1, 20.4, 49.3),
            self.square(20.2, 49.299, 20.201, 49.3),
        ]
        got = outline.outline(parks, [19.9, 49.09, 20.32, 49.32], [1, 2, 3])
        geom = got["features"][0]["geometry"]
        self.assertEqual(geom["type"], "Polygon", "joined, the islet dropped")
        lons = [x for x, _ in geom["coordinates"][0]]
        self.assertEqual((min(lons), max(lons)), (19.9, 20.32))
        self.assertEqual(got["features"][0]["properties"]["osm_relations"], [1, 2, 3])

    def test_nothing_in_the_box_stops(self):
        with self.assertRaises(SystemExit):
            outline.outline([self.square(10, 10, 11, 11)], [19.9, 49.09, 20.32, 49.32], [1])

    def test_a_range_ends_where_its_model_does(self):
        slovakia = self.square(19.0, 48.0, 20.2, 49.25)
        got = outline.outline([], [19.9, 49.09, 20.32, 49.32], [], coverage=slovakia)
        lons = [x for x, _ in got["features"][0]["geometry"]["coordinates"][0]]
        lats = [y for _, y in got["features"][0]["geometry"]["coordinates"][0]]
        self.assertEqual((max(lons), max(lats)), (20.2, 49.25))
        self.assertEqual(got["features"][0]["properties"]["model"], "dmr5")

    def test_a_box_wholly_in_its_model_is_kept(self):
        slovakia = self.square(19.0, 48.0, 21.0, 50.0)
        self.assertIsNone(outline.outline([], [19.9, 49.09, 20.32, 49.32], [], coverage=slovakia))

    def eaws(self, *regions):
        return {"features": [{"properties": {"id": i}, "geometry": g} for i, g in regions]}

    def test_microregions_come_in_the_order_named_one_file_a_country(self):
        # 665 a range takes the shapes of its avalanche micro-regions
        east, west = self.square(20.1, 49.1, 20.3, 49.3), self.square(19.9, 49.1, 20.1, 49.3)
        asked = []

        def load(url):
            asked.append(url)
            return self.eaws(("SK-01", east), ("SK-02", west), ("SK-03", self.square(0, 0, 1, 1)))

        self.assertEqual(outline.microregions(["SK-02", "SK-01"], load), [west, east])
        self.assertEqual(asked, [outline.MICROREGIONS.format(country="SK")])

    def test_microregions_of_two_countries_are_two_files(self):
        # 665 a range across a border reads each country's file
        asked = []

        def load(url):
            asked.append(url)
            return self.eaws(("PL-12", self.square(0, 0, 1, 1)), ("SK-01", self.square(1, 0, 2, 1)))

        self.assertEqual(len(outline.microregions(["SK-01", "PL-12"], load)), 2)
        self.assertEqual(asked, [outline.MICROREGIONS.format(country=c) for c in ("PL", "SK")])

    def test_a_microregion_eaws_lacks_stops(self):
        # 665 a renamed or dropped micro-region is an error, not a quietly smaller range
        cases = [
            ("unknown id", self.eaws(("SK-01", self.square(0, 0, 1, 1)))),
            ("no geometry", self.eaws(("SK-09", None))),
            ("empty file", {}),
        ]
        for name, doc in cases:
            with self.subTest(name), self.assertRaises(SystemExit):
                outline.microregions(["SK-09"], lambda _url, doc=doc: doc)

    def test_a_microregion_past_its_box_is_named(self):
        # 665 lúčanská malá fatra lay mostly outside malá fatra's box
        bbox = [19.0, 49.0, 20.0, 50.0]
        cases = [
            ("inside", self.square(19.2, 49.2, 19.8, 49.8), []),
            ("on the edge", self.square(19.0, 49.0, 20.0, 50.0), []),
            ("a hair past", self.square(19.2, 49.2, 20.001, 49.8), []),
            ("half past", self.square(19.5, 49.2, 20.5, 49.8), ["X-1"]),
            ("wholly outside", self.square(21.0, 49.0, 22.0, 50.0), ["X-1"]),
        ]
        for name, region, want in cases:
            with self.subTest(name):
                self.assertEqual(outline.spilled([region], ["X-1"], bbox), want)

    def test_microregions_are_written_as_such(self):
        # 665 the file names its micro-regions, not OSM relations
        got = outline.outline(
            [self.square(19.95, 49.1, 20.3, 49.3)], [19.9, 49.09, 20.32, 49.32], [], regions=["SK-01"]
        )
        props = got["features"][0]["properties"]
        self.assertEqual(props["microregions"], ["SK-01"])
        self.assertNotIn("osm_relations", props)

    def test_a_range_leaves_out_another_and_the_strip_beside_it(self):
        # 665 sk-01 holds belianske tatry and a strip north of them, neither vysoké tatry
        tatras = [self.square(19.9, 49.1, 20.3, 49.25), self.square(20.1, 49.1, 20.3, 49.3)]
        belianske = self.square(20.1, 49.2, 20.4, 49.29)
        got = outline.outline(tatras, [19.9, 49.09, 20.32, 49.32], [], without=[belianske], regions=["SK-01"])
        geom = got["features"][0]["geometry"]
        self.assertEqual(geom["type"], "Polygon", "the 8 km² strip north of belianske dropped")
        lats = [y for x, y in geom["coordinates"][0] if x > 20.1]
        self.assertEqual(max(lats), 49.2, "south of belianske, not beside it")

    def test_two_pieces_both_stay_when_nothing_is_left_out(self):
        # 665 krivánska and lúčanská malá fatra are apart; both are the range
        pieces = [self.square(18.6, 48.95, 18.85, 49.15), self.square(18.9, 49.13, 19.2, 49.25)]
        got = outline.outline(pieces, [18.58, 48.92, 19.25, 49.35], [], regions=["SK-08", "SK-07"])
        self.assertEqual(got["features"][0]["geometry"]["type"], "MultiPolygon")

    def test_leaving_out_the_whole_range_stops(self):
        # 665 nothing is left when the other range covers it
        with self.assertRaises(SystemExit):
            outline.outline(
                [self.square(20.0, 49.1, 20.1, 49.2)],
                [19.9, 49.09, 20.32, 49.32],
                [],
                without=[self.square(19.9, 49.0, 20.2, 49.3)],
            )

    def test_a_box_leaving_out_another_is_no_longer_the_box(self):
        # 665 a box less a range is an outline, never the plain box
        got = outline.outline([], [19.9, 49.09, 20.32, 49.32], [], without=[self.square(20.2, 49.0, 20.5, 49.4)])
        lons = [x for x, _ in got["features"][0]["geometry"]["coordinates"][0]]
        self.assertEqual(max(lons), 20.2)

    def test_left_out_is_the_other_ranges_file_or_box(self):
        # 665 belianske's drawn outline, a box for a range without one, an unknown name stops
        mountains, areas = outline.registry("mountains"), outline.registry("areas")
        with open(outline.path_for("belianske_tatry"), encoding="utf-8") as f:
            self.assertEqual(
                outline.drawn("belianske_tatry", mountains, areas), json.load(f)["features"][0]["geometry"]
            )
        w, s, e, n = areas["slovensky_raj"]["bbox"]
        ring = outline.drawn("slovensky_raj", mountains, areas)["coordinates"][0]
        self.assertEqual(ring, [[w, s], [e, s], [e, n], [w, n], [w, s]])
        with self.assertRaises(SystemExit):
            outline.drawn("alpy", mountains, areas)

    def test_a_range_is_shaped_from_its_settings(self):
        # 665 micro-regions win over `outline`, and `without` cuts after them
        mountains = {
            "a": {"area": "a", "microregions": ["SK-01"], "outline": [1], "without": ["b"]},
            "b": {"area": "b"},
        }
        areas = {"a": {"bbox": [19.9, 49.09, 20.32, 49.32]}, "b": {"bbox": [20.2, 49.0, 20.5, 49.4]}}
        doc = self.eaws(("SK-01", self.square(19.95, 49.1, 20.3, 49.3)))
        with (
            mock.patch.object(outline, "get", return_value=doc),
            mock.patch.object(outline, "fetch", side_effect=AssertionError("no OSM")),
            mock.patch.object(outline, "path_for", return_value="/nonexistent.geojson"),
        ):
            got = outline.shaped("a", mountains, areas, None)
        lons = [x for x, _ in got["features"][0]["geometry"]["coordinates"][0]]
        self.assertEqual((min(lons), max(lons)), (19.95, 20.2))


class Microregions(unittest.TestCase):
    """The committed outlines against the settings that made them."""

    def setUp(self):
        self.ranges = outline.registry("mountains")
        self.areas = outline.registry("areas")

    def outline(self, key):
        with open(outline.path_for(key), encoding="utf-8") as f:
            return json.load(f)["features"][0]

    def test_every_range_with_microregions_has_their_outline(self):
        # 665 `outline.py --all` was run after the settings changed
        named = {k: v["microregions"] for k, v in self.ranges.items() if v.get("microregions")}
        self.assertEqual(set(named), {"vysoke_tatry", "zapadne_tatry", "nizke_tatry", "velka_fatra", "mala_fatra"})
        for key, ids in named.items():
            with self.subTest(key):
                self.assertEqual(self.outline(key)["properties"]["microregions"], ids)

    def test_microregions_and_left_out_ranges_are_real(self):
        # 665 an id is EAWS's `<ISO>-<NN>` in a country the range lies in; `without` names a range
        for key, entry in self.ranges.items():
            with self.subTest(key):
                for i in entry.get("microregions") or []:
                    self.assertRegex(i, r"^[A-Z]{2}(-\d{2})+$")
                    self.assertIn(i.split("-")[0], entry["countries"])
                for other in entry.get("without") or []:
                    self.assertIn(other, self.ranges)
                    self.assertNotEqual(other, key)
                    self.assertFalse(self.ranges[other].get("without"), "one level: its outline is written first")

    def test_every_outline_lies_in_its_box(self):
        # 665 the boxes grew to hold the micro-regions, so the download covers what is drawn
        for key in self.ranges:
            if not os.path.exists(outline.path_for(key)):
                continue
            w, s, e, n = self.areas[self.ranges[key]["area"]]["bbox"]
            feature = self.outline(key)
            geom = feature["geometry"]
            polys = [geom["coordinates"]] if geom["type"] == "Polygon" else geom["coordinates"]
            with self.subTest(key):
                self.assertEqual(feature["properties"]["bbox"], [w, s, e, n], "made from today's box")
                for x, y in (p for poly in polys for p in poly[0]):
                    self.assertTrue(w <= x <= e and s <= y <= n, (key, x, y))

    @needs("shapely")
    def test_no_two_ranges_overlap(self):
        # 665 the app draws each range in its outline, so an overlap is drawn twice
        from shapely.geometry import shape  # noqa: PLC0415

        shapes = {k: shape(self.outline(k)["geometry"]) for k in self.ranges if os.path.exists(outline.path_for(k))}
        keys = sorted(shapes)
        for i, a in enumerate(keys):
            for b in keys[i + 1 :]:
                with self.subTest(f"{a} {b}"):
                    self.assertLess(shapes[a].intersection(shapes[b]).area, 1e-7)


if __name__ == "__main__":
    unittest.main()
