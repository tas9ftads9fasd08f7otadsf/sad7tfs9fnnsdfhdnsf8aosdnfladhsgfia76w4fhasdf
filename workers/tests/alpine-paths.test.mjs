import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import {
  buildStyle, normalizeOverrides, THEMES, ALPINE_PATH_MIN_Z, ALPINE_PATH_DASH, ALPINE_PATH_HALO,
  ALPINE_PATH_DOT
} from "../../poc/web/themes.js";
import { regionStyle } from "../../poc/web/region-style.js";
import { layerOwners } from "../../poc/web/packages.js";
import { valueAtZoom } from "../../poc/web/layer-style.js";
import { styleSpec, NEEDS_SPEC } from "./spec.mjs";

const spec = styleSpec();
const style = buildStyle({
  theme: "svetla",
  mapType: "turisticka",
  tilesUrl: "https://x/tiles.pmtiles",
  spriteUrl: "https://x/sprite",
  glyphsUrl: "https://x/fonts/{fontstack}/{range}.pbf",
  pathsUrl: "https://x/paths.pmtiles",
  overrides: normalizeOverrides(JSON.parse(readFileSync(
    new URL("../../poc/web/style-overrides.json", import.meta.url)))).overrides
});
const byId = (id) => style.layers.find((l) => l.id === id);

// 603 Martinovka on Gerlach, a climbing route, was a plain brown path; Mapy dots and names it
test("a climbing route or an alpine path is Mapy's grey dotted line from its z15", { skip: !spec && NEEDS_SPEC }, () => {
  const dots = byId("path-alpine");
  assert.equal(dots.source, "paths");
  assert.equal(dots["source-layer"], "paths");
  assert.equal(dots.minzoom, ALPINE_PATH_MIN_Z);
  assert.equal(ALPINE_PATH_MIN_Z, 14);
  assert.equal(dots.layout["line-cap"], "round");
  assert.equal(ALPINE_PATH_DASH[0], 0, "dots");
  assert.equal(THEMES.svetla.alpinePath, "#8a8566");
  const drawn = (props) => spec.expression.createExpression(dots.filter).value
    .evaluate({ zoom: 15 }, { type: "LineString", properties: props });
  assert.equal(drawn({ class: "path", climbing: "route", name: "Martinovka" }), true);
  assert.equal(drawn({ class: "path", sac_scale: "difficult_alpine_hiking" }), true);
  assert.equal(drawn({ class: "path", trail_visibility: "bad" }), true);
  assert.equal(drawn({ class: "path", sac_scale: "mountain_hiking" }), false, "a mountain path stays a path");
});

test("a halo under the dots hides the base map's dashes and the route is named", () => {
  const halo = byId("path-alpine-halo");
  assert.ok(style.layers.indexOf(halo) < style.layers.indexOf(byId("path-alpine")));
  assert.ok(valueAtZoom(halo.paint["line-width"], 16) >= 2 * valueAtZoom(byId("path-alpine").paint["line-width"], 16));
  assert.deepEqual(ALPINE_PATH_HALO.map(([z]) => z), ALPINE_PATH_DOT.map(([z]) => z));
  const name = byId("path-alpine-name");
  assert.equal(name.layout["symbol-placement"], "line");
  assert.deepEqual(name.filter[2], ["has", "name"]);
});

test("the region style draws the paths package when the region has one", () => {
  const manifest = { regions: { r: { name: "R", pmtiles: "tiles/r.pmtiles", paths: "tiles/r-paths.pmtiles" } } };
  const s = regionStyle({ manifest, regionKey: "r", baseUrl: "https://x", theme: "svetla", mapType: "turisticka" });
  assert.equal(s.sources.paths.url, "pmtiles://https://x/tiles/r-paths.pmtiles");
  assert.deepEqual(layerOwners(s.layers.find((l) => l.id === "path-alpine")), ["paths"]);
  const workflow = readFileSync(new URL("../../.github/workflows/build-map-region.yml", import.meta.url), "utf8");
  assert.match(workflow, /--paths='\$\{\{ needs\.transport\.outputs\.paths_enabled/);
});
