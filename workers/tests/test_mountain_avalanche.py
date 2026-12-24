"""723 A range's avalanche elevation bands and its own bulletin, published per micro-region."""

import hashlib
import io
import json
import os
import re
import shutil
import tempfile
import unittest
from contextlib import redirect_stdout
from unittest import mock

from load import FIXTURES, WORKERS, worker

ROOT = os.path.dirname(WORKERS)
avalanche = worker("mountain/avalanche.py")
manifest = worker("mountain/manifest.py")
collect = worker("avalanche/collect.py")
catalog = worker("deploy/catalog.py")
files = worker("deploy/files.py")
map_settings = worker("lib/map_settings.py")

EAWS = os.path.join(ROOT, "config", "eaws")
ELEVATION = os.path.join(EAWS, "SK_micro-regions_elevation.geojson.json")
CLEAR = {k: "" for k in ("REGION_KEY", "EAWS", "GITHUB_REPOSITORY", "AREA_BBOX", "MOUNTAIN_COUNTRY")}


def env(**kw):
    return mock.patch.dict(os.environ, {**CLEAR, **kw})


def quiet(fn, *args, **kwargs):
    with redirect_stdout(io.StringIO()):
        return fn(*args, **kwargs)


def band(eaws, elevation, line=1800, threshold=2700):
    return {
        "type": "Feature",
        "properties": {
            "id": eaws,
            "elevation": elevation,
            "elevation line_visualization": line,
            "threshold": threshold,
            "start_date": None,
        },
        "geometry": {"type": "Polygon", "coordinates": [[[19.12345678, 49.1], [19.2, 49.1], [19.2, 49.2]]]},
    }


def bulletin(bid, regions, source="laviny-sk", lang="sk", translations=None):
    out = {
        "bulletinID": bid,
        "lang": lang,
        "regions": [{"regionID": r} for r in regions],
        "customData": {"RIKI": {"sourceID": source}},
    }
    if translations:
        out["translations"] = translations
    return out


def doc(bulletins):
    return {
        "$schema": collect.SCHEMA,
        "version": 1,
        "generatedAt": "2026-12-17T16:15:00Z",
        "languages": ["de", "en", "sk"],
        "sources": [{"id": "laviny-sk"}, {"id": "avalanche-report"}],
        "duplicates": [],
        "bulletins": bulletins,
    }


class Bands(unittest.TestCase):
    def setUp(self):
        self.site = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.site)

    def test_a_range_gets_its_micro_regions_two_bands(self):
        # 723 SK-02 from the vendored file: low then high, the line in metres, coordinates rounded
        path = quiet(avalanche.write, self.site, "vysoke-tatry-zapad", "SK-02")
        self.assertEqual(path, os.path.join(self.site, "tiles", "vysoke-tatry-zapad-avalanche-elevation.geojson"))
        with open(path, encoding="utf-8") as f:
            got = json.load(f)
        props = [f["properties"] for f in got["features"]]
        self.assertEqual([p["elevation"] for p in props], ["low", "high"])
        self.assertEqual({p["id"] for p in props}, {"SK-02"})
        self.assertEqual({(p["elevation_line"], p["threshold"]) for p in props}, {(1800, 2700)})
        self.assertNotIn("start_date", props[0])
        self.assertNotIn("crs", got)
        point = got["features"][0]["geometry"]["coordinates"][0][0][0]
        self.assertTrue(all(len(str(v).split(".")[-1]) <= 6 for v in point), point)

    def test_a_band_keeps_its_shape_and_drops_what_the_app_does_not_read(self):
        # 723 a polygon at six decimals, the start and end dates left out
        got = avalanche.band(band("SK-01", "high"))
        self.assertEqual(
            got["properties"], {"id": "SK-01", "elevation": "high", "elevation_line": 1800, "threshold": 2700}
        )
        self.assertEqual(got["geometry"]["coordinates"][0][0], [19.123457, 49.1])

    def test_a_band_without_numbers_has_no_line(self):
        # 723 the edge: EAWS leaves the line out, the band still draws
        feature = band("SK-01", "low")
        feature["properties"].update({"elevation line_visualization": None, "threshold": "x"})
        got = avalanche.band(feature)
        self.assertNotIn("elevation_line", got["properties"])
        self.assertNotIn("threshold", got["properties"])

    def test_bands_come_low_first_whatever_the_file_says(self):
        # 723 high before low in the file
        data = {"features": [band("SK-01", "high"), band("SK-02", "low"), band("SK-01", "low")]}
        got = avalanche.bands("SK-01", load=lambda path: data)
        self.assertEqual([f["properties"]["elevation"] for f in got["features"]], ["low", "high"])

    def test_a_range_without_eaws_gets_no_file(self):
        # 723 pieniny and slovensky-raj: EAWS draws no region
        self.assertIsNone(quiet(avalanche.write, self.site, "pieniny", ""))
        self.assertFalse(os.path.exists(os.path.join(self.site, "tiles")))

    def test_an_unknown_micro_region_fails(self):
        # 723 an id the vendored file lacks stops the build
        with self.assertRaises(SystemExit) as caught:
            avalanche.bands("SK-99")
        self.assertIn("SK-99", str(caught.exception))

    def test_a_country_not_vendored_fails(self):
        # 723 the edge: a range in a country whose bands are not in config/eaws
        with self.assertRaises(SystemExit) as caught:
            avalanche.bands("PL-01")
        self.assertIn("PL_micro-regions_elevation", str(caught.exception))

    def test_main_reads_the_key_and_the_id_from_the_environment(self):
        # 723 as the publish job calls it
        with env(REGION_KEY="zapadne-tatry", EAWS="SK-03"):
            self.assertEqual(quiet(avalanche.main, [self.site]), 0)
        self.assertTrue(os.path.isfile(avalanche.path_for(self.site, "zapadne-tatry")))

    def test_every_range_with_eaws_has_its_bands(self):
        # 723 the vendored file holds every micro-region the settings name
        for key, entry in map_settings.plain(map_settings.mountains()).items():
            if entry.get("eaws"):
                got = avalanche.bands(entry["eaws"])
                # 781 switzerland's regions aren't split by height: one band
                self.assertEqual(len(got["features"]), 1 if entry["eaws"].startswith("CH-") else 2, key)


