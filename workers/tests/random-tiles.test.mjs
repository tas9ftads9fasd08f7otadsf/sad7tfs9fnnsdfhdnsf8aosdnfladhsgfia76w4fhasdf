import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { buildStyle, normalizeOverrides, valueAtZoom } from "../../poc/web/themes.js";

const { overrides, problems } = normalizeOverrides(
  JSON.parse(readFileSync(new URL("../../poc/web/style-overrides.json", import.meta.url))));
const style = buildStyle({
  theme: "svetla",
  mapType: "turisticka",
  tilesUrl: "https://x/tiles.pmtiles",
  spriteUrl: "https://x/sprite",
  glyphsUrl: "https://x/fonts/{fontstack}/{range}.pbf",
  contoursUrl: "https://x/contours.pmtiles",
  featuresUrl: "https://x/features.pmtiles",
  overrides
});
const byId = (id) => style.layers.find((l) => l.id === id);
const L = overrides.maps.turisticka.layers;

// 455 random tiles: Mapy's contours fade into forest close up, orchards stay plain
test("contours fade from z14 and orchards are a plain variant", () => {
  assert.deepEqual(problems, []);
  for (const id of ["contour-minor", "contour-major"]) {
    assert.ok(valueAtZoom(byId(id).paint["line-opacity"], 15) < 1, id);
    assert.equal(valueAtZoom(byId(id).paint["line-opacity"], 12), 1, id);
  }
  assert.ok(L["landcover-garden"].variants.some((v) => v.values.includes("orchard")));
});

// 455 a secondary road had no dark edge at Mapy's z13
// 599 Mapy edges it in olive: 2 px of #ccbf35 a side at z13 near Pezinok
// 739 the edge starts at Mapy's z10, two zooms before the smaller roads'
test("a secondary road's casing is its own colour far out, olive from z9", () => {
  const casing = byId("road-secondary-casing").paint["line-color"];
  const fill = byId("road-secondary").paint["line-color"];
  assert.equal(valueAtZoom(casing, 8), valueAtZoom(fill, 8));
  for (const z of [9, 11, 12, 14]) assert.notEqual(valueAtZoom(casing, z), valueAtZoom(fill, z), `z${z}`);
});

// 455 power lines wait for z13 on the default map
test("power lines start at z13 on the default map", () => {
  const power = byId("feature-power");
  assert.ok(power && power.minzoom >= 13);
});
