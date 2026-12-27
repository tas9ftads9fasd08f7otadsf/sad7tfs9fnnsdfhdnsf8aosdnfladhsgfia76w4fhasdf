"""819: a layer that lost its data went out with only a `::warning::`."""

import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest import mock

from load import WORKERS, needs, needs_cmd, worker
from stubs import Stubs, shadow_workers

OK = [{"match": ".*"}]


class Work(unittest.TestCase):
    """A run folder with `workers/` in it, its scripts told what the runner would tell them."""

    def setUp(self):
        self.work = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.work)
        for folder in ("data", "steps-out", "poc"):
            os.makedirs(os.path.join(self.work, folder))
        self.out = os.path.join(self.work, "out")

    def put(self, rel, text="x"):
        path = os.path.join(self.work, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as f:
            f.write(text)

    def bash(self, stubs, script, **env):
        return stubs.run(
            ["bash", script],
            cwd=self.work,
            env=stubs.env(GITHUB_OUTPUT=self.out, GITHUB_STEP_SUMMARY=os.devnull, REGION_KEY="trnavsky", **env),
        )

    def outputs(self):
        with open(self.out) as f:
            return dict(line.strip().split("=", 1) for line in f)


class MinCover(unittest.TestCase):
    def test_own_then_country_then_default(self):
        cover = worker("dem/min-cover.py").min_cover
        regions = {
            "cesko": {"country": "cesko", "dem_min_cover_pct": 80},
            "praha": {"country": "cesko"},
            "ustecky": {"country": "cesko", "dem_min_cover_pct": 0},
            "trnavsky": {"country": "slovensko"},
        }
        self.assertEqual(cover("praha", regions), 80)
        self.assertEqual(cover("ustecky", regions), 0)
        self.assertEqual(cover("ustecky_test4km2", regions), 0)
        self.assertEqual((cover("trnavsky", regions), cover("", regions), cover("tatry", regions)), (95, 95, 95))

    # 823 the box of all of Slovakia reaches abroad, and the country's file stopped at 92.2 %
    def test_slovakia_goes_on_without_its_corners_abroad_alone(self):
        settings = worker("lib/map_settings.py").regions()
        west, south, east, north = settings["slovensko"]["bbox"]

        def share(lat, lon):
            high = min(lat + 1, north) - max(lat, south)
            return 100 * high * (min(lon + 1, east) - max(lon, west)) / ((east - west) * (north - south))

        abroad = {(47, 20), (47, 21), (47, 22), (49, 16)}
        land = {(47, 17), (47, 18), *((48, x) for x in range(16, 23)), *((49, x) for x in range(17, 23))}
        limit = worker("dem/min-cover.py").min_cover("slovensko", settings)
        covered = 100 - sum(share(*tile) for tile in abroad)
        self.assertGreaterEqual(covered, limit)
        for tile in land:
            self.assertLess(covered - share(*tile), limit, tile)

    # 832 the west of Austria has no tiles yet, so it alone routes flat
    def test_regions_without_a_model_say_so(self):
        settings = worker("lib/map_settings.py").regions()
        cover = worker("dem/min-cover.py").min_cover
        self.assertEqual({key for key in settings if cover(key, settings) == 0}, {"tirol", "vorarlberg"})

    # 832
    def test_routing_reads_each_country_s_own_model(self):
        module = worker("lib/map_settings.py")
        settings, models = module.regions(), module.dem_sources()
        source = worker("routing/dem-source.py").dem_source
        by_country = {"cesko": "dmr5g", "rakusko": "bev"}
        for key, region in settings.items():
            self.assertEqual(source(key, settings), by_country.get(region.get("country"), ""), key)
        self.assertLessEqual(set(by_country.values()), set(models))
        self.assertEqual(source("wien_test4km2", settings), "bev")
        self.assertEqual((source("", settings), source("tatry", settings)), ("", ""))

    # 833
    def test_a_region_asks_the_neighbours_its_box_meets(self):
        settings = worker("lib/map_settings.py").regions()
        abroad = worker("routing/dem-source.py").abroad
        met = {
            "jihomoravsky": ["dmr5", "bev"],
            "trnavsky": ["dmr5g", "bev"],
            "burgenland": ["dmr5"],
            "praha": [],
            "kosicky": [],
        }
        for key, models in met.items():
            self.assertEqual(abroad(key, settings[key]["bbox"], settings), models, key)
        self.assertEqual(abroad("jihomoravsky_test4", [17.6, 48.8, 17.7, 48.9], settings), ["dmr5"])
        self.assertEqual(abroad("tatry", [20, 49, 20.1, 49.1], settings), [])


@needs_cmd("bash")
class SonnyShort(Work):
    STORE = """import os, sys
folder = next(a[6:] for a in sys.argv if a.startswith("--dir="))
open(os.path.join(folder, "N48E017.tif"), "w").close()
"""
    COVERAGE = """import sys
args = dict(a.split("=", 1) for a in sys.argv[1:] if "=" in a)
with open(args["--out"], "w") as f:
    f.write("covered_pct=60.0\\nmissing=N48E018\\n")
sys.exit(60 < float(args["--min-pct"]))
"""

    def fetch(self, cover):
        shutil.rmtree(os.path.join(self.work, "workers"), ignore_errors=True)
        shadow_workers(
            self.work,
            {"dem/min-cover.py": f"print({cover})\n", "dem/coverage.py": self.COVERAGE, "drive/store.py": self.STORE},
        )
        with Stubs(gdalbuildvrt=OK, gdalinfo=OK) as s:
            return s.run(
                ["bash", "workers/dem/fetch.sh", "17.2,48.2,18.8,48.8", "dem/sonny", "", "sonny"],
                cwd=self.work,
                env=s.env(REGION_KEY="trnavsky", DEM_MIN_COVER_PCT=""),
            )

    def test_a_hole_in_the_model_stops_the_build(self):
        r = self.fetch(95)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("::error::The Sonny mosaic covers only 60.0 %", r.stdout)
        self.assertIn("`dem_min_cover_pct`", r.stdout)

    def test_a_region_that_says_so_goes_on(self):
        r = self.fetch(50)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    # 831 a flat network's 0 let contours and hillshading through with a corner of a model
    def test_no_model_for_routing_lets_no_partial_mosaic_through(self):
        r = self.fetch(0)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("(at least 95 % wanted)", r.stdout)


@needs_cmd("bash")
class RocksAndContours(Work):
    def site(self, only):
        shadow_workers(self.work, {})
        with Stubs() as s:
            return self.bash(
                s,
                "workers/contours-rocks/site.sh",
                ONLY=only,
                OPT_ROCKS="true",
                OPT_CONTOUR_LINES="true",
                OPT_ROCK_MAXZOOM="16",
                OPT_CONTOUR_MAXZOOM="14",
                CACHE_HIT="true",
            )

    def test_a_failed_rock_computation_ends_red(self):
        self.put("contours-out/rocks.pmtiles")
        self.put("contours-out/rock-failed.txt", "1\n")
        r = self.site("rocks")
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("::error::The rock computation failed", r.stdout)
        self.assertEqual(self.outputs()["rocks_enabled"], "false")
        self.assertTrue(os.path.exists(os.path.join(self.work, "steps-out/contours.tsv")), "the summary has its line")

    def test_a_file_never_made_ends_red(self):
        os.makedirs(os.path.join(self.work, "contours-out"))
        for only in ("rocks", "contours"):
            with self.subTest(only=only):
                self.assertEqual(self.site_again(only).returncode, 1)

    def site_again(self, only):
        shutil.rmtree(os.path.join(self.work, "workers"), ignore_errors=True)
        return self.site(only)


@needs_cmd("bash")
class FlatNetwork(Work):
    FETCH = """#!/usr/bin/env bash
echo "$4" >> fetched.txt
[ -f model ] && [ ! -f "lacks-$4" ] || exit 1
mkdir -p "$2" && echo x > "$2/all.vrt"
"""
    TILES = "import sys\nopen('tiles-args.txt', 'w').write(' '.join(sys.argv[1:]))\n"

    def build(self, cover, bbox="", own="", abroad="", coarse=True):
        shadow_workers(
            self.work,
            {
                "dem/min-cover.py": f"print({cover})\n",
                "dem/fetch.sh": self.FETCH,
                "routing/dem-source.py": f"import sys\nprint({abroad!r} if len(sys.argv) > 2 else {own!r})\n",
                "routing/tiles.py": self.TILES,
                "terrain/abroad.py": f"print('asked for GLO-30')\nraise SystemExit({int(not coarse)})\n",
            },
        )
        os.chmod(os.path.join(self.work, "workers/dem/fetch.sh"), 0o755)
        self.put("data/region.osm.pbf")
        self.put("data/routing.osm.pbf")
        # GNU's `stat -c%s`, which macOS lacks
        with Stubs(sudo=OK, osmium=OK, stat=[{"match": ".*", "out": "5000\n"}]) as s:
            return self.bash(s, "workers/routing/build.sh", DEM_BBOX=bbox, ROUTING_COUNTRY="sk", REGION_NAME="Trnava")

    @needs("osmium", "pmtiles", "shapely", "numpy")
    def test_no_model_stops_the_network(self):
        r = self.build(95)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("no flat network goes out", r.stdout)

    @needs("osmium", "pmtiles", "shapely", "numpy")
    def test_a_region_without_any_model_may_be_flat(self):
        r = self.build(0)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("::warning::Routing has no height model for this region", r.stdout)

    def read(self, rel):
        path = os.path.join(self.work, rel)
        if not os.path.exists(path):
            return ""
        with open(path) as f:
            return f.read()

    # 831 a neighbour's tiles in the corner spread their heights over the whole region
    @needs("osmium", "pmtiles", "shapely", "numpy")
    def test_a_region_without_a_model_takes_no_neighbours_corner(self):
        for corner in (False, True):
            with self.subTest(corner=corner):
                if corner:
                    self.put("model")
                r = self.build(0, "15.995,46.83,17.162,48.12")
                self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
                self.assertEqual(self.read("fetched.txt"), "")
                self.assertIn("--region-key=", self.read("tiles-args.txt"))
                self.assertNotIn("--dem", self.read("tiles-args.txt"))
                shutil.rmtree(os.path.join(self.work, "workers"))

    # 831
    @needs("osmium", "pmtiles", "shapely", "numpy")
    def test_a_region_with_a_model_still_stops_without_it(self):
        r = self.build(95, "17,48,18,49")
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertEqual(self.read("fetched.txt").split(), ["dmr5", "sonny"])
        self.assertIn("no flat network goes out", r.stdout)
        self.assertEqual(self.read("tiles-args.txt"), "")

    # 831
    @needs("osmium", "pmtiles", "shapely", "numpy")
    def test_a_region_with_a_model_has_its_heights(self):
        self.put("model")
        r = self.build(95, "17,48,18,49")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("--dem=dem/dmr5/all.vrt", self.read("tiles-args.txt"))
        self.assertNotIn("--own-model", self.read("tiles-args.txt"))

    # 832 Sonny's corner tiles would have stood in for Austria's own model
    @needs("osmium", "pmtiles", "shapely", "numpy")
    def test_a_country_s_own_model_has_no_second(self):
        r = self.build(95, "15.995,46.83,17.162,48.12", own="bev")
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertEqual(self.read("fetched.txt").split(), ["bev"])
        self.assertIn("no flat network goes out", r.stdout)
        self.assertEqual(self.read("tiles-args.txt"), "")

    # 832
    @needs("osmium", "pmtiles", "shapely", "numpy")
    def test_a_country_s_own_model_gives_the_heights(self):
        self.put("model")
        r = self.build(95, "15.995,46.83,17.162,48.12", own="bev")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.read("fetched.txt").split(), ["bev"])
        self.assertIn("--dem=dem/bev/all.vrt", self.read("tiles-args.txt"))
        self.assertIn("--own-model", self.read("tiles-args.txt"))

    # 833 a neighbour that doesn't come costs the ground past the border, not the build
    @needs("osmium", "pmtiles", "shapely", "numpy")
    def test_the_neighbours_models_lie_beyond_the_own(self):
        self.put("model")
        self.put("lacks-bev")
        r = self.build(95, "15.5,48.5,17.7,49.7", own="dmr5g", abroad="dmr5 bev")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.read("fetched.txt").split(), ["dmr5g", "dmr5", "bev"])
        args = self.read("tiles-args.txt")
        self.assertIn("--dem=dem/dmr5g/all.vrt", args)
        self.assertIn("--dem-abroad=dem/dmr5/all.vrt", args)
        self.assertNotIn("--dem-abroad=dem/bev", args)
        self.assertIn("::warning::No tiles of the neighbour's model bev", r.stdout)

    # 834 the outline says where the border is; GLO-30 without an answer is only left out
    @needs("osmium", "pmtiles", "shapely", "numpy")
    def test_past_the_border_needs_the_state_s_outline(self):
        self.put("model")
        r = self.build(95, "15,50,16,51", own="dmr5g")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("::warning::No outline of the state", r.stdout)
        self.assertNotIn("--state", self.read("tiles-args.txt"))
        self.assertNotIn("--dem-coarse", self.read("tiles-args.txt"))
        self.put("data/state.geojson")
        for coarse in (True, False):
            with self.subTest(coarse=coarse):
                shutil.rmtree(os.path.join(self.work, "workers"))
                r = self.build(95, "15,50,16,51", own="dmr5g", coarse=coarse)
                self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
                self.assertIn("--state=data/state.geojson", self.read("tiles-args.txt"))
                self.assertEqual("--dem-coarse=dem/abroad.vrt" in self.read("tiles-args.txt"), coarse)

    # 833 a region of flat routing asks no neighbour either
    @needs("osmium", "pmtiles", "shapely", "numpy")
    def test_a_flat_region_asks_no_neighbour(self):
        self.put("model")
        r = self.build(0, "10.1,46.65,12.97,47.75", own="bev", abroad="dmr5")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.read("fetched.txt"), "")

    # 831 the app shows a dash for the climb by this word, not a measured zero
    @needs("osmium", "pmtiles", "shapely", "numpy")
    def test_a_flat_archive_says_it_has_no_heights(self):
        self.put(
            "roads.osm",
            '<osm version="0.6">'
            '<node id="1" version="1" lat="47.50" lon="16.50"/><node id="2" version="1" lat="47.51" lon="16.51"/>'
            '<way id="3" version="1"><nd ref="1"/><nd ref="2"/><tag k="highway" v="residential"/></way></osm>',
        )
        out = os.path.join(self.work, "flat.pmtiles")
        script = os.path.join(WORKERS, "routing/tiles.py")
        pbf = "--pbf=" + os.path.join(self.work, "roads.osm")
        subprocess.run(
            [sys.executable, script, pbf, "--out=" + out, "--region-key=burgenland", "--country=AT"],
            check=True,
            capture_output=True,
        )
        from pmtiles.reader import MmapSource, Reader

        with open(out, "rb") as f:
            text = json.dumps(Reader(MmapSource(f)).metadata())
        self.assertIn('"height": false', text.replace("\\", ""))
        self.assertIn('"profile": false', text.replace("\\", ""))


