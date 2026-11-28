# Find a Line
This is an application that finds topographically valid highlines. It downloads elevation data for the area you choose and evaluates the potential of each raster pixel by applying a custom "maximum elevation formula" (or a physical sag estimate of the webbing).

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/coverage-dark.gif">
  <img src="docs/images/coverage-light.gif" alt="Where Find-a-Line sees in detail: the countries and regions with 1 m and 2–10 m data on a world map, everywhere else 30 m">
</picture>

Where the data is detailed and what that means for the lines it finds: the [coverage map](https://findaline.lukawski.org/coverage) (no sign-in needed; *Coverage map* below).

Where a country publishes airborne LiDAR data, the tool uses it: a terrain model (ground only) and a surface model including trees and buildings. Built in, and picked automatically from the location of the search:

| Country | Data | Grid |
| --- | --- | --- |
| Poland | GUGiK NMT / NMPT ([geoportal.gov.pl](https://www.geoportal.gov.pl)) | 1 m (NMPT 0.5–1 m) |
| Malta | Planning Authority LiDAR 2018 (2012 on request) | 1 m |
| Spain, incl. the Balearic and Canary Islands | IGN MDT05 / MDS05 (PNOA-LiDAR) | 5 m |
| Switzerland, Liechtenstein | swisstopo swissALTI3D / swissSURFACE3D Raster | 0.5 m (terrain also 2 m) |
| Slovakia | ÚGKK SR DMR 5.0 / DMP 1.0 (our own tiles, served by the project's data server: see *Data sources*) | 1 m |
| USA with Hawaii, Puerto Rico, US Virgin Islands | USGS 3DEP 1 m DEM (lidar; terrain only, no surface model yet) | 1 m |
| Alaska | USGS 3DEP IfSAR DTM (radar; terrain only) | 5 m |
| Austria | BEV ALS DTM / DSM (national edition) | 1 m |
| United Kingdom: England | Environment Agency LIDAR Composite DTM / first-return DSM 2022 | 1 m |
| United Kingdom: Wales | Welsh Government LiDAR 2020–22 DTM / DSM | 1 m |
| Germany: Lower Saxony | LGLN DGM1 / DOM1 | 1 m |
| Germany: Saxony-Anhalt | LVermGeo DGM1 / DOM1 | 1 m |
| Italy: South Tyrol | Province of Bolzano DTM / DSM (LiDAR 2004–2006 in the mountains) | 2.5 m |
| Germany: Hesse | HVBG DGM1 / DOM1 | 1 m |
| Germany: Mecklenburg-Vorpommern | LAiV DGM1 / DOM1 | 1 m |
| Luxembourg | ACT BD-L-Lidar2024 MNT / MNS (winter 2024) | 0.5 m, averaged to 1 m |
| Denmark | Klimadatastyrelsen DHM terrain / surface (needs a Datafordeler API key) | 0.4 m, averaged to 1 m |
| Finland, Åland | NLS elevation model 2 m (terrain only, no surface model) | 2 m |

Other countries can be added (see *Data sources*). Everywhere else in Europe (and the world) the tool uses 30 m global models (FABDEM and Copernicus DEM), which is enough for long lines only. NASADEM and your own raster files are supported too. The sea and lakes are filled in where the data has none, so lines between sea cliffs are found as well.

**Limitations and future scope**
- High-resolution data is built in for Poland, Malta, Spain, Switzerland, Slovakia, Austria, England, Wales, Lower Saxony, Saxony-Anhalt, Hesse, Mecklenburg-Vorpommern, South Tyrol, Luxembourg, Denmark (with an API key), Finland and the USA only; elsewhere the 30 m models find long lines only, at 5 m (Spain, Alaska) lines shorter than about 30 m are not reliable, and at 2.5 m (South Tyrol) lines shorter than about 15 m. On steep rock South Tyrol's 2.5 m surface model stands metres above its terrain model, so most lines there are marked as over trees or buildings.
- England and Wales have no open orthophoto: their maps show the map's own base layers. England's LIDAR Composite merges surveys of 2000–2022 and is not updated; newer surveys exist only as 5 km archives.
- In the USA there is no surface model yet: lines over trees and buildings are not recognised there.
- Trees and buildings are taken into account through NMPT (on by default, `--nmpt off` to skip it). Other factors that make rigging difficult are not.
- It would be nice to overlay with property maps.
- The math behind line dynamics is very nuanced and somewhat complex. By default we use a simple formula; the sag estimator (`--model sag`) models the webbing physically, but still with anchors at ground level.
- Because our formula always takes into account the elevation of the lowest anchor, the lines may be off-level, or required to be rigged shorter than shown on the map.
- Please be aware that our formula **does not** take into account the additional height required for a safe mainline failure.

## Learn More
- [Getting started: a first search, step by step](getting-started.md)
- [ISA calculators](https://www.slackline.app)
- [BC Tension calculator](https://www.balancecommunity.com/pages/tension-calculator)
- [Geoportal elevation data (NMT/NMPT)](https://www.geoportal.gov.pl/pl/dane/numeryczny-model-terenu-nmt/)
