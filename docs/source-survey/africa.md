# Elevation sources: Africa (survey of 2026-11-24)

Notes of the survey in [../source-survey.md](../source-survey.md), one section per group of countries as researched;
the rows are in [sources.json](sources.json) (continent `Africa`, groups `r2-AFN`, `r2-AFW`, `r2-AFS`). Africa had
no notes and no rows in the first pass of 2026-10-31. Global and regional models (GEM-15, EarthDEM, the one-line
models) are described in [Asia's notes](asia.md#global-and-regional-models).

Each claim is marked: **tested live** (a request on 2026-11-24), **read on a page**, or **according to a search
summary** (never the basis of a "go"). Claims that were requested again independently after the research are
marked **rechecked**.

## Summary

No African country publishes an open terrain model of 1–5 m that a public site could download automatically over
highline terrain. Two candidates are worth a mail:

- **Cabo Verde** (`cv`, medium): a 5 m DTM of every island on an open WCS of the national agency INGT, whole
  metres, no licence text (the capabilities say "Fees NONE, AccessConstraints NONE"). Santo Antão's ribeiras and
  Fogo's caldera wall.
- **Cape Town** (`za-wc`, medium): the City's 2025 lidar of the whole metro (Table Mountain, Lion's Head, the Cape
  Point cliffs). A 2 m DTM is published, but only as pictures; the data come on request from the City Maps Office,
  then own hosting.

