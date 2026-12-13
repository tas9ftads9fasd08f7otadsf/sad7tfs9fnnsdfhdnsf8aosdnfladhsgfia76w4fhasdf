import json
import os
import shutil
import subprocess
import tempfile
import unittest

from load import WORKERS, needs, needs_cmd, worker
from stubs import Stubs, shadow_workers

ROOT = os.path.dirname(WORKERS)
REGIONS = worker("state/queue.py").regions_of(worker("state/queue.py").read(), "slovensko")
NEW_RUN = {
    "match": r"^run list",
    "out": json.dumps(
        [{"databaseId": 333, "createdAt": "2999-01-01T00:00:00Z", "displayTitle": f"Map · {r}"} for r in REGIONS]
    ),
}
DISPATCH = {"match": r"^workflow run"}


def fields(call):
    """`gh workflow run X … -f k=v …` → (X, {k: v})."""
    out = {}
    for flag, value in zip(call, call[1:]):
        if flag == "-f":
            k, _, v = value.partition("=")
            out[k] = v
    return call[2], out


@needs_cmd("bash")
class RelayCallers(unittest.TestCase):
    def leg(self, script, **env):
        with Stubs(gh=[NEW_RUN, DISPATCH], sleep=[{"match": ".*"}]) as s:
            r = s.run(
                ["bash", f"workers/state/{script}"],
                cwd=ROOT,
                env=s.env(COUNTRY="slovensko", REPO="o/r", REF="master", CONTINUATION="", SUMMARY=os.devnull, **env),
            )
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            runs = [fields(c) for c in s.calls("gh") if c[:2] == ["workflow", "run"]]
        self.assertEqual(len(runs), 2, "one region started, one leg handed on")
        return runs

    def test_map_batch(self):
        (wf, region), (self_wf, baton) = self.leg("relay.sh", REBUILD="rocks", TEST="false")
        self.assertEqual(wf, "build-map-region.yml")
        self.assertEqual(
            region,
            {
                "region": REGIONS[0],
                "area": "whole_region",
                "test": "false",
                "rebuild": "rocks",
                "publish_pages": "false",
            },
            "settings are the region's own in map-settings.json",
        )
        self.assertEqual(self_wf, "build-map-state.yml")
        self.assertEqual((baton["rebuild"], baton["test"]), ("rocks", "false"))
        self.assertTrue(baton["continuation"].startswith(f"333:{REGIONS[0]}|"))

    def test_all_starts_one_batch_per_country(self):
        queue = worker("state/queue.py")
        with Stubs(gh=[DISPATCH]) as s:
            r = s.run(
                ["bash", "workers/state/relay.sh"],
                cwd=ROOT,
                env=s.env(
                    COUNTRY="all",
                    REPO="o/r",
                    REF="master",
                    CONTINUATION="",
                    REBUILD="rocks",
                    TEST="true",
                    SUMMARY=os.devnull,
                ),
            )
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            runs = [fields(c) for c in s.calls("gh")]
        self.assertEqual([wf for wf, _ in runs], ["build-map-state.yml"] * len(runs))
        self.assertEqual([f["country"] for _, f in runs], queue.countries(queue.read()))
        self.assertTrue(
            all(f["continuation"] == "" and f["rebuild"] == "rocks" and f["test"] == "true" for _, f in runs),
            "each country starts its own chain with the same settings",
        )

    def test_all_takes_no_baton(self):
        with Stubs(gh=[DISPATCH]) as s:
            r = s.run(
                ["bash", "workers/state/relay.sh"],
                cwd=ROOT,
                env=s.env(COUNTRY="all", REPO="o/r", CONTINUATION="1:x||", SUMMARY=os.devnull),
            )
            self.assertNotEqual(r.returncode, 0)
            self.assertEqual(s.calls("gh"), [])

    def test_regenerate_batch(self):
        (wf, region), (self_wf, baton) = self.leg("regenerate.sh", WHAT="rocks", TEST="true")
        jobs = worker("state/jobs.py")
        self.assertEqual(wf, jobs.job("rocks")["workflow"])
        self.assertEqual(region, {"region": REGIONS[0], "what": "rocks", "test": "true"})
        self.assertEqual((self_wf, baton["what"], baton["test"]), ("regenerate-state.yml", "rocks", "true"))

    def test_wiki_batch(self):
        (wf, region), (self_wf, baton) = self.leg("wiki.sh", REBUILD="true")
        self.assertEqual(
            (wf, region["rebuild"], self_wf, baton["rebuild"]), ("wiki.yml", "true", "wiki-state.yml", "true")
        )


class PagesSource(unittest.TestCase):
    def pages(self, rules):
        with tempfile.NamedTemporaryFile("r") as out, Stubs(gh=rules) as s:
            r = s.run(
                ["bash", "workers/deploy/pages-source.sh"],
                cwd=ROOT,
                env=s.env(GITHUB_REPOSITORY="o/r", GITHUB_OUTPUT=out.name),
            )
            return r, out.read().strip(), s.calls("gh")

    def test_already_actions(self):
        r, out, calls = self.pages([{"match": r"^api repos/o/r/pages$", "out": '{"build_type":"workflow"}'}])
        self.assertEqual((r.returncode, out), (0, "build_type=workflow"))
        self.assertEqual(len(calls), 1)

    def test_branch_switched_and_verified(self):
        r, out, _ = self.pages(
            [
                {"match": r"^api repos/o/r/pages$", "out": '{"build_type":"legacy"}', "times": 1},
                {"match": r"^api -X PUT"},
                {"match": r"--jq", "out": "workflow"},
            ]
        )
        self.assertEqual((r.returncode, out), (0, "build_type=workflow"))

    def test_switch_refused_is_a_warning(self):
        r, out, _ = self.pages(
            [
                {"match": r"^api repos/o/r/pages$", "out": '{"build_type":"legacy"}'},
                {"match": r"^api -X PUT", "err": "403", "exit": 1},
            ]
        )
        self.assertEqual((r.returncode, out), (0, "build_type=legacy"))
        self.assertIn("::warning::", r.stdout)

    def test_off_and_no_rights_stops(self):
        r, _, _ = self.pages(
            [
                {"match": r"^api repos/o/r/pages$", "exit": 1},
                {"match": r"^api -X POST", "err": "Resource not accessible", "exit": 1},
            ]
        )
        self.assertEqual(r.returncode, 1)
        self.assertIn("admin rights", r.stdout)


