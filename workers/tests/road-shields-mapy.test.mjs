import { test } from "node:test";
import assert from "node:assert/strict";
import { buildStyle, THEMES, SHIELD_PADDING } from "../../poc/web/themes.js";
import { routeShieldDef, renderRouteShield } from "../../poc/web/route-shields.js";

const MAPY_BLUE = "#4a7fc1";

// 597 Mapy numbers first- and second-class roads alike: a small blue box, white number
test("Slovak first- and second-class roads get Mapy's blue shield with a white number", () => {
  for (const network of ["sk:primary", "sk:regional"]) {
    const def = routeShieldDef(network);
    assert.equal(def.fill, MAPY_BLUE, network);
    assert.equal(def.text, "#ffffff", network);
    assert.equal(def.stroke, "#ffffff", network);
    assert.ok(def.rim, `${network} has a rim, or the white ring melts into light land`);
  }
  for (const key of ["shieldPrimary", "shieldSecondary"]) assert.equal(THEMES.svetla[key], MAPY_BLUE, key);
  assert.equal(THEMES.svetla.shieldTextDark, "#ffffff", "the classic second-class number is white too");
});

// 597 our box was 36 × 23 px around "503", Mapy's 25 × 16 px
test("the shield sits tight around the number", () => {
  const [top, right, bottom, left] = SHIELD_PADDING;
  assert.ok(top <= 1 && bottom <= 1 && left <= 3 && right <= 3, `${SHIELD_PADDING}`);
  const style = buildStyle({
    theme: "svetla", mapType: "turisticka", tilesUrl: "https://x/t.pmtiles",
    spriteUrl: "https://x/sprite", glyphsUrl: "https://x/f/{fontstack}/{range}.pbf"
  });
  // 740 an exit's pill is no road shield and has its own padding
  const shields = style.layers.filter((l) => l.id.startsWith("road-shield-") && l.id !== "road-shield-exit"
    && l.layout["icon-image"]);
  assert.ok(shields.length > 0);
  for (const l of shields) assert.deepEqual(l.layout["icon-text-fit-padding"], SHIELD_PADDING, l.id);
});

// 597 the rim is the outermost half pixel, the white ring next, the blue field inside
test("a rimmed shield draws the rim, then the white ring, then the field", () => {
  const def = routeShieldDef("sk:regional");
  const img = renderRouteShield(def, 2);
  const px = (x, y) => Array.from(img.data.slice((y * img.width + x) * 4, (y * img.width + x) * 4 + 4));
  const y = Math.floor(img.height / 2);
  const hex = (p) => "#" + p.slice(0, 3).map((v) => v.toString(16).padStart(2, "0")).join("");
  // the outline runs half a line inside the 1 px transparent pad, both at pixelRatio 2
  const edge = 3;
  assert.equal(hex(px(edge, y)), def.rim);
  assert.equal(hex(px(edge + 2, y)), "#ffffff");
  assert.equal(hex(px(Math.floor(img.width / 2), y)), def.fill);
  const [x0, y0] = img.content;
  assert.ok(x0 >= edge + 2 && y0 >= edge + 2, "the number keeps off the rings");
});

// 605 bug: near Dunajská Lužná the E 575 shield took R7's place; Mapy shows both
test("national shields are placed before the E-road ones", () => {
  const style = buildStyle({
    theme: "svetla", mapType: "turisticka", tilesUrl: "https://x/t.pmtiles",
    spriteUrl: "https://x/sprite", glyphsUrl: "https://x/f/{fontstack}/{range}.pbf"
  });
  const at = (id) => style.layers.findIndex((l) => l.id === id);
  // MapLibre places the later layer first
  for (const id of ["motorway", "primary", "secondary"]) {
    assert.ok(at("road-shield-euro") < at(`road-shield-${id}`), id);
  }
});

// 605 an E-road shield sat on top of the national one and took its place; now they alternate
test("E-road numbers are spaced wider than national ones and sit on the road itself", async () => {
  const { SHIELD_SPACING, EURO_SHIELD_SPACING } = await import("../../poc/web/themes.js");
  const style = buildStyle({
    theme: "svetla", mapType: "turisticka", tilesUrl: "https://x/t.pmtiles",
    spriteUrl: "https://x/sprite", glyphsUrl: "https://x/f/{fontstack}/{range}.pbf"
  });
  const euro = style.layers.find((l) => l.id === "road-shield-euro");
  assert.equal(euro.layout["text-offset"], undefined);
  EURO_SHIELD_SPACING.forEach(([z, s], i) => assert.ok(s > SHIELD_SPACING[i][1] * 1.5, `z${z}`));
});