class Vendored(unittest.TestCase):
    def test_the_file_is_what_source_json_says(self):
        # 723 where from and its sha256
        with open(os.path.join(EAWS, "source.json"), encoding="utf-8") as f:
            source = json.load(f)
        with open(ELEVATION, "rb") as f:
            digest = hashlib.sha256(f.read()).hexdigest()
        self.assertEqual(source["sha256"]["SK_micro-regions_elevation.geojson.json"], digest)
        self.assertTrue(source["elevation"].endswith("/SK_micro-regions_elevation.geojson.json"))

    def test_tirols_bands_are_what_source_json_says(self):
        # 734 karwendel's bands come from tirol's file, vendored under austria's code
        with open(os.path.join(EAWS, "source.json"), encoding="utf-8") as f:
            source = json.load(f)
        name = "AT_micro-regions_elevation.geojson.json"
        with open(os.path.join(EAWS, name), "rb") as f:
            self.assertEqual(source["sha256"][name], hashlib.sha256(f.read()).hexdigest())
        self.assertTrue(source["AT"]["elevation"].endswith("/AT-07_micro-regions_elevation.geojson.json"))
        bands = avalanche.bands("AT-07-04-02")["features"]
        self.assertEqual(sorted(b["properties"]["elevation"] for b in bands), ["high", "low"])

    def test_the_swiss_and_italian_files_are_what_source_json_says(self):
        # 781 kandersteg's and alta badia's shapes, looked up by country
        with open(os.path.join(EAWS, "source.json"), encoding="utf-8") as f:
            source = json.load(f)
        for country, eaws, drawn in (("CH", "CH-1231", ["low_high"]), ("IT", "IT-32-BZ-18-02", ["low", "high"])):
            for part in ("micro-regions", "micro-regions_elevation"):
                name = f"{country}_{part}.geojson.json"
                with self.subTest(name), open(os.path.join(EAWS, name), "rb") as f:
                    self.assertEqual(source["sha256"][name], hashlib.sha256(f.read()).hexdigest())
            bands = avalanche.bands(eaws)["features"]
            self.assertEqual([b["properties"]["elevation"] for b in bands], drawn)
            # 781 a line at 0 m would read as a height
            self.assertEqual(["elevation_line" in b["properties"] for b in bands], [country == "IT"] * len(drawn))


