import io
import json
import os
import subprocess
import tempfile
import unittest
from contextlib import redirect_stdout
from unittest import mock

from load import worker

catalog = worker("deploy/catalog.py")
merge = worker("deploy/catalog-merge.py").merge
packages = catalog.packages
folder = catalog.folder


def record(fid, name="trnavsky.zip"):
    return {"file": name, "link": folder.file_link(fid), "download": folder.download_link(fid)}


class Names(unittest.TestCase):
    def test_split_test(self):
        self.assertEqual(catalog.split_test("vysoke_tatry_test4km2"), ("vysoke_tatry", "4"))
        self.assertEqual(catalog.split_test("x_test0.5km2"), ("x", "0.5"))
        self.assertEqual(catalog.split_test("vysoke_tatry"), ("vysoke_tatry", ""))
        self.assertEqual(catalog.split_test("x_testerkm2"), ("x_testerkm2", ""))
        # 782 a range's test is dashed
        self.assertEqual(catalog.split_test("velka-fatra-test4km2"), ("velka-fatra", "4"))
        self.assertEqual(catalog.split_test("pieniny-test0-5km2"), ("pieniny", "0.5"))

    def test_catalog_file(self):
        with mock.patch.dict(os.environ, {"TEST_KM2": "0"}):
            self.assertEqual(catalog.catalog_file(), "maps.json")
        with mock.patch.dict(os.environ, {"TEST_KM2": "4"}):
            self.assertEqual(catalog.catalog_file(), "maps-test.json")
            self.assertEqual(catalog.catalog_file("maps-test.json"), "maps-test.json")
            self.assertEqual(catalog.catalog_file(""), "")

    def test_catalog_name_never_made_up(self):
        regions = {"trnavsky": {"name": "Trnavský kraj"}}
        self.assertEqual(catalog.catalog_name(regions, "trnavsky", "region"), "Trnavský kraj")
        self.assertEqual(
            catalog.catalog_name(regions, "trnavsky_test4km2", "region"), "Trnavský kraj – quick test 4 km²"
        )
        self.assertEqual(catalog.catalog_name({}, "neznamy", "region"), "neznamy")

    def test_registry_rename_reaches_the_catalog(self):
        regions = {"kosicky": {"name": "Košice Region"}}
        node = {"name": "Košický kraj"}
        catalog.name_node(node, regions, "kosicky", "region")
        self.assertEqual(node["name"], "Košice Region")
        test = {"name": "Košický kraj – quick test 4 km²"}
        catalog.name_node(test, regions, "kosicky_test4km2", "region")
        self.assertEqual(test["name"], "Košice Region – quick test 4 km²")
        unknown = {"name": "Kept"}
        catalog.name_node(unknown, {}, "neznamy", "region")
        self.assertEqual(unknown["name"], "Kept")
        fresh = {}
        catalog.name_node(fresh, {}, "neznamy", "region")
        self.assertEqual(fresh["name"], "neznamy")

    def test_countries_are_english_regions_native(self):
        regions = catalog.map_settings.regions()
        self.assertEqual(regions["slovensko"]["name"], "Slovakia")
        self.assertEqual(regions["kosicky"]["name"], "Košický kraj")
        slovak = ("Slovensko", "Česko", "Rakúsko", "Navigácia", "Svet")
        for key, r in regions.items():
            if r.get("admin_level") == 2:
                for word in slovak:
                    self.assertNotIn(word, r["name"], key)

    def test_tiles_paths(self):
        man = {"dem": "https://x/tiles/trnavsky-terrain.pmtiles"}
        reg = {"pmtiles": "tiles/t.pmtiles", "trails": "tiles/t-trails.pmtiles", "bbox": [1, 2, 3, 4]}
        self.assertEqual(
            catalog.tiles_paths(man, reg),
            {
                "pmtiles": "tiles/t.pmtiles",
                "trails": "tiles/t-trails.pmtiles",
                "terrain": "tiles/trnavsky-terrain.pmtiles",
            },
        )
        self.assertNotIn("terrain", catalog.tiles_paths({"dem": "https://aws/{z}/{x}/{y}.png"}, reg))

    def test_advanced_terrain_travels_in_the_catalog(self):
        # 590 the advanced height model is a package of its own, beside `terrain`
        reg = {"terrain_advanced": "tiles/b-terrain-advanced.pmtiles"}
        self.assertEqual(catalog.tiles_paths({}, reg), {"terrain_advanced": "tiles/b-terrain-advanced.pmtiles"})


