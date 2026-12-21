import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { buildStyle, normalizeOverrides, FIRST_REF } from "../../poc/web/themes.js";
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

const text = (properties) => spec.expression.createExpression(FIRST_REF).value.evaluate({ zoom: 12 }, { type: 2, properties });

// 743 a road that is both 2 and 61 had "2;61" in one shield
test("a shield holds one number", { skip: !spec && NEEDS_SPEC }, () => {
  const cases = [["2;61", "2"], ["61", "61"], ["D1", "D1"], ["2;61;63", "2"], ["I/18; I/64", "I/18"], [61, "61"], ["", ""]];
  for (const [ref, want] of cases) assert.equal(text({ ref }), want, String(ref));
});

test("every national shield takes its number that way", () => {
  for (const id of ["motorway", "primary", "secondary"]) {
    assert.deepEqual(byId(`road-shield-${id}`).layout["text-field"], FIRST_REF, id);
  }
});
