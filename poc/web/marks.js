/**
 * Turistická a cyklistická značka – to, čo je na strome (SK aj CZ).
 *
 * Značenie u nás aj v Česku má jeden tvar: štvorec 10 × 10 cm s vodorovným
 * pásom vo farbe trasy a pásmi podkladu nad ním aj pod ním. Podklad je pri
 * pešej značke biely, pri cyklistickej žltý; k tomu tvarové značky
 * (trojuholník na vrchol, „L", kruh) a český bicykel na žltom.
 *
 * Nie ikona zo sady: tá povie druh trasy, ale nie to, čo človek v teréne
 * hľadá. „Choď po červenej" sa z ikonky horského štítu prečítať nedá.
 *
 * Hotový farebný obrázok, nie SDF: značka má tri farby naraz (podklad, pás,
 * lem) a SDF vie zafarbiť jednu plus halo.
 *
 * A preto sa farby značiek nemenia s témou – značka je obrázok naozajstnej
 * tabuľky, nie prvok mapy. Pásik trasy pod ňou naopak témou ide.
 *
 * Kombinácie sú vymenované, nie všetky: podklad × farba × tvar by bolo
 * niekoľko stoviek obrázkov a väčšina neexistuje ani v teréne. `MARK_FACES`
 * je zoznam dvojíc, ktoré na značkách naozaj sú, a `lint/marks.mjs` stráži,
 * že routes.py inú do dlaždíc nenapíše – meno obrázka skladá štýl z dát
 * a obrázok, ktorý v sprite nie je, MapLibre ticho nenakreslí.
 *
 * Tento súbor je len obrázok. Ktorá trasa akú značku dostane, rozhoduje
 * `workers/trails/routes.py`, kedy sa kreslí `themes.js`, a do spritu ich
 * pečie `workers/assets/marks.mjs`.
 */

/**
 * Farby značiek – farby náteru na strome, nie farby mapy, preto nie sú
 * v palete tém. Blízko k `trail*` farbám svetlej témy, aby pásik a značka nad
 * ním nevyzerali ako dve rôzne trasy.
 */
export const MARK_COLOURS = {
  red: "#d42a2a",
  blue: "#2a54c8",
  green: "#1f8a3c",
  yellow: "#f2c200",
  black: "#2a2a2a",
  white: "#ffffff"
};

export const MARK_COLOUR_IDS = Object.keys(MARK_COLOURS);

/**
 * Dvojice podklad → farba značky, ktoré sa pečú.
 *
 * Prvé dva riadky sú to, čo je v teréne: biely podklad je pešia značka, žltý
 * cyklistická. Tretí sú obrátené značky – náučný chodník má biely pás na
 * farebnom podklade, inak by sa kreslil biely pás na bielom štvorci.
 *
 * Rovnaká farba pásu ako podkladu tu byť nesmie: taká značka je prázdny
 * štvorec. Stráži to lint.
 */
export const MARK_FACES = [
  ["white", "red"], ["white", "blue"], ["white", "green"],
  ["white", "yellow"], ["white", "black"],
  ["yellow", "red"], ["yellow", "blue"], ["yellow", "green"],
  ["yellow", "black"], ["yellow", "white"],
  ["red", "white"], ["blue", "white"], ["green", "white"], ["black", "white"]
];

/**
 * Tvary značiek – len to, ako tvar vyzerá.
 *
 * Ktorá hodnota `osmc:symbol` znamená ktorý tvar, je v `OSMC_SHAPES` vo
 * `workers/trails/routes.py`, teda tam, kde sa tag číta. `lint/marks.mjs`
 * stráži, že routes.py nepošle tvar, ktorý tu nie je.
 *
 * `label` je pre developer mode.
 */
