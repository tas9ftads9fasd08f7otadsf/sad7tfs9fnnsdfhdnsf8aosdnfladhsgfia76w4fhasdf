import { test } from "node:test";
import assert from "node:assert/strict";
import { buildStyle, INTERMITTENT_DASH } from "../../poc/web/themes.js";
import { styleSpec, NEEDS_SPEC } from "./spec.mjs";

const spec = styleSpec();
const style = buildStyle({
  theme: "svetla",
  mapType: "turisticka",
  tilesUrl: "https://x/tiles.pmtiles",
  spriteUrl: "https://x/sprite",
  glyphsUrl: "https://x/fonts/{fontstack}/{range}.pbf",
  waterUrl: "https://x/water.pmtiles"
});
const drawn = (id, properties) => spec.expression
  .createExpression(style.layers.find((l) => l.id === id).filter).value
  .evaluate({ zoom: 15 }, { type: "LineString", properties });

// 594 Mapy dashes a stream that runs part of the year; ours drew it solid though the water
// package marks it intermittent
test("an intermittent stream is dashed, a lasting one solid, in either package's spelling", { skip: !spec && NEEDS_SPEC }, () => {
  for (const intermittent of ["yes", 1]) {
    assert.equal(drawn("waterway-minor-intermittent", { class: "stream", intermittent }), true, `${intermittent}`);
    assert.equal(drawn("waterway-minor", { class: "stream", intermittent }), false, `${intermittent}`);
  }
  for (const props of [{ class: "stream" }, { class: "stream", intermittent: 0 }]) {
    assert.equal(drawn("waterway-minor", props), true);
    assert.equal(drawn("waterway-minor-intermittent", props), false);
  }
  const dashed = style.layers.find((l) => l.id === "waterway-minor-intermittent");
  assert.deepEqual(dashed.paint["line-dasharray"], INTERMITTENT_DASH);
  assert.equal(dashed.source, "water");
});
