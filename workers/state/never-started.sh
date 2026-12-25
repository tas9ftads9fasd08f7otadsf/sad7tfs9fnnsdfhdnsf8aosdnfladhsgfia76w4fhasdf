#!/usr/bin/env bash
# Whether a failed run only lacks jobs GitHub never gave a runner; sourced by the
# region batches' relay and by `rerun.sh`. The caller provides REPO.

# 551 a missing macOS runner is often back minutes later, so the rerun is repeated
RERUNS_MAX=3
# GitHub ended the run with jobs that never got a runner, and none of ours failed
NEVER_STARTED_JQ=".attempt <= $RERUNS_MAX
  and ([.jobs[] | select(.conclusion == \"failure\")] | length) == 0
  and ([.jobs[] | select(.status != \"completed\"
         or (.conclusion == \"cancelled\" and ((.steps // []) | length) == 0))] | length) > 0"
never_started() {
  gh run view "$1" --repo "$REPO" --json attempt,jobs --jq "$NEVER_STARTED_JQ" 2>/dev/null || true
}
