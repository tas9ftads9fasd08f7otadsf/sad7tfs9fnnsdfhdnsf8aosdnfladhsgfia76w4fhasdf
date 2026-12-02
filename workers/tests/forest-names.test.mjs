import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import {
  buildStyle, normalizeOverrides, THEMES, CLOSED_PATH_MIN_Z, WATERWAY_NAME_MAX_ANGLE
} from "../../poc/web/themes.js";
import { styleSpec, NEEDS_SPEC } from "./spec.mjs";

const spec = styleSpec();
const style = buildStyle({
  theme: "svetla",
  mapType: "turisticka",
  tilesUrl: "https://x/tiles.pmtiles",
  spriteUrl: "https://x/sprite",
  glyphsUrl: "https://x/fonts/{fontstack}/{range}.pbf",
  waterUrl: "https://x/water.pmtiles",
  overrides: normalizeOverrides(JSON.parse(readFileSync(
    new URL("../../poc/web/style-overrides.json", import.meta.url)))).overrides
});
const byId = (id) => style.layers.find((l) => l.id === id);
const at = (id) => style.layers.findIndex((l) => l.id === id);
const passes = (filter, props, type = "LineString") =>
  spec.expression.createExpression(filter).value.evaluate({ zoom: 15 }, { type, properties: props });

// 602 Parná in NPR Roštún lost its name to the reserve's label; Mapy keeps the stream's
test("a stream's name is placed before a reserve's, and may follow a winding stream", () => {
  // MapLibre places the later layer first
  for (const park of ["park-name", "park-area-name"]) {
    assert.ok(at(park) < at("water-pkg-waterway-name"), park);
    assert.ok(at(park) < at("waterway-name"), park);
  }
  assert.equal(byId("water-pkg-waterway-name").layout["text-max-angle"], WATERWAY_NAME_MAX_ANGLE);
  assert.ok(WATERWAY_NAME_MAX_ANGLE > 45, "more than MapLibre's default");
});

// 602 bug: a peak whose name collided left a bare triangle; Mapy draws no unnamed peak
test("a peak shows only with its name", { skip: !spec && NEEDS_SPEC }, () => {
  const peak = byId("mountain-peak");
  assert.equal(peak.layout["text-optional"], false);
  assert.equal(passes(peak.filter, { class: "peak", rank: 1 }, "Point"), false, "no name, no height");
  // 605 bug: 602 dropped the unnamed 501 m peak too; Mapy shows its triangle and height
  assert.equal(passes(peak.filter, { class: "peak", rank: 3, ele: 501 }, "Point"), true, "a height alone");
  assert.equal(passes(peak.filter, { class: "peak", rank: 1, name: "Sedlo" }, "Point"), true);
});

// 602 Mapy crosses out paths and tracks closed to walkers, as in NPR Roštún, from its z15
test("a path or track closed to walkers carries small red crosses", { skip: !spec && NEEDS_SPEC }, () => {
  const mark = byId("road-closed-mark");
  assert.ok(mark);
  assert.equal(mark.minzoom, CLOSED_PATH_MIN_Z);
  assert.equal(CLOSED_PATH_MIN_Z, 14);
  assert.equal(mark.layout["text-field"], "×");
  assert.equal(mark.paint["text-color"], THEMES.svetla.closedPath);
  for (const t of Object.values(THEMES)) assert.match(t.closedPath, /^#[0-9a-f]{6}$/);
  assert.equal(passes(mark.filter, { class: "path", access: "no" }), true);
  assert.equal(passes(mark.filter, { class: "track", access: "no" }), true);
  assert.equal(passes(mark.filter, { class: "path", access: "no", foot: "yes" }), false, "walkers allowed");
  assert.equal(passes(mark.filter, { class: "path" }), false);
  assert.equal(passes(mark.filter, { class: "minor", access: "no" }), false, "not on streets");
});
