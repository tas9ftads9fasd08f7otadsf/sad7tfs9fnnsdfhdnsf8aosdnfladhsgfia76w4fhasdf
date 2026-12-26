import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr

from load import WORKERS, needs, worker

OPTIONS = os.path.join(WORKERS, "plan/options.py")
OPTS = worker("plan/options.py")
# no source on the command line, as the workflows run it
FROM_SETTINGS = {"--contour-source": "", "--rock-source": "", "--shading-source": ""}


def run(*args, **kw):
    with tempfile.NamedTemporaryFile("r", suffix=".out") as out:
        defaults = {"--contour-source": "sonny", "--rock-source": "sonny", "--shading-source": "sonny"}
        defaults.update(kw)
        argv = [sys.executable, OPTIONS, f"--out={out.name}", *args, *(f"{k}={v}" for k, v in defaults.items())]
        r = subprocess.run(argv, capture_output=True, text=True)
        values = dict(line.removeprefix("opt_").split("=", 1) for line in out.read().splitlines() if "=" in line)
    return r, values


class Options(unittest.TestCase):
    def ok(self, *args, **kw):
        r, values = run(*args, **kw)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return values, r.stdout + r.stderr

    def fails(self, *args, **kw):
        r, values = run(*args, **kw)
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("::error::", r.stderr)
        self.assertEqual(values, {}, "a refused form writes no settings")
        return r.stderr

    def test_defaults(self):
        v, _ = self.ok()
        self.assertEqual((v["test_km2"], v["contours"], v["rocks"], v["terrain"]), ("0", "true", "true", "true"))
        self.assertEqual(v["rock_dem"], "sonny")
        self.assertTrue(v["terrain_maxzoom"].isdigit(), "auto is decided here")

    def test_advanced_terrain_only_for_dmr5_regions(self):
        # 590 the advanced height model is a 2 m DMR 5.0 cut: Slovak regions only, ranges keep theirs
        v, _ = self.ok("--region=bratislavsky", **FROM_SETTINGS)
        self.assertEqual((v["terrain_advanced"], v["terrain_advanced_maxzoom"]), ("true", "16"))
        v, _ = self.ok("--region=praha", **FROM_SETTINGS)
        self.assertEqual(v["terrain_advanced"], "false")
        # 665 the ranges are micro-regions now; 679 a range key is dashed
        v, _ = self.ok("--mountain=lucanska-mala-fatra", **FROM_SETTINGS)
        self.assertEqual(v["terrain_advanced"], "false")
        v, _ = self.ok("--region=bratislavsky", "--options=terrain_advanced=false", **FROM_SETTINGS)
        self.assertEqual(v["terrain_advanced"], "false")
        self.assertIn("terrain_advanced", self.fails("--region=bratislavsky", "--options=terrain_advanced=maybe"))
        self.assertIn("terrain_advanced_maxzoom", self.fails("--options=terrain_advanced_maxzoom=22"))

    def test_options_parsed_and_quoted(self):
        v, _ = self.ok('--options=rock_res=2 crop_bbox="17,48,18,49" contour_interval=5.0')
        self.assertEqual((v["rock_res"], v["crop_bbox"], v["contour_interval"]), ("2", "17,48,18,49", "5"))

    def test_unknown_and_moved_keys(self):
        self.assertIn("Unknown option", self.fails("--options=rock_ress=2"))
        self.assertIn("not key=value", self.fails("--options=rock_res"))

    def test_old_names_still_mean_the_same(self):
        v, said = self.ok("--options=rock_plne=0", **{"--rock-source": "tienovanie", "--rebuild": "nic"})
        self.assertEqual((v["rock_solid"], v["rock_source"], v["rock_dem"]), ("0", "shading", ""))
        self.assertIn("::notice::", said)

    def test_sources_checked(self):
        self.assertIn("Unknown source", self.fails(**{"--contour-source": "google"}))
        v, _ = self.ok(**{"--contour-source": "none", "--rock-source": "none", "--shading-source": "none"})
        self.assertEqual((v["contours"], v["terrain"]), ("false", "false"))

    def test_czechia_takes_dmr5g(self):
        # 700 Czechia's regions take terrain, rocks and contours from its DMR 5G grid
        for region in ("ustecky", "praha"):
            v, _ = self.ok(f"--region={region}", **FROM_SETTINGS)
            self.assertEqual(
                (v["contour_source"], v["rock_source"], v["shading_source"]), ("dmr5g", "dmr5g", "dmr5g"), region
            )
            self.assertEqual((v["contours"], v["terrain"], v["rock_dem"]), ("true", "true", "dmr5g"), region)
            self.assertEqual((v["trails"], v["transport"], v["water"]), ("true", "true", "true"))
        v, _ = self.ok("--region=presovsky", **FROM_SETTINGS)
        self.assertEqual((v["contour_source"], v["terrain"], v["rock_slope"]), ("dmr5", "true", "50"))

    def test_austria_takes_bev(self):
        # 690 Austria's regions take terrain, rocks and contours from BEV's LiDAR
        for region in ("tirol", "wien"):
            v, _ = self.ok(f"--region={region}", **FROM_SETTINGS)
            self.assertEqual(
                (v["contour_source"], v["rock_source"], v["shading_source"]), ("bev", "bev", "bev"), region
            )
            self.assertEqual((v["contours"], v["terrain"], v["rock_dem"]), ("true", "true", "bev"), region)

    def catalog(self, region, without=()):
        """A catalog where the regions of `region` have rocks, but those in `without`."""
        rocks = {"download": "https://drive.google.com/uc?export=download&id=" + "a" * 25, "size": 9}
        regions = OPTS.map_settings.regions()
        entries = {
            k: {"rock_source": "dmr5", "rock_slope": 50, "maps": {"rocks": rocks}}
            for k in OPTS.region_rocks.children(regions, region)
            if k not in without
        }
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        path = os.path.join(folder.name, "maps.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump({regions[region].get("country") or region: {"regions": entries}}, f)
        return f"--maps={path}"

    def test_a_country_joins_the_rocks_of_its_regions(self):
        # 828 no height model is asked for: `rock_dem` stays empty
        for region, dem in (("slovensko", "dmr5"), ("cesko", "dmr5g"), ("rakusko", "bev")):
            v, said = self.ok(f"--region={region}", self.catalog(region), **FROM_SETTINGS)
            self.assertEqual((v["rocks"], v["rock_source"], v["rock_dem"]), ("true", "regions", ""), region)
            self.assertEqual(v["terrain_advanced"], "false", region)
            self.assertEqual((v["contour_source"], v["contours"], v["terrain"]), (dem, "true", "true"), region)
            self.assertIn(f"The rocks of {region} are joined from its", said)
            self.assertNotIn("Rocks aren't made", said)

    def test_a_country_waits_for_a_region_without_rocks(self):
        # 826 run 51974147212: 1446 rock chunks over the cap of 600; 828 a hole would pass as no rock
        for maps in (self.catalog("slovensko", ("zilinsky",)), "--maps=/nowhere/maps.json"):
            v, said = self.ok("--region=slovensko", maps, **FROM_SETTINGS)
            self.assertEqual((v["rocks"], v["rock_source"], v["rock_dem"]), ("false", "none", ""))
            self.assertIn("Rocks aren't made for slovensko", said)
            self.assertRegex(said, "wait for those of .*zilinsky, then they are joined")
            self.assertNotIn("::error::", said)

    def test_a_country_without_rocks_joins_none(self):
        # 828 `rock_source: none` turns them off for a country too
        v, said = self.ok("--region=slovensko", self.catalog("slovensko"), **{**FROM_SETTINGS, "--rock-source": "none"})
        self.assertEqual((v["rocks"], v["rock_source"]), ("false", "none"))
        self.assertNotIn("joined", said)

    def test_a_region_of_a_country_keeps_both(self):
        # 826
        v, said = self.ok("--region=presovsky", **FROM_SETTINGS)
        self.assertEqual((v["rocks"], v["rock_dem"], v["terrain_advanced"]), ("true", "dmr5", "true"))
        self.assertNotIn("too large", said)

    def test_a_piece_of_a_country_is_computed_whole(self):
        # 826 a quick test or a crop of the country is as small as a region
        for arg in ("--test=true", "--options=crop_bbox=17,48,18,49"):
            v, said = self.ok("--region=slovensko", arg, **FROM_SETTINGS)
            self.assertEqual((v["rocks"], v["terrain_advanced"]), ("true", "true"), arg)
            self.assertNotIn("too large", said)

    def test_the_run_page_says_what_a_country_skips(self):
        # 826 only what was really skipped is said, once each
        with tempfile.TemporaryDirectory() as folder:
            page = os.path.join(folder, "summary.md")
            lacking = self.catalog("slovensko", ("zilinsky",))
            self.ok("--region=slovensko", lacking, f"--summary={page}", **FROM_SETTINGS)
            with open(page, encoding="utf-8") as f:
                text = f.read()
            self.assertEqual(text.count("too large for one run"), 2)
            self.assertIn("its 8 regions have their own", text)
            page = os.path.join(folder, "austria.md")
            self.ok("--region=rakusko", self.catalog("rakusko", ("wien",)), f"--summary={page}", **FROM_SETTINGS)
            with open(page, encoding="utf-8") as f:
                self.assertEqual(f.read().count("too large for one run"), 1)

    def test_a_range_takes_the_mountain_category(self):
        # 665 the ranges are micro-regions now; 679 a range key is dashed
        v, _ = self.ok("--mountain=vysoke-tatry-zapad", **FROM_SETTINGS)
        self.assertEqual((v["contour_interval"], v["terrain_maxzoom"], v["size_limit_mb"]), ("5", "17", "2000"))
        self.assertEqual((v["aerial_summer"], v["aerial_winter"]), ("ofmozaika_sk", ""))
        self.assertTrue(v["aerial_summer_url"].endswith("{z}/{x}/{y}.jpg"))
        self.assertEqual(json.loads(v["aerial_sources"]), {"summer": "ofmozaika_sk", "winter": ""})
        self.assertIn("isn't in `maps.mountains.ranges`", self.fails("--mountain=alps"))

    def test_karwendel_takes_bev_and_its_photos_on_drive_without_a_fill(self):
        # 734 karwendel is read from BEV's LiDAR; 735 its photos from BEV's DOP on Drive; sonny covers no alps
        for key in ("karwendel-west", "karwendel-ost"):
            v, _ = self.ok(f"--mountain={key}", **FROM_SETTINGS)
            self.assertEqual((v["contour_source"], v["rock_source"], v["shading_source"]), ("bev", "bev", "bev"), key)
            self.assertEqual((v["dem_fill"], v["aerial_summer"]), ("", "bev_dop"), key)
            self.assertEqual(v["aerial_summer_url"], "")

    def test_the_swiss_and_italian_range_take_their_own_sources(self):
        # 781 each from its country's LiDAR and photos on Drive, nothing filled beyond them
        for key, model, photos in (
            ("kandersteg", "alti3d", "swissimage"),
            ("grodner-dolomiten", "itdtm", "bz_ortho2023"),
        ):
            v, _ = self.ok(f"--mountain={key}", **FROM_SETTINGS)
            self.assertEqual((v["contour_source"], v["rock_source"], v["shading_source"]), (model,) * 3, key)
            self.assertEqual((v["dem_fill"], v["aerial_summer"], v["aerial_summer_url"]), ("", photos, ""), key)

    def test_the_fill_beyond_a_range_is_checked(self):
        # 734 a slovak range keeps sonny past the border; none is empty; an unknown model stops
        cases = [
            ("a slovak range", ["--mountain=vysoke-tatry-zapad"], "sonny"),
            ("a region", ["--region=presovsky"], ""),
            ("none by hand", ["--mountain=vysoke-tatry-zapad", "--options=dem_fill=none"], ""),
            ("a model by hand", ["--mountain=karwendel-west", "--options=dem_fill=dmr35"], "dmr35"),
        ]
        for name, args, want in cases:
            with self.subTest(name):
                self.assertEqual(self.ok(*args, **FROM_SETTINGS)[0]["dem_fill"], want)
        self.assertIn("dem_fill", self.fails("--options=dem_fill=srtm"))

    def test_rock_slope_checked(self):
        self.assertEqual(self.ok("--options=rock_slope=45")[0]["rock_slope"], "45")
        self.assertIn("whole number from 1 to 89", self.fails("--options=rock_slope=95"))

    def test_quick_test(self):
        v, _ = self.ok("--test=true", "--options=reuse_layers=true")
        self.assertEqual((v["test_km2"], v["reuse_layers"], v["rocks_rebuild"]), ("4", "false", "true"))
        self.assertIn("only with the switch", self.fails("--options=test_km2=2"))
        self.assertIn("above zero", self.fails("--test=true", "--options=test_km2=0"))

    def test_switches_and_numbers(self):
        self.assertIn("true or false", self.fails("--options=trails=1"))
        self.assertIn("whole number", self.fails("--options=contour_maxzoom_cap=20"))
        self.assertIn("png or webp", self.fails("--options=terrain_format=jpg"))
        self.assertIn("above zero", self.fails("--options=contour_interval=0"))
        self.assertIn("Unknown rebuild", self.fails("--rebuild=all"))

    def test_rebuild_flags(self):
        v, _ = self.ok("--rebuild=rocks")
        self.assertEqual((v["rocks_rebuild"], v["terrain_rebuild"]), ("true", "false"))

    def test_a_mountain_downloads_its_photos_anew(self):
        # 665 the ranges are micro-regions now; 679 a range key is dashed
        for rebuild, aerial, rocks in (
            ("aerial", "true", "false"),
            ("everything", "true", "true"),
            ("rocks", "false", "true"),
        ):
            v, _ = self.ok("--mountain=vysoke-tatry-zapad", f"--rebuild={rebuild}", **FROM_SETTINGS)
            self.assertEqual((v["aerial_rebuild"], v["rocks_rebuild"]), (aerial, rocks), rebuild)
        _, said = self.ok("--mountain=vysoke-tatry-zapad", "--rebuild=aerial", **FROM_SETTINGS)
        self.assertIn("recomputed: aerial\n", said)

    def test_a_region_has_no_photos_to_rebuild(self):
        v, said = self.ok("--rebuild=everything")
        self.assertEqual(v["aerial_rebuild"], "false")
        self.assertNotIn("aerial", said.split("recomputed:")[1].splitlines()[0])

    @needs("yaml")
    def test_the_mountain_form_offers_only_known_rebuilds(self):
        import yaml  # noqa: PLC0415

        with open(os.path.join(os.path.dirname(WORKERS), ".github", "workflows", "mountain.yml")) as f:
            inputs = yaml.safe_load(f)[True]["workflow_dispatch"]["inputs"]
        offered = inputs["rebuild"]["options"]
        self.assertIn("aerial", offered)
        self.assertEqual(set(offered) - set(OPTS.REBUILD), set())


def settings_with(**maps):
    return {
        "defaults": {
            **{k: "" for k in OPTS.DESCRIPTIONS},
            "contour_source": "sonny",
            "rock_source": "sonny",
            "shading_source": "sonny",
            "rock_slope": 50,
        },
        "sources": {"aerial": {"a": {"season": "summer", "url": "u"}}},
        "maps": maps,
    }


REGIONS = {"sk": {"country": "sk"}, "ke": {"country": "sk"}, "ba": {"country": "sk"}}


class Layers(unittest.TestCase):
    def test_the_most_specific_wins(self):
        s = settings_with(
            sk={
                "settings": {"rock_slope": 45, "contour_source": "dmr5"},
                "regions": {"ke": {"settings": {"rock_slope": 40}}},
            }
        )
        got, origin = OPTS.resolve(s, REGIONS, region="ke")
        self.assertEqual((got["rock_slope"], origin["rock_slope"]), ("40", "sk › ke"))
        self.assertEqual((got["contour_source"], origin["contour_source"]), ("dmr5", "sk"))
        self.assertEqual((got["shading_source"], origin["shading_source"]), ("sonny", "defaults"))
        got, _ = OPTS.resolve(s, REGIONS, region="ba")
        self.assertEqual(got["rock_slope"], "45", "a region without an entry takes its country")

    def test_a_range_takes_nothing_from_a_country(self):
        s = settings_with(
            sk={"settings": {"rock_slope": 45}},
            mountains={"settings": {"contour_interval": 2.5}, "ranges": {"r": {"settings": {"aerial_summer": "a"}}}},
        )
        got, origin = OPTS.resolve(s, REGIONS, mountain="r")
        self.assertEqual((got["rock_slope"], got["contour_interval"], got["aerial_summer"]), ("50", "2.5", "a"))
        self.assertEqual(origin["aerial_summer"], "mountains › r")

    def test_null_means_none_and_json_types_read_as_the_jobs_do(self):
        s = settings_with(sk={"settings": {"aerial_summer": None, "trails": False, "test_km2": 4}})
        got, _ = OPTS.resolve(s, REGIONS, region="sk")
        self.assertEqual((got["aerial_summer"], got["trails"], got["test_km2"]), ("", "false", "4"))

    def test_unknown_and_moved_keys_fail(self):
        for bad in ({"rock_slop": 40}, {"test": True}):
            with self.assertRaises(OPTS.SettingsError):
                OPTS.resolve(settings_with(sk={"settings": bad}), REGIONS, region="ke")
        s = settings_with()
        del s["defaults"]["rock_slope"]
        with self.assertRaisesRegex(OPTS.SettingsError, "lacks rock_slope"):
            OPTS.resolve(s, REGIONS, region="ke")

    def test_photos_that_stop_at_a_border_are_named(self):
        s = settings_with(
            mountains={
                "settings": {},
                "ranges": {
                    "r": {"countries": ["SK", "PL"], "settings": {"aerial_summer": "a"}},
                    "s": {"countries": ["SK"], "settings": {"aerial_summer": "a"}},
                },
            }
        )
        s["sources"]["aerial"]["a"]["covers"] = ["SK"]
        for key, want in (("r", {"summer": ["PL"]}), ("s", {})):
            got, _ = OPTS.resolve(s, REGIONS, mountain=key)
            self.assertEqual(OPTS.photo_gaps(s, key, got), want, key)
        self.assertEqual(OPTS.photo_gaps(s, "", got), {}, "a region has no photos")
        self.assertIn("PL", OPTS.gap_text("r", "summer", "a", ["SK"], ["PL"]))

    def test_aerial_source_must_fit_its_season(self):
        s = settings_with()
        self.assertEqual(OPTS.aerial_source(s, "a", "summer")["url"], "u")
        self.assertEqual(OPTS.aerial_source(s, "", "winter"), {})
        for key, season in (("a", "winter"), ("b", "summer")):
            with self.assertRaises(OPTS.SettingsError):
                OPTS.aerial_source(s, key, season)


class Jobs(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.j = worker("state/jobs.py")

    def test_every_job_is_a_regenerable_package(self):
        reg = self.j._packages.regenerable()
        for key, job in self.j.JOBS.items():
            self.assertEqual(reg[key]["key"], job["package"])

    def test_fields_pass_every_input(self):
        got = self.j.fields("rocks", {"TEST": "true"})
        self.assertEqual((got["what"], got["test"]), ("rocks", "true"))
        self.assertEqual(set(got) - {"what"}, set(self.j.TARGETS["regenerate-region.yml"]["passes"]))

    def test_unknown_job(self):
        with self.assertRaises(SystemExit), redirect_stderr(io.StringIO()):
            self.j.job("everything")


@needs("PIL")
class TestMap(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.t = worker("plan/test-map.py")

    def test_window_shows_the_whole_cutout_when_it_fits(self):
        test = [20.0, 49.0, 20.02, 49.01]
        full = [19.9, 48.95, 20.1, 49.05]
        got = self.t.window(test, full, 3, 20)
        self.assertLess(got[0], 19.9)
        self.assertGreater(got[2], 20.1)

    def test_window_bounded_by_the_square(self):
        test = [20.0, 49.0, 20.02, 49.01]
        got = self.t.window(test, [10, 40, 30, 60], 3, 20)
        self.assertAlmostEqual(got[2] - got[0], 0.02 * 20)
        got = self.t.window(test, None, 3, 20)
        self.assertAlmostEqual(got[2] - got[0], 0.06)

    def test_link_zoom(self):
        self.assertGreater(self.t.link_zoom([20.0, 49.0, 20.01, 49.01]), self.t.link_zoom([20.0, 49.0, 20.1, 49.1]))
        self.assertEqual(self.t.link_zoom([20, 49, 20, 49]), 15)
        self.assertEqual(self.t.link_zoom([0, -60, 170, 60]), 9)

    def test_strip_diacritics(self):
        self.assertEqual(self.t.strip_diacritics("Žilinský kraj – 4 km²"), "Zilinsky kraj - 4 km2")


if __name__ == "__main__":
    unittest.main()
