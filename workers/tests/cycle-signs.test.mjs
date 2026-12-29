import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import {
  CYCLE_COLOURS, CYCLE_GLYPH, CYCLE_MAGENTA, CYCLE_SIGN_IMAGE, MARK_FACES,
  cycleSignImages, markImages, renderCycleSign
} from "../../poc/web/marks.js";
import { THEMES, buildStyle } from "../../poc/web/themes.js";

const style = buildStyle({
  theme: Object.keys(THEMES)[0],
  tilesUrl: "pmtiles://x/t.pmtiles",
  spriteUrl: "https://x/sprite",
  glyphsUrl: "https://x/{fontstack}/{range}.pbf",
  trailsUrl: "pmtiles://x/trails.pmtiles",
  icons: markImages().map((m) => m.name)
});
const layer = (id) => style.layers.find((l) => l.id === id);
const overrides = readFileSync(new URL("../../poc/web/style-overrides.json", import.meta.url), "utf8");

// reads the expression the way MapLibre does for the few operators it uses
const run = (e, p) => {
  if (!Array.isArray(e)) return e;
  const [op, ...args] = e;
  if (op === "get") return p[args[0]];
  if (op === "==") return run(args[0], p) === run(args[1], p);
  if (op === "concat") return args.map((a) => run(a, p)).join("");
  return run(args[0], p) ? run(args[1], p) : run(args[2], p);
};

const pixel = (img, x, y) => [...img.data.slice((y * img.width + x) * 4, (y * img.width + x) * 4 + 4)];

test("748 every mark a cycle route can carry names a baked image", () => {
  const baked = new Set(cycleSignImages().map((i) => i.name));
  for (const [bg, fg] of MARK_FACES) {
    for (const mark of ["bar", "dot", "bicycle"]) {
      assert.ok(baked.has(run(CYCLE_SIGN_IMAGE, { mark, mark_bg: bg, mark_fg: fg })), `${bg}-${fg}-${mark}`);
    }
  }
  assert.equal(run(CYCLE_SIGN_IMAGE, { mark: "bicycle", mark_bg: "yellow", mark_fg: "black" }), CYCLE_GLYPH);
  assert.equal(run(CYCLE_SIGN_IMAGE, { mark: "bar", mark_bg: "blue", mark_fg: "white" }), "mark-cycle-blue");
});

test("748 the sign is the route's colour with a light edge and a white disc, the bicycle magenta", () => {
  const img = renderCycleSign("#0a2ec4", 2);
  assert.equal(img.height, 32);
  assert.deepEqual(pixel(img, 2, 2), [240, 239, 228, 255]);
  assert.deepEqual(pixel(img, 6, 6), [10, 46, 196, 255]);
  // left of the centre, outside the "C"
  assert.deepEqual(pixel(img, 8, 16), [255, 255, 255, 255]);
  const magenta = [1, 3, 5].map((i) => parseInt(CYCLE_MAGENTA.slice(i, i + 2), 16));
  const solid = [];
  for (let x = 36; x < img.width; x += 1) {
    for (let y = 0; y < img.height; y += 1) if (pixel(img, x, y)[3] === 255) solid.push(pixel(img, x, y));
  }
  assert.ok(solid.length > 20);
  for (const c of solid) assert.deepEqual(c.slice(0, 3), magenta);
});

test("748 without a colour the image is the bicycle alone", () => {
  const alone = renderCycleSign(null, 1);
  assert.ok(alone.width < renderCycleSign("#000000", 1).width);
  assert.equal(pixel(alone, 0, 0)[3], 0);
  assert.equal(cycleSignImages().length, CYCLE_COLOURS.length + 1);
});

test("748 cycle routes are signed from Mapy's z14, upright; hiking is not", () => {
  for (const id of ["trail-bicycle-mark"]) {
    assert.deepEqual(layer(id).layout["icon-image"], CYCLE_SIGN_IMAGE);
    assert.equal(layer(id).layout["icon-rotation-alignment"], "viewport");
    assert.match(overrides, new RegExp(`"${id}": \\{\\s*"minzoom": 13\\b`));
  }
  assert.notDeepEqual(layer("trail-hiking-mark").layout["icon-image"], CYCLE_SIGN_IMAGE);
  assert.match(overrides, /"trail-hiking-mark": \{\s*"minzoom": 16\b/);
});

// 840 bug: short route pieces in towns each drew a sign over its neighbours
test("cycle signs keep off each other, hiking marks still stack", () => {
  assert.deepEqual(layer("trail-bicycle-mark").layout["icon-allow-overlap"], ["step", ["zoom"], false, 14, true]);
  assert.equal(layer("trail-hiking-mark").layout["icon-allow-overlap"], true);
});

// 840 bug: numbers placed first took the signs' places in open country
test("a cycle sign is placed before every route name and number", () => {
  const ids = style.layers.map((l) => l.id);
  const sign = ids.indexOf("trail-bicycle-mark");
  for (const id of ids.filter((i) => /^trail-.*-(label|ref)$/.test(i))) assert.ok(ids.indexOf(id) < sign, id);
  assert.equal(ids.filter((i) => i === "trail-bicycle-mark").length, 1);
});
