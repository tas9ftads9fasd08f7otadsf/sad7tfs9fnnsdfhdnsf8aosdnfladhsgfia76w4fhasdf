# Italy LiDAR for the terrain pipeline

What Italy offers for `workers/drive/raw.py` (Data · LiDAR and aerial import to Drive), checked in
December 2026. Italy has **no nationwide open LiDAR terrain model**: the ministry's 1 m model
covers rivers, coasts and critical areas only, and full coverage comes region by region. For our
maps the Alps matter first, and there two provinces publish whole-territory models a worker can
fetch unattended.

## Summary

| Area | Model | Grid | Coverage | CRS | Licence | Fetch | Verdict |
|---|---|---|---|---|---|---|---|
| Trentino (PAT) | LiDAR PAT 2014, 2018 flights | 0.5 m | whole province | EPSG:25832 | CC BY 4.0 | open directory, per sheet | **taken** |
| South Tyrol (BZ) | DGM 2,5 m | 2.5 m | whole province | EPSG:25832 | CC0 1.0 | WCS 2.0.1 | **taken** |
| South Tyrol (BZ) | DTM 0,5 m | 0.5 m | settlements, ~20 % | EPSG:25832 | CC0 1.0 | WCS 2.0.1 | **taken**, over the 2.5 m |
| Friuli Venezia Giulia | LIDAR RAFVG 2017–2020 | 0.5 m | whole region | RDN2008/TM33 | regional open licence | Eagle.fvg web map | manual only |
| Valle d'Aosta | DTM 2005/2008 aggregato | 2 m | whole region | EPSG:23032 | CC BY | web download app | manual only |
| Toscana | LiDAR 2019–2021 | 1 m | most of the region | ETRF2000 | CC BY | Geoscopio cartoteca | later |
| Rest of Italy | MASE PST DTM (2008–2014) | 1 m | rivers, coasts, critical areas | EPSG:4326 cells | CC BY 4.0 | area request, ZIP | gaps, manual |
| Piemonte, Lombardia | regional DTM | 5 m | whole region | — | CC BY 4.0 (Piemonte) | ZIP | 5 m only |
| Veneto | derived DTM | 5 m | whole region | — | IODL 2.0 | not found | no 1 m open |

## Trentino

- 25 201 sheets of DTM, 194 GB as ESRI ASCII grids, 1000 × 1000 cells of 0.5 m (500 m sheets).
  Flown 2013–2015 under the ministry's PST, renewed with 2018 flights; files dated 2015–2020.
- An open directory index lists every sheet with its size, so `files()` is one GET:
  `https://siatservices.provincia.tn.it/stemdata/2014_lidar_dtm_asc/` → `5h<E6><N7>_DTM.asc`,
  each with a `.asc.aux.xml` (GDAL statistics). The name carries the sheet's lower-left corner in
  EPSG:25832 (`5h612050925` → E 612000, N 5092500).
- `AREA_OR_POINT=Point`, `NODATA -9999`, heights orthometric. Border sheets are mostly nodata
  (the sample sheet is 1.4 % valid).
- Licence CC BY 4.0 per the INSPIRE record "Quadro d'unione LIDAR PAT 2014 / 2018"; the
  province's own download page does not state it.
- Fit: a `… → grid` source like Poland's, sheets warped into 50 km EPSG:3035 cells at 1 m. Warped to
  1 m the 0.5 m sheets shrink fourfold, so a cell is no bigger than Poland's.

## South Tyrol

- GeoServer WCS 2.0.1 at `https://geoservices9.civis.bz.it/geoserver/ows`:
  - `p_bz-Elevation__DigitalTerrainModel-2.5m`: E 604 999–768 201, N 5 119 999–5 220 801 in
    EPSG:25832, 65 280 × 40 320 cells, the whole province.
  - `p_bz-Elevation__DigitalTerrainModel-0.5m`: settlement areas (about 1 480 of 7 400 km²).
  - `p_bz-Elevation__DigitalTerrainModel-EtschAdige-0.2m-2024`: the Adige valley only.
- A 1 km × 1 km `GetCoverage` with `subset=E(…)&subset=N(…)&format=image/tiff` returned a
  400 × 400 GeoTIFF in a few seconds, so a cell can be read in tiles without a sheet index.
- Licence CC0 1.0, in the province's own metadata records of both models (Geokatalog).
- Along the border with Trentino the 2.5 m model holds a strip of coarse fill that is no LiDAR,
  up to 20 m off Trentino's sheets; inside the province it agrees with the 0.5 m model (0.2 m).
