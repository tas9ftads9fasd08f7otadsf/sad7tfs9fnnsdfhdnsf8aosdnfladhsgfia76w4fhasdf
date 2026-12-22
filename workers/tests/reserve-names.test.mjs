import { test } from "node:test";
import assert from "node:assert/strict";
import { buildStyle } from "../../poc/web/themes.js";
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
const AREA = 3;
const title = (id, properties) => String(spec.expression.createExpression(byId(id).layout["text-field"]).value
  .evaluate({ zoom: 14 }, { type: AREA, properties }));

// 750 the tiles say "Národná prírodná rezervácia", the style looked for underscores
test("a reserve's kind is read in either spelling", { skip: !spec && NEEDS_SPEC }, () => {
  for (const [cls, want] of [
    ["Národná prírodná rezervácia", "NPR Šúr"], ["národná_prírodná_rezervácia", "NPR Šúr"],
    ["Prírodná rezervácia", "PR Šúr"], ["Prírodná pamiatka", "PP Šúr"], ["Chránený areál", "CHA Šúr"],
    ["Chránená krajinná oblasť", "CHKO Šúr"], ["wildlife_refuge", "Šúr"], [undefined, "Šúr"]
  ]) assert.equal(title("park-area-name", { class: cls, name: "Šúr" }), want, String(cls));
});

// 750 Šúr stood seven times on one screen: the buffer zone wrote the name too
test("a buffer zone has neither a name nor a border", { skip: !spec && NEEDS_SPEC }, () => {
  const zone = { class: "Ochranné pásmo národnej prírodnej rezervácie", name: "Šúr" };
  assert.equal(shown("park-area-name", 14, zone, AREA), false);
  const border = style.layers.filter((l) => l["source-layer"] === "park_border");
  assert.ok(border.length > 0);
  for (const { id, minzoom = 0 } of border) assert.equal(shown(id, Math.max(minzoom, 14), zone, 2), false, id);
});

// 750 Alúvium Rudavy, a Ramsar site, was written beside the reserve it covers
test("wetlands, bird areas and old towns aren't named as reserves", { skip: !spec && NEEDS_SPEC }, () => {
  for (const cls of ["ramsar", "Natura 2000", "historic", "pamiatková rezervácia"]) {
    assert.equal(shown("park-area-name", 14, { class: cls, name: "Alúvium Rudavy" }, AREA), false, cls);
  }
});

// 750 Bežnisko was named at Mapy's z12, where Mapy names only the CHKO
test("a reserve is named from Mapy's z14, a CHKO from its z11", { skip: !spec && NEEDS_SPEC }, () => {
  const reserve = { class: "Prírodná rezervácia", name: "Bežnisko" };
  const chko = { class: "conservation", name: "Chránená krajinná oblasť Malé Karpaty" };
  for (const z of [10, 11, 12]) {
    assert.equal(shown("park-name", z, reserve), false, `reserve z${z}`);
    assert.equal(shown("park-name", z, chko), true, `CHKO z${z}`);
  }
  assert.equal(shown("park-area-name", 13, reserve, AREA), true);
  assert.equal(shown("park-name", 11, { class: "Národný park", name: "Slovenský raj" }), true, "a park by its class");
});

test("the style stays valid", { skip: !spec && NEEDS_SPEC }, () => {
  assert.deepEqual(spec.validateStyleMin(style).map((e) => e.message), []);
});
