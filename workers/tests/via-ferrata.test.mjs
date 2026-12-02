import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import {
  buildStyle, normalizeOverrides, THEMES, VIA_FERRATA_MIN_Z, VIA_FERRATA_DASH, ferrataGrade
} from "../../poc/web/themes.js";
import { FERRATA_BADGE } from "../../poc/web/route-shield-defs.js";
import { ferrataBadgeName, routeShieldRecipes } from "../../poc/web/route-shields.js";
import { styleSpec, NEEDS_SPEC } from "./spec.mjs";

const spec = styleSpec();
const style = buildStyle({
  theme: "svetla",
  mapType: "turisticka",
  tilesUrl: "https://x/tiles.pmtiles",
  spriteUrl: "https://x/sprite",
  glyphsUrl: "https://x/fonts/{fontstack}/{range}.pbf",
  featuresUrl: "https://x/features.pmtiles",
  overrides: normalizeOverrides(JSON.parse(readFileSync(
    new URL("../../poc/web/style-overrides.json", import.meta.url)))).overrides
});
const byId = (id) => style.layers.find((l) => l.id === id);

// 601 via ferratas were missing: OpenMapTiles drops `highway=via_ferrata`
test("a via ferrata is Mapy's red dotted line from its z14", () => {
  const line = byId("feature-via-ferrata");
  assert.ok(line, "drawn from the features package");
  assert.equal(line["source-layer"], "feature_line");
  assert.equal(line.minzoom, VIA_FERRATA_MIN_Z);
  assert.equal(VIA_FERRATA_MIN_Z, 13);
  assert.equal(line.layout["line-cap"], "round", "dots, not dashes");
  assert.equal(VIA_FERRATA_DASH[0], 0);
  assert.equal(line.paint["line-color"], "#c90000");
  assert.equal(THEMES.svetla.viaFerrata, "#c90000");
  for (const t of Object.values(THEMES)) assert.match(t.viaFerrata, /^#[0-9a-f]{6}$/);
});

// 601 Mapy writes A, B, B+, C for via_ferrata_scale 1, 2, 2+, 3
test("a section's grade is the letter Mapy writes", { skip: !spec && NEEDS_SPEC }, () => {
  const expr = spec.expression.createExpression(ferrataGrade(["get", "grade"])).value;
  const at = (grade) => expr.evaluate({ zoom: 16 }, { type: "Point", properties: { grade } });
  assert.equal(at("1"), "A");
  assert.equal(at("2"), "B");
  assert.equal(at("2+"), "B+");
  assert.equal(at("3"), "C");
  assert.equal(at("6"), "F");
});

// 601 a line label dropped off sections shorter than the badge, so the badge is a point
test("each section has a red badge at its middle, the hardest first", () => {
  const badge = byId("feature-via-ferrata-grade");
  assert.ok(badge);
  assert.equal(badge.layout["symbol-placement"], undefined, "a point, not along the line");
  assert.deepEqual(badge.filter[1], ["==", ["coalesce", ["get", "class"], ""], "via_ferrata_grade"]);
  assert.ok(badge.layout["symbol-sort-key"], "harder grades placed first");
  assert.equal(FERRATA_BADGE.fill, "#c90000");
  assert.equal(FERRATA_BADGE.radius, 0, "square corners");
  assert.ok(routeShieldRecipes().some((r) => r.name === ferrataBadgeName()), "baked into the sprite");
  const yml = readFileSync(new URL("../features/features.yml", import.meta.url), "utf8");
  assert.match(yml, /geometry: line_midpoint\n\s+min_zoom: 13\n\s+include_when:\n\s+highway: via_ferrata/);
  assert.match(readFileSync(new URL("../features/filter.txt", import.meta.url), "utf8"), /highway=via_ferrata/);
});