class RegionIds(unittest.TestCase):
    def setUp(self):
        self.regions = catalog.map_settings.regions()

    def test_osmfr_path(self):
        names = catalog.names
        self.assertEqual(names.osmfr_id("europe/slovakia-latest.osm.pbf"), "slovakia")
        self.assertEqual(
            names.osmfr_id(
                "https://download.openstreetmap.fr/extracts/europe/france/rhone_alpes/savoie-latest.osm.pbf"
            ),
            "france-rhone_alpes-savoie",
        )
        self.assertEqual(names.osmfr_id("north-america/us-west/california-latest"), "us_west-california")
        self.assertEqual(names.osmfr_id("russia/ural_federal_district-latest"), "russia-ural_federal_district")

    def test_registry_ids_are_unique_and_follow_osmfr(self):
        ids = [r["id"] for r in self.regions.values()]
        self.assertEqual(len(ids), len(set(ids)))
        for key, r in self.regions.items():
            self.assertRegex(r["id"], r"^[a-z0-9_]+(-[a-z0-9_]+)*$", key)
            if r.get("osmfr"):
                path = f"{r['osmfr']['dir']}/{r['osmfr']['slugs'][0]}"
                self.assertEqual(r["id"], catalog.names.osmfr_id(path), key)

    def test_every_node_stamped(self):
        data = {
            "_comment": "x",
            "slovensko": {
                "regions": {"presovsky": {"subregions": {"pieniny": {}}}, "presovsky_test4km2": {}},
                "subregions": {"vysoke_tatry": {}},
            },
            "austria": {"regions": {"tirol": {}}},
        }
        catalog.stamp_ids(data, self.regions)
        sk = data["slovensko"]
        self.assertEqual(sk["id"], "slovakia")
        self.assertEqual(sk["regions"]["presovsky"]["id"], "slovakia-presovsky")
        self.assertEqual(sk["regions"]["presovsky"]["subregions"]["pieniny"]["id"], "slovakia-presovsky-pieniny")
        self.assertEqual(sk["regions"]["presovsky_test4km2"]["id"], "slovakia-presovsky_test4km2")
        self.assertEqual(sk["subregions"]["vysoke_tatry"]["id"], "slovakia-vysoke_tatry")
        self.assertEqual(data["austria"]["regions"]["tirol"]["id"], "austria-tirol")
        self.assertNotIn("id", data)


class Migrate(unittest.TestCase):
    def test_old_keys_become_today(self):
        old, new = next((o, n) for o, n in packages.legacy().items() if n != "base")
        data = {
            "_comment": "x",
            "slovensko": {
                "regions": {"trnavsky": {"maps": {old: {"popis": "d"}, "base": {"casti": {"trasy": {"popis": "t"}}}}}}
            },
        }
        maps = catalog.migrate(data)["slovensko"]["regions"]["trnavsky"]["maps"]
        self.assertNotIn(old, maps)
        self.assertEqual(maps[new], {"description": "d"})
        self.assertEqual(maps["base"], {"parts": {"trails": {"description": "t"}}})


class Prune(unittest.TestCase):
    def test_live_kept_dead_revived_or_dropped(self):
        maps = {
            "base": dict(record("A"), formats={"zip": record("A"), "aar": record("B", "trnavsky.aar")}),
            "trails": record("C", "trnavsky-trails.zip"),
            "water": record("D", "trnavsky-water.zip"),
        }
        live = {"A": "trnavsky.zip", "E": "trnavsky-trails.zip"}
        fixed, dropped = catalog.prune_dead(maps, live)
        self.assertEqual(fixed, ["trails (trnavsky-trails.zip)"])
        self.assertEqual(sorted(dropped), ["base/aar (trnavsky.aar)", "water (trnavsky-water.zip)"])
        self.assertEqual(list(maps["base"]["formats"]), ["zip"])
        self.assertEqual(catalog.link_id(maps["trails"]), "E")
        self.assertNotIn("water", maps)

    def test_protected_and_ambiguous(self):
        maps = {"base": record("A")}
        self.assertEqual(catalog.prune_dead(maps, {}, protected=("A",)), ([], []))
        twice = {"X": "trnavsky.zip", "Y": "trnavsky.zip"}
        self.assertEqual(catalog.revival(record("A"), twice), "")

    def test_top_follows_a_live_format(self):
        maps = {"base": dict(record("OLD"), formats={"aar": record("B", "t.aar")})}
        catalog.prune_dead(maps, {"B": "t.aar"})
        self.assertEqual(catalog.link_id(maps["base"]), "B")