export const MARK_SHAPES = [
  {
    id: "bar",
    label: "Pásová (vodorovný pás)",
    draw: (u, v) => v >= 0.34 && v <= 0.66
  },
  {
    id: "slash",
    label: "Šikmý pás",
    // `backslash` sa kreslí tým istým tvarom: v mierke, kde má značka 14 px,
    // je smer šikmého pásu nerozoznateľný a druhý obrázok by nič nepridal.
    draw: (u, v) => Math.abs(u + v - 1) <= 0.22
  },
  {
    id: "triangle",
    label: "Vrcholová (trojuholník)",
    draw: (u, v) => v >= 0.16 && v <= 0.84 &&
      Math.abs(u - 0.5) <= ((v - 0.16) / 0.68) * 0.42
  },
  {
    id: "circle",
    label: "Kruh (prstenec)",
    draw: (u, v) => {
      const r = Math.hypot(u - 0.5, v - 0.5);
      return r >= 0.24 && r <= 0.40;
    }
  },
  {
    id: "dot",
    label: "Plný kruh",
    draw: (u, v) => Math.hypot(u - 0.5, v - 0.5) <= 0.32
  },
  {
    id: "corner",
    label: "„L“ (odbočka k pamiatke)",
    draw: (u, v) => (u >= 0.14 && u <= 0.42 && v >= 0.14 && v <= 0.86) ||
      (v >= 0.58 && v <= 0.86 && u >= 0.14 && u <= 0.86)
  },
  {
    id: "bowl",
    label: "„U“ (odbočka k prameňu)",
    draw: (u, v) => {
      const inRing = (() => {
        const r = Math.hypot(u - 0.5, v - 0.58);
        return r >= 0.20 && r <= 0.36 && v >= 0.58;
      })();
      const legs = Math.abs(Math.abs(u - 0.5) - 0.28) <= 0.08 && v <= 0.58 && v >= 0.16;
      return inRing || legs;
    }
  },
  {
    id: "cross",
    label: "Kríž",
    draw: (u, v) => (Math.abs(u - 0.5) <= 0.12 && Math.abs(v - 0.5) <= 0.36) ||
      (Math.abs(v - 0.5) <= 0.12 && Math.abs(u - 0.5) <= 0.36)
  },
  {
    id: "x",
    label: "Kríž šikmý (X)",
    draw: (u, v) => {
      const inSquare = u >= 0.14 && u <= 0.86 && v >= 0.14 && v <= 0.86;
      return inSquare && (Math.abs(u - v) <= 0.17 || Math.abs(u + v - 1) <= 0.17);
    }
  },
  {
    id: "diamond",
    label: "Kosoštvorec",
    draw: (u, v) => Math.abs(u - 0.5) + Math.abs(v - 0.5) <= 0.40
  },
  {
    id: "bicycle",
    // Česká (a slovenská mestská) cyklistická značka: žltý štvorec s čiernym
    // bicyklom. Kreslí sa z dvoch kolies a rámu – v 14 pixeloch je detailnejší
    // bicykel aj tak nerozoznateľný od škvrny.
    label: "Bicykel (cyklistická značka)",
    draw: (u, v) => {
      const wheel = (cx) => {
        const r = Math.hypot(u - cx, v - 0.64);
        return r >= 0.13 && r <= 0.22;
      };
      const seg = (ax, ay, bx, by, w) => {
        const dx = bx - ax;
        const dy = by - ay;
        const t = Math.max(0, Math.min(1, ((u - ax) * dx + (v - ay) * dy) / (dx * dx + dy * dy)));
        return Math.hypot(u - (ax + t * dx), v - (ay + t * dy)) <= w;
      };
      return wheel(0.23) || wheel(0.77) ||
        seg(0.23, 0.64, 0.5, 0.64, 0.05) || seg(0.5, 0.64, 0.77, 0.64, 0.05) ||
        seg(0.5, 0.64, 0.42, 0.34, 0.05) || seg(0.42, 0.34, 0.68, 0.34, 0.05);
    }
  }
];

export const MARK_SHAPE_IDS = MARK_SHAPES.map((s) => s.id);
export const DEFAULT_MARK_SHAPE = "bar";

/** Tvar podľa id; pri neznámom id vráti pásovú značku. */
export function markShape(id) {
  return MARK_SHAPES.find((s) => s.id === id) || MARK_SHAPES[0];
}

/**
 * Meno obrázka v sprite. Skladá ho aj štýl – ale výrazom nad dátami
 * (`concat`), takže tu je to isté meno ako funkcia a lint porovnáva, že sa
 * tie dve cesty k nemu zhodujú.
 */
