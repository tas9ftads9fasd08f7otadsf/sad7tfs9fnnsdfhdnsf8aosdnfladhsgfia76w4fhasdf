import { test } from "node:test";
import assert from "node:assert/strict";
import { SCREE_PATTERN, BARE_ROCK_PATTERN } from "../../poc/web/themes.js";
import { PATTERNS, renderPattern, SCATTER_REPEAT } from "../../poc/web/patterns.js";

/** Ink in square cells of `cell` px over a field of the tile repeated, as seen from afar. */
function cells(id, size, cell, field = 240) {
  const im = renderPattern({ id, color: "#000000", size }, 1);
  const ink = [];
  for (let gy = 0; gy < field / cell; gy++) {
    for (let gx = 0; gx < field / cell; gx++) {
      let s = 0;
      for (let y = gy * cell; y < (gy + 1) * cell; y++) {
        for (let x = gx * cell; x < (gx + 1) * cell; x++) {
          s += im.data[((y % im.height) * im.width + (x % im.width)) * 4 + 3] / 255;
        }
      }
      ink.push(s / (cell * cell));
    }
  }
  const mean = ink.reduce((a, b) => a + b, 0) / ink.length;
  return Math.sqrt(ink.reduce((a, b) => a + (b - mean) ** 2, 0) / ink.length) / mean;
}

// 727 on a big scree or rock face the 26 and 40 px tiles showed as a grid and as diagonal waves
test("727 scree's and bare rock's tiles repeat too far apart to show", () => {
  assert.equal(SCATTER_REPEAT, 3);
  assert.equal(SCREE_PATTERN.size, 78);
  assert.equal(BARE_ROCK_PATTERN.size, 120);
  for (const p of [SCREE_PATTERN, BARE_ROCK_PATTERN]) assert.ok(p.size >= 75, `${p.id} repeats every ${p.size} px`);
});

test("727 their ink is even across the tile, with no dark or bare patches", () => {
  for (const { id, size } of [SCREE_PATTERN, BARE_ROCK_PATTERN]) {
    assert.ok(cells(id, size, 30) < 0.12, `${id} at 30 px`);
    assert.ok(cells(id, size, 40) < 0.08, `${id} at 40 px`);
  }
});

/** The renderer before 727: every shape and tile copy tried at each sample. */
function reference(spec, r) {
  const def = PATTERNS.find((p) => p.id === spec.id);
  const size = Math.max(4, Math.round(spec.size * r));
  const half = (spec.weight * r) / 2 / size;
  const out = new Uint8Array(size * size);
  const dist = (px, py, s, ox, oy) => {
    const [ax, ay, bx, by] = [s.ax + ox, s.ay + oy, s.bx + ox, s.by + oy];
    const [dx, dy] = [bx - ax, by - ay];
    const l2 = dx * dx + dy * dy;
    const t = l2 ? Math.max(0, Math.min(1, ((px - ax) * dx + (py - ay) * dy) / l2)) : 0;
    return Math.hypot(px - ax - t * dx, py - ay - t * dy);
  };
  for (let y = 0; y < size; y++) {
    for (let x = 0; x < size; x++) {
      let hits = 0;
      for (let sy = 0; sy < 3; sy++) {
        for (let sx = 0; sx < 3; sx++) {
          const [px, py] = [(x + (sx + 0.5) / 3) / size, (y + (sy + 0.5) / 3) / size];
          let inside = false;
          for (let oy = -1; oy <= 1; oy++) {
            for (let ox = -1; ox <= 1; ox++) {
              for (const s of def.shapes) {
                if (s.t === "s" || s.t === "c") inside ||= dist(px, py, s, ox, oy) <= (s.t === "c" ? s.r : half);
                else {
                  const d = Math.hypot(px - s.cx - ox, py - s.cy - oy);
                  inside ||= s.t === "d" ? d <= s.r : Math.abs(d - s.r) <= half;
                }
              }
            }
          }
          if (inside) hits++;
        }
      }
      out[y * size + x] = Math.round((hits / 9) * 255);
    }
  }
  return out;
}

test("727 the faster renderer draws every pattern as testing each shape everywhere would", () => {
  for (const p of PATTERNS) {
    // the scattered ones hold hundreds of shapes, so a small tile keeps the reference quick
    const many = p.shapes.length > 50;
    const spec = { id: p.id, size: many ? 12 : 14, weight: 1.1 };
    for (const r of many ? [1] : [1, 2]) {
      const got = renderPattern({ ...spec, color: "#000000" }, r).data.filter((_, i) => i % 4 === 3);
      assert.deepEqual(Array.from(got), Array.from(reference(spec, r)), `${p.id} @${r}x`);
    }
  }
});
