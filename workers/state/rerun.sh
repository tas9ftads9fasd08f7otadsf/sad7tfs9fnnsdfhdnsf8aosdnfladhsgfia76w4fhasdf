#!/usr/bin/env bash
# Starts a failed run's jobs again when GitHub never gave them a runner.
# From the environment: REPO RUN_ID GH_TOKEN.
set -euo pipefail

REPO="${REPO:?repository missing}"
RUN_ID="${RUN_ID:?run missing}"

# shellcheck source=workers/state/never-started.sh
. workers/state/never-started.sh

answer="$(never_started "$RUN_ID")"
[ -n "$answer" ] || { echo "::error::Run $RUN_ID can't be read – rerun its failed jobs by hand."; exit 1; }
if [ "$answer" != "true" ]; then
  echo "Run $RUN_ID isn't started again: a job of its own failed, or it was rerun $RERUNS_MAX times already."
  exit 0
fi
# `--failed`: a missing macOS runner mustn't cost a whole range rebuild
gh run rerun "$RUN_ID" --failed --repo "$REPO"
echo "::warning::Run $RUN_ID failed with jobs GitHub never started – running those again."
