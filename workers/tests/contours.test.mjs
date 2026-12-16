import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import {
  buildStyle, normalizeOverrides, CONTOUR_MIN_Z, CONTOUR_LABEL_MIN_Z, CONTOUR_LABEL_PLAIN_Z
} from "../../poc/web/themes.js";
import { valueAtZoom } from "../../poc/web/layer-style.js";
import { styleSpec, NEEDS_SPEC } from "./spec.mjs";

const spec = styleSpec();
const style = buildStyle({
  theme: "svetla",
  mapType: "turisticka",
  tilesUrl: "https://x/tiles.pmtiles",
  spriteUrl: "https://x/sprite",
  glyphsUrl: "https://x/fonts/{fontstack}/{range}.pbf",
  contoursUrl: "https://x/contours.pmtiles"
});
const byId = (id) => style.layers.find((l) => l.id === id);
const drawn = (id, properties) => spec.expression.createExpression(byId(id).filter).value
  .evaluate({ zoom: 15 }, { type: "LineString", properties });

// 570 Mapy draws a line every 10 m and a stronger one every 50 m; ours drew every 5 m
test("contours are drawn every 10 m, every 50 m as index lines, never at 5 m", { skip: !spec && NEEDS_SPEC }, () => {
  assert.equal(drawn("contour-minor", { ele: 520, level: "minor" }), true);
  assert.equal(drawn("contour-minor", { ele: 525, level: "minor" }), false, "5 m");
  assert.equal(drawn("contour-minor", { ele: 525, level: "mid" }), false, "25 m");
  assert.equal(drawn("contour-minor", { ele: 550, level: "major" }), false, "an index line");
  assert.equal(drawn("contour-major", { ele: 550, level: "major" }), true);
  assert.equal(drawn("contour-major", { ele: 550, level: "mid" }), true, "a 10 m archive calls 550 mid");
  assert.equal(drawn("contour-major", { ele: 520, level: "minor" }), false);
  assert.equal(style.layers.some((l) => l.id === "contour-mid"), false);
  assert.equal(byId("contour-minor").minzoom, CONTOUR_MIN_Z);
  assert.equal(CONTOUR_MIN_Z, 12, "Mapy's z13");
});

// 570 Mapy names the index lines only, its heights' top uphill; ours named every 25 m, upright
test("heights name the index lines, their top uphill on turned lines", { skip: !spec && NEEDS_SPEC }, () => {
  for (const id of ["contour-label", "contour-label-upright"]) {
    assert.equal(drawn(id, { ele: 525, level: "mid" }), false, `${id} 25 m`);
    assert.equal(byId(id).minzoom, CONTOUR_LABEL_MIN_Z);
  }
  assert.equal(drawn("contour-label", { ele: 550, uphill: 1 }), true);
  assert.equal(drawn("contour-label", { ele: 550 }), false, "an old tile's line runs the other way");
  assert.equal(drawn("contour-label-upright", { ele: 550 }), true);
  assert.equal(byId("contour-label").layout["text-keep-upright"], false, "top uphill, as the line runs");
  assert.equal(byId("contour-label-upright").layout["text-keep-upright"], true);
});

// 570 the owner: heights without a white border; 708 the lines as faint as Mapy's
test("heights have no white rim and the lines are as faint as Mapy's", () => {
  const overrides = JSON.parse(readFileSync(new URL("../../poc/web/style-overrides.json", import.meta.url)));
  const tuned = buildStyle({
    theme: "svetla", mapType: "turisticka", tilesUrl: "https://x/t.pmtiles", spriteUrl: "https://x/s",
    glyphsUrl: "https://x/{fontstack}/{range}.pbf", contoursUrl: "https://x/c.pmtiles",
    overrides: normalizeOverrides(overrides).overrides
  });
  const layer = (id) => tuned.layers.find((l) => l.id === id);
  for (const id of ["contour-label", "contour-label-upright"]) {
    assert.equal(layer(id).paint["text-halo-width"], undefined, id);
    // 607 bold far out; plain from Mapy's z15, where its heights are a regular weight
    assert.deepEqual(layer(id).layout["text-font"],
      ["step", ["zoom"], ["literal", ["Noto Sans Bold"]], CONTOUR_LABEL_PLAIN_Z, ["literal", ["Noto Sans Regular"]]], id);
  }
  const at16 = (id, prop) => valueAtZoom(layer(id).paint[prop], 16);
  // 708 ours sat 17 % and 27 % below the land at z16, Mapy's 10 % and 17 %
  assert.ok(at16("contour-minor", "line-opacity") <= 0.22, "a 10 m line");
  assert.ok(at16("contour-major", "line-opacity") <= 0.35, "a 50 m line");
  assert.ok(at16("contour-major", "line-width") <= 1.1, "Mapy's index line is thin");
  for (const z of [12, 13, 16]) {
    const ink = (id) => valueAtZoom(layer(id).paint["line-opacity"], z) * valueAtZoom(layer(id).paint["line-width"], z);
    assert.ok(ink("contour-major") > ink("contour-minor"), `z${z}: the 50 m line stays a little stronger`);
  }
  // 708 far out too: Mapy's z13 lines are about half as dark as ours were (#a2a48b on the forest)
  assert.equal(valueAtZoom(layer("contour-minor").paint["line-color"], 12), "#b1be96");
});

// 607 Mapy writes a height in #5e6656, plain from its z15, with half the ink of our bold
test("a height is Mapy's grey, bold far out and plain close up", () => {
  const label = byId("contour-label");
  assert.equal(label.paint["text-color"], "#5e6656");
  assert.equal(CONTOUR_LABEL_PLAIN_Z, 14, "Mapy's z15");
  assert.ok(CONTOUR_LABEL_PLAIN_Z > CONTOUR_LABEL_MIN_Z, "bold where heights first appear");
});
