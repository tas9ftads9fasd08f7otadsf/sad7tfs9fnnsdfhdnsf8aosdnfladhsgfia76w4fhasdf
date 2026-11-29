import { test } from "node:test";
import assert from "node:assert/strict";
import { buildStyle, THEMES } from "../../poc/web/themes.js";
import { FENCE_MIN_Z } from "../../poc/web/map-types.js";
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
  assert.equal(THEMES.svetla.fence, "#929292");
  assert.ok(valueAtZoom(fence.paint["line-width"], 15) >= 0.75, "about a pixel");
  assert.ok(byId("feature-wall").minzoom >= 16, "walls keep their own zoom");
});