class Write(unittest.TestCase):
    def test_package_record(self):
        maps = {}
        with mock.patch.dict(os.environ, {"GITHUB_RUN_NUMBER": "7"}):
            catalog.write_package(maps, "", "t.aar", 10, "B", "aar", sha="s1")
            catalog.write_package(maps, "", "t.zip", 20, "A", "zip", at_ts=1)
        base = maps["base"]
        self.assertEqual(sorted(base["formats"]), ["aar", "zip"])
        self.assertEqual((base["file"], base["run"]), ("t.zip", "7"), "the top mirrors the ZIP")
        self.assertEqual(base["app"], packages.package("base")["app"])

    def test_a_country_says_who_brings_the_2_m_heights(self):
        # 828 said once however often it is written, and never where it isn't true
        plain = catalog.packages.package("terrain")["app_detail"]
        finer = {"maps": {"terrain_advanced": {}}}

        def detail(maps, regions):
            node = {"maps": {"terrain": {"detail": plain}, **maps}, "regions": regions}
            catalog.name_finer_heights(node)
            catalog.name_finer_heights(node)
            return node["maps"]["terrain"]["detail"]

        self.assertEqual(detail({}, {"a": {}, "b": finer}), plain + "; the 2 m heights come with its regions")
        self.assertEqual(detail({}, {"a": {"maps": {}}}), plain)
        self.assertEqual(detail({}, {}), plain)
        self.assertEqual(detail({"terrain_advanced": {}}, {"b": finer}), plain)
        node = {"maps": {"contours": {}}, "regions": {"b": finer}}
        catalog.name_finer_heights(node)
        self.assertEqual(node["maps"], {"contours": {}})

    def test_dates_are_unix_seconds_only(self):
        # 562: a catalog dated twice carried an ISO text that had to agree with the seconds
        maps = {}
        catalog.write_package(maps, "", "t.zip", 20, "A", "zip", at_ts=1760207752)
        self.assertEqual(maps["base"]["updated_ts"], 1760207752)
        self.assertNotIn("updated_at", maps["base"])
        self.assertIsInstance(catalog.now(), int)

    def test_unchanged_isnt_rewritten(self):
        with tempfile.TemporaryDirectory() as tmp, redirect_stdout(io.StringIO()):
            path = os.path.join(tmp, "maps.json")
            self.assertTrue(catalog.write(path, {"b": 1, "a": {"č": 2}}, "x"))
            with open(path, encoding="utf-8") as f:
                self.assertEqual(f.read(), '{"a":{"č":2},"b":1}\n')
            self.assertFalse(catalog.write(path, {"a": {"č": 2}, "b": 1}, "x"))

    def test_parts(self):
        maps = {"base": {"parts": {"old": {}}}}
        catalog.write_parts(maps, {"trails": {"size": 0}})
        self.assertEqual(maps["base"]["parts"], {"trails": {"size": 0}})
        catalog.write_parts(maps, {})
        self.assertNotIn("parts", maps["base"])
        other = {}
        catalog.write_parts(other, {"trails": {}})
        self.assertEqual(other, {})


