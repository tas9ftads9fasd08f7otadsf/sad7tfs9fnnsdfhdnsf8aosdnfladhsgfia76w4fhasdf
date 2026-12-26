/**
 * Typy máp – čo mapa ukazuje (téma rieši, ako to vyzerá).
 *
 * Jedna mapa nemôže byť dobrá turistická aj cestná naraz, tak sa z jedného
 * zoznamu vrstiev vyrába niekoľko máp – každá má profil, teda sadu pravidiel,
 * ktoré vrstvy vypnú, posunú im zoom alebo ich stlmia.
 *
 * Profil je len predvolený stav; úpravy z developer módu idú nad neho, zvlášť
 * pre každý typ mapy:
 *
 *     vrstvy štýlu → profil typu mapy → úpravy pre všetky mapy → úpravy tejto
 *
 * Pravidlo má tvar `{ match, ...akcie }`:
 *   match: { id: string | string[] | RegExp, group, kind }  (voliteľné)
 *   akcie: visible, minzoom, maxzoom, minzoomFloor (zdvihne, neznižuje),
 *          opacity (vynásobí krytie), classesFrom ({ minzoom, classes, keys }:
 *          tieto triedy až od zoomu), rankFrom ({ minzoom, maxRank }: pod zoomom
 *          len prvky s rankom do maxRank)
 * Neskoršie pravidlo prepíše skoršie.
 */

/**
 * Triedy POI (`class`/`subclass` z OpenMapTiles) pre tematické vrstvy.
 * Schéma nesie v `subclass` pôvodnú hodnotu tagu z OSM, takže sa dá filtrovať
 * priamo na ňu. Zoznamy sú zámerne štedré – trieda, ktorú dlaždice neobsahujú,
 * nič nepokazí, len sa nikdy netrafí.
 */
export const HISTORIC_CLASSES = [
  "castle", "fort", "fortress", "city_gate", "manor", "palace", "chateau",
  "ruins", "monument", "memorial", "monastery", "archaeological_site",
  "battlefield", "tomb", "tumulus", "wayside_cross", "wayside_shrine",
  "bunker", "tower", "watchtower", "museum", "attraction", "historic",
  "heritage", "milestone", "boundary_stone", "aqueduct", "citywalls"
];

/** Bane, štôlne, haldy a lomy – ťažobné dedičstvo v krajine. */
export const MINING_CLASSES = [
  "mine", "mineshaft", "mine_shaft", "adit", "quarry", "landfill",
  "spoil_heap", "slag_heap", "mineral_shaft", "mining", "pithead"
];

/** Lyžiarske stredisko a všetko okolo neho. */
export const SKI_CLASSES = [
  "ski", "skiing", "ski_school", "ski_rental", "ski_jumping", "piste",
  "winter_sports", "chair_lift", "gondola", "drag_lift", "platter", "t-bar",
  "j-bar", "magic_carpet", "cable_car", "station"
];

/** Everyday town POI that Mapy's outdoor map leaves out until the street level. */
export const TOWN_CLASSES = [
  "parking", "parking_space", "car", "car_parts", "car_repair", "car_wash", "tyres",
  "motorcycle", "shop", "grocery", "clothing_store", "hairdresser", "bus", "school",
  "kindergarten", "college", "post", "parcel_locker", "dentist", "doctors", "bank", "atm",
  "board", "clinic", "pharmacy", "fast_food", "bar", "nightclub", "beer", "pub", "cafe",
  "alcohol_shop", "bakery", "butcher", "fire_station", "police", "town_hall", "courthouse",
  "community_centre", "library", "books", "art_gallery", "stadium", "pitch", "playground",
  "waste_basket", "dormitory", "charging_station", "laundry",
  // Mapy shows none of these in a village at its z15 to z17
  "restaurant", "ice_cream", "office", "company", "veterinary", "bicycle", "bicycle_rental",
  "toilets"
];
/** Style zoom (Mapy's z18) from which the default map shows them. */
export const TOWN_POI_Z = 17;

/** Čo hľadá vodič: pumpa, nabíjačka, odpočívadlo, servis, parkovisko. */
export const ROAD_SERVICE_CLASSES = [
  "fuel", "charging_station", "rest_area", "services", "parking",
  "parking_space", "car_repair", "car_wash", "car", "car_parts",
  "motorcycle", "tyres", "picnic_site", "toilets", "drinking_water"
];