@needs_cmd("bash", "node")
class SignsAndRegulations(Work):
    def test_an_unreachable_collection_fails(self):
        shadow_workers(self.work, {})
        with Stubs(git=[{"match": "^clone", "exit": 128}]) as s:
            r = self.bash(s, "workers/transport/regulations.sh", RETRIES="2", RETRY_DELAY="0")
            self.assertEqual(len(s.calls("git")), 2, "it is tried again first")
        self.assertNotEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_the_builds_swallow_no_failure(self):
        for script, steps in {
            "transport/build.sh": ("speed.py", "roadsigns.sh", "regulations.sh"),
            "tiles/build.sh": ("signs.sh",),
        }.items():
            with open(os.path.join(WORKERS, script), encoding="utf-8") as f:
                commands = f.read().replace("\\\n", " ").splitlines()
            for step in steps:
                calls = [c for c in commands if step in c and not c.lstrip().startswith("#")]
                self.assertEqual(len(calls), 1, (script, step))
                self.assertNotRegex(calls[0], r"\|\||^\s*if ", (script, step))


@needs_cmd("bash")
class Icons(Work):
    def icons(self, broken):
        node = f"""#!/usr/bin/env bash
case "$*" in
  *allIconSources*) echo "liberty https://x/liberty" ;;
  *selectedIconSource*) echo liberty ;;
  *sprite.mjs*) echo '{{}}' > _site/sprites/liberty.json ;;
  *{broken}*) exit 1 ;;
esac
"""
        with Stubs(curl=OK) as s:
            s.script("node", node)
            shutil.rmtree(os.path.join(self.work, "_site"), ignore_errors=True)
            return s.run(
                ["bash", os.path.join(WORKERS, "assets", "icons.sh")], cwd=self.work, env=s.env(GITHUB_OUTPUT=self.out)
            )

    def test_images_that_cannot_be_baked_stop_the_build(self):
        for name in ("shields", "route-shields", "marks", "arrows", "custom-icons"):
            with self.subTest(name=name):
                r = self.icons(f"assets/{name}.mjs")
                self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
                self.assertIn(f"::error::workers/assets/{name}.mjs", r.stdout)

    def test_a_whole_set_goes_out(self):
        r = self.icons("nothing-broken")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.outputs()["available"], "liberty")


