#!/usr/bin/env bash
# A country's rocks into `contours-out/`, joined from its regions' packages.
set -euo pipefail

python3 -c 'import pmtiles, mapbox_vector_tile, shapely' 2>/dev/null \
  || python3 -m pip install --quiet --break-system-packages pmtiles mapbox-vector-tile shapely \
  || python3 -m pip install --quiet pmtiles mapbox-vector-tile shapely
START=$(date +%s)
python3 workers/contours-rocks/join-rocks.py --region="$REGION_KEY" --out=contours-out
mkdir -p steps-out
printf '%s\t%s\t%s\t%s\n' "50" "Rocks joined from the regions" "$(( $(date +%s) - START ))" \
  "rocks z$(cat contours-out/rock-maxzoom.txt) ($(du -h contours-out/rocks.pmtiles | cut -f1))" >> steps-out/contours.tsv
