# Lavínové bulletiny a obrysy po kontinentoch `AVK`

Code: AVK
Status: otvorený

Lavínová vrstva má byť ako mapy: používateľ si vyberie pokrytie po kontinentoch (len
Európu, Európu a Severnú Ameriku, …) a stiahne len ich bulletiny a obrysy. Pipeline preto
zverejní bulletin a obrysy zvlášť pre každý kontinent, na ktorom aspoň jedna služba vydáva
lavínový bulletin, a obrysy všetkých služieb (EAWS aj mimo neho) zlúči a obnovuje raz
týždenne. Nadväzuje na [`avalanche-worldwide.md`](avalanche-worldwide.md) (`AWW`) a odpovedá
na jeho otázku „jeden súbor alebo viac“ (§6). Čísla overené 2026-12-11.

## 1. Dnes

- **Bulletiny**: denný beh [`avalanche-bulletin.yml`](../.github/workflows/avalanche-bulletin.yml)
  píše jeden `bulletin.json` v koreni repa, 2,6 MB a 267 bulletinov (2026-12-10), z toho
  Európa 266 a 2,54 MB. US (#671) a NZ (#673) pridajú asi 0,1 MB. Appka ho sťahuje celý
  každých 30 min (maps-core `AvalancheReading.bulletinFile`).
- **Obrysy**: appka ich berie z dvoch miest. EAWS z `regions.avalanches.org/micro-regions/
  {file}_micro-regions.geojson.json` (38 súborov, 885 prvkov aj s históriou, 18 MB, licencia
  CC0), zoznam súborov drží maps-core `AvalancheRegions.files` (`tools/eaws_regions.py` ho
  porovná s GitLabom). GE, US a NZ z maptiles `avalanche-regions/` (`regions.py`, zapisuje
  ich denný beh), v maps-core vymenované v `AvalancheRegions.elsewhere`.
- **Appka**: vstavaná vrstva *Avalanche bulletin* (`BuiltInKind.avalanche`,
  `AvalancheReading.builtInLayer()`) je jedna pre celý svet. Kontinenty už pozná:
  `Continent` v maps-core (`europe`, `asia`, `africa`, `north-america`, `south-america`,
  `oceania`, `antarctica`, krajiny po ISO kódoch; Rusko je Európa, Turecko a Gruzínsko Ázia)
  a pokrytie máp ich vyberá (`MapCoverage.continents`, item 2306).

## 2. Cieľ

1. Obrysy všetkých poskytovateľov (EAWS, US, NZ, GE, neskôr CA, JP, …) v jednom zozname,
   rozdelené po kontinentoch, obnovované týždenne a commitnuté len pri zmene.
2. Bulletiny rozdelené po tých istých kontinentoch.
3. Kontinent je v ponuke, len keď v ňom aspoň jedna služba bulletin vydáva.
4. V appke pri pridaní lavínovej vrstvy (aj pri jej úprave) výber pokrytia po kontinentoch
   ako pri mapách; appka sťahuje len vybrané kontinenty.

## 3. Návrh

### 3.1 Kontinent regiónu

Kontinent určí krajina regiónu: prvé dve písmená jeho id (`AT-07` → AT, `US-NWAC-3030` → US,
`IT-MeteoMont` → IT, `GE-MM-01` → GE). Krajinu na kontinent priradí tabuľka
`config/continents.json` s kľúčmi a krajinami presne ako maps-core `Continent`; test v maptiles
ju porovná s fixture `Continent.swift`, ktorú pri zmene obnoví PR v oboch repách. Gruzínsko je
teda Ázia, Island a Ukrajina Európa. Región s neznámou krajinou je chyba behu (`::error::`),
nie tichý výpadok.

Dnes: **Európa** (EAWS, UA, IS, GB …), **Ázia** (GE; JP AWW-008C, IN AWW-011C),
**Severná Amerika** (US; CA AWW-005C), **Oceánia** (NZ; AU AWW-010C). Južná Amerika pribudne
s AWW-009C, Afrika nemá žiadnu službu.

### 3.2 Čo sa zverejní

Všetko pod jedným priečinkom `avalanche/` v maptiles, čítané cez raw GitHub ako dnes:

```
avalanche/index.json                       zoznam kontinentov, obnoví ho týždenný beh
avalanche/<kontinent>/regions.geojson.json obrysy kontinentu (týždenne)
avalanche/<kontinent>/bulletin.json        bulletiny kontinentu (denne)
```

- **`index.json`** (`version: 1`, `generatedAt`): pri každom kontinente s aspoň jedným
  zdrojom v configu jeho kľúč, krajiny so službou, poskytovatelia (meno, web, licencia),
  počet regiónov a pre `regions.geojson.json` veľkosť a sha256. Appka z neho vie, čo ponúknuť,
  a obrysy stiahne znova, len keď sa sha256 zmení. Kontinent bez služby v ňom nie je.
- **`regions.geojson.json`**: tvar EAWS (`id`, `start_date`, `end_date`, MultiPolygon), čo
  maps-core už číta (`AvalancheRegions.outlines`). Zriedené na 0,0002° (~20 m, ako appka
  riedi tak či tak) so zachovaním topológie, súradnice na 5 miest; vynechá prvky, ktorých
  `end_date` je staršie ako rok (bulletiny staršie ako 2 dni appka nedostane). Overené na
  dnešných dátach: Európa 644 regiónov, 3,9 MB (1,1 MB gzip, raw GitHub posiela gzip),
  Severná Amerika 92, 0,22 MB, Oceánia 13, 0,04 MB, Ázia 1, 0,02 MB. Jeden prvok na riadok,
  zoradené podľa `id` a `start_date`, aby zmena regiónu bola malý diff.
- **`bulletin.json`**: tá istá schéma v1 ako dnes, len bulletiny a zdroje kontinentu, s novým
  `continent`. Bulletin ide na kontinent podľa svojich regiónov (bulletin s regiónmi na dvoch
  kontinentoch, dnes žiadny, ide do oboch). Európa ~2,5 MB, ostatné desiatky kB.

Starý `bulletin.json` v koreni a `avalanche-regions/*_micro-regions.geojson.json` zostanú,
kým vydaná appka číta nové (AVK-006C ich zmaže).

### 3.3 Týždenná pipeline obrysov

Nový workflow `avalanche-regions.yml` (`Dáta · lavínové regióny`): v pondelok 03:17 UTC a
ručne, s `concurrency` spoločnou s denným behom, aby sa ich commity nebili.

1. EAWS: jedna požiadavka na archív priečinka `public/micro-regions` z GitLabu
   (`/-/archive/master/…tar.gz?path=public/micro-regions`, 6 MB); po jednom súbore GitLab po
   ~30 požiadavkách vracia „Rate limit exceeded“ (overené).
2. Služby mimo EAWS: dnešné `OUTLINES` z `regions.py` (GE, US, NZ, ďalšie z AWW) a ručne
   nakreslené obrysy, ktoré ležia v repe (JP, AR podľa AWW §3.2). Ich história ostáva ako
   dnes: prekreslený región dostane `end_date`, nový `start_date`.
3. Zlúčenie: každý prvok na svoj kontinent (§3.1). Ak dva zdroje dajú to isté `id`, vyhrá
   vlastný obrys služby pred EAWS a beh to napíše ako `::warning::`.
4. Kontrola: kontinent, ktorému oproti commitnutej verzii ubudne viac ako 10 % aktuálnych
   regiónov, sa nezapíše (`::error::`), aby výpadok zdroja nezmazal regióny appke.
5. Zápis a commit len pri zmene; súhrn behu ukáže po kontinentoch regióny, pridané,
   ukončené a veľkosť.

Denný beh `regions.py` už nevolá; píše len bulletiny (§3.4).

### 3.4 Bulletiny po kontinentoch

`collect.py` po zostavení dnešnej zbierky zapíše aj `avalanche/<kontinent>/bulletin.json`
pre každý kontinent z `index.json`; kontinent bez bulletinu (mimo sezóny) dostane súbor so
zdrojmi a prázdnym zoznamom, nie žiadny, aby appka videla „dnes nič“ a nie chybu. `watch.py`,
`staleSince` a súhrn behu ostávajú, súhrn len pribudne po kontinentoch.

### 3.5 Appka

- **maps-core** (AVK-004C): `AvalancheReading` dostane `continents: [String]?` (kľúče
  `Continent`). Vstavaná vrstva číta `avalanche/{continent}/bulletin.json` každého
  vybraného kontinentu a zlúči ich; obrysy berie len z `avalanche/{continent}/
  regions.geojson.json` podľa sha256 z `index.json`. Zoznam `AvalancheRegions.files`,
  `elsewhere` a `tools/eaws_regions.py` odídu; vlastná (nie vstavaná) vrstva s vlastnou
  šablónou `outlines` číta ďalej po súboroch ako dnes. Migrácia: existujúca vstavaná vrstva
  (adresa `bulletinFile`) dostane všetky kontinenty z indexu, teda vidí to isté čo dnes.
- **rikimaps** (AVK-005M): pri pridaní vrstvy *Avalanche bulletin* a v jej úprave výber
  pokrytia ako pri mapách (riadky kontinentov s ikonou `Continent.symbol`), ponúkne len
  kontinenty z `index.json`, predvolene ten, kde je používateľ (inak Európa). Popis vrstvy
  ukáže veľkosť vybraných kontinentov. Kliknutie na región mimo vybraných nič nekreslí.

### 3.6 Schémy

`skifahrer/schemas`: nový `avalanche-index.schema.json` (§3.2), `avalanche-bulletin.schema.json`
dostane voliteľný `continent` (enum kľúčov `Continent`), mapson vrstvy `avalanche.continents`.

## 4. Kroky

Skupiny bežia za sebou, kroky v skupine naraz. Každý krok v maptiles prináša testy s fixture
odpovedí z dňa, keď vznikol (EAWS archív zúžený na pár súborov).

**Skupina 1** – pipeline v maptiles

| krok | čo | ako | PR |
|---|---|---|---|
| **AVK-001C** | obrysy po kontinentoch | `config/continents.json` a test proti `Continent.swift`; `regions.py` číta archív EAWS a `OUTLINES`, zlúči, zriedi, píše `avalanche/<kontinent>/regions.geojson.json` a `avalanche/index.json` (§3.2, §3.3); schemas: `avalanche-index.schema.json` | |
| **AVK-002C** | bulletiny po kontinentoch | `collect.py` píše aj `avalanche/<kontinent>/bulletin.json` s `continent` (§3.4); `bulletin.json` ostáva; schemas: `continent` | |
| **AVK-003C** | týždenný beh | `avalanche-regions.yml` v pondelok 03:17 UTC, denný beh bez `regions.py`, spoločná `concurrency` (§3.3); PR `workflow/`, po AVK-001C | |

**Skupina 2** – appka

| krok | čo | ako | PR |
|---|---|---|---|
| **AVK-004C** | maps-core číta kontinenty | `AvalancheReading.continents`, `index.json`, adresy po kontinentoch, obrysy len z maptiles podľa sha256, migrácia vstavanej vrstvy; preč `files`, `elsewhere`, `eaws_regions.py` (§3.5); schemas: mapson `avalanche.continents` | |
| **AVK-005M** | výber pokrytia v appke | Add layer a úprava vrstvy: kontinenty z indexu ako pri mapách, predvolený podľa polohy; pin maps-core; UI testy na MapLibre aj Apple mape; spolu s AWW-012M (svet v appke) | |

**Skupina 3** – upratanie, keď je appka vydaná (povie skifahrer)

| krok | čo | ako | PR |
|---|---|---|---|
| **AVK-006C** | staré súbory preč | `bulletin.json` v koreni a `avalanche-regions/` zmazať, `collect.py` a test bez nich | |

## 5. Otázky

- **Predvolené pokrytie** (skifahrer): nová vrstva podľa polohy (inak Európa) a existujúca
  migrovaná na všetky kontinenty, ako navrhuje §3.5, alebo inak?
- **História obrysov**: stačí rok ukončených regiónov (§3.2), alebo appka potrebuje staršie?
- **Kód AVK**: overený v rikimaps, maptiles, maps-core a schemas; ferrostar, maplibre-native,
  mapicons, traffic-signs a mapeditor-fe táto session čítať nevie.
