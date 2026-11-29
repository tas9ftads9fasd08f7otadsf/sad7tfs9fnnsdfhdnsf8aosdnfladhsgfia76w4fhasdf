/**
 * Tabuľka sieť → štítok: celý svet z OSM Americana a k tomu, čo Americana
 * nemá a slovenská mapa potrebuje.
 *
 * Americánska časť je generovaná (`route-shield-americana.js`), táto nie.
 */
import { AMERICANA_SHAPES, AMERICANA_NETWORKS } from "./route-shield-americana.js";

/**
 * Siete, ktoré Americana nepozná. Bez nich by na slovenskej mape mali vlastný
 * štítok len diaľnice: `sk:national` sú D a R, čísla I. a II. triedy sú inde.
 */
// Mapy.com čísluje obe triedy rovnako: modré pole, biely prúžok, modrý okraj
export const SK_ROAD_SHIELD = {
  shape: "roundedRectangle", fill: "#4a7fc1", stroke: "#ffffff", rim: "#3f6fae",
  text: "#ffffff", width: 34, radius: 1
};

export const EXTRA_SHIELDS = {
  "sk:primary": SK_ROAD_SHIELD,
  "sk:regional": SK_ROAD_SHIELD
};

// Mapy.com's grade badge on a via ferrata: a square red box
export const FERRATA_BADGE = {
  shape: "roundedRectangle", fill: "#c90000", text: "#ffffff", width: 20, radius: 0
};

const shapes = [...AMERICANA_SHAPES];
const byNetwork = { ...AMERICANA_NETWORKS };
const kluce = new Map(shapes.map((s, i) => [JSON.stringify(s), i]));

// vlastná definícia prebíja americkú: rovnaký recept nesmie byť dva obrázky
for (const [network, def] of Object.entries(EXTRA_SHIELDS)) {
  const kluc = JSON.stringify(def);
  if (!kluce.has(kluc)) {
    kluce.set(kluc, shapes.length);
    shapes.push(def);
  }
  byNetwork[network] = kluce.get(kluc);
}

const badgeKey = JSON.stringify(FERRATA_BADGE);
if (!kluce.has(badgeKey)) {
  kluce.set(badgeKey, shapes.length);
  shapes.push(FERRATA_BADGE);
}
export const FERRATA_BADGE_INDEX = kluce.get(badgeKey);

export const ROUTE_SHIELD_SHAPES = shapes;
export const ROUTE_SHIELD_BY_NETWORK = byNetwork;
