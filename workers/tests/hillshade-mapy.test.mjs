import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { buildStyle, normalizeOverrides } from "../../poc/web/themes.js";
import { valueAtZoom } from "../../poc/web/layer-style.js";

const style = buildStyle({
  theme: "svetla",
  mapType: "turisticka",
  tilesUrl: "https://x/tiles.pmtiles",
  spriteUrl: "https://x/sprite",
  glyphsUrl: "https://x/fonts/{fontstack}/{range}.pbf",
  demTiles: "https://x/terrain.pmtiles",
  overrides: normalizeOverrides(JSON.parse(readFileSync(
    new URL("../../poc/web/style-overrides.json", import.meta.url)))).overrides
});
const paint = style.layers.find((l) => l.id === "hillshade").paint;
const alpha = (hex) => parseInt(hex.slice(7, 9), 16) / 255;

// 593 measured at four Malé Karpaty places, Mapy z13–z17: its shadows are strong far out
// and light close up; 588's dark curve was 12–24 levels too dark from Mapy's z15
test("shaded slopes are as dark as Mapy's at each zoom: strong far out, light close up", () => {
  assert.ok(alpha(paint["hillshade-shadow-color"]) >= 0.85, paint["hillshade-shadow-color"]);
  const at = (z) => valueAtZoom(paint["hillshade-exaggeration"], z);
  assert.ok(at(12) >= 0.85, `Mapy's z13 ${at(12)}`);
  assert.ok(at(13) >= 0.5 && at(13) <= 0.6, `Mapy's z14 ${at(13)}`);
  for (const z of [14, 15]) assert.ok(at(z) >= 0.4 && at(z) <= 0.5, `z${z} ${at(z)}`);
  assert.ok(at(16) <= 0.45, `Mapy's z17 ${at(16)}`);
});
