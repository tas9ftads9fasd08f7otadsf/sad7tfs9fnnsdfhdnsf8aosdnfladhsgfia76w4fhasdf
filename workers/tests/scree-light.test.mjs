import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { buildStyle, normalizeOverrides, THEMES, SCREE_PATTERN } from "../../poc/web/themes.js";
import { parsePatternName } from "../../poc/web/patterns.js";
import { valueAtZoom } from "../../poc/web/layer-style.js";

const overrides = normalizeOverrides(JSON.parse(readFileSync(
  new URL("../../poc/web/style-overrides.json", import.meta.url)))).overrides;
const style = (theme) => buildStyle({
  theme,
  mapType: "turisticka",
  tilesUrl: "https://x/tiles.pmtiles",
  spriteUrl: "https://x/sprite",
  glyphsUrl: "https://x/fonts/{fontstack}/{range}.pbf",
  overrides
});
const lum = (hex) => {
  const [r, g, b] = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16));
  return 0.299 * r + 0.587 * g + 0.114 * b;
};
const layer = (s, id) => s.layers.find((l) => l.id === id);

// 719 at Veľký Rozsutec our scree was darker than Mapy's: median 171 against 187 at Mapy z17
test("719 scree's ground is lighter than before, far out too", () => {
  const fill = layer(style("svetla"), "landcover-rock").paint["fill-color"];
  for (const z of [10, 13, 15, 17]) {
    const c = valueAtZoom(fill, z);
    assert.equal(c, "#f8f9f4", `z${z}`);
    assert.ok(lum(c) > lum("#f2f3ec"));
  }
});

test("719 scree's stones are Mapy's: bigger, fewer and warmer, so the whole is lighter", () => {
  assert.equal(SCREE_PATTERN.size, 11);
  assert.equal(SCREE_PATTERN.opacity, 0.4);
  const pat = layer(style("svetla"), "landcover-rock__pattern");
  const spec = parsePatternName(pat.paint["fill-pattern"]);
  assert.equal(spec.size, 11);
  assert.equal(spec.color, "#b4b09c");
  assert.ok(lum(spec.color) > lum("#a6aa9a"), "lighter stones than before");
  assert.equal(valueAtZoom(pat.paint["fill-opacity"], 14), 0.4);
  assert.equal(valueAtZoom(pat.paint["fill-opacity"], 12), 0, "no stones on an overview");
});

test("719 the night theme keeps its own stone colour", () => {
  const pat = layer(style("tmava"), "landcover-rock__pattern");
  assert.equal(parsePatternName(pat.paint["fill-pattern"]).color, THEMES.tmava.rockPattern);
});
