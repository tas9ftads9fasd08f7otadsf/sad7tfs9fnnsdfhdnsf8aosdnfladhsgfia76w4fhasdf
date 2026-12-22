import { test } from "node:test";
import assert from "node:assert/strict";
import { buildStyle, TOWN_BOLD_Z, THEMES } from "../../poc/web/themes.js";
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
const evaluate = (id, group, key, zoom, properties) => spec.expression
  .createPropertyExpression(byId(id)[group][key], spec.latest[`${group}_symbol`][key])
  .value.evaluate({ zoom }, { type: 1, properties });

// 753 at Mapy's z10 towns are regular and no village is named; ours had bold towns among villages
test("towns turn bold and villages come at Mapy's z11", { skip: !spec && NEEDS_SPEC }, () => {
  assert.equal(TOWN_BOLD_Z, 10);
  const bold = (z) => /bold/i.test(JSON.stringify(evaluate("place-town", "layout", "text-font", z, { class: "town" })));
  assert.deepEqual([7, 9.9, 10, 14].map(bold), [false, false, true, true]);
  assert.equal(shown("place-village", 9.9, { class: "village" }), false);
  assert.equal(shown("place-village", 10, { class: "village" }), true);
});

// 753 Staré Grunty at Mapy's z15 is 1.65 times ours, Nové pálenisko beside it small and grey
test("a quarter is large and dark close up, a neighbourhood small and grey", { skip: !spec && NEEDS_SPEC }, () => {
  const size = (z, cls) => evaluate("place-neighbourhood", "layout", "text-size", z, { class: cls });
  assert.deepEqual([13, 14].map((z) => size(z, "quarter")), [15.4, 21]);
  assert.equal(size(14, "neighbourhood"), 14);
  const color = (cls) => String(evaluate("place-neighbourhood", "paint", "text-color", 14, { class: cls }));
  assert.notEqual(color("neighbourhood"), color("quarter"));
  assert.equal(color("farm"), color("quarter"));
  assert.ok(THEMES.svetla.localityText);
});

test("a quarter keeps its size where the base map takes it over", { skip: !spec && NEEDS_SPEC }, () => {
  const names = (z) => evaluate("names-quarter", "layout", "text-size", z, { class: "quarter" });
  assert.equal(names(13), 15.4);
});

test("the style stays valid", { skip: !spec && NEEDS_SPEC }, () => {
  assert.deepEqual(spec.validateStyleMin(style).map((e) => e.message), []);
});