/** Vrstvy značených trás okrem lyžiarskych. */
import { MARK_MINZOOM } from "./marks.js";

const OTHER_TRAILS = /^trail-(hiking|bicycle|mtb|horse)(-icon|-mark|-label)?$/;
/** Vrstvy lyžiarskych trás. */
const SKI_TRAILS = /^trail-ski(-icon|-mark|-label)?$/;
/** Všetky značené trasy vrátane podkladu pod pásikmi. */
const ALL_TRAILS = /^trail-/;
/** Cycle and mountain bike routes, far denser near a town than the hiking ones. */
const CYCLE_TRAILS = /^trail-(bicycle|mtb)/;
/** Style zoom (Mapy's z16) from which the hiking map draws fences. */
export const FENCE_MIN_Z = 15;
/** A wall and its ticks: ticks without their line look like dirt on the forest. */
const WALL = ["feature-wall", "feature-wall-teeth"];
/** Style zooms, one below Mapy's, from which the default map names these. */
export const CAVE_NAME_Z = 13;
export const SPRING_NAME_Z = 14;
export const AIRPORT_NAME_Z = 12;
export const AIRSTRIP_NAME_Z = 14;
/** Past the deepest zoom any map draws: a class gated from here never shows. */
const NEVER_Z = 25;
/** Style zoom (Mapy's z12) where the default map adds paths, cycle routes and local trails. */
export const OVERVIEW_DETAIL_Z = 11;
/** Style zoom from which the default map draws marked hiking trails. */
export const TRAILS_FROM_Z = 10.5;
/** Zoom from which the default map names minor peaks: a filter reads a tile's whole zoom. */
export const MINOR_PEAKS_FROM_Z = 10;
/** Style zoom (Mapy's z11) from which the default map draws railways. */
export const RAIL_MIN_Z = 10;
/**
 * Značky trás (biely či žltý štvorec s farebným pásom). Vlastný vzor preto,
 * že pravidlá, ktoré púšťajú PÁSIKY nižšie („trasy vidieť už z prehľadu"),
 * na ne neplatia: značka je tabuľka, nie čiara – pod z12 je z nej škvrna
 * a je ich toľko, koľko trás, takže by z mapy spravili šum.
 */
const TRAIL_MARKS = /^trail-.*-mark$/;
/** Traffic signs, the `traffic_sign` layer of the base map and of the roads; paths' own too. */
const ROAD_LIMITS = ["road-maxspeed", "road-limit-height", "road-limit-mass"];
const ROAD_SIGNS = ["road-sign", "road-sign-paths", "road-sign-roads", "road-sign-computed"];
/** Tematické vrstvy – každá patrí len niektorým mapám. */
const TOPIC_LAYERS = ["poi-historic", "poi-mining", "poi-ski", "poi-road"];
const POI_LAYERS = ["poi-major", "poi-all", ...TOPIC_LAYERS];
const LIFTS = /^aerialway(-casing|-chair|-drag)?$/;
/** Skalné plochy z vrstevnicových dlaždíc. */
const ROCKS = /^rock-/;
/** Zjazdovky a bežky z vlastných dlaždíc (workers/features/features.yml). */
const PISTES = /^piste-/;
/** Prekážky: múry, ploty, živé ploty, zábradlia. */
const BARRIERS = /^feature-(wall|wall-teeth|fence|fence-ticks|hedge)$/;
/** Technická infraštruktúra: vedenia, potrubia, prieseky. */
const INFRA = /^feature-(power|power-minor|pipeline|cutline)$/;