@needs_cmd("bash")
class PlaneAbroad(Work):
    # every python step does nothing but what the script reads back
    PYTHON = """#!/usr/bin/env bash
echo "$*" >> "$PYTHON_LOG"
case "$*" in
  *BORDER_BUFFER_M*) echo 3000 ;;
  *--names*) ;;
  *abroad.py*) exit "$ABROAD_EXIT" ;;
  *terrain/tiles.py*) mkdir -p terrain-png; echo 13 > terrain-png/maxzoom.txt ;;
  *terrain/pack.py*) echo tiles > terrain-out/terrain.pmtiles ;;
esac
"""

    def build(self, abroad):
        shutil.rmtree(self.work)
        os.makedirs(os.path.join(self.work, "steps-out"))
        nothing = "#!/usr/bin/env bash\n"
        shadow_workers(self.work, {"dem/fetch.sh": nothing, "terrain/check-built.sh": nothing})
        for script in ("dem/fetch.sh", "terrain/check-built.sh"):
            os.chmod(os.path.join(self.work, "workers", script), 0o755)
        self.put("data/state.geojson")
        log = os.path.join(self.work, "python.log")
        with Stubs(sudo=OK) as s:
            s.script("python3", self.PYTHON)
            r = self.bash(
                s,
                "workers/terrain/build.sh",
                DEM_BBOX="17,48,18,49",
                SHADING_SOURCE="sonny",
                TERRAIN_STORE="dem-terrain",
                PYTHON_LOG=log,
                ABROAD_EXIT=str(abroad),
            )
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        with open(log) as f:
            return "--put" in f.read(), self.outputs()["plane_abroad"]

    def test_only_ground_beyond_the_border_is_stored(self):
        self.assertEqual(self.build(0), (True, "false"))
        self.assertEqual(self.build(1), (False, "true"))

    def test_the_cache_does_not_keep_the_plane(self):
        with open(os.path.join(os.path.dirname(WORKERS), ".github", "workflows", "dem-layers.yml")) as f:
            self.assertEqual(f.read().count("steps.terrain.outputs.plane_abroad != 'true'"), 1)


