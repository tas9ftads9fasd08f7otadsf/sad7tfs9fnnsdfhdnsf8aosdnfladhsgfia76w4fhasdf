import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { buildStyle, normalizeOverrides, EXIT_SHIELD, THEMES } from "../../poc/web/themes.js";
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

const ID = "road-shield-exit";
const shown = (type, properties) => spec.featureFilter(byId(ID).filter).filter({ zoom: 12 }, { type, properties });

// 740 Mapy numbers motorway exits from its z11; ours had them in the tiles and drew none
test("an exit's number shows from Mapy's z11, a road's own number does not", { skip: !spec && NEEDS_SPEC }, () => {
  assert.equal(byId(ID).minzoom, 10);
  const cases = [
    ["an exit", 1, { subclass: "junction", ref: "13" }, true],
    ["exit zero", 1, { subclass: "junction", ref: "0" }, true],
    ["an exit without a number", 1, { subclass: "junction", name: "Lamač" }, false],
    ["a motorway", 2, { class: "motorway", ref: "D1" }, false],
    ["a junction drawn as a line", 2, { subclass: "junction", ref: "13" }, false],
    ["a nameless point", 1, {}, false]
  ];
  for (const [what, type, properties, want] of cases) assert.equal(shown(type, properties), want, what);
});

test("the number sits on a pill of the theme, or on a halo until the sprite has one", () => {
  for (const theme of Object.keys(THEMES)) {
    const image = `${EXIT_SHIELD.shape}-exit-${theme}`;
    const baked = byId(ID, styleOf(theme, { icons: [image] }));
    assert.equal(baked.layout["icon-image"], image, theme);
    assert.equal(baked.paint["text-halo-color"], undefined, theme);
    const bare = byId(ID, styleOf(theme, { icons: ["other"] }));
    assert.equal(bare.layout["icon-image"], undefined, theme);
    assert.equal(bare.paint["text-halo-color"], THEMES[theme].shieldExit, theme);
  }
});

// 740 MapLibre places the last layer's labels first
test("a road's number wins the place over an exit's", () => {
  const index = (id) => style.layers.findIndex((l) => l.id === id);
  for (const id of ["euro", "motorway", "primary"]) assert.ok(index(ID) < index(`road-shield-${id}`), id);
});