export const MAP_TYPES = [
  {
    id: "turisticka",
    label: "Predvolená",
    short: "predvolená",
    note:
      "Skaly, turistické chodníky a čo najviac detailu. Lyžiarske trasy ani " +
      "strediská neukazuje.",
    rules: [
      // Nič, čo patrí inej mape.
      { match: { id: TOPIC_LAYERS }, visible: false },
      { match: { id: ROAD_SIGNS }, visible: false },
      // speed and weight limits are the driver's, municipal borders read as lane markings
      { match: { id: ROAD_LIMITS }, visible: false },
      { match: { id: "boundary-municipality" }, visible: false },
      { match: { id: SKI_TRAILS }, visible: false },
      { match: { id: PISTES }, visible: false },
      { match: { id: LIFTS }, minzoom: 12 },
      // Násypy, zárezy, bralné hrany a vedenia sú v teréne orientačné body –
      // na turistickej mape patria k tomu najužitočnejšiemu, takže ostávajú
      // tak, ako ich dáva štýl. Ploty naopak až celkom zblízka, inak by
      // z okrajov obcí bola šeď.
      { match: { id: "feature-hedge" }, minzoomFloor: 16 },
      // Mapy draws fences from its z16, thin and dark enough to read on a town's ground
      { match: { id: ["feature-fence", "feature-fence-ticks", ...WALL] }, minzoomFloor: FENCE_MIN_Z },
      // a power line across open country isn't Mapy's overview
      { match: { id: INFRA }, minzoomFloor: 13 },
      // Chodníky sa objavia skôr než na základnej mape. Skaly tu pravidlo
      // NEMAJÚ: štýl ich kreslí od z11 (a pod ním pre ne nie sú ani dlaždice),
      // takže `minzoom: 8` by ich nezobrazilo skôr – len by tichým spôsobom
      // prepisovalo číslo, ktoré má byť na jednom mieste. Zoom skál je
      // v themes.js a v contours-rocks/rocks.yml, a tie dve sa musia rovnať.
      // the overview stays as light as Mapy's: paths, tracks and local trails from its z12
      { match: { id: "road-path" }, minzoom: OVERVIEW_DETAIL_Z },
      // Mapy draws no railway below its z11, where only roads lead the eye
      { match: { id: ["rail-bg", "rail-hatch"] }, minzoomFloor: RAIL_MIN_Z },
      { match: { id: "road-track" }, minzoom: OVERVIEW_DETAIL_Z },
      { match: { id: "road-cycleway" }, minzoom: 11 },
      { match: { id: "road-footway" }, minzoom: 12 },
      // ABcm: even the long-distance routes alone covered the overview
      { match: { id: ALL_TRAILS }, minzoom: TRAILS_FROM_Z },
      { match: { id: CYCLE_TRAILS }, minzoom: OVERVIEW_DETAIL_Z },
      // …ale značky nie: pásik má zmysel aj ako čiara z prehľadu, značka až
      // vtedy, keď je z nej vidieť, čo na nej je.
      { match: { id: TRAIL_MARKS }, minzoomFloor: MARK_MINZOOM },
      // Mapy has no white edge under its trails; ours doubled every trail's drawing from z11
      { match: { id: "trail-halo" }, minzoom: OVERVIEW_DETAIL_Z + 2 },
      // Mapy's contours start at its z13; the index lines alone drew hundreds at its z12
      { match: { id: "contour-major" }, minzoomFloor: OVERVIEW_DETAIL_Z + 1 },
      // 608 Mapy writes a hiking route's name, never its number; "0701" took the name's place
      { match: { id: "trail-hiking-ref" }, visible: false },
      // Mapy numbers no third-class road at any zoom; ours wrote "1083" from its z13
      { match: { id: "road-shield-secondary" }, classesFrom: { minzoom: NEVER_Z, classes: ["tertiary"] } },
      // a town centre held 76 memorials and 18 graves at Mapy's z15, which shows none
      { match: { id: "feature-point" },
        classesFrom: { minzoom: 16, classes: ["memorial", "tomb", "wayside_cross", "wayside_shrine"] } },
      // Mapy names a cave from its z14 and a spring closer still
      { match: { id: "feature-point" }, classesFrom: { minzoom: CAVE_NAME_Z, classes: ["cave_entrance"] } },
      { match: { id: "water-pkg-point-name" }, minzoomFloor: SPRING_NAME_Z },
      // an airport is named from Mapy's z13, an airstrip hardly ever
      { match: { id: "aerodrome-label" }, minzoomFloor: AIRPORT_NAME_Z },
      { match: { id: "aerodrome-label" }, classesFrom: { minzoom: AIRSTRIP_NAME_Z, classes: ["other", "private"] } },
      // Vrcholy, chaty a studničky sú tu to hlavné.
      { match: { id: "poi-major" }, minzoom: 13 },
      { match: { id: "mountain-peak" }, minzoom: 9 },
      { match: { id: "mountain-peak" }, rankFrom: { minzoom: MINOR_PEAKS_FROM_Z, maxRank: 2 } },
      { match: { id: POI_LAYERS }, classesFrom: { minzoom: TOWN_POI_Z, classes: TOWN_CLASSES } },
      // district borders and names, castles and fuel aren't on Mapy's overview
      { match: { id: TOPIC_LAYERS }, minzoomFloor: OVERVIEW_DETAIL_Z + 1 },
      { match: { id: "boundary-district" }, minzoomFloor: OVERVIEW_DETAIL_Z },
      { match: { id: /^boundary-name-(region|district)$/ }, visible: false }
    ]
  },
  {
    id: "lyziarska",
    label: "Lyžiarska",
    short: "lyžovanie",
    note:
      "Lyžiarske a bežkárske trasy, strediská, vleky a skaly. Ostatné značené " +
      "trasy sa objavia až na veľkom detaile, aby neprekážali.",
    rules: [
      { match: { id: TOPIC_LAYERS }, visible: false },
      { match: { id: ROAD_SIGNS }, visible: false },
      { match: { id: "poi-ski" }, visible: true, minzoom: 11 },
      // Zjazdovky sú tu hlavná kresba, nie doplnok – vidieť ich má byť
      // z toho istého zoomu ako vleky, ku ktorým patria.
      { match: { id: PISTES }, visible: true, minzoom: 9 },
      { match: { id: BARRIERS }, visible: false },
      // Lyžiarske trasy a vleky sú tu hlavná kresba.
      { match: { id: SKI_TRAILS }, minzoom: 8 },
      { match: { id: TRAIL_MARKS }, minzoomFloor: MARK_MINZOOM },
      { match: { id: "trail-ski-label" }, minzoom: 11 },
      { match: { id: "trail-halo" }, minzoom: 9 },
      { match: { id: LIFTS }, minzoom: 9 },
      // Ostatné trasy až zblízka – inak by zo zjazdovky spravili spleť.
      { match: { id: OTHER_TRAILS }, minzoomFloor: 14, opacity: 0.7 },
      { match: { id: "road-path" }, minzoomFloor: 13 },
      { match: { id: "poi-major" }, minzoom: 13 },
      { match: { id: "mountain-peak" }, minzoom: 8 }
    ]
  },
  {
    id: "cestna",
    label: "Cestná",
    short: "cesty",
    note:
      "Cesty, pumpy, odpočívadlá a servis. Vrstevnice len jemné (po 50 m), " +
      "bez skál, chodníkov a značených trás.",
    rules: [
      { match: { id: TOPIC_LAYERS }, visible: false },
      { match: { id: ROAD_SIGNS }, minzoom: 15 },
      { match: { id: "poi-road" }, visible: true, minzoom: 10 },
      // Vrstevnice len naznačia kopec: 10 m preč, 50 m stlmené.
      { match: { id: "contour-minor" }, visible: false },
      { match: { id: "contour-major" }, opacity: 0.65 },
      { match: { id: ["contour-label", "contour-label-upright"] }, minzoom: 14 },
      { match: { id: ROCKS }, visible: false },
      { match: { id: ALL_TRAILS }, visible: false },
      { match: { id: PISTES }, visible: false },
      { match: { id: "hillshade" }, visible: false },
      // Vodičovi je múr aj priesek jedno; parkovisko a cesta vo výstavbe
      // naopak patria k tomu hlavnému, čo hľadá.
      { match: { id: BARRIERS }, visible: false },
      { match: { id: INFRA }, visible: false },
      { match: { id: /^(cliff-line|ridge-line|feature-embankment|feature-cutting|feature-gully|feature-tree-row)/ }, visible: false },
      { match: { id: "feature-parking" }, minzoom: 12 },
      { match: { id: "road-construction" }, minzoom: 9 },
      // Číslo cesty je na cestnej mape to hlavné – štítky idú skôr než inde.
      { match: { id: "road-shield-primary" }, minzoom: 8 },
      { match: { id: "road-shield-secondary" }, minzoom: 10 },
      // Chodníky a cestičky nie sú to, kadiaľ sa dá ísť autom.
      { match: { id: ["road-path", "road-steps", "road-footway"] }, visible: false },
      { match: { id: "road-cycleway" }, minzoomFloor: 15 },
      { match: { id: "road-track" }, minzoomFloor: 14 },
      // Krajina ide do pozadia, nech je cestná sieť čitateľná.
      { match: { group: "krajina" }, opacity: 0.55 },
      { match: { group: "uzemie" }, opacity: 0.7 },
      // Bežné POI až zblízka – prednosť majú služby pri ceste.
      { match: { id: "poi-major" }, minzoomFloor: 15 },
      { match: { id: "mountain-peak" }, minzoomFloor: 11 }
    ]
  },
  {
    id: "historicka",
    label: "Historická",
    short: "história",
    note:
      "Maximum pamätihodností: hrady, zámky, pamiatky, bane, štôlne, haldy " +
      "a lomy. Bez turistických chodníkov a značených trás.",
    rules: [
      { match: { id: TOPIC_LAYERS }, visible: false },
      { match: { id: ROAD_SIGNS }, visible: false },
      { match: { id: ["poi-historic", "poi-mining"] }, visible: true, minzoom: 9 },
      // „Podobne ako turistická, ale bez chodníkov" – terén ostáva, kresba
      // chodníkov a trás nie.
      { match: { id: ALL_TRAILS }, visible: false },
      { match: { id: ["road-path", "road-steps"] }, visible: false },
      { match: { id: "road-footway" }, minzoomFloor: 15 },
      { match: { id: "road-cycleway" }, visible: false },
      { match: { id: PISTES }, visible: false },
      // Hradby, staré štôlne a haldy sú tu pamiatka, nie prekážka –
      // preto sú vidieť skôr než na ostatných mapách.
      { match: { id: WALL }, minzoom: 14 },
      { match: { id: "feature-landfill" }, minzoom: 10 },
      { match: { id: ["feature-fence", "feature-fence-ticks", "feature-hedge"] }, visible: false },
      { match: { id: INFRA }, visible: false },
      // Lom a halda sú tu pamiatka, nie priemysel – nech sú vidieť zavčasu.
      { match: { id: "landuse-quarry" }, minzoom: 8 },
      { match: { id: "poi-major" }, minzoom: 12 },
      { match: { id: "mountain-peak" }, minzoom: 9 }
    ]
  },
  {
    id: "zakladna",
    label: "Základná (všetko)",
    short: "všetko",
    note:
      "Nič sa neoreže – všetky vrstvy tak, ako ich generuje štýl. Hodí sa na " +
      "ladenie: je vidieť, čo vôbec v dlaždiciach je.",
    rules: [
      // Tematické vrstvy sú zámerne vypnuté aj tu: kreslili by ikony druhýkrát
      // nad `poi-major` / `poi-all`.
      { match: { id: TOPIC_LAYERS }, visible: false }
    ]
  }
];

