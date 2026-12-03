import glob
import os
import unittest

from load import WORKERS, needs

ROOT = os.path.dirname(WORKERS)
WORKFLOWS = os.path.join(ROOT, ".github", "workflows")
# relays and builds that make or publish a map; checks and maintenance may keep a schedule
BUILDS = ("build-map-region.yml", "build-map-state.yml", "regenerate-region.yml",
          "regenerate-state.yml", "wiki.yml", "wiki-state.yml", "world-map.yml",
          "navigation.yml", "mountain.yml", "update-dem.yml")


def on(name):
    import yaml  # noqa: PLC0415
    with open(os.path.join(WORKFLOWS, name), encoding="utf-8") as f:
        # yaml reads the bare key `on` as True
        return yaml.safe_load(f)[True]


@needs("yaml")
class WeeklyBuild(unittest.TestCase):
    def test_the_state_batch_runs_saturday_night(self):
        # 629 every country each Saturday 23:05 UTC
        self.assertEqual(on("build-map-state.yml")["schedule"], [{"cron": "5 23 * * 6"}])

    def test_a_scheduled_run_builds_every_country_with_the_form_defaults(self):
        # 629 a schedule has no inputs, so each must fall back to the form's default
        import yaml  # noqa: PLC0415
        path = os.path.join(WORKFLOWS, "build-map-state.yml")
        with open(path, encoding="utf-8") as f:
            env = yaml.safe_load(f)["jobs"]["relay"]["steps"][-1]["env"]
        self.assertEqual(env["COUNTRY"], "${{ inputs.country || 'all' }}")
        self.assertEqual(env["REBUILD"], "${{ inputs.rebuild || 'nothing' }}")
        self.assertEqual(env["TEST"], "${{ inputs.test || false }}")

    def test_no_other_map_build_starts_on_its_own(self):
        # 629 the weekly batch is the only automatic map build
        for name in BUILDS:
            if name != "build-map-state.yml":
                with self.subTest(workflow=name):
                    self.assertNotIn("schedule", on(name))

    def test_every_listed_build_exists(self):
        # 629 a renamed build would drop out of the check silently
        present = {os.path.basename(p) for p in glob.glob(os.path.join(WORKFLOWS, "*.yml"))}
        self.assertLessEqual(set(BUILDS), present)

    def test_cleanup_runs_before_the_batch_not_during_it(self):
        # 629 cleanup deletes artifacts the batch's region runs pass between jobs
        self.assertEqual(on("cleanup.yml")["schedule"], [{"cron": "20 20 * * 6"}])


if __name__ == "__main__":
    unittest.main()
