# Lavínové služby vo svete `AWW`

Code: AWW
Status: otvorený

Ktoré lavínové služby na svete vydávajú bulletin, v akom tvare, čo z nich dnes berie
`bulletin.json` ([`workers/avalanche/`](../workers/avalanche/), opis v
[`workers/README.md`](../workers/README.md)) a ako pridať ostatné. Všetko overené zo
siete 2026-12-08, okrem služieb, ktorých server spojenie odmietol (pri nich je to
napísané); odkazy na zdroje sú v §7.

## 1. Čo máme dnes a čo z toho nefunguje

`bulletin.json` z 2026-12-06 22:48 UTC: 37 zdrojov, 280 bulletinov nad 482 regiónmi,
14 jazykov, 1,9 MB. Pribudla Avalanche Georgia (#661). Chyby a ich príčina, overená
2026-12-08:

| zdroj | v behu | príčina | čo s tým |
|---|---|---|---|
| `at-03-lwd-niederosterreich`, `at-04-lwd-oberosterreich` | `failed`, 404 | sezóna nezačala: `latest` neexistuje, archív z marca 2026 áno | **hotové**: `out-of-season`, nie `failed` (AWW-003C, #669) |
| `es-ar-aludes-aragon-gobierno-aragon` (do 2026-12-18 `es-ar-centro-de-aludes-de-aragon`) | `partial` | outline sľubuje 7 jazykov, Aragón dáva len `en`, `es`, `fr` | **hotové**: `outline.py` nechá len jazyky, ktoré odpovedajú (AWW-001C, #664) |
| `it-25-so-li-aineva` | `failed`, 404 | AINEVA pre Livigno CAAML nedáva; Livigno má ALPSOLUT | **hotové**: do `unsupported` s dôvodom (AWW-001C, #664) |
| `es-aemet` | `failed` | mimo sezóny vracia oznam bez stupňa (742 B) | **hotové**: ako AT-03 (#669) |
| `ua-ukrhmc` | `ok`, 0 bulletinov | `_attns-snigo.json` má `"UPD":"23.12.2024"`: feed stojí dva roky | **nahlásené**: `staleSince` 2024-12-23 a `::warning::` (#669). Stránka `meteo.gov.ua/ua/Sniholavinni-poperedzhennya` už číta `_attns-snigolav.json` (`UPD` 2026-09-01, 2026-12-10 prázdny `OBJ`): prepnúť naň, keď v ňom budú dáta |
| `is-imo` | `ok`, 0 bulletinov | XML má `update_time` 2025-12-15: stojí rok, IMO na webe varuje ďalej | **nahlásené**: `staleSince` 2025-12-15 (#669). Nové API: `gottvedur.is/api/avalanche/forecast/timeline` (JSON za webom, neopísané): 3 dni, 5 regiónov (SV, VN, TN, EY, AF), stupeň slovom (`Stable`…), nie číslom EAWS; nový `format` po overení stupnice |
| Météo-France | `unsupported` | `rwg.meteofrance.com` bez kľúča 401 | oficiálne API `DPBRA` s kľúčom zadarmo (AWW-006C) |

Strážca API (`watch.py`) 2026-12-17 nahlásil tri zmeny, overené 2026-12-18 (#730):

| zdroj | čo nahlásil | príčina | čo s tým |
|---|---|---|---|
| ES-AR | `new` + `gone` | outline premenoval službu na „Aludes Aragón, Gobierno Aragón“, API to isté | `outline.py` prepísal meno aj `id` na `es-ar-aludes-aragon-gobierno-aragon` |
| `pl-12-tatrzanskie-opr` | `changed` | TOPR dáva aj JSON `caaml_{lang}_{date}.json`, nie je to CAAML v6: holý zoznam, `bulletinId`, vlastné regióny `CAAML_PLTAT01/02`, čas bez zóny, dnešný súbor až večer | API zapísané v `api`; číta sa ďalej `topr-html`, ktoré funguje |
| `es-aemet` | `unreadable` | `p18tarn1.xml` už nie je bulletin, len odkaz na stránku: Aragón vydáva Aludes Aragón (CAAML, ES-AR), Katalánsko ICGC (`p18tcat1.xml` rovnako). AEMET svoj text dáva v `p18tnav1.xml` (Pirineo navarro y aragonés; teraz oznam o konci sezóny z 2026-05-04) | zdroj číta `p18tnav1.xml` |

`outline.py` pri tom bral `api` aj zdrojom, ktoré outline nepozná (`ge-`, `us-`, `nz-`): také si ho
teraz nechajú.

Chyba v behu dnes zmizne v súhrne; ticho stojaci feed (UA, IS) nevidno vôbec, lebo
„0 bulletinov“ je pre `collect.py` úspech.

## 2. Mapa služieb

Stupeň: **áno** = číselný stupeň po regiónoch; **text** = varovanie slovami bez stupňa
a regiónov; **obrázok** = stupeň len na obrázku. Formát: ako ho služba dáva, nie ako
ho čítame.

### 2.1 Európa (EAWS a okolie)

Všetko z outline EAWS (19 krajín v `outline.geojson`) už pipeline číta, okrem
Météo-France. Mimo EAWS:

| krajina | služba | regióny | formát, prístup | stupeň | verdikt |
|---|---|---|---|---|---|
| FR | Météo-France (BRA) | 35 masívov (Alpy, Pyreneje, Korzika) | XML cez `portail-api.meteofrance.fr` `DPBRA`, kľúč zadarmo, 50 – 100 požiadaviek/min, nov. – jún | áno | **pridať** (AWW-006C) |
| GE | Avalanche Georgia | GE-MM-01 Gudauri | CAAML v6 JSON, bez kľúča | áno | **hotové** (#661) |
| BG | Planinska spasitelna služba (Červený kríž) | – | text v správach | text | nie |
| GR, AL, XK, ME, MK, BA | – | – | žiadna služba | – | nie |
| RU | Kirovsk (Apatit, Chibiny); Roza Chutor a Krasnaja Poľana; Sachalin (RPLC) | areál, svah | Chibiny denne na webe a v appke strediska; Sachalin búrkové výstrahy | áno / text | nie: žiadny verejný feed, len areály stredísk |
| TR | MGM | – | výstraha pri počasí („çığ tehlikesi“) | text | nie |

### 2.2 Severná Amerika

| krajina | služba | regióny | formát, prístup | stupeň | verdikt |
|---|---|---|---|---|---|
| US | National Avalanche Center, avalanche.org (29 centier v 13 štátoch) | 91 zón | verejné a opísané je len `api.avalanche.org/v2/public/products/map-layer`: GeoJSON 319 kB, zóny ako MultiPolygon s najvyšším stupňom dňa (`danger_level` −1…5), platnosťou a odkazom na predpoveď centra; `…/product/{id}` (pásma, problémy, texty) odpovedá bez kľúča, ale opísaný nie je | áno | **pridať stupeň a zóny** (AWW-004C) |
| CA | Avalanche Canada (aj Parks Canada, Kananaskis, Avalanche Québec) | 24 oblastí | verejné API, opísané na `avalanche.ca/api-docs`, bez kľúča: `avcan-services-api.prod.avalanche.ca/forecasts/{en,fr}/products` JSON 182 kB (`alp`/`tln`/`btl`, problémy, texty), `…/areas` GeoJSON 169 kB, `…/metadata`; odpovedá aj `api.avalanche.ca` | áno | **pridať** po súhlase (AWW-005C) |

Severoamerická stupnica má tých istých päť stupňov a slov ako európska. Pásma sú
slovom (alpínske, hranica lesa, pod ňou), nie metrami: CAAML v6 na to má `treeline`.

Čo smieme (prečítané 2026-12-08):

- **US**: [príručka API](https://github.com/NationalAvalancheCenter/Avalanche.org-Public-API-Docs)
  licenciu nemá a súhlas nežiada, ale určuje podmienky. Dáva len stupeň 1 – 5 po
  zónach; celá predpoveď je na webe centra. Zobrazenie nesmie zmeniť zámer ani
  presnosť, stupeň platí od `start_date` do `end_date` a potom zmizne, zóna je čierny
  obrys vo farbe stupňa (pri `extreme` hrubý červený, šedá s modrým obrysom „bez
  stupňa“), pri nej meno zóny a centra, vydanie a platnosť, rada na cestu a odkaz na
  predpoveď centra. Mapa na 1:25 000 (z14). Podmienky používania avalanche.org sme
  neprečítali: web automatom vracia 403. Že NAC chce písomný súhlas, píše len cudzí
  projekt, nie NAC.
- **CA**: [zásady zdieľania dát](https://avalanche.ca/data-sharing-policy) posielajú
  verejnosť na verejné API, no Avalanche Canada si môže pýtať opis použitia a dohodu;
  [podmienky používania](https://avalanche.ca/terms-of-use) zakazujú text a grafiku
  šíriť bez predchádzajúceho písomného súhlasu. Predpovede v appke teda až po súhlase
  (`research@avalanche.ca`).

### 2.3 Ázia

| krajina | služba | regióny | formát, prístup | stupeň | verdikt |
|---|---|---|---|---|---|
| JP | Japan Avalanche Network | 6 oblastí (SW a Central Hokkaido, Hakuba, Myoko, Kagura-Tanigawa-Hotaka, Tateyama) | HTML `data.nadare.jp/avalanche_informations/{id}?locale=en`, JSON 406; stupeň je obrázok bulletinu (`…/{id}.png`), problémy a ich expozície sú obrázky so `_on`/`_off` v mene | obrázok | **pridať zo stránky** (AWW-008C); JAN píše, že je to stav, nie predpoveď (zákon o meteorológii) |
| JP | Niseko Avalanche Info | Niseko | HTML, denne, dvojjazyčne | text | nie: správa hliadky |
| IN | DGRE (DRDO) | okresy J&K, Ladakh, Himáčal, Uttarákhand, Sikkim | PDF `drdo.gov.in/…/avalanche_warning_bulletin/DGRE_AWB_<dátum>.pdf`, farba po okresoch a výška | áno (farba) | **neskôr** (AWW-011C): server z našej siete spojenie zhodil, overiť z CI |
| KZ, KG, TJ | Kazhydromet, Kyrgyzhydromet (oddelenie predpovede lavín), MČS | povodia, cesty a priesmyky | výstrahy na webe a v správach | text | nie |
| PK, AF, IR | NDMA a PMD (PK); nič (AF, IR) | – | výstrahy | text | nie |
| CN | – | – | len správy o lavínach (Sin-ťiang) | – | nie |
| AM, AZ | hydrometeorologické služby | – | výstrahy pri počasí | text | nie (overené v #661) |

### 2.4 Oceánia

| krajina | služba | regióny | formát, prístup | stupeň | verdikt |
|---|---|---|---|---|---|
| NZ | NZ Avalanche Advisory (Mountain Safety Council) | 13 regiónov | JSON za webom: `/api/region` (polygóny v `geometry` ako text GeoJSON), `/api/forecast/{id}` (posledné bulletiny všetkých regiónov), `/api/forecastsearch?region=&date=`; pásma v metroch (`altitudeFrom`/`To`), stupeň −3 zavreté, −2 málo snehu, 1…5 | áno | **pridať** (AWW-007C) |
| AU | Mountain Safety Collective | NSW a VIC | HTML správa o podmienkach, jún – okt.; teraz prázdna | text, možno stupeň | **overiť v sezóne** (AWW-010C) |

### 2.5 Južná Amerika

| krajina | služba | regióny | formát, prístup | stupeň | verdikt |
|---|---|---|---|---|---|
| AR | Centro de Información de Avalanchas (Bariloche, AAGM) | okolie Bariloche bez Catedralu, 400 km² | HTML `avalanchas.com.ar/reporte/`, denne v zime; presmerúva na `www.`, ktorý naša sieť nemala | áno | **overiť v sezóne** (AWW-009C) |
| CL, AR | Andes Avalanche Center (nový, od 2026) | Araucanía a pár ďalších | web, adresu sme nenašli | áno | sledovať |
| CL | Andes Consciente (La Parva) | stredné Čile | web | áno | sledovať; oficiálny bulletin Čile nemá |

## 3. Návrh

### 3.1 Prevod do CAAML v6

Každá nová služba je `format` v [`mapped.py`](../workers/avalanche/mapped.py) (API) alebo
v [`pages.py`](../workers/avalanche/pages.py) (stránka), ako dnes NVE či TOPR. Prevod
dá CAAML v6 so zdrojom, platnosťou, stupňami, problémami a textami; čo CAAML nemá
(US `travel_advice`, CA `confidence`), ide do `customData.<služba>`.

- **Stupne**: `low` … `extreme` zostanú. US `danger_level` −1 a „no rating“, CA
  `norating` a `earlyseason`, NZ −3 sú `no_rating`; NZ −2 je `no_snow`; JAN „N/A“
  `no_rating`.
- **Pásma bez metrov** (US, CA, JP): CAAML v6 dovolí jednu hranicu `treeline`, teda
  dve pásma. Nad ňou ide alpínske, pod ňou vyšší stupeň z hranice lesa a pod ňou;
  všetky tri ostanú v `customData.<služba>.bands`, aby karta mohla ukázať tri riadky
  (zmena karty je AWW-012M).
- **Problémy**: severoamerických je deväť, EAWS má sedem. `Storm Slab` a `Dry Loose`
  sú `new_snow`, `Wind Slab` `wind_slab`, `Persistent` a `Deep Persistent Slab`
  `persistent_weak_layers`, `Wet Slab` a `Wet Loose` `wet_snow`, `Glide Avalanches`
  `gliding_snow`, `Cornice` `cornices`; pôvodné meno ostane v `customData`.
  Tabuľka prevodu je v teste každého formátu.
- **Texty**: HTML na riadky ako dnes (`<br/>`), obrázky a štýly preč.

### 3.2 Obrysy regiónov mimo EAWS

Appka kreslí len región, ktorého obrys má (maps-core `AvalancheRegions`). Mimo
repozitára regiónov EAWS je dnes jediná výnimka `GE` na avalanche.ge (`elsewhere`).
Pre US, CA, NZ, JP a AR to tak nejde: ich polygóny sú v odpovedi s bulletinom
(US, NZ) alebo vôbec (JP, AR) a nesú iné kľúče.

Preto pipeline zverejní obrysy sama: nový krok v `collect.py` (alebo
`workers/avalanche/regions.py`) zapíše pri každom zdroji mimo EAWS súbor
`avalanche-regions/<súbor>_micro-regions.geojson.json` v tvare EAWS (`id`,
`start_date`, MultiPolygon), commitne ho len pri zmene a maps-core ho nájde cez
`elsewhere` s adresou na raw GitHub maptiles. Polygóny sa prevezmú zo služby;
JAN a CIAv nemajú žiadne, tie sa nakreslia raz ručne podľa ich mapy a ležia v repe.
Veľkosť: US má 16 812 bodov (319 kB), CA 169 kB, NZ 67 kB; appka ich riedi na 20 m.

### 3.3 Identifikátory regiónov

`<krajina>-<služba>-<zóna>`, aby `covers()` a vlastníctvo podľa `regions` fungovali
predponou: `US-NWAC-3030` (číslo prvku v `map-layer`), `CA-AVCAN-<8 znakov area.id>`
(`area.id` spája produkt s polygónom; `slug` je UUID, mená oblastí sa menia), `NZ-MSC-07`,
`JP-JAN-HAKUBA`, `AR-CIAV-01`. Súbor obrysov je `US`, `CA`, `NZ`, `JP`, `AR`.

### 3.4 Kedy beží

[`avalanche-bulletin.yml`](../.github/workflows/avalanche-bulletin.yml) beží v zime
hodinu po hodine 14:15 – 19:15 v Bratislave, v lete raz o 18:15. Severná Amerika
vydáva ráno svojho času (13 – 15 UTC, US) a večer pred (00 UTC, CA): beh o 16 UTC
ich chytí, bulletin platí 24 h. Južná pologuľa má zimu v našom lete, NZ vydáva
okolo 19 UTC, Bariloche ráno (11 – 13 UTC): letný beh o 16 UTC dá NZ bulletin
21 h starý. Návrh: v lete dva behy, 12 a 20 UTC (AWW-013C, zmena workflow).

### 3.5 Veľkosť `bulletin.json`

Dnes 1,9 MB, z toho SLF 133 a NVE 72 bulletinov. US pridá 91 bulletinov len so
stupňom a radou z `map-layer` (~1 kB; s pásmami a textami z `product/{id}` by to bolo
~4 kB), CA 24 po ~7 kB, NZ 13: spolu asi +0,3 MB, súbor ~2,2 MB. Appka ho sťahuje celý každých 30 min; ak prerastie
3 MB, rozdeliť ho podľa kontinentov (otázka v §6).

### 3.6 Zdroj stojí

`watch.py` dnes stráži API z outline. Pribudne: zdroj, ktorého najnovší bulletin
(alebo `UPD`, `update_time`) je v jeho sezóne starší než 7 dní, je v súhrne aj ako
`::warning::` „stojí od …“; zdroj mimo sezóny (404 na `latest`, oznam AEMET) je
`out-of-season`, nie `failed`. Sezóna je v configu zdroja (`season: ["11-01",
"05-31"]`), južná pologuľa ju má cez Nový rok naopak.

## 4. Kroky

Skupiny bežia za sebou, kroky v skupine naraz. Každý krok v maptiles prináša test
s fixture odpovede služby z dňa, keď vznikol.

**Skupina 1** – oprava dnešného a základ pre nové

| krok | čo | ako | PR |
|---|---|---|---|
| **AWW-001C** | outline dáva len živé jazyky a služby | `outline.py`: jazyk, ktorý na `latest` dá 404, kým iný odpovedá, vynechá (Aragón `de`, `it`, `ca`, `oc`: v sezóne 2025/26 ešte boli, teraz nie); mimo sezóny rozhodne najnovší deň roka cez `api:date`; služba bez odpovede za celý rok (AINEVA pre IT-25-SO-LI) do `unsupported` | #664 |
| **AWW-002C** | obrysy mimo EAWS z maptiles | `regions.py` píše `avalanche-regions/` (§3.2), najprv GE z avalanche.ge; maps-core `elsewhere` dostane `GE` aj šablónu pre maptiles; rikimaps posunie pin (build na Macu) | #668, #670 (workflow); maps-core #223; rikimaps #4434 |
| **AWW-003C** | stojaci a mimosezónny zdroj vidno | `season` v configu a schéme (schemas), `out-of-season` a „stojí od“ v `collect.py` a súhrne (§3.6); UA a IS nahlásené, ich nové API dohľadať | #669; schemas #89 |

**Skupina 2** – API služieb (po AWW-002C)

| krok | čo | ako | PR |
|---|---|---|---|
| **AWW-004C** | US: 91 zón avalanche.org | `nac-json` len z opísaného `map-layer`: bulletin bez pásiem a problémov s najvyšším stupňom dňa, platnosťou zo `start_date` a `end_date`, `travel_advice` ako text a odkazom na predpoveď centra; obrysy `US` z `map-layer`. Appka podľa príručky (§2.2): po `end_date` zónu nekreslí, `extreme` hrubým červeným obrysom. Pásma a problémy z neopísaného `product/{id}` až so súhlasom NAC (§6) | #671; schemas #90; maps-core #230 |
| **AWW-005C** | Kanada: 24 oblastí, en a fr | po písomnom súhlase (§6): `avcan-json` z `products` oboch jazykov na `avcan-services-api.prod.avalanche.ca`, `owner` ako poskytovateľ (Parks Canada, Kananaskis, Québec); obrysy `CA` z `areas` | |
| **AWW-006C** | Francúzsko: 35 masívov | kľúč `DPBRA` ako tajomstvo `METEOFRANCE_API_KEY` v repe, `bra-xml` (BRA XML: `RISQUE` po pásmach, `PENTE` expozície, texty), obrysy z EAWS `FR`; zdroj z `unsupported` von | |
| **AWW-007C** | Nový Zéland: 13 regiónov | `nzaa-json` z `/api/forecast/1` (všetky regióny naraz), pásma v metroch, `-3` vynechá; obrysy `NZ` z `/api/region` | #673 |

**Skupina 3** – stránky a sezóna juhu (po AWW-002C)

| krok | čo | ako | PR |
|---|---|---|---|
| **AWW-008C** | Japonsko: 6 oblastí JAN | `jan-html` v `pages.py`: posledný bulletin každej oblasti zo zoznamu, texty a problémy (expozície a pravdepodobnosť z mien obrázkov `_on`), stupeň je len na obrázku bulletinu, takže bulletin bez stupňa s obrázkom v
`bulletinPhotos` ako FMI (stupeň z farby obrázka až keď JAN potvrdí, že sa nemení); obrysy `JP` nakreslené ručne | |
| **AWW-009C** | Argentína: CIAv Bariloche | v júni overiť `www.avalanchas.com.ar/reporte/`, potom `ciav-html` ako TOPR | |
| **AWW-010C** | Austrália: MSC | v júni overiť, či správa nesie stupeň; ak áno `msc-html`, inak nie | |
| **AWW-011C** | India: DGRE | PDF stiahnuť v CI (z cloudu server spojenie zhodí), stupne po okresoch z farby tabuľky; obrysy okresov z OSM (`admin_level=5`) | |
| **AWW-013C** | letné behy pre juh | `avalanche-bulletin.yml`: v lete aj 12 a 20 UTC (§3.4); PR `workflow/` | #672 |

**Skupina 4** – appka

| krok | čo | ako | PR |
|---|---|---|---|
| **AWW-012M** | svet v appke | karta ukáže tri pásma z `customData.*.bands`; vrstva s ~650 regiónmi (EAWS 482 + 160) na celom svete bez zaseknutia; MapLibre aj Apple mapa na zariadení z `tools/pick-device.py` | |

## 5. Čo do plánu nejde

Služby so stupňom len pre areál strediska (Chibiny, Krasnaja Poľana, Niseko), výstrahy
slovami (BG, TR, KZ, KG, TJ, PK, AM, AZ) a krajiny bez služby (GR, Balkán, AF, IR, CN).
Výstrahu bez stupňa a regiónov appka nakresliť nevie; ak sa niektorá z nich stane
bulletinom, pridá sa ako ostatné.

## 6. Otázky

- **Povolenia** (skifahrer): Avalanche Canada chce písomný súhlas
  (`research@avalanche.ca`), bez neho AWW-005C nezačne. NAC (avalanche.org) dovolí
  `map-layer` podľa príručky; pásma a problémy z neopísaného `product/{id}` spýtať.
  NZ Mountain Safety Council a Avalanche Georgia licenciu nepíšu: spýtať pred
  AWW-007C a hneď pri Gruzínsku.
- **Kľúč Météo-France**: účet na `portail-api.meteofrance.fr` a predplatné „Données
  Publiques BRA“ (zadarmo) založí skifahrer, kľúč pôjde do tajomstiev repa.
- **Jeden súbor alebo viac**: rozhodnuté, po kontinentoch aj s obrysmi a týždennou
  pipeline obrysov: plán [`avalanche-continents.md`](avalanche-continents.md) (`AVK`).
- **IMO a Ukrajina**: IMO je na `gottvedur.is` (§1), jeho stupne slovom treba priradiť k EAWS; Ukrajina má nový feed `_attns-snigolav.json`, zatiaľ prázdny (§1).

## 7. Zdroje

- US: [Avalanche.org Public API Docs](https://github.com/NationalAvalancheCenter/Avalanche.org-Public-API-Docs)
- CA: [API docs](https://avalanche.ca/api-docs), [Data Sharing Policy](https://avalanche.ca/data-sharing-policy), [Terms of Use](https://avalanche.ca/terms-of-use)
- NZ: [NZ Avalanche Advisory](https://www.avalanche.net.nz/about-us/what-is-the-avalanche-advisory)
- JP: [JAN Avalanche Information](https://data.nadare.jp/avalanche_informations?locale=en), [Niseko Avalanche Info](https://niseko.nadare.info/)
- FR: [API Bulletin Avalanche, data.gouv.fr](https://www.data.gouv.fr/dataservices/api-bulletin-avalanche), [portail API Météo-France](https://portail-api.meteofrance.fr/web/fr/)
- IN: [DGRE bulletin z 2025-10-06](https://drdo.gov.in/drdo/sites/default/files/avalanche_warning_bulletin/DGRE_AWB_06-Oct-2025.pdf)
- AR: [Bariloche, Río Negro](https://www.rionegro.com.ar/sociedad/tres-muertos-en-una-avalancha-en-chile-el-unico-boletin-de-sudamerica-que-se-emite-en-bariloche-es-clave-para-prevenir-accidentes-4763848/), [Andes Avalanche Center](https://snowbrains.com/new-andes-avalanche-center-debuts-in-chile-and-argentina-bringing-crucial-forecasting-to-south-america/), [Andes Consciente](https://www.chilenieve.com/andes-consciente-lanza-el-primer-boletin-de-avalanchas-para-la-zona-central-de-chile/)
- AU: [Mountain Safety Collective](https://mountainsafetycollective.squarespace.com/australian-mountain-hazards)
- RU: [Snow Sense, lavínové prognózy v Rusku](https://snowsense.ru/lavinnyj-byulleten-vs-lavinnyj-prognoz-v-rossii/)
- KZ: [Kazhydromet](https://www.kazhydromet.kz/uploads/files/2047/file_en/693bd2ee1c00b7-2024-annual-snow-cover-bulletin.pdf); KG: [Kyrgyzhydromet, WMO](https://old.wmo.int/extranet/pages/prog/amp/pwsp/documents/1-3-3_MakhbubaKASYMOVA_KyrgyzRepublic.pdf)
- TR: [MGM, výstraha s lavínami](https://rhaajans.com/haber/27711054/meteorolojiden-kuvvetli-yagis-ruzgar-ve-cig-tehlikesi-uyarisi)
- BG: [BTA](https://www.bta.bg/en/news/sport/1070321-avalanche-risk-rises-in-mountains-amid-high-temperatures); Balkán: [Ski Touring Kosovo](https://skitouringkosovo.com/); GR: [WFY24](https://www.wfy24.com/en/article/avalanches-greece-mountain-safety)
- PK: [Arab News](https://www.arabnews.pk/node/2630580/pakistan)
- EAWS: [GA 2025](https://www.avalanches.org/wp-content/uploads/2025/07/Summary_EAWS_GA_2025.pdf)
