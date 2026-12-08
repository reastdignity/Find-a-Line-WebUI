# Finding and adding a data source

How to research a country's elevation data and decide how Find-a-Line gets it. Learned with Poland, Malta, Spain (2026-10-23/25), with Switzerland, Slovakia and Greece (2026-10-25) and with the USA (2026-10-26/30; see the roadmap, "New data sources"). The mechanics of adding a `Source` are in section 6, "Adding a country: the catalogue entry"; the data checks after it are in docs/regression-tests.md, "Data checks for a new source".

## 1. What to find out
For the terrain model (DTM, ground only) and the surface model (DSM, trees and buildings) separately:

| Question | Why it matters | Bad answers seen |
| --- | --- | --- |
| Resolution and coverage; survey years; is a newer cycle under way? | 1–2 m is the useful range; a partial newer cycle means versions per area | Slovakia: 0.5 m 2nd cycle in 16 of 73 lots |
| The program's own status map and plans (coverage now, next year) | where the data really is, what is restricted or in progress; links for the roadmap | USGS 3DEP: FY26 status and FY27 partnership maps; "some areas are restricted" (tribal lands); its table of surveys (WESM) says per survey which products it qualifies for, but "qualifies" is not "published" (docs/usa-data.md) |
| Does a newer survey replace a whole tile, or only part of it? | "newest file per tile" is right only for whole tiles | USA: a 2020 project a 10 MB sliver of a tile whose 2019 file covers it all |
| Is there a seamless product built from the surveys? | one file per place, but it may lag the surveys and use another CRS | USGS S1M: 21% of CONUS, Albers, older than the newest projects; not used, since it is built from the same surveys as the per-project 1 m DEM, is backfill from coarser DEMs beyond them, and would be resampled onto the working grid (docs/usa-data.md) |
| File layout: tiled or COG, file size | tiled files can be read in windows over HTTP, so huge files are no obstacle | USA: 10–450 MB tiles, Alaska 900 MB cells, all tiled |
| Licence and who may get it | must allow automatic download (and, for a public site, redistribution) | Greece: public bodies only |
| CRS and **vertical datum**, as the files name them | heights shown to users; gap filling against Copernicus; the working grid | Slovakia WCS: ellipsoidal heights, 43 m above sea level; Slovakia's TIFFs: a `LOCAL_CS` only; Alaska's IfSAR: Albers on "GRS80, datum not specified" |
| Value precision (cm, mm, whole metres) | whole metres make slopes and clearances coarse | Malta 2018 and Spain's WCS GeoTIFF: whole metres |
| Pixel alignment (edges or centres on whole metres) | `grid_origin`; half a pixel off smooths cliff edges | Poland's sheets: centres on whole metres (`grid_origin` 0.5) |
| Is the service being shut down, replaced or moved? Read the provider's news, migration or "services to be closed" lists and the terms page **as of today**, not only the service's capabilities | a source built on a service due to close breaks within months; licences also change (a survey's notes age) | Denmark (checked 2026-11-01): Dataforsyningen's `dhm_wcs_DAF` and `orto_foraar_DAF` answered normally, but its list "Oversigt over tjenester der lukkes på Dataforsyningen" (updated 2026-10-06) closes them for the modernised Datafordeler (an API key; the old access ends 2027-01-15), and the licence had changed to CC BY 4.0 in May 2024 while the survey of 2026-10-31 still quoted the 2022 terms |
| Access methods (below), with the source's own recommendations and its **usage limits in numbers**: the API or download service's terms page (requests per minute, day or year, parallel connections, volume), whom to tell before large downloads, the backoff it asks for, whether whole datasets come on a storage medium. Look for it first, before any code, and put the numbers and the URL in the report; the numbers go into `sources.net.HOST_RATES_OF` (a rate) or `HOST_SLOTS_OF` (connections), with the quote, URL and date | how to download without being blocked; the numbers set our concurrency and a per-host rate | swisstopo: the FSDI terms, section 2.3 (https://www.geo.admin.ch/en/general-terms-of-use-fsdi, binding in German): 40 requests/min on *.geo.admin.ch (data.geo.admin.ch has no row of its own), 1200/min WMTS; contact info@geo.admin.ch before exceeding; backoff with jitter up to 64 s; whole datasets on a storage medium through geodata@swisstopo.ch. Found late (2026-11-01): our downloads had exceeded it |
| Does a DSM exist and is it reachable the same way? | without it, lines over trees are not marked | Slovakia: DSM only in 155 GB ZIPs |
| Orthophoto WMS/WMTS: CRS (EPSG:4326 or 3857), terms, watermarks | the map background, offline tiles | Greece: watermark; EPSG:900913 gives blank images |

Start with the survey of 2026-10-31 and its second pass of 2026-11-24 ([source-survey.md](source-survey.md)): what was found for 331 countries and regions of Europe, the Americas, Oceania, Asia and Africa, with links, quick tests and open questions; check that it still holds. Where to look: the national mapping agency's geoportal and its "download" or "open data" pages; the INSPIRE geoportal of the country (CSW search for "Elevation"); data.europa.eu with a country filter; the JRC survey of open LiDAR in Europe (publications.jrc.ec.europa.eu, JRC126223); OpenTopography's catalogue for small LiDAR sets. Read the terms page itself, and the licence files inside downloads (Slovakia's ZIPs carry a PDF).

## 2. Ways to get the data, best first

| Way | Use when | Pros | Cons | In the code |
| --- | --- | --- | --- | --- |
| **Files per sheet/tile, found through an index** (WFS sheet index, STAC API) | the source publishes ready files | fast static downloads (Poland 17 MB/s, Switzerland 40 MB/s), full precision, versions visible (year in the name), what sources recommend for offline use | whole sheets even for a small area; versions to choose and prune; an index to query (cache its answers) | `SheetTiles` (Poland: `WfsSheets`, our WFS requests with the GML read by pyogrio, + `SheetFile`), `StacTiles` (Switzerland: `StacItems`, a search of pystac-client, + `Download`); both `IndexedTiles` (a `CachedIndex` with `NewestPerSheet`) |
| **Windows of big tiled files over HTTP** (GDAL `/vsicurl/`, range requests) | files of hundreds of MB that are tiled or COG | only the blocks over the area (El Capitan: 15 MB instead of 560 MB), full precision, no conversion, exact pixels | a block per request round (about 2 s per 1 km); versions must be composed when surveys cover parts of tiles; each file's CRS must be checked | `TnmBlocks` (USA, through the TNM API: `TnmProducts`, `ComposedBlocks`), `DegreeBlocks` (1° files at a fixed URL: `TenthDegreeTiling`), `FileBlocks` (fixed files on a metric grid or one national COG: `FileBlockTiling`, Austria); all read by `Windows` |
| **Files on a fixed grid** (URL from the tile name) | tiles on a known grid, one version | simplest, no index | no version information | `DegreeTiles` (Copernicus, FABDEM: `DegreeTiling` + `Download`) |
| **WCS 2.0** | no files, or files only as huge archives | any box, small requests | the server generates every tile (slow: Poland 30–50 s per 2 km); server-side downsampling may lose data or average oddly; size limits (~2000 px, Slovakia fails at 20 km); 404 beyond the coverage (clip to DescribeCoverage); GeoTIFF output may be 8-bit or whole metres (prefer ASCII grid or float GeoTIFF; ask for DEFLATE) | `WcsTiles` (`WcsTiling` + `WcsReader`) with `fetch_res` = native resolution |
| **Our own hosted copy** (when the licence allows redistribution) | only huge archives (one compressed file per country) or e-mail exports | small tiles on our terms, one mechanism for DTM and DSM | download, convert and host once; keep it up to date; attribution; the home server's uplink and upkeep | `GridTiles` (`MetricTiling` + `TileBases`: Slovakia, Madeira, Valle d'Aosta), served by the project's data server (docs/mirror-hosting/spec.md) |
| Rendered WMS images, hillshades, viewer tiles | never for elevation | – | pictures, not heights | – |

Rules of thumb:
- Ask for the native resolution and downsample locally (`fetch_res`); never trust server-side downsampling without checking the share of valid pixels at 5 m.
- Read every download with a byte cap: some servers ignore HTTP Range and stream the whole file (Wallonia's 50 GB ZIPs, an English survey tile, seen 2026-10-31).
- When a service refuses scripts (403, a CAPTCHA, a firewall), note it and ask the agency; never work around it with another User-Agent.
- Try older protocol versions before giving up: Norway's WCS 2.0.1 answers 400 where 1.0.0 works.
- A WCS may refuse a request with HTTP 200 and an XML exception report (Geonorge's ArcGIS WCS 1.0.0), and its
  DescribeCoverage's size limit may not be the one it enforces (3840 × 2160 advertised, 4096 a side enforced): find the
  real limit, and make sure a refusal fails as a raster and is never stored.
- Files named other than `.tif` are refused by our GDAL settings ("does not exist in the file system":
  `CPL_VSIL_CURL_ALLOWED_EXTENSIONS` in `net._gdal_http`, `.tif,.tiff` since LINZ's sheets).
- Check the global fallback in a new region: FABDEM's groups of 170-180° E end at "W180", which nobody had hit
  before New Zealand.
- The coarse overviews of a COG mosaic may show data its full resolution does not have (HRDEM's cell 5_3): check
  coverage at full resolution.
- A national mosaic in a conformal conic with far-apart standard parallels (Canada's EPSG:3979, 49 and 77° N)
  has several per cent of scale error: keep its native grid only when resampling would be worse (data already
  resampled once), and say the error in the description.
- A `FileBlocks` block must lie inside one file: when the files' edges are not multiples of the wanted block size from
  0, an `origin` puts the blocks on them (New Zealand's 8 m DEM: 4 km blocks from (0, 2000)).
- A WMS can be a data service (IGN's WMS-R): check that its GeoTIFF holds the raw values (float32, the nodata value,
  identical to the source on pixel-aligned boxes; halves and one-pixel shifts give the same values), and before
  reading a coarser resolution through it, that the server's coarser answer is an exact mean (IGN's is: a quarter
  of the volume).
- Some servers answer intermittent errors that look permanent (IGN's LayerNotDefined for a layer it has): probe a
  few hundred requests before trusting one error.
- An ArcGIS ImageServer may answer an error with HTTP 200 and the content type of the image asked for (ČÚZK: JSON
  as `image/tiff`): check the answer's magic bytes, never its content type; and it answers 0 without a nodata tag
  outside its data unless `noData` is given.
- Two models of one provider may lie on different grids (ČÚZK's DMR 5G and DMP 1G, 0.71 m apart): find each
  model's pixel edges, put the working grid on the terrain model and let the mosaic resample the surface model.
- A ZIP whose members' names carry a survey year cannot be read through `/vsizip/` without knowing the names: match
  the members by a regex and merge them (`SheetFile(members=...)`); a DOM may name a compound CRS (horizontal +
  DHHN2016): force the layer's horizontal CRS. A Nextcloud public share (GeoSN) answers HEAD with 401 but GET
  normally: probe with a ranged GET.
- A Land's WCS can be worse than its downloads (LGL: whole metres on 1.002 m pixels).
- Recorded answers of a reader must not be named `answers.json` under `tests/data/recorded/`: `tests/test_parts.py`
  replays every such file as an index cassette.
- A Metalink of a whole region (RFC 5854: names, sizes, SHA-256, mirrors) is a cheap and complete index: fetch it
  once per TTL, never once per tile; files without dates are versioned by their checksum (`ShaPerTile`).
- A product with no 1 m file but a finer one (Bavaria's DOM20 at 0.2 m) is averaged on its own pixels before caching
  (`Download(average=...)`); bilinear resampling of a finer grid is wrong for this.
- A server may stream an XML declaration alone as its first chunk (MapServer): never decide on the first chunk.
- An open S3 bucket is listed anonymously with `?list-type=2&prefix=` over plain HTTP (no SDK); ask per place prefix
  (tile names), not per collection; S3 keeps a key and replaces its content on re-upload, so the ETag goes into the
  version key. A portal's catalogue API (SRSP's) gives each collection's flight dates and its credit wording when its
  web pages are JavaScript only.
- A third-party verbatim copy (Tasmania's DEM on Source Cooperative) is fine when the licence allows redistribution:
  credit the licensor in its own wording, name the copy in the notice, and give the cache folder a date (nothing
  promises updates). An ArcGIS MapServer's Copyright Text (`?f=json`) can be the licence its service terms point to.
- A coastal regression's numbers depend on the coastline source (the world file, Overpass or the Copernicus mask):
  every baseline rests on the world file, which a scratch cache gets by `tests/regression.py --cold` (seeded by hard
  links); a run on another source prints `unverified` and `--update` refuses a fallback (docs/regression-tests.md).
- A provider's own host starts slow: until its limits are known in numbers, one connection (`net.HOST_SLOTS_OF`) and
  a request rate (`net.HOST_RATES_OF`), and a file read by windows goes through our own ranges (`ranged=True`), so
  every request waits its turn (GDAL sends a block's ranges on several connections at once, about 17 requests a
  block). Development counts too: `tools/check_source.py`, the probe and a test loop read the same host.
  basisdata.nl blocked a development network on 2026-11-15 after about 18 parallel window reads per island at 4
  connections; a host that blocked us once stays at that rate until the provider answers.
- Look at the edges of the data: South Tyrol's WCS blends the pixels next to its nodata edge with 0 (false steps of more than 1000 m; `edge_px`), Saxony-Anhalt's answers 0 without nodata outside the Land (`zero_is_nodata`), and the Environment Agency answers HTTP 500 outside its coverage.
- Clip requests to the coverage extent; a `missing` tile at the edge of the data is suspicious (Malta's north coast of Gozo was lost this way).
- Compressed archives (ZIP Deflate/Deflate64) cannot be read in parts; a TIFF inside may still be tiled, so after one extraction it reads fast. Python's `zipfile` cannot read Deflate64: use 7-Zip.
- Huge ZIPs: read the central directory with range requests first (the end of the file, then the ZIP64 record): the compression method of each member (8 = Deflate: Python's `zipfile` and GDAL `/vsizip/` read it; 9 = Deflate64: neither does, extract with 7-Zip) and the sizes inside. Extract a huge member once instead of reading it through `/vsizip/`: for Slovakia's 122 GB TIFF GDAL managed about 7 MB/s, `zipfile` inflates 400 MB/s (13 min), and the plain file reads in any order.
- Archives of many small tiles (a district's or a city's 1 km GeoTIFFs in one ZIP of a GB) need no download either when the server answers Range with 206 (Nextcloud does, though it sends no `Accept-Ranges`): the central directory once per TTL, then one Range per member (`ZipMemberTiles`: Saarland, about 2 MB a tile). Never through GDAL's `/vsizip//vsicurl/`, whose requests bypass `sources.net`; a share's token from its stable redirect, never pinned.
- An index that is an ArcGIS FeatureServer (`sources/indexes/arcgis.py` `query_features`) may list files that do not exist (LidarBC: LAZ as `.tif`, wrong years): confirm its entries with a listing of the files (S3 ListObjectsV2 per sheet) and take their ETags from there.
- Before downloading whole files, open one with rasterio through `/vsicurl/` and look at `block_shapes` and the `LAYOUT=COG` tag: a tiled file needs no download, only windows (`TnmBlocks`, `DegreeBlocks`). Old 3DEP files with the IFD at the end still read fine.
- Versions that cover parts of tiles: compose newest first, read an older file only while holes remain, and put a key of the set of files into the cached file's name, so a new survey over a block makes it read again and the older file can be deleted. "Newest file per tile" (Poland, Switzerland) is right only when a survey replaces whole tiles.
- Work in the CRS of the files when they are metric (`Source.crs`, or `Source.local_crs` for a CRS per zone such as NAD83 / UTM): blocks on the files' own pixels are copied onto the grid as they are; anything else is resampled and smooths cliff edges.
- Compare CRSs by their parameters, not by name: a file may name only the ellipsoid of the expected datum (`sources._same_crs`); check the first real file, not only the documentation.
- Fill the gaps from data with the same licence where there is any (the USA: the USGS 1/3″ DEM, not FABDEM, keeps a run public domain). A source may fill from several, in turn (`Source.more_fallbacks`).
- A WMS that answers 1.3.0 EPSG:4326 requests with a white image may read the axes as lon-lat: try 1.1.1 with
  `SRS=EPSG:4326` before giving up (GURS; `OrthoService.wms_version`).
- A frozen survey's tile index (a map layer of the provider) can live in the module as a compact table of runs
  (Slovenia's 21 263 tiles in 11 kB); a tile outside it is missing without a request.
- A small server can stall under four parallel connections from one IP while two run at full speed (ARSO): the host
  cap holds per data folder, so tests from two data folders at once exceed it.
- A service whose rasters are stored in Web Mercator has no own pixels in a metric CRS: ask it in the zone of the
  place (`ImageServerTiles(zones=...)` with `Source.local_crs`), nearest neighbour, and check that a box equals its
  halves. An ArcGIS mosaic's `product_type` may mix lidar with photogrammetric DEMs and bathymetry: read the
  catalogue's attributes (`query` with `returnGeometry=false`) before choosing a `where`.
- Copy a Copyright Text from each service's JSON: two services of one provider differ in punctuation.
- Check a server's TLS chain with Python, not curl: curl on Windows completes a missing intermediate through AIA,
  Python and the worker's container do not (LVermGeo SH: the intermediate goes into `sources/certs/`, trusted for that
  host only, with its fingerprint and expiry in the file and a test).
- Read a WCS's DescribeCoverage extent for noise digits (LGB: 466000.00001003): a hair past a tile edge makes that tile
  reach into the coverage and fail instead of being missing.
- A download link with the survey year in it goes stale when a tile is surveyed again: find what the server answers
  then (LVermGeo SH: HTTP 200 with HTML) and make it an error that reads the index again, never a cached tile.
- A model may fill the sea with a constant instead of leaving gaps (LVermGeo SH's North Sea: 1.30 m, one value over
  whole tiles): look at the sea pixels far from the shore (their distinct values, second differences), not at the
  shore's strip, and set `Source.sea_fill` when the constant is above `SEA_LEVEL_TOLERANCE`.
- Pick a regression centre where the steep pixels are (an anchor map, or a quick search with a small radius): the
  research's Rüdersdorf point lay 1 km from the quarry's walls, Tibrogargan's dome gave 9 lines. Where highlines
  are rigged: `tools/truth_study.py places` (docs/truth-check.md).
- Heights above the ellipsoid (ArcticDEM; the sea lies at 27-32 m there) go into the cache above a geoid
  (`FileBlocks(geoid=...)`, `sources/vertical.py`). Never let PROJ do it: pyproj's transformation to EGM2008 heights
  gives N = 0 without a word when its grid is missing. Check N against GeographicLib's GeoidEval at a few points, and
  the corrected heights against Copernicus GLO-30 (EGM2008 heights too) with `tools/check_source.py`.
- A shift search against GLO-30 on walls of 1000 m is noise (Tasermiut and Uummannaq disagree, each fits badly at its
  best shift): judge it where GLO-30 fits (median |d| of a few metres), or against lidar.
- Check the size of a new region's Geofabrik extract before it reaches the VPS (`osm.catalogue_extracts`): Nunavut's
  is 1.5 GB, mostly coastline, and is left out like Canada's (`OSM_EXTRACTS_SKIP` of `deploy/vps.sh`), as is British
  Columbia's (1.2 GB, its fjords' coastline).
- A file name computed from the position (ArcticDEM's subtiles) is checked against the provider's own listing (its
  STAC items) at a few places, and a place without a file must answer 404 (a missing block, not an error).
- A WMS may serve Web Mercator only (a MapCache: its WMTS matrix set named "EPSG:3857" need not be Google's tiling):
  ask it with each XYZ tile's Mercator box (`OrthoService.wms_crs`). It may also answer PNG to a JPEG request,
  transparent where it has no imagery: the cache converts such answers to JPEG over white.
- Check that the wheels' GDAL decodes a file's compression, on Windows and in the Docker image (IslandsDEM's ZSTD
  with predictor 2: yes, rasterio 1.5.2 / GDAL 3.12.2).
- Measure an orthophoto service's time per tile before relying on it: gis.natt.is takes about 1 s a tile, so the
  orthophoto of a 700 m circle with 727 spots (12 498 tiles) took 51 min.
- A provider's terms may except one service by name (the Norwegian Polar Institute: CC BY 4.0, but its orthophoto
  service in EPSG:25833 CC BY-NC 4.0): quote the exception and name the service used in the module.
- Names, descriptions and notes of sources are printed to the console: keep them in characters of cp1250 (a Windows console), e.g. "1/3 arc-second", not ″.
- When more than one product would be needed (a gap filler, a second region, a seamless model), present the options with a recommendation and let the user decide before writing it.
- For own hosting: COG tiles of 1 km in the source grid, LERC_ZSTD with `MAX_Z_ERROR=0.005` (5 mm) was the smallest and fastest (Slovak DSM 0.5 m: 5.5 MB per km², 0.2 s per tile); a JSON index with checksums; attribution and licence file next to the data. The tiles go to the project's data server (`https://mirror.findaline.lukawski.org`, docs/mirror-hosting/spec.md): a cutting tool writes them in the mirror's layout (`<dataset>/<product>/<res>m/<i//10>_<j//10>/<i>_<j>.tif` with `index.json`, `tools/sk_tiles.py`, `tools/mirror_tiles.py`), the source reads them through `GridTiles(mirror=)` with no setting, and `tools/mirror_publish.py` publishes them, which needs a row in its `PUBLISHABLE` with the user's approval: a licence or a statement that allows redistributing a changed copy, quoted with its URL and date (a dataset whose terms do not is not published; a local copy on the VPS would be an exception the user decides). A recut with other values is a new edition: a new folder name.

## 3. Quick tests before writing code
- **Tables of limits may be invisible to HTML-to-text readers** (WebFetch and similar): geo.admin.ch renders its fair-use table from the page's Nuxt data, so the text showed "specified in the table below" and no table. Read the raw page (`curl -sL <url> | tr '\n' ' ' | grep -o '.\{0,300\}requests per.\{0,1500\}'`) and the JSON payload in it, and check the binding language version (FSDI: German).
Scripts from the 2026-10-25 research lived in the session scratchpad; the commands are short enough to redo:
- **STAC**: `GET <api>/collections/<id>/items?bbox=W,S,E,N&limit=100` and the `HEAD` of one asset (size, checksum, server); the code asks it with pystac-client (`ItemSearch(..., method="GET").pages_as_dicts()`), which follows the `next` links.
- **WFS sheet index**: `GetCapabilities` (the layers), one `GetFeature` with a `BBOX` and the attributes needed (`PROPERTYNAME`), read with pyogrio as the code does (`pyogrio.raw.read(io.BytesIO(answer), layer=0, DOWNLOAD_SCHEMA="NO")`, so GDAL asks nothing itself): the attributes, the CRS and which axis comes first in the outline (GDAL gives easting first); note the status of an error answer (geoportal: an `ows:ExceptionReport` with HTTP 400; one with HTTP 200 is caught too). Not GDAL's WFS driver: it pages by 100 and sends requests of its own.
- **WCS**: `GetCapabilities`, `DescribeCoverage` (axis labels, extent, CRS), then a 500 × 500 m `GetCoverage` at native resolution: check content type, pixel size and origin, value precision (fraction of values on whole centimetres), nodata, and time per request; try 2 km and larger to find the size limit; request one box crossing the coverage edge to see the 404.
- **Archives**: read a ZIP's central directory with HTTP range requests (the last 64 kB, then the directory) to list members, compression methods and sizes, and fetch small members (licence, info, `.tfw`) without downloading the archive.
- **Index APIs** (USGS TNM Access: `/api/v1/products?datasets=<name>&bbox=W,S,E,N&max=…&offset=…`): list the products at a few known places (climbing areas), note how many files a tile has and their sizes; for coverage, sample a lattice of points over the country (a point counts where a gap filler exists, so sea and neighbours fall out) and compare with the program's status map.
- **Window reads**: open a remote file with `rasterio.open("/vsicurl/<url>")` under `GDAL_DISABLE_READDIR_ON_OPEN=EMPTY_DIR`: CRS, transform (pixel edges on whole units?), block shapes, compression, nodata, and the time to read a 1 km window.
- **Orthophoto**: one `GetMap` in EPSG:4326 (WMS 1.3.0 axis order lat, lon) and, for WMTS, one tile in EPSG:3857; look at the image (watermarks, blank tiles).
- Then the data checks of docs/regression-tests.md, all of them one command once the source is declared: `uv run tools/check_source.py <id> --lat .. --lon .. --data-dir <scratch>` (shift against FABDEM / Copernicus, valid pixels at 1 and 5 m, cached tiles against the source files, the grid alignment, whole-metre heights, tiles without data).
- **Alignment of a service's grid**: ask a GetMap or GetCoverage at half the resolution and see where the 2 × 2
  blocks of equal values start (whole or half metres): IGN's overseas RGE ALTI layers differ from each other
  (batch 5). **Coverage**: a share of valid pixels over Natural Earth outlines counts lagoons and coarse coasts
  as land: look at a picture before calling a source partial.

## 4. After adding a source
- The source's `listing` (its row of docs/data.md's "Data sources") and its credits (their rows of that page's credits table): then `uv run tools/source_docs.py`, its `offline` boxes (the country without a lookup; with `neighbours`, also `border_boxes` where those stop short of a border: `uv run tools/border_study.py boxes` lists every declared direction, 97 % or more is the test) and its `sample` point (with data in every layer), and `tools/check_source.py` on its sample and a characteristic place, the numbers in docs/regression-tests.md.
- `findaline.py sources check <id>` (and `--deep`): the probe asks its index and files at the sample point; run it for all sources now and then, services change their addresses.
- A regression test in a characteristic place (cliffs, coast, border), with the coverage and `empty_tiles` values stored; a pytest against a fake server for new download code (see `tests/test_sources.py`). The entry's data goes into the real cache before the merge and its baseline is stored from a run there (docs/regression-tests.md, "Which cache, and what to report"): an entry whose data lives only in a scratch cache cannot run once its provider is away.
- Attribution in the map (`OrthoService.attribution`, the source's `note`) and, by `tools/source_docs.py`, in docs/data.md's credits table; the licence in the roadmap's licence list.
- Update policy (cache.py `TTL_DAYS`): versioned releases never, "live" services after their interval, sheet indexes after 180 days (the USA's 1 m DEM and OPR after 28; their answers are also asked again at the start of an area download row and before a country cube's first tile, OPR's only where cached: `sources/renewal.py`).
- `cache status` and `cache update <folder>` on a scratch data folder with the index rows aged by hand (`checked_at` in `cache/<top>/index.sqlite`, with a time zone, e.g. `2024-01-01T00:00:00+00:00`).
- New download code that uses GDAL's network access: read one window inside the Docker image too (HTTPS certificates of the slim image), and a job through the web app's queue.
- The whole regression set: the other countries' checksums must not change.

### A source with two products of the same grade
When a provider has a second product of the same resolution that fills the first one's holes (the USA: the 1 m DEM,
then the lidar surveys' own DEMs, OPR, where it is empty or partly empty), it is a **member** of the source's terrain
(`sources/layers/stack.py` `Stack(first, second)`), not a fallback: its pixels are the source's own land (no "coarser
terrain" warning, no seam: nothing is marked where the two meet, the user's D5), a download row fetches it over the
first one's holes, and a run names it in its data and its terrain line only where it wrote. A coarser product (the
USA's 1/3″ DEM) stays a fallback. A stack's lower member is listed only after the first member's download, per square
the first one leaves wanted (never its whole index under a grid); what it needs beyond a layer's surface is said in
stack.py's docstring; each place that reaches inside a layer (the folders of a row, the probe, `cache update`, the
renewal, the tools) walks `members_of(layer)`. Its blocks' counts of valid pixels live in a table of their own beside
`files` (older code inserts `files` rows by position).

## 5. Pitfalls met, in detail
The rules in `.claude/rules/sources.md` point here for their measurements and examples.

- **Telling surveys apart** (moved from the sources rule, 2026-11-28): two services resample differently, so compare
  their difference with the difference of the candidate source files; a residual around 0 shows which survey each
  serves (used for KRON86 vs EVRF2007).

- **British Columbia's DSM and the obstacle rule** (moved from the providers rule, 2026-11-27): on BC's DSM (equal to
  its DTM on bare ground) `obstacles.RULE` misses about half of the lines over a tree at R64 (pines within its 2 px
  envelope of the walls).
- **WCS services differ** (axes, multipart parts, formats, size limits, answers beyond the extent): `WcsTiles` clips a
  request to the DescribeCoverage extent (Malta's 404); a `missing` tile at the edge of a country's data deserves
  suspicion.
- **WCS services differ** (moved from the rule of the same name, 2026-11-27): axis labels (`x/y` vs `E/N`), multipart
  responses (the coverage part may be `image/*` or `application/*`), formats (some GeoTIFFs are whole metres; ASCII
  grids keep centimetres), server limits (about 2000 × 2000 px), interpolation support. Malta's WCS answers 404 to a
  request that reaches beyond the coverage, which once made the whole north coast of Gozo "missing": `WcsTiles` clips
  such a request to the DescribeCoverage extent.
- **Spain's zeros** (2026-11-26/27): IGN's WCS answers 0.000 without nodata for the sea and beyond its data (the
  blocks around Ceuta and Melilla, the borders at Elvas and Banyuls); a search there found false cliffs at the
  blocks' edges (four false top spots in 5 km west of Ceuta). `spain` takes exact zeros as no data in MDT05 and
  MDS05 (`zero_is_nodata`; real land at exactly 0.000 m becomes a gap: 38 px in Melilla), `spain_canarias` keeps
  them (its sea is 0 in the data). The two sources read one MDS05 coverage with different zero rules, so `spain`
  has folders of its own (`spain.SPAIN_MDT_FOLDER`, `SPAIN_MDS_FOLDER`): a cached tile means one thing, and an
  older checkout on the same cache keeps its tiles. MDS05 holds only zeros over the land MDT05 covers around Ceuta
  and Melilla: `spain`'s fallback fills its surface only on terrain gaps
  (`Source.fallback_surface_with_terrain`), so lines there read "surface not measured"; a line that crosses sea
  the terrain model has no data for is measured on those sea pixels alone (the roadmap's "A surface model that
  covers less than the terrain"). `tools/check_source.py spain` at Monte Hacho fails the surface's `shift` and
  `valid` checks (0 % valid): the true state.

- **Services beyond their extent** (the rule's "WCS services differ"): the Environment Agency answers HTTP 500 (not
  404) for a tile wholly outside its coverage; Mecklenburg-Vorpommern's MapServer answers 400 for one wholly outside
  and stores the sea and the extent outside the Land as 0 in both layers; Hesse's rasdaman answers 404 beyond its
  extent and stores 0 outside the Land in its DOM (-9999 in its DGM); Saxony-Anhalt's ArcGIS WCS writes its multipart
  headers with bare LF, refuses more than about 2000 px (400) and answers 0 without nodata outside the Land; South
  Tyrol's GeoServer refuses SCALESIZE, clips partial requests, takes `GEOTIFF:COMPRESSION=DEFLATE`, and blends the
  pixels next to its nodata edge with 0 (`edge_px=3`).
- **GDAL's warper on Windows, measured** (the rule of the same name): a strip its source covers in part (a mosaic of
  two degree tiles: the water mask, FABDEM) is split into 40-55 chunks, many without a source pixel, so the country
  layer's workers died at about 1.4 of 1000 such stitches (32 times in 81 550 tiles of rounds 4 and 5, never at a
  stitch of one tile; a stress of 12 processes 41 times in 15 minutes, 0 with `mosaic.WARP_KWARGS`, 2026-11-08).
  `faulthandler`'s output was checked with a double free of ucrtbase's and in the warper's stress.
- **A grid smaller than its outline, what it cost**: 04e91b0 (2026-11-08) dropped the grid's box from the choice of
  data tiles: until 2026-11-11 every interior tile of Slovakia listed the 12 715 files of each layer of the whole
  country and the mosaic opened each (about 33 s a tile, 31 of the lead profile's 32 stitching hours), the counts
  unchanged (files outside the window are skipped).
- **Esri elevation tiles (LERC1)** (batch 5): a tile's 257 × 257 samples sit on the corners of its 256 × 256 cells,
  so the last row and column are the next tiles' first (equal within the service's `lercError`): a sample is a pixel
  centre, the tile's grid starts half a cell west and north of its corner, and the shared row and column are dropped
  (`readers.lerc.tile_transform`). No data comes from the blob's own validity mask, not from 0.0: valid 0 m samples
  exist (Northern Ireland's intertidal zone, 11 in one Rio tile), and GDAL's MRF driver applies the mask whatever
  NDV is given. Rio's tiles hold artefacts down to -348 m at sea (`floor`). Bilinear takes the outer half sample of a
  seam from one tile (at most the slope times half a cell).
- **Average or bilinear by ground metres** (batch 5): the mosaic averages data finer than `FINER` (0.75) of the
  grid's pixel. Web Mercator's metres are 1/cos(latitude) of the ground's: NI's level-17 pixel of 1.19 m is 0.68 m
  on the ground at 55° N, so it counted as coarser than a 1 m grid until `mosaic.src_pixel_m` (3c80a85; bilinear
  minus average at Fair Head: median 0.016 m, p99 0.46 m, max 1.15 m on crag edges). Degrees still count as 111 320
  m both ways (docs/roadmap.md, "To check").
- **An error page with HTTP 206** (batch 5, Estonia): asked with a Range, the geoportal answered an error as an HTML
  page with HTTP 206 and a Content-Range of the page's own length; without a Range, HTTP 200. Only the first bytes
  tell (the TIFF magic: `ranges.NotTiff`, `Download(tiff_only=True)`). A 206 naming another range than the one
  asked is closed unread (a wider one could claim megabytes: `ranges.get_range`).
- **Warping a file with average** (batch 5, Cyprus): GDAL's warper leaves out only the file's nodata, so another
  invalid value (a -9999 in a file whose nodata is -3.4e38) is averaged in; `windows._warp_window` cleans the
  file's window first, then reprojects the array.
- **Signed download URLs** (batch 5, OpenDataNI): stable links redirect to signed Cloudflare R2 URLs (7 days) that
  answer GET with Range but not HEAD (403); resolve the link for every read, never store or print the signed one
  (`cache.clean_url` and `clean_error` mask X-Amz-* and Signature=).
- **A 403 that means "missing"** (batch 6, Tokyo): an S3 bucket that denies listing answers 403, never 404, for a key
  it does not have, so a refusal and a sheet that does not exist look the same. A static sheet table made by a tool
  from the provider's own index (`tools/tokyo_sheets.py`; Hong Kong's from its FeatureServer,
  `tools/hong_kong_sheets.py`) decides what exists: a sheet outside it is never asked, one in it that fails is that
  tile's error (`SheetFile(listed=True)`), never recorded as missing. Such a table is refreshed by hand.
- **Package ZIPs by Range** (batch 6, Ontario): a province's packages of about 3 GB each are read one 1 km member at a
  time: the central directory (about 65 kB) in one Range from the end, then one Range per member. Look at every
  member format and compression method before building: Ontario's hold three formats (GeoTIFF Area, GeoTIFF
  PixelIsPoint, ERDAS .img) and two projects' terrain members are Deflate64, which zlib cannot read.
- **A datum that is not mean sea level** (batch 6, Hong Kong): CEDD's heights are above the Hong Kong Principal Datum,
  about 1.30 m below mean sea level, while the app fills the sea at 0 m: find the vertical datum before the first
  search; the data's water fringe (+1.1 to +1.3 m there) shows it. A constant difference is the layer's
  `height_offset` (added where its tiles are read onto the grid; the cache keeps the provider's heights).
- **Seabed in island and coastal data** (batch 6): lidar grids may hold the seabed near coasts (Tokyo's Izu islands;
  IGN's overseas RGE ALTI down to -38 m at Mayotte), and the sea's 0 m fill beside it makes false walls. Look at the
  lowest values along a coast first; a floor (`Layer.nodata_below`) only where no real land lies below it (Tokyo's
  eastern wards go down to -4.42 m, Kowloon to about -6 m); where only part of a layer may take one, a floor per
  cached file (`Layer.floor_of`: Tokyo's island sheets).
- **A URL captured from a program's output** (batch 6): copied from a Windows program's output it keeps a trailing
  CR, so the file it names seems missing: a "missing listed file" was once concluded from it and a mistaken sweep of
  2 857 HEAD requests followed. Ask again with a clean URL before concluding anything. A sweep of HEAD requests is still a bulk
  request under a provider's terms: pace it like downloads, and only when a sample cannot answer the question.

## 6. Adding a country: the catalogue entry
For whoever adds a source to the code: what a catalogue entry holds. How to research a country's data and choose between files, WCS and a hosted copy is in sections [1](#1-what-to-find-out) and [2](#2-ways-to-get-the-data-best-first) above.

Countries publish their terrain models in many ways: files, WCS and other services, archives. To add a source, add a module to [sources/catalogue/](../sources/catalogue) with its `Source` objects in a list `SOURCES`, modelled on [austria.py](../sources/catalogue/austria.py), and the module to `FAMILIES` in `sources/catalogue/__init__.py` (the order `--source auto` tries them in).

### An entry

Austria's entry, from [sources/catalogue/austria.py](../sources/catalogue/austria.py), as it is. Its credit, `BEV_CREDIT`:

```python
BEV_CREDIT = Credit("ALS DTM / DSM Höhenraster 1 m (BEV, Austria)",
                    "Datenquelle: BEV - Bundesamt für Eich- und Vermessungswesen, CC BY 4.0", *CC_BY)
```

Its layers, its orthophoto and the entry itself, from `BEV_DTM` to the end of `SOURCES`:

```python
BEV_DTM = FileBlocks("ALS DTM 1 m (terrain)", f"austria/als-dtm/{BEV_EDITION}", "EPSG:3035", 1.0, 1000,
                     bev_files("DTM"), origin=(0.5, 0.5), bytes_per_tile=2.5e6, serial=True)
BEV_DSM = FileBlocks("ALS DSM 1 m (trees, buildings)", f"austria/als-dsm/{BEV_EDITION}", "EPSG:3035", 1.0, 1000,
                     bev_files("DSM"), origin=(0.5, 0.5), bytes_per_tile=2.5e6, serial=True)
# basemap.at's orthophoto (Länder flights of different years) in the map's own tiling, up to zoom 19;
# CC BY 4.0, credited "Datenquelle: basemap.at", where its terms ask for "basemap.at" as a link to
# https://basemap.at (attribution_url); no request limits published
BASEMAP_ORTHO = OrthoService("basemap.at Orthofoto", None, "", "austria/ortho/live", "Datenquelle: basemap.at",
                             base_url="https://mapsneu.wien.gv.at/basemap/bmaporthofoto30cm/normal/google3857"
                                      "/{z}/{y}/{x}.jpeg", base_max_zoom=19, attribution_url="https://basemap.at")


SOURCES: List[Source] = [
    Source(
        id="austria", name="BEV (ALS DTM / DSM)",
        description=f"BEV (Austria): ALS terrain and surface models 1 m, national edition of "
                    f"{BEV_EDITION[6:]}.{BEV_EDITION[4:6]}.{BEV_EDITION[:4]}, ETRS89 / LAEA, EVRF2000 heights",
        # The 50 km COGs read in blocks on their own pixels (centres on whole metres), so the working
        # grid is EPSG:3035 too: its scale error over Austria stays below 0.1 % (UTM 32/33: up to 0.4 %)
        nmt=BEV_DTM, nmpt=BEV_DSM, countries=("at",), crs="EPSG:3035", grid_origin=(0.5, 0.5),
        ortho=BASEMAP_ORTHO, credits=(BEV_CREDIT,),
        neighbours=("swisstopo", "south_tyrol", "slovakia", "czechia", "bavaria", "slovenia"),
        listing=ReadmeRow("Austria", f"BEV ALS DTM, 1 m (edition {BEV_EDITION[:4]})",
                          f"BEV ALS DSM, 1 m (edition {BEV_EDITION[:4]})", "basemap.at Orthofoto"),
        offline=(("at", (46.37, 49.02, 9.53, 17.17)),), sample=(47.2740, 11.3120),
        note="Data: BEV, CC BY 4.0. The national model is a mosaic of the Länder's surveys of different "
             "years; the edition's date is not the survey date.",
        coverage=Coverage(provider="BEV", added="2026-11-01", survey="mosaic")),
]
```

### The source's fields

| Field | What it means |
| --- | --- |
| `crs` | The working coordinate system of the search (metric); without it, the UTM zone of the search's centre. A layer names its own CRS among its arguments (`"EPSG:3035"` above). |
| `grid_origin` | Where the data's pixel edges lie in the working CRS: `(0.5, 0.5)` when the pixel centres are on whole metres (pixel alignment in [section 1](#1-what-to-find-out)) |
| `countries` | The ISO codes for which `--source auto` picks it |
| `regions` | ISO 3166-2, lower case (`gb-wls`, `de-ni`, `it-bz`): narrows a source to regions of its country, and it then wins there over the country's other sources |
| `default_resolution` | Overrides the default working resolution, which follows the terrain layer's `native_res` (at least 1 m) |
| `credits` | The licence and the notice the data must be shown with (`Credit`: dataset, notice, licence, its URL, and any further text the licence asks for). Every run records it, shows it in its map and writes it to `ATTRIBUTION.txt`. A source whose layers have different licences gives each layer its own `credit` (as `europe`). |
| `neighbours` | Sources of the neighbouring countries or regions that fill, in turn, the gaps on land at the border before the fallback |
| `ortho` | An `OrthoService`: a WMS requested in WGS84. When it covers only part of the country and answers with white elsewhere, `base_url` (a `{z}/{x}/{y}` Web Mercator tile URL, up to `base_max_zoom`) fills those parts, as for geoportal.gov.pl. Without a WMS (`url=None`) it uses the `base_url` tiles alone, as for SWISSIMAGE and basemap.at above. `detail` limits the groups with detailed tiles where the service's terms ask for restraint. |
| `listing` | The cells of its row in the [Data sources](data.md#data-sources) table: where, terrain, surface, orthophoto |
| `offline` | The boxes of its countries, for `--source auto` without a network |
| `sample` | A point with data in every layer, for the checks of [section 4](#4-after-adding-a-source) |
| `instead_without_data` | The source `--source auto` takes instead where the terrain layer has no data near the centre (`has_data_near`: within 2 km) |
| `data_in_extent` | With `instead_without_data`: `--source auto` keeps the source only where a file's box of its terrain reaches into the search's own circle or area (`plan_search`'s `area.shape_wgs84()`: the shape itself, not its bounding box; an overlap with an area, touching does not count: `versions.SearchShape`) instead of within 2 km of the centre; a failing day's cached blocks are counted by the same rule. Only `alaska` has it (the user, 2026-12-02) |
| `stop_when_not_known` | With `instead_without_data`: the code of the text (`locales/en.json` `error.<code>`) with which `--source auto` stops where the terrain layer cannot say whether it has data near the centre (an index that did not answer); a part the layer could not read that day keeps the source where its terrain has blocks cached within 2 km (with `data_in_extent`: in the search's circle or area), else takes `instead_without_data` with a warning. Without it the source is kept (`alaska` has one, `usa` none) |
| `note` | A licence or quality note printed at the start |
| `coverage` | How the coverage map shows it; without it, the source is not on the map |

A WCS layer (`WcsTiles`) takes two more:

| Field | What it means |
| --- | --- |
| `axes` | The axis labels the service expects in `SUBSET` (see its DescribeCoverage) |
| `fetch_res` | The resolution of the cached tiles, usually the native one. Leaving it out lets the server downsample to the working resolution: see the rules of thumb in [section 2](#2-ways-to-get-the-data-best-first). |

### The layers

The class of a layer follows the way the data is published: the table of [section 2](#2-ways-to-get-the-data-best-first), column "In the code", names each class with a source that uses it.

Each of these layers is made of two parts ([sources/composed.py](../sources/composed.py)):

| Part | What it does |
| --- | --- |
| An index | Finds the tiles of an area: a fixed tiling in [sources/indexes/tilings.py](../sources/indexes/tilings.py), or a `CachedIndex` of a service's listing with a policy for its versions (the newest survey per sheet, or blocks composed newest first). The listings in [sources/indexes/listings.py](../sources/indexes/listings.py) read a STAC API with pystac-client, a WFS sheet index's GML with pyogrio and The National Map's own API with requests. |
| A reader | Fetches one tile ([sources/readers/](../sources/readers)): a whole file, a WCS GetCoverage, windows of remote files, zipped sheets |

A service whose index and files work like an existing one needs only its catalogue entry. One that differs in one respect (another index API, another file format) needs one new part, tested against recorded answers of the service on the local server of the tests (`tests/test_parts.py`).

### After the entry

A source's row in the [Data sources](data.md#data-sources) table and its `--source` id in [the options](command-line.md) come from the `Source` itself: `uv run tools/source_docs.py` writes them into docs/data.md and docs/command-line.md, and the test `test_docs_list_every_source` fails when they do not match the catalogue. The checks that follow are in [section 4](#4-after-adding-a-source).
