import { test } from "node:test";
import assert from "node:assert/strict";
import { buildStyle } from "../../poc/web/themes.js";
import { TOWN_POI_Z } from "../../poc/web/map-types.js";
import { styleSpec, NEEDS_SPEC } from "./spec.mjs";

const spec = styleSpec();
const style = buildStyle({
  theme: "svetla",
  mapType: "turisticka",
  tilesUrl: "https://x/tiles.pmtiles",
  spriteUrl: "https://x/sprite",
  glyphsUrl: "https://x/fonts/{fontstack}/{range}.pbf"
});
const shown = (id, cls, zoom) => {
  const layer = style.layers.find((l) => l.id === id);
  const filter = spec.expression.createExpression(layer.filter, spec.latest.filter_symbol);
  return filter.value.evaluate({ zoom }, { type: "Point", properties: { class: cls, subclass: cls, rank: 1 } });
};

// 592 Ivanka pri Dunaji at Mapy's z15 to z17: ours showed pizzerias, an ice cream shop,
// offices and companies; Mapy shows none until street level
test("restaurants, offices and toilets wait for street level, a hut and drinking water don't", { skip: !spec && NEEDS_SPEC }, () => {
  for (const cls of ["restaurant", "ice_cream", "office", "veterinary", "bicycle_rental"]) {
    assert.equal(shown("poi-major", cls, TOWN_POI_Z - 1), false, `${cls} below street level`);
    assert.equal(shown("poi-major", cls, TOWN_POI_Z), true, `${cls} at street level`);
  }
  assert.equal(shown("poi-road", "toilets", TOWN_POI_Z - 1), false);
  assert.equal(shown("poi-road", "drinking_water", 14), true, "a hiker's water stays");
  assert.equal(shown("poi-major", "alpine_hut", 14), true, "a hut stays");
});
