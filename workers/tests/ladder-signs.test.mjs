import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync, mkdtempSync, writeFileSync, rmSync } from "node:fs";
import { execFileSync } from "node:child_process";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { buildStyle, normalizeOverrides, LADDER_SIGN_MIN_Z, LADDER_SIGN_PADDING } from "../../poc/web/themes.js";
import { LADDER_SIGN, pathSignImages, renderMark, markImages, MARK_PREFIX } from "../../poc/web/marks.js";
import { encodePng } from "../lib/png.mjs";
import { styleSpec, NEEDS_SPEC } from "./spec.mjs";

const spec = styleSpec();
const ROOT = new URL("../..", import.meta.url).pathname;
const style = (icons) => buildStyle({
  theme: "svetla",
  mapType: "turisticka",
  tilesUrl: "https://x/tiles.pmtiles",
  spriteUrl: "https://x/sprite",
  glyphsUrl: "https://x/fonts/{fontstack}/{range}.pbf",
  pathsUrl: "https://x/paths.pmtiles",
  icons,
  overrides: normalizeOverrides(JSON.parse(readFileSync(
    new URL("../../poc/web/style-overrides.json", import.meta.url)))).overrides
});
const sign = (s) => s.layers.find((l) => l.id === "path-ladder-sign");

// 718 Rozsutec's ladders were plain path on our map; Mapy marks each with a sign
test("718 a path section with a ladder gets Mapy's ladder sign from our z15", { skip: !spec && NEEDS_SPEC }, () => {
  const l = sign(style());
  assert.equal(l.source, "paths");
  assert.equal(l["source-layer"], "paths");
  assert.equal(l.minzoom, LADDER_SIGN_MIN_Z);
  assert.equal(LADDER_SIGN_MIN_Z, 15);
  assert.equal(l.layout["icon-image"], LADDER_SIGN.name);
  assert.equal(l.layout["symbol-placement"], "line-center", "one sign per section, as on Mapy");
  assert.equal(l.layout["icon-rotation-alignment"], "viewport", "Mapy's sign stays upright");
  // two ladders 25 m apart at Mapy z17 (~30 px) get one sign, signs ~55 px apart keep theirs
  assert.equal(l.layout["icon-padding"], LADDER_SIGN_PADDING);
  const box = LADDER_SIGN.side + 2 * LADDER_SIGN_PADDING;
  assert.ok(box > 30 && box < 55, `${box} px`);
  const drawn = (props) => spec.expression.createExpression(l.filter).value
    .evaluate({ zoom: 16 }, { type: "LineString", properties: props });
  assert.equal(drawn({ class: "steps", ladder: "yes" }), true);
  assert.equal(drawn({ class: "path", ladder: "yes" }), true);
  assert.equal(drawn({ class: "ladder" }), true);
  assert.equal(drawn({ class: "path", safety_rope: "yes" }), true, "chains below Rozsutec's top, as Mapy");
  assert.equal(drawn({ class: "path", ladder: "no" }), false);
  assert.equal(drawn({ class: "path", safety_rope: "no" }), false);
  assert.equal(drawn({ class: "path", sac_scale: "demanding_mountain_hiking" }), false);
  assert.equal(drawn({}), false);
});

test("718 without the sign in the icon set the layer stays out", () => {
  assert.equal(sign(style(["mark-white-red-bar"])), undefined);
  assert.ok(sign(style([LADDER_SIGN.name])));
});

test("718 the sign is Mapy's: a white ladder on #585858, 11 px, both drawn", () => {
  assert.equal(LADDER_SIGN.bg, "#585858");
  assert.ok(LADDER_SIGN.name.startsWith(MARK_PREFIX), "marks.mjs redraws it, so it is never doubled");
  assert.ok(!markImages().some((m) => m.name === LADDER_SIGN.name));
  for (const r of [1, 2]) {
    const img = renderMark(LADDER_SIGN.shape, LADDER_SIGN.bg, LADDER_SIGN.fg, r, LADDER_SIGN);
    assert.equal(img.width, 11 * r + 2 * Math.max(1, r));
    let white = 0;
    let grey = 0;
    for (let i = 0; i < img.data.length; i += 4) {
      if (img.data[i + 3] < 255) continue;
      if (img.data[i] > 240) white += 1;
      else if (Math.abs(img.data[i] - 0x58) < 4) grey += 1;
    }
    assert.ok(white > 0.2 * (white + grey) && grey > 0.3 * (white + grey), `@${r}x ${white} white, ${grey} grey`);
  }
});

test("718 marks.mjs bakes the ladder sign into the sprite, coloured", () => {
  const dir = mkdtempSync(join(tmpdir(), "ladder-"));
  try {
    const base = join(dir, "s");
    const data = Buffer.alloc(4 * 4 * 4);
    writeFileSync(`${base}.png`, encodePng({ width: 4, height: 4, data }));
    writeFileSync(`${base}.json`, JSON.stringify({ a: { x: 0, y: 0, width: 4, height: 4, pixelRatio: 1 } }));
    execFileSync("node", ["workers/assets/marks.mjs", `--sprite=${base}`], { cwd: ROOT, stdio: "pipe" });
    const index = JSON.parse(readFileSync(`${base}.json`, "utf8"));
    for (const { name } of pathSignImages()) {
      assert.ok(index[name], `${name} missing`);
      assert.ok(!index[name].sdf);
    }
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
});

test("718 the paths tiles keep OSM's ladder and chains tags", () => {
  const yml = readFileSync(new URL("../../workers/transport/paths.yml", import.meta.url), "utf8");
  for (const key of ["ladder", "safety_rope"]) {
    assert.match(yml, new RegExp(`- key: ${key}\\n`));
    assert.match(yml, new RegExp(`${key}: "yes"\\n\\s+output:[\\s\\S]*?${key}: "yes"`));
  }
});
