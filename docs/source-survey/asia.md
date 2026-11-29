# Elevation sources: Asia (survey of 2026-10-31)

Notes of the survey in [../source-survey.md](../source-survey.md), one section per group of countries as researched; the rows are in [sources.json](sources.json).

## East Asia (g14-asia-east): elevation sources, researched 2026-10-31

Japan is the only country of the group with fine, open, automatically reachable elevation data: GSI's DEM1A (1 m from airborne lidar, about half of the land, growing) as XYZ tiles and, through a third-party mirror, as GeoTIFF per mesh; two prefectures publish 0.5 m lidar grids (Shizuoka, Tokyo) under CC BY. Everywhere else fine elevation data is restricted by security rules: South Korea (survey results may not leave the country; the open DEM is 90 m), Taiwan (1 m and 5 m are "general official secrets"; 20 m open), China (classified). Hong Kong has open-licensed territory-wide lidar (2010, 2020), but behind an order portal.

Scripts: `scripts/g14-asia-east/gsi_tiles.py` (decode GSI PNG/text tiles), `tile_vs_fgd.py` (tile against the FGD GeoTIFF), `rinfo.py` (raster info, local or `/vsicurl/`), `sheet.py` (Japanese national basic map 1/500 sheet code of a point), `ckan.py` (CKAN search). Samples in `dl/g14-asia-east/`.

---

### Japan, national (GSI) - high
Second pass, 2026-11-24: see below (the prefectures and the Forestry Agency now have rows).
- **Data**: 基盤地図情報 数値標高モデル. DEM1A: 1 m mesh (0.04" x 0.04", ~1.2 x 1.0 m) from airborne lidar, released since 2023-11-30; coverage 4% -> 46% of 3rd-order meshes (2025-03-31) -> 61% (2025-10-31; "実整備面積は国土の５割弱"), extended again 2026-07-31 (parts of Aomori, Yamagata, Yamanashi, Nagano were planned). DEM5A (5 m lidar), DEM5B/5C (5 m photogrammetry), DEM10B (10 m from contours) cover the rest. Accuracy DEM1A 0.3 m where a ground point falls in the cell, else 2.0 m. **No national DSM.**
- **Access**:
  - *Elevation tiles* (no key): `https://cyberjapandata.gsi.go.jp/xyz/dem1a_png/{z}/{x}/{y}.png` (z <= 17), `dem5a_png`, `dem5b_png`, `dem5c_png` (z <= 15), `dem_png` (DEM10B, z <= 14); text tiles `dem5a/…txt` stopped updating in 2024-10. PNG encoding: x = R·2^16 + G·2^8 + B; x < 2^23: h = 0.01·x; x = 2^23: no data; else h = 0.01·(x − 2^24). Values at the top zoom are "最も近い４つの標高点の値を線形的に平滑化": bilinear at each Web Mercator pixel centre; lower zooms average 4 pixels. Served from S3 (AmazonS3), ~1.2-1.6 s per tile here.
  - *GeoTIFF mirror* (third party, UN Smart Maps Group, `optgeo/japan-geotiff-dem`): `https://data.source.coop/smartmaps/japan-geotiff-dem/{1,5,10}/FG-GML-<mesh>-DEM1A-<YYYYMMDD>.tif`, one file per 3rd-order mesh (30" x 45", ~1 km), float32, EPSG:6668, ZSTD, 512 px tiles; manifests `latest_file_list.csv.gz` / `obsolete_file_list.csv.gz` (url,size,md5). 1 m: 291 779 files, 330 GB, ~1.1 MB each. Holds Survey Act approval R8JHf51.
  - *Originals*: 基盤地図情報ダウンロードサービス, JPGIS GML zips per mesh; "ダウンロードページでユーザ登録とログインが必要" (not automatable).
