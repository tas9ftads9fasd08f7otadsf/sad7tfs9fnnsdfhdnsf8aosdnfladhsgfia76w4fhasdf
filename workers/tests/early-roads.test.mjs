import { test } from "node:test";
import assert from "node:assert/strict";
import { THEMES, EARLY_ROADS, PARK_BAND_MIN_Z, buildStyle, valueAtZoom } from "../../poc/web/themes.js";
import { packageOf } from "../../poc/web/packages.js";
import { styleSpec, NEEDS_SPEC } from "./spec.mjs";

const spec = styleSpec();
const urls = { tilesUrl: "https://x/tiles.pmtiles", spriteUrl: "https://x/sprite",
  glyphsUrl: "https://x/fonts/{fontstack}/{range}.pbf" };
const styleOf = (theme) => buildStyle({ theme, mapType: "turisticka", ...urls,
  transportUrl: "pmtiles://https://x/transport.pmtiles" });

// 825 TestFlight AAix: at z10.8 no third-class road and only motorways' numbers were drawn
test("third-class roads come from the transport package until the base tiles hold them", () => {
  for (const theme of Object.keys(THEMES)) {
    const style = styleOf(theme);
    const at = (id) => style.layers.findIndex((l) => l.id === id);
    const early = style.layers[at("road-tertiary-early")];
    const later = style.layers[at("road-tertiary")];
    for (const layer of [early, style.layers[at("road-tertiary-early-casing")]]) {
      assert.equal(layer.source, "transport");
      assert.equal(packageOf(layer), "roads");
      assert.deepEqual([layer.minzoom, layer.maxzoom], [10, 11]);
    }
    assert.equal(early.paint["line-color"], later.paint["line-color"], theme);
    assert.equal(valueAtZoom(early.paint["line-width"], 11), 2.4, "no jump where the base takes over");
    assert.ok(at("road-tertiary-early-casing") < at("road-tertiary-early"));
    assert.ok(at("road-tertiary-early") < at("road-secondary-casing"), "under the larger roads");
  }
});

test("first and second-class roads are numbered before z11, third-class ones never", { skip: !spec && NEEDS_SPEC }, () => {
  const style = styleOf("svetla");
  for (const [id, own] of [["primary", "primary"], ["secondary", "secondary"]]) {
    const early = style.layers.find((l) => l.id === `road-shield-${id}-early`);
    assert.equal(early.source, "transport");
    assert.equal(early.maxzoom, EARLY_ROADS.maxzoom);
    const { filter } = spec.featureFilter(early.filter);
    const numbered = (properties) => filter({ zoom: 10 }, { type: 2, properties });
    assert.equal(numbered({ class: own, ref: "502" }), true);
    assert.equal(numbered({ class: own }), false, "a road without a number");
    assert.equal(numbered({ class: "tertiary", ref: "1083" }), false);
    assert.equal(numbered({ class: "motorway", ref: "D2" }), false, "the base tiles number it");
  }
});

test("a park has a thin pale line until its bands start", () => {
  const line = styleOf("svetla").layers.find((l) => l.id === "park-early");
  assert.equal(line["source-layer"], "park_border");
  // the tiles hold no border below
  assert.equal(line.minzoom, 11);
  assert.equal(line.maxzoom, PARK_BAND_MIN_Z);
  assert.ok(valueAtZoom(line.paint["line-width"], 11.9) <= 2);
});

test("a style without the transport package has no early roads or numbers", () => {
  const style = buildStyle({ theme: "svetla", ...urls });
  assert.deepEqual(style.layers.filter((l) => /-early/.test(l.id)).map((l) => l.id), ["park-early"]);
});
