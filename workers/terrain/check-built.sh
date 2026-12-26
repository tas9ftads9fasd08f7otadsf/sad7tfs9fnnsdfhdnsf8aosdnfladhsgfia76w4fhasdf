#!/usr/bin/env bash
# Stops the build where a terrain file misses places of known height.
set -euo pipefail
python3 -m pip install --quiet pmtiles pillow
python3 workers/terrain/check-heights.py --pmtiles="$1" --poly=data/region.geojson