export const MARK_PREFIX = "mark-";
export function markImage(bg, fg, shape) {
  return `${MARK_PREFIX}${bg}-${fg}-${shape}`;
}

/** Všetky obrázky, ktoré sa pečú: dvojice × tvary. */
export function markImages() {
  const out = [];
  for (const [bg, fg] of MARK_FACES) {
    for (const shape of MARK_SHAPES) {
      out.push({ name: markImage(bg, fg, shape.id), bg, fg, shape });
    }
  }
  return out;
}

/**
 * Strana štvorca značky v pixeloch pri `pixelRatio` 1 (bez lemu a okraja).
 *
 * Pri z16 je pásik trasy 2,6 px, takže značka má byť výrazne väčšia, ale nie
 * taká, aby zakryla cestu pod sebou.
 */
export const MARK_BOX = 14;

/**
 * Od akého zoomu má značka zmysel.
 *
 * Tu, a nie v štýle, lebo sa pýtajú dve miesta: `themes.js` a `map-types.js`
 * (turistická mapa púšťa pásiky už od z8 a značky pri tom nesmie stiahnuť so
 * sebou). Pod z12 je zo značky škvrna a je ich toľko, koľko trás.
 */
export const MARK_MINZOOM = 12;
/**
 * Priehľadný okraj okolo štvorca v pixeloch pri `pixelRatio` 1.
 *
 * Aby sa pri škálovaní neoprela hrana obrázka o susedný v atlase. Pýta sa naň
 * aj štýl: kolízny obdĺžnik značky je celý obrázok vrátane tohto okraja.
 */
export const MARK_PAD = 1;

/** Celá strana obrázka značky – to, čo MapLibre kreslí aj počíta do kolízie. */
export const MARK_IMAGE = MARK_BOX + 2 * MARK_PAD;

/** Polomer zaoblenia rohov v pixeloch pri `pixelRatio` 1 – Mapy.com kreslí značky ako zaoblené štvorčeky. */
export const MARK_RADIUS = 3;

/** Tenký lem okolo štvorca – bez neho biela značka na svetlej mape zmizne. */
export const MARK_EDGE = "#00000055";
/** Hrúbka lemu v pixeloch pri `pixelRatio` 1. */
export const MARK_EDGE_W = 1;

/** `#rrggbb` (aj s alfou) → `[r, g, b, a]`, a je 0–1. */
function rozlozFarbu(hex) {
  const h = String(hex || "#000000").replace("#", "");
  const n = h.length === 3 || h.length === 4
    ? h.split("").map((ch) => ch + ch).join("")
    : h;
  const v = [0, 2, 4].map((i) => parseInt(n.slice(i, i + 2), 16) || 0);
  const a = n.length >= 8 ? (parseInt(n.slice(6, 8), 16) || 0) / 255 : 1;
  return [v[0], v[1], v[2], a];
}

/**
 * Vykreslí značku ako hotový farebný obrázok (RGBA, nie SDF).
 *
 * Tvary sú predikáty nad jednotkovým štvorcom (`draw(u, v)`), nie cesty:
 * vyhladenie hrán je preto obyčajné 4 × 4 prevzorkovanie a nový tvar je jeden
 * riadok podmienky.
 *
 * @param {object} shape       položka z `MARK_SHAPES`
 * @param {string} bgHex       farba podkladu
 * @param {string} fgHex       farba pásu / tvaru
 * @param {number} pixelRatio  1 alebo 2 (varianta @2x)
 * @param {{side?: number, corner?: number}} [size]  strana a zaoblenie, ak nie sú značkové
 * @returns {{width:number, height:number, data:Uint8Array}}
 */
