import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { buildStyle, normalizeOverrides, THEMES, SCREE_PATTERN } from "../../poc/web/themes.js";
import { parsePatternName, renderPattern, PATTERNS } from "../../poc/web/patterns.js";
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

test("724 scree's stones are Mapy's solid hooks and commas, warmer, so the whole is lighter", () => {
  assert.equal(SCREE_PATTERN.id, "stones");
  assert.equal(SCREE_PATTERN.opacity, 0.5);
  const pat = layer(style("svetla"), "landcover-rock__pattern");
  const spec = parsePatternName(pat.paint["fill-pattern"]);
  assert.equal(spec.id, "stones");
  assert.equal(spec.size, 26);
  assert.equal(spec.color, "#b4b09c");
  assert.ok(lum(spec.color) > lum("#a6aa9a"), "lighter stones than before");
  assert.equal(valueAtZoom(pat.paint["fill-opacity"], 14), 0.5);
  assert.equal(valueAtZoom(pat.paint["fill-opacity"], 12), 0, "no stones on an overview");
});

// 724 Mapy's stones cover about 29 % of its scree; our ringed pebbles were outlines
test("724 the stones are filled, cover about Mapy's share and draw the same everywhere", () => {
  const shapes = PATTERNS.find((p) => p.id === "stones").shapes;
  assert.ok(shapes.every((sh) => sh.t === "c"), "filled bars, no strokes");
  for (const r of [1, 2]) {
    const a = renderPattern({ id: "stones", color: "#000000", size: 26 }, r);
    const b = renderPattern({ id: "stones", color: "#000000", size: 26 }, r);
    assert.deepEqual(a.data, b.data, "the browser and the sprite bake the same tile");
    let ink = 0;
    for (let i = 3; i < a.data.length; i += 4) ink += a.data[i] / 255;
    const cover = ink / (a.width * a.height);
    assert.ok(cover > 0.2 && cover < 0.32, `@${r}x covers ${cover.toFixed(2)}`);
  }
  const kinds = new Set(PATTERNS.find((p) => p.id === "rocks").shapes.map((sh) => sh.t));
  assert.deepEqual([...kinds], ["s"], "the old pebbles stay for whoever picks them");
});

test("719 the night theme keeps its own stone colour", () => {
  const pat = layer(style("tmava"), "landcover-rock__pattern");
  assert.equal(parsePatternName(pat.paint["fill-pattern"]).color, THEMES.tmava.rockPattern);
});