class Manifest(unittest.TestCase):
    def site(self, bands):
        site = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, site)
        os.makedirs(os.path.join(site, "tiles"))
        open(os.path.join(site, "tiles", "velka-fatra-contours.pmtiles"), "wb").close()
        if bands:
            quiet(avalanche.write, site, "velka-fatra", "SK-06")
        return site

    def test_the_range_names_its_bands_and_its_bulletin(self):
        # 723 the manifest and the catalog carry both
        site = self.site(bands=True)
        with env(REGION_KEY="velka-fatra", AREA_BBOX="18.9,48.8,19.3,49.1", EAWS="SK-06"):
            got = manifest.manifest(site)
        reg = got["regions"]["velka-fatra"]
        self.assertEqual(reg["avalanche_elevation"], "tiles/velka-fatra-avalanche-elevation.geojson")
        self.assertEqual(
            reg["bulletin"], f"https://raw.githubusercontent.com/{manifest.REPOSITORY}/master/bulletins/SK-06.json"
        )
        self.assertNotIn("avalanche_elevation", catalog.tiles_paths(got, reg), "no tiles to the catalog")

    def test_the_bulletin_follows_the_repository_it_was_built_in(self):
        # 723 a fork's run names its own file
        site = self.site(bands=False)
        with env(REGION_KEY="velka-fatra", AREA_BBOX="18.9,48.8,19.3,49.1", EAWS="SK-06", GITHUB_REPOSITORY="a/b"):
            reg = manifest.manifest(site)["regions"]["velka-fatra"]
        self.assertEqual(reg["bulletin"], "https://raw.githubusercontent.com/a/b/master/bulletins/SK-06.json")
        self.assertNotIn("avalanche_elevation", reg, "no file, no key")

    def test_a_range_without_eaws_names_neither(self):
        # 723 the edge: pieniny
        site = self.site(bands=False)
        with env(REGION_KEY="velka-fatra", AREA_BBOX="18.9,48.8,19.3,49.1"):
            reg = manifest.manifest(site)["regions"]["velka-fatra"]
        self.assertNotIn("bulletin", reg)
        self.assertNotIn("avalanche_elevation", reg)

    def test_the_bands_travel_in_the_boundaries_package(self):
        # 723 a mountain publishes no rest; the bands ride with its borders and natural areas
        site = self.site(bands=True)
        with env(REGION_KEY="velka-fatra", AREA_BBOX="18.9,48.8,19.3,49.1", EAWS="SK-06"):
            man = manifest.manifest(site)
        own = dict((p["key"], fs) for p, fs in files.layer_packages(site, man))
        self.assertEqual(own["boundaries"], [os.path.join(site, "tiles", "velka-fatra-avalanche-elevation.geojson")])
        boundaries = [p for p, _fs in files.layer_packages(site, man) if p["key"] == "boundaries"][0]
        self.assertEqual(
            files.missing({"default_region": "r", "regions": {"r": {"boundaries": "x"}}}, boundaries),
            ["omt_boundaries"],
            "a region without the bands is not warned",
        )

    def test_the_catalog_copies_the_bulletin(self):
        # 723 the app finds the range's bulletin before it downloads anything
        with open(os.path.join(WORKERS, "deploy", "catalog.py"), encoding="utf-8") as f:
            source = f.read()
        self.assertRegex(source, r'"eaws",\s*"bulletin",')

    def test_the_publish_job_writes_the_bands_before_the_manifest(self):
        # 723 the manifest names only a file that is there
        with open(os.path.join(ROOT, ".github", "workflows", "mountain.yml"), encoding="utf-8") as f:
            text = f.read()
        bands, man = text.index("workers/mountain/avalanche.py _site"), text.index("workers/mountain/manifest.py _site")
        self.assertLess(bands, man)


