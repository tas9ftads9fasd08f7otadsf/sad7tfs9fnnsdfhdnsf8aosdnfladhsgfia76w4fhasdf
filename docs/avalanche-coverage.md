# LiDAR and aerial photos for every avalanche region

Which of the 953 regions in the bulletins (`avalanche/*/regions.geojson.json`, January 2027) our
Drive sources cover, and what is open for the rest: terrain, summer photos and winter photos.
Terrain sources beyond this page: `avalanche-lidar.md`, `italy-lidar.md`.

## How it was measured

Each region's outline was intersected with the cells and blocks that `workers/drive/sources.py`
lists, in an equal-area projection (EPSG:6933). Sources that cover a whole country (Austria,
Czechia, Switzerland with Liechtenstein, Slovakia, New Zealand's sheets) count as 100 %. The share
is of the region's area that lies in a cell on Drive, not of pixels with data: Canada's HRDEM and
the US 3DEP mosaic have holes inside their cells, and `avalanche-lidar.md` has their real share.

## Where we stand

| Country or region | Regions | km² | LiDAR on Drive | Aerial on Drive | Winter photos |
|---|--:|--:|--:|--:|---|
| Austria | 156 | 64 399 | 100 % | 100 % | Vorarlberg WMS, 20 cm, 2024–25 |
| Switzerland, Liechtenstein | 149 | 43 764 | 100 % | 100 % | Liechtenstein's valleys only |
| France | 70 | 66 796 | 100 % | 100 % | none open |
| Slovakia | 8 | 3 180 | 100 % | 100 %, three cycles | none |
| Czechia | 2 | 2 562 | 100 % | 100 % | none |
| Italy, Trentino and South Tyrol | 50 | 14 453 | 100 % | 68 %, South Tyrol only | none found |
| Italy, Veneto | 8 | 5 709 | 88 % | 17 % | none |
| Italy, Lombardia | 13 | 7 879 | 22 % | 4 % | none |
| Italy, Friuli Venezia Giulia | 7 | 3 897 | 11 % | 0 % | none |
| Italy, Piemonte | 14 | 10 224 | 0 % | 0 % | 2023 flight of 3–5 March |
| Italy, Valle d'Aosta | 26 | 3 271 | 0 % | 0 % | none |
| Italy, the rest (MeteoMont, Apennines) | 52 | 113 256 | 5 % | 1 % | none |
| Germany, Bavaria | 10 | 4 534 | 100 % | 0 % | none |
| Poland | 7 | 1 011 | 100 % | unknown, its check failed | none |
| Norway | 24 | 161 004 | 98 %, not Svalbard | 0 % | none open |
| Spain | 38 | 10 776 | 0 % | 0 % | none |
| Andorra | 3 | 525 | 0 % | 0 % | none |
| Slovenia | 16 | 16 751 | 0 % | 0 % | none |
| Sweden | 7 | 18 810 | 0 % | 0 % | none |
| Finland | 6 | 5 206 | 0 % | 0 % | none |
| Scotland | 6 | 2 944 | 0 % | 0 % | none |
| Iceland | 4 | 5 643 | 0 % | 0 % | none |
| Romania | 7 | 11 478 | 0 % | 0 % | none |
| Ukraine | 13 | 19 994 | 0 % | 0 % | none |
| Georgia | 1 | 211 | 0 % | 0 % | none |
| Japan | 6 | 5 198 | 0 % | 0 % | unknown |
| New Zealand | 13 | 20 542 | 100 % | 0 % | none |
| Canada | 123 | 387 874 | 57 % of the area in cells | 0 % | none |
| USA, lower 48 | 98 | 312 356 | 99 % of the area in cells | 0 % | none |
| USA, Alaska | 16 | 9 403 | 0 % | 0 % | none |

## What is open for the gaps

Open means a worker can fetch it unattended under a licence that lets us publish tiles; key means
a free account or key first; closed means view only, paid or on request.

### Aerial photos

| Area | Product | Pixel | Licence | Fetch | Verdict |
|---|---|---|---|---|---|
| Bavaria | LDBV DOP20 RGB, 2024 and 2025 flights | 20 cm | CC BY 4.0 | OpenData portal (`pn=dop20rg`), like the DGM1 metalink; WMS `geoservices.bayern.de/od/wms/dop/v1/dop20` | **open, next** |
| New Zealand | LINZ aerial imagery | 7.5–30 cm | CC BY 4.0 | public S3 `nz-imagery`, COG | **open, next** |
| USA, lower 48 | USDA NAIP | 60 cm | public domain | AWS `naip-*` (Esri COG), Planetary Computer STAC | **open** |
| Spain | IGN PNOA máxima actualidad | 25 cm | CC BY 4.0 (© scne.es) | CNIG download (ECW), WMS/WMTS | **open** |
| Catalonia, Aran | ICGC territorial orthophoto 2024 | 25 cm | CC BY 4.0 | WMS, COG | **open** |
| Slovenia | GURS DOF025 | 25 cm | CC BY 4.0 | e-Geodetski podatki | open, download to try from a runner |
| Valle d'Aosta | Ortofoto 2024 | — | CC BY 4.0 | Geoportale SCT | open, download to find |
| Finland | NLS orthophotos | 50 cm | CC BY 4.0 | file service, API key | key |
| Sweden | Lantmäteriet Ortofoto Nedladdning | 16–25 cm | CC BY 4.0 as high-value data | STAC `api.lantmateriet.se/stac-bild`, account and order | key |
| Alberta | Base Features orthophoto | — | OGL Alberta | Altalis open data | open, the Rockies to check |
| Piemonte | Ortofoto 2023 | — | to check | WMS | licence first |
| Friuli Venezia Giulia | True ortofoto 2017–2020 | — | open by regional law 7/2014 | Eagle.fvg, WMS | licence to confirm |
| Japan | GSI seamless photo tiles | ~0.3–1 m | free with credit | XYZ tiles `cyberjapandata.gsi.go.jp` | open for tiles, not for files |
| Iceland | Orthomosaics 1945–1994 | — | LMÍ free-data licence | loftmyndasja | historical only |
| Norway | Norge i bilder | 10–25 cm | Norge digitalt | WMS/WMTS | closed |
| Lombardia, Veneto | AGEA 2018–2021 | 20 cm | copyright, sub-licence on request | WMS | closed |
| British Columbia | BC orthophotos | — | Crown copyright | store | closed |
| Scotland | APGB | 12.5–25 cm | public-sector licence | WMS | closed |
| Romania | ANCPI ortofotoplan | 50 cm | paid | geoportal | closed |
| Alaska | SDMI SPOT-5 mosaic; DGGS photogrammetry | 2.5 m; local | open end-user licence | Skyhub | satellite only |
| Andorra, Ukraine, Georgia | none found | — | — | — | — |
| Anywhere | Sentinel-2 cloudless (EOX) | 10 m | CC BY 4.0 | s2maps.eu | fallback |

### LiDAR still missing

Unchanged since `avalanche-lidar.md`: Spain (CNIG MDT02 by form, ICGC 1 m not reached from the
cloud), Slovenia (ARSO refused the cloud), Sweden and Finland (key), Scotland (patchy), Romania
(two zones), Japan (partial 1 m), Iceland (satellite only), Andorra, Ukraine and Georgia (nothing
open). Italy's other Alpine regions are in `italy-lidar.md`: Friuli Venezia Giulia and Valle
d'Aosta by hand, Piemonte and Lombardia at 5 m. New here: Alaska's 16 regions have no cells yet,
where 3DEP has 1 m in parts and the IfSAR 5 m DTM statewide (public domain); and NO-3003
(Svalbard) lies outside DTM1.

### Winter photos

No national mapping agency with avalanche regions publishes a winter orthophoto of its mountains.
What exists:

- **Vorarlberg** (VoGIS WMS `i_luftbilder_r_wms.map`, EPSG:31254): true-colour winter mosaics at
  20 cm from 2024–25 (`wi2024-25_20cm`), 2015, 2009 and 2005–11. Vorarlberg's data are usually
  CC BY 4.0 on data.gv.at; this layer's own licence is to confirm before an import.
- **Liechtenstein** 2022 and 2025 (opendata.swiss, 10 cm): the valleys flown in winter, the Alps
  in summer.
- **Piemonte** 2023: flown on 3–5 March, so the high ground may show snow; licence to check.
- **Sentinel-2** L2A scenes (Copernicus, free) can be mosaicked for January to March at 10 m
  anywhere; EOX's yearly cloudless layers are summer composites.
- Research data only: SLF's snow-depth flights (Switzerland, 0.5 m, peak winter) are depth maps,
  not photos.

## Next

1. Aerial for the open ones, each a source like the others: Bavaria DOP20, New Zealand, the US
   (NAIP over the 234 cells), Spain and Catalonia (PNOA, ICGC), Slovenia, Valle d'Aosta.
2. Vorarlberg's 2024–25 winter mosaic as the first `aerial_winter` source, once its licence is
   confirmed.
3. Keys to ask for: Finland (NLS), Sweden (Lantmäteriet), for both LiDAR and photos.
4. Alaska LiDAR: 3DEP 1 m where flown, IfSAR 5 m elsewhere.
5. A winter Sentinel-2 mosaic for the regions no one photographs in winter.

## Sources

- Bavaria DOP20: [OpenData](https://geodaten.bayern.de/opengeodata/OpenDataDetail.html?pn=dop20rg),
  [newsletter 2026/02](https://geodaten.bayern.de/odd/m/3/pdf/newsletter_archiv/2026_02.pdf)
- New Zealand: [nz-imagery on AWS](https://registry.opendata.aws/nz-imagery/)
- NAIP: [NAIP on AWS](https://registry.opendata.aws/naip/),
  [Planetary Computer](https://planetarycomputer.microsoft.com/api/stac/v1/collections/naip)
- Spain: [IGN licence](https://www.ign.es/resources/licencia/Condiciones_licenciaUso_IGN.pdf),
  [PNOA 2024](https://datos.gob.es/en/catalogo/e0dat0002-ortofotos-pnoa-anual-de-2024-maxima-actualidad),
  [ICGC territorial orthophoto](https://www.icgc.cat/en/Geoinformation-and-Maps/Data-and-products/Image/Territorial-Orthophoto)
- Slovenia: [e-Prostor terms](https://www.e-prostor.gov.si/fileadmin/struktura/EGP/General_terms.pdf)
- Valle d'Aosta: [Ortofoto 2024 licence](https://sct-outil.regione.vda.it/SCTProfessional/static/pdf/CC_BY_Ortofoto_2024.pdf)
- Finland: [NLS open data licence](https://www.maanmittauslaitos.fi/en/opendata-licence-cc40)
- Sweden: [Lantmäteriet orthophoto](https://lantmateriet.se/en/geodata/geodata-products/product-list/orthophoto),
  [STAC guide](https://www.lantmateriet.se/contentassets/6b85c93c6954407e855c896da5a415f2/guide_radiant_earth_ortofoto.pdf)
- Alberta: [Open Government Licence](https://open.alberta.ca/licence)
- Piemonte, Lombardia: [Piemonte 2023](https://inspire-geoportal.ec.europa.eu/srv/api/records/r_piemon:c23217ce-411c-4f10-99be-149147d7852f),
  [Lombardia archive](https://www.regione.lombardia.it/ambiente-e-territorio/infrastruttura-dati-territoriali-idt/consultazione-e-distribuzione-delle-foto-aeree-e-dei-rilievi-lidar)
- Veneto: [orthophoto access](https://www.regione.veneto.it/web/ambiente-e-territorio/ortofoto)
- Friuli Venezia Giulia: [true orthophoto metadata](https://inspire-geoportal.ec.europa.eu/srv/api/records/r_friuve:m10854-cc-i11643)
- Japan: [GSI content terms](https://www.gsi.go.jp/kikakuchousei/kikakuchousei40182.html)
- Iceland: [free-data licence](https://www.lmi.is/is/moya/page/licence-for-national-land-survey-of-iceland-free-data)
- Norway: [Norge i bilder](https://data.norge.no/en/data-services/cdba40c2-41e3-3d97-9357-209eb2555743)
- British Columbia: [orthophotos](https://www2.gov.bc.ca/gov/content/data/geographic-data-services/digital-imagery/orthophotos)
- Scotland: [APGB](https://marine.gov.scot/copyright/apgb-aerial-photography-great-britain)
- Romania: [ANCPI orthophoto metadata](https://inspire-geoportal.ec.europa.eu/srv/api/records/1623228948931r5372581473647313)
- Alaska: [DGGS imagery portal](https://dggs.alaska.gov/webpubs/dggs/ago/documents/2022AGC_GISDay/Day_2-3_Andrew_Herbst_Imagery_portal.pdf)
- Vorarlberg: [VoGIS layers](https://wiki.openstreetmap.org/wiki/Austria/vogis); the WMS capabilities list
  `Echtfarben_Winter_Mosaik_2024-25_20cm`
- Liechtenstein: [Orthophoto 2022](https://opendata.swiss/en/dataset/orthophoto-liechtenstein-2022)
- Sentinel-2 cloudless: [EOX](https://eox.at/2017/03/sentinel-2-cloudless/)