- **Versions**: GSI publishes an updated mesh as a new file with a date in the name; the mirror's manifests say which is current. The date seems to be the release date (2025/2026 for all files), not the survey year. Tiles are replaced in place.
- **Licence**: GSI's DEM is a basic survey result under the Survey Act, not a content licence. GSI's Q&A: tiles loaded in real time by a website or app: "出典の明示のみで申請不要でご利用いただけます" (Q1-12); copies made public need an Art. 29 (copy) / 30 (use) approval, and for 基盤地図情報 "営利・非営利に関わらず…無償で承認されます" (Q5-4); processing takes 7-14 days. A public site that caches tiles and shows derived lines is not named explicitly. Attribution 「国土地理院」/「地理院タイル」 with a link to the tile list; edited material marked as edited.
- **Orthophoto**: `https://cyberjapandata.gsi.go.jp/xyz/seamlessphoto/{z}/{x}/{y}.jpg`, EPSG:3857, up to z18 (z19 404), no watermark; photos are not basic survey results (Q1-20), GSI content terms.
- **Quick tests** (2026-10-31): Jogasaki dem1a z17: 0.98 m/px on the ground, 5.5% no data (sea), cm values, max slope 78.6°; Ogawayama dem1a z17: no gaps, 2191-2379 m, max slope 80.6°; dem1a z18 404; dem5b 404 at Jogasaki (5A there). Mirror: `/vsicurl/` DEM1A at Jogasaki 1.27 MB, 1125 x 750, 1.111e-5° pixels, edges on 139.125 E / 34.9 N, nodata -9999, cm values; tile vs file at Ogawayama: the tile equals bilinear of the file at tile pixel centres (median |d| 3 mm inside the mesh; the tile's right part lies in the next mesh).
- **Fit** (options, not decided):
  1. New driver "XYZ elevation tiles" (dem1a_png z17 with dem5a_png z15 where 1A has no data): simplest, official, no login, attribution only. Heights are already resampled once (bilinear onto Web Mercator), then again onto our UTM grid: cliff edges smooth a little.
  2. New IndexedTiles subclass over the mirror's manifest (newest file per mesh): native values; geographic CRS (0.04" pixels), so still resampled onto the working grid; depends on a volunteer mirror.
  3. Own hosting from the GML originals: login, Art. 29 approval needed to publish.
  Vertical datum JGD2011 (T.P.); gaps of DEM1A filled by DEM5A/5B, then FABDEM.
- **Open questions**: does the cached, derived use on the public site need an Art. 30 approval (ask GSI, free)? DEM1A coverage map as data (the mirror's manifest is one); survey year per mesh (file dates are release dates).
- **Other sources seen, no row**: Hyogo (2021 lidar 0.5 m on G-Spatial, AIST serves 1 m DSM/DEM tiles), Osaka, Tottori and the Forestry Agency's prefecture DEMs on G-Spatial (CS立体図, DEM, DCHM); worth a look only where GSI has no DEM1A.
- **Links**: https://maps.gsi.go.jp/development/ichiran.html, https://maps.gsi.go.jp/development/hyokochi.html, https://www.gsi.go.jp/gazochosa/gazochosa61009.html, https://www.gsi.go.jp/kiban/, https://www.gsi.go.jp/LAW/2930-qa.html, https://source.coop/smartmaps/japan-geotiff-dem, https://github.com/optgeo/japan-geotiff-dem, https://web.pref.hyogo.lg.jp/kk26/3dgeo.html

### Japan, Shizuoka (VIRTUAL SHIZUOKA) - high
- **Data**: airborne lidar (>= 16 pts/m² ground), bathymetric lidar and MMS over ~7 200 of 7 777 km², FY2019-2025 by area (2019: SE Fuji and east Izu incl. Jogasaki; 2020: west Izu; 2021: Fuji and east/mid-west; later: north and south). Products per FY folder: `LP/Grid` (0.5 m ground DEM), `Ground`, `Original` (LAS), `Contour`, `Ortho`, `MicroRelief`. No DSM raster.
- **Access**: public S3 bucket `virtual-shizuoka` (ap-northeast-1), anonymous ListObjectsV2: `https://virtual-shizuoka.s3.ap-northeast-1.amazonaws.com/2019/LP/Grid/08/OF/04/08OF0485.zip`. Path = zone / 1/50000 sheet letters / 1/5000 digits / sheet code. The sheet code of a point is computable (`scripts/g14-asia-east/sheet.py`; X from -160 km by 40 km columns A-H, Y from +300 km by 30 km rows A-T, then 10 x 10 of 4 x 3 km, then 10 x 10 of 400 x 300 m).
- **Format**: ZIP (~2 MB) with an XYZ text file of 800 x 600 points at 0.5 m, mm values, EPSG:6676.
- **Versions**: FY folders; a sheet may exist in more than one (not checked); the Jogasaki sheet only in 2019.
- **Licence**: "distributed a dual license: CC-BY 4.0 and ODbL" (README of `aigidjp/opendata_virtualshizuoka`); the prefecture: open data, commercial use allowed.
- **Orthophoto**: per-sheet ortho zips (~7.5 MB) in the bucket, or GSI seamlessphoto.
- **Quick tests**: Jogasaki 08OF0485 (2019): 480 000 points, x 58000.25-58399.75, y -122699.75..-122400.25 (edges on whole metres), -0.51..36.67 m, no gaps (sea filled near 0), max slope 84.8° (GSI tile at the same place: 78.6° at 1 m).
- **Fit**: new driver (computed sheet grid + ZIPped XYZ text converted to GeoTIFF in the cache; close to SheetTiles) or own hosting (CC BY allows it). Works in EPSG:6676 directly: no resampling.
- **Open questions**: overlapping FYs; vertical datum (presumably T.P.); attribution wording the prefecture wants.
- **Links**: https://registry.opendata.aws/virtual_shizuoka/, https://github.com/aigidjp/opendata_virtualshizuoka, https://www.pref.shizuoka.jp/machizukuri/1049255/1052183.html

### Japan, Tokyo (Tokyo Digital Twin point clouds) - medium
- **Data**: airborne lidar (>= 16 pts/m²; island coasts with bathymetric lidar), Tama and islands published 2023-09, 23 wards 2024-10. Grids 0.5 m (spec) and 0.25 m ("参考データ"); DSM only as LAS ("平均サイズが約200MB…最も大きなファイルは約1GB").
- **Access**: static files `https://gic-tokyo.s3.ap-northeast-1.amazonaws.com/2023/dig/grd50/<sheet>.zip`; bucket listing denied; index as vector tiles `…/Vectortile/{tama,toushobu}/grd50/{z}/{x}/{y}.pbf` (`2024/…/23ku/` for the wards) with `MESH_NO` and `URL` per sheet, or the 索引図 zip on the CKAN datasets `tokyopc-tama-2023`, `tokyopc-shima-2023`, `tokyopc-23ku-2024`.
- **Format**: ZIP with one uncompressed float32 GeoTIFF 800 x 600 (1.9 MB), EPSG:6677, edges on whole metres, nodata 1.7e38.
- **Licence**: CC BY (CKAN).
- **Quick tests**: index tile z14 at Okutama listed 72 sheets; 09KC6361: 332-523 m, 100% valid; the computed sheet code matched.
- **Fit**: SheetTiles-like driver with the vector-tile or zip index (or computed codes; same sheet grid as Shizuoka, zone IX), or own hosting.
- **Highline**: Okutama gorges, Izu Islands sea cliffs (Hachijō, Ōshima, Kōzu).
- **Links**: https://www.geospatial.jp/ckan/dataset/tokyopc-tama-2023, https://www.geospatial.jp/ckan/dataset/tokyopc-shima-2023, https://www.metro.tokyo.lg.jp/information/press/2024/10/2024103126

### South Korea (NGII) - none
- **Data**: the open "공개DEM" is the 2015 90 m DEM (RMSE 6.2 m); data.go.kr 15059920 (2024-09, "이용허락범위 제한 없음", free, IMG) does not state its resolution; download on map.ngii.go.kr after login with a large-file transfer program. Finer DEMs (5 m) are not open to foreigners; export of survey results needs the inter-ministerial export council (Google's 1:5,000 base map approved 2026-02-27 under strict conditions, "contour lines excluded"). Spatial data security rules (국가공간정보 보안관리규정) classify data as 비공개/공개제한/공개.
- **Tests**: map.ngii.go.kr 400 to a plain request; vworld tiles need an API key. No automatic path.
- **Highline**: Bukhansan (Insubong), Seoraksan (Ulsanbawi), Jeju: high, but nothing beyond FABDEM.
- **Open questions**: the exact rule (article) on DEM grid spacing and export; whether a 5 m DEM is available to registered foreigners.
- **Links**: https://www.data.go.kr/data/15059920/fileData.do, https://www.newsis.com/view/NISX20150103_0013391823, https://www.khan.co.kr/article/202602271403001

### Taiwan (MOI) - low
- **Data**: 20 m DTM (2024 edition; 2025 edition with partial updates) and 20 m DSM, Open Government Data License v1. 1 m / 5 m lidar DEMs exist but "解析度5M與1M以下圖資因屬一般公務機密，僅開放政府機關透過申請進行介接" (dtm.moi.gov.tw).
- **Access**: data.gov.tw 169807 gives a CSV of 20 ZIP links on TGOS (whole Taiwan, per county). TGOS answered **403** to HEAD, ranged GET and its home page (Google front end): geo-blocking or a bot filter; not retried.
- **Orthophoto**: NLSC WMTS `https://wmts.nlsc.gov.tw/wmts/PHOTO2/default/GoogleMapsCompatible/{z}/{y}/{x}`, z18-20 OK at Long Dong, with an "NLSC 2024" watermark in the tile.
- **Fit**: none now; own hosting of the 20 m model would beat FABDEM a little (20 m vs 30 m) if TGOS can be reached.
- **Highline**: Long Dong sea cliffs, Taroko Gorge.
- **Links**: https://data.gov.tw/dataset/169807, https://data.gov.tw/dataset/169808, https://dtm.moi.gov.tw/Home/About

### Hong Kong (CEDD / LandsD) - medium
Second pass, 2026-11-24: see below (the 2020 DTM comes as direct downloads; built as `hong_kong`).
- **Data**: territory-wide airborne LiDAR 2010-11 (fixed wing) and 2019-12..2020-02 (helicopter): LAS 1.4, DTM and DSM (0.5 m in 2010; 2020 grid size not confirmed), HK1980 Grid (EPSG:2326) and HK Principal Datum. LandsD's open 5 m DTM: one ASCII grid, "±5m", includes "elevated roads and bridges", whole metres.
- **Access**: CEDD Spatial Data Portal `https://sdportal.cedd.gov.hk/` orders tiles (from its JS: `POST /webapi/submit {LutProductTileId, OrgType}`, then `/webapi/download/download-<id>.zip`; products DTM, DSM, LAS in GeoTIFF/ASCII). Not tried (an order). 5 m: `https://www.landsd.gov.hk/landsd_psi_data/SMO/data/Whole_HK_DTM_5m.zip` (28.7 MB).
- **Licence**: GEO open data T&C: use "for both commercial and non-commercial purposes on a free-of-charge basis", may "distribute, reproduce … the Data", naming the Government and the GEO Data Portal; the portal's own order terms not read (2012 order forms required consent before distribution).
- **Orthophoto**: LandsD `https://mapapi.geodata.gov.hk/gs/api/v1.0.0/xyz/imagery/WGS84/{z}/{x}/{y}.png`, z17-20 OK, clear, no watermark.
- **Quick tests**: 5 m DTM: 12751 x 9601, cellsize 5, xllcorner 799997.5 (centres on whole 5 m: `grid_origin` 0.5), sea 0, -19..948 m, 100% whole metres. 2020 metadata XML read.
- **Fit**: own hosting (GridTiles) of DTM/DSM ordered once from the portal, if its terms match the open data T&C; effort L.
- **Highline**: Lion Rock, Kowloon Peak, Shek O, Tung Lung Chau sea cliffs, Lantau.
- **Open questions**: portal terms; 2020 grid resolution; tile size and how many tiles; whether orders are anonymous.
- **Links**: https://portal.csdi.gov.hk/csdi-webpage/dataset/cedd_rcd_1629267205233_87895, https://www.ginfo.cedd.gov.hk/GEOOpenData/eng/LIDAR.aspx, https://www.ginfo.cedd.gov.hk/GEOOpenData/eng/TnC.aspx, https://data.gov.hk/en-data/dataset/hk-landsd-openmap-5m-grid-dtm

### China - none
No open fine DEM. Large-scale surveying results are state secrets under 测绘地理信息管理工作国家秘密范围的规定 (MNR and the National Administration of State Secrets Protection, in force 2020-07-01; a Beijing catalogue lists 1:10 000 DEMs as secret; a draft standard requires public DEMs degraded to no better than 15 m in elevation); foreign surveying needs approval. Yangshuo, Zhangjiajie, Enshi stay on FABDEM. Links: https://www.gov.cn/zhengce/zhengceku/2020-07/08/5525075/files/08e817f622814c4799255f2464bf9ed5.pdf

### Macau - none
No open elevation data found (DSCC); tiny, urban, no cliffs.

### Mongolia - none
No open national DEM found; OpenTopography has only fault-scarp surveys. Altai and Terelj granite stay on FABDEM.

### North Korea - none
No data.

## g15: Southeast Asia (2026-10-31)

Scripts: `scripts/g15-asia-southeast/` (`cog.py` window reads, `make_json.py` the rows), samples: `dl/g15-asia-southeast/`. Rows: [sources.json](sources.json) (11).

Summary: no country of the group publishes an open, automatically downloadable national DTM. The only open fine data is the Philippines' **Taal Open LiDAR** (1 m DTM/DSM, static GeoTIFFs on S3), which has little highline terrain. The famous karst areas (Railay/Tonsai, Ha Long/Cat Ba, Vang Vieng, Hpa-An, El Nido) stay on FABDEM / Copernicus GLO-30. Nothing for the group in OpenTopography's catalogue (only Sinabung and LUSI volcano surveys in Indonesia) or in Mapterhorn's source list.

### Thailand (RTSD / GISTDA / LDD): nothing open
- **Data**: no open national DTM or DSM. Fine elevation data belongs to the Royal Thai Survey Department (กรมแผนที่ทหาร), a military agency. A search snippet shows two RTSD LiDAR elevation datasets on data.go.th (1 m, vertical accuracy better than 15 cm, central river basins, updated 2023/2024, offered as shapefiles), not Krabi; I could not open them (see Access). GISTDA and the Royal Irrigation Department flew LiDAR on the lower Chao Phraya; GISTDA prepared "elevation data" for Hat Yai in 2025 (news), no product. The 2016 national geo-informatics master plan lists LiDAR and drone acquisition.
- **Access**: data.go.th (CKAN) answers an HTML "Access Denied" page to our User-Agent and 403 to WebFetch: it refuses automated clients. opendata.gistda.or.th (CKAN) works: 37 datasets, none with elevation (2 m satellite basemaps, 3D buildings LOD1/LOD2 as 3D Tiles behind an API key, one point cloud of a collapsed building).
- **Licence**: nothing to license. GISTDA's datasets say "Open Data Common".
- **Orthophoto**: GISTDA Basemap 2 m (Ziyuan-3, Gaofen-1, SPOT-6, THEOS mosaic) as XYZ `https://api-gateway.gistda.or.th/api/2.0/resources/tiles/basemap_latest/{z}/{x}/{y}.png?api_key=<key>`, with a free key from api-gateway.gistda.or.th. Untested (no key). 2 m is coarse for spotting anchors.
- **Quick tests**: GISTDA CKAN searches (DEM, LiDAR, elevation, Thai ความสูง): no elevation data. data.go.th: blocked.
- **Fit**: none (FABDEM). **Highline**: Railay / Tonsai / Phra Nang has an established highline scene; Ko Phi Phi, Ko Yao, Crazy Horse (Chiang Mai). Very high relevance with no data. 30 m models do not resolve the towers.
- **Open questions**: what the RTSD LiDAR listings on data.go.th hold and under what terms (a person in a browser could check). Whether a GISTDA key's terms allow a public site.
- **Links**: https://opendata.gistda.or.th/api/3/action/package_show?id=2-gistda, https://data.go.th/en/dataset?tags=LiDAR, https://un-ggim-ap.org/sites/default/files/media/meetings/Plenary05/201607/W020161026584902554813.pdf

### Vietnam: nothing open
The Department of Survey, Mapping and Geographic Information planned a 1:10 000 national database with a DEM (2008–2011, UN-GGIM country report), but it is not public. Open Development Mekong has only a 30 m SRTM-derived DEM (2000–2011), some of it non-commercial. Ha Long / Lan Ha / Cat Ba and Huu Lung would rank very high. Priority none.

### Philippines (Phil-LiDAR / LiPAD; NAMRIA): Taal open, the rest on request
- **Data**:
  - *Phil-LiDAR 1/2 and DREAM* (UP TCAGP, DOST, 2012–2017): 1 m DTM and DSM, classified LAZ and orthophotos of the major river basins and floodplains, mostly lowlands. 1 km tiles in WGS 84 / UTM 51N.
  - *Taal Open LiDAR* (released 2020-01-28 after the eruption): DTM, DSM, LAZ and 0.5 m orthophoto within 20 km of Taal, flown 2014–2017. The index has 1 608 cells of 1 km: 1 275 with DTM+DSM (about 1 275 km²), 438 with the orthophoto.
  - *NAMRIA IfSAR* (2013): 5 m DTM and DSM of the whole country (~300 000 km², 1 m RMSE).
- **Access**:
  - Taal: an index `https://phillidar-dad.github.io/data/taal-20km-grid.js` (GeoJSON assigned to a JS variable: `GRIDREF`, `MINX/MINY/MAXX/MAXY`, flags `DTM/DSM/ORTHO/LAZ`) and static files on S3: `https://phil-lidar-taal-s3.s3.us-east-2.amazonaws.com/Taal_DTM/<GRIDREF>_DTM.tif` (likewise `Taal_DSM/..._DSM.tif`, `Taal_ORTHO/..._ORTHO_PL1.tif`, `Taal_LAZ/..._LAZ_PL1.laz`). The bucket listing is denied, so the index is needed. No key, no stated fair use.
  - The rest of Phil-LiDAR: LiPAD (https://lipad.dream.upd.edu.ph/) has been "under maintenance" since 2019. You register through a Google Form, file a data request form, then e-mail a formal letter and an area shapefile. Approved users get an account, free for government, academe and research. Private or commercial use goes to the Business Development Officer. Flood hazard maps download without an account (lipad-fmc GeoNode/GeoServer).
  - NAMRIA IfSAR: a formal letter to the NAMRIA Administrator. FOI requests for it were redirected there. The 2026 Citizen's Charter lists DSM/DTM among the free products; a 2023 "proposed" fee schedule charges per hectare. namria.gov.ph refused connections today.
- **Versions**: one survey per cell.
- **Licence**: Taal: "We don't have a final license yet but for now think of it as CC-SA-BY". Cite UP TCAGP and the PHIL-LiDAR Program, keep derived products open, do not sell the data. The rest is under request terms for the stated project. https://dream.upd.edu.ph/news/up-tcagp-releases-taal-open-lidar-data/
- **Orthophoto**: only the Taal 0.5 m GeoTIFFs (uncompressed, 2000 × 2000 px); no WMS/WMTS of our own to use.
- **Quick tests** (2026-10-31): cell E303N1550: DTM HEAD 4.85 MB (AmazonS3, 2020-01-24). `/vsicurl/` DTM and DSM: EPSG:32651, 1100 × 1100 float32, origin (302950, 1550050), 1 m pixels, nodata −3.4e38. Files are uncompressed with one-row strips and no overviews (a whole file per read, ~1–2 s). A 500 × 500 window was 100% valid, 280–302 m, values not rounded to cm. The orthophoto is RGB 0.5 m.
- **Fit**: Taal only. A small IndexedTiles subclass: a static index (parse the JSON out of the JS file, or freeze the list of cells) and a GeoTIFF per cell. Crop the 50 m buffer: cells overlap, the name is the core's top-left km (E303N1550 = x 303–304 km, y 1549–1550 km). Edges sit on whole metres, so `grid_origin` 0. The vertical datum is not in the files (DREAM reports: MSL via EGM2008-referred benchmarks); check against Copernicus. Effort S, but the payoff is small.
- **Highline**: Taal caldera rim and island: low. Climbing areas elsewhere are high relevance: Wawa Gorge / Montalban (Rizal), Cantabaco (Cebu), Atimonan, and the El Nido and Coron limestone (Palawan). Whether Phil-LiDAR covers them is unknown, since the coverage map is in LiPAD.
- **Open questions**: Phil-LiDAR coverage over the climbing areas. Whether an approved LiPAD account could serve a public site (probably not). The final Taal licence. Whether NAMRIA's IfSAR 5 m is free to private requesters, and on what terms.
- **Links**: https://lipad.dream.upd.edu.ph/, https://lipad-fmc.dream.upd.edu.ph/help/, https://phillidar-dad.github.io/taal-open-lidar.html, https://dream.upd.edu.ph/news/up-tcagp-releases-taal-open-lidar-data/, https://namria.gov.ph/Downloads/CitizensCharter/2026/External/Request%20for%20Free%20Products%20and%20Services.pdf, https://foi.gov.ph/requests/digital-elevation-model-with-5m-resolution

### Malaysia (JUPEM): LiDAR of flood basins, not reachable
- **Data**: JUPEM flies airborne LiDAR and makes DSM, DEM and DTM from it (ACRS 2020 paper). The government open-data archive lists, among others, "Digital Terrain Model (DTM) Lidar Bagi Kawasan/Lembar Lembangan Sungai Kelantan Dan Terengganu 2016" and the matching DSM (JUPEM; created 2018, updated 2021). Resolution, format and licence are unknown. There is no national fine DTM.
- **Access**: archive.data.gov.my refused connections today (ECONNREFUSED, also for WebFetch). JUPEM separates non-restricted data (from the website) from restricted data, which need security vetting and defence clearance (UN-GGIM 2016).
- **Fit**: none. **Highline**: Batu Caves and Damai Wall, the Gunung Lang / Ipoh towers, Langkawi (Machincang), Kinabalu. Priority low: a listing exists but cannot be reached and is probably restricted.
- **Open questions**: whether the archived DTM resources were real downloads, and their licence; whether the new data.gov.my carries them.
- **Links**: https://archive.data.gov.my/data/en_US/dataset/?tags=DTM, https://a-a-r-s.org/./proceeding/ACRS2020/o8rs4v.pdf, https://ggim.un.org/meetings/2016-Malaysia/documents/02%20Dato'%20Jagjit%20Singh.pdf

### Singapore (SLA): national LiDAR, not published
SLA's National 3D Mapping (2014, 2019) has a DTM, a DSM and point clouds of the whole country, shared with government and research but not published. data.gov.sg has nothing on elevation, and OneMap3D is a viewer. The orthophoto would be OneMap Satellite XYZ `https://www.onemap.gov.sg/maps/tiles/Satellite/{z}/{x}/{y}.png` (z18 and z19 at Bukit Timah: a clear aerial image, ~15 kB PNG; terms page not read). Highline relevance very low. Priority none.

### Indonesia (BIG): DEMNAS 8 m, account needed
Second pass, 2026-11-24: see below (the sign-in now sends a captcha token; priority none).
- **Data**: DEMNAS, 0.27 arc-second (~8 m), built from IFSAR 5 m, TerraSAR-X 5 m and ALOS PALSAR 11.25 m plus stereo-plotted mass points, heights on EGM2008 (BIG product page). Radar sources make it largely a surface model over forest. A UGM thesis says small islands are missing; a Karimunjawa study measured RMSE 6.3 m and LE90 10.5 m. No open LiDAR (OpenTopography holds only volcano surveys: Sinabung 2014/2018, LUSI 2018).
- **Access**: Ina-Geoportal https://tanahair.indonesia.go.id/portal-web/ (a React app; API base `https://tanahair.indonesia.go.id/api-inageo/`, `/auth/signin`, `/auth/signup`, OTP by e-mail or WhatsApp). Registration needs a name, e-mail, WhatsApp number and password. Downloads per tile as GeoTIFF float32. The third-party "BIG Downloader" plugin (QGIS/ArcGIS, 2026-09) takes the `accessToken` of the sign-in response, valid about 1–2 h, so an automatic client would have to sign in again regularly. The old `tides.big.go.id/DEMNAS/` named on BIG's page times out. The national DEM index is on data.go.id as a WMS, marked "Terbuka" (open).
- **Licence**: unclear. No terms found for the DEM itself; data.go.id's "Terbuka" covers the index listing.
- **Orthophoto**: none open found.
- **Quick tests** (2026-10-31): portal HTML and main JS bundle (610 kB) list only the auth endpoints; `/demnas/` is an empty page. With no account, no file was tested.
- **Fit**: new driver: a tile grid behind a sign-in token. Gain over FABDEM is modest: 8 m vs 30 m, but a radar surface model in forest. Effort M.
- **Highline**: Harau Valley (West Sumatra), the Siung / Gunung Kidul sea cliffs, Rammang-Rammang / Maros karst, Tebing Parang, Uluwatu (Bali): high. Priority low.
- **Open questions**: the licence (ask BIG); tile grid and file size; whether accounts are open to foreigners (WhatsApp OTP).
- **Links**: https://big.go.id/en/content/produk/demnas, https://data.go.id/dataset/dataset/indeks_dem_nasional, https://github.com/ahzastudio/bigtools-web, https://plugins.qgis.org/plugins/big_downloader_toolbox/

### Laos: nothing open
Only global models (SRTM, the Global Map 30″ DEM). Mekong River Commission floodplain LiDAR is for member agencies. Vang Vieng and Thakhek karst (high relevance) stay on FABDEM.

### Cambodia: nothing open
A 30 m SRTM-derived DEM on Open Development Cambodia; no national fine DEM found. Low relevance (Battambang, Kampot limestone).

### Myanmar: nothing open
Only 30 m global DEMs (Open Development Myanmar). Hpa-An karst (Zwegabin, Kyauk Kalat) is of medium relevance.

### Brunei: nothing open
Nothing found; very few cliffs.

### Timor-Leste: nothing open
Nothing found; low relevance (Ramelau, Atauro).

## South and Central Asia, Russia (g16): elevation data survey, 2026-10-31

Summary: no country of this group publishes fine elevation data that a public site could download automatically. India, Russia and Kazakhstan restrict fine relief by law or policy; Nepal's only lidar is in the flat Terai; the national geoportals of Nepal, Kyrgyzstan, Bhutan and Russia did not answer from here. The one cross-border candidate is NASA's **High Mountain Asia 8 m DEM** (a DSM from stereo satellite imagery, 2002–2016), which covers every mountain climbing area of the group from the Tien Shan to Bhutan, behind a free Earthdata Login (row `hma`). Sri Lanka has a CC BY 4.0 national 20 m DEM and a 0.5 m patch, as archives only.

Scripts: `scripts/g16-asia-south-central/` (`get.py` capped GET/HEAD, `zipdir.py` remote ZIP directory, `otcat.py` OpenTopography catalogue per country, `pgcstac.py` EarthDEM at climbing places, `cmr_hma.py` HMA granules at climbing places, `pdfgrep.py`). Samples: `dl/g16-asia-south-central/`.

### India (in): Survey of India, ISRO/NRSC
- **Data**:
  - Survey of India sells a "1:50K Digital Terrain Model", a 10 m DEM from the contours of the Open Series Maps, per sheet (OVSF/50K/11, IMG or TIFF, Rs 3300, "Single User").
  - SoI also holds project DEMs: 1 m for river buffers (National Hydrology Project: UP, Bihar, WB, Goa; Clean Ganga 10 km buffer, about 73,000 km² together) and 0.5 m for the 7 km coastal strip (ICZM, 73,575 km²). The page says they are "available with SOI for Government agencies/organizations, which can be obtained in offline mode" (as of 2023-05).
  - ISRO/NRSC: CartoDEM v3 R1 (1″, ~30 m) is a free download from Bhuvan/Bhoonidhi after login, but it is a DSM in whole metres and no better than FABDEM. CartoDEM 10 m costs the base price. CartoDSM 2.5 m (Cartosat-1 stereo, 2024, 7.5′ tiles, about 1% gaps) is newer.
- **Access**: everything goes through manual portals: the SoI online maps portal with a cart, and Bhoonidhi, whose STAC-based API needs a token after login (`bhoonidhi-api.nrsc.gov.in/data/collections` answers 401 "Invalid session"). Bhuvan limits downloads to 10 tiles a day (help page; an older text says 20).
- **Licence**:
  - NRSC: "IRS Satellite derived DEM with 30m or coarser posting shall be made available as free download". 10 m DEMs go at the base price. "Other private, foreign and other users, may obtain the data after necessary clearance from the competent ISRO/DOS committee"; restricted areas need HRC clearance even at 10 m.
  - Geospatial Data Guidelines (15 Feb 2021) and NGP 2022: data finer than 1 m horizontal / 3 m vertical accuracy may be owned only by Indian entities and must be stored and processed in India. So neither own hosting nor a cache on a VPS abroad is possible for fine data.
- **Orthophoto**: no open service found. The Bhuvan WMS (`bhuvan-vec1.nrsc.gov.in/bhuvan/wms`, 6679 layers, Fees NONE) has only thematic vector layers; its "Elevation" layers are vectors of single projects.
- **Quick tests**: Bhoonidhi API 401; Bhuvan WMS GetCapabilities 10 MB in 20 s with no elevation raster or imagery; SoI price list read.
- **Fit**: none (FABDEM). The Himalayan part (Ladakh, Himachal, Uttarakhand, Sikkim) is covered by HMA 8 m; Hampi, Badami and the Sahyadri are not.
- **Highline**: Hampi granite, Badami sandstone, the Sahyadri forts of Maharashtra (a local highline scene), Himalaya: high terrain, no data.
- **Open questions**: does Bhoonidhi register foreign users for the free 30 m CartoDEM (irrelevant next to FABDEM)? The price and terms of CartoDSM 2.5 m.
- **Links**: https://onlinemaps.surveyofindia.gov.in/Digital_Product_Show.aspx, https://onlinemaps.surveyofindia.gov.in/PricingPolicy.aspx, https://surveyofindia.gov.in/pages/availability-of-ori-and-dem, https://www.nrsc.gov.in/nrscnew/Dataproducts_Thematic_cartodem.php, https://bhoonidhi.nrsc.gov.in/bhoonidhi-api/, https://www.nrsc.gov.in/sites/default/files/pdf/ebooks/UIM-2024/12_UIM_2024.pdf, https://dst.gov.in/sites/default/files/Final%20Approved%20Guidelines%20on%20Geospatial%20Data.pdf

### Nepal (np): Survey Department
Second pass, 2026-11-24: see below (NepalDTM v2.1, an 8 m research model, row `np-nepaldtm`).
- **Data**: the department's lidar project in the Western Terai (Chitwan to Kanchanpur, about 20,000 km²) produced a 1 m DTM and a 0.15 m orthophoto. Acquisition was complete in 2022 and processing ongoing; the data went to the local governments. A lidar survey of the whole country is "planned". Older 20 m DEMs come from the contours of the 1:25K/1:50K maps. The Terai is flat: no cliffs.
- **Access**: the National Geoportal (`nationalgeoportal.gov.np`, data "Free / Paid" per a FIG 2023 talk) refused connections or timed out from here. No public download of the lidar is documented.
- **Licence**: unclear; the department sells data (price list in its Journal on Geoinformatics).
- **Quick tests**: the geoportal is unreachable. OpenTopography has 4 research sets (faults in Western Nepal 2021, Gorkha landslides 2015), none at climbing areas.
- **Fit**: none (FABDEM); HMA 8 m covers the whole Himalaya (Khumbu tile 677, Annapurna 641).
- **Links**: https://nepjol.info/index.php/NJG/article/view/39481, https://events.development.asia/sites/default/files/materials/2022/10/202210-survey-department-national-mapping-agency-nepal.pdf, https://fig.net/resources/proceedings/fig_proceedings/7_2023/ppt/se06/SE06_oli_pudasaini_et_al_12353_ppt.pdf

### Pakistan (pk)
No open DEM: Survey of Pakistan supplies data "on-demand as may be prescribed" (UN-GGIM country report), and only the 30″ Global Map DEM of 2007 is public. OpenTopography has only a research set of the 2013 Balochistan earthquake. The Karakoram (Hunza tile 336, Trango 370) is in HMA 8 m.

### Kyrgyzstan (kg)
- **Data**: no open national DEM.
  - A Kyrgyz-Norwegian project has flown 23,000 km² of aerial photography since 2018, for a geoportal "for providing access to ortho-photo maps for state and other bodies" (ADB 2022). The geoportal it names, `kyrgyzmap.kg`, timed out.
  - The Ministry of Emergencies bought DTMs under RESILAND (carececo.org; its TLS chain failed for the fetcher).
  - The CAIAG GeoNode offers only an ASTER GDEM v2 DEM and a 30 m shaded relief (ODbL): worse than FABDEM.
- **Quick tests**: the GeoNode API lists 52 layers, two of them elevation. OpenTopography has about 20 research sets (fault scarps at Chon Kemin, Chon Aksu, Naryn, At-Bashi, Song Kul; satellite point clouds; "Bishkek city 2013" Pleiades), none at Ala Archa or Karavshin.
- **Fit**: none; HMA 8 m has mosaic tiles at Ala Archa (106) and Karavshin (200), and AT/CT strips at Ala Archa (3 cross-track pairs, 2012).
- **Links**: https://events.development.asia/sites/default/files/materials/2022/10/202210-national-spatial-data-infrastructure-kyrgyzstan.pdf, https://geonode.caiag.kg/layers/geonode:kyrg_shaded_rel_30m_geotiff

### Kazakhstan (kz)
- No open DEM. The NSDI state geoportal runs under Law 166-VII ZRK of 2022 (parts in force 2025); a DTM "for flood management" is a target system of the plan (ADB 2024). The rules of the National Cartographic-Geodetic Fund refer to the Law on State Secrets; the exact regime for relief is unclear.
- OpenTopography has research sets around Almaty (range front fault, city DSMs from Pleiades/SPOT 2014/2017) and on the Dzhungarian fault, none at Charyn. HMA 8 m covers Charyn (tile 109) and the Zailiysky Alatau.
- **Links**: https://events.development.asia/system/files/materials/2024/11/202411-kazakhstan-national-center-geodesy-and-spatial-information_0.pdf, https://leap.unep.org/en/countries/kz/national-legislation/law-no-166-vii-zrk-republic-kazakhstan-geodesy-cartography-and

### Russia (ru): full row, replaces the short row of g7
- **Data**:
  - Rosreestr / PPK Roskadastr run the Federal Spatial Data Fund (FFPD) and, since 2024, the National Spatial Data System (NSPD, `nspd.gov.ru`, also the public cadastral map).
  - The unified electronic cartographic base (EEKO) is shown on `portal.fppd.cgkipd.ru`. Roskadastr makes orthophotos and DEMs to order.
  - Roscosmos' "Digital Earth" sells imagery and thematic products through individual or collective access.
  - No open DEM and no open regional elevation data was found.
- **Legal limits**: Federal Law 431-FZ, art. 24, binds geodetic and mapping work to the protection of state secrets. Topographic maps are public only at 1:100,000 and smaller, with secret objects removed (Bellona), and high-resolution maps are withheld from foreigners (The Week, older). Treat fine relief of Russia as not publishable.
- **Access from abroad**: `nspd.gov.ru` gave no answer in 60 s and `cgkipd.ru` timed out. The FFPD portal presents a certificate of the "Russian Trusted Sub CA" (Ministry of Digital Development), which standard clients do not trust; I did not bypass the verification.
- **ArcticDEM**: covers the north (Kola/Khibiny, Putorana, Kamchatka, Chukotka); see the row `arcticdem` of g9. EarthDEM's public strips (PGC STAC, CC BY 4.0) lie only around the Great Lakes: none here. HMA's box ends at 46° N, so none of Russia.
- **Fit**: none (FABDEM); ArcticDEM north of ~60° N.
- **Highline**: Krasnoyarsk Stolby, Ergaki, Caucasus (Dombay, Arkhyz, Elbrus region), Karelian lake cliffs; Khibiny, Putorana and Kamchatka are in ArcticDEM.
- **Links**: https://www.consultant.ru/document/cons_doc_LAW_191496/4b630a314af3145726f6c9e9605caff2aa224571/, https://bellona.org/?p=15549, https://theweek.com/articles/524086/don146t-look-closely, https://t-j.ru/nspd/

### High Mountain Asia 8 m DEM (hma): NASA/NSIDC, cross-border
Second pass, 2026-11-24: see below (the terms in NASA's catalogue, ellipsoidal heights).
- **Data**: HMA_DEM8m_MOS v1 (D. Shean 2017) is an 8 m mosaic of DEMs from stereo Maxar imagery (WorldView-1/2/3, GeoEye-1, QuickBird-2) of 2002–2016, over lat 26–46° N and lon 67–103° E. The per-pair strips HMA_DEM8m_AT (along-track) and HMA_DEM8m_CT (cross-track) carry dates. It is a surface model (snow, glaciers, trees), with possible voids in steep shadowed walls. NSIDC gives EPSG:4326; the vertical datum is not stated (probably the WGS84 ellipsoid).
- **Access**:
  - The NASA CMR granule search needs no login (`short_name=HMA_DEM8m_MOS&bounding_box=...`) and gives tiles `HMA_DEM8m_MOS_20170716_tile-<n>.tif` on `data.nsidc.earthdatacloud.nasa.gov`.
  - A GET needs an Earthdata Login (a free account; a bearer token works for scripts). An unauthenticated HEAD goes through: tile-106 is 304,610,903 bytes on CloudFront/S3 with `Accept-Ranges: bytes`.
- **Licence**: NASA open data; the page asks only "As a condition of using these data, you must cite the use of this data set" (doi:10.5067/KXOVQ9L172S2). The imagery behind it was NGA NextView-licensed, so commercial use and redistribution stay "unclear".
- **Quick tests**: a mosaic tile at every mountain place tried (Ala Archa 106, Karavshin 200, Charyn 109, Hunza 336, Trango 370, Fann 199, Chimgan 135, Khumbu 677, Annapurna 641, Thimphu 680, Manali 503); none at Hampi. Sizes are 83–370 MB. Whether the files are tiled or COG is not checked (needs a login).
- **Fit**: an `IndexedTiles` layer with CMR as index and `/vsicurl/` windows with the token (`GDAL_HTTP_HEADERS`), as `TnmBlocks`, if the files are tiled; otherwise own hosting. At 8 m it is between 5 m ("coarse but usable") and 10 m ("poor"): better than FABDEM in steep walls only if the voids are few.
- **Open questions**: the tiling, CRS and vertical datum of a real file (a login test); a void check at Ala Archa against FABDEM; whether NSIDC is happy with on-demand reads from a public site.
- **Links**: https://nsidc.org/data/hma_dem8m_mos/versions/1, https://nsidc.org/data/HMA_DEM8m_CT/versions/1, https://catalog.data.gov/dataset/high-mountain-asia-8-meter-dem-mosaics-derived-from-optical-imagery-v001

### Sri Lanka (lk)
- The World Bank / ESA EO4SD (VaeSSA, 2014–2016) published a national 20 m DEM and a 0.5 m "precise DEM" from Pleiades tri-stereo (380 km² of flood catchments, ±2 m), under **CC BY 4.0** (energydata.info CKAN; the landing page answers 403 to the fetcher, the API works).
- Both are ERDAS IMG in SLD99 (EPSG:5235) in ZIPs: 20 m 32 MB, 0.5 m 6.5 GB (Deflate, ZIP64; members `.img`, a 3.1 GB `.rde`, `.rrd`, `.ige`). Read from the central directories by range requests.
- Own hosting would be legal, but 20 m hardly beats FABDEM and the 0.5 m area has no notable cliffs. Ella, World's End and Sigiriya stay on FABDEM. Priority low.

### Short rows
- **Bhutan (bt)**: the NLCS GeoPortal (GeoNetwork `cgi-gn.nlcs.gov.bt`) timed out. JICA's aerial survey produced a DTM and 1:25K/1:5K maps (handed over 2025), with access unclear. HMA 8 m covers it (Thimphu tile 680).
- **Bangladesh (bd)**: nothing open; flat delta.
- **Maldives (mv)**: nothing; atolls at 1–2 m, no highline terrain.
- **Tajikistan (tj)**: nothing national. The Fann mountains (tile 199) and the Pamir are in HMA 8 m.
- **Uzbekistan (uz)**: nothing national; Chimgan is in HMA 8 m (tile 135).
- **Turkmenistan (tm)**: nothing; OpenTopography has research point clouds of the Kopet Dag.
- **Afghanistan (af)**: nothing (AGCHO; USGS's 2013 project had only SRTM 90 m); HMA 8 m covers the area east of 67° E.

## Group g17-asia-west: elevation sources (researched 2026-10-31)

Western Asia: Turkey, the Levant, the Arabian Peninsula and Iran. Summary: **nothing usable beyond FABDEM/Copernicus anywhere in the group.** Fine elevation data is held by defence or national survey agencies (HGM in Turkey, NSA in Oman, MAPI in Israel, RJGC in Jordan, NCC in Iran, GEOSA in Saudi Arabia). It is sold, given out on request, or shown only as rendered maps. No national product of 5–30 m that beats Copernicus GLO-30 is open either. Many government hosts refuse or drop foreign/automated clients (Turkey, Israel, Oman, Saudi Arabia, Iran, UAE), so even a future open product may need a check from another network. OpenTopography's catalogue (25–63° E, 12–43° N) holds one small LiDAR set (Israel's Sharon sea cliffs, 2006, no licence) and research satellite DSMs of fault zones (Iran, Saudi Arabia).

The Turkish row replaces the short row of g7-southeast-east. Scripts: `scripts/g17-asia-west/` (`make_json.py`); samples: `dl/g17-asia-west/` (OpenTopography catalogue answers, the GEOSA open-data page).

---

### Turkey (HGM, TKGM, CBSGM, municipalities): nothing open
- **Data**: HGM (General Directorate of Mapping, Ministry of National Defence) makes the national products: DTED-2 (1″, about 30 m), described in 2018 as "the densest countrywide grid", and a "local DEM" digitised from the contours of the 1:25,000 series. A 2018 study proposed a 5 m national DEM (32-bit GeoTIFF); no such product has been published. No national LiDAR programme was found (TKGM or HGM). Istanbul (İBB, Harita Şube Müdürlüğü) has a LiDAR DSM/DTM/nDSM per 1:1000 sheet and a 2 m DTM per district. These are listed **in a price list**, not on its open-data portal.
- **Access**: no open service. HGM sells (harita.gov.tr refused connections from here; HGM Atlas needs an account). The CBSGM/ULASAV open data of the Ministry of Environment includes only a WMS of **SRTM 90 m** (`tucbs-public-api.csb.gov.tr/trk_srtm_wms`, layer `srtm_tr_90m`, rendered pictures; listed in JOSM's imagery list with "ULASAV Açık Veri" attribution). The İBB open-data portal (data.ibb.gov.tr, CKAN) has no elevation dataset, according to the reports and search results.
- **Licence**: sale (HGM, İBB). ULASAV has an open licence (`ulasav.csb.gov.tr/license`, not reachable), but there is nothing worth using under it.
- **Orthophoto**: HGM Atlas (account; terms unclear). TKGM shows orthophotos in its parcel viewer. A TKGM document of 2020 discusses OGC WMS for orthophotos and whether they should be paid; no open WMTS was found.
- **Quick tests** (2026-10-31): harita.gov.tr ECONNREFUSED. data.ibb.gov.tr TCP timeout. tucbs-public-api.csb.gov.tr timed out (21 s). ulasav.csb.gov.tr has no DNS (also from the web fetcher). tkgm.gov.tr answers, but its front page links no open data or elevation. OpenTopography has no Turkish dataset.
- **Fit**: none (FABDEM/Copernicus). This hurts: Geyikbayırı, the Antalya coast and Olympos, Cappadocia's tuff valleys, Aladağlar, Kaçkar and the Taurus gorges are prime highline terrain.
- **Open questions**: does HGM sell 5 m DEMs or LiDAR to foreigners, and on what terms (likely no redistribution)? Would Antalya or other metropolitan municipalities share LiDAR on request? Are the Turkish hosts reachable from a Turkish/EU network (they may filter by country)?
- **Links**: https://josm.openstreetmap.de/wiki/Maps/Turkey, https://uploads.ibb.istanbul/uploads/Harita_Sube_Mudurlugu_d22c561767.pdf, https://www.acarindex.com/international-journal-of-engineering-and-geosciences/-685199, https://turkiye.gov.tr/harita-genel-mudurlugu, https://www.tkgm.gov.tr/sites/default/files/2020-10/19.pdf

### Israel (Survey of Israel, MAPI): no open DTM; a contested 3D release
- **Data**: MAPI makes 50 cm DSM/DTM by photogrammetry (ISPRS 2022) and has an old 25 m national DTM (proprietary; academic use under a signed agreement, 2008). In July 2025 MAPI announced a new GovMap with public 3D models (no registration). This drew public objections on security grounds (Calcalist 2025-07-20; N12/mako 2025-08), and the outcome was not found. OpenTopography hosts the **Sharon sea-cliff LiDAR of 2006**: 29 km² along 30 km of coast from Herzliya to Olga, 1 m DTM and DSM, EPSG:2039. Its licence is "Not Provided" and its vertical datum unknown.
- **Access**: data.gov.il, organisation `israel_mapping_center`, has 117 datasets, all read through its CKAN API. They are cadastre, map indexes, roads, gazetteer, tree canopy and 2 m orthophotos of 2015 per 1:50k sheet (ZIP). **None is elevation**, and the licence field of the orthophoto sheets is empty. gov.il, data.gov.il and govmap.gov.il answer our client with 403 (CloudFront) or a 404 error page. The API was read through the third-party web fetcher.
- **Licence**: older GovMap terms say MAPI holds all copyright, and uses must be requested from the Survey's director.
- **Orthophoto**: GovMap viewer (terms unclear); the 2 m ZIP sheets of 2015 (too coarse, no licence).
- **Quick tests** (2026-10-31): CKAN `q=DTM`: 0 hits; the organisation listing has no elevation. HEAD of an orthophoto ZIP: 403 CloudFront. OpenTopography catalogue: the Sharon set only.
- **Fit**: none. The OT Sharon set is small, unlicensed and of low highline interest (sandstone cliffs up to 50 m).
- **Open questions**: did the 2025 GovMap 3D release go ahead, and does it include a DTM/DSM with reuse terms? Watch MAPI announcements.
- **Links**: https://data.gov.il/api/3/action/package_search?fq=organization:israel_mapping_center&rows=100, https://portal.opentopography.org/raster?opentopoID=OTSDEM.102016.2039.1, https://www.calcalist.co.il/calcalistech/article/rkqwhlulxx, https://www.mako.co.il/news-columns/2025_q3/Article-409f6f214806891027.htm, https://isprs-archives.copernicus.org/articles/XLIII-B4-2022/363/2022/isprs-archives-XLIII-B4-2022-363-2022.pdf, https://community.openstreetmap.org/t/using-publicly-available-government-maps/50310

### Jordan (RJGC): nothing open
RJGC sells maps and orthophotos (research projects bought them). Its only public DEM is 30″ (2006). opendata.gov.jo holds an RJGC table of spot heights only; it is not CKAN, and the dataset page answered 404. Wadi Rum, Petra, Wadi Mujib and Dana are excellent highline terrain, but they stay on FABDEM. Links: https://geodata.libraries.mit.edu/record/gisogm:edu.columbia:34680475a37f

### Oman (NSA, Ministry of Defence): DEM/DSM on request only
The NSA geoportal has a request form listing a DEM, a DSM and roads; a humanitarian research request was seen. The NSA runs ONGD17 and OMANGEOID, and bought a mobile mapping system. data.gov.om (Open Government Licence – Oman) has no elevation. The NSA geoportal answers "Request Rejected" (F5 WAF) to our client on every path, so nothing could be tested. Very high highline value (Jebel Akhdar, Jebel Shams, Snake Canyon, the Musandam fjords), but defence-held data: an e-mail request is the only route, and a public site is unlikely to be allowed. Links: https://gisserver.nsaomangeoportal.gov.om/en/about-nsa, https://www.omanobserver.om/article/1136726/oman/nsa-obtains-mobile-mapping-system

### Iran (NCC): a rendered WMS only
Since May 2025 the national SDI (`https://iransdi.ncc.gov.ir/layersf`) serves the NCC DEM of "different zones" as a GeoServer WMS (ImagePyramid). These are pictures with no stated resolution or terms. The hosts fail TLS from here (curl exit 35). Sanctions make any use doubtful. OpenTopography has only research satellite DSMs of fault zones. Links: https://ana.ir/en/news/8945/iran-digitizes-elevation-mapping

### Lebanon: nothing
No open DEM. Vendors sell 20–90 m (Beirut 5–10 m); AUB's contour data is for AUB members only. Qadisha and Baatara stay on FABDEM. Links: https://scholarworks.aub.edu.lb/items/41d85657-7399-48e0-a722-384d16578736

### United Arab Emirates: nothing found
No elevation in Dubai Pulse, Dubai Municipality's open data, Bayanat or the Abu Dhabi SDI. The federal geoportal (geoportal.fgic.gov.ae) is a JS app with no public REST, OWS or CSW path. dubaipulse.gov.ae and geoportal.abudhabi.ae did not connect from here. Ras Al Khaimah's Hajar (Jebel Jais, Wadi Shawka) stays on FABDEM. Links: https://geoportal.fgic.gov.ae/, https://u.ae/en/about-the-uae/digital-uae/data/geospatial-data-platforms

### Saudi Arabia (GEOSA): elevations in the national platform, not open
"Elevations" is one of 15 fundamental layers of the National Geospatial Platform (geoportal.sa), shared "in accordance with a defined publication policy". The open-data page offers "Information on Digital Surface and Terrain Models": information about them, not the models; its list is loaded by script. GEOSA's open data is free of restrictions per dataset licence, but no elevation dataset is among it. geoportal.sa answers "Request Rejected" (WAF). Tuwaiq escarpment, Asir and AlUla stay on FABDEM. Open question: does geoportal.sa give registered users a DEM download, and on what terms? Links: https://geosa.gov.sa/en/About/Pages/Open_data.aspx, https://www.geosa.gov.sa/en/Pages/nationalgeospatialplatform.aspx

### Short rows: Palestine, Syria, Iraq, Qatar, Bahrain, Kuwait, Yemen
No open national elevation data found:
- **Palestine**: GeoMOLG shows orthophotos; no DEM download.
- **Syria**, **Iraq** (incl. Kurdistan's gorges): nothing open.
- **Qatar**, **Bahrain**, **Kuwait**: flat; only a 250 m SRTM-derived Gulf DEM on HDX (ODC-BY) and Bahrain's 30″ DEM of 2008.
- **Yemen**: nothing. Socotra's cliffs stay on FABDEM.

All stay on FABDEM/Copernicus.

## Second pass (2026-11-24)

A second look at Asia aimed at what the first pass could miss: prefectures, provinces and cities, agencies other
than the mapping one, research stores and aggregators, and hosts that did not answer on 2026-10-31. It was done in
three parts: East and Southeast Asia (groups `r2-ASE`), South, Central and West Asia with the Caucasus (rechecks of
the first pass's rows), and the global and regional models (`r2-AGG`). Each claim is marked **tested live** (a
request on 2026-11-24), **read on a page**, or **according to a search summary** (never the basis of a "go");
**rechecked** means requested again independently afterwards. The Caucasus (Georgia, Armenia, Azerbaijan) is filed
under Europe: see [Europe's notes](europe.md#second-pass-2026-11-24).

What changed, in short: Japan's prefectures and Forestry Agency publish 0.5 m lidar DTMs under CC BY-like terms,
fourteen new rows with Yamanashi at high priority; Hong Kong is built; Indonesia's sign-in got a captcha (priority
low to none); NepalDTM v2.1 and GEM-15 are new models; nothing else changed a verdict.

### Japan: the prefectures and the Forestry Agency
After the second pass, 2026-11-28: see [the last section](#after-the-second-pass-what-the-builds-found-2026-11-26-to-2026-11-28) (twelve sources built, the Survey Act's Article 43, sizes and coverage corrected).

What all the rows below share:
- Every DTM is airborne lidar at 0.5 m (Hokkaido 2 m), in the JGD2011 plane rectangular zone of its area.
- The licences are CC BY 4.0, PDL1.0 (公共データ利用規約 第1.0版, CC BY-compatible) or a prefectural rule that states
  CC BY compatibility; all allow redistribution, commercial use and a public site, with attribution. (2026-11-26:
  a hosted copy also needs an approval under the Survey Act's Article 43; see the last section.)
- The Survey Act notes in Kyoto's terms and in the Forestry Agency's PDL notes apply only when the data are used
  *for surveying* (「公共測量に用いる場合は、別途、国土地理院が保有する成果の使用承認を得てください」): cleaner than GSI's
  DEM1A. The repository has no recorded decision on the Survey Act for prefectural data; the built Tokyo and Shizuoka
  sources were built as CC BY prefectural open data with no approval sought, and Yamanashi is the same case.
  (Corrected 2026-11-26 by the Act's Article 43: see the last section.)
- No usage limits are published anywhere (anonymous S3 buckets and the G-Spatial CKAN).
- The last column is GSI's DEM1A at the place, from one z17 tile per place (tested live).

| Prefecture / body | Grid published | Licence | Layout | Size | Terrain value | DEM1A at the place |
| --- | --- | --- | --- | --- | --- | --- |
| Yamanashi (`jp-19`, new) | DEM, DSM1, DSM2, whole prefecture, surveys 2019–22 | CC BY 4.0 / ODbL | `japan-pointcloud` S3 (listable): `Yamanashi/2024/03/LP/Grid/TIFF/08/<AA>/<nn>/<sheet>.zip` (03 = DEM, 01 = DSM1, 02 = DSM2); index vector tiles `gic-yamanashi/.../gridtif`; one uncompressed float32 GeoTIFF of 800 × 600 per 1/500 sheet, EPSG:6676 | DEM 37 929 files, 36.0 GB; DSM1 50.4 GB | Mizugaki, Hōōzan, Shōsenkyō: very high | Mizugaki 100 % |
| Forestry Agency (`jp-rinya`, new) | 0.5 m DEM, 11 areas | PDL1.0 | per area, below | 30 MB–1 GB per file | Gozaisho, Oboke and Iya, Aso: medium to high | Gozaisho, Iya, Aso 100 % |
| Nagano (`jp-20`, new) | DEM of 12 regions (polygons in naganodem.geojson) | CC BY | `gsic-opendata` S3 (listable); ZIP64, Deflate; members are quadrant GeoTIFFs of 2000 × 1500 (1000 × 750 m), EPSG:6676, values in dm | 35.4 GB | alps foothills; Ogawayama outside (Saku ends at 35.885 N) | Ogawayama 100 % |
| Kanagawa (`jp-14`, new) | grid, whole prefecture, 2019–24 | CC BY 4.0 | `kanagawa-pointcloud` S3 (listable); a ZIP per quadrant with a CSV header and a `.lem` body of 5-digit integers in 0.1 m | not counted | Makuiwa, Tanzawa, Hakone: medium | not checked |
| Toyama (`jp-16`, new) | DEM, forestry areas since 2008 | Toyama's rule, CC BY-compatible (2025-02-28) | a ZIP per 1/50000 sheet (gd.zip 1.46 GB, 598 members); quadrant GeoTIFFs of 12 MB with `.tfw`, Deflate, EPSG:6675 | GB per sheet | Tsurugi, Tateyama, Kurobe: medium to high | Tsurugi 69 % |
| Hyogo (`jp-28`, new row) | DEM and DSM 1 m, whole prefecture (2010–18); 0.5 m 2021–22 and 2025 | CC BY 4.0 (Hyogo's terms) | XYZ text per 1/1250 sheet in ZIPs per 1/5000 sheet (`japan-pointcloud/Hyogo/...`; 1 m through CKAN, 302 to S3); Terrain-RGB tiles to z18 | 0.5 m: 97 + 172 + 6 GB zipped | Rokko, the Tajima coast: medium | Rokko 100 % (Rokko blank in the 0.5 m tiles) |
| Tottori (`jp-31`, new row) | DEM 2018–24 | PDL1.0 | a ZIP per quadrant (1/2500 GeoTIFFs of 48 MB); GSI-PNG and Terrain-RGB tiles z7–18 | about 1.5 GB per ZIP | Uradome coast: medium | Uradome 100 % |
| Kochi (`jp-39`) | DEM 2018 | CC BY | 40 000 × 30 000 GeoTIFFs in one-row strips, EPSG:6672 (up to 1.66 GB); Terrain-RGB z2–18 | several GB | Ashizuri, Muroto: medium | Ashizuri 100 % |
| Ehime (`jp-38`) | DEM 2018 | CC BY-compatible rule | a ZIP per municipality, **Deflate64**, 1/5000 GeoTIFFs | Matsuyama 2.9 GB | Sadamisaki: low to medium | Sadamisaki 404; Ehime's own coverage there not checked |
| Tochigi (`jp-09`) | DEM 2021–22 | CC BY | as Kochi | several GB | Nikkō: low | not checked |
| Kyoto (`jp-26`) | DEM 2019–23 | PDL1.0 | ZIPs per 1/50000 sheet, up to 3.7 GB (members not read) | about 8 GB | Kasagiyama: low to medium | 100 % |
| Gifu (`jp-21`, new) | grid, ground and original points since FY2013, open since 2025-09-01 | unknown | `gis-gifu.jp`: TCP timeout twice | not known | Hida alps: medium to high | – |
| Hiroshima DoboX (`jp-34`, new) | grid, contours, orthophoto (sabo 2014–18; 2023, 2024) | CC BY 4.0 | the data host is geo-blocked ("block access from your country") | not known | low to medium | – |
| Shimane (no row) | river strips (1 m LAS); a 2017 sabo grid as text | PDL1.0 / CC BY | `japan-pointcloud` | 95 GB | low | – |
| Hokkaido (`jp-01`) | 28 projects, 2 m | CC BY | a ZIP per project | small | low (none at Sōunkyō; one patch near Rausu) | – |
| Ishikawa, Saitama, Yamagata, Tochigi's mobile mapping (no row) | point clouds only | CC BY | `japan-pointcloud` | – | – | – |
| Osaka, Okinawa, Kagoshima, Kumamoto (prefecture), Fukuoka, Miyazaki, Wakayama, Gunma, Niigata (no row) | no grid found | – | – | – | Hieizan (Nobeoka): DEM1A 404, not in the Oita set | – |

The Forestry Agency's eleven areas, all on G-Spatial under the organisation `rinya`:
- planning areas: Nagano Inadani 067, Mie Kitaise 081, Aichi 078 and 079, Tokushima 116 and 117, Yamagata Shōnai
  028, Oita south 143; disaster surveys: the Kumamoto quake of 2016, the rains of July 2018 (Hiroshima, Okayama) and
  July 2020, the Noto quake of 2024;
- files `dem_<sheet>_2025.tif` per 20 × 15 km quadrant, float32, DEFLATE with predictor 2; Kitaise, Inadani and
  Shōnai are tiled at 512, Kumamoto and the 2020 rains are one-row strips; the CKAN download link answers 302 to a
  presigned S3 URL;
- tiles `https://rinya-tiles.geospatial.jp/dem_<area>_2025/{z}/{x}/{y}.png`, GSI encoding, to z18.

Other Japanese channels: AIST's seamless tiles (`tiles.gsj.jp/tiles/elev/...`, read on a page) re-tile Tochigi,
Tokyo, Kanagawa, Shizuoka, Hyogo and Kochi plus a composite `land` to z19, with no licence stated for the service: an
aggregator that adds nothing. PLATEAU's terrain is a LOD1 TIN from GSI's DEMs (spacing up to 5 m, according to a
search summary): no gain. GSI's point clouds fall under the same Survey Act regime as DEM1A (not researched). MLIT's
river LAS and company datasets are partial or under CKAN's "ol" own terms: low value. Third parties hold GSI Survey
Act approvals (Mapterhorn, approval R 8JHs 131; UN Smart Maps, R8JHf51; read on a page), so such approvals are
granted; they belong to those holders.

#### Yamanashi (jp-19): high
After the second pass: built as `yamanashi` (2026-11-26), the surface model from folder `02`; see the last section.
- **Terms** (read on a page: https://www.geospatial.jp/ckan/dataset/yamanashi-pointcloud-2024): 「データは、CC BY
  4.0/ODbL のデュアルライセンスです」 (rechecked: `license_id` cc-by); `license_agreement` 「利用規約及び免責事項による」,
  a one-page PDF (https://gic-yamanashi.s3.ap-northeast-1.amazonaws.com/2024/doc/license.pdf, rechecked): a
  disclaimer, prohibited conduct (harm to others or the prefecture, acts against public order or the law, "other
  acts the prefecture judges inappropriate"), compliance with all laws "including export laws", changes without
  notice, Japanese law and the Kofu district court. No Survey Act clause, no request limits, no credit wording (for
  example "山梨県点群データ (CC BY 4.0)"). No account, no key. Coverage 「航空レーザ：山梨県全域」, surveys R1–R4.
- **Bucket** (tested live; rechecked): `japan-pointcloud` lists anonymously (ListObjectsV2); its top level holds
  Hyogo, Ishikawa, Saitama, Shimane, Tochigi, Tokyo, Yamagata and Yamanashi. Folders
  `Yamanashi/2024/{01,02,03}/LP/Grid/{TIFF,TXT}`, plus original LAS, orthophoto, contours, shaded relief and mobile
  mapping. The CKAN index layers map `dsm1gridtif` to 01, `dsm2gridtif` to 02 and `gridtif` (DEM) to 03. Under
  `Grid/TIFF/08/`: eleven map blocks (KD, KE, KF, LD, LE, LF, MD, ME, MF, ND, NE). Counts: DEM 37 929 keys, 36.00 GB;
  DSM1 37 929 keys, 50.41 GB.
- **Which folder is the ground model** (rechecked): sheet 08KD3949 from folders 01 and 03 compared: both EPSG:6676,
  763 × 600 px at 0.5 m; 01 minus 03 has a median of +15.97 m (p5 6.62, p95 21.88), 96.2 % above +1 m, none below
  −0.1 m. So **03 is the ground model** and 01 a surface model. The catalogue record says: DSM1 = lidar classes 1
  and 9 (surface with pylons and power lines), DSM2 = class 1 (surface), DEM = ground. (A sheet from folder 01,
  08KD1649, 2215–2480 m, was first read as a DTM; it is a DSM1 sheet.)
- **Test at Mizugaki, sheet 08KD3949** (tested live; rechecked: 953 369 B): the computed sheet code matched the
  index; the DEM ZIP holds one 1.8 MB GeoTIFF, EPSG:6676, 763 × 600 px (the sheet is clipped at the prefecture
  border), 0.5 m, nodata 1.7e38, 1429–1544 m, float values (20 % on whole cm), maximum slope 80.6°; DSM1 on the same
  sheet 88.7°. Command: `curl -A "$UA" -o d.zip
  https://japan-pointcloud.s3.ap-northeast-1.amazonaws.com/Yamanashi/2024/03/LP/Grid/TIFF/08/KD/39/08KD3949.zip`.
- **Fit**: the files are found by an S3 listing, as the built Shizuoka source does (`S3SheetSets`, zone VIII), and
  each is a ZIPped GeoTIFF per 1/500 sheet, as the built Tokyo source reads them; the DSM from folder 01. Effort S
  (one reading of the research; the other said Shizuoka-like, effort M: both parts exist in the code).
- **Orthophoto**: GSI's seamlessphoto, or the per-sheet orthophoto in the bucket.
- **Highline**: Mizugaki, Hōōzan, Kai-Komagatake, Shōsenkyō, the Fuji five lakes: very high. DEM1A covers these too,
  but under the Survey Act question.
- **Open**: the credit wording; the vertical datum (T.P. presumed, not stated). Tokyo's sheets sit in the same
  bucket too (`Tokyo/2023/01`, Grid TIFF, 13 347 files, 58.6 GB).

#### Forestry Agency (jp-rinya): medium
After the second pass: nine sources built from it (2026-11-27 and 2026-11-28), the files that answer counted; see the last section.
- **Terms** (tested live; rechecked): CKAN organisation `rinya`, eleven lidar datasets with licence id `ogl`; the
  notes of `owarinishimikawa_078`: 「本サイトのコンテンツには特段の記載が無い限り公共データ利用規約（第1.0版）（PDL1.0）
  が適用されています」 (https://www.digital.go.jp/resources/open_data/public_data_license_v1.0). The survey-use
  sentence quoted above was not in the part read at the recheck.
- **Test** (tested live) with `/vsicurl/` on `dem_06ne4_2025.tif` (Kitaise): EPSG:6674, 40 000 × 30 000, 0.5 m, 512
  blocks; a 500 × 500 m window at Gozaisho in 5.8 s, 785–1067 m, maximum slope 86.3°. Other headers: Inadani 08JC4
  EPSG:6676 tiled; Shōnai 10MB3 EPSG:6678 tiled; Kumamoto 02ID4 and the 2020 rains 02JC4 EPSG:6670, one-row strips.
- **Tile** (tested live; rechecked: 200, 76 593 B, image/png, not decoded):
  `https://rinya-tiles.geospatial.jp/dem_081_2025/18/230408/103823.png`: 0.49 m/px, cm values, maximum slope 75.4°;
  z19 404. Recheck notes: GeoTIFF in EPSG:6675 for that dataset, tiles z8–18, Terrain-RGB as
  h = −10000 + (R·256² + G·256 + B)·0.1.
- **Fit**: windows of the tiled files (an index from the CKAN resources or each dataset's index GeoPackage,
  `FileBlocks`-like); own hosting for the strip files; or one XYZ GSI-PNG driver, which would also serve Tottori and
  DEM1A. Effort M. Coverage is a patchwork, mostly under DEM1A already: the gain is the licence and 0.5 m.
- **Watch**: a project of 2026 unifies the prefectures' forestry lidar and publishes it on the same organisation
  page (according to a search summary of tender PDFs).

#### Nagano, Kanagawa, Toyama: medium
After the second pass: Kanagawa built as `kanagawa` (2026-11-27); Nagano's second set, Toyama's coverage, both not built; see the last section.
- **Nagano** (`jp-20`; read on a page: https://www.geospatial.jp/ckan/dataset/nagano-dem, CC BY): the Saku ZIP's
  central directory, read by Range, lists 1 851 GeoTIFF members (Deflate) in 3.76 GB; member `08KE3432_2013.tif`
  fetched by Range (2.07 MB): 2000 × 1500, transform (0.5, 17000, −10500), nodata −9999, 1978–2212 m, all values on
  whole decimetres, maximum slope 75.8° (tested live). Twelve survey polygons of 2013–14 (forest areas); the index's
  matsumoto entry points to the kiso ZIP (an error in the index). **Ogawayama lies outside.** Fit: `ZipMemberTiles`
  (as Saarland), effort M.
- **Kanagawa** (`jp-14`, CC BY 4.0): the vector-tile index `gic-kanagawa/div/2019/Vectortile2025/grimesh` at z14 at
  Makuiwa listed 12 sheets; `09NC1242.zip` is 939 kB with `09nc1242_0.5g.csv` (header: 2019 survey, 2000 × 1500,
  0.5 m, zone 9, box) and a `.lem` body (5-digit integers in 0.1 m after a 10-character row prefix); the bucket
  `kanagawa-pointcloud` lists folders 2019, 2020, 2021, 2022, 2024 (tested live). Fit: a new text reader like
  Shizuoka's, effort M. Highline: Yugawara Makuiwa, Tanzawa, Hakone.
- **Toyama** (`jp-16`): the terms PDF (tested live) allows free reuse including commercial use, credit
  「出典：富山県森林資源データ（yyyy 年計測）」, edited data marked as edited, 「CC BY に従うことでも利用することができます」;
  gd.zip has 598 members (quadrant TIFF and TFW, Deflate). Fit: `ZipMemberTiles`, effort M. Open: does it reach the
  alpine national park (Tsurugi, Tateyama)? DEM1A is only 69 % valid at Tsurugi.

#### Hyogo (jp-28): medium, own hosting only
After the second pass: 172 GB at 0.5 m, not about 275; not built; see the last section.
- Terms (read on a page, a PDF): Hyogo's open data terms, CC BY 4.0 unless stated otherwise, credit
  「出典：[title]、兵庫県」.
- Counts (tested live): 0.5 m DEM text in 2021: 523 ZIPs, 96.9 GB; 2022: 797 ZIPs, 172 GB; 2025: 31 ZIPs, 6 GB.
  `05LE23.zip` holds six text members (1/1250 sheets, up to 86 MB unzipped; ZIPs of 40–260 MB). The 1 m ZIPs come
  from CKAN (302 to S3). Terrain-RGB at 35.30 N 134.60 E, z18: 0.49 m/px, maximum slope 87.9°; at Rokko z14–18 the
  tiles are blank or 403.
- Fit: text grids in large ZIPs, so own hosting (the stricter of the two readings: "own hosting only"); or the
  Terrain-RGB tiles (0.1 m, Web Mercator) where they are not blank. Effort L.

#### The others: low
After the second pass: Kyoto's size, Ehime's coverage at Sadamisaki, Shimane's grid, and why none of these is built; see the last section.
- **Kochi** (`jp-39`): `dem_04gd3.tif` 40 000 × 30 000, EPSG:6672, DEFLATE, row strips; Terrain-RGB z18 200 at
  Ashizuri (tested live).
- **Tottori** (`jp-31`): `dem_05lc3.zip` has 52 members (Deflate, 48 MB each); the PNG tile at Uradome 200 (tested
  live). A GSI-PNG copy on source.coop (`wata909/tottori-dem05-csmap`, CC BY 4.0, decoded to 1462.9–1731.0 m at
  Daisen) is a university's and "not endorsed" by the prefecture: the prefecture's own ZIPs
  (`s3://gsic-opendata/local-gov/tottori/...`) are the source.
- **Ehime** (`jp-38`): the licence PDF read; the Matsuyama ZIP uses method 9 (Deflate64). **Kyoto** (`jp-26`): the
  terms PDF read (PDL1.0). **Tochigi** (`jp-09`): layout not read.
- **Gifu** (`jp-21`, medium): a 0.5 m grid open since 2025-09-01 (a press release: 「誰でもいつでもデータの利用が可能」);
  `gis-gifu.jp/gifu/Map?mid=7` ("標高データマップ") timed out twice: a person in a browser for the layout and the
  licence (contact: 森林保全課 治山係).
- **Hiroshima DoboX** (`jp-34`): CC BY 4.0, but the data host (CloudFront) is geo-blocked; ask the prefecture
  whether access from abroad is possible.
- **Hokkaido** (`jp-01`): 2 m DEMs from 28 small projects, CC BY; low value. **Shimane**: river strips and a 95 GB
  text grid; low.
- Not done: DEM1A at Makuiwa, Ehime's coverage at Sadamisaki, the members of Kyoto's ZIPs, Tochigi's layout, the
  Oki islands; prefectures' own portals outside G-Spatial were not searched one by one.
- Nothing found (G-Spatial CKAN searches for DEM, 点群, 航空レーザ, 標高, CS立体図, DSM, 0.5m and the prefecture names;
  guessed `gic-<pref>` buckets; one web search each): Osaka (only Osaka city's LAS of small districts, the Expo site,
  castles), Okinawa, Kagoshima, Kumamoto (prefecture), Fukuoka, Miyazaki, Wakayama, Gunma, Niigata.

#### GSI's DEM1A at the tested places
Present (z17, tested live) at Mizugaki, Ogawayama, Gozaisho, Rokko, Uradome, Ashizuri, Iya, Komagatake, Aso and
Kasagiyama; 69 % at Tsurugi; absent (404) at Hieizan (Nobeoka), Sadamisaki and a point at Sosogi on Noto. The
national row `jp` was not researched again (the Survey Act question waits on an answer).

### East and Southeast Asia outside Japan
- **Hong Kong** (`hk`): changed against the first pass's note, built already. The CSDI index
  `https://portal.csdi.gov.hk/csdi-webpage/file-api?dataset_id=cedd_rcd_1629267205233_87895&format=geojson&layer_name=DTM_2020`
  (2.1 MB, tested live) lists 3 253 sheets with direct `https://bulkdata.csdi.gov.hk/cedd/lidar/2020dtm/<sheet>.zip`
  URLs (HEAD of one 200, 5.7 MB; metadata modified 2026-11-04): the path the built source `hong_kong` uses. Nothing
  more tested.
- **Taiwan** (`tw`, as on 2026-10-31; new row `tw-hua`): data.gov.tw's 20 m DTM (licence OGDL v1, modified
  2026-02-25) and its 2025 edition still point every ZIP at TGOS, which answered 403 again; dtm.moi.gov.tw still
  says 1 m and 5 m are restricted (tested live). New: OpenTopography's **TW18_Carr**, "Bedrock River Channels of the
  Taiwan Central Range, 2018–2020" (Carr and DiBiase, CC BY 4.0, doi 10.5069/G9154F8F, read on a page): UAV
  structure-from-motion point clouds of river corridors, 10.39 km², 6.32 billion points, **no ground class** (a
  surface with vegetation), heights on the WGS 84 ellipsoid. The S3 store answers anonymous listing (tested live:
  447 LAZ tiles of 200 m, 52.6 GB; one header: LAS 1.2, 649 points/m², z 85.9–188.5 m); about 25 GB lie in Taroko
  (Swallow Grotto, Jiuqudong, Tianxiang reaches, place names read from the coordinates). The strips follow the
  riverbed: the gorge rims are likely outside. Own hosting with point-cloud gridding (a new dependency), effort L,
  priority low.
- **South Korea** (`kr`, as on 2026-10-31): NGII's map site 400, V-World 502, Seoul's open data 0 hits for 수치표고;
  the national-park DEM on data.go.kr (15003715) is made from ASTER GDEM: no gain.
- **Indonesia** (`id`, changed, worse): the Ina-Geoportal's bundle now sets the API base `/v3/` and a Cloudflare
  Turnstile site key; `/auth/signin` posts `{email, password, token}` (tested live). Whether the server enforces the
  token was not tested (no sign-in tried), but a script with a registered account probably could not sign in. No
  DEM licence found. Priority low to none.
- **Philippines** (`ph`, as on 2026-10-31, plus an orthophoto): LiPAD still shows "under maintenance"; its coverage
  WMS (`lipad-geoserver`) answered 502, so Phil-LiDAR's coverage of Wawa, Cantabaco, El Nido, Coron and Atimonan is
  still unknown; Taal's S3 DTM answers (Last-Modified 2020-01-24). New: NAMRIA's orthophoto XYZ
  `https://basemapserver.geoportal.gov.ph/tiles/v2/Orthoimage/{z}/{x}/{y}.png`, z17 and z18 200 at Wawa Gorge (a clear
  aerial image, partly blank outside its footprint), z19 404; terms not found.
- **Malaysia** (`my`, as on 2026-10-31): archive.data.gov.my timed out twice; data.gov.my lists 365 statistical
  entries, none on elevation. The archived JUPEM listings link CKAN datastore dumps, which are tables: most likely
  sheet lists, not rasters (an inference).
- **Singapore, Thailand, Vietnam, Mongolia, Macau, Cambodia, Myanmar, Brunei, Timor-Leste** (as on 2026-10-31):
  data.gov.sg's API ignores the query (the channel did not work); data.go.th 403 and `dev.data.go.th` a certificate
  for another name; GISTDA's CKAN has no DTM; Mongolia's ALAMGaC "Open Spatial Data" page could not be read beyond
  its navigation; OpenTopography boxes for all sixteen countries found only global rasters and research patches.
- **Laos** (new row `la-lp`): a World Bank drone DTM of Luang Prabang (2021, 0.30 m, ODbL, one 1 GB untiled
  GeoTIFF of 9.4 × 7.4 km, tested live by `/vsicurl/`); no highline value, own hosting only, not recommended.
- Rejected leads: a 1 m drone DTM of Carigara (Philippines), Sabah forest lidar (Malaysia), Kalimantan forest lidar
  and a 100 m peat DTM (Indonesia): no highline value (according to search summaries).

### South, Central and West Asia
- **Nepal** (`np`, as on 2026-10-31): the national geoportal timed out; new on OpenTopography: Melamchi valley
  2014–2024 and three western Nepal fault surveys (research patches); HDX: SRTM only. NepalDTM: see the models below.
- **India** (`in`, as on 2026-10-31): the Bhoonidhi brochure of 2025 (read on a page): "30m posting Carto DSM
  product: Open For Indian Government Entities (GE), Priced for Non-Government Entities (NGE)", 10 m and 2.5 m priced;
  DST's foreign-entity terms: finer data "shall not be exported" and must be stored in India. KGIS Karnataka (the
  only state portal with downloads) timed out. Hampi, Badami, the Sahyadri: nothing.
- **Sri Lanka** (`lk`, as on 2026-10-31): a JICA lidar of 2015–16 and 1, 2 and 5 m DEMs "for limited areas" on sale
  (according to search summaries).
- **Israel** (`il`): data.gov.il's API now answers our client (117 datasets of the mapping centre, no elevation);
  govmap.gov.il 403; no evidence that the 2025 GovMap 3D release happened (searches in Hebrew and English).
- **Turkey** (`tr`): HGM, İBB, the ministry's open data API and Antalya's portal timed out; İzmir's and Bursa's CKAN
  portals hold nothing on elevation (tested live); Şeffaf Ankara behind a Cloudflare challenge.
- **Kyrgyzstan** (`kg`): kyrgyzmap.kg now redirects to www, which times out. **Kazakhstan** (`kz`): the three
  hostnames tried were guesses; the real NSDI portal was not identified. **Oman** (`om`): the NSA geoportal now
  answers 502 (before: a firewall refusal). **Saudi Arabia** (`sa`): still refused. **Iran** (`ir`): the SDI now
  answers 200 (a front page with no service links; not explored, sanctions). **UAE** (`ae`): first-pass hosts time
  out or have no DNS. All as on 2026-10-31.
- **Research patches on Zenodo** (tested live): Khumbu Pléiades 4 m (CC BY 4.0, striped, no overviews; HMA covers
  it), Chamoli UAV lidar (CC BY 4.0, but India's rules make hosting abroad doubtful), Chamoli and Langtang 2 m Maxar
  composites (CC BY-NC 4.0), Cappadocia mobile lidar of four churches (not terrain). Priority none.
- Nothing found (OpenTopography, HDX, Zenodo, ArcGIS Online, web searches): Pakistan, Bangladesh, Jordan (Wadi Rum
  and Petra; a Jordan Valley lidar is unpublished, according to a search summary), Lebanon, Iraq with Kurdistan,
  Tajikistan, Uzbekistan, Turkmenistan (their mountains are in HMA), Afghanistan, Bhutan. Not tried: PANGAEA, Arabic
  and Russian searches, the registries per country. Russia was not researched.

### Global and regional models
Researched by channel for Asia, Africa and South America. South America's and Africa's notes point here.

- **GEM-15** (`gem15`, Google Elevation Models at 15 m; continent World; low): terms (read on a page:
  https://developers.google.com/earth-engine/datasets/catalog/projects_climate-and-sustainability_assets_gem-15_v1):
  CC BY 4.0, credit "This dataset is produced by Google", "Experimental (under review)", citation Batchu et al.
  2026 (EarthArXiv doi 10.31223/X55N75); the STAC collection says `"license": "CC-BY-4.0"`; no key, no limits
  published. A licence gain over FABDEM's CC BY-NC-SA. Data: stereo imagery to 2024 (63 % Pléiades Neo); the DSM is
  the mean of a 2.5 m native DSM per 15 m cell (with p5, p50, p95, std bands), the DTM predicted by deep learning at
  1 m and aggregated; heights on EGM96; 60° S–84° N without Russia, China, Mongolia, Greenland, Antarctica, India
  offset on purpose; water plus 9 m, snow, salt pans, low texture and pixels more than 50 m off GLO-30 are no data.
  Access (tested live; rechecked: the catalogue exists): `https://storage.googleapis.com/climate-and-sustainability/gem-15/stac/catalog.json`,
  one item per 1° cell; files `.../gem-15/<lat10>_<lon10>/w<lon>s<lat>/{dtm,dsm}/zall/mosaic.tif` (an `m` prefix
  for negatives), COGs in the cell's UTM zone, float32 with NaN, deflate, 512 px blocks, overviews, pixel edges on
  multiples of 15 m; DTM about 40 MB, DSM about 200 MB per cell. **Voids on walls** (tested live, 500 m windows):

  | Place | No data, all | No data, slope over 40° | No data, slope under 15° | Pixels steep / flat |
  | --- | --- | --- | --- | --- |
  | Todra | 61 % | 77 % | 66 % | 640 / 32 |
  | Table Mountain | 51 % | 60 % | 26 % | 806 / 19 |
  | Pão de Açúcar | 20 % | 40 % | 10 % | 363 / 79 |
  | Ala Archa | 29 % | 23 % | 23 % | 449 / 13 |

  The flat samples are tiny; the windows at Hombori, Tsaranoro, Jebel Rum and Ella missed the walls. The DTM and DSM
  share one mask, likely from the 50 m rule. The DTM cuts domes (Pão de Açúcar: 242 m against 361 m in the DSM, the
  summit about 396 m); at Todra its median difference from GLO-30 is 127 m (the DSM's 2.8 m). Fit: windows of COGs per
  cell, voids filled from GLO-30 after shifting EGM96 to EGM2008; effort M; no orthophoto. A CC BY 15 m filler at
  best; others see the same voids (Mapterhorn issue #368, read on a page). Not rechecked: the licence field, the void
  shares.
- **High Mountain Asia 8 m** (`hma`, low, recheck): NASA's catalogue (CMR UseConstraints, tested live) asks to cite
  NSIDC and "follow the DigitalGlobe copyright and NGA NextView license guidance ... for proper attribution and
  sharing of all image data" (whether this is new since 2026-10-31 is not known); still Earthdata login only (GET
  302 to URS); a public S3 prefix is listed but the tiles are on the protected one; heights ellipsoidal (read on a
  page, Mapterhorn PR #192, "very fragmented" coverage); a third-party processed copy on Hugging Face
  (`varjas/mapterhorn`, `hma8/`) has unclear terms, so it is no path. Open: the file layout, the voids.
- **NepalDTM v2.1** (`np-nepaldtm`, low): Zenodo 24483836, published 2026-11-23, CC BY 4.0 (code MIT), credit "Paudel,
  A. (2026). NepalDTM v2.1 (data). Zenodo. https://doi.org/10.5281/zenodo.24483836". 324 UTM tiles of 24 km
  (EPSG:32645): an 8 m DTM (the DSM minus a predicted vegetation residual), a DSM and an aux band (source and
  expected error); EGM2008; float32 LERC and deflate. Validation (read on a page): RMSE 5.12 m overall, 20.5 m on
  slopes of 40° and more; stereo from the HMA strips covers 39 %, the rest is shifted GLO-30. Access (tested live):
  stored ZIPs (DTM 5.47 GB, DSM 4.39 GB, aux 3.0 GB) whose central directory lists 324 members; a window at
  85.272 E 27.625 N gave 1550–1805 m. Fit: an own copy (about 13 GB) or `ZipMemberTiles` (`/vsizip//vsicurl/` would
  bypass `sources.net`); mask the filled cells with the aux band. Risks: one author, a fresh version, the NextView
  terms upstream, little gain on walls.
- **EarthDEM** (unchanged): PGC's public STAC strips (`earthdem-strips-s2s041-2m`) cover only −93.5…−73.1 E,
  39.8…52.0 N (tested live); the October 2025 release (more than half of non-polar land) goes only to US federal
  users under NGA's licence (read on a page: https://www.pgc.umn.edu/data/earthdem), with no public-release plan.
- **ANADEM** (`anadem`, South America, low): "Use License : CC BY 4.0", 30 m, ANA and UFRGS (tested live,
  https://portal.opentopography.org/raster?opentopoID=OTSDEM.082025.4674.1). A filler option only.
- **One line each, none finer than 30 m and open**: TanDEM-X 12 m (science proposals; a 2017–2020 DEM via the
  science system "from early 2026", according to a search summary); EDEM (scientific use); AW3D 5 m (commercial;
  AW3D30 no gain); Copernicus EEA-10 (Europe and eligible users; no public GLO-10, according to a search summary);
  FathomDEM (30 m, CC BY-NC-SA 4.0, Zenodo 14523356); GEDTM30 (30 m, CC BY 4.0, Zenodo 15490367); DeltaDTM (30 m,
  CC BY 4.0, according to a search summary). No other open model finer than 30 m was found in the catalogues
  scanned.
- **NASA and USGS lidar**: G-LiHT's DTM and DSM have 0 granules in South America (tested live); Sustainable
  Landscapes Brazil is LAZ of 1 km² forest tiles behind a login (no-go); Afghanistan has no public lidar.
- **Channels with nothing more** (tested live unless marked): Mapterhorn's source tree (155 folders, unchanged
  since 2026-11-05; in these continents Rwanda, an ASTER-based Israel, a 20 m set, Japan and the French overseas;
  its EXCLUDED list names Hong Kong, the Azores and Lithuania); Esri's World Elevation sources table and extents
  (only Hong Kong 0.5 m, Japan's 5 and 10 m, and commercial WorldDEM4Ortho and Precision3D); OpenTopography over
  Africa, Asia and South America (195 entries, all research patches: fault scarps, volcanoes, dunes, landslides; new
  since 2026-10-31 only the Guemassa fault; its catalogue JSON carries no licence field); the AWS registry (no Taal
  or Espírito Santo entries), Planetary Computer (140 collections), Google Earth Engine and its community catalogue,
  source.coop (the Japanese items, otherwise demos), tilezen/joerd, viewfinderpanoramas, OpenDEM, Wikipedia's
  "National lidar dataset", the awesome lists; GeoNadir, Flai, AfriSAR, canopy models (no-go); Zenodo, PANGAEA,
  Figshare and Dryad (research patches only; Langtang's sets CC BY-NC); HDX (OCHA's SRTM copies), energydata.info
  (Sri Lanka only), Digital Earth Africa (30 and 90 m), RCMRD (SRTM), OpenAerialMap (no surface model found; a weak
  title search), Open Cities Africa (imagery; a DSM named only for São Tomé and Príncipe, according to a search
  summary). Not tried: the JRC and UN-GGIM inventories of national lidar, Ramani Huria, the drone programmes of
  Freetown, Kampala, Monrovia, Accra and Niamey, the GFDRR page behind opendri.org.

### For a person in a browser or by mail (Asia)
- **Gifu**: `gis-gifu.jp` times out; the 0.5 m grid's layout and licence.
- **Hiroshima DoboX**: geo-blocked; access from abroad.
- **Yamanashi**: the credit wording (the prefecture's 新事業チャレンジ推進課). **Toyama**: the index PNG for
  Tsurugi and Tateyama. (Since: Toyama's answered; Yamanashi credited with the dataset's title and owner; see the
  last section.)
- **Taiwan, TGOS** (403 to scripts): whether foreign automated download of the 20 m ZIPs is allowed (the dataset's
  contact). **South Korea, V-World** (502): a DEM or terrain API and its key terms.
- **Thailand, data.go.th** (403): the RTSD lidar listings. **Malaysia, archive.data.gov.my**: the JUPEM DTM and DSM
  of 2016, rasters or sheet lists?
- **Philippines**: LiPAD's coverage at Wawa, Cantabaco, El Nido and Coron; UP TCAGP for the final Taal licence.
  **Indonesia, BIG**: DEMNAS terms and a download without the captcha.
- **Mongolia, ALAMGaC**: the "Open Spatial Data" list. **KGIS Karnataka**: a DEM of Hampi and Badami (India's rules
  likely exclude foreigners). **Şeffaf Ankara**: any elevation data.
- **NSIDC, High Mountain Asia**: the file layout and on-demand reads by a public site under the NextView guidance (a
  login test, the user's decision). **The World Bank data catalogue** (API 429): drone DTMs in the region.

## After the second pass: what the builds found (2026-11-26 to 2026-11-28)

The second pass's Japanese rows were checked again on 2026-11-26 (the files, sizes and terms of each set, and a sweep
of all 47 prefectures), and twelve sources were built between 2026-11-26 and 2026-11-28, eleven of them from these
rows and Miyagi's from that check. How each is built is in the roadmap
([New data sources](../roadmap.md#new-data-sources)); this section says only what changed against the second pass. The rows in [sources.json](sources.json) carry the same as dated clauses; Miyagi (`jp-04`) and
Kanazawa city (`jp-17-kanazawa`) are new rows.

### Built since the second pass
- **Yamanashi** (`jp-19`) as `yamanashi` (2026-11-26): the terrain from folder `03`, the surface model DSM2 from
  folder `02` (without wires, the user's choice), not folder `01` as the second pass proposed. It is credited with the
  dataset's title and owner under CC BY 4.0: no document prescribes a wording.
- **Kanagawa** (`jp-14`) as `kanagawa` (2026-11-27): the MESH grids of 2019–2024 (7.99 GB in 3 282 sheets), the
  newest folder first, terrain only; the surface model exists for 2022's area only and is not built.
- **Miyagi** (`jp-04`, new) as `miyagi` (2026-11-27): the prefecture's 1 m grid (CC BY 4.0, labelled 2023) from the
  bucket `gic-miyagi`, which denies listing, so its 9 570 sheets come from the portal's index; the mountainous west
  whole, much of the eastern lowlands and the coast without a grid.
- **The Forestry Agency's tiled areas** (`jp-rinya`), one source per prefecture (the user, 2026-11-27), read in
  windows of the quarter files, terrain only, built on 2026-11-27 and 2026-11-28:

  | Source | What it reads of `jp-rinya` |
  | --- | --- |
  | `mie` | the Kitaise forest planning area (081) |
  | `yamagata` | the Shōnai forest planning area (028) |
  | `nagano` | the Inadani forest planning area (067) |
  | `hiroshima`, `okayama` | the survey after the July 2018 rains (h30), by prefecture |
  | `ishikawa` | the survey after the Noto earthquake of 2024 (r6), its zone VII files |
  | `toyama` | r6's zone VII files again, for Toyama's land along Ishikawa's border |
  | `niigata` | r6's 11 files of zone VIII: Nagaoka and the hills around it (the second pass found no grid of Niigata's own) |
  | `tokushima` | Tokushima's own record (the Naka-Kaifugawa area, 117: all 10 files) and Yoshinokawa's (116) two files that answer (04GE4: Iya; 04GG1) |

- Names that mislead: `toyama` and `nagano` are built on the Agency's data; the two prefectures' own sets (rows
  `jp-16`, `jp-20`) are not built. `hiroshima` is built on the Agency's h30, not on Hiroshima's DoboX (`jp-34`). The
  row `jp-31` holds Tottori Prefecture's own set, which is not the Agency's survey of 2018.
- Where no data of Miyagi's or of the Agency's sources lie within 2 km of a search's centre, the 30 m source takes
  over.

### Not built, and why
- **Aichi** (both areas: Owari-nishimikawa, 078, whose files can be read, and Higashimikawa, 079) and **Oita** (143):
  held until the provider's files answer again (the user, 2026-11-27). All 18 of Higashimikawa's files and all 8 of
  Oita's answered HTTP 500 on 2026-11-26; Oita's file answered 403 on 2026-11-28.
- **Yoshinokawa's other 14 files** (HTTP 500 on 2026-11-26 and 2026-11-28): `tokushima` reads 12 files; the 30 m source
  covers the rest.
- **Tottori's part of the Agency's survey of 2018** (h30): dropped (the user, 2026-11-28) once measured: its data stop
  at Okayama's border. **Hyogo's part** of h30 (15.1 km² of cells) is left out too (the user, 2026-11-28).
- **The sets that would work only as a hosted copy**: the Agency's two Kumamoto surveys (h28 and r2, one-row strips),
  Kochi and Tochigi (one-row strips), Ehime (Deflate64 ZIPs) and Hokkaido (project patches; its terms not read): none
  is built until the provider approves a hosted copy (the user, 2026-11-27).
- **The prefectures' archive sets**, which need a reader of sheets inside large archives: Kyoto (`jp-26`), Tottori
  (`jp-31`), Toyama (`jp-16`), both Nagano sets (`jp-20`) and Hyogo (`jp-28`): dropped for now (the user,
  2026-11-27).
- **GSI's national DEM1A** (`jp`): its use rests on an approval under the Survey Act, not on a licence; none asked.
- **Gifu** (`jp-21`): `gis-gifu.jp` timed out again (2026-11-26); the record's terms were not read.
- **Hiroshima's DoboX** (`jp-34`): its data host is geo-blocked from abroad.
- **Kanazawa city** (`jp-17-kanazawa`, new: a 0.5 m DTM of the city's forests, 46 sheets, 1.34 GB) and **Shimane's
  road corridors**: to be built last (the user, 2026-11-27).

### Corrections of the second pass (read 2026-11-26)
- **The Survey Act.** The second pass wrote that the licences "all allow redistribution, commercial use and a public
  site" and that the Act's notes apply only when the data are used for surveying. Article 43 of the Act, read since:
  「公共測量の測量成果のうち図表等を測量の用に供し、刊行し、又は電磁的方法であつて国土交通省令で定めるものにより不特定多数の者が
  提供を受けることができる状態に置く措置をとるために複製しようとする者は、あらかじめ、当該測量成果を得た測量計画機関の承認を得なけ
  ればならない。」. In short: a copy of a public survey's results (its maps, tables and the like) that the public can
  receive over a network, a web page included (the ordinance's Article 4), is made only with the prior approval of
  the body that planned that survey. The licences settle copyright; this approval is a separate matter. The
  project's reading: the built sources fetch the files on demand into the cache; a copy hosted on the project's data
  server would need such approvals, and none has been asked for (2026-11-28). Still open: whether the terrain the
  public site itself sends to browsers (the 3D view's terrain patches, the lines' height profiles) needs an
  approval; the builds go on and the question is to go into the requests to the providers (the user, 2026-11-27);
  none is sent yet (2026-11-28). Toyama's second terms document requires an approval by the governor (its form 9)
  for copying the survey's results, and Nagano's record of 2021–22 the prefecture's consent for redistributing
  processed data.
- **Kyoto** (`jp-26`): 12 ZIPs (seven more than the five on CKAN, in the bucket `gic-kyoto`), 39.55 GB, not about 8;
  the members are 6 660 quadrant GeoTIFFs of 1000 × 750 m.
- **Hyogo** (`jp-28`): the folder `2022` holds all 523 sheets of `2021` (374 identical, 149 larger), so the 0.5 m DEM
  is 172 GB (797 ZIPs, 11 084 members of 1000 × 750 m), not 97 + 172 + 6 GB; the folder `2025` (31 ZIPs) is linked
  from no record. Rokko is full in the files (05OG6121: 100 % valid, maximum slope 83.4°) though blank in the tiles.
  The 0.5 m set joins surveys of the Rokko Sabo Office, Himeji and Sayo, which the terms' clause on third parties does
  not mark as cleared.
- **Toyama** (`jp-16`): the alpine east is not covered (Tsurugi, Tateyama and the upper Kurobe: the second pass's open
  question); 17 ZIPs, 3 808 sheets, 17.65 GB.
- **Nagano** (`jp-20`): a second set, R3-4 50cmDEM (record `r3-4-50cmdem`, organisation `nagano-rinsei`, lidar of the
  prefecture's sabo division of FY2021–22): 88 ZIPs, 75.15 GB, members of 3000 × 2500 m, licence cc-by with the
  consent clause above; it reaches Ogawayama (data to 35.900 N), which the set of 2013–14 does not. That set: 12 ZIPs,
  14 288 members, 35.44 GB, private forest only; the Saku ZIP has 1 850 GeoTIFF members (not 1 851), and member
  `08KE3432_2013` reads 1978.30–2220.10 m (not 1978–2212). The Agency's Inadani and the set of 2013 come from the
  same survey contracts of 2013, processed differently.
- **The Forestry Agency** (`jp-rinya`): the lidar records are 12, not the eleven the second pass counted:
  kitaise, inatani, owarinishimikawa, higashimikawa, yoshinokawa, tokushima, syounai and oita, and the surveys h28
  (Kumamoto 2016), h30, r2 (the July 2020 rains) and r6. They hold 280 DEM files, 123.2 GB, of which 40 (9.7 GB)
  answered HTTP 500. Of the 240 that answer, h28's and r2's 58 files (41.30 GB) are one-row strips; the other 182
  (72.21 GB) are tiled at 512 px, but for nine small edge files in strips. The important-notes PDF holds the survey-use sentence the recheck had not
  found (an approval under Articles 43 or 44 when the DEM is used for surveying or map making). The tile at Gozaisho
  decodes with GSI's PNG formula (0.01 m); the notes' formula is the Terrain-RGB layer's. Kitaise's files are in
  EPSG:6674 (its notes say 6675). The Agency's unification of FY2025 delivered its own planning areas and four
  disaster surveys only: no prefecture's DEM was under `rinya` on 2026-11-26.
- **Ehime** (`jp-38`): Sadamisaki is covered (sheet 04IA65); the 404 there was GSI's DEM1A. 19 ZIPs, 49.14 GB.
  **Kochi** (`jp-39`): 48 files, 88.96 GB; **Tochigi** (`jp-09`): 28 files, 48.49 GB.
- **Shimane** (no row): the grid is road disaster-inspection lidar of 2017, not sabo: 1/1000 sheets of zone III (800 ×
  600 m), 95.19 GB at 0.5 m in 6 541 ZIPs; rows flagged −1111 lie outside the corridor yet carry heights; PDL1.0 with
  the survey-use sentence, and GSI approval sentences to show.
- **Hokkaido** (`jp-01`): about 37 of about 55 records hold a raster DEM, mostly 1 m (Rausu 0.5 m), in JGD2000; the
  portal's links lead to removed pages.
- **Gifu** (`jp-21`): the prefecture's own catalogue lists original, ground and grid data on `gis-gifu.jp` under the
  record `c11519-005` (licence field cc-by).
- **Found in the sweep of the 47 prefectures** (no row, as the second pass's point-cloud sets): Osaka (ground points as
  text, 48.6 GB, CC BY; no grid), Nagasaki (LAS of the whole prefecture, CC BY 4.0), Wakayama (points over about 65 %
  of the prefecture; its platform refuses scripts) and the Noto ground points (non-commercial). The buckets
  `gic-yamagata`, `gic-saitama`, `gic-ishikawa`, `gic-osaka` and `gic-okayama` exist but do not list; no record points
  at `gic-osaka` or `gic-okayama` yet.
