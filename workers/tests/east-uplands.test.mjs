import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { buildStyle, normalizeOverrides } from "../../poc/web/themes.js";
import { styleSpec, NEEDS_SPEC } from "./spec.mjs";

const spec = styleSpec();
const { overrides, problems } = normalizeOverrides(
  JSON.parse(readFileSync(new URL("../../poc/web/style-overrides.json", import.meta.url))));
const style = buildStyle({
  theme: "svetla",
  mapType: "turisticka",
  tilesUrl: "https://x/tiles.pmtiles",
  spriteUrl: "https://x/sprite",
  glyphsUrl: "https://x/fonts/{fontstack}/{range}.pbf",
  overrides
});
const byId = (id) => style.layers.find((l) => l.id === id);
const evaluate = (expr, properties) => {
  const parsed = spec.expression.createExpression(expr);
  assert.equal(parsed.result, "success", JSON.stringify(parsed.value));
  return parsed.value.evaluate({ zoom: 14 }, { type: "Polygon", properties });
};

// 450 Mapy browns allotments; 453 the green grass variant is parks (city.test.mjs)
test("allotments are a variant of their own", () => {
  assert.deepEqual(problems, []);
  const grass = style.layers.find((l) => l.id.startsWith("landcover-grass__var"));
  const garden = style.layers.find((l) => l.id.startsWith("landcover-garden__var"));
  assert.deepEqual(overrides.maps.turisticka.layers["landcover-garden"].variants[0].values, ["allotments"]);
  assert.ok(garden);
  assert.notDeepEqual(grass.paint["fill-color"], byId("landcover-grass").paint["fill-color"]);
});

// 450 the state border is a soft band with a dashed line, region borders go close up
test("the state border is a band with a dashed line, region borders end at z13", () => {
  assert.ok(byId("boundary-country").paint["line-blur"]);
  assert.ok(byId("boundary-country-line").paint["line-dasharray"]);
  assert.ok(style.layers.indexOf(byId("boundary-country")) < style.layers.indexOf(byId("boundary-country-line")));
  assert.equal(byId("boundary-region").maxzoom, 13);
});

// 450 OSM spells the title out; Mapy writes "CHKO Východné Karpaty"
test("a protected landscape area is named CHKO", { skip: !spec && NEEDS_SPEC }, () => {
  const field = byId("park-area-name").layout["text-field"];
  assert.equal(evaluate(field, { class: "chránená_krajinná_oblasť", name: "Chránená krajinná oblasť Východné Karpaty" }),
    "CHKO Východné Karpaty");
  assert.equal(evaluate(field, { class: "chránená_krajinná_oblasť", name: "Poloniny" }), "CHKO Poloniny");
  assert.equal(evaluate(field, { class: "prírodná_rezervácia", name: "Pod Beskydom" }), "PR Pod Beskydom");
});

// 709 the tiles class Malé Karpaty `conservation`; its label still read the long title
test("a CHKO is named short whatever its class", { skip: !spec && NEEDS_SPEC }, () => {
  const field = byId("park-area-name").layout["text-field"];
  const point = byId("park-name").layout["text-field"];
  const karpaty = { class: "conservation", name: "Chránená krajinná oblasť Malé Karpaty" };
  assert.equal(evaluate(field, karpaty), "CHKO Malé Karpaty");
  assert.equal(evaluate(point, karpaty), "CHKO Malé Karpaty");
  assert.equal(evaluate(field, { class: "national_park", name: "Chránená krajinná oblasť Záhorie" }),
    "CHKO Záhorie");
  assert.equal(evaluate(field, { class: "conservation", name: "Lesy Chránená krajinná oblasť X" }),
    "Lesy Chránená krajinná oblasť X");
  assert.equal(evaluate(field, { class: "conservation", name: "Chránená krajinná oblasť" }),
    "Chránená krajinná oblasť");
  assert.equal(evaluate(field, { class: "conservation", name: "Devínska Kobyla" }), "Devínska Kobyla");
});

// 709 Mapy writes "CHKO Malé Karpaty" along the band, not in the area's middle
test("a CHKO is named along its band", { skip: !spec && NEEDS_SPEC }, () => {
  const band = byId("park-band-name");
  assert.equal(band["source-layer"], "park_border");
  assert.equal(band.layout["symbol-placement"], "line");
  assert.equal(band.minzoom, 13);
  assert.ok(style.layers.indexOf(band) > style.layers.indexOf(byId("park")), "over its band");
  const border = { class: "chránená_krajinná_oblasť", name: "Chránená krajinná oblasť Malé Karpaty" };
  const karpaty = { ...border, label: 1 };
  assert.equal(evaluate(band.filter, karpaty), true);
  assert.equal(evaluate(band.layout["text-field"], karpaty), "CHKO Malé Karpaty");
  assert.equal(evaluate(band.filter, { class: "national_park", name: "Národný park Nízke Tatry", label: 1 }), true);
  assert.equal(evaluate(band.filter, border), false, "the true border");
  assert.equal(evaluate(band.filter, { class: "chránená_krajinná_oblasť", label: 1 }), false, "a nameless one");
  assert.equal(evaluate(band.filter, { class: "prírodná_rezervácia", name: "Roštún", label: 1 }), false);
  assert.equal(evaluate(band.filter, { class: "ochranné_pásmo", name: "Ochranné pásmo NP", label: 1 }), false);
  for (const id of ["park", "park-fade", "park-outline", "park-outline-teeth"]) {
    const filter = byId(id).filter;
    assert.equal(evaluate(filter, { ...karpaty, class: id.startsWith("park-outline") ? "conservation" : karpaty.class }),
      false, `${id} skips the name line`);
  }
  assert.equal(evaluate(byId("park").filter, border), true, "the band keeps the border");
  const area = byId("park-area-name").filter;
  assert.equal(evaluate(area, { class: "conservation", name: karpaty.name }), false, "named once");
  assert.equal(evaluate(area, { class: "national_park", name: "Národný park Nízke Tatry" }), false);
  assert.equal(evaluate(area, { class: "národná_prírodná_rezervácia", name: "Roštún" }), true);
  assert.equal(evaluate(area, { class: "conservation", name: "Devínska Kobyla" }), true);
  assert.equal(evaluate(area, { class: "conservation", name: "Chráněná krajinná oblast Pálava" }), false);
  assert.equal(evaluate(area, { class: "conservation", name: "Park Krajobrazowy Beskidu Małego" }), false);
  assert.equal(evaluate(area, { class: "conservation", name: "CHKO Záhorie" }), false);
  assert.equal(evaluate(area, { class: "conservation", name: "CHKOvisko" }), true);
});
