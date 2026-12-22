import { test } from "node:test";
import assert from "node:assert/strict";
import { buildStyle, WATER_NAME_HA } from "../../poc/web/themes.js";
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

// 751 at Mapy's z12 ours named Kuchajda, Kalné jazero and Vajnorský rybník; Mapy none of them
test("a lake is named from the zoom Mapy names one of its size", { skip: !spec && NEEDS_SPEC }, () => {
  for (const [name, ha, from] of [
    ["Neusiedler See", 31500, 7], ["Zdrž Hrušov", 2695.6, 10], ["Oravská priehrada", 3500, 10],
    ["Zlaté piesky", 52.4, 12], ["Čiernovodské jazero", 45.3, 12], ["Veľké jazero Rovinka", 36.1, 13],
    ["Štrbské pleso", 19.8, 13], ["Kuchajda", 7.4, 13], ["Fontána", 0.1, 15]
  ]) {
    const lake = { name, area_ha: ha };
    if (from > byId("water-pkg-name").minzoom) assert.equal(shown("water-pkg-name", from - 0.5, lake, 3), false, `${name} before`);
    assert.equal(shown("water-pkg-name", Math.max(from, byId("water-pkg-name").minzoom), lake, 3), true, name);
  }
});

test("the closer the map, the smaller the lake it names", () => {
  for (let i = 1; i < WATER_NAME_HA.length; i++) {
    assert.ok(WATER_NAME_HA[i][0] > WATER_NAME_HA[i - 1][0]);
    assert.ok(WATER_NAME_HA[i][1] < WATER_NAME_HA[i - 1][1]);
  }
});

test("the style stays valid", { skip: !spec && NEEDS_SPEC }, () => {
  assert.deepEqual(spec.validateStyleMin(style).map((e) => e.message), []);
});