class Unchanged(unittest.TestCase):
    """390: a range rebuilt with one new layer uploaded all of its 1 GB again."""

    def published(self, sha="s1", fid="Z1"):
        rec = dict(
            record(fid, "vysoke_tatry-terrain.zip"),
            sha256=sha,
            run="9",
            updated_at="2026-10-27T14:33:59Z",
            updated_ts=1,
            size=5,
        )
        return {"terrain": dict(rec, formats={"zip": rec})}

    def test_same_contents_on_drive_is_kept(self):
        maps = self.published()
        self.assertEqual(catalog.unchanged(maps, "terrain", "zip", "s1", {"Z1": "x"})["run"], "9")
        self.assertIsNone(catalog.unchanged(maps, "terrain", "zip", "s2", {"Z1": "x"}))
        self.assertIsNone(catalog.unchanged(maps, "terrain", "zip", "s1", {}), "gone from Drive")
        self.assertIsNone(catalog.unchanged(maps, "terrain", "zip", "s1", None), "Drive unknown")
        self.assertIsNone(catalog.unchanged(maps, "terrain", "aar", "s1", {"Z1": "x"}))
        self.assertIsNone(catalog.unchanged(maps, "water", "zip", "s1", {"Z1": "x"}))

    def test_published_maps_of_a_range_and_a_region(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "maps.json")
            with open(path, "w") as f:
                json.dump(
                    {
                        "mountains": {"ranges": {"vysoke_tatry": {"maps": self.published()}}},
                        "slovensko": {"regions": {"trnavsky": {"maps": {"water": {}}}}},
                    },
                    f,
                )
            self.assertIn("terrain", catalog.published_maps(path, ["mountains", "vysoke_tatry"]))
            self.assertIn("water", catalog.published_maps(path, ["slovensko", "trnavsky"]))
            self.assertEqual(catalog.published_maps(path, ["slovensko", "nitriansky"]), {})
            self.assertEqual(catalog.published_maps(os.path.join(tmp, "none.json"), ["x"]), {})

    def test_kept_package_keeps_its_date_and_run(self):
        with (
            tempfile.TemporaryDirectory() as tmp,
            redirect_stdout(io.StringIO()),
            mock.patch.dict(os.environ, {"GITHUB_RUN_NUMBER": "10", "MOUNTAIN_COUNTRY": "slovensko"}),
        ):
            path = os.path.join(tmp, "maps.json")
            with open(path, "w") as f:
                json.dump({"mountains": {"ranges": {"vysoke_tatry": {"maps": self.published()}}}}, f)
            uploaded = [
                ("terrain", "vysoke_tatry-terrain.zip", 5, "Z1", "zip", "s1"),
                ("water", "vysoke_tatry-water.zip", 3, "W1", "zip", "w1"),
            ]
            catalog.write_catalog(
                path,
                ["mountains", "vysoke_tatry"],
                catalog.map_settings.regions(),
                uploaded,
                {"regions": {}},
                owns=["terrain", "water"],
            )
            with open(path) as f:
                maps = json.load(f)["mountains"]["ranges"]["vysoke_tatry"]["maps"]
        self.assertEqual((maps["terrain"]["run"], maps["terrain"]["updated_ts"]), ("9", 1))
        self.assertEqual(maps["terrain"]["formats"]["zip"]["run"], "9")
        self.assertEqual(maps["water"]["run"], "10")


class OnlineAerial(unittest.TestCase):
    # 503: the app loads a source's zooms past its packages from this server
    def test_only_an_https_source_with_a_depth_is_named(self):
        sources = {
            "deep": {"url": "https://a/{z}/{x}/{y}.jpg", "maxzoom": 17, "online_maxzoom": 19},
            "offline": {"url": "https://b/{z}/{x}/{y}.jpg", "maxzoom": 17},
            "plain": {"url": "http://c/{z}/{x}/{y}.jpg", "online_maxzoom": 19},
        }
        self.assertEqual(
            catalog.online_aerial(sources), {"deep": {"online": "https://a/{z}/{x}/{y}.jpg", "online_maxzoom": 19}}
        )

    # 503: a top-level key would read as a country, so it sits in the mountains category
    def test_named_under_mountains_and_dropped_when_gone(self):
        data = {"mountains": {"ranges": {}}, "slovensko": {}}
        catalog.name_online_aerial(data, {"a": {"url": "https://a", "online_maxzoom": 19}})
        self.assertEqual(data["mountains"]["aerial_sources"], {"a": {"online": "https://a", "online_maxzoom": 19}})
        catalog.name_online_aerial(data, {})
        self.assertNotIn("aerial_sources", data["mountains"])
        countries = {"slovensko": {}}
        catalog.name_online_aerial(countries, {"a": {"url": "https://a", "online_maxzoom": 19}})
        self.assertEqual(countries, {"slovensko": {}})

    # 503: the summer photos' own server goes two zooms past their packages
    def test_the_settings_name_freemap(self):
        online = catalog.online_aerial(catalog.map_settings.aerial_sources())
        self.assertEqual(online["ofmozaika_sk"]["online_maxzoom"], 19)

    # 503
    def test_a_range_write_names_the_sources(self):
        with (
            tempfile.TemporaryDirectory() as tmp,
            redirect_stdout(io.StringIO()),
            mock.patch.dict(os.environ, {"GITHUB_RUN_NUMBER": "10", "MOUNTAIN_COUNTRY": "slovensko"}),
        ):
            path = os.path.join(tmp, "maps.json")
            catalog.write_catalog(
                path,
                ["mountains", "vysoke_tatry"],
                catalog.map_settings.regions(),
                [("water", "vysoke_tatry-water.zip", 3, "W1", "zip", "w1")],
                {"regions": {}},
                owns=["water"],
            )
            with open(path) as f:
                written = json.load(f)["mountains"]
        self.assertIn("ofmozaika_sk", written["aerial_sources"])

    # 507: only range builds named them, so a catalog of region builds since 503 had none
    def test_a_region_write_names_the_sources_too(self):
        with (
            tempfile.TemporaryDirectory() as tmp,
            redirect_stdout(io.StringIO()),
            mock.patch.dict(os.environ, {"GITHUB_RUN_NUMBER": "10"}),
        ):
            path = os.path.join(tmp, "maps.json")
            with open(path, "w") as f:
                json.dump({"mountains": {"ranges": {}}}, f)
            catalog.write_catalog(
                path,
                ["slovensko", "bratislavsky"],
                catalog.map_settings.regions(),
                [("terrain", "bratislavsky-terrain.zip", 5, "Z2", "zip", "c" * 64)],
                {"regions": {}},
                owns=["terrain"],
            )
            with open(path) as f:
                written = json.load(f)["mountains"]
        self.assertIn("ofmozaika_sk", written["aerial_sources"])


