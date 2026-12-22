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
const LINE = 2;
const shields = (properties) => ["motorway", "primary", "secondary"]
  .filter((id) => shown(`road-shield-${id}`, 13, properties, LINE));

// 754 road 127 at Chorvátsky Grob was red on its slip roads and blue beside them
test("a trunk road with a plain number has the blue shield", { skip: !spec && NEEDS_SPEC }, () => {
  assert.deepEqual(shields({ class: "trunk", ref: "127", network: "road" }), ["primary"]);
  assert.deepEqual(shields({ class: "trunk", ref: "2;61" }), ["primary"]);
});

test("an expressway, a motorway and a road of a known network keep theirs", { skip: !spec && NEEDS_SPEC }, () => {
  assert.deepEqual(shields({ class: "trunk", ref: "R7" }), ["motorway"]);
  assert.deepEqual(shields({ class: "motorway", ref: "D1" }), ["motorway"]);
  assert.deepEqual(shields({ class: "motorway", ref: "4" }), ["motorway"]);
  assert.deepEqual(shields({ class: "trunk", ref: "61", route_1_network: "sk:primary" }), ["motorway"]);
  assert.deepEqual(shields({ class: "primary", ref: "61" }), ["primary"]);
  assert.deepEqual(shields({ class: "secondary", ref: "503" }), ["secondary"]);
});

test("no number, no shield", { skip: !spec && NEEDS_SPEC }, () => {
  assert.deepEqual(shields({ class: "trunk" }), []);
  assert.deepEqual(shields({ class: "trunk", ref: "14", subclass: "junction" }), []);
});

test("the style stays valid", { skip: !spec && NEEDS_SPEC }, () => {
  assert.deepEqual(spec.validateStyleMin(style).map((e) => e.message), []);
});
