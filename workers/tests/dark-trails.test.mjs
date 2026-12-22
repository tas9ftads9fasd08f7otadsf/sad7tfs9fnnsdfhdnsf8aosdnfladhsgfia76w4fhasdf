import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { buildStyle, normalizeOverrides, THEMES } from "../../poc/web/themes.js";

const luma = (hex) => {
  const n = parseInt(hex.slice(1, 7), 16);
  return ((n >> 16) * 299 + ((n >> 8) & 255) * 587 + (n & 255) * 114) / 1000;
};
const marks = ["trailRed", "trailBlue", "trailGreen", "trailYellow", "trailBlack", "trailWhite",
  "trailOrange", "trailBrown", "trailPurple", "trailGray", "trailHiking", "trailCycling",
  "trailMtb", "trailSki", "trailHorse"];

// 610 TestFlight AIA2: the night trails glared over the dark map
test("at night every marked trail shows over the land without glaring", () => {
  const dark = THEMES.tmava;
  for (const key of marks) {
    assert.ok(luma(dark[key]) > luma(dark.forest) + 50, `${key} ${dark[key]} sinks into the land`);
    assert.ok(luma(dark[key]) <= 200, `${key} ${dark[key]} glares`);
  }
});

// 610 TestFlight AIA2 the cycling and MTB overrides keep the night palette's colours
test("the night bicycle and MTB trails take the toned-down palette", () => {
  const style = buildStyle({
    theme: "tmava",
    mapType: "turisticka",
    tilesUrl: "https://x/tiles.pmtiles",
    trailsUrl: "https://x/trails.pmtiles",
    spriteUrl: "https://x/sprite",
    glyphsUrl: "https://x/fonts/{fontstack}/{range}.pbf",
    overrides: normalizeOverrides(JSON.parse(readFileSync(
      new URL("../../poc/web/style-overrides.json", import.meta.url)))).overrides
  });
  const colour = (id) => style.layers.find((l) => l.id === id)?.paint["line-color"];
  assert.equal(colour("trail-bicycle"), THEMES.tmava.trailCycling);
  // 761 a route's own colour, the palette's toned one without it
  assert.ok(JSON.stringify(colour("trail-mtb")).includes(THEMES.tmava.trailMtb));
});
