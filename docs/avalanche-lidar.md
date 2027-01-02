# LiDAR terrain for every avalanche region

What each country with an avalanche service (`avalanche/index.json`, `bulletins/`) offers for
`workers/drive/raw.py` (Data · LiDAR and aerial import to Drive), checked in December 2026. Open
means a worker fetches it unattended; key means a free account or API key comes first.

## Already imported

Slovakia (`dmr5`), Austria (`bev`), Czechia (`dmr5g`), Poland (`nmtpl`), Switzerland and
Liechtenstein (`alti3d`; swissALTI3D covers the principality), Italy's Trentino and South Tyrol
(`itdtm`, the rest in `italy-lidar.md`), France (`lidarhd`), Norway (`nodtm`), the Bavarian Alps (`dedgm`), New
Zealand's mountains (`nzdem`) Canada's avalanche regions where they have LiDAR (`cahrdem`) and the US
regions of the lower 48 (`us3dep`).

## The others

| Region | Model | Grid | Licence | Fetch | Verdict |
|---|---|---|---|---|---|
| Germany, Bavaria | LDBV DGM1 | 1 m | CC BY 4.0 | metalink per state or district: tiles with size and sha256 | **taken**, the DE-BY cells |
| New Zealand | LINZ national LiDAR 1 m DEM | 1 m | CC BY 4.0 | public S3 `nz-elevation`, LERC COGs in NZTM | **taken**, 66 sheets as they are |
| Canada | NRCan HRDEM (by project, mosaic) | 1 m, 2 m | OGL Canada | public S3 `canelevation-dem`, STAC | **taken**, 131 cells; LiDAR in 13 % of the regions |
| USA | USGS 3DEP 1 m | 1 m | public domain | public S3 `prd-tnm/StagedProducts/Elevation/1m/`, TNM API | **taken**, 234 cells over 90 % of the lower 48's regions; Alaska later |
| Sweden | Lantmäteriet Markhöjdmodell | 1 m COG | CC BY 4.0 | open STAC `api.lantmateriet.se/stac-hojd`, files behind a login | key |
| Finland | NLS korkeusmalli | 2 m | CC BY 4.0 | file service behind an API key | key |
| Spain, Catalonia and Aran | ICGC MET 1 m | 1 m | CC BY 4.0 | ICGC download | not reached from the cloud |
| Spain, Aragón, Navarra | CNIG MDT02 (2nd coverage), PNOA LAZ | 2 m | CC BY 4.0 | CNIG download centre, a web form | manual |
| Slovenia | ARSO DMR, 1 km tiles, D96TM | 1 m | likely CC BY 4.0, as GURS data | `gis.arso.gov.si/lidar/dmr1/` | refused from the cloud |
| Scotland | LiDAR for Scotland phases 1–6, 2025–27 programme | 0.5–1 m | OGL, phase 4 restricted | remotesensingdata.gov.scot | patchy until the programme ends |
| Romania | ANCPI LAKI III | 0.5 m | unclear | two zones of four counties | partial |
| Japan | GSI 基盤地図情報 1 m mesh | 1 m | free | tertiary-mesh XML in lat/lon | partial, the Alps in part |
| Iceland | ÍslandsDEM (satellite stereo) | 2 m | unclear | atlas.lmi.is | no LiDAR |
| Andorra | none open | – | – | Spain's models leave its sheets out | ask the government |
| Ukraine, Georgia | none | – | – | – | global 30 m only |

## Notes

- Bavaria: 71 979 tiles of 1 km in EPSG:25832, LZW Float32, nodata -9999, heights DHHN2016.
  `09.meta4` lists the state (22 MB); the ten DE-BY regions touch 9 cells, ~9 100 tiles, 25 GB.
- Sweden's catalogue answers without a login; `dl1.lantmateriet.se` answers 401 to a file.
- Finland's `avoin-paikkatieto.maanmittauslaitos.fi` answers 401 without a key.

Aerial and winter photos per region, with what lies on Drive: `avalanche-coverage.md`.
