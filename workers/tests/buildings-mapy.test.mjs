import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { buildStyle, normalizeOverrides, BUILDING_LIGHT } from "../../poc/web/themes.js";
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

// 604 the default light (0.5) shaded old-town walls #6e685c; Mapy's are a soft #bfb8a9
test("3D buildings get a soft light and Mapy's roof colour", () => {
  assert.equal(style.light.intensity, BUILDING_LIGHT);
  assert.ok(BUILDING_LIGHT <= 0.2);
  assert.equal(byId("building-3d").paint["fill-extrusion-color"], "#d8ccb1",
    "lit, it comes out Mapy's #dfd3b9 roof");
});

// 604 garden colonies (Malá Osada) were tan #ddcfae; Mapy paints them as residential land
test("a garden colony has the residential land's colour at every zoom", () => {
  const allotments = style.layers.find((l) => l.id.startsWith("landcover-garden__var")
    && JSON.stringify(l.filter).includes("allotments"));
  assert.ok(allotments);
  const town = byId("landuse-residential");
  for (const z of [13, 14, 15, 17]) {
    assert.equal(valueAtZoom(allotments.paint["fill-color"], z), valueAtZoom(town.paint["fill-color"], z), `z${z}`);
  }
});