- Fit: tiles of 10 km (2.5 m) and 2.5 km (0.5 m) in 5–35 s each, the 0.5 m averaged to 1 m.

## The other regions

- **Friuli Venezia Giulia**: a 0.5 m DTM of the whole region (2017–2020, ±20 cm), ASCII grids in
  RDN2008/TM33, ellipsoidal or orthometric. Only through the Eagle.fvg web map; no scriptable
  index found. The older 1 m DTM (2006–2010) was on IRDAT's CTRN search.
- **Valle d'Aosta**: DTM 2005/2008 aggregated over the whole region, ED50 UTM 32N, CC BY,
  through `geodownload.asp?carta=…` on mappe.regione.vda.it, a manual application.
- **Toscana**: a 1 m DTM/DSM mosaic from 2019–2021 flights on 1:5000 sheets, CC BY, through the
  Geoscopio cartoteca; its record notes the data is not the region's own, so check the terms.
- **MASE PST** (Geoportale Nazionale): 1 m DTM per region, flown 2008–2014, CC BY 4.0. It covers
  river basins, coasts and critical areas — about half of Italy. The ministry's map services
  (`pcn.minambiente.it/arcgis/rest/services/dtm/LiDAR_<region>`) show it as a 1 × 1 km grid of
  "Bacini e aree critiche" and do not allow queries; files come by drawing an area in
  "Download banca dati PST" (sim.mase.gov.it/pst), a JavaScript page, as ZIPs of 0.01° cells.
  Not scriptable as found, and the gaps would show as holes in mountain terrain.
- **Piemonte, Lombardia, Veneto**: no 1 m open region-wide model found; their regional DTMs are
  5 m. Their 1 m data is the patchy MASE set.

## Proposal

1. Done: one source, `Italy · Trentino and South Tyrol → 1 m grid` (`workers/drive/italy.py`),
   13 cells of 50 km in EPSG:3035 at 1 m: South Tyrol's 2.5 m, its 0.5 m over it, Trentino's
   sheets on top, so Trentino replaces the border fill. Next a tiled model in `dmr5.py`.
2. Friuli and Valle d'Aosta only if their portals turn out to have a direct file index; ask the
   regions. MASE PST only to fill rivers and coasts outside the Alps.

## Sources

- Trentino: [provincia.tn.it LiDAR page](https://www.provincia.tn.it/en/News/Insights/Lidar-survey-of-the-territory-of-the-Province-of-Trento),
  [INSPIRE record](https://inspire-geoportal.ec.europa.eu/srv/api/records/p_TN:9f2cc32d-1030-430d-be85-7f95c9cc24ea),
  [sheet directory](https://siatservices.provincia.tn.it/stemdata/2014_lidar_dtm_asc/)
- South Tyrol: [WCS capabilities](https://geoservices9.civis.bz.it/geoserver/ows?service=WCS&version=2.0.1&request=GetCapabilities),
  [DTM 0,5 m record](https://geonetwork1.civis.bz.it/geonetwork/srv/api/records/p_bz:Elevation:DigitalTerrainModel-0.5m)
- Friuli Venezia Giulia: [IRDAT dataset 11826](https://irdat.regione.fvg.it/consultatore-dati-ambientali-territoriali/detail/irdat/dataset/11826),
  [formats sheet](https://irdat.regione.fvg.it/CTRN/ricerca-cartografia/CaratteristicheFormatiScaricabili.pdf)
- Valle d'Aosta: [Geoportale SCT DTM](https://geoportale.regione.vda.it/download/dtm/)
- Toscana: [Quadro di unione Lidar](https://www502.regione.toscana.it/geonetwork/srv/api/records/r_toscan:f3ff89ee-49fa-4487-89fe-c69ae58ecd0c)
- MASE PST: [Download banca dati PST](https://sim.mase.gov.it/pst/),
  [map services](http://www.pcn.minambiente.it/arcgis/rest/services/dtm),
  [Piemonte DTM 1 m record](https://inspire-geoportal.ec.europa.eu/srv/api/records/m_amte:299FN3:a64cc56f-5352-4597-94a2-2ae9b3518842),
  [Molise record (CC BY 4.0)](https://www.gimi9.com/en/dataset/it_dtm-lidar-con-risoluzione-a-terra-1-metro-regione-molise/),
  [TerraTrace overview (vendor, secondary)](https://terratrace.si/lidar/italy/open-data)
- Veneto: [DTM page](https://www.regione.veneto.it/web/agricoltura-e-foreste/modello-digitale-del-terreno),
  [conditions of use](https://www.regione.veneto.it/web/ambiente-e-territorio/condizioni-di-utilizzo-geoportale)
