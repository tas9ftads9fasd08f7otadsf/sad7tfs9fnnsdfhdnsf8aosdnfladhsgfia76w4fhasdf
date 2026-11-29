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
  overrides: normalizeOverrides(JSON.parse(readFileSync(
    new URL("../../poc/web/style-overrides.json", import.meta.url)))).overrides
});
const byId = (id) => style.layers.find((l) => l.id === id);

// 598 Mapy draws a paved track in brown #9d9377; ours was dark at z14 and grey-blue from z15
test("a paved track is Mapy's solid brown line, then a light lane with brown edges", () => {
  const lane = byId("road-track__var1");
  const edge = byId("road-track__var1__outline");
  assert.ok(lane && edge, "the paved variant and its outline");
  assert.equal(valueAtZoom(lane.paint["line-color"], 14), "#9d9377", "Mapy's z15");
  assert.equal(valueAtZoom(lane.paint["line-color"], 15), "#ececf1", "Mapy's z16");
  assert.equal(valueAtZoom(edge.paint["line-color"], 15), "#9e9477");
  assert.equal(valueAtZoom(edge.paint["line-opacity"], 14), 0, "no edges while the line is thin");
  assert.equal(valueAtZoom(edge.paint["line-opacity"], 15), 1);
});