class Regional(unittest.TestCase):
    def test_each_region_gets_the_bulletins_naming_it(self):
        # 723 one bulletin over three regions is in each one's file, whole
        tatras = bulletin("a", ["SK-01", "SK-02", "SK-03"], translations={"en": {}})
        tyrol = bulletin("b", ["AT-07-01"], source="avalanche-report", lang="de")
        got = collect.regional(doc([tyrol, tatras]))
        self.assertEqual(sorted(got), ["AT-07-01", "SK-01", "SK-02", "SK-03"])
        sk = got["SK-02"]
        self.assertEqual(sk["bulletins"], [tatras])
        self.assertEqual(sk["region"], "SK-02")
        self.assertEqual(sk["languages"], ["en", "sk"])
        self.assertEqual(sk["sources"], [{"id": "laviny-sk"}])
        self.assertEqual((sk["$schema"], sk["version"], sk["generatedAt"]), (collect.SCHEMA, 1, "2026-12-17T16:15:00Z"))
        self.assertEqual(got["AT-07-01"]["sources"], [{"id": "avalanche-report"}])

    def test_a_region_two_bulletins_name_has_both(self):
        # 723 the edge: today's and tomorrow's bulletin over the same region
        got = collect.regional(doc([bulletin("a", ["SK-01"]), bulletin("b", ["SK-01", "SK-04"])]))
        self.assertEqual([b["bulletinID"] for b in got["SK-01"]["bulletins"]], ["a", "b"])

    def test_a_region_no_bulletin_names_keeps_an_empty_file(self):
        # 723 out of season a range's link still answers
        got = collect.regional(doc([]), known=["SK-05"])
        self.assertEqual(got["SK-05"]["bulletins"], [])
        self.assertEqual((got["SK-05"]["languages"], got["SK-05"]["sources"]), ([], []))

    def test_files_written_before_are_kept(self):
        # 723 a region of an earlier run gets its empty collection, not a deletion
        with tempfile.TemporaryDirectory() as tmp:
            folder = os.path.join(tmp, "bulletins")
            os.makedirs(folder)
            with open(os.path.join(folder, "SK-08.json"), "w") as f:
                f.write("{}")
            open(os.path.join(folder, "README"), "w").close()
            collect.write_regional(doc([bulletin("a", ["SK-01"])]), folder)
            self.assertEqual(sorted(os.listdir(folder)), ["README", "SK-01.json", "SK-08.json"])
            with open(os.path.join(folder, "SK-08.json"), encoding="utf-8") as f:
                self.assertEqual(json.load(f)["bulletins"], [])
            with open(os.path.join(folder, "SK-01.json"), encoding="utf-8") as f:
                self.assertEqual(json.load(f)["bulletins"][0]["bulletinID"], "a")

    def test_main_writes_each_region_beside_the_bulletin(self):
        # 723 bulletins/ next to --out, one file per micro-region of laviny.sk's two bulletins
        here = os.path.join(FIXTURES, "avalanche")
        live = {}
        for lang in ("sk", "en"):
            with open(os.path.join(here, f"laviny-{lang}.caaml5.xml"), "rb") as f:
                live[f"https://static.laviny.sk/bulletins/latest/{lang}.xml"] = f.read()
            live[f"https://regions.avalanches.org/micro-regions_names/{lang}.json"] = b"{}"
        with open(os.path.join(ROOT, "config", "avalanche-bulletins.json"), encoding="utf-8") as f:
            config = json.load(f)
        config["sources"] = [s for s in config["sources"] if s["id"] == "laviny-sk"]
        with tempfile.TemporaryDirectory() as tmp:
            cfg, out = os.path.join(tmp, "c.json"), os.path.join(tmp, "bulletin.json")
            with open(cfg, "w", encoding="utf-8") as f:
                json.dump(config, f)
            with mock.patch.object(collect.Fetcher, "__call__", lambda self, url: live[url]), env():
                code = quiet(collect.main, [f"--config={cfg}", f"--out={out}", "--now=2026-12-05T17:15:00Z"])
            self.assertEqual(code, 0)
            with open(out, encoding="utf-8") as f:
                whole = json.load(f)
            regions = sorted({r["regionID"] for b in whole["bulletins"] for r in b["regions"]})
            names = sorted(os.listdir(os.path.join(tmp, "bulletins")))
            self.assertEqual(names, [f"{r}.json" for r in regions])
            self.assertTrue(all(re.fullmatch(r"SK-\d\d\.json", n) for n in names), names)

    def test_the_job_commits_the_regions(self):
        # 723 the bulletin job adds bulletins/ and restores it with bulletin.json
        with open(os.path.join(ROOT, ".github", "workflows", "avalanche-bulletin.yml"), encoding="utf-8") as f:
            text = f.read()
        self.assertIn("git add bulletin.json bulletins avalanche-regions", text)
        self.assertIn("git checkout -- bulletins", text)


if __name__ == "__main__":
    unittest.main()