export function renderMark(shape, bgHex, fgHex, pixelRatio = 1, { side = MARK_BOX, corner = MARK_RADIUS } = {}) {
  const r = pixelRatio;
  const box = Math.round(side * r);
  const edge = MARK_EDGE_W * r;
  // Priehľadný okraj (rozpis pri `MARK_PAD`).
  const pad = Math.max(1, Math.round(MARK_PAD * r));
  const size = box + 2 * pad;

  const bg = rozlozFarbu(bgHex);
  const fg = rozlozFarbu(fgHex);
  const ed = rozlozFarbu(MARK_EDGE);
  // štvorec so zaoblenými rohmi, zmenšený o `inset` zo všetkých strán
  const radius = corner * r;
  const insideRounded = (px, py, inset) => {
    const lo = inset;
    const hi = box - inset;
    if (px < lo || py < lo || px >= hi || py >= hi) return false;
    const rad = Math.max(0, radius - inset);
    const cx = Math.min(Math.max(px, lo + rad), hi - rad);
    const cy = Math.min(Math.max(py, lo + rad), hi - rad);
    return (px - cx) ** 2 + (py - cy) ** 2 <= rad * rad;
  };
  const data = new Uint8Array(size * size * 4);

  const SS = 4;                       // prevzorkovanie na pixel (4 × 4)
  for (let y = 0; y < size; y += 1) {
    for (let x = 0; x < size; x += 1) {
      let vnutri = 0;                 // koľko vzoriek padlo do štvorca
      let pas = 0;                    // z toho do tvaru značky
      let lem = 0;                    // z toho do lemu
      for (let sy = 0; sy < SS; sy += 1) {
        for (let sx = 0; sx < SS; sx += 1) {
          const px = x + (sx + 0.5) / SS - pad;
          const py = y + (sy + 0.5) / SS - pad;
          if (!insideRounded(px, py, 0)) continue;
          vnutri += 1;
          if (!insideRounded(px, py, edge)) {
            lem += 1;
            continue;
          }
          if (shape.draw(px / box, py / box)) pas += 1;
        }
      }
      const n = SS * SS;
      const aVnutri = vnutri / n;
      if (!aVnutri) continue;
      const wLem = lem / n;
      const wPas = pas / n;
      const wPod = aVnutri - wLem - wPas;

      // Lem je poloprehľadný, takže leží NAD podkladom – zmieša sa s ním,
      // nie s mapou pod značkou (tam by z bielej značky vznikol sivý rám).
      const lemR = ed[0] * ed[3] + bg[0] * (1 - ed[3]);
      const lemG = ed[1] * ed[3] + bg[1] * (1 - ed[3]);
      const lemB = ed[2] * ed[3] + bg[2] * (1 - ed[3]);

      const i = (y * size + x) * 4;
      data[i] = Math.round((bg[0] * wPod + fg[0] * wPas + lemR * wLem) / aVnutri);
      data[i + 1] = Math.round((bg[1] * wPod + fg[1] * wPas + lemG * wLem) / aVnutri);
      data[i + 2] = Math.round((bg[2] * wPod + fg[2] * wPas + lemB * wLem) / aVnutri);
      data[i + 3] = Math.round(255 * aVnutri);
    }
  }

  return { width: size, height: size, data };
}

/** The sign Mapy puts on a path section with a ladder: a white ladder on a dark grey square. */
export const LADDER_SIGN = {
  name: `${MARK_PREFIX}sign-ladder`,
  bg: "#585858",
  fg: "#ffffff",
  // Mapy's sign is smaller than a trail mark and almost square-cornered
  side: 11,
  corner: 1,
  shape: {
    id: "ladder",
    draw: (u, v) => {
      if (v < 0.12 || v > 0.88) return false;
      // the ladder leans a little, as Mapy draws it
      const x = u + 0.12 * (v - 0.5);
      const rail = Math.abs(x - 0.3) <= 0.07 || Math.abs(x - 0.7) <= 0.07;
      const rung = x > 0.3 && x < 0.7 && [0.3, 0.5, 0.7].some((y) => Math.abs(v - y) <= 0.05);
      return rail || rung;
    }
  }
};

/** Path signs baked next to the trail marks. */
export function pathSignImages() {
  return [LADDER_SIGN];
}

// Mapy's cycle route sign and the bicycle beside it, one image so they stay together
export const CYCLE_PREFIX = `${MARK_PREFIX}cycle-`;
export const CYCLE_GLYPH = `${CYCLE_PREFIX}glyph`;
export const CYCLE_COLOURS = ["red", "blue", "green", "yellow", "black"];
export const CYCLE_MAGENTA = "#e948c8";
export const CYCLE_SIGN_EDGE = "#f0efe4";