Everything else is low or none: project data held by ministries (Sudan's Nile valley lidar, N'Djamena, Nouakchott,
Al Haouz, Tunisia's coast, Durban's 2016 metro lidar), research patches with no highline value (OpenTopography's
fault and volcano sets, Kruger's 2018 models, a UAV surface model of Fogo's caldera floor), Rwanda's national 10 m
model, and Ceuta and Melilla, which the built `spain` source serves already (with zeros to check; fixed 2026-11-27: see
[Spain's zeros, fixed](#after-the-survey-spains-zeros-fixed-2026-11-27)). For 56 countries
and territories (rows of their own; South Africa's national row among them) nothing open finer than 30 m was
found; each section below names the channels tried.

**Built already**: Réunion (`france_reunion`, `france_reunion_rgealti`), Mayotte (`france_mayotte`), the Canaries
(`spain_canarias`) and Madeira (`madeira`) are built sources; they were not researched again.

## North Africa and the Sahel (2026-11-24)

Morocco with Western Sahara, Algeria, Tunisia, Libya, Egypt with Sinai, Ceuta and Melilla; Mauritania, Mali, Niger,
Chad, Sudan, South Sudan, Eritrea, Djibouti. Rows: 23 (`ma`, `eh`, `dz`, `tn`, `ly`, `eg`, `es-ce`, `es-ml`,
`ma-07-guemassa`, `ma-07-alhaouz`, `ly-dr`, `tn-23`, `mr`, `ml`, `ne`, `td`, `sd`, `ss`, `er`, `dj`, `sd-nile`,
`td-nd`, `mr-nouakchott`). Sicily's row `it-82` gained the Pelagie islands (Lampedusa, Linosa, Lampione), which lie
on the African shelf: see [Europe's notes](europe.md#sicilia-it-82).

Summary: no country of the group has open elevation data finer than 30 m that a public site could download
automatically. None of the climbing areas has fine data: Todra, Dadès, Taghia, Toubkal, the Rif, Tafraout, the
Hoggar, Tassili, Zaghouan, Sinai, Hombori, Bandiagara, Ennedi, Tibesti, the Aïr and the Adrar. Fine models exist only
as closed project deliveries or as one research point cloud. The useful result is a side finding about what the
app serves already.

### Spain: Ceuta and Melilla (es-ce, es-ml): served by `spain`; zeros to check
Fixed in `spain` on 2026-11-27: see [Spain's zeros, fixed](#after-the-survey-spains-zeros-fixed-2026-11-27).
- **Data** (tested live: GetCoverage of 500 × 500 m boxes, `application/asc`, EPSG:25830, 5 m): MDT05
  (`https://servicios.idee.es/wcs-inspire/mdt`, coverage `Elevacion25830_5`) covers both cities with real heights
  (Monte Hacho 10.1–179.0 m in cm values; Ceuta centre −0.36 to 27.0 m; Melilla 12.0–47.3 m, 33 % of values on whole
  metres). It also reaches 1–3 km into Morocco (Belyounech and Jebel Musa 151.9–838.1 m; Bni Ansar 185.2–302.3 m),
  and beyond that buffer it answers **0.000 everywhere, with no nodata**, on land: three boxes at Fnideq were all
  zero. The sea is 0 as well (Benzú, 51 % zeros, probably sea). MDS05 (`https://wcs-mds.idee.es/mds`, `mds05`) is
  all 0.000 in four boxes inside the enclaves and two across the border; at Montserrat in the same run it gave real
  heights. DescribeCoverage of both has an empty `<swe:nilValues/>`.
- **Selection**: Nominatim at zoom 10 labels Ceuta and Melilla "es", so `spain` is chosen there; Jebel Musa (a large
  sea cliff in the buffer) is "ma" and would not be.
- **What the code does** (read in the repository): `WcsReader._fetch_box` treats only a 404 (or a request outside
  the extent) as no data, and `_clean(band, zero_is_nodata=False)` sets NaN only below `VALID_MIN`; `spain` sets no
  `zero_is_nodata`, so the zeros are cached as heights of 0 m. This is an observation, not a recommended setting:
  `uk.py` keeps the Environment Agency's zeros on purpose, because `fill_water` takes them as water at sea.
- **Licence**: CC BY 4.0 (scne.es), as for `spain`.
- **Orthophoto** (tested live): PNOA `https://www.ign.es/wms-inspire/pnoa-ma` GetMap 1.3.0 in EPSG:4326: Ceuta 200,
  a 30 kB JPEG (the military area blurred, the sea corner white); Melilla HTTP 500 twice.
- **Fit**: existing `WcsTiles` (`spain`), effort S. Priority low: Monte Hacho's sea cliffs and Melilla's old-town
  cliffs (about 30 m).
- **Open questions** (not run): is a surface model at 0 m (below the DTM) harmless for obstacles and trees? Does a
  Ceuta search that reaches Fnideq (about 5 km from the centre) get Moroccan land at 0 m: false walls, or water
  filling? Does MDT05 answer the same way beyond the French and Portuguese borders?

### Morocco, Guemassa fault point cloud (ma-07-guemassa): no-go
- Found tested live through OpenTopography's `otCatalog` by box; read on a page:
  https://portal.opentopography.org/dataspace/dataset?opentopoID=OTDS.102026.32629.1 (published 2026-10-26).
- Walker and Shnizai (2026), CC BY 4.0: a 374.6 km² corridor (about 31.35–31.66 N, 8.44–7.94 W) from Pléiades
  0.5 m stereo processed in Metashape, 2.84 points/m², class 0 only (a surface), vertical datum "N/A", EPSG:32629,
  six LAZ files of 5.53 GB in all, no raster.
- The Haouz basin south-west of Marrakech is flat: no highline value. Own hosting only.

### Closed project data (sd-nile, td-nd, mr-nouakchott, ma-07-alhaouz, tn-23, ly-dr): a mail, little hope
- **Sudan, Nile valley** (`sd-nile`, low): the Dams Implementation Unit (DIU, now under the Ministry of Irrigation
  and Water Resources) had IGN FI and GEOFIT fly "des vues aériennes numériques et Lidar avec une résolution de 8 cm
  à 20 cm sur 70 000 km², produisant des orthophotographies et des modèles numériques de terrain d'une précision
  centimétrique", 2007–2013, along the Nile for dam sites, with a levelling network and a gravimetric geoid (tested
  live: https://ignfi.fr/references/geodesie-orthophotographie-et-bathymetrie-au-soudan/, found through IGN FI's
  portfolio sitemap). Not published, no terms. Highline value low to moderate (the granite of the cataract reaches,
  the fourth cataract at Merowe); not Jebel Marra, not the Red Sea hills. Risks: the war since 2023, data 13–19
  years old, the Merowe reservoir has flooded part.
- **Chad, N'Djamena** (`td-nd`, none): lidar at 4 points/m² over about 900 km², a DTM and a 10 cm orthophoto, IGN FI
  2017–2019, according to a search summary (the IGN FI page now answers 404); a 2024 news article (read on a page,
  tchadinfos.com) confirms the project and a "production et diffusion" phase, with no portal, URL or licence. Held
  by the ministry MATUH. A flat city: no highline value.
- **Mauritania, Nouakchott** (`mr-nouakchott`, none): a WACA lidar survey of the shoreline started in September 2024,
  according to a search summary (the WACA page refuses scripts, 403). A dune coast: no relief.
- **Morocco, Al Haouz** (`ma-07-alhaouz`, none): after the 2023 earthquake ONIGT (ANCFCC) had villages flown by drone,
  "Ortho Photo par village / Plan côté par village avec MNT" (tested live: FIG 2024 slides,
  https://fig.net/resources/Proceedings/fig_proceedings/fig2024/ppt/ts07g/TS07G_RECONSTRUCTION_ALHAOUZ.pdf). Village
  sites, not cliffs.
- **Tunisia, Ghar El Melh** (`tn-23`, none): an airborne topo-bathymetric lidar of APAL and UNDP on the coast near
  Bizerte, according to a search summary (a REFMAR conference PDF). Unpublished; low value.
- **Libya, Derna** (`ly-dr`, none): the Copernicus emergency mapping EMSN177 used a "Euro Maps 3D DSM with a
  resolution of 5m", a commercial product; the JRC record
  (https://data.jrc.ec.europa.eu/dataset/65909314-0273-575c-9a7e-9126289b8af3, tested live with curl) lists no files
  and no licence.
- **Djibouti city** (no row): JICA 1:2 500 digital topographic maps and orthophotos of 2012–2014, held by the
  government, according to a search summary. Coastal plain, no highline value.

### Countries with nothing (channels tried)
Region-wide, tested live:
- OpenTopography `otCatalog` (13 boxes, point clouds and rasters, federated): only Guemassa in the region; the rest
  are global models (GEDTM30, Geomorpho90m, SRTM, ALOS, Copernicus), the EU DTM, Wadi al-Akhdar (Saudi Arabia) and
  Dabbahu (Ethiopia).
- Zenodo (13 queries in English and French; three got 429, one retry each gave 0), PANGAEA by box (marine or global
  sets only), Figshare (17 queries): nothing finer than 30 m.
- The AWS registry (Digital Earth Africa copies of SRTM and Copernicus only), Planetary Computer (3DEP, ALOS,
  Copernicus, NASADEM), source.coop (its API path answered 404; a web search found nothing; not exhaustive),
  ArcGIS Online by country and elevation words (no official elevation services).
- IGN FI's portfolio sitemap (31 references): only Mali, Egypt (a crop inventory) and Sudan. One Arabic search for
  the Maghreb and Egypt, one World Bank / GFDRR search: nothing country-specific. OpenAerialMap by box: imagery only
  (Niamey 4 images, Bamako 2, N'Djamena 3, elsewhere 0).

Per country:
- **Morocco and Western Sahara** (`ma`, `eh`): ANCFCC www.ancfcc.gov.ma answered 403 "Portail en Maintenance";
  geoportail.ancfcc.gov.ma and www.geoportail.ma (guessed addresses) have no DNS; ANCFCC's 2024 programme names
  levelling and printing, no lidar (according to a search summary); data.gov.ma timed out twice (https and http);
  the basin agencies: one web search, governance news only, no site probed; ONHYM (geology) not tried.
- **Algeria** (`dz`): INCT (inct.mdn.dz no DNS, www.inct.mdn.dz TLS error; both guessed); data.gov.dz (guessed) no
  DNS; ASAL www.asal.dz 200 with no data portal; ANRH: no DEM found; only the ISCGM Global Map at 1 km, according
  to a search summary.
- **Tunisia** (`tn`): OTC www.otc.nat.tn 200 with no download; CNCT: https fails on the TLS chain, http answers 403;
  catalog.data.gov.tn (CKAN, read with curl): MNT, altitude, "modele numerique" and lidar found nothing relevant;
  APAL: the coastal lidar above.
- **Libya** (`ly`): data.gov.ly (guessed) no DNS; no national mapping portal found; Derna above.
- **Egypt with Sinai** (`eg`): the Egyptian Survey Authority www.esa.gov.eg 200, sells maps at 1:2 500–1:50 000, no
  DEM product; NARSS: TLS failure; data.gov.eg and www.geoportal.gov.eg (guessed) no DNS; egypt.opendataforafrica.org
  403; a Nile Delta coastal DEM of the NWRC is unpublished (according to a search summary); WMU's ESRS ArcGIS
  (folders egypt and SuezRift): SRTM 90 m and ASTER only.
- **Mauritania** (`mr`): no mapping-agency website found (UN SALB: "no geospatial dataset currently available",
  according to a search summary); data.gov.mr no DNS; OMVS (www.omvs.org 200) mentions a DTM for the navigability
  study, not published; USGS PRISM-II DEMs are SRTM and ASTER; JICA's Nouakchott DEM of 2009–2010 (from 1:10 000
  contours) is a report only; OpenAerialMap 0 images. Adrar (Atar, Chinguetti): nothing.
- **Mali** (`ml`): IGM's modernisation by IGN FI (2012–2016) gave SPOT-6 1.5 m imagery of the whole country and a
  "geocatalogue and geoportal" (tested live, the IGN FI reference page), but no DEM is listed and the geoportal's
  address is not published (four guessed hosts: no DNS); data.gov.ml no DNS; the Niger Basin Authority's SIE
  (sie.abn.ne) no answer, its models use HydroSHEDS 90 m; Bamako's flood studies use SRTM. Hombori, Bandiagara: no
  DEM, drone or research set found (web search in English and French).
- **Niger** (`ne`): IGNN www.ign-n.ne no answer; niger.opendataforafrica.org 403; data.gouv.ne no DNS; the ANADIA 2.0
  research sets on Mendeley (CC BY 4.0, read on a page) carry no DEM; Niamey's drone imagery (OpenAerialMap, 2017 and
  2024) is imagery only. Aïr: nothing.
- **Chad** (`td`): no cadastre or CDIG portal found; data.gouv.td and www.ign.td no DNS; the ResEau geoportal domain
  (geoportal.reseau-tchad.org) is parked "for sale"; the Lake Chad Basin Commission publishes no DEM. Ennedi,
  Tibesti: nothing.
- **Sudan** (`sd`): the Sudan Survey Authority has no reachable site (ssa.gov.sd no DNS); its 2025 UN-GGIM country
  report (tested live, a PDF) names only global DEMs; Khartoum: a project drone surface model of the CIMA Foundation,
  according to a search summary; one Arabic search. Jebel Marra, the Red Sea hills: nothing.
- **South Sudan** (`ss`): no mapping agency portal; the DEMs in UNEP and HDX catalogues are SRTM; a Juba aerial survey
  was announced (according to a search summary). Flat almost everywhere.
- **Eritrea** (`er`): no national mapping agency online; the best topography is Soviet 1:100 000 maps sold by East
  View (according to a search summary). Highlands: nothing.
- **Djibouti** (`dj`): the national geomatics service has no geoportal found; data.gov.dj no DNS; CERD (www.cerd.dj
  200) links no data; a UAV paper on a Djibouti survey (orbilu.uni.lu) could not be read (certificate error). Lac
  Assal and the Asal rift, Goda: nothing.

17 hosts of the Sahel did not answer at all; several were guessed addresses, since no official one was found.

### For a person in a browser or by mail
- **data.gov.ma** (timeouts from here): MNT or DEM listings. **ANCFCC** (portal in maintenance): open MNT or lidar;
  the Al Haouz drone DTMs (low value).
- **CNCT, Tunisia** (TLS error, 403): MNT products and terms. APAL / UNDP: the Ghar El Melh lidar (low value).
- **INCT, Algeria** (no reachable site): any DEM finer than 30 m of the Hoggar or Tassili.
- **NARSS and the Egyptian Survey Authority**: any DEM of Sinai or St Catherine.
- **Sudan, DIU**: does the Nile lidar DTM exist, and could it be released for a non-commercial site (low hope
  during the war)? **Chad, MATUH**: the N'Djamena lidar (flat).
- **Mali, IGM**: the geoportal's address, and whether a DEM finer than 30 m was made from the SPOT-6 coverage: the
  one national lead that could reach Hombori and Bandiagara.
- **Djibouti, CERD**: any DEM of the Asal rift or Goda; the UAV paper in a browser.
- **Mauritania, the WACA unit**: will the Nouakchott coastal lidar be published (low value)?

## West and Central Africa, the Atlantic islands (2026-11-24)

Senegal, The Gambia, Guinea-Bissau, Guinea, Sierra Leone, Liberia, Côte d'Ivoire, Ghana, Togo, Benin, Burkina Faso,
Nigeria, Cameroon, Equatorial Guinea, Gabon, the Republic of the Congo, DR Congo, the Central African Republic,
Angola, São Tomé and Príncipe, Cabo Verde, Saint Helena, Ascension and Tristan da Cunha. Rows: 25 (`cv`, `cv-cf`
and one row per other country or territory).

Summary: only Cabo Verde has a real candidate: a 5 m DTM of every island on the national agency's open WCS. A UAV
surface model of Fogo's caldera floor is open but small. Nothing over Mount Cameroon, the Mandara, Man's granite
domes, Zuma, Olumo, Idanre, Tundavala, Pungo Andongo or Pico Cão Grande.

### Cabo Verde (INGT / IDECV): 5 m DTM of every island on an open WCS (cv)
- **Verdict**: needs a mail first; priority medium.
- **Terms**: no licence page found. The WCS and WMS capabilities (tested live; rechecked) say `Fees NONE`,
  `AccessConstraints NONE`, provider "Instituto Nacional de Gestão do Território", contact ingt@ingt.gov.cv:
  https://geoservicos-ingt.gov.cv/geoserver/ows?service=WCS&request=GetCapabilities&version=2.0.1 . INGT's IDECV page
  (https://ingt.gov.cv/ingt/Servi%C3%A7os/idecv/) links this GeoServer, a Lizmap geoportal (no terms shown) and the
  ArcGIS Hub idecv.gov.cv (its search API: 0 items for "modelo", "ortofoto", "altimetria"; the Hub's own terms not
  read). No usage limits published. A 2026 paper (Zoologia Caboverdiana 14(1), read on a page) names INGT as the
  official source but still recommends GLO-30 for elevation: the WCS DTM does not seem widely known.
- **Data** (tested live): 43 WCS coverages: `altimetria__mdt_<island>` (ten islands: br Brava, bv Boa Vista, fg Fogo,
  ma Maio, sa Santo Antão, sl Sal, sn São Nicolau, st Santiago, sv São Vicente, sz Santa Luzia; rechecked),
  `sombra_*` (hillshade), `piramide_topo_*`, `piramide_orto_*` and three `riscos_*`. EPSG:4826 (WGS 84 / Cape Verde
  National), axis labels `M P`; 5 m pixels; GeoTIFF int16, nodata −32768, uncompressed, **100 % whole metres**
  (e.g. `mdt_sa` 8479 × 6601 px). Origins are not on whole metres and differ per island (sa 16674.84 / 280617.77).
  The sea is partly nodata (a São Nicolau box was 95.3 % valid with a minimum of 0). **No DSM**; the year and method
  are stated nowhere.
- **Quality** (tested live): slopes reach 82–83° on 5 m pixels (São Nicolau, Santo Antão; p99 56–66°), far more
  detail than 30 m. São Nicolau's values are uniform modulo 5 and 10 m (no contour artefacts); a gentle box on Santo
  Antão has a mild excess at multiples of 5 m and 10 % flat-neighbour pixels, so part of the model may be
  interpolated from contours on gentle ground. Against GLO-30: Santiago median +1.6 m, São Nicolau +0.2 m, Santo Antão
  −2.0 m (p5 −31 m in the ribeiras), Fogo +0.5 m: orthometric heights consistent with EGM2008, no shift.
- **Access**: `...&coverageId=altimetria__mdt_<i>&format=image/tiff&subset=M(x0,x1)&subset=P(y0,y1)`; 500 m boxes in
  0.7–1.8 s (74 kB). Hosted size if ever needed: about 0.3 GB (an estimate).
- **Orthophoto** (tested live): 0.4 m RGB pyramids readable as WCS coverages `carto_base__piramide_orto_<i>` (axes
  `E N`, `format=image/jpeg`; a 200 m box 36 kB in 1.9 s, sharp, no watermark). The WMS GetMap fails (a
  NullPointerException in 1.3.0 and 1.1.1); the WMTS lists `carto_base:orto_cv` in EPSG:4326 only and a GetTile at
  z15 returned an error (possibly the tile indices; unresolved).
- **Fit**: `WcsTiles` with fetch resolution 5 m, source CRS EPSG:4826, a small table of island extents to
  coverage ids and a `grid_origin` per island; whole metres as Espírito Santo. Effort M (low per island, the
  coverage choice is the work). No new dependency.
- **Highline**: Santo Antão's ribeiras (Torre, Paul, Garça), Fogo's Bordeira caldera wall (about 1 km) and Pico do
  Fogo, São Nicolau (Monte Gordo), Brava, Santiago's Serra Malagueta.
- **Risks and open questions**: the licence (automatic reads, caching, derived lines, the credit wording); year and
  method (contours on gentle ground?); whether a finer DTM or a DSM exists; a small agency's single server: one
  connection and a slow rate.

### Cabo Verde, Fogo: Chã das Caldeiras UAV DSM 0.25 m (cv-cf): own hosting only
- Zenodo 4553932 (v1, 2021-02) and 4718520 (v1.3.0, 2021-04), CC BY 4.0, University of Lisbon and Beira Interior
  (tested live); paper ESSD 13, 3179 (2021) (read on a page: https://essd.copernicus.org/articles/13/3179/2021/): an
  eBee UAV with RTK GNSS, December 2016, 23.9 km², ellipsoidal heights (ITRF2014). The Bordeira wall is not
  described as modelled; only its base is reached.
- File (tested live): `cha_caldeiras_dsm_25cm.tif`, 2.64 GB, EPSG:32626, float32, nodata −10000, uncompressed one-row
  strips, no overviews; a 40 × 40 m window took 9.2 s (about 18 MB of strips). Version 2 only as ZIPs (832 MB at
  25 cm, 4.4 GB at 10 cm).
- Fit: download once, geoid correction, average to 1 m, then `GridTiles` on the mirror; effort M. Worth it only if
  INGT says no: a surface model of a small area, a 2016 snapshot of an active volcano. Priority low.

### Countries with nothing (channels tried)
For every country, tested live: OpenTopography `otCatalog` for the region and nine place boxes (Fogo, Santo Antão,
Mount Cameroon, St Helena, Ascension, Tristan, São Tomé, Freetown, Accra; all empty; a control box at Yosemite
returned data); HDX CKAN by term (elevation, DEM, DTM, DSM, lidar, drone, topography) over all 22 country groups
(only OCHA's SRTM-based DEMs and contours); ArcGIS Online by bounding box (elevation, DEM, DTM, DSM, MNT, MNS, MDT,
lidar, terrain); Zenodo (13 place queries), NASA CMR, OpenAerialMap (São Tomé, Cabo Verde, St Helena); web searches
in English, French and Portuguese. Not tried or not finished: the World Bank data catalogue (its API answered 429
twice); the AWS and Azure registries, source.coop and Figshare (in the aggregators' part); PANGAEA beyond Tristan;
the agencies' own hosts for Togo, Ghana's Lands Commission, OSGOF / GRID3 and Open Cities Africa (one web search
each).

- **Senegal, The Gambia, Guinea-Bissau** (`sn`, `gm`, `gw`): OCHA SRTM DEMs and WACA coastal work only. Flat.
- **Guinea** (`gn`): no national DEM found (according to a search summary; IGN Guinée's host not fetched). Fouta
  Djallon: 30 m only.
- **Sierra Leone** (`sl`): data.gov.sl gave no API answer; the World Bank's Freetown items are land cover.
- **Liberia** (`lr`): World Bank Monrovia "digital twin" items (`monrovia_dtm` image service, `DTM_Block_*`), not
  opened; a flat city.
- **Côte d'Ivoire** (`ci`): Abidjan project image services (`MCA_DemBNETD`, `ESOC_LidarMNT`, `ESOC_MNT_*`), not
  opened; a flat city. Nothing for Man's domes.
- **Ghana** (`gh`): data.gov.gh search for elevation, lidar and contour: no results (tested live); a UAV lidar of
  three Accra sites (a 2022 paper) and WACA beach lidar at Dansoman are unpublished (according to a search summary).
- **Togo** (`tg`): old JICA topographic database projects only (according to a search summary).
- **Benin** (`bj`, tested live): ign.bj's open catalogue has 14 GeoJSON sets and no elevation; the OGC hosts listed
  at geo.ign.bj did not connect; the Géoportail is "en cours de construction"; the 2014–2018 MNT and 0.5 m
  orthophotos (EU / IGN FI) are sold as "Prestations".
- **Burkina Faso** (`bf`): one third-party "DTM 2024" image service (not opened); nothing from IGB.
- **Nigeria** (`ng`): the national 20 m SPOT DEM of 2012 is not open (according to a search summary); a World Bank
  Abia State DSM image service (flat, not opened). Nothing over Zuma, Olumo or Idanre.
- **Cameroon** (`cm`): nothing over Mount Cameroon or the Mandara (INC's host not fetched).
- **Equatorial Guinea, Central African Republic** (`gq`, `cf`): nothing.
- **Gabon** (`ga`): AfriSAR LVIS (2016) footprint ground heights at four forest sites, behind an Earthdata login. No
  cliffs.
- **Republic of the Congo** (`cg`): a Zenodo UAV lidar of two forest plots (2019). **DR Congo** (`cd`): SRTM contours
  and Nyiragongo InSAR only.
- **Angola** (`ao`): no geoportal DEM found (IGCA's host not fetched). Nothing over Tundavala or Pungo Andongo.
- **São Tomé and Príncipe** (`st`): 15 drone orthomosaics of coastal villages (2017, CC BY 4.0) on OpenAerialMap
  (tested live); no published surface model. Nothing over Pico Cão Grande.
- **Saint Helena** (`sh-hl`): SAERI's CKAN (tested live) lists a "2014 Digital Elevation Model (Airbus Pleiades)" and
  "2014 DSM derived datasets", both `other-closed`, "End use is highly restricted"; contours, TIN and slope closed
  too.
- **Ascension** (`sh-ac`): nothing (SAERI none; NERC holds bathymetry only).
- **Tristan da Cunha** (`sh-ta`): Backes and Teferle 2020 (Frontiers in Earth Science 8:319) made 1–10 m
  satellite-stereo DEMs with ellipsoidal heights; the paper says they are in PANGAEA, but no record was found
  (tested live).

### For a person in a browser or by mail
- **INGT, Cabo Verde** (ingt@ingt.gov.cv): the terms of `altimetria__mdt_*` (automatic reads by a public
  non-commercial site, caching, derived lines, the credit wording), the model's year and method, a finer DTM or a
  DSM, the orthophoto's terms and a working WMTS or WMS.
- **St Helena Government, GIS section**: any elevation data not under the Airbus licence.
- **IGN Bénin** (contact@ign.bj): when geo.ign.bj comes online and whether the MNT will be in it (low value).
- **The Tristan da Cunha DEMs' author** (University of Luxembourg): the deposit and its licence (low value).
- **The World Bank data catalogue**: "digital elevation" for Freetown, Accra and Lagos, searched by a person
  (the API's limit).

## East and Southern Africa, the Indian Ocean islands (2026-11-24)

South Africa, Lesotho, Eswatini, Namibia, Botswana, Zimbabwe, Zambia, Malawi, Mozambique, Tanzania with Zanzibar,
Kenya, Uganda, Rwanda, Burundi, Ethiopia, Somalia, Madagascar, Mauritius with Rodrigues, Seychelles, Comoros. Rows:
23 (`za-wc`, `za-kzn`, `za-mp` and one row per country). Réunion and Mayotte are built sources and were not
researched.

Summary: no country publishes an open terrain model of 1–5 m by an automatic path over highline terrain. The best
real find is Cape Town's 2025 lidar. Everything else that is open covers small research or urban areas, or is
Rwanda's 10 m model.

### City of Cape Town: 2025 lidar, served as pictures, data on request (za-wc)
- **Verdict**: needs a mail first, then own hosting; priority medium.
- **Data** (tested live): the City's ERDAS APOLLO server lists its services at
  `https://cityimg.capetown.gov.za/erdas-iws/esri/GeoSpatial%20Datasets/rest/services?f=pjson` (rechecked):
  `Elevation_DTM_2m` ("The 2025 2m raster elevation model (bare earth/digital terrain model) is derived from 2025
  LIDAR data", file `/Elevation/LiDAR2025_2m_DTM_v1.tif` of 2025-09-08), `Elevation_DTM_5m`, `Elevation_DTM_10m`,
  `Elevation_Height_Map_1m` (an nDSM "derived by subtracting the 2025 1m DEM from the 2025 1m DSM ... Heights less
  than 2m are excluded") and `Elevation_CCT_GLM2019_5m_DEM` (the 2018–2019 lidar, "vertical accuracy of 30cm", "SA
  Land Levelling Datum and the SAGEOID2010"). So a 1 m DEM and a 1 m DSM exist but are not published. The 2024–25
  lidar has 15 points/m² and 0.1 m vertical accuracy, according to a search summary. Extent x −64 028..4 000,
  y −3 803 550..−3 705 000 in ESRI wkid 20482 (a Hartebeesthoek94 TM at 19° E with x0 = y0 = 0 fits it; the EPSG
  code is unconfirmed).
- **Heights exist on the server** (tested live): WMS GetFeatureInfo on `/erdas-iws/ogc/wms/GeoSpatial%20Datasets`,
  `layers=Elevation_DTM_2m`, `info_format=application/json`: Table Mountain 588.623 m and 736.788 m, Lion's Head
  658.034 m (the GLM 5 m: 662.2 m), Cape Point area 5.36 m; millimetre values, band 1 = 255 is an alpha mask. One
  point per request: no way to download data.
- **No bulk path** (tested live): `MapServer/export` with `format=tiff` gives an ImageX XML error, `tiff8` an 8-bit
  RGB hillshade with no georeference, REST `identify` RGB only, ImageServer and WCS 404, WMS formats jpeg, png and
  webp only, ImageX `type=tif` answers a JPEG; 4–8 s per request. The other folders of
  `citymaps.capetown.gov.za/agsext` have no ImageServer. Not checked by the recheck: that every service serves
  pictures only.
- **Terms** (read on a page): the terms of use (https://www.capetown.gov.za/General/Terms-of-use-open-data): no
  licence name, no attribution wording, "as is", the City may change them. The Open Data Policy v3
  (https://www.capetown.gov.za/media/vg2plaql/open_data_policy.pdf): "Open data means data that can be freely used,
  shared and built-on by anyone, anywhere, for any purpose"; access "free of charge and will not require prior
  registration". The how-to guide (ArcGIS item 99defafc0b354579a544855947eed8f4): the GLM 2 m contours and the 5 m DEM
  come from the City Maps Office, "There is no cost involved". The tariff 2025/26 (item
  b5af58ae77c744a6861faab87544d20e): "Latest available Lidar data set: Labour, per hour", R384 with VAT.
- **Vector data** (tested live): the GLM 2 m contours as a FeatureServer; contours collapse on cliffs, so they are
  no substitute.
- **Orthophoto** (tested live): WMS layer `Aerial Imagery_Aerial Imagery 2026Jan` (yearly back to 2004): a 512 px
  GetMap in EPSG:3857 came back as a 61 kB JPEG in 7.8 s, clean, no watermark; `Fees` and `AccessConstraints` None.
- **Highline**: high. The Table Mountain front (a wall of about 600 m), Lion's Head, the Twelve Apostles, Chapman's
  Peak, Silvermine and Muizenberg, the Cape Point sea cliffs: all inside the metro.
- **Fit**: an own hosted copy (`GridTiles` and the mirror) after a delivery, effort M. About 10–25 GB for 2 460 km²
  of 1 m DTM and DSM (an estimate, not measured).
- **Risks and open questions**: the City may treat lidar as a paid "spatial data service" rather than open data; the
  CRS and vertical datum of the 2025 products; whether the Open Data Policy covers republishing tiles on a public
  non-commercial site; the attribution wording.

### eThekwini / Durban: a 0.1 m patch published, the 2016 metro lidar not (za-kzn)
- **Published** (tested live): `https://digitaltwin.durban.gov.za/hosting/rest/services/derived_products/phase_0_dem/ImageServer`
  and `phase_0_dsm`: F32, 0.1 m, EPSG:3857, over about 7.5 × 11.5 km of Durban North and Umhlanga (lon
  31.036–31.114, lat −29.751..−29.647); no description, no `copyrightText`, no `noDataValue`. An `exportImage` of a
  500 m box in EPSG:3857 (`pixelType=F32`, nearest neighbour) returned 200, 1.05 MB float32 in 3.6 s, 6.75–46.37 m.
  No licence found. No highline value: a no-go.
- **The 2016 metro lidar** (according to a search summary, an Esri user-forum deck) is not published. Kloof Gorge
  (Krantzkloof) and Monteseel (Hillcrest, Botha's Hill), sport crags of about 200–300 routes, lie inside eThekwini
  (read on a page). A mail at low priority.

### Kruger National Park: 2018 image-matching models on CEDA (za-mp): open, no value
- Record (read on a page): https://catalogue.ceda.ac.uk/uuid/deab4235f1ef4cd79b73d0cbf2655bd7 (2018, DMC photos,
  semi-global matching, 25 cm). Licence (tested live, `00README_catalogue_and_licence.txt`): CC BY 4.0, "Public data
  ... available to both registered and non-registered users".
- Files (tested live): `https://dap.ceda.ac.uk/neodc/dem/kruger/v1.0/sep2018_oct2018/` has DTM and DSM at 0.25 m,
  1 m and 5 m; DTM/1m holds 47 files of 0.3–2.4 GB. Header by `/vsicurl/`: EPSG:32736, 1.04 m pixels, origin
  283090.63 / 7510266.82, float32, nodata −3.4e38, LZW, one-row strips (not COG).
- Technically a go, but no value: a national park (the Lanner and Olifants gorges are in it; whether rigging is
  allowed was not checked, and is assumed unlikely). Priority low.

### Rwanda: a national 10 m model (rw)
- WASAC's DEM (read on a page: https://github.com/WASAC/rwanda-dem, also on UNDP's GeoHub): CC BY 4.0, made from
  the aerial survey of about 2008–09 (closer to a surface model); outliers replaced by GLO-30, a 2 km border strip is
  GLO-30, and about 10 × 35 km near Cyangugu is missing.
- File (tested live): `https://wasac-data.water-gis.com/dem/Rwanda_DEM-10m-ARD.cog.tif`, 649 MB, EPSG:3857 at
  10.04 m, LZW; GDAL needs `GDAL_HTTP_VERSION=1.1`; a window at Karisimbi 3912–4329 m. A copy on source.coop
  (`smartmaps/rwanda10`), according to a search summary; NISR's ArcGIS ImageServer answers a token error.
- Fit: `FileBlocks` on the one COG (Web Mercator, resampled), effort S. Priority low: 10 m only, little highline
  terrain.

### OpenTopography research sets: no value
`otCatalog` by bounding box for every country (tested live) found, besides global sets: the Kruger-Malale scarp DSM
(10.5069/G9T43R91); the Hebron Fault in Namibia, 2017 (WorldView-3; CC BY 4.0 according to a search summary);
point clouds of the Bilila-Mtakataka fault in Malawi; in Ethiopia Dabbahu (2009 lidar, 0.5 m), Chabbi and Urji at
Corbetti (2012 lidar), Gedemsa and Fentale (Pléiades), Lee Adoyta (Afar). Nothing for Tanzania, Rwanda, Burundi,
Kenya, Uganda, Madagascar, the Comoros, Mauritius, the Seychelles or Botswana. None has highline value.

### Countries with nothing (channels tried)
For every country (tested live): OpenTopography by box; ArcGIS Online image, elevation and tile layers per country
name (almost all SRTM copies on `maps.rcmrd.org`, plus private users' maps); RCMRD's ArcGIS server, all 21 folders
(SRTM 30 m, a 90 m DEM of Madagascar, land cover); HDX CKAN (0 for each country with lidar, DTM, DSM, elevation
model, MNT, MDT; "Kenya" alone gives 547); PANGAEA (marine or geochemistry); Zenodo by place names; one web search
per country or group. Not tried: the AWS and Azure registries and source.coop per country (in the aggregators'
part), Digital Earth Africa (30 m), the KOICA and JICA report libraries. The World Bank data catalogue API answered
429.

- **South Africa, national** (`za`): the old portal cdngiportal.co.za did not connect, www.ngi.gov.za and
  www.dalrrd.gov.za do not resolve; the new portal https://ngigeoportal.dlrrd.gov.za/cdngiportal/ answers 200; its
  APOLLO server answers CSW GetCapabilities but GetRecords 401; its imagery WMS (25 cm provincial mosaics 2017–2024,
  50 cm national; Fees and AccessConstraints None) answered `LayerNotDefined ... not found in the datastore` to every
  GetMap, retried once (users reported the same in May 2026, read on a page); no WCS. The national DEM is 25 m and
  incomplete, SUDEM is commercial (according to a search summary). The Western Cape's server has contours only, its
  open-data folder needs a token; CapeFarmMapper has no public REST directory; Johannesburg only a private 0.3 m
  tile layer with no licence; Tshwane and Nelson Mandela Bay nothing; SAEON and SANSA not searched beyond the general
  searches.
- **Lesotho, Eswatini** (`ls`, `sz`): RCMRD's SRTM only; no agency product found.
- **Namibia** (`na`): the Directorate of Survey and Mapping lists no product; Hebron only.
- **Botswana** (`bw`): a 30″ Global Map DEM of 2003 only.
- **Zimbabwe, Zambia** (`zw`, `zm`): nothing for the Victoria Falls gorges or Chimanimani.
- **Malawi** (`mw`): MASDAP unreachable; OpenTopography point clouds; nothing for the Shire.
- **Mozambique** (`mz`): the NASA CMS Zambezi delta mangrove lidar of 2014 (115 km², LAZ, Earthdata login); a
  Portuguese search found nothing from CENACARTA.
- **Tanzania with Zanzibar** (`tz`): ZMI imagery is CC BY 4.0; a surface model was made but not published
  (according to a search summary); Ramani Huria likewise.
- **Kenya** (`ke`): SRTM copies only; a 250 m ministry DEM marked "Internal Only".
- **Uganda, Burundi, Somalia, Comoros** (`ug`, `bi`, `so`, `km`): RCMRD's SRTM only.
- **Ethiopia** (`et`): no open data of EGII; the OpenTopography volcano sets only.
- **Madagascar** (`mg`): FTM, no open DEM (according to a search summary).
- **Mauritius with Rodrigues** (`mu`): data.govmu.org (CKAN, 856 datasets): 0 for elevation, lidar, DEM, contour or
  topograph (tested live).
- **Seychelles** (`sc`): GFDRR drone and Geomer UAV work with no published DEM (according to a search summary);
  Zenodo has drone DEMs of Aldabra atoll only.

### For a person in a browser or by mail
- **City Maps, Cape Town** (city.maps@capetown.gov.za): the 2025 1 m DTM and DSM, or the 2 m DTM; whether the Open
  Data Policy covers republishing tiles on a public non-commercial site; the attribution wording; the CRS (ESRI
  wkid 20482 is which EPSG?) and vertical datum of the 2025 products.
- **CD:NGI** (sales@dlrrd.gov.za): any DEM finer than 25 m, the portal's download terms, the broken WMS.
- **eThekwini GIS**: the 2016 metro lidar and its licence.
- **MASDAP, Malawi**: unreachable from here.
- **The World Bank data catalogue**: a search by a person (the API answered 429).

## After the survey: Spain's zeros, fixed (2026-11-27)
Measured with real searches and fixed in `spain` (the user's decisions of 2026-11-26 and 2026-11-27; the detail in the
roadmap's "A surface model that covers less than the terrain" and in `sources/catalogue/spain.py`):
- MDT05 and MDS05 answer 0.000 without a nodata value for the sea and for the land beyond their data, in rectangular
  blocks around Ceuta (ending north of Fnideq) and Melilla, and at the borders (Portugal at Elvas, France at
  Banyuls). As heights they made false walls of up to 322 m at the blocks' edges, and the four best spots of a 5 km
  search at Ceuta were false: the open questions above, answered.
- `spain` now takes heights of exactly 0 m as no data in both models: the sea is filled as sea from the coastline,
  the land from France's data or the 30 m models. Land at exactly 0.000 m becomes a gap too (38 pixels in Melilla).
  `spain_canarias` keeps its zeros (its sea is 0 m in the data).
- Where MDS05 holds only zeros (Ceuta, Melilla) the surface stays empty instead of being filled from the 30 m radar
  model: a line wholly over it reads "not measured" (the regression entry R96, a 5 km search at Ceuta: 4 797 lines in
  281 spots, none over trees). A line that also crosses sea the terrain model has no data for is measured on those
  sea pixels alone (445 of 2 554 lines of a wide Melilla search), kept so by the user.

## Links
- https://geoservicos-ingt.gov.cv/geoserver/ows?service=WCS&request=GetCapabilities&version=2.0.1,
  https://ingt.gov.cv/ingt/Servi%C3%A7os/idecv/
- https://cityimg.capetown.gov.za/erdas-iws/esri/GeoSpatial%20Datasets/rest/services?f=pjson,
  https://www.capetown.gov.za/General/Terms-of-use-open-data, https://www.capetown.gov.za/media/vg2plaql/open_data_policy.pdf
- https://digitaltwin.durban.gov.za/hosting/rest/services/derived_products/phase_0_dem/ImageServer
- https://catalogue.ceda.ac.uk/uuid/deab4235f1ef4cd79b73d0cbf2655bd7, https://dap.ceda.ac.uk/neodc/dem/kruger/v1.0/sep2018_oct2018/
- https://github.com/WASAC/rwanda-dem, https://wasac-data.water-gis.com/dem/Rwanda_DEM-10m-ARD.cog.tif
- https://essd.copernicus.org/articles/13/3179/2021/ (Fogo), https://portal.opentopography.org/dataspace/dataset?opentopoID=OTDS.102026.32629.1 (Guemassa)
- https://ignfi.fr/references/geodesie-orthophotographie-et-bathymetrie-au-soudan/,
  https://data.jrc.ec.europa.eu/dataset/65909314-0273-575c-9a7e-9126289b8af3
- https://servicios.idee.es/wcs-inspire/mdt, https://wcs-mds.idee.es/mds (Ceuta and Melilla)
