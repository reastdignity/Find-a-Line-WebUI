# USA: elevation products, coverage and the surface model

What USGS 3DEP offers beyond the 1 m DEM the `usa` source was built on: the lidar DEMs at their original resolution (OPR, read by the app since 2026-11-27: the sections on OPR below), the point clouds (LPC) and the ways to get a surface model (DSM). Measured on 2026-11-07/08 after a user reported five US places where expected lines were missing; USGS's table of surveys (WESM) and the Seamless 1 m DEM on 2026-11-22. The fixes are written up as tasks in [tasks-usa.md](tasks-usa.md). What the `usa`, `usa_opr`, `alaska`, `alaska_ifsar` and `usgs10m` sources do now is in the roadmap, "United States (USGS 3DEP)".

## Summary

- **Terrain.** The 1 m DEM covers 96 % of the land of the conterminous USA (CONUS). OPR DEMs (94 %) and point clouds (95 %) come from the same projects, so they add little: about 2 % of CONUS land has OPR or point clouds but no 1 m DEM. Western Oregon is one such place, and three of the five reported places were there. There the app silently fell back to the 10 m DEM. Alaska has almost no lidar (4–7 % of points) but a statewide IfSAR DTM and DSM.
- **Surface model.** There is no ready national 1 m DSM. Three ways remain:
  - **Our own DSM from the point clouds (best).** The EPT copy on AWS covers 89 % of CONUS land, and a window of 9 km² is read in about 4.5 min (323 MB). The trial at the Oregon cove works, but it needs a filter on height above the terrain: the point cloud has a layer of noise at 400–500 m in class 1 (unclassified), not in the noise classes.
  - **The Planetary Computer DSM (2 m).** It covers 50 % of CONUS land, from projects of 2008–2020, often older than the 1 m DEM. It is an IDW of all points, so it stands a median 3.8 m below our maximum under trees, and it keeps the noise.
  - **Alaska's IfSAR DSM (5 m).** It covers all of Alaska, but only as ZIP files of 0.8–1.6 GB.
