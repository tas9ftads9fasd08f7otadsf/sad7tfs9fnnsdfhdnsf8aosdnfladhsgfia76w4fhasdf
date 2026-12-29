import assert from "node:assert/strict";
import { test } from "node:test";
import { THEMES, buildStyle } from "../../poc/web/themes.js";

const style = buildStyle({
  theme: Object.keys(THEMES)[0],
  tilesUrl: "pmtiles://x/t.pmtiles",
  spriteUrl: "https://x/sprite",
  glyphsUrl: "https://x/{fontstack}/{range}.pbf",
  icons: ["attraction_11", "castle_11"]
});
const layout = (id) => style.layers.find((l) => l.id === id).layout;

// 841 bug: culverts and viewpoints in the woods were named where Mapy names nothing
test("photo spots keep their icon and carry no name", () => {
  for (const id of ["poi-major", "poi-all"]) {
    const [op, when, then, otherwise] = layout(id)["text-field"];
    assert.equal(op, "case");
    assert.deepEqual(when, ["==", ["coalesce", ["get", "class"], ""], "attraction"]);
    assert.equal(then, "");
    assert.equal(otherwise[0], "coalesce");
    assert.ok(layout(id)["icon-image"]);
  }
});