export const MAP_TYPE_IDS = MAP_TYPES.map((t) => t.id);

/** Predvolený typ mapy – FricoMaps je predovšetkým turistická mapa. */
export const DEFAULT_MAP_TYPE = "turisticka";

/** Types the viewer offers; the pipeline still builds every one for older apps. */
export const OFFERED_MAP_TYPES = [DEFAULT_MAP_TYPE];

/** Offered type by id; any other falls back to the default. */
export function offeredMapType(id) {
  return OFFERED_MAP_TYPES.includes(id) ? id : DEFAULT_MAP_TYPE;
}

/** Typ mapy podľa id; pri neznámom id vráti predvolený. */
export function mapTypeDef(id) {
  return MAP_TYPES.find((t) => t.id === id) || MAP_TYPES.find((t) => t.id === DEFAULT_MAP_TYPE);
}

/** Platné id typu mapy (neznáme spadne na predvolené). */
export function normalizeMapType(id) {
  return MAP_TYPE_IDS.includes(id) ? id : DEFAULT_MAP_TYPE;
}

/**
 * Sedí vrstva na `match` pravidla? Prázdny match sedí na všetko.
 *
 * Odvodená vrstva sa pýta za svoju predlohu: vzor nad plochou má vlastné id,
 * takže by ho pravidlo `id: ROCKS` minulo a na cestnej mape by ostali
 * kamienky bez skál.
 */
