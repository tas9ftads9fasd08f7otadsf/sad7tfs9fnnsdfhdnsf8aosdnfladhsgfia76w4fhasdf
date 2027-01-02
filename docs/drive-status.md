# What is on Drive, and what is not

The quick answer to "do we have LiDAR and aerial photos for X?". Counts come from *Data · LiDAR and
aerial check* (`lidar-aerial-check.yml`, "All sources"); run it again and update this page when a
source is added or an import finishes. Sources and folders: `workers/drive/sources.py`. Per
avalanche region, with the search for what is missing: `avalanche-coverage.md`.

Checked 2 January 2027.

## On Drive

| Country | Terrain (LiDAR) | Files | Aerial photos | Files |
|---|---|--:|---|--:|
| Slovakia | DMR 5.0 (`dmr5`, own pipeline) | — | Ortofotomozaika 2017–2019 25 cm, 2020–2022 20 cm, 2023–2025 15 cm | 166 each ✅ |
| Austria | BEV ALS DTM 1 m | 55 ✅ | BEV DOP 20 cm | 32 ✅ |
| Czechia | ČÚZK DMR 5G sheets, and a 2 m grid | 20 308 ✅, 49 ✅ | ČÚZK Ortofoto | 16 301 ✅ |
| Poland | GUGiK NMT 1 m → grid | 161 ✅ | GUGiK orthophoto, mountains | ❌ unknown: GUGiK's index does not answer |
| Switzerland, Liechtenstein | swissALTI3D 0.5 m, and a 1 m grid | 43 621 ✅, 34 ✅ | SWISSIMAGE 20 cm | 146 ✅ |
| Italy | Trentino and South Tyrol → 1 m grid | 13 ✅ | South Tyrol orthophoto 2023, 20 cm | 37 ✅ |
| France, mountains | IGN LiDAR HD → 1 m grid | 91 ✅ | IGN BD ORTHO 20 cm | 297 ✅ |
| Norway, mountains | Kartverket DTM1 → 1 m grid | 154 ✅ | — | — |
| Germany, Bavarian Alps | LDBV DGM1 → 1 m grid | 9 ✅ | — | — |
| New Zealand, mountains | LINZ LiDAR 1 m DEM | 66 ✅ | — | — |
| Canada | NRCan HRDEM → 1 m grid | 131 ✅ | — | — |
| USA, lower 48 | USGS 3DEP 1 m → grid | 234 ✅ | — | — |

A complete grid is every cell we planned, not every pixel: Canada's HRDEM and the US 3DEP mosaic
have holes inside their cells.

## Not on Drive yet

| Where | Terrain | Aerial photos | What it takes |
|---|---|---|---|
| Bavaria | on Drive | DOP20, CC BY 4.0 | open: a source like DGM1 (metalinks `091`, `097`) |
| New Zealand | on Drive | LINZ imagery, CC BY 4.0 | open: public S3 `nz-imagery` |
| USA, lower 48 | on Drive | NAIP 60 cm, public domain | open |
| Svalbard (NO-3003) | NPI DTM 2–5 m, open | NPI photos are CC BY-NC | open: `publicdatasets.data.npolar.no` |
| Valle d'Aosta | corridors only | Ortofoto 2024, CC BY 4.0 | photos open from a runner |
| Piemonte, Lombardia, Veneto, Apennines | corridors only (ministry 1 m) | AGEA under copyright; Piemonte 2023 to check | no whole-region LiDAR open |
| Friuli Venezia Giulia | 0.5 m, open licence | true orthophoto 2017–20 | by hand: servers refuse cloud and runner |
| Spain, Catalonia and Aran | ICGC 1 m, CC BY 4.0 | ICGC 25 cm, CC BY 4.0 | `datacloud.icgc.cat` refuses cloud and runner |
| Spain, rest | CNIG MDT02, by web form | PNOA 25 cm, CC BY 4.0 | CNIG answers a runner; Navarra's server does not |
| Andorra | nothing found | nothing found | ask the Govern |
| Slovenia | ARSO 1 m | GURS DOF 2023, CC BY 4.0 | refused (403) from cloud and runner |
| Sweden | Markhöjdmodell 1 m, free | Ortofoto | one-time access on Geotorget |
| Finland | 2 m, free | Orthophotos | free API key |
| Scotland | 50 cm, OGL, public S3 | APGB, public sector only | none over the six regions yet |
| Iceland | ÍslandsDEM 2 m (satellite), CC BY 4.0 | old photos only | open |
| Romania, Ukraine | partial, none | paid, view only | closed |
| Georgia | DTM listed | NAPR tiles, open by law | ask NAPR for files |
| Japan | GSI 1 m in parts | GSI tiles with credit | partial |
| Alaska | 3DEP 1 m in parts, IfSAR 5 m | SPOT 2.5 m | open, not started |
| Canada | on Drive | BC closed, Alberta OGL | Alberta to check |

## Winter photos

None on Drive. Open ones found: Vorarlberg's 2024–25 winter mosaic (20 cm, WMS, licence to
confirm) and Navarra's February–March 2019 flight (25 cm, CC BY 4.0, server refuses us so far).
