import { test } from "node:test";
import assert from "node:assert/strict";
import { buildStyle, PEAK_MIN_ELE } from "../../poc/web/themes.js";
import { styleSpec, NEEDS_SPEC } from "./spec.mjs";

const spec = styleSpec();
const style = buildStyle({
  theme: "svetla",
  mapType: "turisticka",
  tilesUrl: "https://x/tiles.pmtiles",
  spriteUrl: "https://x/sprite",
  glyphsUrl: "https://x/fonts/{fontstack}/{range}.pbf",
  waterUrl: "https://x/water.pmtiles",
  namesUrl: "https://x/names.pmtiles"
});
const byId = (id) => style.layers.find((l) => l.id === id);
const shown = (id, zoom, properties, type = 1) => {
  const { minzoom = 0, maxzoom = 24, filter } = byId(id);
  return zoom >= minzoom && zoom < maxzoom && spec.featureFilter(filter).filter({ zoom }, { type, properties });
};
const peak = (zoom, name, ele) => shown("mountain-peak", zoom, { class: "peak", rank: 1, name, ...(ele === undefined ? {} : { ele }) });

// 752 Jelení hrb (148 m) was one of two peaks on the region's overview, Obora (139 m) on the town's
test("a low hill waits for the zoom Mapy draws it at", { skip: !spec && NEEDS_SPEC }, () => {
  for (const [name, ele, from] of [
    ["Jelení hrb", 148, 13], ["Krzyżanka", 136, 13], ["Vŕšok", 157, 13], ["Bôr", 226, 13],
    ["Šibeniční vrch", 238, 12], ["Holá hora", 336, 9], ["Vysoká", 759, 9]
  ]) {
    assert.equal(peak(from, name, ele), true, name);
    if (from > 9) assert.equal(peak(from - 0.1, name, ele), false, `${name} before`);
  }
});

test("the edges: the threshold itself, no height, below the sea, a height without a name", { skip: !spec && NEEDS_SPEC }, () => {
  assert.equal(peak(10, "Rovno", 300), true);
  assert.equal(peak(10, "Skoro", 299), false);
  assert.equal(peak(10, "Bez výšky"), true);
  assert.equal(peak(13, "Pod morom", -3), true);
  assert.equal(peak(10, undefined, 501), true);
  assert.equal(PEAK_MIN_ELE[0][0], 0);
});

test("the style stays valid", { skip: !spec && NEEDS_SPEC }, () => {
  assert.deepEqual(spec.validateStyleMin(style).map((e) => e.message), []);
});
