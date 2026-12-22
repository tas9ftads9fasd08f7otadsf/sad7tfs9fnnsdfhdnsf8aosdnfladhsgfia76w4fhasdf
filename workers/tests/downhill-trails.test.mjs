import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { markImages } from "../../poc/web/marks.js";
import { THEMES, TRAIL_KIND_COLOURED, buildStyle } from "../../poc/web/themes.js";

const theme = Object.keys(THEMES)[0];
const style = buildStyle({
  theme,
  tilesUrl: "pmtiles://x/t.pmtiles",
  spriteUrl: "https://x/sprite",
  glyphsUrl: "https://x/{fontstack}/{range}.pbf",
  trailsUrl: "pmtiles://x/trails.pmtiles",
  icons: markImages().map((m) => m.name).concat("bicycle", "arrow-stick"),
  sdfIcons: true
});
const layer = (id) => style.layers.find((l) => l.id === id);
const read = (path) => readFileSync(new URL(path, import.meta.url), "utf8");

test("761 a mountain-bike trail takes its route's colour, a cycle route stays one magenta", () => {
  assert.deepEqual(TRAIL_KIND_COLOURED, ["bicycle"]);
  assert.ok(JSON.stringify(layer("trail-mtb-label").paint["text-color"]).includes('"colour"'));
  assert.ok(!JSON.stringify(layer("trail-bicycle-label").paint["text-color"]).includes('"colour"'));
});

test("761 a mountain-bike trail has no sign, only its bicycle from Mapy's z14", () => {
  assert.equal(layer("trail-mtb-mark"), undefined);
  assert.ok(!JSON.stringify(layer("trail-mtb-icon").filter).includes('"mark"'));
  assert.match(read("../../poc/web/style-overrides.json"), /"trail-mtb-icon": \{\s*"minzoom": 13\b/);
});

test("761 one-way arrows follow the tiles' direction, turned for -1", () => {
  for (const id of ["trail-mtb-arrow", "trail-bicycle-arrow"]) {
    const arrow = layer(id);
    assert.equal(arrow["source-layer"], "trail");
    assert.ok(JSON.stringify(arrow.filter).includes('["has","oneway"]'));
    assert.deepEqual(arrow.layout["icon-rotate"], ["case", ["==", ["coalesce", ["get", "oneway"], 0], -1], 180, 0]);
    assert.equal(arrow.layout["icon-rotation-alignment"], "map");
  }
  assert.equal(layer("trail-hiking-arrow"), undefined);
  assert.match(read("../trails/trails.yml"), /key: oneway\n\s*type: integer/);
});

test("761 a zigzagging trail still gets its name", () => {
  const label = layer("trail-mtb-label").layout;
  assert.equal(label["symbol-spacing"], 40);
  assert.equal(label["text-max-angle"], 110);
  assert.equal(layer("trail-hiking-label").layout["text-max-angle"], 90);
});

test("761 no purple is pinned over the trail colours, and arrows wait for z13", () => {
  const { layers } = JSON.parse(read("../../poc/web/style-overrides.json")).maps.turisticka;
  assert.equal(layers["trail-mtb"], undefined);
  for (const id of ["trail-mtb-arrow", "trail-bicycle-arrow"]) assert.equal(layers[id].minzoom, 13);
});
