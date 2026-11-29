import { test } from "node:test";
import assert from "node:assert/strict";
import {
  buildStyle, TRAIL_TYPES, TRAIL_LABEL_OFFSET, TRAIL_REF_WITH_NAME
} from "../../poc/web/themes.js";
import { styleSpec, NEEDS_SPEC } from "./spec.mjs";

const spec = styleSpec();
const build = (mapType) => buildStyle({
  theme: "svetla", mapType, tilesUrl: "https://x/t.pmtiles", spriteUrl: "https://x/sprite",
  glyphsUrl: "https://x/f/{fontstack}/{range}.pbf", trailsUrl: "https://x/trails.pmtiles"
});
const style = build("turisticka");
const byId = (id) => style.layers.find((l) => l.id === id);

// 608 bug: "Cesta hrdinov SNP" lost its place to the cycle name beside it and to "0701"
test("a trail's name sits on its kind's side, hiking opposite cycling", () => {
  for (const { id, side } of TRAIL_TYPES) {
    assert.deepEqual(byId(`trail-${id}-label`).layout["text-offset"], [0, TRAIL_LABEL_OFFSET * side], id);
  }
  const hiking = byId("trail-hiking-label").layout["text-offset"][1];
  const cycling = byId("trail-bicycle-label").layout["text-offset"][1];
  assert.ok(hiking * cycling < 0, "opposite sides");
});

test("the hiking map writes no hiking route numbers, as Mapy doesn't", () => {
  assert.equal(byId("trail-hiking-ref").layout.visibility, "none");
  assert.notEqual(byId("trail-bicycle-ref").layout.visibility, "none", "cycle numbers stay");
});

// 608 Mapy writes "047 Štefánikova cyklomagistrála"; a hiking route keeps its name alone
test("a cycle route's name carries its number", { skip: !spec && NEEDS_SPEC }, () => {
  assert.ok(TRAIL_REF_WITH_NAME.includes("bicycle"));
  const text = (id, props) => spec.expression.createExpression(byId(id).layout["text-field"]).value
    .evaluate({ zoom: 15 }, { type: "LineString", properties: props });
  assert.equal(text("trail-bicycle-label", { ref: "047", name: "Štefánikova cyklomagistrála" }),
    "047 Štefánikova cyklomagistrála");
  assert.equal(text("trail-bicycle-label", { name: "Cyklopoludník" }), "Cyklopoludník");
  assert.equal(text("trail-hiking-label", { ref: "0701", name: "Cesta hrdinov SNP" }), "Cesta hrdinov SNP");
});