function matchesLayer(layer, match = {}) {
  const meta = layer.metadata || {};
  const has = (value, want) => {
    if (want == null) return true;
    if (want instanceof RegExp) return want.test(String(value));
    if (Array.isArray(want)) return want.includes(value);
    return want === value;
  };
  return (
    has(meta["frico:derived"] || layer.id, match.id) &&
    has(meta["frico:group"], match.group) &&
    has(meta["frico:kind"], match.kind)
  );
}

/**
 * Vynásobí krytie vrstvy. `["zoom"]` smie byť len priamym vstupom
 * najvrchnejšieho `interpolate`, takže sa násobia výstupy jednotlivých stopov –
 * `["*", ["interpolate", …], k]` by MapLibre odmietol. Zložitejšie výrazy
 * (`case`, `match`) sa nechajú tak: nedá sa v nich rozumne určiť, čo je krytie.
 */
function scaleOpacity(value, k) {
  if (value === undefined) return k;
  if (typeof value === "number") return Math.round(value * k * 1000) / 1000;
  if (Array.isArray(value) && value[0] === "interpolate") {
    const out = value.slice(0, 3);
    for (let i = 3; i < value.length; i += 2) {
      const v = value[i + 1];
      out.push(value[i], typeof v === "number" ? Math.round(v * k * 1000) / 1000 : v);
    }
    return out;
  }
  return value;
}

