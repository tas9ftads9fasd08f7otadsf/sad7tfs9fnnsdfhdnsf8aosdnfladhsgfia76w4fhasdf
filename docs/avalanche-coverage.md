# LiDAR and aerial photos for every avalanche region

Which of the 953 regions in the bulletins (`avalanche/*/regions.geojson.json`, January 2027) our
Drive sources cover, and what is open for the rest: terrain, summer photos and winter photos.
Terrain sources beyond this page: `avalanche-lidar.md`, `italy-lidar.md`.
What lies on Drive today, source by source: `drive-status.md`.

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

### Europe, searched in each country's language (January 2027)

What the national and regional portals say of themselves, in Italian, Spanish and Catalan,
Slovenian, Norwegian, Swedish, Finnish, Icelandic, Romanian, Ukrainian, Polish and Georgian
sources. *Reached* is whether this container got an answer from the server.

| Area | Terrain | Photos | Licence | Reached | Verdict |
|---|---|---|---|---|---|
| Bavaria | — | DOP20 RGB, metalink per district: `geodaten.bayern.de/odd/a/dop20/meta/metalink/091.meta4` (Oberbayern), `097` (Schwaben) | CC BY 4.0 | yes | **photos next**, as the DGM1 |
| Sweden | Markhöjdmodell 1 m, COG, STAC `stac-hojd`, now 10 × 10 km files; licence fee 0 kr | Ortofoto, STAC `stac-bild`, files under `dl1.lantmateriet.se/bild/data/orto` | CC BY 4.0 (high-value data) | STAC yes, files need access | **key**: order access once on Geotorget |
| Finland | Korkeusmalli 2 m, OGC API Processes `avoin-paikkatieto.maanmittauslaitos.fi/tiedostopalvelu/ogcproc/v1/` | Ortokuvat, WCS `avoin-karttakuva…/ortokuvat-ja-korkeusmallit/wcs/v2` | CC BY 4.0 | 401 without key | **key**: a free API key |
| Scotland | LiDAR phases 1–6 and the Scottish Land LiDAR Programme 2025–27, 50 cm DTM COGs on public S3 `srsp-open-data` (eu-west-2) | APGB, public sector only | OGL v3 (phase 2 LAZ non-commercial) | yes | open, but **0 %** of the six regions yet; the programme has ~5 900 km² so far |
| Slovenia | ARSO DMR1, 1 km tiles, version 2022; 2023–25 flights shown as relief only | GURS DOF 2023 | CC BY 4.0 (GURS); ARSO's own unclear | `gis.arso.gov.si` 403 | a runner to try |
| Catalonia, Aran | ICGC MET 1 m from the 2021–23 LiDAR, one COG per resolution (~90 GB) on `datacloud.icgc.cat` | territorial orthophoto 2024, 25 cm | CC BY 4.0 | no answer | a runner to try |
| Spain, rest | CNIG MDT02 (2nd coverage, incomplete), web download only; Navarra MDT 2 m 2024 (IDENA) | PNOA 25 cm, CNIG | CC BY 4.0 | — | manual for CNIG; Navarra open |
| Valle d'Aosta | ministry's 1 m DTM of river corridors (2008–10), WMS, TIFF | Ortofoto 2024, whole region, download app `geoportale.regione.vda.it/download/ortofoto/` | CC BY 4.0 | — | photos open; terrain corridors only |
| Piemonte, Lombardia, Veneto, Abruzzo | ministry's PST 1 m DTM (2008–10), river corridors and the Dolomites (2010), WMS and TIFF; regional DTM 5–20 m | Piemonte 2023 (March flight), the rest AGEA under copyright | CC BY 4.0 (ministry) | — | corridors only; no whole-region LiDAR |
| Friuli Venezia Giulia | LIDAR RAFVG 2017–20, DTM 0.5 m, ASCII grids in RDN2008/TM33 via Eagle.fvg | true orthophoto 2017–20, 10 cm | IODL 2.0 (some say CC BY 4.0) | — | open, by hand: no bulk link |
| Norway | image-matched surface models from 2020, free on høydedata.no | Norge i bilder: download for Norge digitalt members only | Norge digitalt | — | photos closed |
| Svalbard (NO-3003) | NPI Svalbard DTM 5 m (Bjørnøya 2 m), GeoTIFF | NPI orthophoto WMTS | DTM open (CC BY 4.0 like DTM 20); photos CC BY-NC 4.0 | — | **terrain open**; photos non-commercial |
| Poland | — | GUGiK ortofotomapa, free for any use; WCS at most 10 km² a request | free, any use | index timed out | open, check again |
| Iceland | ÍslandsDEM 2 m (from ArcticDEM, not LiDAR), tiles ~18 × 100 km | orthomosaics 1974, 1994–2000; newer ones from Loftmyndir ehf (commercial) | CC BY 4.0 (DEM); open (old photos) | — | 2 m terrain open; photos old |
| Romania | LAKI III in parts | ANCPI orthophoto 20 lei/km², public access limited | paid | — | closed |
| Ukraine | nothing open | 2012 orthophoto on the public cadastral map, view only | — | — | none |
| Georgia | NAPR DTM listed, no download found | NAPR orthophoto tiles (`ORTHO_GEORGIA_4`), open by law on the National Geoportal | open by law | — | photos as tiles; ask NAPR for files |
| Andorra | nothing found | nothing found | — | — | ask the Govern |