class Merge(unittest.TestCase):
    def test_three_way(self):
        base = {"sk": {"a": 1, "b": 1, "gone": 1}}
        mine = {"sk": {"a": 2, "b": 1}}
        theirs = {"sk": {"a": 1, "b": 3, "gone": 1, "new": 4}, "cz": {}}
        self.assertEqual(merge(base, mine, theirs), {"sk": {"a": 2, "b": 3, "new": 4}, "cz": {}})

    def test_untouched_keys_keep_theirs(self):
        self.assertEqual(merge({"x": 1}, {"x": 1}, {"x": 9}), {"x": 9})


class Packages(unittest.TestCase):
    def test_registry_holds_together(self):
        keys = packages.keys()
        self.assertEqual(len(keys), len(set(keys)))
        self.assertIn("base", keys)
        for old, new in packages.legacy().items():
            self.assertNotIn(old, keys, f"{old} is both legacy and live")
        for p in packages.listing():
            if p.get("part_of"):
                self.assertIn(p["part_of"], keys)
                self.assertIn(p["key"], packages.subpackages(p["part_of"]))

    def test_unknown_package_is_an_error(self):
        with self.assertRaises(SystemExit):
            packages.package("neexistuje")

    def test_credits_follow_the_model(self):
        dem = [p["key"] for p in packages.listing() if any(s.startswith("dem:") for s in p.get("sources") or ())]
        self.assertTrue(dem)
        a = packages.credits(dem[0], {"contours": "sonny", "rocks": "sonny", "shading": "sonny"})
        b = packages.credits(dem[0], {"contours": "dmr5", "rocks": "dmr5", "shading": "dmr5"})
        self.assertTrue(a and b)
        self.assertNotEqual(a, b)
        self.assertEqual(
            packages.credits(dem[0], {"contours": "?"}), packages.credits(dem[0], {"contours": packages.DEFAULT_MODEL})
        )

    # 835 the ground past the state border is Copernicus', and no map said so
    def test_the_hillshading_credits_the_ground_past_the_border(self):
        def holders(**env):
            with (
                tempfile.TemporaryDirectory() as tmp,
                redirect_stdout(io.StringIO()),
                mock.patch.dict(os.environ, {"GITHUB_RUN_NUMBER": "10", **env}),
            ):
                path = os.path.join(tmp, "maps.json")
                catalog.write_catalog(
                    path,
                    ["slovensko", "bratislavsky"],
                    catalog.map_settings.regions(),
                    [(kind, f"b-{kind}.zip", 5, "Z", "zip", "c" * 64) for kind in ("terrain", "contours")],
                    {"regions": {}},
                    only="terrain",
                )
                with open(path) as f:
                    maps = json.load(f)["slovensko"]["regions"]["bratislavsky"]["maps"]
            return {k: [c["holder"].split(" ")[0] for c in maps[k]["credits"]] for k in maps}, maps

        got, maps = holders(TERRAIN_SOURCE="bev", TERRAIN_ABROAD_SOURCE="copernicus")
        self.assertEqual((got["terrain"][0], got["terrain"][-1]), ("Richard", "DLR"))
        self.assertNotIn("ÚGKK", got["terrain"], "rebuilt alone, it still names its own model")
        self.assertNotIn("DLR", got["contours"])
        self.assertIn("produced using Copernicus WorldDEM-30 ©", maps["terrain"]["credits"][-1]["work"])
        self.assertIn("do not incur any liability", maps["terrain"]["credits"][-1]["work"])
        self.assertNotIn("DLR", holders(TERRAIN_SOURCE="bev", TERRAIN_ABROAD_SOURCE="")[0]["terrain"])

    # 835
    def test_the_build_hands_the_foreign_ground_on(self):
        root = os.path.join(os.path.dirname(__file__), "..", "..")

        def text(*path):
            with open(os.path.join(root, *path), encoding="utf-8") as f:
                return f.read()

        build = text("workers", "terrain", "build.sh")
        self.assertIn('echo "abroad_source=$ABROAD_SOURCE" >> "$GITHUB_OUTPUT"', build)
        rule = build[build.index('ABROAD_SOURCE=""') : build.index('echo "abroad_source=')]
        with tempfile.TemporaryDirectory() as tmp:
            os.makedirs(os.path.join(tmp, "data"))
            for cut, plane, outline, want in (
                ("whole", "false", True, "copernicus"),
                ("whole", "true", True, ""),
                ("whole", "false", False, ""),
                ("tatry", "false", True, ""),
            ):
                with self.subTest(cut=cut, plane=plane, outline=outline):
                    with open(os.path.join(tmp, "data", "state.geojson"), "w") as f:
                        f.write("{}" if outline else "")
                    said = subprocess.run(
                        ["bash", "-euc", f'CUT_KEY={cut} PLANE_ABROAD={plane}\n{rule}echo "$ABROAD_SOURCE"'],
                        cwd=tmp,
                        capture_output=True,
                        text=True,
                        check=True,
                    )
                    self.assertEqual(said.stdout.strip(), want)
        flows = os.path.join(".github", "workflows")
        self.assertIn("value: ${{ jobs.terrain.outputs.abroad_source }}", text(flows, "dem-layers.yml"))
        for flow in ("build-map-region.yml", "regenerate-region.yml"):
            got = text(flows, flow)
            self.assertEqual(
                got.count("TERRAIN_ABROAD_SOURCE: ${{ needs.dem.outputs.terrain_abroad_source }}"),
                got.count("TERRAIN_SOURCE: ${{ needs.dem.outputs.terrain_dem_source }}"),
                flow,
            )

    def test_photo_credits_follow_the_source(self):
        settings = packages.map_settings.load()
        settings["sources"]["aerial"]["other"] = {"season": "summer", "url": "u", "credits": ["osm"]}
        got = packages.credits("aerial_summer", {"aerial_summer": "other"}, settings)
        self.assertEqual([c["holder"] for c in got], ["OpenStreetMap contributors"])
        mosaic = packages.credits("aerial_summer", {"aerial_summer": "ofmozaika_sk"}, settings)
        self.assertEqual([c["holder"] for c in mosaic], ["GKÚ Bratislava, NLC Zvolen", "freemap.sk"])
        self.assertEqual(
            packages.credits("aerial_summer", {}, settings), mosaic, "a manifest from before the source was recorded"
        )


