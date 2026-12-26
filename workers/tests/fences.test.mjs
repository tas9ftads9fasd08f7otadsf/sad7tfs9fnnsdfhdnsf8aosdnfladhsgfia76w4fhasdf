import { test } from "node:test";
import assert from "node:assert/strict";
import { buildStyle, THEMES, FENCE_TICK } from "../../poc/web/themes.js";
import { FENCE_MIN_Z, MAP_TYPES } from "../../poc/web/map-types.js";
import { valueAtZoom } from "../../poc/web/layer-style.js";

const style = buildStyle({
  theme: "svetla",
  mapType: "turisticka",
  tilesUrl: "https://x/tiles.pmtiles",
  spriteUrl: "https://x/sprite",
  glyphsUrl: "https://x/fonts/{fontstack}/{range}.pbf",
  featuresUrl: "https://x/features.pmtiles"
});
const byId = (id) => style.layers.find((l) => l.id === id);

// 591 owner: no fences in the map; ours came at Mapy's z17 in a beige too pale to see on a town
test("fences show from Mapy's z16 as a thin grey line", () => {
  const fence = byId("feature-fence");
  assert.equal(fence.minzoom, FENCE_MIN_Z);
  assert.equal(FENCE_MIN_Z, 15, "Mapy's z16");
  assert.equal(fence.paint["line-color"], THEMES.svetla.fence);
  // 657 Mapy's fence is #838581 at its core, so ours went darker
  assert.equal(THEMES.svetla.fence, "#858585");
  assert.ok(valueAtZoom(fence.paint["line-width"], 15) >= 0.75, "about a pixel");
  assert.ok(byId("feature-hedge").minzoom >= 16, "hedges keep their own zoom");
});

// 657 owner: Mapy ticks a fence on one side; ours was a bare line
test("a fence has a short tick on its left every 17 px, as on Mapy", () => {
  const ticks = byId("feature-fence-ticks");
  const fence = byId("feature-fence");
  assert.equal(ticks.minzoom, fence.minzoom, "ticks come with the line");
  assert.equal(ticks.paint["line-color"], fence.paint["line-color"]);
  assert.equal(ticks.metadata["frico:derived"], "feature-fence");
  assert.ok(style.layers.indexOf(ticks) > style.layers.indexOf(fence), "drawn over the line");
  const width = ticks.paint["line-width"];
  assert.equal(width, FENCE_TICK.length);
  assert.equal(ticks.paint["line-offset"], -width / 2, "from the line out to its left");
  const [dash, gap] = ticks.paint["line-dasharray"];
  assert.ok(Math.abs((dash + gap) * width - 17) < 0.1, "17 px apart");
  assert.ok(dash * width <= 1.5, "a thin stroke");
  // guard rails and handrails stay bare lines
  assert.match(JSON.stringify(ticks.filter), /"subclass"\],""\],"fence"/);
  assert.ok(valueAtZoom(fence.paint["line-width"], 16) >= 1.2, "Mapy's line is about 1.4 px");
});

// 657 the historic map hides fences; their ticks must go with them
test("the historic map draws no fence ticks", () => {
  const base = buildStyle({
    theme: "svetla",
    mapType: "historicka",
    tilesUrl: "https://x/tiles.pmtiles",
    spriteUrl: "https://x/sprite",
    glyphsUrl: "https://x/fonts/{fontstack}/{range}.pbf",
    featuresUrl: "https://x/features.pmtiles"
  });
  const ticks = base.layers.find((l) => l.id === "feature-fence-ticks");
  assert.ok(!ticks || ticks.layout?.visibility === "none");
});

// 824 bug: from z14 to z16 the hiking map drew a wall's ticks without its line
test("on every map a wall and its ticks start together or are both hidden", () => {
  for (const { id: mapType } of MAP_TYPES) {
    const built = buildStyle({
      theme: "svetla", mapType, tilesUrl: "https://x/tiles.pmtiles", spriteUrl: "https://x/sprite",
      glyphsUrl: "https://x/fonts/{fontstack}/{range}.pbf", featuresUrl: "https://x/features.pmtiles"
    });
    const [line, ticks] = ["feature-wall", "feature-wall-teeth"].map((id) => built.layers.find((l) => l.id === id));
    const hidden = (l) => !l || l.layout?.visibility === "none";
    assert.equal(hidden(line), hidden(ticks), `${mapType}: both or neither`);
    if (!hidden(line)) assert.equal(line.minzoom, ticks.minzoom, `${mapType}: from one zoom`);
    if (mapType === "turisticka") assert.equal(line.minzoom, 15);
  }
});
