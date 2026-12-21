import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { buildStyle, normalizeOverrides, TRAM_MIN_Z, THEMES } from "../../poc/web/themes.js";
import { styleSpec, NEEDS_SPEC } from "./spec.mjs";
const spec = styleSpec();
import { valueAtZoom } from "../../poc/web/layer-style.js";
import { layerOwners } from "../../poc/web/packages.js";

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

const drawnBy = (properties, zoom = 16) => ["rail-bg", "rail-hatch", "tram", "tram-ties"].filter((id) =>
  zoom >= byId(id).minzoom && spec.featureFilter(byId(id).filter).filter({ zoom }, { type: 2, properties }));

// 742 a tram was drawn as a railway, the widest dark band of an old town
test("a tram is drawn as a tram, every other track as a railway", { skip: !spec && NEEDS_SPEC }, () => {
  const rail = ["rail-bg", "rail-hatch"];
  const cases = [
    [{ class: "transit", subclass: "tram" }, ["tram", "tram-ties"]],
    [{ class: "transit", subclass: "subway" }, rail],
    [{ class: "transit", subclass: "light_rail" }, rail],
    [{ class: "transit" }, rail],
    [{ class: "rail", subclass: "rail" }, rail],
    [{ class: "primary" }, []]
  ];
  for (const [properties, want] of cases) assert.deepEqual(drawnBy(properties), want, JSON.stringify(properties));
});

test("trams show from Mapy's z16", { skip: !spec && NEEDS_SPEC }, () => {
  assert.equal(TRAM_MIN_Z, 15);
  assert.deepEqual(drawnBy({ class: "transit", subclass: "tram" }, 14.9), []);
});

test("two rails and their ties stay thinner than the railway band", () => {
  const { "line-gap-width": gap, "line-width": rail } = byId("tram").paint;
  for (const z of [15, 16, 17]) {
    const whole = valueAtZoom(gap, z) + 2 * rail;
    assert.ok(whole < valueAtZoom(byId("rail-bg").paint["line-width"], z), `z${z}`);
    assert.ok(valueAtZoom(byId("tram-ties").paint["line-width"], z) > whole, `ties reach past the rails at z${z}`);
  }
});

test("trams go on and off with the railways", () => {
  for (const id of ["tram", "tram-ties"]) assert.deepEqual(layerOwners(byId(id)), ["railways"], id);
});

test("each theme colours its trams", () => {
  for (const theme of Object.keys(THEMES)) {
    assert.equal(byId("tram", styleOf(theme)).paint["line-color"], THEMES[theme].tram, theme);
  }
});
