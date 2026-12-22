import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { buildStyle, normalizeOverrides, ISLET_RANK } from "../../poc/web/themes.js";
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

const shown = (id, zoom, properties, type = 1) => zoom >= byId(id).minzoom
  && spec.featureFilter(byId(id).filter).filter({ zoom }, { type, properties });
const text = (id, properties) => spec.expression.createExpression(byId(id).layout["text-field"])
  .value.evaluate({ zoom: 12 }, { type: 1, properties });

// 744 [what, layer, first style zoom it shows at, its properties]: Mapy's zooms less one
const FROM = [
  ["a cave", "feature-point", 13, { class: "cave_entrance", name: "Hajduškové" }],
  ["a spring", "water-pkg-point-name", 14, { class: "spring", name: "Vítkov" }],
  ["an airport", "aerodrome-label", 12, { class: "international", name: "Letisko" }],
  ["an airstrip", "aerodrome-label", 14, { class: "other", name: "Dubová" }],
  ["a river island", "place-islet", 11, { class: "island", rank: ISLET_RANK, name: "Sihoť" }],
  ["a CHKO", "park-name", 10, { class: "conservation", name: "Chránená krajinná oblasť Malé Karpaty" }],
  // 750 a reserve waits for its own area at z13
  ["a reserve", "park-area-name", 13, { class: "nature_reserve", name: "Roštún" }, 3]
];

// 744 our overview named caves, springs and airstrips Mapy leaves for closer up
test("each kind of name starts at Mapy's zoom", { skip: !spec && NEEDS_SPEC }, () => {
  for (const [what, id, from, properties, type] of FROM) {
    assert.equal(shown(id, from, properties, type), true, `${what} at z${from}`);
    assert.equal(shown(id, from - 0.1, properties, type), false, `${what} before z${from}`);
  }
});

test("a hut or a tower still shows before the caves", { skip: !spec && NEEDS_SPEC }, () => {
  assert.equal(shown("feature-point", 12, { class: "wilderness_hut", name: "Chata" }), true);
});

// 744 STAROHÁJSKY OSTROV stood in capitals as large as a mountain range's
test("a large island is a region, a small one a spot, none is both", { skip: !spec && NEEDS_SPEC }, () => {
  for (const [rank, small] of [[1, false], [ISLET_RANK - 1, false], [ISLET_RANK, true], [7, true], [undefined, true]]) {
    const island = { class: "island", name: "x", ...(rank === undefined ? {} : { rank }) };
    assert.equal(shown("place-islet", 12, island), small, `rank ${rank}`);
    assert.equal(shown("place-geo", 12, island), !small, `rank ${rank}`);
  }
  assert.equal(shown("place-geo", 12, { class: "region", rank: 7, name: "x" }), true);
  assert.equal(byId("place-islet").layout["text-transform"], undefined);
});

// 744 the range at Turecký vrch was labelled 992003, its register number
test("a shooting range shows its letter, never a register number", { skip: !spec && NEEDS_SPEC }, () => {
  for (const [ref, want] of [["B", "B"], ["12", "12"], ["992003", "Turecký vrch"], [undefined, "Turecký vrch"]]) {
    const got = text("military-range-name", { name: "Turecký vrch", ...(ref ? { ref } : {}) });
    assert.equal(String(got), want, String(ref));
  }
});

// 744 a square's fountain was named at z13 as a lake would be
test("a fountain is named from Mapy's z16, a pond before", { skip: !spec && NEEDS_SPEC }, () => {
  const water = (zoom, area_ha) => shown("water-pkg-name", zoom, { class: "water", name: "x", area_ha }, 3);
  assert.deepEqual([water(13, 0.16), water(14.9, 0.16), water(15, 0.16)], [false, false, true]);
  assert.equal(water(13, 0.5), true);
});

// 744 as large as Mapy's it met a peak's name on every screen and was dropped
test("a CHKO's name is large far out and makes way for a peak", { skip: !spec && NEEDS_SPEC }, () => {
  const { layout } = byId("park-name");
  const size = (name) => spec.expression.createPropertyExpression(layout["text-size"], spec.latest.layout_symbol["text-size"])
    .value.evaluate({ zoom: 10 }, { type: 1, properties: { class: "conservation", name } });
  assert.equal(size("Chránená krajinná oblasť Malé Karpaty"), 14);
  assert.equal(size("Abrod"), 10);
  assert.equal(layout["text-variable-anchor"].length, 9, "the diagonals too: peaks took all five straight places");
  assert.equal(byId("park-area-name").layout["text-variable-anchor"], undefined);
});