From a GitHub runner (`Probe · LiDAR and aerial sources from CI`, 2 January 2027) answered what this
container could not: Valle d'Aosta's orthophoto download, Piemonte's geoportal, CNIG's download
centre and ICGC's download viewer. Still no answer from a runner either: Navarra's file server,
`datacloud.icgc.cat`, Eagle.fvg and IRDAT (no connection), ARSO and e-Prostor (403), GUGiK's
orthophoto index (no connection), Andorra (503); ANCPI's geoportal is being rebuilt. Those want a
machine in the country, or the owner's help. Svalbard's terrain is an open directory reached from
here: `publicdatasets.data.npolar.no/kartdata/S0_Terrengmodell/` (regional 2–5 m models in
`Delmodell/`, 20 and 50 m mosaics in `Mosaikk/`).

No winter orthophoto turned up in Italy, Norway, Sweden, Poland, Bavaria or the other Austrian
states; the searches found summer and spring flights only.

### Winter photos

No national mapping agency with avalanche regions publishes a winter orthophoto of its mountains.
What exists:

- **Vorarlberg** (VoGIS WMS `i_luftbilder_r_wms.map`, EPSG:31254): true-colour winter mosaics at
  20 cm from 2024–25 (`wi2024-25_20cm`), 2015, 2009 and 2005–11. Vorarlberg's data are usually
  CC BY 4.0 on data.gv.at; this layer's own licence is to confirm before an import.
- **Liechtenstein** 2022 and 2025 (opendata.swiss, 10 cm): the valleys flown in winter, the Alps
  in summer.
- **Navarra** (ES-NA): *Ortofoto básica color vuelo invierno 2019*, flown in February and March
  2019, 25 cm, CC BY 4.0, TIFF sheets on `filescartografia.navarra.es/3_ORTOFOTOGRAFIA/`
  (not reached from this container; a runner to try).
- **Piemonte** 2023: flown on 3–5 March, so the high ground may show snow; licence to check.
- **Sentinel-2** L2A scenes (Copernicus, free) can be mosaicked for January to March at 10 m
  anywhere; EOX's yearly cloudless layers are summer composites.
- Research data only: SLF's snow-depth flights (Switzerland, 0.5 m, peak winter) are depth maps,
  not photos.

## Next

1. Aerial for the open ones, each a source like the others: Bavaria DOP20, New Zealand, the US
   (NAIP over the 234 cells), Spain and Catalonia (PNOA, ICGC), Slovenia, Valle d'Aosta, Poland.
2. Vorarlberg's 2024–25 winter mosaic as the first `aerial_winter` source, once its licence is
   confirmed, and Navarra's 2019 winter flight.
3. Keys to ask for: Finland (NLS API key), Sweden (access on Geotorget), for LiDAR and photos.
4. Terrain open now: Svalbard DTM 5 m, Iceland's 2 m ÍslandsDEM, Friuli Venezia Giulia's 0.5 m
   (by hand); Catalonia and Slovenia from a runner, since this container is refused.
