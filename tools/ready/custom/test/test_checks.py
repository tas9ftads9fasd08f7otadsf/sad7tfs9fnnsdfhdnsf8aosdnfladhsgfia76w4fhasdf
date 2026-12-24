#!/usr/bin/env python3
"""Tests for maptiles' own checks in `custom/checks.py`."""

import os
import sys
import unittest

READY = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, READY)

import core  # noqa: E402

checks = core.load_custom()


def reached(path):
    return [check.name for check in checks.CHECKS if core.covered(check, [path])]


class CheckTests(unittest.TestCase):
    # 606 the checks moved from tools/ready_repo.py run what they ran there
    def test_the_checks_are_those_ready_repo_had(self):
        names = [check.name for check in checks.CHECKS]
        expected = [
            "ruff",
            "format",
            "workers' lints",
            "actionlint",
            "catalogs",
            "unit tests",
            "unit tests, JavaScript",
        ]
        self.assertEqual(names, expected)

    # 606 the tests sit in the unit part, the lints and catalogs in lint
    def test_each_check_sits_in_its_part(self):
        parts = {check.name: check.part for check in checks.CHECKS}
        self.assertEqual(parts["unit tests"], "unit")
        self.assertEqual(parts["unit tests, JavaScript"], "unit")
        self.assertEqual(
            {parts[name] for name in ("ruff", "format", "workers' lints", "actionlint", "catalogs")}, {"lint"}
        )

    # 606 a worker's change reaches its lints and both test runs
    def test_a_worker_runs_its_lints_and_tests(self):
        self.assertEqual(
            reached("workers/tiles/build.py"),
            ["ruff", "format", "workers' lints", "unit tests", "unit tests, JavaScript"],
        )

    # 606 a catalog alone runs only the catalog check
    def test_a_catalog_runs_the_catalog_check(self):
        self.assertEqual(reached("maps.json"), ["catalogs"])

    # 606 a workflow runs the workers' lints, which read .github
    def test_a_workflow_runs_the_workers_lints(self):
        self.assertEqual(reached(".github/workflows/tiles.yml"), ["workers' lints", "actionlint"])

    # 789 a feature branch's workflow change went to master with actionlint red
    def test_actionlint_runs_as_ci_runs_it(self):
        root = os.path.dirname(os.path.dirname(READY))
        with open(os.path.join(root, ".github", "workflows", "lint-workflows.yml")) as file:
            ci = file.read()
        self.assertIn(f"VER={checks.ACTIONLINT.split('==')[1].rsplit('.', 1)[0]}\n", ci)
        self.assertIn(f'SHELLCHECK_OPTS: "{checks.SHELLCHECK_EXCUSES}"', ci)
        command = next(check for check in checks.CHECKS if check.name == "actionlint").command
        self.assertIn(checks.SHELLCHECK_EXCUSES, command[-1])
        self.assertEqual(reached(".github/actionlint.yaml")[-1], "actionlint")

    # 606 ruff is pinned, so every machine formats alike
    def test_ruff_is_pinned(self):
        self.assertEqual({check.tool for check in checks.CHECKS if check.name in ("ruff", "format")}, {checks.RUFF})
        self.assertIn("==", checks.RUFF)

    # 606 the javascript tests need node and wait like the python ones
    def test_the_tests_wait_and_node_is_named(self):
        tests = [check for check in checks.CHECKS if check.part == "unit"]
        self.assertTrue(all(check.waits for check in tests))
        self.assertEqual(tests[1].needs, "node")


if __name__ == "__main__":
    unittest.main()