class NameLanguages(unittest.TestCase):
    def test_every_language_beside_every_name(self):
        with tempfile.TemporaryDirectory() as tmp:
            src, dst = os.path.join(tmp, "s.yml"), os.path.join(tmp, "o.yml")
            with open(src, "w") as f:
                f.write("attrs:\n  - key: class\n    - key: name\n  - key: name_en\n")
            r = subprocess.run(
                ["bash", "workers/lib/name-languages.sh", src, dst],
                cwd=ROOT,
                env={**os.environ, "TILE_LANGUAGES": "sk,de"},
                capture_output=True,
                text=True,
            )
            self.assertEqual(r.returncode, 0, r.stderr)
            with open(dst) as f:
                lines = f.read().splitlines()
        self.assertEqual(
            lines,
            [
                "attrs:",
                "  - key: class",
                "    - key: name",
                '    - key: "name:sk"',
                '    - key: "name:de"',
                "  - key: name_en",
            ],
        )


class WikiCache(unittest.TestCase):
    def key(self, **env):
        r = subprocess.run(
            ["bash", "workers/wiki/key.sh"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            env={**os.environ, "COUNTRY": "", "LANGS": "", "RUN_ID": "9", **env},
        )
        return dict(line.split("=", 1) for line in r.stdout.split())

    def test_key(self):
        k = self.key(REGION="trnavsky", COUNTRY="slovensko", LANGS="sk,en")
        self.assertEqual(k["prefix"], "wiki-v3-trnavsky_slovensko_sk_en_text-")
        self.assertEqual(k["key"], k["prefix"] + "9")
        self.assertNotEqual(self.key(REGION="trnavsky", LANGS="sk")["prefix"], k["prefix"])

    @needs_cmd("jq")
    def test_need(self):
        catalog = {"slovensko": {"regions": {"trnavsky": {"maps": {"wikipedia": {}}}}}}
        for cached, catalogued, skip in ((True, True, "true"), (False, True, "false"), (True, False, "false")):
            with self.subTest(cached=cached, catalogued=catalogued):
                work = tempfile.mkdtemp()
                self.addCleanup(shutil.rmtree, work)
                fake = (
                    "import os\nwith open(os.environ['GITHUB_OUTPUT'], 'a') as f:\n"
                    f"    f.write({'cache-matched-key=wiki-v3-x' if cached else ''!r})\n"
                )
                shadow_workers(work, {"drive/cache.py": fake})
                with open(os.path.join(work, "maps.json"), "w") as f:
                    json.dump(catalog if catalogued else {"slovensko": {"regions": {}}}, f)
                out = os.path.join(work, "out")
                r = subprocess.run(
                    ["bash", "workers/wiki/need.sh"],
                    cwd=work,
                    capture_output=True,
                    text=True,
                    env={
                        **os.environ,
                        "REGION_KEY": "trnavsky",
                        "COUNTRY": "",
                        "LANGS": "",
                        "RUN_ID": "1",
                        "GITHUB_OUTPUT": out,
                        "RUNNER_TEMP": work,
                    },
                )
                self.assertEqual(r.returncode, 0, r.stderr)
                with open(out) as f:
                    self.assertEqual(f.read().strip(), f"skip={skip}")


@needs("yaml")
class Settings(unittest.TestCase):
    ENV = {
        "INPUTS_JSON": '{"region": "trnavsky"}',
        "OPT_REBUILD": "nothing",
        "OPT_REGION": "trnavsky",
        "OPT_TEST": "false",
        "OPT_PUBLISH_PAGES": "true",
    }

    def settings(self, **env):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp)
        summary = os.path.join(tmp, "summary.md")
        r = subprocess.run(
            ["bash", "workers/plan/settings.sh"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            env={**os.environ, **self.ENV, **env, "RUNNER_TEMP": tmp, "GITHUB_STEP_SUMMARY": summary},
        )
        if not os.path.exists(summary):
            return r, ""
        with open(summary) as f:
            return r, f.read()

    def test_summary_has_form_and_result(self):
        r, summary = self.settings()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("## The form this run came from", summary)
        self.assertIn("## Settings of this run – trnavsky", summary)
        self.assertIn("| `contour_source` | `dmr5` | defaults |", summary)

    def test_a_range_says_where_its_values_came_from(self):
        # 665 the ranges are micro-regions now; 679 a range key is dashed
        r, summary = self.settings(
            OPT_REGION="",
            OPT_MOUNTAIN="vysoke-tatry-zapad",
            INPUTS_JSON='{"mountain": "vysoke-tatry-zapad"}',
            WORKFLOW=".github/workflows/mountain.yml",
        )
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("| `contour_interval` | `5` | **mountains** |", summary)
        self.assertIn("| `rock_slope` | `50` | defaults |", summary)

    def test_unknown_region_fails_first(self):
        r, _ = self.settings(OPT_REGION="atlantis")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("isn't in `regions`", r.stderr)


if __name__ == "__main__":
    unittest.main()
