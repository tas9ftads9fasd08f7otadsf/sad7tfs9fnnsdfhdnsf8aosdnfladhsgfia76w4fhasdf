import { test } from "node:test";
import assert from "node:assert/strict";
import { existsSync, readFileSync } from "node:fs";
import { dirname, join, normalize } from "node:path";
import { fileURLToPath } from "node:url";

const ROOT = fileURLToPath(new URL("../..", import.meta.url));
const read = (path) => readFileSync(join(ROOT, path), "utf8");

/** Every file the icon script runs or loads, and what those import. */
function spriteSources() {
  const script = "workers/assets/icons.sh";
  const found = new Set([script]);
  const waiting = [...read(script).matchAll(/workers\/assets\/[\w-]+\.mjs|poc\/web\/[\w-]+\.js(?:on)?/g)]
    .map(([path]) => path);
  while (waiting.length) {
    const path = waiting.pop();
    if (found.has(path) || !existsSync(join(ROOT, path))) continue;
    found.add(path);
    for (const [, own] of read(path).matchAll(/(?:from\s+|import\(\s*|import\s+)["'](\.[^"']+)["']/g)) {
      waiting.push(normalize(join(dirname(path), own)));
    }
  }
  return found;
}

// 798 the shields' colours are in themes.js, and a change there kept the old pictures
test("The icon cache key names every file the icons are baked from", () => {
  const key = read(".github/workflows/build-map-region.yml").match(/key: assets-\$\{\{ hashFiles\(([^)]*)\)/);
  assert.ok(key, "the icon cache has no key");
  const named = new Set([...key[1].matchAll(/'([^']+)'/g)].map(([, path]) => path));
  const sources = spriteSources();
  assert.ok(sources.has("poc/web/themes.js") && sources.has("poc/web/route-shield-defs.js"));
  assert.deepEqual([...sources].filter((path) => !named.has(path)).sort(), []);
  assert.deepEqual([...named].filter((path) => !existsSync(join(ROOT, path))), [], "named, but gone");
});
