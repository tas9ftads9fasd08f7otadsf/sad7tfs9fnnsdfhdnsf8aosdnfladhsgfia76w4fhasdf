import { test } from "node:test";
import assert from "node:assert/strict";
import { buildStyle, THEMES, STATE_BORDER_DASH } from "../../poc/web/themes.js";
import { valueAtZoom } from "../../poc/web/layer-style.js";

const style = buildStyle({
  theme: "svetla",
  mapType: "turisticka",
  tilesUrl: "https://x/tiles.pmtiles",
  spriteUrl: "https://x/sprite",
  glyphsUrl: "https://x/fonts/{fontstack}/{range}.pbf"
});
const byId = (id) => style.layers.find((l) => l.id === id);

// 596 at Čunovo Mapy draws the state border as an opaque light grey band with a dark
// dash-dot line; ours was a blurred translucent band and the purple of region borders
test("the state border is a light grey band with a dark dash-dot line, unlike region borders", () => {
  const band = byId("boundary-country").paint;
  const line = byId("boundary-country-line").paint;
  assert.equal(THEMES.svetla.boundaryBand, "#d1d4c3");
  assert.equal(THEMES.svetla.boundaryCountry, "#64655b");
  assert.equal(band["line-color"], THEMES.svetla.boundaryBand);
  assert.ok(band["line-opacity"] >= 0.85, "opaque, so it doesn't darken the land");
  assert.ok(valueAtZoom(band["line-width"], 13) >= 11, "Mapy's ~22 px at 2× at its z14");
  assert.equal(line["line-color"], THEMES.svetla.boundaryCountry);
  assert.notEqual(line["line-color"], byId("boundary-region").paint["line-color"]);
  assert.deepEqual(line["line-dasharray"], STATE_BORDER_DASH);
  assert.equal(STATE_BORDER_DASH.length, 4, "a dash and a dot");
});
