#!/usr/bin/env bash
# Planetiler into `planetiler.jar` unless it's there – and a check the runner's Java can run it.
#
#   workers/lib/planetiler.sh
set -euo pipefail

JAR="${JAR:-planetiler.jar}"
URL="${PLANETILER_URL:-https://github.com/onthegomap/planetiler/releases/latest/download/planetiler.jar}"

# checked right after checkout, not at `java -jar` an hour later; `lint/planetiler.py` reads it
JAVA_MIN="${JAVA_MIN:-25}"

if ! command -v java >/dev/null 2>&1; then
  echo "::error::The runner has no \`java\`, and Planetiler is a JAR. Add a \`- uses: actions/setup-java@v5\` step with \`distribution: temurin\` and \`java-version: \"$JAVA_MIN\"\` to the job (as the jobs in \`build-map-region.yml\` have)."
  exit 1
fi

# all lines searched: `JAVA_TOOL_OPTIONS` prints its own line first; no pipe, EPIPE + pipefail
JAVA_RAW=$(java -version 2>&1)
JAVA_VER=$(awk 'match($0, /version "[0-9]+/) \
  { print substr($0, RSTART + 9, RLENGTH - 9); exit }' <<<"$JAVA_RAW")
if [ -z "$JAVA_VER" ]; then
  echo "::error::The Java version can't be read from \`java -version\`: $(head -1 <<<"$JAVA_RAW"). Planetiler needs at least $JAVA_MIN – check the job has an \`actions/setup-java\` step."
  exit 1
fi
if [ "$JAVA_VER" -lt "$JAVA_MIN" ]; then
  echo "::error::Planetiler is built for Java $JAVA_MIN, the runner has $JAVA_VER – \`java -jar planetiler.jar\` would die of UnsupportedClassVersionError, tens of minutes later. Add \`- uses: actions/setup-java@v5\` with \`distribution: temurin\` and \`java-version: \"$JAVA_MIN\"\` to this job BEFORE this step."
  exit 1
fi
echo "Java $JAVA_VER ✓ (Planetiler needs at least $JAVA_MIN)"

if [ -s "$JAR" ]; then
  echo "Planetiler from cache ✓"
else
  curl -fL --retry 4 --retry-delay 5 -o "$JAR" "$URL"
fi

# `latest` moves to a newer Java on its own; Main-Class is a Java 8 stub, the manifest says which
JAR_JAVA=$({ unzip -p "$JAR" META-INF/MANIFEST.MF 2>/dev/null || true; } | tr -d '\r' \
  | awk -F': *' '$1 == "Java-Version" || $1 == "Build-Jdk-Spec" { print $2; exit }')
case "$JAR_JAVA" in
  '' | *[!0-9]*)
    echo "::error::$JAR names no Java-Version in its manifest – a broken download? Delete it and its cache entry."
    exit 1
    ;;
esac
if [ "$JAR_JAVA" -gt "$JAVA_VER" ]; then
  echo "::error::$JAR is built for Java $JAR_JAVA, the runner has $JAVA_VER. Set \`JAVA_MIN\` here and every \`actions/setup-java\` \`java-version\` to \"$JAR_JAVA\" (\`lint/planetiler.py\` checks they agree)."
  exit 1
fi
echo "Planetiler built for Java $JAR_JAVA ✓"
