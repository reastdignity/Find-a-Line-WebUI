# Data: sources, coverage, credits

For anyone who wants to know where the heights come from, how detailed they are in a country, how to keep downloaded data fresh, and which licences apply.

## Data sources

Where a country publishes airborne LiDAR data, the tool uses it: a terrain model (ground only) and a surface model including trees and buildings. Everywhere else it uses 30 m global models (FABDEM and Copernicus DEM), which is enough for long lines only.

NASADEM and your own raster files are supported too ([below](#nasadem-and-your-own-files)). The sea and lakes are filled in where the data has none: see [Sea, lakes and gaps in the data](#sea-lakes-and-gaps-in-the-data).

With the default `--source auto`, the country of the search centre is looked up in OpenStreetMap (offline: rough boxes of the countries). The first source whose *`auto`* column lists it is used. A source of a region, such as a German Land, wins in its region: then the region is looked up too. `spain_canarias` and `alaska` apply only within their own boxes; anywhere else `europe`.

Giving `--elevation-file` selects `files`. The table is generated from the catalogue ([sources/catalogue/](../sources/catalogue)), in the order `--source auto` tries the sources. The [coverage map](#coverage-map) shows the same on a map. Other countries can be added: [docs/data-sources.md](data-sources.md).

<!-- sources-table:start -->
| `--source` | Where | `auto` | Terrain (DTM) | Surface (DSM, trees/buildings) | Orthophoto (cached) | Resolution | Gaps from |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `czechia` | Czechia | CZ | ČÚZK DMR 5G, 2 m (ImageServer) | ČÚZK DMP 1G, 2 m (ImageServer) | ČÚZK Ortofoto | 2 m | `geoportal`, `slovakia`, `austria`, `saxony`, `bavaria` at the border, then `europe` |
| `geoportal` | Poland | PL | GUGiK NMT sheets, 1 m, newest survey | GUGiK NMPT sheets, 0.5–1 m (about 85% of Poland) | geoportal.gov.pl | 1 m | `slovakia`, `mecklenburg_vorpommern`, `czechia`, `saxony`, `brandenburg` at the border, then `europe` |
| `france` | France (mainland, Corsica) | FR | IGN LiDAR HD MNT, 0.5 m (WMS-R, fetched at 1 m) | IGN LiDAR HD MNS, 0.5 m (WMS-R, fetched at 1 m) | IGN BD ORTHO | 1 m | `swisstopo`, `luxembourg`, `spain`, `baden_wurttemberg`, `rhineland_palatinate`, `saarland` at the border, then `france_rgealti`, then `europe` |
| `france_rgealti` | France (mainland, Corsica) | FR | IGN RGE ALTI, 1 m (WMS-R) | – | IGN BD ORTHO | 1 m | `europe` |
| `france_guadeloupe` | Guadeloupe, Saint-Barthélemy, Saint-Martin (France) | FR | IGN RGE ALTI, 1 m (WMS-R) | – | IGN BD ORTHO | 1 m | `europe` |
| `france_martinique` | Martinique (France) | FR | IGN RGE ALTI, 1 m (WMS-R) | – | IGN BD ORTHO | 1 m | `europe` |
| `france_guiana` | French Guiana (France) | FR | IGN RGE ALTI, 1 m (WMS-R) | – | IGN BD ORTHO | 1 m | `europe` |
| `france_spm` | Saint-Pierre-et-Miquelon (France) | FR | IGN RGE ALTI, 1 m (WMS-R) | – | IGN BD ORTHO | 1 m | `europe` |
| `france_mayotte` | Mayotte (France) | FR | IGN RGE ALTI, 1 m (WMS-R) | – | IGN BD ORTHO | 1 m | `europe` |
| `france_reunion` | La Réunion (France) | FR | IGN LiDAR HD MNT, 0.5 m (WMS-R, fetched at 1 m) | IGN LiDAR HD MNS, 0.5 m (WMS-R, fetched at 1 m) | IGN BD ORTHO | 1 m | `france_reunion_rgealti`, then `europe` |
| `france_reunion_rgealti` | La Réunion (France) | FR | IGN RGE ALTI, 1 m (WMS-R) | – | IGN BD ORTHO | 1 m | `europe` |
| `swisstopo` | Switzerland, Liechtenstein | CH, LI | swissALTI3D, 2 m tiles for grids of 2 m or more, 0.5 m below; newest survey | swissSURFACE3D Raster, 0.5 m | SWISSIMAGE (swisstopo) | 1 m | `austria`, `south_tyrol`, `france`, `baden_wurttemberg`, `aosta_valley`, `tinitaly` at the border, then `europe` |
| `slovakia` | Slovakia | SK | ÚGKK SR DMR 5.0, ALS 1 m (2017–2023) | ÚGKK SR DMP 1.0, 1 m | ZBGIS (ÚGKK SR) | 1 m | `geoportal`, `austria`, `czechia` at the border, then `europe` |
| `malta` | Malta | MT | MSDI DTM 2018, LiDAR 1 m (heights in whole metres) | MSDI DSM 2018, 1 m | MSDI 2018 | 1 m | `europe` |
| `malta2012` | Malta | – | MSDI DTM 2012, centimetre heights | MSDI DSM 2012 | MSDI 2018 | 1 m | `malta` |
| `porto_santo` | Porto Santo (PT) | PT | DROTe MDT 5 m, photogrammetry 2018–2019 | – | DROTe orthophoto 2023 | 5 m | `europe` |
| `desertas` | Desertas (PT) | PT | DROTe MDT 5 m, photogrammetry 2018–2019 | – | DROTe orthophoto 2023 | 5 m | `europe` |
| `selvagens` | Selvagens (PT) | PT | DROTe MDT 5 m, photogrammetry 2018–2019 | – | DROTe orthophoto 2023 | 5 m | `europe` |
| `madeira` | Madeira (PT) | PT | DROTe MDT 2 m, photogrammetry 2018–2019 (Madeira island) | – | DROTe orthophoto 2023 | 2 m | `europe` |
| `spain_canarias` | Canary Islands | ES | IGN MDT05 (REGCAN95 / UTM 28N), 5 m | IGN MDS05, 5 m | PNOA (IGN) | 5 m | `europe` |
| `spain` | Spain (peninsula, Balearic Islands) | ES | IGN MDT05, PNOA-LiDAR 5 m (exactly 0 m: no data) | IGN MDS05, 5 m (exactly 0 m: no data) | PNOA (IGN) | 5 m | `france` at the border, then `europe` |
| `mexico` | Mexico, where it has lidar | MX | INEGI MDE LiDAR 5 m, terrain (2006-2012) | INEGI MDE LiDAR 5 m, surface | – | 5 m | `usa` at the border, then `europe` |
| `alaska` | Alaska, where it has lidar | US | USGS 3DEP lidar DEMs, 1 m or finer | – | – (USGS's Alaska imagery: licence restrictions) | 1 m | `canada`, `british_columbia` at the border, then `alaska_ifsar`, then `usgs10m` |
| `alaska_ifsar` | Alaska | – | USGS 3DEP IfSAR DTM, 5 m (radar, 2012–2019) | – | – (USGS's Alaska imagery: licence restrictions) | 5 m | `canada`, `british_columbia` at the border, then `usgs10m` |
| `usa` | USA with Hawaii, Puerto Rico, US Virgin Islands | US, PR, VI | USGS 3DEP 1 m DEM (lidar), newest project first; in its holes the lidar surveys' own DEMs (OPR) of 1 m or finer | – | USGS Imagery (NAIP, up to zoom 16) | 1 m | `canada`, `british_columbia`, `mexico`, `ontario` at the border, then `usgs10m` |
| `usa_opr` | USA, single searches (not on the public site) | – | USGS 3DEP lidar surveys' own DEMs (OPR) of 1 m or finer, newest survey first | – | USGS Imagery (NAIP, up to zoom 16) | 1 m | `usgs10m` |
| `usgs10m` | USA and its territories | – | USGS 3DEP seamless 1/3 arc-second DEM (about 10 m) | – | USGS Imagery | 10 m | `europe` |
| `greenland` | Greenland | GL | ArcticDEM v4.1 mosaic, 2 m (a surface model) | – | – (no open orthophoto service) | 2 m | `copernicus` |
| `svalbard` | Svalbard and Jan Mayen (NO) | NO | ArcticDEM v4.1 mosaic, 2 m (a surface model) | – | Norwegian Polar Institute orthophoto (Svalbard) | 2 m | `copernicus` |
| `nunavut` | Nunavut (CA) | CA | ArcticDEM v4.1 mosaic, 2 m (a surface model) | – | – (no national orthophoto service) | 2 m | `canada` at the border, then `mrdem30` |
| `british_columbia` | British Columbia (CA), where it has lidar | CA | GeoBC LidarBC DEM 2011-2026, 1 m | GeoBC LidarBC DSM, 1 m | – (no national orthophoto service) | 1 m | `usa`, `alaska`, `alaska_ifsar` at the border, then `canada`, then `canada_2m`, then `mrdem30` |
| `ontario` | Ontario (CA), where it has lidar | CA | Geospatial Ontario DTM (Lidar-Derived) 2009-2026, 0.5 m | Geospatial Ontario DSM (Lidar-Derived), 0.5 m | – (no national orthophoto service) | 1 m | `usa` at the border, then `canada`, then `canada_2m`, then `mrdem30` |
| `canada` | Canada, where it has lidar | CA | NRCan HRDEM national mosaic DTM, 1 m | NRCan HRDEM national mosaic DSM, 1 m | – (no national orthophoto service) | 1 m | `usa`, `alaska`, `alaska_ifsar`, `nunavut` at the border, then `canada_2m`, then `mrdem30` |
| `canada_2m` | Canada, where it has lidar | – | NRCan HRDEM national mosaic DTM, 2 m | NRCan HRDEM national mosaic DSM, 2 m | – (no national orthophoto service) | 2 m | `mrdem30` |
| `mrdem30` | Canada | – | NRCan MRDEM-30 DTM, 30 m | NRCan MRDEM-30 DSM, 30 m | – (no national orthophoto service) | 30 m | – |
| `slovenia` | Slovenia | SI | ARSO LiDAR DMR 1 m (2011-2015) | – | GURS DOF050 | 1 m | `austria`, `tinitaly` at the border, then `europe` |
| `austria` | Austria | AT | BEV ALS DTM, 1 m (edition 2025) | BEV ALS DSM, 1 m (edition 2025) | basemap.at Orthofoto | 1 m | `swisstopo`, `south_tyrol`, `slovakia`, `czechia`, `bavaria`, `slovenia` at the border, then `europe` |
| `northern_ireland` | Northern Ireland (GB), its coast | GB | DAERA 2021 NI 3D Coastal Survey DTM, 0.25 m (elevation tiles) | – | – (no open orthophoto) | 1 m | `northern_ireland_10m`, then `europe` |
| `northern_ireland_10m` | Northern Ireland (GB), inland and the coastal DTM's gaps | GB | OSNI Open Data 10 m DTM (interpolated from the Enhanced DTM 2014-2016) | – | – | 10 m | `europe` |
| `scotland` | Scotland (GB) | GB | Scottish LiDAR DTM 2023-2026, 0.5 m (about 10 % of Scotland) | Scottish LiDAR DSM, 0.5 m | – (no open orthophoto) | 1 m | `england` at the border, then `europe` |
| `wales` | Wales (GB) | GB | Welsh Government LiDAR 2020-22 DTM, 1 m | Welsh Government LiDAR DSM, 1 m | – (no open orthophoto) | 1 m | `england` at the border, then `europe` |
| `england` | England (GB) | GB | Environment Agency LIDAR Composite DTM 2022, 1 m | EA LIDAR Composite First Return DSM 2022, 1 m | – (no open orthophoto) | 1 m | `wales`, `scotland` at the border, then `europe` |
| `saba` | Saba (Caribbean Netherlands) | NL | AHN Caribisch Nederland DTM, 0.5 m | AHN Caribisch Nederland DSM, 0.5 m | Beeldmateriaal orthophoto 2024 | 2 m | `europe` |
| `sint_eustatius` | Sint Eustatius (Caribbean Netherlands) | NL | AHN Caribisch Nederland DTM, 0.5 m | AHN Caribisch Nederland DSM, 0.5 m | Beeldmateriaal orthophoto 2024 | 2 m | `europe` |
| `bonaire` | Bonaire (Caribbean Netherlands) | NL | AHN Caribisch Nederland DTM, 0.5 m | AHN Caribisch Nederland DSM, 0.5 m | Beeldmateriaal orthophoto 2024 | 2 m | `europe` |
| `netherlands` | Netherlands (European part) | NL | PDOK AHN4 DTM, 0.5 m (WCS) | PDOK AHN4 DSM, 0.5 m (WCS) | PDOK aerial photo (Beeldmateriaal) | 1 m | `north_rhine_westphalia`, `wallonia` at the border, then `europe` |
| `hesse` | Hesse (DE) | DE | HVBG DGM1, 1 m (WCS) | HVBG DOM1, 1 m (WCS) | HVBG DOP | 1 m | `lower_saxony`, `baden_wurttemberg`, `bavaria`, `rhineland_palatinate`, `north_rhine_westphalia` at the border, then `europe` |
| `mecklenburg_vorpommern` | Mecklenburg-Vorpommern (DE) | DE | LAiV DGM1, 1 m (WCS) | LAiV DOM1, 1 m (WCS) | LAiV DOP | 1 m | `lower_saxony`, `geoportal`, `brandenburg`, `schleswig_holstein` at the border, then `europe` |
| `saxony_anhalt` | Saxony-Anhalt (DE) | DE | LVermGeo DGM1, 1 m (WCS) | LVermGeo DOM1, 1 m (WCS) | LVermGeo DOP20 | 1 m | `lower_saxony`, `saxony`, `brandenburg` at the border, then `europe` |
| `hamburg` | Hamburg (DE) | DE | LGV DGM1, 1 m (2022) | LGV bDOM1, 1 m (2022; image matching) | – | 1 m | `schleswig_holstein` at the border, then `europe` |
| `bremen` | Bremen, the city (DE) | DE | GeoInformation Bremen DGM1, 1 m (2017) | GeoInformation Bremen DOM1, 1 m (2017) | GeoInformation Bremen DOP10 | 1 m | `europe` |
| `bremerhaven` | Bremerhaven (DE) | DE | GeoInformation Bremen DGM1, 1 m (2015) | GeoInformation Bremen DOM1, 1 m (2015; the city only) | GeoInformation Bremen DOP10 | 1 m | `europe` |
| `lower_saxony` | Lower Saxony (DE) | DE | LGLN DGM1, 1 m; newest survey | LGLN DOM1, 1 m | LGLN DOP20 | 1 m | `saxony_anhalt`, `hesse`, `mecklenburg_vorpommern`, `north_rhine_westphalia`, `brandenburg`, `schleswig_holstein` at the border, then `europe` |
| `saxony` | Saxony (DE) | DE | GeoSN DGM1, 1 m (2 km tiles) | GeoSN DOM1, 1 m (2 km tiles) | GeoSN DOP20 | 1 m | `geoportal`, `saxony_anhalt`, `czechia`, `bavaria`, `brandenburg` at the border, then `europe` |
| `baden_wurttemberg` | Baden-Württemberg (DE) | DE | LGL DGM1, 1 m (2 km tiles) | LGL DOM1, 1 m (2 km tiles) | LGL DOP20 | 1 m | `hesse`, `swisstopo`, `france`, `bavaria`, `rhineland_palatinate` at the border, then `europe` |
| `bavaria` | Bavaria (DE) | DE | LDBV DGM1, 1 m (1 km tiles) | LDBV DOM20 averaged to 1 m (image matching) | LDBV DOP20 | 1 m | `austria`, `hesse`, `saxony`, `baden_wurttemberg`, `czechia` at the border, then `europe` |
| `saarland` | Saarland (DE) | DE | LVGL DGM1, 1 m (2025) | LVGL DOM1, 1 m (2025) | LVGL DOP20 | 1 m | `rhineland_palatinate`, `france`, `luxembourg` at the border, then `europe` |
| `rhineland_palatinate` | Rhineland-Palatinate (DE) | DE | LVermGeo RP DGM1, 1 m; newest survey | LVermGeo RP DOM1, 1 m | LVermGeo RP DOP20 | 1 m | `hesse`, `luxembourg`, `france`, `baden_wurttemberg`, `north_rhine_westphalia`, `saarland` at the border, then `europe` |
| `north_rhine_westphalia` | North Rhine-Westphalia (DE) | DE | Geobasis NRW DGM1, 1 m (WCS) | Geobasis NRW DOM1, 1 m (WCS) | Geobasis NRW DOP | 1 m | `hesse`, `lower_saxony`, `rhineland_palatinate`, `netherlands`, `wallonia` at the border, then `europe` |
| `brandenburg` | Brandenburg and Berlin (DE) | DE | LGB DGM1, 1 m (WCS) | LGB DOM1, 1 m (WCS; image matching) | LGB DOP20 | 1 m | `geoportal`, `saxony`, `saxony_anhalt`, `mecklenburg_vorpommern`, `lower_saxony` at the border, then `europe` |
| `schleswig_holstein` | Schleswig-Holstein (DE) | DE | LVermGeo SH DGM1, 1 m (XYZ); newest survey | – | LVermGeo SH DOP20 | 1 m | `lower_saxony`, `mecklenburg_vorpommern`, `denmark`, `hamburg` at the border, then `europe` |
| `south_tyrol` | South Tyrol (IT) | IT | Province of Bolzano DTM, 2.5 m (LiDAR 2004-2006) | Province of Bolzano DSM, 2.5 m | Province of Bolzano 2023 | 2.5 m | `austria`, `swisstopo`, `trento` at the border, then `tinitaly`, then `europe` |
| `trento` | Trento (IT) | IT | Province of Trento LiDAR 2014 DTM, 0.5 m | Province of Trento DSM, 0.5 m | – (no open orthophoto service) | 1 m | `south_tyrol` at the border, then `tinitaly`, then `europe` |
| `sardinia` | Sardinia (IT) | IT | Regione Sardegna lidar DTM 2008, 1 m (the coastal strip; inland TINITALY 10 m) | Regione Sardegna lidar DSM 2008, 1 m | – (no open orthophoto service) | 1 m | `tinitaly`, then `europe` |
| `aosta_valley` | Valle d'Aosta (IT) | IT | Regione Valle d'Aosta DTM 2005/2008, 2 m (lidar) | – (the DSM follows by hand later) | – (no open orthophoto service) | 2 m | `swisstopo` at the border, then `tinitaly`, then `europe` |
| `tuscany` | Tuscany (IT) | IT | Regione Toscana / MATTM lidar DTM 2004-2017, 1 m (some 2 m; the rest TINITALY 10 m) | Regione Toscana / MATTM lidar DSM, 1 m | – (no open orthophoto service) | 1 m | `tinitaly`, then `copernicus` |
| `tinitaly` | Italy, San Marino, Vatican City (and the gaps of the Italian regional sources) | IT, SM, VA | INGV TINITALY 1.1, 10 m (WCS) | – | – | 10 m | `swisstopo`, `slovenia` at the border, then `europe` |
| `luxembourg` | Luxembourg | LU | ACT BD-L-Lidar2024 MNT, 0.5 m | ACT BD-L-Lidar2024 MNS, 0.5 m | geoportail.lu orthophoto | 1 m | `france`, `rhineland_palatinate`, `saarland`, `wallonia` at the border, then `europe` |
| `denmark` | Denmark | DK | Klimadatastyrelsen DHM/Terræn, 0.4 m (WCS, API key) | Klimadatastyrelsen DHM/Overflade, 0.4 m (WCS, API key) | – | 1 m | `schleswig_holstein` at the border, then `europe` |
| `finland` | Finland (with Åland) | FI, AX | NLS elevation model 2 m | – | – (NLS's orthophoto needs an API key) | 2 m | `norway` at the border, then `europe` |
| `norway` | Norway (mainland) | NO | Kartverket NHM DTM 1, 1 m (WCS) | Kartverket NHM DOM 1, 1 m (WCS) | – (Norge i bilder needs a token) | 1 m | `finland` at the border, then `europe` |
| `new_zealand` | New Zealand (main islands) | NZ | LINZ LiDAR 1m DEM (national composite) | LINZ LiDAR 1m DSM (national composite) | – (LINZ Basemaps needs a key) | 1 m | `nz8m` |
| `nz8m` | New Zealand (main islands) | – | LINZ contour-interpolated 8m DEM (2012) | – | – | 8 m | `europe` |
| `tasmania` | Tasmania (AU) | AU | Tasmania 2 metre DEM (2021; lidar 2008-2020, elsewhere contours) | – | theLIST orthophoto | 2 m | `europe` |
| `queensland` | Queensland (AU), where it has lidar | AU | State of Queensland DEM time series: lidar DTMs 1 m (2006-2024, ImageServer) | – | Queensland latest State imagery | 1 m | `queensland_demh` |
| `queensland_demh` | Queensland (AU) | – | Geoscience Australia DEM-H 30 m (from Queensland's service) | – | – | 30 m | – |
| `australia` | Australia (outside Queensland and Tasmania), where it has lidar | AU | Geoscience Australia DEM from lidar, 5 m (2001-2015, WCS) | – | – | 5 m | `europe` |
| `iceland` | Iceland | IS | ArcticDEM v4.1 mosaic, 2 m (a surface model) | – | Grunnkort - Loftmynd (Natural Science Institute of Iceland), 25 cm | 2 m | `islandsdem10`, then `copernicus` |
| `islandsdem10` | Iceland | – | IslandsDEM v1.0, 10 m | – | Grunnkort - Loftmynd (Natural Science Institute of Iceland), 25 cm | 10 m | `copernicus` |
| `uruguay` | Uruguay | UY | IDE Uruguay MDT 2.5 m (photogrammetric, 2017-2018) | – | IDE Uruguay ortofoto nacional | 2.5 m | `europe` |
| `faroe_islands` | Faroe Islands | FO | Umhvorvisstovan DSM 2015, 2 m (a surface model) | – | Umhvorvisstovan orthophoto | 2 m | `copernicus` |
| `cyprus` | Cyprus (government-controlled area) | CY | DLS DTM 2019, 1 m (resampled twice) | DLS DSM 2019, 0.5 m | – | 1 m | `europe` |
| `estonia` | Estonia | EE | Maa- ja Ruumiamet DTM, 1 m (lidar 2021-2024) | Maa- ja Ruumiamet DSM, 1 m | Maa- ja Ruumiamet orthophoto | 1 m | `europe` |
| `rio_de_janeiro` | Rio de Janeiro city (BR) | BR | Instituto Pereira Passos lidar DTM 2019, 5 m (elevation tiles) | – | – | 5 m | `europe` |
| `mie` | Mie (JP), the Kitaise forests | JP | Forestry Agency DEM 0.5 m, Kitaise (2013-2023) | – | – | 1 m | `europe` |
| `yamagata` | Yamagata (JP), the Shonai forests | JP | Forestry Agency DEM 0.5 m, Shonai (FY2022) | – | – | 1 m | `europe` |
| `nagano` | Nagano (JP), the Inadani forests | JP | Forestry Agency DEM 0.5 m, Inadani (2013) | – | – | 1 m | `yamanashi`, `shizuoka` at the border, then `europe` |
| `hiroshima` | Hiroshima (JP), where the 2018 rains were surveyed | JP | Forestry Agency DEM 0.5 m, July 2018 rains (2018) | – | – | 1 m | `europe` |
| `okayama` | Okayama (JP), where the 2018 rains were surveyed | JP | Forestry Agency DEM 0.5 m, July 2018 rains (2018) | – | – | 1 m | `europe` |
| `toyama` | Toyama (JP), along Ishikawa's border | JP | Forestry Agency DEM 0.5 m, Noto earthquake (2024) | – | – | 1 m | `europe` |
| `ishikawa` | Ishikawa (JP), Noto | JP | Forestry Agency DEM 0.5 m, Noto earthquake (2024) | – | – | 1 m | `europe` |
| `niigata` | Niigata (JP), Nagaoka and around it | JP | Forestry Agency DEM 0.5 m, Noto earthquake (2024) | – | – | 1 m | `europe` |
| `tokushima` | Tokushima (JP), the south, Iya and the hills from Kamiyama to Tokushima city | JP | Forestry Agency DEM 0.5 m, Naka-Kaifugawa and Yoshinokawa (FY2018-2022) | – | – | 1 m | `europe` |
| `kanagawa` | Kanagawa (JP) | JP | Kanagawa point cloud grid 0.5 m (forests, 2019-2024) | – | – | 1 m | `tokyo`, `shizuoka`, `yamanashi` at the border, then `europe` |
| `yamanashi` | Yamanashi (JP) | JP | Yamanashi point cloud grid 0.5 m (2019-2022) | Yamanashi point cloud grid 0.5 m, DSM2 (2019-2022) | – | 1 m | `tokyo`, `shizuoka`, `kanagawa`, `nagano` at the border, then `europe` |
| `tokyo` | Tokyo (JP) | JP | Tokyo Digital Twin lidar grid 0.5 m (Tama, Izu islands 2022-2023; 23 wards 2023) | – (point clouds only) | – | 1 m | `yamanashi`, `kanagawa` at the border, then `europe` |
| `shizuoka` | Shizuoka (JP) | JP | VIRTUAL SHIZUOKA lidar grid 0.5 m (FY2019-2022, FY2025) | – (point clouds only) | – | 1 m | `yamanashi`, `kanagawa`, `nagano` at the border, then `europe` |
| `miyagi` | Miyagi (JP), where it has lidar | JP | Miyagi point cloud grid 1 m (2023) | – | – | 1 m | `europe` |
| `hong_kong` | Hong Kong (CN) | CN | CEDD lidar DTM 0.5 m (2020; heights above HKPD lowered by 1.30 m to about mean sea level) | CEDD lidar DSM 0.5 m (2020, lowered alike; 57 coastal sheets without terrain: europe's under it) | – | 1 m | `europe` |
| `wallonia` | Wallonia (BE) | BE | SPW MNT 2021–2022, lidar 0.5 m | SPW MNS 2021–2022, lidar 0.5 m | SPW orthophoto (most recent) | 1 m | `luxembourg`, `north_rhine_westphalia`, `netherlands` at the border, then `europe` |
| `europe` | anywhere | – | [FABDEM](https://data.bris.ac.uk/data/dataset/s5hqmjcdj8yo2ibzi9b4ew3sn) V1-2, 30 m (trees and buildings removed) | [Copernicus DEM GLO-30](https://registry.opendata.aws/copernicus-dem/), 30 m | – | 30 m | – |
| `copernicus` | anywhere (the gap filler of the Arctic sources) | – | [Copernicus DEM GLO-30](https://registry.opendata.aws/copernicus-dem/), 30 m (a surface model) | – | – | 30 m | – |
| `nasadem` | anywhere | – | NASADEM 30 m via the [OpenTopography API](https://portal.opentopography.org/apidocs/) | – | – | 30 m | `europe` |
| `files` | your files | – | `--elevation-file` | `--surface-file` (optional) | – | the file's | `europe` |
<!-- sources-table:end -->

### Resolution

The default `--resolution` (the *Resolution* column) is the resolution of the terrain data, but not finer than 1 m, and the file's own resolution for `files`. Finer than 1 m cannot be chosen. It brings nothing for highlines (clearances are a matter of metres, and 0.5 m LiDAR grids are partly interpolated) and costs four times the pixels.

A 1 m grid has four times the pixels of a 2 m one and finds many more lines, often ten times more in steep terrain. So `--resolution 2` is a good start for large areas.

### Notes per country

Trees and buildings are taken into account through NMPT (on by default, `--nmpt off` to skip it). Other factors that make rigging difficult are not. What a result does not include, and the limits of the formula, are in [README.md](../README.md#what-a-result-is-and-is-not) and [How Find-a-Line finds lines](how-it-works.md).

| Country | Good to know |
| --- | --- |
| Poland | Each map sheet's newest survey is used. Where part of the search area has no NMPT, the search warns: trees and buildings are not marked there. The data is averaged locally to the working resolution, so at coarse resolutions small objects such as single trees appear lower than they are. |
| Malta | The 2018 survey (`malta`) covers the coast down to the sea, but its heights are published in whole metres. The 2012 survey (`malta2012`) has centimetre precision, but leaves out buildings and much of the coast (filled from 2018). Both are downloaded at 1 m and averaged locally. |
| Malta 2012 | Its service places the data about 56 m east and 196 m north of the true position. `--source malta2012` corrects this: the corrected data matches the 2018 survey to 0.2 m. |
| Spain | IGN Spain's MDT05 and MDS05 are 5 m: lines shorter than about 30 m are not reliable. The finer MDT02 (2 m) is only available as files from the [CNIG download centre](https://centrodedescargas.cnig.es/CentroDescargas/modelo-digital-terreno-mdt02-segunda-cobertura), which has no download API, so it is not built in. You can download sheets yourself and use them with `--elevation-file`. |
| Spain: heights of 0 m | Both services answer 0.000 m where they hold nothing. That is the sea, the land of Morocco beyond the rectangular blocks of data around Ceuta and Melilla, and foreign land along the borders (at Elvas and Banyuls, for example). |
| Spain outside the Canary Islands | Heights of exactly 0 m are taken as no data. The sea is then filled as sea from the coastline, the land from France's data at its border or from the 30 m models. |
| Ceuta and Melilla | Where the surface model holds only zeros over land the terrain covers, it stays empty. A line wholly over it reads "not measured" (trees and buildings unknown), and the run warns with the share of the area without a surface model. A line that also crosses sea the terrain model has no data for is measured on those sea pixels only. |
| Canary Islands (`spain_canarias`) | The islands keep their zeros: their sea is 0 m in the data. |
| USA | The 1 m DEM covers about 94% of the contiguous USA, Hawaii, Puerto Rico and the US Virgin Islands. It is missing on some tribal lands and where the survey is still in progress; in its holes `usa` reads the lidar surveys' own DEMs (OPR) of 1 m or finer where USGS has them. Where neither has data within 2 km of the centre (parts of western Oregon's coast, tribal lands), `--source auto` takes `usgs10m`. Coverage and plans: [usgs.gov/3d-elevation-program](https://www.usgs.gov/3d-elevation-program). |
| USA: trees and buildings | In the USA there is no surface model yet: lines over trees and buildings are not recognised there. |
| Alaska | `alaska` reads the lidar surveys' own DEMs (OPR) of 1 m or finer (Anchorage, Fairbanks, Juneau and the south-east, the North Slope, villages). Their files' boxes cover about 3.5 % of the State's land: an estimate over all 53 surveys, five of which (about 13,000 km² by the same estimate) are not read because their height unit cannot be told. USGS publishes no 1 m DEM there yet. `--source auto` takes `alaska` where a readable lidar file's box reaches into the search's own circle or area (the shape itself, not its bounding box; a box that only touches it does not count), `alaska_ifsar` elsewhere; the land the lidar does not cover comes from the IfSAR model, so a circle that only reaches into a box's empty corner can take `alaska` and find no line. When USGS's index does not answer, `--source auto` in Alaska stops (a source named by hand goes on): "USGS's index did not answer, so it is not known whether this place has lidar data. Try again later." On a day a lidar survey near the place cannot be read, a search with lidar blocks already in the cache in its circle or area keeps `alaska` and reads them (the rest of its land comes from the IfSAR model that day), and its result says so: "USGS's lidar survey <name> could not be read on the day of this search. The search used the lidar already in the cache; the rest of the area comes from the 5 m radar model (IfSAR)."; a search without takes `alaska_ifsar` and warns: "USGS's lidar survey <name> could not be read today, so this search uses the 5 m radar model. Try again tomorrow for lidar." (the form's bar writes it out before the search starts), its result: "USGS's lidar survey <name> could not be read on the day of this search, so it ran on the 5 m radar model (IfSAR). A later search may get lidar." At 5 m, lines shorter than about 30 m are not reliable. |
| England | The LIDAR Composite merges surveys of 2000–2022 and is not updated; newer surveys exist only as 5 km archives. |
| England and Wales | No open orthophoto: their maps show the map's own base layers. |
| South Tyrol | At 2.5 m, lines shorter than about 15 m are not reliable. On steep rock its 2.5 m surface model stands metres above its terrain model, so most lines there are marked as over trees or buildings. |
| Slovakia, Madeira and its islets, Valle d'Aosta, Wallonia | Read from the project's own tiles: see [The project's data server](#the-projects-data-server) |

### Orthophotos and satellite imagery

The source's orthophoto (the *Orthophoto* column) is the aerial background of every map. Three of them need a word:

| Country | Good to know |
| --- | --- |
| Switzerland | SWISSIMAGE: 10 cm, tiles up to zoom 20, enlarged at 21. swisstopo's terms ask for no bulk downloads. |
| Iceland | The Natural Science Institute's "Grunnkort - Loftmynd": 25 cm or better. Its service takes about a second per tile. |
| Poland | geoportal's high-resolution orthophoto (10 cm or finer) where it exists, and its standard one (25 cm, all of Poland) elsewhere. The high-resolution service covers mostly towns and answers with white outside them, so those parts of a tile come from the standard one. |

So in Switzerland and Iceland detailed tiles are cached for the 20 best spots only (`--ortho-detail`).

The maps also offer *Esri World Imagery* (in the 3D view *Satellite (Esri)*), only with a key of ArcGIS Location Platform. On the public site that is the operator's key, in the local app your own: see [Satellite imagery in the local app](using-the-app.md#satellite-imagery-in-the-local-app).

### NASADEM and your own files

`--source nasadem` needs a free API key from OpenTopography. The key allows a limited number of downloads a day, so keep it to yourself. Each request downloads one tile of about 100 by 100 km, which is kept in the `cache` folder, so a few searches use only a few requests.

1. Register at [opentopography.org](https://portal.opentopography.org/myopentopo).
2. Open *MyOpenTopo* and press *Request API Key*.
3. Give the key with `--opentopo-key`, or keep it in the environment variable `OPENTOPOGRAPHY_API_KEY`:
   - Windows: `setx OPENTOPOGRAPHY_API_KEY "YOUR_KEY"`, then open a new terminal.
   - macOS and Linux: add the line `export OPENTOPOGRAPHY_API_KEY="YOUR_KEY"` to the file your shell reads when it starts (`~/.zshrc` on macOS), then open a new terminal.

Alternatively download a NASADEM GeoTIFF (or a slope raster) from the [OpenTopography portal](https://portal.opentopography.org/raster?opentopoID=OTSDEM.032021.4326.2) and use `--elevation-file` (and `--slope-file`).

## The project's data server

The elevation models of Slovakia, Madeira (with Porto Santo, the Desertas and the Selvagens), Valle d'Aosta and Wallonia are published by their owners only as large files. A search cannot read them on demand, so the project cuts them into 2 km tiles ([tools/sk_tiles.py](../tools/sk_tiles.py), [tools/mirror_tiles.py](../tools/mirror_tiles.py)). It serves them from a data server of its own, `https://mirror.findaline.lukawski.org` (on the operator's home server: [deploy/mirror/README.md](../deploy/mirror/README.md)).

These are the sources `slovakia`, `madeira`, `aosta_valley`, `porto_santo`, `desertas`, `selvagens` and `wallonia`. A search downloads the tiles it needs from the data server into `cache/`, each checked against the sha256 of its dataset's `index.json` before it is written. Nothing has to be set up.

| `FINDALINE_MIRROR_URL` (an environment variable) | What happens |
| --- | --- |
| Unset | The address above |
| Another `http://` or `https://` address | That server: a copy on your own network, or the test stack of `deploy/mirror/compose.test.yaml` |
| `off` | No data server: those regions then use the next source (`europe`, 30 m, for Slovakia, Wallonia, and Madeira and its islets; `tinitaly`, 10 m, for Valle d'Aosta) |
| An empty value | As `off`, where the system keeps one. Windows deletes an empty variable, and the address above is then used. |
| Any other value (a word, an address without `http://` or `https://`, or with a user or a password) | Every search stops at its start with a text saying what the setting must be |

**Privacy.** An installation that downloads from the project's data server shows it its address and which tiles it asks for. The server writes down the time, the address, the dataset (not the tile), the size, whether the request was served or refused, how long it took, and the Find-a-Line version of each request. It keeps this for at most 14 days, to hold the service within its limits, and uses it for nothing else. To never contact the data server, set `FINDALINE_MIRROR_URL` to `off`; the regions it serves then use coarser data.

`FINDALINE_MIRROR` names a local copy of the tiles: the folder above `slovakia/`, in the server's layout (e.g. `C:\Users\me\findaline-mirror`). It is read first, and a dataset it holds needs no data server.

When the data server does not answer as a search starts, its sources count as unavailable with that reason. `--source auto` then takes the next source, also when the cache already holds every tile; a source named with `--source` stops with the reason.

If the server stops answering in the middle of a search, the search fails ("the data server at ... does not answer"). Running it again resumes from the cache, and a finished run's profiles and 3D views work from the cache.

A dataset the data server does not list (one not yet published) is unavailable in the same way. The text then reads `<layer>: <product's folder> is not published on the data server at mirror.findaline.lukawski.org, and no local copy is set up`. `findaline.py sources check` shows it with that note, not as a failure. It starts working by itself once it is published.

Publishing a dataset is the operator's task: [deploy/mirror/README.md](../deploy/mirror/README.md#publishing).

## Coverage map

`/coverage` of the web app shows on a map where the data is detailed. On the public site it is [findaline.lukawski.org/coverage](https://findaline.lukawski.org/coverage), open without signing in and linked from the sign-in, about and search pages. The place map of a new search shows the same areas with *Data coverage*.

<p>
<picture><source media="(prefers-color-scheme: dark)" srcset="images/coverage-europe-dark.png"><img src="images/coverage-europe-light.png" alt="Detailed elevation data in Europe" width="100%"></picture>
<picture><source media="(prefers-color-scheme: dark)" srcset="images/coverage-na-dark.png"><img src="images/coverage-na-light.png" alt="Detailed elevation data in North America" width="49%"></picture>
<picture><source media="(prefers-color-scheme: dark)" srcset="images/coverage-caribbean-dark.png"><img src="images/coverage-caribbean-light.png" alt="Detailed elevation data in the Caribbean" width="49%"></picture>
<picture><source media="(prefers-color-scheme: dark)" srcset="images/coverage-sa-dark.png"><img src="images/coverage-sa-light.png" alt="Detailed elevation data in South America" width="49%"></picture>
<picture><source media="(prefers-color-scheme: dark)" srcset="images/coverage-oceania-dark.png"><img src="images/coverage-oceania-light.png" alt="Detailed elevation data in Oceania" width="49%"></picture>
<picture><source media="(prefers-color-scheme: dark)" srcset="images/coverage-africa-dark.png"><img src="images/coverage-africa-light.png" alt="Detailed elevation data in Africa (Réunion and Mayotte)" width="49%"></picture>
</p>

### Is 30 m enough?

At nine famous places the same national lidar was searched at 1 m and averaged to 30 m: Żabi Koń, the Matterhorn, Preikestolen, the Bastei, the Verdon's Imbut, Half Dome, Delicate Arch, the Stawamus Chief and Aoraki.

The searches took anchors from 40.5° and lines of 30–150 m in a circle of 400 m. A 30 m spot counts as real when a 1 m line has both anchors within 45 m.

| Spots | Count |
| --- | --- |
| Highline spots in the 1 m data | 2010 |
| Of them found at 30 m | 794 (4 in 10) |
| Spots found at 30 m | 107 |
| Of them not there in the 1 m data | 26 |

The hillshades, the spots and the check are in [docs/coverage/contrast/](coverage/contrast). How the map, the check and the animations are made: [docs/code-map/tools.md](code-map/tools.md#toolscoverage_datapy-coverage_shapespy-coverage_contrastpy-coverage_mediapy).

## Keeping the cache up to date

Downloaded data is kept in `cache/`, with one folder per country or dataset. Switching between sources (or back) never downloads again what is already there. Deleting such a folder frees its space; it is downloaded again when needed. Every run records in `run.json` which data it used.

The local app updates nothing on its own:

| Command | What it does |
| --- | --- |
| `findaline.py cache status` | Lists the folders with their size, when their data was fetched and last used, and what is due for a check. It also lists the saved runs computed on data that has changed since, one line per run (for an older run by fetch times, marked approximate). |
| `findaline.py cache update [FOLDER]` | Checks what is due (below), in every folder or in one; a newer survey replaces the older file |
| `cache update --all` | Checks all of it however recent |
| `cache update --bbox S,W,N,E` or `--point LAT,LON` | Only the data over that box or at that point |
| `--update stale` or `--update all`, on a search | The same for the search's own area first |
| `findaline.py cache migrate [FOLDER] [--dry-run]` | Converts the tiles of an older encoding at once ([below](#how-tiles-are-stored)) |

`cache status` only reads: it changes no cached file, no index and no row and makes no folder, so it may run at any time, also while searches run. The check that keeps a read right beside a search does not hold for a cache on a network share: [docs/known-bugs.md](known-bugs.md).

World water polygons put into `cache/osm/water-polygons/` by hand are named by `cache status`. They get their index rows only from `cache update`, and until then a search's `--update stale` does not check them after a year.

### How often each kind is checked

| Data | Checked again after |
| --- | --- |
| Sheet indexes: new surveys of the cached geoportal.gov.pl sheets, swisstopo tiles, USGS IfSAR blocks and the like | 180 days |
| The USA's 1 m DEM index, with the list of the 1 m files USGS's index does not list; the index of the lidar surveys' own DEMs (OPR) and USGS's table of surveys (WESM) | 28 days |
| Tiles of services that serve their current state (`live` in the path), such as IGN Spain, the USGS 1/3 arc-second DEM and most orthophotos | 2 years |
| OpenStreetMap coastline and cliff tiles from Overpass | 1 year |
| The world water polygons | 1 year |
| OpenStreetMap extracts | 30 days |
| Tiles where a service had no data | 90 days |
| Versioned releases (Copernicus 2021, FABDEM V1-2, NASADEM, Malta 2012 and 2018, Slovakia DMR 5.0 and DMP 1.0) | Never: they never change |

### How tiles are stored

The elevation tiles are cached as LERC_ZSTD with an error bound of 5 mm (about 40 % smaller than deflate). The providers' float files are written so too, so a cached file is not the provider's byte for byte; integer files and the Slovak tiles stay as they are.

A tile in the older encoding is written again before a search reads it, so a result never depends on how much of the cache was converted. `cache migrate` converts all of them at once to free the disk space, and `cache status` says how many are left.

## OpenStreetMap extracts

The coastline (`--coastline overpass`) and the cliffs and crags of `--area cliffs` come from the Overpass API, which is often overloaded. Without an extract, Overpass is asked (one server; at most 75 queries a day per data folder, after which the coastline falls back to the Copernicus water mask).

An extract is the whole OpenStreetMap data of a country or region from [Geofabrik](https://download.geofabrik.de). From then on the coastline and cliff tiles it covers are built from the extract, without Overpass. The part of a tile outside the extract may be open sea. A tile reaching into another country, though, is built from extracts only when that country's extract is there too.

| Command | What it does |
| --- | --- |
| `findaline.py osm download poland` | Downloads the extract of a country or region into `cache/<country>/osm-extract/`: any Geofabrik id or name, e.g. `malta`, `spain`, `malopolskie` (Poland about 1.9 GB, Malta 9 MB) |
| `findaline.py osm update` | Brings the extracts up to date with Geofabrik's daily diffs (a few MB) and rebuilds the tiles. `cache update` does it too once an extract is 30 days old. |

In the app the same is *OpenStreetMap extracts* in the account menu of the local app, and on the public site the administrators' *Admin* page. Its list of regions comes from Geofabrik's index, kept in `cache/osm/geofabrik-index.json`. The web app only reads that file: while it is not there, the page says so and the search service fetches it as a small job in the queue; once that job is done, *Look again here* lists the regions (a failed fetch is tried again at the next look). The search service also refuses the download of a whole continent.

A named area (`--area osm:"<name>"`) is looked up with Nominatim, and so is an area picked in the app, by its OpenStreetMap id (`osm:way/<id>` or `osm:relation/<id>`, Nominatim's lookup). Its answers are cached in `cache/osm/nominatim.sqlite` (a name or an id that found nothing is asked again after 30 days, and the app's lists of the areas of a name after 30 days too). All searches on the same data folder share the limits of the public servers. These are at most one Nominatim request per second and one Overpass query at a time, so a search may wait for another one's requests.

## Sea, lakes and gaps in the data

LiDAR models usually have no data over water. Without it, lines across the sea between cliffs are never found, and neither are the cliff edges themselves (their slope needs the pixels next to them). By default (`--water fill`) the sea, lakes and gaps on land are filled.

### The sea

The sea gets 0 m where the elevation data has none. Where the sea is comes from `--coastline`:

| `--coastline` | Where the sea is |
| --- | --- |
| `overpass` (default) | The OpenStreetMap coastline of the search area from the Overpass API (cached in `cache/osm/themes/coastline` in tiles of 0.25°), or from a downloaded [extract](#openstreetmap-extracts). Once the world file below has been downloaded, it is used instead of Overpass (same OpenStreetMap data, no waiting for the server). |
| `world` | The OpenStreetMap water polygons of the whole world, downloaded once (about 900 MB) into `cache/osm/water-polygons/<date>/`; no Overpass needed afterwards |
| `copernicus` | The Copernicus DEM water body mask (30 m) |

Measured along 2 km of the Maltese coast, 90% of the OpenStreetMap coastline is within 13 m of the shoreline in the LiDAR data (median 6 m). For the Copernicus mask it is 70 m (median 12 m).

Pixels without data within `--shore-buffer` metres (default 20) of the sea are taken as water too, as the mapped coastline is not exact. The exact shoreline comes from the elevation data itself.

### Cliff faces and the uncertain shore

Cliffs can be vertical, so the land right next to the water may be high. LiDAR gets no ground returns on a steep face: Malta's DTM lacks the lower 5-15 m of its sea cliffs. Where the terrain model has no data on a cliff's face but the surface model has, the face takes the surface model's heights, reached from the terrain's data edge downwards.

The surface model's sea surface then marks the exact shoreline. Such pixels count as filled data (`filled_m`), not water. A ship, a mole or a boulder standing up from the water is never taken as terrain.

The run records the uncertain shore where that happened. It does the same where the terrain model ends on a cliff more than 5 m above the water with nothing to fill the face (the sea stands in for its foot). A search with more than 100 m of it gets a warning. Lines ending or passing there are less certain.

### Lakes

Lakes of the Copernicus mask get the level of their shore.

### Gaps on land and at borders

Gaps on land, for example under buildings in the Maltese 2012 data, are filled from other sources (`--fill-gaps on`). These are the sources of the *Gaps from* column of [Data sources](#data-sources), each filling what the ones before it left.

Near a border the national data of the neighbouring country or region comes first, wherever its rough box holds a gap reaching the edge of the search area. So the Slovak side of a Tatra search comes from ÚGKK SR, the Swiss bank of the Inn from swisstopo. Then the fallback (`europe`: FABDEM, non-commercial) and any further ones fill the rest.

Each gap is shifted to match the heights around it. No anchors are taken where two surveys meet. A neighbour is credited only when it filled pixels; its pixels do not count as filled gaps, as its data is as good. A neighbour that cannot be used (Slovakia without a copy of its tiles) is skipped and the fallback fills its side.

The CSV export tells how much of a line is over water and over filled gaps: the columns `water_m` and `filled_m`.

## Credits and licences
Generated from the catalogue; every run also records the credits of the data it used in its `ATTRIBUTION.txt`.

<!-- credits-table:start -->
| `--source` | Where | Dataset | Notice | Licence |
| --- | --- | --- | --- | --- |
| `czechia` | Czechia | DMR 5G / DMP 1G (ČÚZK, Czechia) | ČÚZK, \<year of the run\><br>Digitální model reliéfu České republiky 5. generace (DMR 5G) and digitální model povrchu 1. generace (DMP 1G): ČÚZK, \<year of the run\>, CC BY 4.0, read from ČÚZK's network services (terms: <https://cuzk.gov.cz/Predpisy/Podminky-poskytovani-prostor-dat-a-sitovych-sluzeb/Podminky-poskytovani-sitovych-sluzeb-CUZK.aspx>). | [CC BY 4.0](https://cuzk.gov.cz/Predpisy/Podminky-poskytovani-prostor-dat-a-sitovych-sluzeb/Podminky-poskytovani-prostorovych-dat-CUZK.aspx) |
| `geoportal` | Poland | NMT / NMPT (GUGiK, Poland) | Source: Główny Urząd Geodezji i Kartografii (GUGiK), geoportal.gov.pl | [geoportal.gov.pl terms (free use, source stated)](https://www.geoportal.gov.pl/pl/o-geoportalu/regulamin/) |
| `france`, `france_reunion` | France (mainland, Corsica); La Réunion (France) | LiDAR HD MNT / MNS (IGN, France) | IGN, LiDAR HD (MNT, MNS), Géoplateforme \<year of the run\>, Licence Ouverte 2.0<br>Source: IGN (Institut national de l'information géographique et forestière), LiDAR HD digital terrain and surface models, as served by the Géoplateforme (<https://cartes.gouv.fr>) in \<year of the run\>, Licence Ouverte / Open Licence 2.0 (Etalab). | [Licence Ouverte 2.0](https://www.etalab.gouv.fr/licence-ouverte-open-licence/) |
| `france_rgealti`, `france_guadeloupe`, `france_martinique`, `france_guiana`, `france_spm`, `france_mayotte`, `france_reunion_rgealti` | France (mainland, Corsica); Guadeloupe, Saint-Barthélemy, Saint-Martin (France); Martinique (France); French Guiana (France); Saint-Pierre-et-Miquelon (France); Mayotte (France); La Réunion (France) | RGE ALTI 1 m (IGN, France) | IGN, RGE ALTI 1 m, Géoplateforme \<year of the run\>, Licence Ouverte 2.0<br>Source: IGN (Institut national de l'information géographique et forestière), RGE ALTI 1 m digital terrain model, as served by the Géoplateforme (<https://cartes.gouv.fr>) in \<year of the run\>, Licence Ouverte / Open Licence 2.0 (Etalab). | [Licence Ouverte 2.0](https://www.etalab.gouv.fr/licence-ouverte-open-licence/) |
| `swisstopo` | Switzerland, Liechtenstein | swissALTI3D / swissSURFACE3D (swisstopo) | © swisstopo | [swisstopo OGD terms (free use, source stated)](https://www.swisstopo.admin.ch/en/terms-of-use-free-geodata-and-geoservices) |
| `slovakia` | Slovakia | DMR 5.0 / DMP 1.0 (ÚGKK SR, Slovakia) | © ÚGKK SR | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) |
| `malta` | Malta | Malta LiDAR 2018 (Planning Authority, MSDI) | Planning Authority, Malta: Digital Terrain / Surface Model 2018, CC BY 4.0<br>Surface model: <https://portal.data.gov.mt/dataset/digital-surface-model-2018>. Licence: <https://creativecommons.org/licenses/by/4.0/> | [CC BY 4.0](https://portal.data.gov.mt/dataset/digital-terrain-model-2018) |
| `malta2012` | Malta | Malta LiDAR 2012 (Planning Authority, MSDI) | Planning Authority, Malta: Digital Terrain / Surface Model 2012, CC BY 4.0<br>Surface model: <https://portal.data.gov.mt/dataset/digital-surface-model-2012>. Licence: <https://creativecommons.org/licenses/by/4.0/>; changed: moved 56 m west and 196 m south to its true position (the services' georeferencing is off by that much). | [CC BY 4.0](https://portal.data.gov.mt/dataset/digital-terrain-model-2012) |
| `porto_santo`, `desertas`, `selvagens` | Porto Santo (PT); Desertas (PT); Selvagens (PT) | MDT 5 m (DROTe, Região Autónoma da Madeira) | DTM 5 m: Direção Regional do Ordenamento do Território (DROTe), Região Autónoma da Madeira, 2018-2019 | [No conditions apply](https://snig.dgterritorio.gov.pt/rndg/srv/por/catalog.search#/metadata/abba9a83-cb1c-4d2c-ad1d-ccb592247754) |
| `madeira` | Madeira (PT) | MDT 2 m (DROTe, Região Autónoma da Madeira) | DTM 2 m: Direção Regional do Ordenamento do Território (DROTe), Região Autónoma da Madeira, 2018-2019 | [No conditions apply](https://snig.dgterritorio.gov.pt/rndg/srv/por/catalog.search#/metadata/abba9a83-cb1c-4d2c-ad1d-ccb592247754) |
| `spain_canarias`, `spain` | Canary Islands; Spain (peninsula, Balearic Islands) | MDT05 / MDS05 (IGN Spain, PNOA-LiDAR) | Obra derivada de MDT05-cob1 2008-2015 y MDS05 2008-2015 CC-BY 4.0 scne.es | [CC BY 4.0](https://www.ign.es/web/en/politica-datos) |
| `mexico` | Mexico, where it has lidar | Modelos Digitales de Elevación de Alta Resolución LiDAR, 5 m (INEGI) | Fuente: INEGI, Modelos Digitales de Elevación de Alta Resolución LiDAR, 5 m (Terreno / Superficie), ediciones 2011-2012<br>The models were cut to their sheets, resampled and combined by Find-a-Line, and the lines computed from them; these transformations are not INEGI's, and INEGI does not endorse Find-a-Line. Data: <https://www.inegi.org.mx/app/geo2/elevacionesmex/> (5 m, Terreno and Superficie, GRID). | [Términos de Libre Uso de la Información del INEGI](https://www.inegi.org.mx/inegi/terminos.html) |
| `alaska`, `usa` | Alaska, where it has lidar; USA with Hawaii, Puerto Rico, US Virgin Islands | 3DEP 1 m DEM (USGS) | USGS 3D Elevation Program (3DEP). Map services and data available from U.S. Geological Survey, National Geospatial Program. | [public domain (USGS)](https://www.usgs.gov/information-policies-and-instructions/copyrights-and-credits) |
| `alaska`, `usa`, `usa_opr` | Alaska, where it has lidar; USA with Hawaii, Puerto Rico, US Virgin Islands; USA, single searches (not on the public site) | USGS 3DEP source DEMs (OPR) | USGS 3D Elevation Program (3DEP). Map services and data available from U.S. Geological Survey, National Geospatial Program. | [public domain (USGS)](https://www.usgs.gov/information-policies-and-instructions/copyrights-and-credits) |
| `alaska_ifsar` | Alaska | 3DEP Alaska IfSAR 5 m DTM (USGS) | USGS 3D Elevation Program (3DEP). Map services and data available from U.S. Geological Survey, National Geospatial Program. | [public domain (USGS)](https://www.usgs.gov/information-policies-and-instructions/copyrights-and-credits) |
| `usgs10m` | USA and its territories | 3DEP 1/3 arc-second DEM (USGS) | USGS 3D Elevation Program (3DEP). Map services and data available from U.S. Geological Survey, National Geospatial Program. | [public domain (USGS)](https://www.usgs.gov/information-policies-and-instructions/copyrights-and-credits) |
| `greenland`, `svalbard`, `nunavut`, `iceland` | Greenland; Svalbard and Jan Mayen (NO); Nunavut (CA); Iceland | ArcticDEM v4.1 mosaic 2 m (Polar Geospatial Center) | ArcticDEM, Polar Geospatial Center, CC BY 4.0, processed<br>DEMs provided by the Polar Geospatial Center under NSF-OPP awards 1043681, 1559691, 1542736, 1810976, and 2129685. Porter, C., Howat, I., Noh, M.J., et al., 2023, "ArcticDEM - Mosaics, Version 4.1", <https://doi.org/10.7910/DVN/3VDC4W>, Harvard Dataverse, V1. Heights moved from the WGS84 ellipsoid to EGM2008 with PROJ's grid us_nga_egm08_25.tif, derived from work by NGA (public domain). | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) |
| `british_columbia` | British Columbia (CA), where it has lidar | LidarBC DEM / DSM 1 m (GeoBC, Province of British Columbia) | Contains information licensed under the Open Government Licence – British Columbia. | [OGL - British Columbia 2.0](https://www2.gov.bc.ca/gov/content/data/policy-standards/open-data/open-government-licence-bc) |
| `ontario` | Ontario (CA), where it has lidar | Ontario DTM / DSM (Lidar-Derived) 0.5 m (Geospatial Ontario, Ministry of Natural Resources) | Contains information licensed under the Open Government Licence – Ontario. | [OGL - Ontario 1.0](https://www.ontario.ca/page/open-government-licence-ontario) |
| `canada` | Canada, where it has lidar | HRDEM national mosaic, DTM / DSM 1 m and 2 m (NRCan) | Contains information licensed under the Open Government Licence – Canada. | [OGL - Canada 2.0](https://open.canada.ca/en/open-government-licence-canada) |
| `canada_2m` | Canada, where it has lidar | HRDEM national mosaic, DTM / DSM 2 m (NRCan) | Contains information licensed under the Open Government Licence – Canada.<br>In the far north its surface model is ArcticDEM v4.1 (Polar Geospatial Center): DEMs provided by the Polar Geospatial Center under NSF-OPP awards 1043681, 1559691, 1542736, 1810976, and 2129685. | [OGL - Canada 2.0](https://open.canada.ca/en/open-government-licence-canada) |
| `mrdem30` | Canada | MRDEM-30, DTM / DSM 30 m (NRCan) | Contains information licensed under the Open Government Licence – Canada. This product was in part produced using Copernicus WorldDEM-30 © DLR e.V. 2010-2014 and © Airbus Defence and Space GmbH 2014-2018 provided under COPERNICUS by the European Union and ESA; all rights reserved.<br>The organisations in charge of the Copernicus program by law or by delegation do not incur any liability for any use of the Copernicus WorldDEM-30. | [OGL - Canada 2.0](https://open.canada.ca/en/open-government-licence-canada) |
| `slovenia` | Slovenia | LiDAR DMR 1 m 2011-2015 (ARSO, Slovenia) | Agencija Republike Slovenije za okolje, LiDAR DMR 1 m, 2011-2015<br>ARSO's terms of use of its lidar data: <http://www.evode.gov.si/fileadmin/user_upload/Lidar_pogoji_uporabe.pdf> | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) |
| `austria` | Austria | ALS DTM / DSM Höhenraster 1 m (BEV, Austria) | Datenquelle: BEV - Bundesamt für Eich- und Vermessungswesen, CC BY 4.0 | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) |
| `northern_ireland` | Northern Ireland (GB), its coast | 2021 NI 3D Coastal Survey, 3D Elevation Layer (DTM 0.25 m; DAERA) | Department of Agriculture, Environment and Rural Affairs (DAERA), Bluesky; contains public sector information licensed under the Open Government Licence v3.0 | [OGL v3.0](https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/) |
| `northern_ireland_10m` | Northern Ireland (GB), inland and the coastal DTM's gaps | OSNI Open Data 10m DTM (Land & Property Services, Ordnance Survey of Northern Ireland) | Contains public sector information licensed under the Open Government Licence v3.0 | [OGL v3.0](https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/) |
| `scotland` | Scotland (GB) | Scottish LiDAR: National LiDAR Programme 2025, Coastal LiDAR Survey 2025-26, Orkney Islands Council 2023 (DTM / DSM 0.5 m, Scottish Remote Sensing Portal) | Crown copyright Scottish Government © Crown copyright and database right (2025); Orkney Islands Council LiDAR 2023: contains public sector information licensed under the Open Government Licence v3.0 | [OGL v3.0](https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/) |
| `wales` | Wales (GB) | Welsh Government LiDAR 2020-22 DTM / DSM 1 m (DataMapWales) | Contains public sector information licensed under the Open Government Licence v3.0 | [OGL v3.0](https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/) |
| `england` | England (GB) | LIDAR Composite DTM / First Return DSM 2022, 1 m (Environment Agency, England) | © Environment Agency copyright and/or database right 2022. All rights reserved. Modified: resampled onto the working grid. | [OGL v3.0](https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/) |
| `saba`, `sint_eustatius`, `bonaire` | Saba (Caribbean Netherlands); Sint Eustatius (Caribbean Netherlands); Bonaire (Caribbean Netherlands) | AHN Caribisch Nederland 2023-2024 DTM / DSM 0.5 m (Het Waterschapshuis / Beeldmateriaal) | AHN Caribisch Nederland 2023-2024 (Het Waterschapshuis / Beeldmateriaal Nederland), CC BY 4.0<br>Source: <https://www.beeldmateriaal.nl/dataroom-caribisch-nederland> | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) |
| `netherlands` | Netherlands (European part) | AHN4 DTM / DSM 0.5 m (PDOK, the Netherlands) | Actueel Hoogtebestand Nederland (AHN4), PDOK, CC0 | [CC0 1.0](https://creativecommons.org/publicdomain/zero/1.0/) |
| `hesse` | Hesse (DE) | DGM1 / DOM1 (HVBG, Hesse) | HVBG, Daten geändert | [dl-de/zero-2.0](https://www.govdata.de/dl-de/zero-2-0) |
| `mecklenburg_vorpommern` | Mecklenburg-Vorpommern (DE) | DGM1 / DOM1 (LAiV, Mecklenburg-Vorpommern) | © GeoBasis-DE/M-V \<year of the run\>, Daten geändert | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) |
| `saxony_anhalt` | Saxony-Anhalt (DE) | DGM1 / DOM1 (LVermGeo, Saxony-Anhalt) | © GeoBasis-DE / LVermGeo ST, Daten geändert | [dl-de/by-2.0](https://www.govdata.de/dl-de/by-2-0) |
| `hamburg` | Hamburg (DE) | DGM1 / bDOM1 (LGV, Hamburg) | Freie und Hansestadt Hamburg, Landesbetrieb Geoinformation und Vermessung (LGV), dl-de/by-2-0, Daten geändert | [dl-de/by-2.0](https://www.govdata.de/dl-de/by-2-0) |
| `bremen`, `bremerhaven` | Bremen, the city (DE); Bremerhaven (DE) | DGM1 / DOM1 (Landesamt GeoInformation Bremen) | Landesamt GeoInformation Bremen, Daten geändert | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) |
| `lower_saxony` | Lower Saxony (DE) | DGM1 / DOM1 (LGLN, Lower Saxony) | © GeoBasis-DE/LGLN \<year of the run\>, Daten geändert | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) |
| `saxony` | Saxony (DE) | DGM1 / DOM1 (GeoSN, Saxony) | Quelle: GeoSN, Daten geändert | [dl-de/by-2.0](https://www.govdata.de/dl-de/by-2-0) |
| `baden_wurttemberg` | Baden-Württemberg (DE) | DGM1 / DOM1 (LGL, Baden-Württemberg) | Datenquelle: LGL, www.lgl-bw.de, Daten geändert | [dl-de/by-2.0](https://www.govdata.de/dl-de/by-2-0) |
| `bavaria` | Bavaria (DE) | DGM1 / DOM20 (LDBV, Bavaria) | Bayerische Vermessungsverwaltung – www.geodaten.bayern.de, Daten geändert | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) |
| `saarland` | Saarland (DE) | DGM1 / DOM1 (LVGL, Saarland) | © GeoBasis DE/LVGL-SL \<year of the run\>, dl-de/by-2-0, Daten geändert | [dl-de/by-2.0](https://www.govdata.de/dl-de/by-2-0) |
| `rhineland_palatinate` | Rhineland-Palatinate (DE) | DGM1 / DOM1 (LVermGeo, Rhineland-Palatinate) | ©GeoBasis-DE / LVermGeoRP \<year of the run\>, dl-de/by-2-0, www.lvermgeo.rlp.de \[Daten bearbeitet\] | [dl-de/by-2.0](https://www.govdata.de/dl-de/by-2-0) |
| `north_rhine_westphalia` | North Rhine-Westphalia (DE) | DGM1 / DOM1 (Geobasis NRW, North Rhine-Westphalia) | Geobasis NRW, Daten geändert | [dl-de/zero-2.0](https://www.govdata.de/dl-de/zero-2-0) |
| `brandenburg` | Brandenburg and Berlin (DE) | DGM1 / DOM1 (LGB, Brandenburg and Berlin) | © GeoBasis-DE/LGB, dl-de/by-2-0; © Geoportal Berlin, dl-de/by-2-0 (Daten geändert) | [dl-de/by-2.0](https://www.govdata.de/dl-de/by-2-0) |
| `schleswig_holstein` | Schleswig-Holstein (DE) | DGM1 (LVermGeo SH, Schleswig-Holstein) | ©GeoBasis-DE/LVermGeo SH/CC BY 4.0 (Quelle verändert) | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) |
| `south_tyrol` | South Tyrol (IT) | DTM / DSM 2.5 m (Autonomous Province of Bolzano - South Tyrol) | Autonome Provinz Bozen - Südtirol / Provincia autonoma di Bolzano - Alto Adige | [CC0 1.0](https://creativecommons.org/publicdomain/zero/1.0/) |
| `trento` | Trento (IT) | LiDAR PAT 2014 DTM / DSM 0.5 m (Autonomous Province of Trento) | Provincia autonoma di Trento - Servizio Geologico, LiDAR PAT 2014 | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) |
| `sardinia` | Sardinia (IT) | DTM / DSM 1 m fascia costiera 2008 (Regione Autonoma della Sardegna) | Regione Autonoma della Sardegna, DTM e DSM passo 1 m fascia costiera 2008, CC BY 4.0 | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) |
| `aosta_valley` | Valle d'Aosta (IT) | DTM 2005/2008 2 m (Regione Autonoma Valle d'Aosta) | Dati estratti dal Modello Digitale del Terreno (DTM) della Regione Autonoma Valle d'Aosta.<br>Modifiche: il DTM è stato tagliato in tessere di 2 km e compresso con un errore massimo di 5 mm (changed: cut into 2 km tiles, stored within 5 mm). | [CC BY 4.0](https://metadati.partout.it/metadata_documents/CC_BY_DTM_v2.pdf) |
| `tuscany` | Tuscany (IT) | Rilievi LIDAR 1 m (Regione Toscana) | Fonte dei dati: Regione Toscana – “Rilievi LIDAR”<br>Terms: licenza_dati_Lidar.pdf in each sheet's ZIP (Regione Toscana, Decreto Dirigenziale n. 663/2014) | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) |
| `tuscany` | Tuscany (IT) | Rilievi Lidar 1 m (Ministero dell’Ambiente, distributed by Regione Toscana) | Fonte dei dati: Ministero dell’Ambiente e della tutela del Territorio e del Mare – “Rilievi Lidar”<br>Share-alike: what is made from these data (this run's lines, heights, profiles and maps) is shared under the same licence (CC BY-SA 3.0 IT or a later version of it) | [CC BY-SA 3.0 IT](https://creativecommons.org/licenses/by-sa/3.0/it/) |
| `tinitaly` | Italy, San Marino, Vatican City (and the gaps of the Italian regional sources) | TINITALY 1.1 10 m (INGV) | Tarquini S., I. Isola, M. Favalli, A. Battistini, G. Dotta (2023). TINITALY, a digital elevation model of Italy with a 10 meters cell size (Version 1.1). Istituto Nazionale di Geofisica e Vulcanologia (INGV). <https://doi.org/10.13127/tinitaly/1.1><br>Terms: <https://tinitaly.pi.ingv.it/Download_Area1_1.html> | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) |
| `luxembourg` | Luxembourg | BD-L-Lidar2024 MNT / MNS 0.5 m (ACT, Luxembourg) | Administration du cadastre et de la topographie (ACT), Luxembourg: Lidar 2024, CC0 | [CC0 1.0](https://creativecommons.org/publicdomain/zero/1.0/) |
| `denmark` | Denmark | Danmarks Højdemodel, DHM/Terræn and DHM/Overflade (Klimadatastyrelsen) | Danmarks Højdemodel (Terræn / Overflade), Klimadatastyrelsen, CC BY 4.0, processed<br>Datasets: DHM/Terræn <https://dataforsyningen.dk/data/930>, DHM/Overflade <https://dataforsyningen.dk/data/928> (Klimadatastyrelsen). | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) |
| `finland` | Finland (with Åland) | Elevation model 2 m (National Land Survey of Finland) | Contains data from the National Land Survey of Finland Elevation model 2 m \<year of the run\>, CC BY 4.0, processed | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) |
| `norway` | Norway (mainland) | Nasjonal detaljert høydemodell, DTM 1 / DOM 1 (Kartverket) | ©Kartverket, CC BY 4.0, processed<br>©Kartverket, <https://www.kartverket.no/> (data: <https://hoydedata.no/>). | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) |
| `new_zealand` | New Zealand (main islands) | New Zealand LiDAR 1m DEM / DSM (LINZ) | Sourced from LINZ. CC BY 4.0<br>New Zealand LiDAR 1m DEM and New Zealand LiDAR 1m DSM: sourced from the LINZ Data Service and licensed by Toitū Te Whenua Land Information New Zealand for re-use under the Creative Commons Attribution 4.0 International licence. | [CC BY 4.0](https://www.linz.govt.nz/products-services/data/licensing-and-using-data/attributing-elevation-or-aerial-imagery-data) |
| `nz8m` | New Zealand (main islands) | New Zealand Contour-Interpolated 8m DEM (LINZ) | Sourced from LINZ. CC BY 4.0<br>New Zealand Contour-Interpolated 8m DEM: sourced from the LINZ Data Service and licensed by Toitū Te Whenua Land Information New Zealand for re-use under the Creative Commons Attribution 4.0 International licence. | [CC BY 4.0](https://www.linz.govt.nz/products-services/data/licensing-and-using-data/attributing-elevation-or-aerial-imagery-data) |
| `tasmania` | Tasmania (AU) | Tasmania 2 metre DEM, 2021 (The LIST, State of Tasmania) | The LIST © State of Tasmania<br>Tasmania 2 metre Digital Elevation Model (14-08-2021), The LIST © State of Tasmania, licensed under the Creative Commons Attribution 3.0 Australia licence. Read from the verbatim copy published by Alex Leith on Source Cooperative (<https://source.coop/alexgleith/tasmania-dem-2m>). | [CC BY 3.0 AU](https://creativecommons.org/licenses/by/3.0/au/) |
| `queensland` | Queensland (AU), where it has lidar | Queensland elevation DEM time series, lidar DTMs (State of Queensland) | Includes material © State of Queensland (Department of Natural Resources and Mines, Manufacturing, and Regional and Rural Development); © Commonwealth of Australia (Geoscience Australia, The Australian Hydrographic Office); © www.deepreef.org 2026<br>In consideration of the State of Queensland permitting use of this data you acknowledge and agree that the State gives no warranty in relation to the data (including accuracy, reliability, completeness, currency or suitability) and accepts no liability (including without limitation, liability in negligence) for any loss, damage or costs (including consequential damage) relating to any use of the data. | [CC BY-SA](https://spatial-img.information.qld.gov.au/arcgis/rest/services/Elevation/DEM_TimeSeries_AllUsers/ImageServer/info/iteminfo) |
| `queensland_demh` | Queensland (AU) | DEM-H 1 second (Geoscience Australia), from the Queensland elevation DEM time series | Includes material © State of Queensland (Department of Natural Resources and Mines, Manufacturing, and Regional and Rural Development); © Commonwealth of Australia (Geoscience Australia, The Australian Hydrographic Office); © www.deepreef.org 2026<br>In consideration of the State of Queensland permitting use of this data you acknowledge and agree that the State gives no warranty in relation to the data (including accuracy, reliability, completeness, currency or suitability) and accepts no liability (including without limitation, liability in negligence) for any loss, damage or costs (including consequential damage) relating to any use of the data. | [CC BY-SA](https://spatial-img.information.qld.gov.au/arcgis/rest/services/Elevation/DEM_TimeSeries_AllUsers/ImageServer/info/iteminfo) |
| `australia` | Australia (outside Queensland and Tasmania), where it has lidar | Digital Elevation Model (DEM) of Australia derived from LiDAR 5 Metre Grid (Geoscience Australia) | © Commonwealth of Australia (Geoscience Australia) 2025. This product is released under the Creative Commons Attribution 4.0 International Licence.<br>Dataset: <https://doi.org/10.26186/89644> (Geoscience Australia, eCat 22be4b55-2465-4320-e053-10a3070a5236), read from its WCS DEM_LiDAR_5m_2025. | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) |
| `islandsdem10` | Iceland | IslandsDEM v1.0 10 m (Natural Science Institute of Iceland) | "IslandsDEM v1.0" by Náttúrufræðistofnun is licensed under CC BY 4.0. This product was in part produced using Copernicus WorldDEM-30 © DLR e.V. 2010-2014 and © Airbus Defence and Space GmbH 2014-2018 provided under COPERNICUS by the European Union and ESA; all rights reserved.<br>Terms: <https://www.natt.is/en/resources/open-data>. The organisations in charge of the Copernicus programme by law or by delegation do not incur any liability for any use of the Copernicus WorldDEM-30. | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) |
| `uruguay` | Uruguay | Modelo Digital del Terreno nacional 2,5 m, vuelo 2017-2018 (IDEuy) | Infraestructura de Datos Espaciales de Uruguay (IDEuy): Modelo Digital del Terreno nacional 2,5 m (vuelo 2017-2018), Licencia de Datos Abiertos – Uruguay<br>Dataset: <https://visualizador.ide.uy/descargas/datos/> (CN_Remesa_01-12, 01_MDT, GeoTIFF 2.5 m), IDE Uruguay. | [Licencia de Datos Abiertos – Uruguay](https://visualizador.ide.uy/descargas/datos/00_Licencia_de_datos_abiertos.pdf) |
| `faroe_islands` | Faroe Islands | DSM 2015 2 m (Umhvørvisstovan, the Faroe Islands) | Data from the Faroese Environment Agency, Umhvørvisstovan: DSM 2015 (2 m), \<year of the run\> | [Umhvørvisstovan's terms and conditions](https://www.foroyakort.fo/um-foeroyakort/terms-and-conditions-in-english) |
| `cyprus` | Cyprus (government-controlled area) | Elevation (INSPIRE) 2019 DTM 1 m / DSM 0.5 m (DLS, Cyprus) | Department of Lands and Surveys, Cyprus (DLS), Elevation (INSPIRE) 2019, CC BY 4.0<br>Dataset: <https://www.data.gov.cy/el/dataset/ypsometria-inspire> (INSPIRE - Elevation, Download Data Service). | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) |
| `estonia` | Estonia | Elevation data 2021-2024, DTM / DSM 1 m (Land and Spatial Development Board, Estonia) | Elevation data 2021-2024: Republic of Estonia Land and Spatial Development Board<br>Licence: <https://geoportaal.maaruum.ee/opendata-licence> | [Land and Spatial Development Board open data licence](https://geoportaal.maaruum.ee/opendata-licence) |
| `rio_de_janeiro` | Rio de Janeiro city (BR) | Modelo Digital de Terreno (MDT) 5 m, município do Rio de Janeiro (Instituto Pereira Passos) | Instituto Pereira Passos (PCRJ)<br>This work is licensed under a Creative Commons Attribution 4.0 International License (ArcGIS item 4dd8af31ff8f4486802613a8d1a22f33, read from its elevation tile service). | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) |
| `mie` | Mie (JP), the Kitaise forests | Forestry Agency DEM 0.5 m, Kitaise forest planning area (Mie; local bodies' surveys, processed by the Forestry Agency) | 出典：国土交通省土地・建設産業局地籍整備課、東海農政局木曽川水系土地改良調査管理事務所、三重県森林・林業経営課、津市農林水産部林業振興室、菰野町産業観光課・三重県（北伊勢森林計画区）DEM（林野庁加工）（<https://www.geospatial.jp/ckan/dataset/kitaise_081>）、PDL1.0（<https://www.digital.go.jp/resources/open_data/public_data_license_v1.0>）<br>出典：国土交通省土地・建設産業局地籍整備課、東海農政局木曽川水系土地改良調査管理事務所、三重県森林・林業経営課、津市農林水産部林業振興室、菰野町産業観光課・三重県（北伊勢森林計画区）DEM（林野庁加工）（<https://www.geospatial.jp/ckan/dataset/kitaise_081>）をもとにFind-a-Lineが作成。Edited by Find-a-Line (resampled and combined onto a working grid); not made by the local bodies named nor by the Forestry Agency. | [PDL 1.0](https://www.digital.go.jp/resources/open_data/public_data_license_v1.0) |
| `yamagata` | Yamagata (JP), the Shonai forests | Forestry Agency DEM 0.5 m, Shonai forest planning area (Yamagata; local bodies' surveys, processed by the Forestry Agency) | 出典：山形県森林ノミクス課及び庄内町農林課・山形県（庄内森林計画区）DEM（林野庁加工）（<https://www.geospatial.jp/ckan/dataset/028_syounai>）、PDL1.0（<https://www.digital.go.jp/resources/open_data/public_data_license_v1.0>）<br>出典：山形県森林ノミクス課及び庄内町農林課・山形県（庄内森林計画区）DEM（林野庁加工）（<https://www.geospatial.jp/ckan/dataset/028_syounai>）をもとにFind-a-Lineが作成。Edited by Find-a-Line (resampled and combined onto a working grid); not made by the local bodies named nor by the Forestry Agency. | [PDL 1.0](https://www.digital.go.jp/resources/open_data/public_data_license_v1.0) |
| `nagano` | Nagano (JP), the Inadani forests | Forestry Agency DEM 0.5 m, Inadani forest planning area (Nagano; the prefecture's survey, processed by the Forestry Agency) | 出典：長野県森林政策課及び同県森林づくり推進課・長野県（伊那谷森林計画区）DEM（林野庁加工）（長野県林務部長承認（承認番号７森政第51-2号）に基づき林野庁作成）（<https://www.geospatial.jp/ckan/dataset/inatani_067>）、PDL1.0（<https://www.digital.go.jp/resources/open_data/public_data_license_v1.0>）<br>出典：長野県森林政策課及び同県森林づくり推進課・長野県（伊那谷森林計画区）DEM（林野庁加工）（長野県林務部長承認（承認番号７森政第51-2号）に基づき林野庁作成）（<https://www.geospatial.jp/ckan/dataset/inatani_067>）をもとにFind-a-Lineが作成。Edited by Find-a-Line (resampled and combined onto a working grid); not made by the local bodies named nor by the Forestry Agency. | [PDL 1.0](https://www.digital.go.jp/resources/open_data/public_data_license_v1.0) |
| `hiroshima`, `okayama` | Hiroshima (JP), where the 2018 rains were surveyed; Okayama (JP), where the 2018 rains were surveyed | Forestry Agency DEM 0.5 m, the July 2018 rains (Hiroshima and Okayama; the Agency's survey and Okayama Prefecture's grid data, processed by the Forestry Agency) | 出典：林野庁、岡山県・平成30年7月豪雨 DEM（林野庁加工）（<https://www.geospatial.jp/ckan/dataset/h30_7_gouu>）、PDL1.0（<https://www.digital.go.jp/resources/open_data/public_data_license_v1.0>）<br>出典：林野庁、岡山県・平成30年7月豪雨 DEM（林野庁加工）（<https://www.geospatial.jp/ckan/dataset/h30_7_gouu>）をもとにFind-a-Lineが作成。Edited by Find-a-Line (resampled and combined onto a working grid); not made by the local bodies named nor by the Forestry Agency. | [PDL 1.0](https://www.digital.go.jp/resources/open_data/public_data_license_v1.0) |
| `toyama`, `ishikawa`, `niigata` | Toyama (JP), along Ishikawa's border; Ishikawa (JP), Noto; Niigata (JP), Nagaoka and around it | Forestry Agency DEM 0.5 m, the Noto Peninsula earthquake of 2024 (the Agency's survey with the GSI) | 出典：林野庁（<https://www.geospatial.jp/ckan/dataset/r6_noto-peninsula-earthquake>）、PDL1.0（<https://www.digital.go.jp/resources/open_data/public_data_license_v1.0>）<br>出典：林野庁（<https://www.geospatial.jp/ckan/dataset/r6_noto-peninsula-earthquake>）をもとにFind-a-Lineが作成。Edited by Find-a-Line (resampled and combined onto a working grid); not made by the Forestry Agency. | [PDL 1.0](https://www.digital.go.jp/resources/open_data/public_data_license_v1.0) |
| `tokushima` | Tokushima (JP), the south, Iya and the hills from Kamiyama to Tokushima city | Forestry Agency DEM 0.5 m, Naka-Kaifugawa and Yoshinokawa forest planning areas (Tokushima; the prefecture's surveys, processed by the Forestry Agency) | 出典：徳島県林業振興課・徳島県（那賀・海部川森林計画区）DEM（林野庁加工）（<https://www.geospatial.jp/ckan/dataset/tokushima_aerial_laser>）、徳島県林業振興課・徳島県（吉野川森林計画区）DEM（林野庁加工）（<https://www.geospatial.jp/ckan/dataset/yoshinokawa_116>）、PDL1.0（<https://www.digital.go.jp/resources/open_data/public_data_license_v1.0>）<br>出典：徳島県林業振興課・徳島県（那賀・海部川森林計画区）DEM（林野庁加工）（<https://www.geospatial.jp/ckan/dataset/tokushima_aerial_laser>）、徳島県林業振興課・徳島県（吉野川森林計画区）DEM（林野庁加工）（<https://www.geospatial.jp/ckan/dataset/yoshinokawa_116>）をもとにFind-a-Lineが作成。Edited by Find-a-Line (resampled and combined onto a working grid); not made by the local bodies named nor by the Forestry Agency. | [PDL 1.0](https://www.digital.go.jp/resources/open_data/public_data_license_v1.0) |
| `kanagawa` | Kanagawa (JP) | Kanagawa Prefecture 3D point cloud data, 0.5 m grids 2019-2024 (Kanagawa Prefecture) | 神奈川県 3次元点群データ（令和元年度～令和6年度）グリッドデータ、神奈川県、CC BY 4.0。データ提供：（神奈川県環境農政局緑政部森林再生課）<br>Kanagawa Prefecture 3D point cloud data (G-Spatial Information Center): <https://www.geospatial.jp/ckan/dataset/kanagawa-2019-pointcloud> and the records of 2020-2022 state these conditions: not to be used for crime or other wrongful acts; Kanagawa Prefecture is not liable for any damage arising from the use of the data (the 2024 record, <https://www.geospatial.jp/ckan/dataset/kanagawa-2024-pointcloud>, states none) | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) |
| `yamanashi` | Yamanashi (JP) | Yamanashi Prefecture point cloud data (airborne LP), 0.5 m grids (Yamanashi Prefecture) | 山梨県点群データ（航空LP・MMS）、山梨県、CC BY 4.0<br>Yamanashi Prefecture point cloud data: <https://www.geospatial.jp/ckan/dataset/yamanashi-pointcloud-2024>; terms of use and disclaimer: <https://gic-yamanashi.s3.ap-northeast-1.amazonaws.com/2024/doc/license.pdf> | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) |
| `tokyo` | Tokyo (JP) | Tokyo Digital Twin point cloud data, 0.5 m grids (Tokyo Metropolitan Government) | 東京都デジタルツイン 多摩地域点群データ、東京都デジタルツイン 島しょ地域点群データ、東京都デジタルツイン実現プロジェクト 区部点群データ、東京都、クリエイティブ・コモンズ・ライセンス 表示4.0国際（<https://creativecommons.org/licenses/by/4.0/deed.ja>）<br>Tokyo Open Data terms of use: <https://portal.data.metro.tokyo.lg.jp/terms/> | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) |
| `shizuoka` | Shizuoka (JP) | VIRTUAL SHIZUOKA point cloud data, LP grids (Shizuoka Prefecture) | VIRTUAL SHIZUOKA point cloud data (Shizuoka Prefecture), CC BY 4.0<br>VIRTUAL SHIZUOKA open data: <https://github.com/aigidjp/opendata_virtualshizuoka> | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) |
| `shizuoka` | Shizuoka (JP) | VIRTUAL SHIZUOKA point cloud data, LP grids FY2022 (Shizuoka Prefecture) | VIRTUAL SHIZUOKA point cloud data (Shizuoka Prefecture), CC BY 4.0. 本成果の作成に当たっては、関東森林管理局長の承認を得て、航空レーザ計測データを使用した。（承認番号 5関治第142号-1）<br>VIRTUAL SHIZUOKA open data: <https://github.com/aigidjp/opendata_virtualshizuoka> | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) |
| `miyagi` | Miyagi (JP), where it has lidar | Miyagi Prefecture 3D point cloud data, 1 m grid 2023 (Miyagi Prefecture) | 宮城県、【宮城県】3次元点群データ_データ一覧_グリッドデータ_CSV_2023（<https://miyagi.dataeye.jp/resources/1523>）、CC BY 4.0。測量法に基づく国土地理院長承認（使用）R6JHs966<br>Miyagi Prefecture and municipalities open data portal, terms of use: <https://miyagi.dataeye.jp/pages/terms> | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) |
| `hong_kong` | Hong Kong (CN) | LiDAR Data 2020, DTM and DSM (Civil Engineering and Development Department, Hong Kong) | LiDAR Data (2020), Civil Engineering and Development Department; intellectual property rights of the Government of the Hong Kong Special Administrative Region and the Civil Engineering and Development Department; source: the Government of the Hong Kong Special Administrative Region (Civil Engineering and Development Department), through the Common Spatial Data Infrastructure (CSDI) Portal, available under the CSDI terms and conditions<br>CSDI Portal Terms and Conditions of Use: <https://portal.csdi.gov.hk/csdi-webpage/doc/TNC> | [CSDI Portal](https://portal.csdi.gov.hk/csdi-webpage/doc/TNC) |
| `wallonia` | Wallonia (BE) | Relief de la Wallonie MNT 2021-2022 (SPW, Wallonia) | Source : Service public de Wallonie (SPW) - Relief de la Wallonie - Modèle Numérique de Terrain (MNT) 2021-2022 (2024-01-23) <https://geodata.wallonie.be/id/a004e570-99d6-4fe5-b83d-49b774409278> | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) |
| `wallonia` | Wallonia (BE) | Relief de la Wallonie MNS 2021-2022 (SPW, Wallonia) | Source : Service public de Wallonie (SPW) - Relief de la Wallonie - Modèle Numérique de Surface (MNS) 2021-2022 (2024-01-23) <https://geodata.wallonie.be/id/5a4c28fe-d30c-493e-861e-a80ebc703b64> | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) |
| `europe` | anywhere | FABDEM V1-2 | FABDEM V1-2 © University of Bristol; FABDEM is produced using Copernicus WorldDEM-30 © DLR e.V. 2010-2014 and © Airbus Defence and Space GmbH 2014-2018 provided under COPERNICUS by the European Union and ESA; all rights reserved<br>Neal, J., Hawker, L. (2023): FABDEM V1-2. <https://doi.org/10.5523/bris.s5hqmjcdj8yo2ibzi9b4ew3sn>. Modified: FABDEM was resampled onto the working grid of this run. Non-commercial use only; results computed from FABDEM are adapted material, shared under the same licence. The organisations in charge of the Copernicus programme by law or by delegation do not incur any liability for any use of the Copernicus WorldDEM-30. | [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/) |
| `europe`, `copernicus` | anywhere; anywhere (the gap filler of the Arctic sources) | Copernicus DEM GLO-30 | Produced using Copernicus WorldDEM-30 © DLR e.V. 2010-2014 and © Airbus Defence and Space GmbH 2014-2018 provided under COPERNICUS by the European Union and ESA; all rights reserved<br>The organisations in charge of the Copernicus programme by law or by delegation do not incur any liability for any use of the Copernicus WorldDEM-30. | [Copernicus DEM licence](https://docs.sentinel-hub.com/api/latest/static/files/data/dem/resources/license/License-COPDEM-30.pdf) |
| `nasadem` | anywhere | NASADEM | NASADEM: NASA JPL (2020), NASA LP DAAC, via OpenTopography<br>Data accessed through OpenTopography (opentopography.org). This work is based on API services provided by the OpenTopography Facility with support from the National Science Foundation under NSF Award Numbers 2410799, 2410800 & 2410801. | [NASA open data (no restrictions)](https://doi.org/10.5067/MEaSUREs/NASADEM/NASADEM_HGT.001) |
| – | anywhere (the water filling) | Copernicus DEM GLO-30 water body mask | Produced using Copernicus WorldDEM-30 © DLR e.V. 2010-2014 and © Airbus Defence and Space GmbH 2014-2018 provided under COPERNICUS by the European Union and ESA; all rights reserved<br>The organisations in charge of the Copernicus programme by law or by delegation do not incur any liability for any use of the Copernicus WorldDEM-30. | [Copernicus DEM licence](https://docs.sentinel-hub.com/api/latest/static/files/data/dem/resources/license/License-COPDEM-30.pdf) |
<!-- credits-table:end -->

Every run lists the data it used with its licence and the notice it must be shown with: in the run panel and the attribution line of its map, in `run.json` (`attribution`) and in `ATTRIBUTION.txt` in its folder.

### Terms of the 30 m models

FABDEM V1-2 is licensed under [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/) (the data.bris.ac.uk record and its `license.txt`): non-commercial use only, and results computed from it (`europe`, and gaps filled from it) are adapted material, to be shared under the same terms. In the USA the gaps are filled from USGS data too, so a US run carries no FABDEM terms. Copernicus DEM (and its water body mask) is free for any use with its notice, as its rows above give it.

### Where the data comes from, and what the project changed

| Data | Good to know |
| --- | --- |
| FABDEM V1-2 (University of Bristol and Fathom) | Tiles from a public mirror on Hugging Face |
| Copernicus DEM GLO-30 (ESA, Copernicus) | From AWS open data |
| FABDEM and Copernicus DEM | Reprojected to the UTM zone of the search centre |
| Slovakia: DMR 5.0 and DMP 1.0 ([ALS on ZBGIS](https://www.skgeodesy.sk/geoportal-en/zbgis/als/)) | ÚGKK publishes each model only as one ZIP of 155–200 GB, so [tools/sk_tiles.py](../tools/sk_tiles.py) cuts them into 2 km cloud-optimized GeoTIFFs on the same 1 m grid (LERC, at most 5 mm error) with an `index.json` of sha256 sums |
| Wallonia: Relief de la Wallonie MNT and MNS | Cut by the project into its own 2 km tiles at 0.5 m and served from its [data server](#the-projects-data-server) |
| Every elevation tile in the cache | Stored within 5 mm ([How tiles are stored](#how-tiles-are-stored)) |

### OpenStreetMap and Natural Earth

| Data | Used for | Credit and licence |
| --- | --- | --- |
| OpenStreetMap | The coastline (via Overpass, [Geofabrik](https://download.geofabrik.de) extracts or the water polygons of [osmdata.openstreetmap.de](https://osmdata.openstreetmap.de/data/water-polygons.html)), the cliffs and crags of `--area cliffs`, named areas | © OpenStreetMap contributors, [ODbL 1.0](https://www.openstreetmap.org/copyright)<br>Report errors in the map data: https://www.openstreetmap.org/fixthemap |
| [Natural Earth](https://www.naturalearthdata.com) | The outlines of the countries and regions on the coverage map | Public domain |

### Orthophotos

Every map shows the attribution of its orthophoto, and a public site's *About and data licences* page lists every orthophoto's. Five of them:

| Orthophoto | Attribution | Licence |
| --- | --- | --- |
| SWISSIMAGE (Switzerland) | © swisstopo | Open government data, free use with attribution |
| ZBGIS (Slovakia) | © GKÚ Bratislava, NLC, CC BY 4.0 | CC BY 4.0 |
| PNOA (IGN Spain) | PNOA CC-BY 4.0 scne.es | CC BY 4.0 |
| USGS Imagery (USDA NAIP) | USGS The National Map: Orthoimagery (USDA NAIP) | Public domain |
| SPW ORTHO_LAST (Wallonia) | Source : Service public de Wallonie (SPW) - Orthophotos - Vues aériennes les plus récentes (2025-09-20) https://geodata.wallonie.be/id/dfc9f3a2-adff-4b7f-ab77-8a890c4cabbb | CC BY 4.0 |
