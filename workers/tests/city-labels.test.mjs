import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { buildStyle, normalizeOverrides } from "../../poc/web/themes.js";
import { styleSpec, NEEDS_SPEC } from "./spec.mjs";

const saved = JSON.parse(readFileSync(new URL("../../poc/web/style-overrides.json", import.meta.url)));
const spec = styleSpec();
const { layers } = buildStyle({
  theme: "svetla",
  mapType: "turisticka",
  tilesUrl: "https://x/tiles.pmtiles",
  spriteUrl: "https://x/sprite",
  glyphsUrl: "https://x/fonts/{fontstack}/{range}.pbf",
  overrides: normalizeOverrides(saved).overrides
});
const at = (key, zoom, properties = {}) => {
  const { value } = spec.expression.createPropertyExpression(
    layers.find((l) => l.id === "place-city").layout[key], spec.latest.layout_symbol[key]);
  return value.evaluate({ zoom }, { type: 1, properties: { class: "city", ...properties } });
};
const size = (zoom, properties) => at("text-size", zoom, properties);
const CAPITAL = { capital: 2 };

// 541 Mapy draws a city at 14px to z9 and at 27px from z10 on; ours crept from 12px to 22px
// 753 that was Košice: Bratislava, a capital, is 20.6px on Mapy's z9 and z10
test("a city name is small to zoom 9 and large from zoom 10 on", { skip: !spec && NEEDS_SPEC }, () => {
  for (const z of [7, 8, 9]) {
    assert.ok(size(z) <= 17, `small at z${z}`);
    assert.ok(size(z, CAPITAL) > size(z) + 3, `a capital is larger at z${z}`);
  }
  for (const who of [{}, CAPITAL]) {
    for (const z of [10, 11, 12, 13]) assert.ok(Math.abs(size(z, who) - 27) < 1, `z${z}`);
    assert.ok(size(5, who) < size(9, who), "grows towards z9");
  }
});

// 753 Mapy writes Košice, Prešov and Nitra in small letters far out, BRATISLAVA never
test("a capital is always in capitals, another city from Mapy's z11", { skip: !spec && NEEDS_SPEC }, () => {
  for (const z of [4, 9, 9.9, 10, 16]) assert.equal(String(at("text-transform", z, CAPITAL)), "uppercase", `z${z}`);
  assert.deepEqual([4, 9.9, 10, 16].map((z) => String(at("text-transform", z))), ["none", "none", "uppercase", "uppercase"]);
  assert.equal(String(at("text-transform", 8, { capital: 4 })), "none", "a region's seat is no capital");
  assert.match(JSON.stringify(layers.find((l) => l.id === "place-city").layout["text-font"]), /[Bb]old/);
});