5. Scotland: watch `srsp-open-data` as the 2025–27 programme reaches the Highlands.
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
- Europe, in their own languages:
  [Lantmäteriet Markhöjdmodell](https://geotorget.lantmateriet.se/geodataprodukter/markhojdmodell-nedladdning-api),
  [its 2026 change](https://www.lantmateriet.se/sv/geodata/vara-produkter/Produktnyheter/Geografisk-information/markhojdmodell-nedladdning-utokas-med-mer-innehall/),
  [NLS Korkeusmalli 2 m](https://www.maanmittauslaitos.fi/en/maps-and-spatial-data/datasets-and-interfaces/product-descriptions/elevation-model-2-m),
  [NLS file service](https://www.maanmittauslaitos.fi/paikkatiedon-tiedostopalvelu),
  [Scottish LiDAR on AWS](https://github.com/awslabs/open-data-registry/blob/main/datasets/scottish-lidar.yaml),
  [Scottish Land LiDAR Programme](https://www.data.gov.uk/dataset/3b97cedc-bd0e-4602-bf6a-dadae3c5b54d/scottish-land-lidar-programme-2025-capture-dtm),
  [ARSO LiDAR](https://community.openstreetmap.org/t/dem-data-for-slovenia/95475),
  [ICGC downloads](https://visors.icgc.cat/appdownloads/),
  [PNOA-LiDAR products](https://pnoa.ign.es/pnoa-lidar/productos-a-descarga),
  [Navarra winter 2019](https://datosabiertos.navarra.es/dataset/spasitnaortofoto_5000_2019-xml),
  [Valle d'Aosta orthophotos](https://geoportale.regione.vda.it/download/ortofoto/),
  [Piemonte 1 m DTM](https://inspire-geoportal.ec.europa.eu/srv/api/records/m_amte:299FN3:a64cc56f-5352-4597-94a2-2ae9b3518842),
  [Lombardia 1 m DTM](https://data.europa.eu/data/datasets/m_amte-299fn3-a3f06f3f-fa53-4d09-99cb-760d7a473b29?locale=en),
  [Veneto, Dolomites 1 m DTM](https://data.europa.eu/data/datasets/m_amte-299fn3-0582921f-0004-4867-c593-46ea3ce12799?locale=en),
  [FVG LiDAR 0.5 m](https://irdat.regione.fvg.it/consultatore-dati-ambientali-territoriali/detail/irdat/dataset/11826),
  [Kartverket Norge i bilder](https://www.kartverket.no/en/about-kartverket/nyheter/geodataarbeid/2026/juli/norge-i-bilder-er-oppgradert),
  [Svalbard DTM 5](https://data.norge.no/en/datasets/4d62e5e6-f44a-4cb7-ad19-204398f528ad/svalbard-dtm-5),
  [NPI terms](https://geodata.npolar.no/bruksvilkar),
  [GUGiK ortofotomapa](https://www.geoportal.gov.pl/pl/dane/ortofotomapa),
  [ÍslandsDEM](https://gatt.lmi.is/geonetwork/srv/api/records/9534cc67-1293-4677-a185-2de87fcb5670),
  [ANCPI orthophoto download service](https://inspire-geoportal.ec.europa.eu/srv/api/records/1623229756893r05305119165159389),
  [Ukraine public cadastral map](https://wiki.openstreetmap.org/wiki/Uk:%D0%92%D1%96%D0%BA%D1%96%D0%BF%D1%80%D0%BE%D0%B5%D0%BA%D1%82_%D0%A3%D0%BA%D1%80%D0%B0%D1%97%D0%BD%D0%B0/%D0%9F%D1%83%D0%B1%D0%BB%D1%96%D1%87%D0%BD%D0%B0_%D0%BA%D0%B0%D0%B4%D0%B0%D1%81%D1%82%D1%80%D0%BE%D0%B2%D0%B0_%D0%BA%D0%B0%D1%80%D1%82%D0%B0_%D0%A3%D0%BA%D1%80%D0%B0%D1%97%D0%BD%D0%B8),
  [NAPR Georgia](https://wiki.openstreetmap.org/wiki/NAPR)
