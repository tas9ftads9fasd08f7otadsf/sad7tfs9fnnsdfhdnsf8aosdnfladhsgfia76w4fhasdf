import { test } from "node:test";
import assert from "node:assert/strict";
import { THEMES } from "../../poc/web/themes.js";

const luma = (hex) => {
  const n = parseInt(hex.slice(1, 7), 16);
  return ((n >> 16) * 299 + ((n >> 8) & 255) * 587 + (n & 255) * 114) / 1000;
};

// 609 TestFlight ADaO: a lighter-than-land wash and band made an army area glow at night
test("at night an army area's wash darkens the land, as by day", () => {
  const { tmava, svetla } = THEMES;
  assert.ok(luma(svetla.military) < luma(svetla.background), "by day the wash is darker");
  assert.ok(luma(tmava.military) < luma(tmava.background), `night wash ${tmava.military}`);
  assert.ok(luma(tmava.military) < luma(tmava.forest), "the wash darkens the forest too");
});

// 609 TestFlight ADaO the band stays a visible edge, dim as the rest of the night map
test("at night an army area's band is a dim edge, not a light grey stripe", () => {
  const dark = THEMES.tmava;
  assert.ok(luma(dark.militaryBorder) > luma(dark.forest), "visible over the forest");
  assert.ok(luma(dark.militaryBorder) <= 80, `dim: ${dark.militaryBorder}`);
});