const segment = (x, y, ax, ay, bx, by) => {
  const dx = bx - ax;
  const dy = by - ay;
  const t = Math.max(0, Math.min(1, ((x - ax) * dx + (y - ay) * dy) / (dx * dx + dy * dy)));
  return Math.hypot(x - ax - t * dx, y - ay - t * dy);
};

// a 17 x 12 px outline bicycle
const bicycle = (x, y) => {
  const wheel = (cx) => Math.abs(Math.hypot(x - cx, y - 8) - 3.3) <= 0.6;
  const frame = [[3.7, 8, 8, 8], [8, 8, 6.3, 3.6], [6.3, 3.6, 11.8, 3.6], [8, 8, 11.8, 3.6],
    [3.7, 8, 6.3, 3.6], [13.3, 8, 11, 1.4], [11, 1.4, 12.8, 1.4], [5.2, 2.4, 7.4, 2.4]];
  return wheel(3.7) || wheel(13.3) || frame.some(([ax, ay, bx, by]) => segment(x, y, ax, ay, bx, by) <= 0.55);
};

// white disc with a "C" left in the sign's colour, open to the upper right
const cycleRing = (x, y) => {
  const dx = x - 7;
  const dy = y - 7;
  const r = Math.hypot(dx, dy);
  if (r > 4.9) return false;
  const angle = Math.atan2(dy, dx) * 180 / Math.PI;
  return !(r >= 1.9 && r <= 3.4 && !(angle > -90 && angle < 10));
};

const SIGN = 14;
const GAP = 3;
const BIKE_W = 17;
const BIKE_H = 12;

/** The sign in `colourHex` followed by the bicycle; without a colour the bicycle alone. */
export function renderCycleSign(colourHex, pixelRatio = 1) {
  const r = pixelRatio;
  const start = colourHex ? SIGN + GAP : 0;
  const width = Math.round((start + BIKE_W + 2 * MARK_PAD) * r);
  const height = Math.round((SIGN + 2 * MARK_PAD) * r);
  const sign = colourHex ? rozlozFarbu(colourHex) : null;
  const edge = rozlozFarbu(CYCLE_SIGN_EDGE);
  const white = [255, 255, 255];
  const magenta = rozlozFarbu(CYCLE_MAGENTA);
  const paint = (x, y) => {
    if (sign && x >= 0 && x < SIGN && y >= 0 && y < SIGN) {
      if (x < 1 || y < 1 || x >= SIGN - 1 || y >= SIGN - 1) return edge;
      return cycleRing(x, y) ? white : sign;
    }
    return bicycle(x - start, y - (SIGN - BIKE_H) / 2) ? magenta : null;
  };
  const data = new Uint8Array(width * height * 4);
  const SS = 4;
  for (let py = 0; py < height; py += 1) {
    for (let px = 0; px < width; px += 1) {
      const sum = [0, 0, 0];
      let hits = 0;
      for (let sy = 0; sy < SS; sy += 1) {
        for (let sx = 0; sx < SS; sx += 1) {
          const c = paint((px + (sx + 0.5) / SS) / r - MARK_PAD, (py + (sy + 0.5) / SS) / r - MARK_PAD);
          if (!c) continue;
          hits += 1;
          for (let k = 0; k < 3; k += 1) sum[k] += c[k];
        }
      }
      if (!hits) continue;
      const i = (py * width + px) * 4;
      for (let k = 0; k < 3; k += 1) data[i + k] = Math.round(sum[k] / hits);
      data[i + 3] = Math.round(255 * hits / (SS * SS));
    }
  }
  return { width, height, data };
}

/** Every cycle image: a sign per colour and the lone bicycle. */
export function cycleSignImages() {
  return CYCLE_COLOURS.map((colour) => ({ name: `${CYCLE_PREFIX}${colour}`, colour }))
    .concat([{ name: CYCLE_GLYPH, colour: null }]);
}

/** The style's image expression for a cycle route's mark, from the tile's attributes. */
export const CYCLE_SIGN_IMAGE = ["case",
  ["==", ["get", "mark"], "bicycle"], CYCLE_GLYPH,
  ["concat", CYCLE_PREFIX,
    ["case", ["==", ["get", "mark_fg"], "white"], ["get", "mark_bg"], ["get", "mark_fg"]]]];