/** Vlastnosti krytia podľa druhu vrstvy. */
const OPACITY_PROPS = {
  fill: ["fill-opacity"],
  line: ["line-opacity"],
  symbol: ["icon-opacity", "text-opacity"],
  circle: ["circle-opacity"],
  "fill-extrusion": ["fill-extrusion-opacity"],
  raster: ["raster-opacity"]
};

function withClassesFrom(filter, { minzoom, classes, keys = ["class", "subclass"] }) {
  const listed = ["literal", classes];
  const gate = ["any",
    ["!", ["any", ...keys.map((k) => ["in", ["coalesce", ["get", k], ""], listed])]],
    [">=", ["zoom"], minzoom]];
  return filter ? ["all", filter, gate] : gate;
}

function withRankFrom(filter, { minzoom, maxRank }) {
  const gate = ["any", ["<=", ["coalesce", ["get", "rank"], 99], maxRank], [">=", ["zoom"], minzoom]];
  return filter ? ["all", filter, gate] : gate;
}

/**
 * Aplikuje profil typu mapy na hotový zoznam vrstiev. Mení vrstvy na mieste
 * (štýl sa práve poskladal, nikto iný ho zatiaľ nedrží).
 *
 * @param {object} style  MapLibre štýl
 * @param {string} id     id typu mapy
 */
export function applyMapType(style, id) {
  const type = mapTypeDef(id);
  if (!type) return style;

  for (const layer of style.layers) {
    for (const rule of type.rules) {
      if (!matchesLayer(layer, rule.match)) continue;

      if (rule.visible === false) {
        layer.layout = { ...(layer.layout || {}), visibility: "none" };
      } else if (rule.visible === true && (layer.layout || {}).visibility === "none") {
        layer.layout = { ...layer.layout };
        delete layer.layout.visibility;
      }
      if (rule.minzoom != null) layer.minzoom = rule.minzoom;
      if (rule.minzoomFloor != null) {
        layer.minzoom = Math.max(layer.minzoom ?? 0, rule.minzoomFloor);
      }
      if (rule.maxzoom != null) layer.maxzoom = rule.maxzoom;
      if (rule.classesFrom) layer.filter = withClassesFrom(layer.filter, rule.classesFrom);
      if (rule.rankFrom) layer.filter = withRankFrom(layer.filter, rule.rankFrom);
      if (rule.opacity != null) {
        for (const prop of OPACITY_PROPS[layer.type] || []) {
          // Popisku sa krytie nastavuje len vtedy, keď ho vrstva už má –
          // inak by sa `text-opacity` objavilo aj tam, kde vrstva žiadny
          // text nekreslí.
          const cur = (layer.paint || {})[prop];
          if (layer.type === "symbol" && cur === undefined) continue;
          layer.paint = { ...(layer.paint || {}), [prop]: scaleOpacity(cur, rule.opacity) };
        }
      }
      // Neplatný rozsah by MapLibre odmietol.
      if (layer.minzoom != null && layer.maxzoom != null && layer.maxzoom <= layer.minzoom) {
        delete layer.maxzoom;
      }
    }
  }
  return style;
}

/**
 * Ktoré vrstvy vypína samotný profil (bez úprav z developer módu) – vďaka
 * tomu vie panel rozoznať „vypnuté profilom" od „vypnuté mnou".
 *
 * @param {object[]} layers  vrstvy štýlu (stačí id a metadata)
 * @returns {Set<string>}
 */
export function mapTypeHidden(layers, id) {
  const type = mapTypeDef(id);
  const hidden = new Set();
  if (!type) return hidden;
  for (const layer of layers) {
    for (const rule of type.rules) {
      if (rule.visible == null || !matchesLayer(layer, rule.match)) continue;
      if (rule.visible === false) hidden.add(layer.id);
      else hidden.delete(layer.id);
    }
  }
  return hidden;
}
