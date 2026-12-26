import { test } from "node:test";
import assert from "node:assert/strict";
import { buildStyle } from "../../poc/web/themes.js";
import { MAP_TYPES, OVERVIEW_DETAIL_Z, TRAILS_FROM_Z } from "../../poc/web/map-types.js";
import { valueAtZoom } from "../../poc/web/layer-style.js";
import { styleSpec, NEEDS_SPEC } from "./spec.mjs";

const spec = styleSpec();
const styleOf = (mapType) => buildStyle({
  theme: "svetla",
  mapType,
  tilesUrl: "https://x/tiles.pmtiles",
  spriteUrl: "https://x/sprite",
  glyphsUrl: "https://x/fonts/{fontstack}/{range}.pbf",
  trailsUrl: "https://x/trails.pmtiles",
  boundariesUrl: "https://x/boundaries.pmtiles"
});
const style = styleOf("turisticka");
const byId = (id, s = style) => s.layers.find((l) => l.id === id);
const shown = (id, zoom, properties) =>
  spec.featureFilter(byId(id).filter).filter({ zoom }, { type: 2, properties });

// 483 long-distance routes alone still covered the overview (TestFlight ABcm)
test("no trail shows below its zoom", () => {
  for (const layer of style.layers.filter((l) => l.id.startsWith("trail-"))) {
    assert.ok(layer.minzoom >= TRAILS_FROM_Z, layer.id);
  }
});

// 825 at z10.8 the map looked empty: no trail, four peaks (TestFlight AAix)
test("trails are drawn from z10.5, thin, the regional ones too, the local ones later", () => {
  assert.equal(TRAILS_FROM_Z, 10.5);
  const hiking = byId("trail-hiking");
  assert.equal(hiking.minzoom, TRAILS_FROM_Z);
  assert.ok(valueAtZoom(hiking.paint["line-width"], TRAILS_FROM_Z) <= 2.2, "thin");
  const opacity = (tier, zoom) => {
    const stops = hiking.paint["line-opacity"].slice(3);
    const at = stops.indexOf(zoom);
    assert.ok(at >= 0, `a stop at ${zoom}`);
    const cases = stops[at + 1];
    const held = cases.findIndex((part) => Array.isArray(part) && part[2] === tier);
    return cases[held + 1];
  };
  assert.ok(opacity("regional", TRAILS_FROM_Z) > 0.7);
  assert.equal(opacity("local", TRAILS_FROM_Z), 0);
});

// 827 at z10.8 the cycle routes covered the forest above Bratislava
test("cycle routes wait for the detail zoom, hiking ones do not", () => {
  const cycle = style.layers.filter((l) => /^trail-(bicycle|mtb)/.test(l.id));
  assert.ok(cycle.length >= 2);
  for (const layer of cycle) assert.ok(layer.minzoom >= OVERVIEW_DETAIL_Z, layer.id);
  assert.ok(byId("trail-hiking").minzoom < OVERVIEW_DETAIL_Z);
});

// 476 Mapy names only the main peaks from afar; 827 a gate at 10.5 opened at 11 only
test("minor peaks wait for zoom 10", { skip: !spec && NEEDS_SPEC }, () => {
  const peak = (rank, zoom) => spec.featureFilter(byId("mountain-peak").filter)
    .filter({ zoom: Math.floor(zoom) }, { type: 1, properties: { class: "peak", rank, name: "x" } });
  assert.equal(peak(1, 9), true);
  assert.equal(peak(4, 9.9), false);
  assert.equal(peak(4, 10.8), true);
});

// 827 MapLibre gives a filter the tile's whole zoom, so a gate at 10.5 opens at 11
test("no filter waits for a part of a zoom", () => {
  const parts = (e) => {
    if (!Array.isArray(e)) return [];
    const zoomed = (x) => Array.isArray(x) && x[0] === "zoom";
    const own = !e.some(zoomed) ? []
      : e[0] === "step" ? e.slice(3).filter((_, i) => i % 2 === 0)
        : e.filter((x) => typeof x === "number");
    return [...own.filter((x) => typeof x === "number" && !Number.isInteger(x)), ...e.flatMap(parts)];
  };
  assert.deepEqual(parts(["any", [">=", ["zoom"], 10.5]]), [10.5]);
  for (const { id } of MAP_TYPES) {
    for (const layer of styleOf(id).layers) assert.deepEqual(parts(layer.filter), [], `${id} ${layer.id}`);
  }
});

// 476 paths, tracks, district borders and topic icons aren't on the overview
test("the overview draws no paths, district borders or names, or topic icons", () => {
  for (const id of ["road-path", "road-track", "boundary-district", "trail-halo"]) {
    assert.ok(byId(id).minzoom >= OVERVIEW_DETAIL_Z, id);
  }
  for (const id of ["poi-historic", "poi-mining", "poi-road"]) assert.ok(byId(id).minzoom > OVERVIEW_DETAIL_Z, id);
  for (const id of ["boundary-name-region", "boundary-name-district"]) {
    assert.equal(byId(id).layout.visibility, "none", id);
  }
  assert.ok(byId("road-path", styleOf("zakladna")).minzoom !== undefined);
});

// 476 meadows and fields take the background colour; drawing them only costs time
test("a fill in the background's own colour is not drawn, its coloured variants are", async () => {
  const { readFileSync } = await import("node:fs");
  const { normalizeOverrides } = await import("../../poc/web/themes.js");
  const { overrides } = normalizeOverrides(
    JSON.parse(readFileSync(new URL("../../poc/web/style-overrides.json", import.meta.url))));
  const s = buildStyle({ theme: "svetla", mapType: "turisticka", tilesUrl: "https://x/t.pmtiles",
    spriteUrl: "https://x/s", glyphsUrl: "https://x/{fontstack}/{range}.pbf", overrides });
  const get = (id) => s.layers.find((l) => l.id === id);
  assert.equal(get("landcover-farmland").layout?.visibility, "none");
  assert.equal(get("landcover-grass").layout?.visibility, "none");
  assert.notEqual(get("landcover-grass__var1").layout?.visibility, "none");
  assert.notEqual(get("landcover-wood").layout?.visibility, "none");
});