@needs("numpy", "PIL")
class ShadingTiles(unittest.TestCase):
    def build(self, failed):
        shading = worker("rocks-shading/build.py")

        def fetch_all(self, z, x0, y0, x1, y1):
            self.n_ok, self.n_fail = 1, failed
            return 0.0

        with tempfile.TemporaryDirectory() as tmp:
            args = ["build.py", "--bbox=19.9,49.0,20.4,49.3", "--zoom=14", f"--cache-dir={tmp}", f"--out={tmp}/r.gpkg"]
            with (
                mock.patch.object(sys, "argv", args),
                mock.patch.object(shading.Fetcher, "fetch_all", fetch_all),
                mock.patch.object(shading, "write_downloaded", side_effect=InterruptedError),
                redirect_stdout(io.StringIO()),
                redirect_stderr(io.StringIO()) as err,
            ):
                return shading.main(), err.getvalue()

    def test_a_mosaic_with_blank_spots_stops_the_rocks(self):
        code, err = self.build(failed=500)
        self.assertEqual(code, 1)
        self.assertIn("::error::500 of", err)

    def test_a_few_lost_tiles_do_not(self):
        with self.assertRaises(InterruptedError):
            self.build(failed=1)


class CzechBlocks(unittest.TestCase):
    def cell(self, points, fails=(0,)):
        """One cell of two blocks, the ones in `fails` refused by PDAL with `points` in them."""
        czech = worker("drive/czech.py")
        name = czech.cell_names()[0]

        def run(command):
            with open(command[2]) as f:
                stages = json.load(f)
            if "--metadata" in command:
                stats = {"statistic": [{"count": points}]} if points else {}
                with open(command[-1], "w") as f:
                    json.dump({"stages": {"filters.stats": stats}}, f)
                return
            out = stages[-1]["filename"]
            if any(out.endswith(f"block-{i}.tif") for i in fails):
                raise RuntimeError("pdal failed (1): Out of memory")
            open(out, "w").close()

        def fetch(url, path, size):
            with czech.zipfile.ZipFile(path, "w") as z:
                z.writestr("sheet.laz", b"points")

        warped = []
        net = mock.Mock(run=run, fetch=fetch, remote_size=lambda url: 1)
        net.warp_cell = lambda parts, *_: warped.extend(os.path.basename(p) for p in parts)
        box = (500_000, 5_480_000, 520_000, 5_490_000)
        with (
            tempfile.TemporaryDirectory() as work,
            mock.patch.object(czech.grid50, "envelope", return_value=box),
            mock.patch.object(czech, "read_feed", return_value=""),
            mock.patch.object(czech, "sheets_in", return_value=["500_5480", "512_5480"]),
        ):
            czech.build_cell(name, work, net)
        return warped

    def test_a_block_full_of_points_that_fails_stops_the_cell(self):
        with self.assertRaisesRegex(RuntimeError, "Out of memory"):
            self.cell(points=50_000)

    def test_a_block_with_next_to_no_points_stays_empty(self):
        for points in (0, 3):
            self.assertEqual(self.cell(points=points), ["block-1.tif"])


if __name__ == "__main__":
    unittest.main()
