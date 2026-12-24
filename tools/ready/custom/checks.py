"""Maptiles' own checks: ruff, the workers' lints, the catalogs, the unit tests."""

from core import Check

RUFF = "ruff==0.16.10"
EACH_LINT = (
    'status=0; for f in workers/lint/*.py workers/lint/*.mjs; do case "$f" in *.py) run=python3;; *) run=node;; esac;'
    ' "$run" "$f" > /dev/null 2>&1 || { echo "✘ $f"; status=1; }; done; exit $status'
)
WORKERS = ("workers/*", "config/*", "poc/*", "assets/*")
# the version and shellcheck's excuses lint-workflows.yml gives it, or ready disagrees with CI
ACTIONLINT = "actionlint-py==1.7.7.23"
SHELLCHECK_EXCUSES = "-e SC1083,SC1073,SC1072,SC1009,SC1089,SC1111,SC2129,SC2015,SC2153"

CHECKS = [
    Check("ruff", ["ruff", "check", "."], covers=("*.py", "ruff.toml"), tool=RUFF),
    Check("format", ["ruff", "format", "--check"], covers=("*.py",), tool=RUFF, on_paths=True),
    Check("workers' lints", ["sh", "-c", EACH_LINT], covers=(*WORKERS, ".github/*")),
    # every workflow, as CI lints them: one can break on another's change
    Check(
        "actionlint",
        ["sh", "-c", f'SHELLCHECK_OPTS="{SHELLCHECK_EXCUSES}" actionlint'],
        covers=(".github/*",),
        tool=ACTIONLINT,
    ),
    Check(
        "catalogs",
        ["python3", "workers/deploy/catalog-schema.py", "maps.json", "maps-test.json"],
        covers=("maps.json", "maps-test.json", "workers/deploy/*"),
    ),
    Check(
        "unit tests",
        ["python3", "-m", "unittest", "discover", "-s", "workers/tests"],
        covers=WORKERS,
        waits=True,
        part="unit",
    ),
    Check(
        "unit tests, JavaScript",
        ["sh", "-c", "node --test workers/tests/*.test.mjs"],
        covers=WORKERS,
        needs="node",
        waits=True,
        part="unit",
    ),
]
