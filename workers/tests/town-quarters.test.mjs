import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { buildStyle, normalizeOverrides, QUARTER_NAME_ZOOMS, CITY_LIGHT_Z } from "../../poc/web/themes.js";
import { styleSpec, NEEDS_SPEC } from "./spec.mjs";
const spec = styleSpec();

const saved = JSON.parse(readFileSync(new URL("../../poc/web/style-overrides.json", import.meta.url)));
const styleOf = (theme = "svetla", extra = {}) => buildStyle({
  theme,
  mapType: "turisticka",
  tilesUrl: "https://x/tiles.pmtiles",
  namesUrl: "https://x/names.pmtiles",
  featuresUrl: "https://x/features.pmtiles",
  pointsUrl: "https://x/points.pmtiles",
  boundariesUrl: "https://x/boundaries.pmtiles",
  waterUrl: "https://x/water.pmtiles",
  spriteUrl: "https://x/sprite",
  glyphsUrl: "https://x/fonts/{fontstack}/{range}.pbf",
  overrides: normalizeOverrides(saved).overrides,
  ...extra
});
const style = styleOf();
const byId = (id, s = style) => s.layers.find((l) => l.id === id);

const layout = (id, prop, zoom, properties) => {
  const { value } = spec.expression.createPropertyExpression(byId(id).layout[prop], spec.latest.layout_symbol[prop]);
  return value.evaluate({ zoom }, { type: 1, properties });
};

// 741 at Mapy's z13 and z14 a town is full of quarter names; ours showed one or two
test("quarters are named from Mapy's z13 and handed to the base map at z14", { skip: !spec && NEEDS_SPEC }, () => {
  const layer = byId("names-quarter");
  assert.deepEqual([layer.minzoom, layer.maxzoom], [12, 14]);
  assert.deepEqual(QUARTER_NAME_ZOOMS, [12, 14]);
  assert.ok(byId("place-neighbourhood").minzoom <= layer.maxzoom, "no gap between the two");
  const { filter } = spec.featureFilter(layer.filter);
  for (const [cls, want] of [["quarter", true], ["neighbourhood", false], ["suburb", false], ["hamlet", false], [undefined, false]]) {
    assert.equal(filter({ zoom: 12 }, { type: 1, properties: cls ? { class: cls } : {} }), want, String(cls));
  }
});

test("without the names package the style has no quarter layer", () => {
  assert.equal(byId("names-quarter", styleOf("svetla", { namesUrl: undefined })), undefined);
});

// 741 Mapy's overview names towns and villages, no suburb before its z13
test("suburbs wait for Mapy's z13", () => {
  assert.equal(byId("place-suburb").minzoom, 12);
});

test("a quarter's name is larger than a farm's", { skip: !spec && NEEDS_SPEC }, () => {
  for (const z of [13, 14, 18, 20]) {
    const size = (cls) => layout("place-neighbourhood", "text-size", z, { class: cls });
    assert.ok(size("quarter") > size("farm"), `z${z}`);
    // 753 Mapy sets a neighbourhood smaller than the quarter around it
    assert.ok(size("farm") < size("neighbourhood") && size("neighbourhood") < size("quarter"), `z${z}`);
  }
});

// 741 a bold BRATISLAVA covered the old town close up; Mapy's is light from its z15
test("a city's name is bold far out and light close up", { skip: !spec && NEEDS_SPEC }, () => {
  const bold = (z) => /bold/i.test(JSON.stringify(layout("place-city", "text-font", z, { class: "city" })));
  assert.deepEqual([4, CITY_LIGHT_Z - 0.1, CITY_LIGHT_Z, 20].map(bold), [true, true, false, false]);
});