if __name__ == "__main__":
    unittest.main()


class Rebuild(unittest.TestCase):
    """380: Bratislava's .aar job was cancelled and every package lost its .aar."""

    def test_old_aar_kept_until_replaced(self):
        with tempfile.TemporaryDirectory() as tmp, redirect_stdout(io.StringIO()):
            path = os.path.join(tmp, "maps.json")
            old = dict(
                record("Z1", "bratislavsky-terrain.zip"),
                formats={
                    "zip": record("Z1", "bratislavsky-terrain.zip"),
                    "aar": record("A1", "bratislavsky-terrain.aar"),
                },
            )
            with open(path, "w") as f:
                json.dump({"slovensko": {"regions": {"bratislavsky": {"maps": {"terrain": old}}}}}, f)
            regions = catalog.map_settings.regions()
            uploaded = [("terrain", "bratislavsky-terrain.zip", 5, "Z2", "zip", "c" * 64)]
            catalog.write_catalog(
                path, ["slovensko", "bratislavsky"], regions, uploaded, {"regions": {}}, owns=["terrain"]
            )
            with open(path) as f:
                terrain = json.load(f)["slovensko"]["regions"]["bratislavsky"]["maps"]["terrain"]
        self.assertEqual(catalog.link_id(terrain["formats"]["zip"]), "Z2")
        self.assertEqual(
            catalog.link_id(terrain["formats"].get("aar")),
            "A1",
            "a cancelled .aar job left the region with nothing the app opens",
        )
        self.assertEqual(catalog.link_id(terrain), "Z2", "the top mirrors the new ZIP")