- **Where the 1 m DEM is missing, and what fills it** (measured 2026-11-22, [below](#where-the-1-m-dem-is-missing-and-what-could-fill-it)). Oregon lacks 1 m data on 28 % of its land and Washington on 17 %. Three things can fill holes, and not the same land: 1 m files that are in USGS's bucket but not in its index (1410 files; in Utah they are nearly all of the "holes"), the OPR DEMs (13 % of western Oregon's coast strip; all of Alaska's lidar), and the older 1/9″ DEM at 3 m (about 70 000 km² with no 1 m file; recounted on 2026-12-02, about 51 500 km² with no lidar the app reads). The user's decisions of 2026-11-22 close the section; the first of the three is read by the app since 2026-11-24, the second, the OPR DEMs, since waves B-1 to B-3 (`usa` and `alaska` in the 1 m DEM's holes, `usa_opr` alone: the sections on OPR below); the third, the 1/9″ DEM, is not used (the user, 2026-12-02: [below](#why-the-19-arc-second-dem-3-m-is-not-used)).
- **The table of surveys (WESM).** USGS publishes one row per survey with its dates, pixel size, CRS codes and the status of each product ([below](#wesm-usgss-table-of-surveys)). It names the 357 lidar surveys that have an OPR DEM and no 1 m DEM. Its height unit, pixel size and CRS code are not reliable for a single survey: the files decide.
- **The Seamless 1 m DEM (S1M) is not used** (the user, 2026-11-22): it is built from the same surveys as the 1 m DEM, beyond them it is backfill from coarser DEMs, and where both exist it is the worse input ([below](#why-the-seamless-1-m-dem-s1m-is-not-used)).
- **The 1/9″ DEM (3 m) is not used** (the user, 2026-12-02): about 51 500 km² of CONUS land has it and no lidar the app reads, about 130 km² of that is at 45° or more on the 10 m DEM (*est.*), and of five places with its real files, where the 1 m search found no line, it made spots at one steep place only, none of them in the 1 m search ([below](#why-the-19-arc-second-dem-3-m-is-not-used)).
- **Libraries for the point clouds:** laspy 2.7.0 (BSD-2, 2026-01) with lazrs 0.8.2 (MIT, 2026-07). Both have wheels up to Python 3.14 (lazrs 0.8.2 none for 3.15 on 2026-11-13, the Docker image's Python since that day) and no OSV advisories. The PDAL Python package is a source distribution that needs the native PDAL library.

## Coverage of the products

**Method:** a lattice of 1.5° over CONUS (as in the roadmap's count for the 1 m DEM) and of 2° over Alaska, plus six points on the Hawaiian islands. For each point, the TNM Access API was asked for a box of 0.01°.
- A point counts as US land where the 1/3″ DEM has a value there that is not 0. Read from the 1° file at that pixel, not from the product list: a 1° product also covers sea, Mexico and Canada.
- 26 such points in Mexico, Canada and the Great Lakes were removed by hand.
- That leaves 367 points in CONUS and 69 in Alaska.
- A "hit" means a product's footprint intersects the box.

| Product (TNM dataset) | CONUS (367) | Alaska (69) | Hawaii (6) |
| --- | --- | --- | --- |
| 1 m DEM (`Digital Elevation Model (DEM) 1 meter`) | 96 % | 0 % | all 6 |
| OPR DEM (`Original Product Resolution (OPR) Digital Elevation Model (DEM)`) | 94 % | 6 % (partly IfSAR) | not sampled |
| Point cloud (`Lidar Point Cloud (LPC)`) | 95 % | 4 % | all 6 (2017–2020) |
| Any of the three | 98 % | 7 % | all 6 |
| EPT copy on AWS (`usgs-lidar-public`, by its outlines) | 89 % | 6 % | – |
| Planetary Computer `3dep-lidar-dsm` | 50 % (12 points without an answer) | 1 % | – |
| IfSAR DSM (`Ifsar Digital Surface Model (DSM)`) | – | 100 % | – |

- **No lidar at all (8 CONUS points).** Tribal and restricted land: Tohono O'odham, Navajo, Hualapai, Uintah-Ouray, Fort Belknap, the Nevada ranges. Also western Oregon and a patch of Montana, both still in progress.
- **Point clouds or OPR but no 1 m DEM (6–7 points).** Western Oregon (`OR_Western_D23`, `OR_YAMBO_OLC_2010`), South Dakota (`SD_FY17_NRCS_Lidar_QSI_2017_D17`), Montana (`MT_DNRCphase1_2018_C21`), Colorado gaps (`CO_CONMGaps_D24`) and Mississippi (`NRCS_Lauderdale_MS_07m_NPS_LiDAR`). These are the only places where OPR or our own point-cloud work would add terrain.
- **1 m DEM but no point cloud or OPR listed (9–14 points).** The API lists only some products of these projects. This does not matter where the 1 m DEM exists.
- **Same project.** At 321 of 343 points the OPR DEM and the point cloud come from the same project. The point clouds can be paired with the terrain of the same survey.
- **Age of the point clouds.** The newest point cloud at a point is from 2016–2020 at 57 % of the points, and from 2021 or later at 40 %. At 47 % of the points there is more than one project, so a DSM has to be taken from the same project as the terrain.
- **Year of the EPT copy.** At 68 % of the points the newest EPT resource is from the same year as the newest DTM, or one year off. At 17 points it is 6 or more years older. The roadmap's note that it lags (Yosemite 2019, Colorado 2023 missing) still holds in places.

## OPR DEMs: formats

A sample of 30 OPR files, the newest at every 12th point:

| Property | Found |
| --- | --- |
| Resolution | 0.5 m (10), 1 m (13), 2 m (6), 3 m (1) |
| Horizontal units | metre (23), US survey foot (6), foot (1) |
| CRS | mostly NAD83(2011) / UTM; also State Plane in feet (California, Colorado, Kentucky, Illinois, Wisconsin, Michigan), Montana State Plane, Albers (EPSG:6350) |
| Vertical datum | 21 compound CRSs with NAVD88; 9 horizontal only, so the vertical unit has to be assumed (a State Plane in feet may also have heights in feet) |
| Tiles | 0.75–2.5 km, 1–27 MB; one exception, `Eastern_MN_State_LiDAR_Phases_3_4_and_5`: a single 3 m file of 36 351 px (3.4 GB) |
| Layout | GeoTIFF, tiled 256 or 512 px, so they can be read in windows by HTTP range requests like the 1 m DEM |

**Pixel origin.** At the Oregon coast (`CA_West_Coast_LiDAR_2016_B16`, 0.5 m) the pixel edges lie on whole metres. Other projects were not checked.

## WESM: USGS's table of surveys

USGS keeps one table of every lidar and IfSAR survey of 3DEP, the "Work unit Extent Spatial Metadata" (WESM): a row per work unit, which is a survey or one block of a large one. Read in full on 2026-11-22; the OPR layer reads it since wave B-1 ("OPR read by the app" below).

- **Where.** `https://prd-tnm.s3.amazonaws.com/StagedProducts/Elevation/metadata/WESM.csv` (2.3 MB, 3308 rows) and, with the outlines, `WESM.gpkg` in the same folder (3.8 GB). Both carried that day's date: USGS says "A new WESM is written almost daily as more lidar projects are processed and published" (https://www.usgs.gov/ngp-standards-and-specifications/3dep-spatial-metadata).
- **Which row a file belongs to.** An OPR file's URL lies under the row's `sourcedem_link`. Matching by the URL's folders (`/OPR/Projects/<project>/<workunit>/`) against `project` and `workunit` missed 13.5 % of the files of an Illinois box (hyphens in the names; one Montana survey has no work unit folder).
- **The 28 columns:** `workunit`, `workunit_id`, `project`, `project_id`, `collect_start`, `collect_end`, `ql`, `spec`, `p_method`, `dem_gsd_meters`, `horiz_crs`, `vert_crs`, `geoid`, then for the point cloud (`lpc_`) and the OPR DEM (`sourcedem_`) a `pub_date`, `update`, `category` and `reason` each, for the 1 m DEM (`onemeter_`) and the seamless DEM (`seamless_`) a `category` and `reason` each, and `lpc_link`, `sourcedem_link`, `metadata_link`.

**What it answers that the files and the TNM API do not, or only one file at a time:**

| Question | Column | Found on 2026-11-22 |
| --- | --- | --- |
| The survey's year | `collect_start`, `collect_end` | Filled for every row with an OPR link. The TNM API gives OPR products the publication date 1899-12-30 (the four files at the Oregon cove), so the year cannot come from there |
| How it was measured | `p_method` | linear-mode lidar 2773, IfSAR 432 (429 of them Alaska), Geiger-mode 60, topobathymetric 32, bathymetric 6, single photon 4, flash 1 |
| The horizontal CRS | `horiz_crs` (an EPSG code) | Among the 357 surveys below: 68 different ones; 2 are not EPSG codes (`102218`, an ESRI code, and `Custom`) |
| The unit of the heights, as the table states it | `vert_crs` (an EPSG code) | 5703 (NAVD88, metres), 6360 (NAVD88, US survey feet), 8228 (NAVD88, feet), and for the islands 6640 to 6642 (metres); a few rows say `Unknown`, `Ellipsoidal` or a local sea level. Not reliable for a file: see "What it does not tell" |
| The OPR DEM's pixel | `dem_gsd_meters` | See the table below; empty in 113 rows with an OPR link |
| The point density | `ql` | Of all lidar rows with an OPR link: QL 2 1164, QL 1 801, QL 3 230, QL 0 9 |
| Which products the survey qualifies for | `sourcedem_category`, `onemeter_category`, `seamless_category` | "Meets", "Meets with variance", "Does not meet", "Pending publication" ("Expected to meet" for the OPR DEM), each with a reason |

**The surveys with an OPR DEM and no 1 m DEM.** A lidar row with a `sourcedem_link` whose `onemeter_category` is neither "Meets" nor "Meets with variance":

| | All lidar surveys with an OPR link (2207) | Of them without a 1 m DEM (357) |
| --- | --- | --- |
| Why no 1 m DEM | – | "LPC does not meet" 277; "Pending publication" (awaiting the vertical accuracy assessment) 54; "Source DEM does not meet" 23; others 3 |
| Heights in feet (`vert_crs` 6360 or 8228) | 767 | 184 |
| Vertical CRS unknown, ellipsoidal or local | – | 7 |
| Pixel | finer than 1 m 1118; 1 m 832; over 1 to 2 m 98; over 2 m 46; not given 113 | up to 0.76 m 77; to 1 m 98; to 2 m 97; over 2 m 46; not given 39 |
| Point density | QL 2 1164; QL 1 801; QL 3 230 | QL 3 230; QL 1 78; QL 2 45; other 4 |
| Flown (`collect_end`) | – | 2003 to 2016: 261; 2017 to 2023: 45; 2024 to 2026: 51 |
| Most rows | – | Indiana 70, Illinois 61, Minnesota 37, Kansas 15, Oklahoma 13, Missouri 13, Montana 12, North Carolina 11, Oregon 10 |

- The 277 are mostly old county lidar of the sparsest class. Much of it lies under newer surveys that have a 1 m DEM, so a row of this table does not mean a hole in the 1 m DEM: only the 1 m DEM's own coverage says where OPR adds terrain.
- The 54 pending ones are new surveys whose 1 m DEM USGS has not published yet. Western Oregon's `OR_Western_D23` (2024, 0.5 m) is among them; the Oregon cove's own survey, `CA_WestCoastElNinoUTM10_2016`, is "LPC does not meet".

**What it does not tell:**

- **"Meets" is not "published".** The surveys of 2021 to 2023 at Mount Juneau (`AK_Juneau_Landslide_*_2021`, `AK_SELandslides_2_D22`) are "Meets" or "Meets with variance" for the 1 m DEM, and the TNM API lists no file of the 1 m DEM anywhere in Alaska (0 in the box −170..−130, 54..71.5). A status is a hint; what exists is what the TNM API lists.
- **Where a survey lies.** The CSV has no outlines; they are in the 3.8 GB GeoPackage, or follow from the boxes of the survey's files in the TNM API.
- **The pixel of every file.** At the Oregon cove the files measured 0.5 m (above) and the row says 1 m. Checked on 30 surveys: wrong for 3 of the 26 with a value (the cove; `MI_Muskegon` 0.28 against 0.91 m; `MT_Bitterroot` 3.28, its 1 m written in feet). A file's header is the authority.
- **The unit of the heights, reliably.** Measured on 2026-11-22 by comparing a window of each survey's file with the 1/3″ DEM (a wrong factor is off by metres). Of the surveys the table calls feet, those delivered as one or two big files measured **metres in 18 of 19**; those delivered as tiles measured feet in 13 of 13; the 11 it calls metres measured metres. 23 of 30 files carry no vertical CRS, so the header cannot say either. A reader that trusted `vert_crs` would make about 98 of the 357 surveys 3.3 times too low (*est.*, 77 to 104; the tiled ones could hide up to 18 more): the unit has to be measured per file.
- **The position.** `horiz_crs` is wrong for 1 of 29 files (an Illinois survey: the table says 4269, the file is State Plane in feet). 10 of 30 headers carry a WKT that matches no EPSG code, at the right place: the header is the authority here too.

**How the OPR DEMs are delivered** (one bucket listing per survey, all 357): 192 come as one or two files; 154 have a file over 1 GB, 62 over 4 GB, the largest 29.6 GB; 3 have no `.tif` under their link. They are tiled, so a window can still be read.

**Alaska's lidar** covers 3.4 to 3.7 % of the state's land (55 216 km² by the boxes of its files, 2026-11-22), and the circle of the regression case at Mount Juneau (R24, removed 2026-12-01) lies wholly inside a survey of 2023 at 0.5 m. It is published as OPR only: 53 lidar rows with an OPR link, flown 2013 to 2025, at 0.5 m (22), 1 m (13), 3 feet (9) and 1.5 feet (7), two without a pixel size, QL 1 or QL 2 but for three. They cover Anchorage, the Fairbanks borough, the Matanuska-Susitna borough, Juneau and the south-east (Glacier Bay, Prince of Wales Island, the Tongass landslide surveys), blocks of the North Slope, the Yukon-Kuskokwim delta, Lake Peninsula, the west coast after typhoon Merbok, and native villages. Eleven older surveys (2007 to 2012) have no OPR link.

## OPR read by the app (wave B-1, 2026-11-27)

The source `usa_opr` (single searches, not on the public site) reads every lidar OPR DEM of 1 m or finer through the
layer `OprBlocks` (`sources/layers/tnm.py`): the TNM index's OPR answers per 0.25° tile (`usa/sheet-index/opr/`), each
file placed in the NAD83 / UTM zone under the centre of its box and cached as 1 km blocks of 1 m
(`usa/3dep-opr/epsg269xx/...`), newest survey first (WESM's `collect_end`). Each file is brought onto the block by
its own header's pixel (copied, averaged below 0.75 m, cubic from 0.75 to 1.001 m: docs/resampling.md, "When a
block or a file is read"). `usa` itself did not read OPR in this wave; it does since wave B-2 (the stack below).

**WESM** is cached as `usa/sheet-index/wesm/WESM.csv` (fetched once by a search when none is cached; renewed after
28 days by `cache update usa` and by a renewal over a layer that reads it, asked with its ETag: 0 bytes when
unchanged). Since wave B-2 a `usa` download row and `country run`'s renewal renew it too (the stack below).
The layer's cached index answers are asked again by `cache update usa` after 28 days, as the 1 m DEM's (the user's
D3a, "every month").

**The survey record** (`usa/sheet-index/opr-surveys/<work unit>.json`, `sources/layers/oprsurveys.py`), made when an
index answer naming the survey is first read: the year, the height unit and its factor or "undecided", the pixel
of the sampled files, why it is not read. Rule "highest+fixed-5": the headers of up to five of the answer's files of
the survey spread by name, then up to five windows of 200 m on them, each file's at its highest ground (its
smallest overview, when at most 1024 px) and at fixed points by turns; the first window whose wrong reading (metres
or feet against the 1/3″ DEM) is off by more than 3 m and five times the right one decides. A survey is left out
and named once per run when its unit is undecided, its sampled pixel is coarser than 1.001 m, it is not lidar, its
files have no projected CRS, or a file of it was cut at 4 GB (below). A file of a readable survey is still read by
its own header (fix round 1, the user's D4): left out and named only for its own pixel above 1.001 m, a geographic
or missing CRS, rotation terms, or another horizontal unit than the sampled files' (below).

**The rule's choice** (gate B-1a, measured 2026-11-27 on the 45 surveys of gate 0 with a known unit and 20 more of
the 357 drawn by a fixed seed; raw numbers in the task's local notes):

| Rule | Right | Wrong | Undecided | Requests a survey (median) |
| --- | --- | --- | --- | --- |
| one window at the middle file's centre | 37 | 0 | 8 | 6.5 |
| three files, majority | 32 | 0 | 13 | 13 |
| three files, every deciding window agrees | 42 | 0 | 3 | 13 |
| five windows at the steepest 200 m by the 10 m DEM | 38 | 0 | 7 | 10 |
| five windows at the highest 200 m by the 10 m DEM | 37 | 0 | 8 | 10 |
| five windows at each file's highest ground by its own overview | 44 | 0 | 1 | 8.5 |
| **as built** (highest ground and fixed points; `make_record` replayed on fix round 1's code, and again on round 2's (b432c23b: the same outcome for each survey, none of the 45 sampled in two units)) | **40** | **0** | **0** | **10** (3.1 s) |

As built, the other 5 of the 45 (`MI_MuskegonCo_2013`, `HI_Oahu_2012`, `IL_District4_Peoria_2014`,
`NC_SandyLot9_2014`, `IL_12_County_OgleCo_2008`) are left out because a sampled file of theirs was cut at 4 GB
(below); before that check went in the same rule decided all 45 right (the replay on fix round 1's code: 446
requests, 93 MB). The
one-window and majority rules leave the cove's survey (coastal, its middle file at sea level) undecided; the built
rule decides it in metres. The windows chosen by the 10 m DEM often land where the survey's file has no data. Of
the 20 new surveys the built rule left two undecided (flat Louisiana coast). **Of the 357 surveys without a 1 m DEM,
about 212 are left out** as the built rule gives them (*est.*: about 180 have a pixel coarser than 1.001 m by the
file's header, scaled from WESM's pixel classes with the sample's headers; about 21 more are undecided, 4 of the
sample's 34 surveys of 1 m or finer; about 10 more have a file cut at 4 GB: 10 of the 15 below are 1 m or finer by
WESM, and all 5 of them that were checked are cut).

**One factor for a survey, guarded per file.** The height unit is measured once per survey. A survey that mixes a
mosaic in metres with tiles in feet (gate 0 met one) would be read 3.28 times off for part of it, so the reader
leaves out a file whose horizontal CRS's linear unit is not among those of the files the unit was measured on, and
names it (`windows._opr_file`, `oprsurveys.units_of`). It is a heuristic: a file in feet horizontally with heights in
metres beside files in metres would be left out too. Its limit: a survey whose sampled files are themselves in
metres and in feet is not read at all ("its files are in metres and in US survey feet, one height factor cannot
serve both", fix round 2), and the sampled units' classes are in the blocks' key ("1" for metres, "0.3048" for the
foot and the US survey foot alike: `oprsurveys.unit_class_texts`, fix round 4), so a record made again with another
class of units reads its blocks again, and two caches whose samples of a mixed-feet survey differ write the same
units text. Its height factor is in the key too (x0.3048 or x0.3048006096, the first deciding window's file's foot),
so two such caches may still name its blocks differently, their heights 2 ppm apart. Units are compared at a relative 1e-5 (`windows.UNIT_REL_TOL`, in the record and in the
guard, fix round 3): the foot and the US survey foot (2e-6 apart) are one unit, and so is a header that stores a
rounded 0.3048006, so a survey mixing State Plane CRSs in "ft" and in "ftUS" is read as before round 2 (its height
factor is measured, and every file is placed by its own CRS).

**A survey whose measurement failed.** Its failure is kept for a day (`<work unit>.failed.json` beside the records,
with the count of failed measurements in a row) and it is not measured again within it. During that day an answer
naming it counts as failed, as an index that cannot be asked (`tnm.SurveyNotRead`): a search uses the cached blocks,
`cache update` fails the tile and writes nothing (not its answer, not a block without that survey, no prune), so the
tile is still due the next day. The rule as built (the user's decision of 2026-11-27, "Wait 3 days, then skip it"):
the first and the second failed measurement block the survey's tiles (each at least a day after the one before);
**the third failed measurement in a row** (no success between, none more than 28 days after the one before) records
the survey as not read at once, so its tiles are unavailable for about two days. Its record says "could not be
measured on 3 days, last: <the error>; measured again from <date>": from then on its answers are read without it, as
for any survey not read (the tile's other surveys are read, the survey is named once per run, `cache update` works
again and makes the blocks under it from what is left). 28 days later (the OPR answers' `update_ttl_days`, one
constant: `oprsurveys.RECORD_SKIP_DAYS`) the first answer read that names it (a search's, a renewal's or `cache
update`'s) measures it once more: a success writes its record (its items return, the blocks under it get new keys and
are read again), a failure skips it another 28 days at once. A failed measurement is not counted only when nothing of
it answered, none of its requests could connect, and one probe of WESM's host (a HEAD) cannot connect either: this
machine without a network (`MeasurementNotReached`, `_wesm_host_reached`); it is kept for the day, and at a retry
after the skip it keeps the skip and tries again a day later. A survey's own file on a host this machine cannot reach
while WESM's host answers counts (the fourth code review's finding 1). Left: USGS's bucket itself unreachable from
this machine for weeks counts nothing, and nothing of OPR can be read then anyway.

**A block's files** are those listed in the index tiles its square grown by 5 m meets, whose box projected into the
zone meets that square: one rule for a search, for every kind of grid, and for `cache update`, which checks every
cached block whose tiles hold the one it renews (fix round 2, the code review's N2 and N5).

**Files cut at 4 GB.** 15 of the 357 surveys have a largest file of 4,294,96x,xxx bytes, at the limit of a classic
TIFF (`IL_12_County_KaneCo_2008`, `IL_JoDaviessCo_2008`, `IL_District4_Woodford_2014`, `IL_District4_Peoria_2014`,
`IL_District4_Tazewell_2014`, `OK_Area1_1A_2011`, `KS_Lidar_1_B2_2013`, `KS_Lidar_1_B3_2013`, `KS_Lidar_1_B6_2013`,
`MI_MuskegonCo_2013`, `HI_Oahu_2012`, `NC_Sandy_L15_2014`, `NC_Sandy_Lot8_2014`, `NC_Sandy_Lot10_2014`,
`NC_Sandy_Lot11_2014`). `MI_MuskegonCo_2013`'s file holds its full-resolution tiles down to about the middle of the
image and none after (offset 0: GDAL reads them as nodata without an error), while its overviews cover all. Such a
survey is left out and named (`oprsurveys.cut_at_4gb`: a classic TIFF of at least 2^32 bytes less 64 KB whose last
tile has no offset; only the record's sampled files are looked at, and the count of 15 looks only at each survey's
largest file within 64 KB of 2^32; `NC_SandyLot9_2014`'s file of 4.7 GB, a classic TIFF beyond the format's limit,
is caught too).

**Reading blocks** (gate B-1a): a 1 km block costs 2-16 requests and 1-10 MB from tiles and from mosaics of 21.8 and
29.6 GB alike, 2-7 s; the process grows by 45-80 MB at most while reading, and a file kept open over several blocks
holds 6 to 18 MB more a block (GDAL's cache of its decoded tiles).

**`check_source`'s "files" check** compares each sampled block with its file read by the method the file's own
header takes, times its survey's factor (fix round 1). Before that it read the file by nearest and without the
factor: 15 m off at the cove (a 0.5 m pixel against the block's 2 x 2 mean at a cliff) and 2,044 m in Montana
(heights in feet against metres) on 2026-11-27. It still says WARN (2026-11-27): max 0.51 m at the cove and
0.31 m in Montana, "equal" 1.5 % and 0.4 %. "Equal" counts exact equality, which tiles kept within LERC's 5 mm
seldom show: 99.96 to 100 % of the cove's sampled pixels and 83 to 99 % of Montana's are within 1 cm. Each maximum
lies on the edge row of the one file the check compares with, where the check warps that file alone and the reader
warps the joined window. Inside a file, the cove's blocks (average) equal it to 5 mm. Montana's 2018 survey
(0.9144 m, cubic) differs inside by up to 4.9 cm, because GDAL's warper takes the kernel's scale from each chunk's
source window. A file warped alone has a window cut to the file, so it gets another scale than the joined window.
With the scale fixed (`XSCALE`, `YSCALE` 0.9144) the two are equal, and the reader's block lay within 8.4 mm of
that. The error threshold plays no part (6e-5 m). `compose_opr` run again gives the cached tiles to 5 mm. Since fix
round 2 the reader fixes the scale at the file's pixel ratio (the user's decision of 2026-11-27,
docs/resampling.md), and the check uses the same scale. It still says WARN (2026-11-27): 0.51 m at the cove as
before (average) and 0.31 m in Montana, "equal" 1.5 % and 1.2 %. Every maximum lies on a file's edge row, and more
than 4 pixels inside a file both places now equal the files to the cache's 5 mm (Montana's 2018 survey: 4.9 cm
before). On the same Montana tile the joined block and the file warped alone lie 0.06 mm apart (3.7 cm before), the
check's warp of the file 0.12 mm from them. The edge rows stay: the check warps one file alone, and the reader joins
it with its neighbours.

**Not every OPR survey is in the TNM index.** At `CA_E_SanDiegoCo_2016`'s files (2.5 ft, State Plane) the index's OPR
answer names three other surveys (`CA_SanDiegoCo_1_D24`, `CA_CaliforniaGaps_4_B23`, `CA_SanDiego_2015_C17_1`) and
none of this one's 499 files: `usa_opr` does not see such a survey.

## OPR in `usa`'s terrain: the stack (wave B-2, 2026-11-28)

`usa.nmt` is `Stack(USGS_1M, USGS_OPR)` (`sources/layers/stack.py`; the user's D1, "second member of usa's
terrain"); `alaska.nmt` is the same object since wave B-3 ([below](#alaska-on-the-stack-wave-b-3-2026-12-01)),
and `usa_opr` reads OPR alone as before.

- **The cover:** an OPR block is wanted over a square where the 1 m DEM lists no block, records one `missing`, or
  holds a cached block whose count of valid pixels is below its pixels (`stack.partly_empty`, the user's "Every partly
  empty block"); a listed 1 m block not cached yet counts as full. The user kept it so on 2026-11-29 ("Keep as
  built"), also where a block's empty pixels lie outside a search's grid, at its measured cost: R94 fetches 3 OPR
  blocks, 3.9 MB, that write nothing in its grid (the code review's C4). Squares compare on one lattice where the two share
  it, else by their boxes. When the 1 m index cannot be reached a square is wanted only by what is known (a cached
  partly empty block, a `missing` row): no OPR on a guess.
- **The counts** live in a table `counts` of `usa/index.sqlite` beside `files` (whose 11 columns stay), made on first
  use, stored as they are taken (in batches) and ignored when the file's size or time changed. The table appears in
  that file with the first `usa` run, an `alaska` download of a 1 m block or a `cache update` of 1 m blocks (the 1 m
  layer is one object for `usa` and `alaska`, and the five US sources share the index: accepted by the task's planner, the core review's F3). The first pass over
  a cache whose 1 m blocks were cached before reads each one once: about 8 ms a block (R22's nine), so Utah's about
  200,000 blocks take about half an hour, once (an estimate); afterwards a cover reads only the table (R22's grid: 74
  ms the first time, 4 ms after).
- **The download** runs in two phases (`download_layers`): the 1 m DEM as before, then OPR listed per wanted square
  only (the answers of the index tiles holding an uncovered part of the grid; none over complete 1 m data) and read
  block by block. The mosaic places the 1 m DEM's files as before, then the OPR blocks the index lists now for the
  wanted squares; a cached block of another key (a file USGS withdrew, a survey left out, a new key recorded
  `missing`) is placed only for a square whose answers cannot be read that day.
- **When OPR cannot be read** (an answer or a survey unavailable, a block that fails after its retries): a search, a
  job or a profile goes on with one printed line, the cached OPR blocks of those squares and the fallback; a download
  row downloads the 1 m DEM and what OPR it can, names what failed and is not finished, and after three passes with
  the same failure (about 30 minutes) it needs attention like any failing tiles (the user's "As built: needs
  attention" of 2026-11-29; the code review's C6); a country tile fails (its two
  attempts), and `country run --retry-failed` puts the failed tiles back to pending. The 1 m DEM's own failures are
  what they were.
- **The record:** run.json's data names the 1 m DEM as before and OPR's blocks only where they wrote a pixel;
  `terrain_sources` (when a fallback or a neighbour filled land) gives OPR its own share, "USGS 3DEP (lidar source
  DEMs, OPR)"; the 1 m DEM's entry is left out when its share rounds to 0 at the record's four decimals and OPR
  gave land (the user's answer of 2026-11-29: the result's note then names OPR, not a product with nothing there).
  The estimate counts OPR only over wanted squares whose answers are cached and says "at least" when its part is
  not known ("3DEP source DEMs, OPR (terrain): not known before the download" when nothing of it is counted); the
  download limit is checked on it alone.
- **The delete (W2):** cached OPR blocks under cached, counted, full 1 m blocks that the 1 m index's cached answers
  list now (a cached 1 m block of another key covers nothing; under an index tile whose 1 m answer is not cached
  nothing is deleted) go at the end of a download pass, at the end of `cache update` and at `country run`'s renewal
  step, never by a search; a `usa_opr` search there fetches them again. The 1 m DEM's key of a block depends on the
  grid that lists it (a block takes the files that meet it inside the grid, as on `main`), so a row and a search at
  a state's edge can list one square under two keys, and an OPR block deleted there may be fetched once more: rare,
  and the 1 m blocks themselves already alternate so (the second code review's D1). The renewal asks the OPR answers already
  cached only (the user's "Only cached answers, as built").
- **Requests besides the blocks:** a `usa` row's start and `country run`'s renewal fetch WESM once (2.3 MB on an
  empty cache) and then every 28 days with its ETag, also where no OPR block is wanted (the renewal walks the
  stack's members: accepted, the code review's C7). A row on an empty cache first makes wave A's list of the 1 m
  files the TNM index does not list: a listing of USGS's bucket and the TNM index, about 1,100 requests (989 and at
  least 118 on 2026-11-28; `FINDALINE_USA_UNLISTED_RENEW=off` skips it, as the tests do).

## Alaska on the stack (wave B-3, 2026-12-01)

`alaska.nmt` is `usa`'s stack, the same object (the user's D7). USGS publishes no 1 m DEM in Alaska, so its lidar
comes from OPR; the day a 1 m DEM appears there it wins as the stack's first member. The source is named "USGS 3DEP
(lidar, Alaska)", its row "Alaska, where it has lidar | USGS 3DEP lidar DEMs, 1 m or finer", and it credits OPR beside
the 1 m DEM; a result's terrain line names OPR's share as `usa`'s does ("53.6% USGS 3DEP (lidar source DEMs, OPR),
46.4% USGS 3DEP (Alaska IfSAR 5 m)"): the user's answers of 2026-12-01.

- **What is read** (gate B-3a, 2026-12-01, one sampled answer per survey): 48 of Alaska's 53 lidar surveys with an OPR
  link, 53,478 of their 65,609 files. Units: metres 30, US survey feet 18. Pixels: 0.46 to 0.5 m 28 (averaged), 0.91 m
  10 (cubic), 1 m 10 (copied). CRS: UTM zones 2 to 8 or Alaska's State Plane zones; none west of 180°. Five are not
  read, each "its height unit could not be told": four on the flat west coast (`AK_Yukon_Kuskokwim_2016`,
  `AK_TyphoonMerbokNV5_1_F23` and `_2_F23`, `AK_NativeAKVillages_1_D22`), where the ground is so low that the reading
  in feet differs from the one in metres by only 1.5 to 2.9 m, under the 3 m the rule asks; and `AK_JUNEAU_2013_2014`,
  two mosaic files whose measured windows hold no data. A survey's verdict comes from the first answer that names it
  and is kept: `AK_NativeAKVillages_1_D22` was read ("metre") from another index tile's files.
- **`--source auto`** takes `alaska` where a lidar file's box of the stack reaches into the search's own circle or
  area (the 1 m DEM's answers, then OPR's answers, WESM and the surveys' records, of every index tile under it),
  `alaska_ifsar` where none does (most of the State), with the reason "alaska has no terrain data in the search's
  area". The measure is the shape itself, not its bounding box: a file's box counts when it overlaps the circle
  or the area with an area, not when it only touches it (the user's answer of 2026-12-02, `Source.data_in_extent`,
  `versions.SearchShape`; `plan_search` passes `area.shape_wgs84()`, every other caller and every other source
  with `instead_without_data` keeps 2 km around the centre and its reason "near it"). A circle partly on lidar
  stays `alaska`, its lines only on the lidar part; it goes by the files' boxes, so a circle that only reaches
  into a box's empty corner can still take `alaska` and find no line. Two kinds of "not known" have two
  outcomes (the user's answers 2, 5 and 6 of 2026-12-01):
  - An answer not had (the 1 m DEM's or OPR's index answer; WESM not cached and not fetched, or its lock not got: the
    request errors that end as None): the search stops before any download with the user's sentence,
    the same on the command line, in the form's estimate and as a job's failure: "USGS's index did not answer, so it
    is not known whether this place has lidar data. Try again later." (`Source.stop_when_not_known`, the text
    `error.lidar_not_known`). A machine without a network and without the place's cached answers gets it too; a place
    whose answers are cached asks nothing. A fault of this machine (the disk, the cache index, a survey record's
    lock or write) is no "not known": it fails the search as it does for every other source. One exception, left
    as B-1 built it: USGS's table of surveys that cannot be written (a full disk, no permission) is raised as an
    index not available (`oprsurveys.fetch_wesm`), so an uncached place then ends in the stop and its sentence
    (docs/known-bugs.md). The first failure met in the index tiles' order decides: a failed fetch met before a
    survey's failed measurement stops the search, also at a place with lidar in the cache.
  - A survey near the place whose measurement failed today (`tnm.SurveyNotRead` of a failed measurement,
    remembered for a day; its short cause on the reason line, the command line's and a job's log): no stop
    (the user's "Cached lidar keeps lidar", 2026-12-02). A search with lidar blocks of the stack (either member)
    already cached in its circle or area keeps `alaska` (the reason: "the centre is in US; alaska's lidar survey <work unit>
    could not be read today, so the lidar blocks already in the cache are used"): the search reads its cached blocks
    (for the squares whose answers fail, the mosaic places the blocks as they lie in the folder: wave B-1's rule),
    also a cached block of the very survey that failed, as `usa` reads it; the squares not cached yet are filled
    from the IfSAR model that day, which the warning about coarser terrain shows; its own note on the result (below). A search
    without any takes `alaska_ifsar`, the reason naming the survey, and warns on the command line, in a job's
    messages and in the form's bar, which writes the estimate's warnings out: "USGS's lidar survey <name> could not be read today, so this search uses the
    5 m radar model. Try again tomorrow for lidar." (`error.lidar_survey_not_read`), and the run stores it
    (run.json's and the head's `source_notes`), so the finished result shows it as a note above the coarser
    terrain's (`ui.result.lidar_survey_not_read`, reworded by the user on 2026-12-02: "USGS's lidar survey <name>
    could not be read on the day of this search, so it ran on the 5 m radar model (IfSAR). A later search may get
    lidar."). A place kept on its cached lidar stores a note of its own for the result,
    `lidar_survey_not_read_cached`: "USGS's lidar survey <name> could not be read on the day of this search. The
    search used the lidar already in the cache; the rest of the area comes from the 5 m radar model (IfSAR)." (the
    user's words of 2026-12-02; no text
    for the form; its reason line says it on the command line). runs.js carries `source_notes` too, as it
    carries `access_skipped`: meant, the list of runs is the page's view of run.json). "In its circle or
    area" (`TnmBlocks.cached_near` with the shape): the cached blocks' folders under the shape's bounds, and a block
    counts when its 1 km square, in its own CRS, overlaps the shape there by the same rule as a file's box
    (`SearchShape.reached_by`), whatever its data, its key or its survey (no answer read, no request); so its data
    may lie outside the shape, within that block's 1 km square. This measure is the user's answer of 2026-12-02
    ("The search's circle or area": the same measure as on any other day); it is chosen in one call in `choose.py`.
    Without a shape (callers other than `plan_search`) both keep 2 km: a block whose square lies within 2 km of the centre (a straight distance, data up
    to about 3.4 km away), a file within 2 km on each axis.
    The days: the cache rule and the note hold on a survey's first two failed days. The third failed measurement
    writes a "not read" record and the survey is left out for 28 days: a place only it covers then takes the radar
    model with the plain reason ("has no terrain data in the search's area"), its cached blocks are not read, and nothing on
    the site names the survey. Other readable lidar in the search's area that is not cached cannot keep `alaska` on a
    failing day: a failed measurement fails the whole answer of its index tile (wave B-1's rule, kept), so the
    download could not list it.
  - `usa` keeps its source when it is not known, as before; `--source alaska` given by hand never asks.
- **A cold source choice** (the gate): 12 to 27 s where the place's index tile lists OPR (WESM, 2.3 MB, and 9 to 75
  measurement requests), 2 s where it lists none, 0.3 s warm. The public site's quick lane, which runs it for the
  form's estimate, allows 120 s (`settings.PUBLIC`); not measured on the server. The time to the stop, measured on
  2026-12-01 against a local stand-in for USGS's index (cold, the command line's path): 2.8 s when it answers 504
  at once (three attempts with the backoff); 363 s when it accepts the connection and never answers (three
  attempts of 120 s). Read from the code, not measured: in that case the public form's estimate ends at its 120 s
  with "No estimate: time limit: stopped after 120 s" (jobs.py's lane limit, the form's "unavailable" state),
  without the sentence, and a job's download phase (its limit 3600 s) shows the sentence after about 6 minutes.
- **The choice's cost by the search's shape** (wave B-3, fix round 4): it asks both members' answers of every
  index tile under the circle or area (OPR's tiles grown by its 5 m reach), WESM and the measurements of every
  survey those answers list, all of them before any is tested, so a failed answer or a survey that cannot be
  measured anywhere under the shape decides as the download would meet it. The estimate itself asks USGS nothing
  for OPR (`estimate_where`: cached answers only), and the download then asks those tiles again only from the
  cache; where the choice ends on `alaska_ifsar` nothing later asks them. Measured on 2026-12-02 (fresh, empty
  cache, `search.plan_search` with the public site's limits as the quick lane plans, a drawn disc of 99.9 km² at
  R114's centre): 2 index tiles per member, 4 surveys measured, 28.1 s cold with 80 USGS requests (TNM's API 4,
  prd-tnm.s3.amazonaws.com 76: WESM and the measurements) and Nominatim 1; warm, in a new process, 0.4 s and no
  request; `alaska` chosen. From the code, the most index tiles per member under the shapes the public site lets
  through to the choice (`area_km2_max` 100, 200 since 2026-12-14, and `bbox_km_max` 75 are checked before it), over
  positions: a disc of 100 km² 4 at 58° N, 6 at 70° N; a strip 75 km east-west 14 and 18; north-south 8 and 8; two
  discs of 50 km² 70 km apart east-west 8 and 8; a diagonal strip across a 75 km box 11 and 14. These are the shapes
  counted, not a bound: an area of many small parts or a comb under 100 km² can still put a piece under every tile
  of a 75 km box, 28 at 58 to 61° N, 32 at 65° N and 36 at 70° N per member (what round 3's box asked for any shape
  that wide). A disc of 200 km² (the area limit since 2026-12-14) was not counted.
- **The box limit after the choice** (main's `box_mpx_max`, read from the code, not changed): `_check_box_grid` runs
  after the source is chosen, on the chosen source's grid. An Alaskan area with lidar in it now takes `alaska` at
  1 m, so a box over about 13.7 km a side (190 Mpx with its margin; 500 Mpx, about 22.3 km, since 2026-12-09; 550
  Mpx, about 23.4 km, since 2026-12-14) is refused with the advice of a coarser `--resolution` (`alaska` at 5 m then
  runs), where before B-3 the same area ran on the radar model at 5 m. Such a refused search has first paid for its
  cold choice.
- **The download row** of Alaska fetches the lidar too (the user's "Yes, as usa's rows do"): phase 2 lists OPR over
  every square, as no 1 m block exists. The gate's estimates, not measured as a row: 5,181 more OPR answers on a first
  pass (about 180 to 250 MB), about 48,000 to 55,000 blocks of 1 km, 19 to 70 GB in the cache, 0.5 to 1 TB read from
  USGS, 10 to 28 hours.
- **The regression places**: R114 (the head of Gold Creek) is half OPR and half IfSAR, 1,682 lines in 55 spots
  (2,429 in 118 as `alaska_ifsar` at 5 m before): it pins that `auto` takes the lidar; R115 (east of lower Glacier
  Bay): no lidar file reaches into its circle, so it runs on the radar model as before, 917 lines in 25 spots: it
  pins the switch; R116 (check 4's place, below) pins the rule of the search's own area: 4 lines in 2 spots on the radar model. R24 (Mount Juneau) was removed on 2026-12-01 (the user's "Remove R24"): its circle is all OPR (the 2023
  survey at 0.5 m) and holds no line there (lengths 15 to 400 m too), where the radar model gave 80 in 12 spots, and
  the regression harness stores no run that ends without lines; no entry pins a circle that is all lidar in Alaska.
- **Check 4, measured on 2026-12-02 on the 2 km rule** (an ordinary day, the scratch cache warm): a centre 1.35 km
  outside the files' boxes of `AK_SELandslides_2_D22` (R114's survey), 58.358254, -134.316439, radius 400, mountain
  ground. `auto` took `alaska` (readable lidar within 2 km of the centre, none in the circle) on the 1 m grid with
  0.00 % lidar: 85,595 anchors, 0 with an open direction, 0 lines; the radar model filled the circle on the 1 m grid
  (NRCan's HRDEM asked, nothing filled). The same circle as `alaska_ifsar` at 5 m: 3,356 anchors, 2,210 open, 6,143
  pairs checked, 4 lines in 2 spots. R114: 0 of its 1,682 lines has an anchor in its radar-filled region (0.93 km²
  in run.json's `terrain_sources`), where the control on `main` (c0fb498f, `alaska_ifsar` at 5 m over the same circle)
  has 2,429 lines in 118 spots. The rule that followed (the user's answer of 2026-12-02): the search's own circle or
  area decides (above; round 3 measured its box, round 4 its shape); the place is R116, `auto` takes `alaska_ifsar` there now: the same 4 lines in 2 spots.
- **Canada's and British Columbia's results** (both name `alaska` as a neighbour: `filling.fill_from_neighbours` reads
  its terrain, now the stack): where Alaska's lidar reaches the border, a search centred in Canada fills its gaps from
  it. Checked on 2026-12-01 (TNM's OPR answers of the border's index tiles, 9 requests): no OPR product at White Pass,
  the Chilkoot Pass, the Haines road, Hyder and Stewart, or at 141° W near Kaktovik; at 141° W by the Taylor Highway
  `AK_EMRI_3_D24` (read) reaches the border. There a search 0.7 km inside Yukon (64.08, -140.985, radius 1 km, cold,
  `canada`) took 100 % of its land from that survey instead of NRCan's MRDEM-30 on `main` (HRDEM has nothing there):
  17,202 anchors instead of 0, no line either way, and USGS asked 140 times instead of 8.
- **Seen and left** (known, not changed in wave B-3):
  - A run's data list holds the 1 m DEM with 0 files when only OPR wrote, as `usa`'s does at the Oregon cove (R112's
    record): as built in wave B-2.
  - "survey … left out: its height unit could not be told" is printed by the source choice, also before a run that
    then uses the radar model.
  - Near Canada the neighbour fill asks NRCan's HRDEM and LidarBC's index before the radar model fills (R114: 9 HRDEM
    tiles and 2 LidarBC requests, nothing filled).
  - The part of a run that the radar model fills on the 1 m grid gave no line in both of the gate's observations
    (R114's radar half; a whole circle filled so), where the radar source at its own 5 m finds lines; the cause was
    not established.
  - The cold source choice's seconds in the public site's quick lane (above).

## Where the 1 m DEM is missing, and what could fill it

Measured on 2026-11-22 before any code for task 4 of [tasks-usa.md](tasks-usa.md) ("gate 0": two measuring agents, each report checked by a reviewer). The decisions the user took from it stand at the end of this section.

### The holes, state by state

From a download of nine states' 1 m blocks (2026-11-18 to 22; 1 799 613 blocks with data, 62 146 recorded as without). Every 0.01° cell inside a state's outline is land where the 1/3″ DEM's value is not 0 (lakes count as land), and takes its 1 km block's state: data, an empty block (a square inside a listed 10 km file that held no value), or no block (no listed 1 m file reaches it). A block with any data counts as data, so the last column is a lower bound.

| State | Land km² | 1 m data | Empty block | No 1 m file | Land without 1 m data |
| --- | --- | --- | --- | --- | --- |
| Oregon | 252 039 | 181 071 | 15 670 | 55 299 | 28.2 % |
| Washington | 178 050 | 147 983 | 15 815 | 14 251 | 16.9 % |
| Hawaii | 17 525 | 15 149 | 1796 | 580 | 13.6 % |
| South Dakota | 199 803 | 185 813 | 2090 | 11 901 | 7.0 % |
| California | 413 223 | 410 732 | 1466 | 1024 | 0.6 % |
| Colorado | 269 955 | 269 721 | 62 | 172 | 0.1 % |
| Georgia, South Carolina, West Virginia | 298 005 | 297 921 | 82 | 1 | under 0.1 % |

- In Oregon and Washington the empty blocks are land, not sea: they form the rim around the areas with no 1 m file, where a survey's edge files reach over ground the survey did not cover. Elsewhere they are mostly sea (California 8602 km² of empty blocks over the sea, Hawaii 5410).
- Western Oregon is one hole: the Coast Range, the Willamette valley and the western Cascades. A second count, from the TNM index's own list of files, gives the same share of Oregon with a 1 m file (78.2 % against 78.1 %).
- Utah, from another download: 5453 of 207 897 blocks without data; 718 of them lakes, 16 on the outline.

### 1 m files the TNM index does not list

The app finds the 1 m DEM's files through the TNM Access API. The bucket holds files that API does not list.

- **Counted** (every `1m/Projects/<project>/TIFF/` folder of the bucket against the API's list of the box −125..−66, 24..50): 1410 of 127 289 files are unlisted, 285 GB, in 73 projects, 8 of them wholly unlisted. They were put in the bucket in 2026-02 (1174) and 2026-04 (234). By state prefix: South Dakota 233, Arizona 174, New Mexico 167, Utah 127, Montana 110, California 96, Minnesota 96, Maine 72, North Dakota 68, New Hampshire 64, Mississippi 42, Washington 39. Oregon has 5: western Oregon's hole is real.
- **What they hold, in Utah:** the 125 unlisted files cover all 2829 squares that no listed file reaches (2417 km²), and 10 of 10 window reads there had data. So Utah's "holes" are almost all this gap. Outside Utah the land gained was not measured (a file covers at most 100 km², and some may lie under listed files); South Dakota's 233 match the 7 % of that state without 1 m data, not checked square by square.
- The API's OPR list matched the bucket for the three Utah surveys checked.
- **Read by the app since 2026-11-24.** `sources/layers/tnmbucket.py` makes the list of these files from the bucket's listing and the API's (1410 files on 2026-11-23; a copy ships with the code as `sources/catalogue/usa_unlisted_1m.json`) and makes it again when it is older than 28 days. At a spot in the Wasatch range (regression case R94) a search found 0 lines on terrain that was 88 % 1/3″ DEM before, and 2 lines on 100 % 1 m terrain with the list.

### OPR against the holes

- **Utah:** OPR adds almost nothing beyond the unlisted 1 m files.
- **Western Oregon** (43.5 to 46.3° N, west of −123°; 25 972 km² of land): 1 m data on 5745 squares of 1 km (22 %); OPR over 3484 squares with no 1 m file (13 %: the 2024 survey `OR_Western_5_D23` 2673, the 2016 coast survey 770); neither on 13 391 (52 %, perhaps too high: two blocks of the 2024 survey have OPR files in the bucket that the index did not return for the box).
- **North Carolina:** no OPR at any of 196 points sampled in its holes.
- **An Illinois box** (40 to 41° N, 88 to 89° W): the surveys with OPR and no 1 m DEM cover 5753 km², all of it under newer 1 m files. So the 357 surveys of the table above are no measure of the land OPR would add.
- **The Oregon cove at 1 m** (the 2016 OPR files, 0.5 m, averaged to the app's finest grid; they cover a third of the search circle): 22 710 lines in 147 spots with the formula, 60 766 in 183 with the sag model. Two agents got these numbers independently. Bilinear instead of the average: 22 522 lines, 144 spots.
- **Beside the 1 m DEM:** where both exist, OPR minus the 1 m DEM has a median of −0.15 to +0.09 m (5 places), with single steps of metres at cliffs (12.9 m at one very steep place). These are substitutes (one real overlap, one flat place, three seams made by blanking half of the 1 m DEM): no real place was found where OPR fills a hole beside 1 m data on steep ground (one was found and measured later, in wave B-2: R113, [resampling.md](resampling.md), "A real seam between two surveys").

### The 1/9″ DEM

USGS's older 3 m product, TNM dataset `National Elevation Dataset (NED) 1/9 arc-second`, made from lidar of 1997 to 2013. The app does not use it (the user, 2026-12-02: [below](#why-the-19-arc-second-dem-3-m-is-not-used)).

- **Status.** "The 1/9 arc-second dataset will no longer be updated with newly acquired DEMs; however, it will continue to be distributed" (https://www.usgs.gov/3d-elevation-program/about-3dep-products-services, read 2026-11-22). Public domain; no request limit found.
- **Files.** 8345 (CONUS 8128, Alaska 213, Guam 4), 676 GB zipped, each a zipped `.img` (HFA, float32) of 0.25°; 617 projects; 2017 of 5462 tiles have more than one file. The bucket also holds every tile unzipped (`Elevation/19/TILES/<stem>/<stem>.img`, not listed by the API) and the footprints of the data (`FullExtentSpatialMetadata/FESM_19.shp`, 781 polygons).
- **Form.** NAD83 geographic, NAVD88 in metres; pixels of 1/9″ (2.4 to 2.8 m by 3.4 m) whose edges nest in the 1/3″ DEM's lattice; 6 px of overlap; nodata as values below −1e30 (one file declares another value than it uses); junk values up to 3908 m in a 1997 file.
- **Reading.** A window of the unzipped `.img` through range requests: 3.9 MB, 65 requests and 15 s for 3 by 3 km at the cove, against 43 MB for the zip. The app allows window reads for `.tif` only today.
- **Where it adds terrain.** A 1/9″ tile lies over 37 % of CONUS land, its data (by the footprints) over 24.5 %. With data and no 1 m file: about 70 000 km² (*est.*, 54 000 to 96 000 by how the sample is read), Oregon 24 265 and North Carolina 21 352 of it. Of 300 points sampled there 32 % have OPR lidar too (an upper bound: a listed file's box near a point is not data at the point), so about 47 000 km² have neither a 1 m file nor OPR (*est.*). Recounted on 2026-12-02 with the unlisted 1 m files and the OPR surveys the app reads: 62 399 km² with no 1 m file and about 51 500 km² with no lidar the app reads ([below](#why-the-19-arc-second-dem-3-m-is-not-used)).
- **Against the 1/3″ DEM.** At the cove the 1/3″ DEM is this data averaged 3 by 3 (median difference 0.14 m in the nested phase).
- **At the cove** (formula; lines, spots): on its own 3 m grid 5656 and 161; resampled bilinearly to a 1 m grid 1603 and 25; the 1/3″ DEM on its 10 m grid 524 and 122. At Indian Beach 32 spots at 3 m, 2 at 1 m. Coarser data on a 1 m grid loses most of its spots: how a search runs on such data on its own grid was measured on 2026-11-23 at nine places ([roadmap.md](roadmap.md), *A slope threshold for the resolution*).

### What asking the index again costs

About 1 s and 73 KB per 0.25° index tile for the 1 m DEM (all 509 tiles of Utah: 8.1 min, 37 MB); for OPR 1.5 to 6.5 requests and up to 7.9 MB a tile. `WESM.csv` answers a conditional request with 304 in 0.5 s. Between Utah's download and 16 to 20 days later, 2 of 509 tiles had changed (3 files added).

### Decided on 2026-11-22 (the user)

1. The app reads the bucket's listing as well, so it sees the unlisted 1 m files.
2. The order: the unlisted files and the renewal of the index; then OPR as a second, lower-ranked member of `usa`'s own terrain (and of `alaska`'s), only where the 1 m DEM leaves holes; then the 1/9″ DEM as a third member (reversed on 2026-12-02: not used, [below](#why-the-19-arc-second-dem-3-m-is-not-used)).
3. The index is asked again by a started download row and by `country run` on every start, and on the public site every month; never by a search.
4. OPR files of 1 m or finer only, until the rule for coarser terrain is measured; nothing marked along the seam between OPR and the 1 m DEM, with one real seam checked before that wave is done; a source of OPR alone (`usa_opr`) not offered on the public site.
5. Not used: the Seamless 1 m DEM (below).

Built on 2026-11-23: point 1 and point 3 (`sources/renewal.py`). On the public site the user chose a weekly check that renews what is older than 28 days, so the list and every index answer are asked again every 28 to 35 days ([deployment.md](deployment.md), section 13). OPR was built afterwards (waves B-1 to B-3, the sections above); the 1/9″ DEM is not used (the user, 2026-12-02, below).

## Why the Seamless 1 m DEM (S1M) is not used

Decided by the user on 2026-11-22, on the findings below. What S1M is, its file names and how its tiles change: the roadmap, "United States (USGS 3DEP)", *Seamless 1 m DEM*.

**How USGS builds it** (a tile's own metadata, `S1M_<tile>_<date>.xml`, read 2026-11-22):
- "Only lidar projects that were Quality Level 2 (QL2) or better were used as the primary data source." The inputs are those surveys' OPR DEMs ("gathers the Original Product Resolution Source DEMs"), brought to NAVD88 with GEOID18 and to EPSG:6350 (Albers).
- "Large data voids, wider than 10 m, are backfilled with 1/9 arc-second or 1/3 arc-second DEMs", small ones interpolated bilinearly.
- Where surveys meet or a void was backfilled, the heights are blended over 10 m (a linear blend) or 50 m (the "backfill blend").
- Each tile comes with a small GeoPackage (`.gpkg`, 0.1 to 0.3 MB). Its layer `s1m_source_inputs` holds one outline per input with `workunit_name`, `data_type` ("linear-mode lidar", "1/9 Arc Second", …), `source_resolution_meters`, `percent_area`, `priority_rank` and the dates. A second layer, `s1m_blending_area_statistics`, gives the height differences of each pair of blended surveys. So the backfilled areas are marked, per tile.

**It covers no lidar the 1 m DEM lacks.**
- The 1 m DEM is made of the same surveys (QL2 or better). S1M has 17 030 tiles on 2026-11-22 (16 093 on 2026-10-30, 16 665 on 2026-11-14) of about 80 000 for CONUS: the southern Sierra and the California deserts, West Virginia, North Carolina, New York and more, none at Yosemite Valley, Moab, Boulder or the Oregon cove.
- A sample of 151 tiles spread over the whole index, each asked at its centre (the TNM API, a box of 0.01°): 146 have a 1 m DEM there. None has an OPR DEM without a 1 m DEM. Five have neither: two small tiles on the coast (3 and 9 MB), and three whole tiles in central North Carolina.
- One of those three was opened (`n1500e1460`): its only input is `ned19_n35x50_w079x75_nc_statewide_2003`, the 1/9″ DEM (3 m, lidar of 2003), over 100 % of the tile. So where S1M reaches beyond the 1 m DEM, it is the backfill at 1 m pixels, not 1 m lidar.
- WESM's `seamless_category` qualifies the same lidar surveys as `onemeter_category`, but for 2; whether that column means S1M or the older seamless layers was not looked up (Alaska's IfSAR qualifies in it), so it is no evidence either way.

**Where both exist it is the worse input for this app.**
- It is in Albers. The app's working grid is NAD83 UTM, onto which the per-project 1 m DEM is copied pixel for pixel; S1M would be resampled bilinearly, which smooths cliff edges (the sources rule's first pitfall: R2 lost 40 % of its lines to half a pixel of interpolation). How many lines it would cost here was not measured.
- Its heights near a seam are blended, not measured.
- It lags the surveys: Boulder's S1M is from the 2020 survey although 2023 and 2026 exist.
- Its tiles are 250 to 450 MB and are made again under new dated names.
- Putting it first would change every US result.

**What it would give:** one file per place instead of composing the surveys, smoothed seams, one geoid for all heights.

**The one place it has finer data than the app reads today** is its backfill from the 1/9″ DEM where no 1 m DEM exists (central North Carolina in the sample). That DEM is a TNM dataset of its own (`National Elevation Dataset (NED) 1/9 arc-second`, 8128 files in CONUS, zipped `.img` files of 0.25° that cannot be read in windows; the unzipped copies can, above) and also lies under the Oregon cove and Indian Beach (`or_northcoast_2009`). It was measured the same day and the user decided to read it as a member between the OPR DEMs and the 1/3″ DEM (above, "The 1/9″ DEM"); after a second measurement, on 2026-12-02, not to use it (below).

**When to look again:** if USGS retires the per-project 1 m DEM in favour of S1M (its pages, read 2026-11-22, say the 1 m dataset "will be expanding as new DEMs from 3DEP quality level 2 or better lidar data are acquired" and name no end), or if S1M tiles built from lidar appear where the 1 m DEM has none.

## Why the 1/9 arc-second DEM (3 m) is not used

Decided by the user on 2026-12-02, on the findings below: "Not used (Recommended)", in the option's words "Wave C is closed without a build". It reverses "Yes, as the last wave" of 2026-11-22 (point 2 of "Decided on 2026-11-22" above). What the DEM is, its files and the first counts: above, "The 1/9″ DEM". The findings are a measuring gate of 2026-12-02 on data kept from 2026-11-22 to 27 (the 1 m listing and the unlisted files, the OPR outlines, WESM), each of its two steps checked by a reviewer; its reads cost 1710 requests to USGS.

**Land with it and no lidar the app reads** (counted on a 0.01° grid of CONUS land):
- About 51 500 km², 0.66 % of the land, has 1/9″ data by its footprints and neither the square of a 1 m file (listed or unlisted) nor an OPR survey the app reads: North Carolina 21 403, Oregon 19 143, Texas 3251, Mississippi 2160, Washington 2104, Florida 1558, Wisconsin 1075, the rest 803. About 3200 km² of it lies under OPR surveys coarser than 1 m (Mississippi, Wisconsin, Minnesota), which the app does not read.
- From the first count above: the unlisted 1 m files bring the land with 1/9″ data and no 1 m file to 62 399 km² (63 574 against the index's boxes), and OPR surveys the app reads cover about 10 900 km² of that. Six of those surveys, 10 200 km², had no verdict yet; the app's own rule, run on them the same day, reads all six.
- 51 500 km² counts the 1 m files by their nominal squares: about 50 000 to 62 000 km² (*est.*), more likely in the upper half. The app's own 1 km blocks, measured in Oregon and Washington only, add about 7200 km² of empty blocks there; the one known correction downwards is about 1800 km² (*est.*) in Oregon under the 2023 BLM fires survey, whose lidar the count left out (WESM rates it as meeting the 1 m DEM's requirements, but neither list of 1 m files holds a file of it).

**How little of it is steep** (1000 windows of 1 by 1 km of the 1/3″ DEM drawn by area, read on 2026-12-02; the slope by the app's formula on the 10 m pixels; *est.*):
- At 30° or more about 3200 km² (2800 to 3600), at 45° or more about 130 km² (95 to 175).
- Nearly all of it in Oregon (2648 and 64 km²) and Washington (535 and 65; Washington's figure rests on 40 windows). North Carolina's 21 400 km² hold about 12 and 2 km²; Mississippi, Florida, Texas and Wisconsin almost none.
- Limits: only the 51 500 km² was sampled, not the 7200 km² of empty blocks in Oregon and Washington, the two steepest states (Washington's counted land would more than double). And a 10 m slope shows less steep ground than a 1 to 3 m grid, so these figures are no measure of the anchors such a grid would find.

**What real 3 m files gave** (2026-12-02; circles of 1000 m radius with the 1 m lidar of `usa` as the reference; lines of 30 to 400 m, the formula and sag at 45° and 35°; the 1/9″ file on its own 3 m grid as the app would warp it, and brought to the 1 m grid by bilinear, cubic, average and nearest; beside them the lidar averaged 3 by 3):
- Six places: four chosen by a rule written before any read (two in the Oregon Coast Range, two in North Carolina's mountains) and two steeper ones in the Coast Range (a 10 m slope of 60° or more). The real file was read at five of them.
- At all six the 1 m search found no line: no line under the app's default fall rule. At the four ordinary places the lidar holds no anchor with an open direction (but one under sag at one of them), so the chosen settings cannot have caused it; at the two steep places it holds such anchors (685 and 26) and still no line. So how many real lines any way finds was not measured.
- At the four ordinary places no way made a single spot either.
- At one steep place, steeper than every Oregon window sampled (similar ground in the counted land is mostly in Washington), the own 3 m grid made 21 spots from the real file and 48 from the averaged lidar; on the 1 m grid nearest made 62, average 18, bilinear and cubic none (no candidate pair). None of these spots is in the 1 m search. That is not "no line on the ground", since the 1 m search finds 43 % of known highlines ([truth-check.md](truth-check.md)); but 16 of the 21 own-grid spots have no open direction in the 1 m lidar within 2 m of either anchor. The real file there is from 2007, 15 years older than the lidar, and not the project the rule chose.
- At places with lines, earlier gates (2026-11-22 to 24) measured: lidar averaged to 3 m, brought to a 1 m grid by bilinear or cubic, finds 62 to 73 % of the spots at cliff places and almost nothing on ground without cliffs; on its own grid it finds 96 % at cliff places and adds spots on other ground; the real 1/9″ file was searched at three places with lines (above, "The 1/9″ DEM", the cove; [resampling.md](resampling.md#coarser-data-their-own-grid-against-a-1-m-grid-2026-11-23-and-24-reviewed): a West Virginia valley side, mine ground in Minnesota).

**Why not.** The user took the recommendation, whose reason was: "the steep part of that land is small, USGS's new lidar of western Oregon is already being read where it is published, and the only way that finds anything invents spots on steep forested ground". The other options were one more measurement first, the own 3 m grid where there is no lidar, and the 1/9″ DEM as a 1 m fill instead of the 10 m DEM.

**Not measured:** real files at a place with ground of this kind where the 1 m search finds lines (so no share of real lines found by any way), in Washington, or on North Carolina's own counted land (its two places lie 160 to 360 km from it); the relief of the 7200 km² of empty blocks in Oregon and Washington; Alaska and Guam, not counted. One place and one file carry every count of spots above that is not zero.

**When to look again** (proposed by the planner on 2026-12-02, not yet confirmed by the user): if the app gains, for another reason, a search on a coarser grid of its own ([resampling.md](resampling.md#a-search-on-several-grids)); if a measurement shows real lines on ground of this kind; or if USGS stops publishing lidar for that land (USGS's program status: the roadmap, "United States (USGS 3DEP)").

## Ways to a surface model

### Our own DSM from the point clouds (tested)

**Where the points come from.**
- **TNM's LAZ files.** The download URLs point to `rockyweb.usgs.gov`, which answered **429** to the first request of 2026-11-08, with no `Retry-After`. The same paths on `prd-tnm.s3.amazonaws.com` hold only the metadata of the point clouds.
- **The EPT copy on AWS** (`s3-us-west-2.amazonaws.com/usgs-lidar-public/<name>/ept.json`, outlines in `hobuinc/usgs-lidar` `boundaries/resources.geojson`). It is an octree of LAZ nodes in EPSG:3857. Its resource names differ from TNM's projects (`USGS_LPC_CA_WestCoastElNinoUTM10_2016_LAS_2017` for `CA_West_Coast_LiDAR_2016_B16`, projects split into `_1_`/`_2_` parts), so a resource is matched by its outline and year, not by name.

**The trial at the Oregon cove** (44.7675, −124.0703; a 3 × 3 km box in UTM 10N):
- **Reading.** The hierarchy (11 files) leads to the 1859 nodes over the box: 323 MB of LAZ, 65 million points, 254 s of downloads at 8 connections, plus 20 s to read them with laspy.
- **The DSM.** The highest point per 1 m pixel, classes 7 and 18 left out, on the grid of the OPR DEM of the same survey.
- **Heights.** The EPT's heights are NAVD88: ground points (class 2) minus the OPR DEM have a median of +0.02 m (p5 −0.23, p95 +0.43). The `ept.json` names only the horizontal CRS.
- **Classes.** 75 % of the points are class 1 (unclassified), 11 % class 2 (ground) and 8 % class 9 (water). No vegetation classes: the canopy is in class 1.
- **Noise.** A layer of points at 415–490 m above the sea is in class 1, and isolated filters do not remove it. Without a filter it put 4404 pixels of the cove "more than 100 m above the ground" and marked every line across the cove as over trees (1987 of 1987). A cap of 100 m above the terrain (sea 0 m) removes it all (0 pixels left). After the cap, 1967 of 1987 lines across the cove are clear (14 of 17 groups) and 27 % of all lines pass over trees, which matches the forest on the cliff tops.
- **The app needs no change for this.** The existing obstacle rule (`obstacles.py`: the terrain's envelope, rims) handles the cliff edges. Locally the DSM goes in as `--surface-file` with `--elevation-file`.

**Costs.** Points per km² vary by project, so download sizes vary too. The survey covers about a third of the box (31 % of its pixels have points: the coastal strip and the sea next to it). That is about 23 million points and 115 MB of LAZ per km² it covers. A 1 km circle at that density would be about 360 MB. The DSM itself is small: one float32 per pixel, so 4 MB per km² before compression.

### Planetary Computer `3dep-lidar-dsm`

- **What it is.** 2 m COGs, made with PDAL: `filters.range` drops class 7 only, then `writers.gdal` with `output_type: idw`, `window_size: 3`. So every non-noise point, ground under the trees included, is averaged into the pixel.
- **Access.** The STAC search needs no account. The blobs need a SAS token from `api/sas/v1/token/3dep-lidar-dsm`.
- **CRS.** The files carry a compound CRS (`NAD83 / UTM zone 10N + NAVD88 height`) even though the STAC items name none.
- **Against our DSM at the cove:** under trees (ours at least 3 m above the ground) it stands a median **3.8 m lower** (p10 −8.7, p90 −0.3). It also keeps the noise: over low ground, 9112 pixels stand more than 20 m above it and 689 more than 100 m.
- **Coverage.** 50 % of CONUS land points, from projects of 2008–2020; it ends with 2020. At the points where both exist, its newest project is 6 or more years older than the newest DTM at 56 of 183 points.
- **Use.** At most a fallback where neither the EPT copy nor the LAZ files can be read, and only for the "over trees" flag. Its height under trees is too low for the clearance margin.

### Alaska: the IfSAR DSM

- **Coverage.** The `Ifsar Digital Surface Model (DSM)` covers all 69 Alaska points: 281 cells of 2010–2019.
- **Files.** It exists only as ZIPs on `prd-tnm` (`StagedProducts/Elevation/DSM/TIFF/<cell>/TIFF/...zip`), a median of 818 MB and up to 1.6 GB, with no COG. Deflate cannot be read at random, so a search would download whole cells.
- **Quality.** It is a radar surface at 5 m, with the same limits as the IfSAR DTM (lines under about 30 m are not reliable).
- **Use.** Worth it only as a cached layer that is downloaded once per cell and cut into tiles, like the Slovak national ZIPs.

### Other options (from the roadmap, unchanged)

- **CHMv2** canopy heights: a flag only.
- **State DSMs:** Utah, Kentucky, Washington's portal.
- **OpenTopography:** academic or limited keys.

## What the five reported places showed

| Place | Data | What was missing and why |
| --- | --- | --- |
| Oregon cove, two points (44.7669, −124.0693; 44.7680, −124.0714) | no 1 m DEM: the app used the 10 m DEM | On the OPR lidar the lines across the cove (200–250 m, sag 250–300 m) and at the inlet (40–120 m) appear. On 10 m data neither a lower slope threshold (20°) nor `--end-zone` brings them back. |
| Indian Beach, Ecola (45.9307, −123.9796) | no 1 m DEM (it starts 6 km east) | On lidar the headland west of the point has lines up to 200 m (formula), up to 700–900 m (sag). On 10 m data nothing, once the Overpass coastline is used. A first run with Copernicus's water mask as the fallback coastline gave 4 lines. |
| Hole in the Ground (43.4105, −121.1978) | 1 m DEM (`OR_SouthEast_D22`) | The default sag rig (2.5 kN, 70 g/m, 5 %) is too soft for 1 km. Lines of 1044–1099 m appear from 4 kN with the default webbing, or already at 2.5 kN with Silk 99 (41 g/m, 2.1 %), at 1 m, 2 m and 5 m alike. The formula never finds them: the rim has no vertical lip. |
| Reservoir bluff, Missouri (38.2543, −93.4273) | 1 m DEM (`MO_7County_D23`) | A low bluff (10–25 m) with rounded edges. `--end-zone 5` gives the 16–49 m lines, 220–400 m east of the point. |

**Hole in the Ground at 2 m** (sag, `--max-length 1500`, `--resolution 2`):

| Rig | Lines | ≥ 1 km | Longest |
| --- | --- | --- | --- |
| default (2.5 kN) | 97 | 0 | 534 m |
| default webbing, 4 kN | 17 484 | 6603 | 1099 m |
| default webbing, 6 kN | 30 699 | 11 835 | 1099 m |
| Silk 99, T(L) | 26 124 | 11 181 | 1099 m |
| Silk 99, T(L), slope threshold 60° (the country band M2) | 6991 | 3192 | 1077 m |
| Silk 99, T(L), at 5 m | 2526 | 740 | 1072 m |

**2 m against 1 m.** 2 m finds the same 1 km lines as 1 m, a little longer (1099 against 1068 m) and in more groups. The 2 m slope over two pixels reaches the outcrops of the west wall more easily.

## Open questions

- Is rockyweb's 429 a lasting block of automated downloads or a short limit? Its terms and limits are not yet looked up (docs/data-sources.md, the row on usage limits). USGS's contact for TNM is tnm_help@usgs.gov.
- The EPT copy against TNM's projects: which newer projects are missing, by outline and year. Its own limits on requests are not known.
- The OPR files' height unit: answered on 2026-11-22 (WESM's vertical CRS is wrong for most surveys delivered as one or two files; measure each file against the 1/3″ DEM). Open: the four surveys the test could not decide (flat ground, or no 1/3″ DEM there). Since wave B-1 a survey whose unit cannot be told is left out and named ("OPR read by the app" above).
- How a search should run on terrain coarser than 1 m: measured on 2026-11-23 on grids of 2, 3, 5, 10 and 30 m ([roadmap.md](roadmap.md), *A slope threshold for the resolution*; the user chose a lower default threshold only at 30 m). Surveys whose pixels do not nest in the 1 m grid (0.5 to 3 m and sizes in feet) and a search with 1 m data beside coarser data were measured on 2026-11-24 ([resampling.md](resampling.md), "Surveys of 0.5 to 3 m in a 1 m search"); decided: files of 1 m or finer only (2026-11-24), those of 0.75 to 1.0 m off the grid by cubic (2026-11-26).
- The land gained by the unlisted 1 m files outside Utah; the unlisted files with old-style names (not counted).
- A seam between the 1 m DEM and an OPR survey of 0.75 to 1.0 m brought onto the grid by cubic. A real seam of two surveys on one lattice was measured on 2026-11-28 to 30 ([resampling.md](resampling.md), "A real seam between two surveys", whose weak points name this one as not measured).
- OPR surveys the reader does not reach (2026-11-27): how many surveys of the bucket the TNM index does not list (`CA_E_SanDiegoCo_2016` is one; not counted); the mosaics cut at 4 GB (USGS's files; no other copy looked for); and the places outside NAD83 / UTM zones 1 to 23 north. Of those places only the Northern Marianas have an OPR DEM by WESM of 2026-11-23: one topobathymetric survey of 2019 at 1 m (`PI_CNMI_hydroflattened_2019`, NAD83(MA11) / UTM zone 55N, heights above the local datum; its second delivery has ellipsoidal heights); Guam has one survey of 2012 at 3 m without a source DEM, American Samoa none, and no Alaskan lidar survey lies west of UTM zone 2N. Whether the TNM index lists the Marianas' files was not checked.
- The pixel origin of OPR projects other than the Oregon coast.
- Noise in the point clouds of other projects: is the high layer at the cove usual? Is a cap of 100 m above the terrain safe (the tallest trees in the USA reach about 115 m)?
