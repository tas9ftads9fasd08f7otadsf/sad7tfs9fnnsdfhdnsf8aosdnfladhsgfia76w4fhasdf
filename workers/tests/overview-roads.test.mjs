import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { buildStyle, normalizeOverrides, ROAD_CASING_EDGE_FAR } from "../../poc/web/themes.js";
import { RAIL_MIN_Z } from "../../poc/web/map-types.js";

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

const at = (id, z) => {
  const e = byId(id).paint["line-width"];
  for (let i = 3; i < e.length; i += 2) if (e[i] === z) return e[i + 1][1];
  throw new Error(`${id} has no stop at z${z}`);
};

// 739 [road, style zoom, fill, whole width] in CSS px on Mapy's tiles, one zoom on
const MAPY = [
  ["motorway", 7, 1.3, 4.9], ["motorway", 8, 1.7, 5.6], ["motorway", 10, 2, 6],
  ["primary", 7, 0.9, 3.5], ["primary", 8, 1.8, 4.5], ["primary", 10, 2.7, 5.5],
  ["secondary", 9, 1.4, 3.6], ["secondary", 10, 2.4, 4.6], ["secondary", 11, 2.8, 4.8]
];

// 739 far out our main roads were hairlines without an edge, 0.4 to 1 px wide
test("main roads are as wide far out as on Mapy, edge included", () => {
  for (const [road, z, fill, whole] of MAPY) {
    assert.ok(Math.abs(at(`road-${road}`, z) - fill) <= 0.3, `${road} z${z} fill`);
    assert.ok(Math.abs(at(`road-${road}-casing`, z) - whole) <= 0.5, `${road} z${z} whole`);
  }
});

// 739 a casing layer that starts later than its road leaves the road bare
test("an edge is drawn from the zoom Mapy draws it", () => {
  for (const [road, from] of [["motorway", 7], ["trunk", 7], ["primary", 7], ["secondary", 9], ["tertiary", 10]]) {
    for (const pass of ["", "-bridge", "-tunnel"]) {
      assert.equal(byId(`road-${road}-casing${pass}`).minzoom, from, `${road}${pass}`);
    }
  }
});

// 739 the olive edge used to wait for z11 and drew in the road's own yellow before
test("a secondary road's edge is olive wherever it is drawn", () => {
  const colour = byId("road-secondary-casing").paint["line-color"];
  const at9 = Array.isArray(colour) ? colour[colour.indexOf(9) + 1] : colour;
  assert.equal(at9, "#cbbf36");
  assert.ok(Math.abs(at("road-secondary-casing", 9) - at("road-secondary", 9) - 2 * ROAD_CASING_EDGE_FAR) < 1e-9);
});

test("a road only widens with the zoom", () => {
  for (const road of ["motorway", "trunk", "primary", "secondary"]) {
    for (const id of [`road-${road}`, `road-${road}-casing`]) {
      const w = byId(id).paint["line-width"].slice(4).filter((_, i) => i % 2 === 0).map((v) => v[1]);
      assert.deepEqual([...w].sort((a, b) => a - b), w, id);
    }
  }
});

// 739 dark railways were the strongest lines of our overview; Mapy has none below its z11
test("railways wait for Mapy's zoom on the default map alone", () => {
  assert.equal(RAIL_MIN_Z, 10);
  for (const id of ["rail-bg", "rail-hatch"]) assert.ok(byId(id).minzoom >= RAIL_MIN_Z, id);
  assert.ok(byId("rail-bg", styleOf("svetla", { mapType: "zakladna" })).minzoom < RAIL_MIN_Z);
});
