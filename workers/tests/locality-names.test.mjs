import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { buildStyle, THEMES, LOCALITY_NAME_MIN_Z } from "../../poc/web/themes.js";

const style = buildStyle({
  theme: "svetla",
  mapType: "turisticka",
  tilesUrl: "https://x/tiles.pmtiles",
  spriteUrl: "https://x/sprite",
  glyphsUrl: "https://x/fonts/{fontstack}/{range}.pbf",
  namesUrl: "https://x/names.pmtiles"
});

// 595 Mapy names Hubalová and Šingráben in the Malé Karpaty forest from its z15; ours had none
test("a locality is named in plain grey from Mapy's z15", () => {
  const layer = style.layers.find((l) => l.id === "names-locality");
  assert.equal(layer.source, "names");
  assert.equal(layer["source-layer"], "area", "the app's switch for named areas covers it");
  assert.deepEqual(layer.filter, ["==", ["coalesce", ["get", "class"], ""], "locality"]);
  assert.equal(layer.minzoom, LOCALITY_NAME_MIN_Z);
  assert.equal(LOCALITY_NAME_MIN_Z, 14, "Mapy's z15; its z14 names none");
  assert.match(layer.layout["text-font"][0], /Regular/);
  assert.equal(layer.paint["text-color"], THEMES.svetla.localityText);
  assert.equal(THEMES.svetla.localityText, "#585858");
});

// 595 the names package carries them in its area layer from z13, so the style's z14 has tiles
test("the names package keeps localities in its area layer", () => {
  const yml = readFileSync(new URL("../names/names.yml", import.meta.url), "utf8");
  assert.match(yml, /&locality_tags\n\s+place: \[locality\]/);
  const area = yml.slice(yml.indexOf("  - id: area\n"), yml.indexOf("\nexamples:"));
  assert.match(area, /\*locality_tags/);
  assert.match(readFileSync(new URL("../names/filter.txt", import.meta.url), "utf8"), /^nwr\/place$/m);
});
