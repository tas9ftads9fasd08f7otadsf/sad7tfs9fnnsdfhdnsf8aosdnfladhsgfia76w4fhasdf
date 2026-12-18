import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { buildStyle, normalizeOverrides, BARE_ROCK_PATTERN } from "../../poc/web/themes.js";
import { parsePatternName, renderPattern, PATTERNS } from "../../poc/web/patterns.js";
import { valueAtZoom } from "../../poc/web/layer-style.js";
import { styleSpec, NEEDS_SPEC } from "./spec.mjs";

const spec = styleSpec();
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
const layer = (s, id) => s.layers.find((l) => l.id === id);
const drawn = (l, props) => spec.expression.createExpression(l.filter).value
  .evaluate({ zoom: 16 }, { type: "Polygon", properties: props });

// 726 under Veľký Rozsutec Mapy splinters bare rock and dots scree with stones; ours drew both as scree
test("726 bare rock is its own layer; scree keeps its stones", { skip: !spec && NEEDS_SPEC }, () => {
  const s = style("svetla");
  const bare = layer(s, "landcover-bare-rock");
  const scree = layer(s, "landcover-rock");
  const bareRock = { class: "rock", subclass: "bare_rock" };
  assert.equal(drawn(bare, bareRock), true);
  assert.equal(drawn(scree, bareRock), false, "never under both patterns");
  assert.equal(drawn(scree, { class: "rock", subclass: "scree" }), true);
  assert.equal(drawn(scree, { class: "rock" }), true);
  assert.equal(drawn(bare, { class: "rock", subclass: "scree" }), false);
  const ids = s.layers.map((l) => l.id);
  assert.ok(ids.indexOf("landcover-bare-rock") > ids.indexOf("landcover-rock__pattern"));
  assert.ok(ids.indexOf("landcover-bare-rock__pattern") < ids.indexOf("hillshade"));
});

test("726 bare rock wears Mapy's splinters, in each theme's stone colour, from z13", () => {
  for (const theme of ["svetla", "tmava"]) {
    const s = style(theme);
    const pat = parsePatternName(layer(s, "landcover-bare-rock__pattern").paint["fill-pattern"]);
    const stones = parsePatternName(layer(s, "landcover-rock__pattern").paint["fill-pattern"]);
    assert.equal(pat.id, "rock-flecks");
    assert.equal(pat.size, BARE_ROCK_PATTERN.size);
    assert.equal(pat.color, stones.color, `${theme}: the same stone colour as scree`);
    const opacity = layer(s, "landcover-bare-rock__pattern").paint["fill-opacity"];
    assert.equal(valueAtZoom(opacity, 12), 0);
    assert.equal(valueAtZoom(opacity, 14), 0.6);
  }
});

test("726 bare rock's ground follows scree's by day and night, far out too", () => {
  for (const theme of ["svetla", "tmava"]) {
    const s = style(theme);
    const ground = (id) => layer(s, id).paint["fill-color"];
    for (const z of [10, 12, 13, 16]) {
      assert.deepEqual(valueAtZoom(ground("landcover-bare-rock"), z), valueAtZoom(ground("landcover-rock"), z),
        `${theme} z${z}`);
    }
  }
});

test("727 the splinters are filled, run up and down, cover about Mapy's share, the same everywhere", () => {
  const shapes = PATTERNS.find((p) => p.id === "rock-flecks").shapes;
  assert.ok(shapes.every((sh) => sh.t === "c"));
  const along = (k) => shapes.reduce((sum, sh) => sum + Math.abs(sh[`b${k}`] - sh[`a${k}`]), 0);
  assert.ok(along("y") > 2 * along("x"), "splinters stand, they don't lie");
  for (const r of [1, 2]) {
    const a = renderPattern({ id: "rock-flecks", color: "#000000", size: 120 }, r);
    assert.deepEqual(a.data, renderPattern({ id: "rock-flecks", color: "#000000", size: 120 }, r).data);
    let ink = 0;
    for (let i = 3; i < a.data.length; i += 4) ink += a.data[i] / 255;
    const cover = ink / (a.width * a.height);
    assert.ok(cover > 0.18 && cover < 0.3, `@${r}x covers ${cover.toFixed(2)}`);
  }
});
