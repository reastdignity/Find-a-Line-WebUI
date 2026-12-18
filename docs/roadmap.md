# Roadmap

Planned features and the decisions already made for them. Nothing here is implemented yet.

1. **Several points at once**: lines from several places shown together on one map.
2. **Irregular search areas**: e.g. the whole coast of Malta within 100 m of the shore, or a polygon drawn on the map.
3. **Running searches from the browser**: no terminal needed, built so it can later become a public website.
4. **Cache layout and updates**: versions and metadata for cached data, updating it when the services publish new data, a local OpenStreetMap copy.

## Decisions
| Topic | Decision |
| --- | --- |
| Several points | `--point LAT,LON[,NAME]`, repeatable; every point is a separate run. Every map can also show the lines of other saved runs. |
| Telling runs apart on the map | Only the search areas (circles/polygons) get a colour per run; lines look the same as today. |
| Area sources | Band along the sea coast, band around OSM cliffs, GeoJSON/KML/GPX file, OSM object by name (Nominatim), polygon drawn on the map. |
| What the area limits | Anchors only: both anchors must be inside the area, the webbing may pass outside it (e.g. over a bay wider than the band). |
| Large areas | One run and one map per area, computed tile by tile inside; an interrupted run resumes from the last finished tile while its area's outline, the obstacle rule and the program's results version are as they were (docs/command-line.md, the `progress.json` row). |
| Web application | FastAPI + job queue + separate worker (option A below). |
| Result viewer | A static viewer (JS/CSS + per-run JSON data) replaces the folium-generated `map.html` in stage 3. |
| Public hosting (stage 4, 2026-10-27; changed 2026-10-29) | A VPS with Ubuntu 26.04 LTS that runs nothing else on the web; nginx, certbot and fail2ban from Ubuntu's packages on the host (not in compose: the reviewed nginx configuration carries over, nginx sees the visitors' own addresses, fail2ban bans on the host, the packages get Ubuntu's security updates), the web service on `127.0.0.1:8765` only. IPv4 only at first (no AAAA record). Replaces the home server behind SWAG (decided 2026-10-27) and the Caddyfile planned for deployments without it (Caddy would need a plugin build for rate limits and has no connection limit). The local mode (`start.bat`, no sign-in, 127.0.0.1) stays as it is. |
| Accounts (stage 4) | OAuth with GitHub, Google and Microsoft (personal accounts: the `consumers` tenant, since 2026-11-01) through Authlib (not MSAL: synchronous, its own state and token cache, Microsoft only); a new account is `pending` until an admin approves it. An admin can lift the limits of a user (`users.unlimited`) without making them admin. |
| Storage (stage 4) | SQLite (WAL) and the local disk on one machine; no Postgres, Redis or object storage (only with a second machine; since 2026-11-15 a second machine, the home server, serves static data only: the project's data server, below). Schema versions with `PRAGMA user_version`; whether a change gets an automatic migration is decided per change. |
| Runs in public (stage 4) | Private to their owner, shared by an unguessable link (renewable, revocable); an admin can mark a run as a public demo. |
| What a share link opens (2026-11-26) | A share link's visitor, with no account, gets what a signed-in user's map gives, apart from saving. It computes the profile of any line of the run and uses Measure. It opens the 3D view with all of its tools; Esri and the ring are as for users. The token goes in the header `X-Findaline-Share`. Each link has its own rates, keyed by its run; the defaults are the users' values. The quick lane takes users' tasks first, and a link's waiting tasks have no cap: the polling cost under abuse is accepted, asked twice. The Share panel and the privacy page are unchanged. This reverses "not share links" of 2026-11-01 (3d-view.md). Demo runs' anonymous visitors and the owner's map.html get nothing new. |
| The place map's start and the area pickers (2026-11-26/27, map-start) | The place map opens at the view this browser kept last (every place map keeps its view at the end of a move), else at the browser's time zone's city at zoom 6 (a table built from tzdata into the page, no request), else at the whole world at zoom 2 (the user's D3, D4, D8-D11). "Named OSM area" and "Limit to" are pickers like "Go to a place": a lookup on Enter lists only areas (`/api/place` with `areas`, `osm.areas`), a pick puts the match's full name in the field and moves the map at once; a name typed and left is searched as typed and the map follows the estimate's outline once; no estimate while typing (D1, D2, D5, D6, D7, D12). The full name searched again found the picked object in 18 of 19 of Gate 0's picks (one cadastral area found the town of its name); the user kept the full name over an OSM id (D5b). D5 and D5b reopened on 2026-12-13 (pick-osm-id), the user's "The object's OSM id (Recommended)": the country and the island of Malta share the full name "Malta", so the island's pick found the country; a pick now sends the object's type and id beside its name (`osm:relation/7118334:Malta`), which the worker looks up (`osm.lookup`), the field and the title still show the name, and a name typed and left is searched as typed. Every lookup list lies under its field, and on a phone the form scrolls it above the keyboard (the user, 2026-11-28, after the iPhone check: mock-up v2's fixed list above the field stood apart from it once the form scrolled). The pickers' look: docs/DESIGN.md row 138. The user's words: `local/map-start-2026-11-26/` and `local/pick-osm-id-2026-12-13/`. |
| Japan's sources off the public site (2026-11-28) | The user: "Turn off japan sources on public side, till my permission to turn on"; the code stays. `sources.catalogue.HELD_COUNTRIES` ("jp") makes every Japanese source one of `HELD_SOURCES`: on the public site auto never chooses them (the global 30 m data in Japan, with the reason), the form offers them to administrators only and only administrators compute profiles and 3D views of their runs (the user's choices: admin-only, like `nasadem`); the coverage map (/coverage, the place map's layer, the README's GIF and docs/data.md's images) leaves Japan out and docs/data.md's East Asia image is out until they are on; the local app, the command line and the area download's rows keep them. Turning on: `.claude/rules/providers-japan.md`. |
| Orthophoto in public (stage 4) | Ordinary users get a cache limited per job; above the limit the map loads the orthophoto online. |
| Own code or library (stage 4) | Popular, maintained libraries first (table under "Stage 4"); the job queue and the Nominatim cache stay our own. |
| Own copies of data: the project's data server (2026-11-15, built 2026-11-16) | The tiles of the sources kept as own copies (Slovakia, Madeira and its islets, Valle d'Aosta) are served over HTTPS by a data server of the project on the user's home server behind its SWAG (`https://mirror.findaline.lukawski.org`, `deploy/mirror/`), to every installation, anonymous, within limits per address, and to the public site's worker, which keeps no local copy (U4); published from the PC with rclone over SFTP (`tools/mirror_publish.py`). Reverses "a public Hugging Face dataset only, no copy on the user's NAS (no maintenance, no load on the home uplink)" of 2026-10-25: the upkeep (the monthly item of docs/deployment.md, section 17) and the uplink's load (the limits, the user's U19 and U21) are accepted. The public site stays on a VPS that runs nothing else; the data server is not on it. [mirror-hosting/spec.md](mirror-hosting/spec.md). |
| Shore faces (2026-11-04) | Where the terrain model has no data on a sea cliff's face and the surface model has, the face takes the surface model's heights, reached from the terrain's data edge downwards (`FACE_TOLERANCE` 1.5 m), and the surface model's sea surface is the exact shoreline (A + C of the analysis; not a guessed slope, not FABDEM, not a new source); ships, moles and boulders stay at 0 m; such pixels are filled data, not water. |
| Monitoring (2026-10-31) | Telegraf (a container with the host's network) → VictoriaMetrics → Grafana (opened through an SSH tunnel only), alerts to ntfy, statistics kept without a time limit, aggregates only; users by country from the browser's time zone and from the searched areas; the area searched shown to each user and its total on the sign-in page ([monitoring.md](monitoring.md)). |
| Advice of a refusal for too many lines (2026-11-14) | The four refusals (`too_many_lines*`) name only the changes that apply to the refused search, at most four, in the measured order (no-fall zone and A-frames off, no-fall zone off, the formula instead of sag, anchor height difference 5 m or halved, A-frames off, anchor steepness +10°), then a smaller area or shorter lines; the highest point and the drop are no longer offered, a higher prominence is not offered (strong but blunt, not judged). Measured on 15 refused searches, each change alone (line-volume P4): ended within the limits / median lines kept: zone and A-frames off 9 / 8 %, zone off 7 / 17 %, formula 6 / 40 %, height difference 5 m 5 / 39 %, halved 5 / 52 %, A-frames off 4 / 54 %, steepness +10° 4 / 61 %, longest line halved 3 / 45 %, half the area 2 / 72 %, highest point 20 m and drop 20 m 1 each with 96-100 % kept. No heavy lane for now: no lane holds the goal case (one slot about 4.0 M lines of a circle, 1.3 M of a tiled area), the square rule does (built in the same task). When the refused search has the square rule off, the advice offers it first (`--same-line-square 5`; the user's closing answer of the line-volume task, 2026-11-14). |
| Country layer (2026-11-12) | The layer's profile is the `lead` profile (S 30-300 m at 1 m, M 300-1000 m at 2 m, L1 1000-2000 m at 3 m, L2 2000-5000 m at 5 m), chosen by the user after both profiles were counted on all of Slovakia (docs/performance.md, "Round 5", "The recount: two profiles of Slovakia"). Cube v2 is finished as planned. Slovakia's v2 cube is interim: correct for today's search, counted again when the line-volume task's rules land. No further country is counted (Czechia's first band included) until that task's anchor and identity decisions are made. |
| The highline layer for every user (2026-11-29) | The user: "Enable country precompute for other people on public server", read as opening the page `#layer` (the server still never counts countries). Every approved user of the public site opens it (pending accounts 403, visitors 401); `FINDALINE_LAYER=admins` keeps it for the administrators (default `users`, the user's "A setting, default open"); a user with limits within `LAYER_RATE` `240/minute;3000/hour`, chosen from the page's measured requests (docs/performance.md, "The layer's requests per user"); a cell's search over a user's limits (L2's 5 km, M and L1 at the coarsest level) opens as it is and the estimate names the limit (the form drops the band's options a user may not set, `source`, `water`, `coastline` and `fill_gaps`, so such a search takes the site's defaults there); Slovakia's interim cube shown without a note. Anonymous visitors stay O-08. |
| The same line: the square rule (2026-11-14) | `--same-line-square M` (off by default; the Advanced form's "One line per pair of anchor squares"): while the pair search runs, of all valid lines between the same two anchor squares one is kept: the one that needs the least rigging (no no-fall zone and no A-frames, then no A-frames), then the highest mean height, the longest, a fixed order of the anchors. The squares are M pixels wide and at least M metres (5: 5 m at 1 m, 10 m at 2 m), a lattice from (0, 0) of the grid's CRS; a kept line knows how many found lines it stands for (`stands_for`), the run how many were found; the line limit and the memory check count kept lines. The user's decisions at the line-volume task's gate 3 (G-01 a, G-02 a, G-03, G-14 a). Measured in the target rig (sag, fall zone 6 m, no-fall zone 5 m, A-frames 2 m; line-volume P3a): squares of 5 m keep 1.2-4.2 % of the lines of 1 m searches, and the goal case, the whole Gozo coast, finishes with 503 651 of 24 480 100 lines in 90 s and 2.9 GB (refused before); the price at 5 m is 3-7 % of the spots without a line of their own (each with a kept line within 8 m), a spot's best-clearance line dropped in 15-24 % of the spots (more when the mean height decides inside a pair) and 11-14 of 592 known highlines losing their match within tolerance (the truth check's first pass; its pass at the fall zone of 6 m with the rule on: 283 matched against 306, recall 16 % against 17 %, docs/truth-check.md "The square rule"). Open, specified and not built: the ranges of a kept line's copies (G-03 b, with the new store; measured and dropped on 2026-11-23, line volume's round 7), a second step after the grouping that respects the spot (2 m squares in the search, then 5 m with the spot: two thirds fewer emptied spots, does not fit the country count), the rule always on in the Basic form (G-11 a), an estimate before the search, the country layer's use of the rule (its count mode has a sink of its own: a running best per key and a merge of the tiles by key would do it; squares of 2, 5 and 10 m nest in the cube's 50 m cells). |
| Sag model's fall zone (2026-11-14) | 6 m by default (3 m before): the user's words at the line-volume task's gate 2, "set the default to 6m for sag and formula" (the formula already keeps 6 m below its limit, built in: unchanged; the no-fall zone at the ends, `--end-zone`, untouched). The task's measurement: with sag alone, 6 m keeps 3-35 % of the lines 3 m finds in its four cases, with a 5 m no-fall zone and 2 m A-frames 39-75 %. Stored sag requests of the web app without the value keep 3 m (migration 17 of jobs.sqlite); runs keep their own; Slovakia's cube was counted at 3 m until its recount. |
| Basic search form (2026-11-14, line volume) | Specified, built next ([spec-search.md](line-volume/spec-search.md) section 1): a tab "Basic · Advanced", Basic opened at every visit; 'My rig' sets the rigging (several named rigs saved with the account, at most 10, the privacy wording approved by the user), five goals replace today's three presets (Advanced adds "Custom"), Basic's radius 500 m, a size word before Start; Basic always uses the square rule at 5 (G-11 a); 'Sea cliffs' loses its wall-angle limit after a count (a fault). |
| Size of a search before it runs (2026-11-14, line volume) | The web worker counts a 2 % sample of the anchors before the full pair search and refuses a search well above the line limit at once; the form's size word stays a hint (G-04 a; [spec-search.md](line-volume/spec-search.md) section 2). The command line and the regression set never sample. With the square rule on, an estimator of kept lines is measured first. |
| Ease of access to the anchors (2026-11-14, line volume) | A mark of three states per anchor (can walk to it, cannot, cannot tell), no limit, nothing left out (G-09 a; [spec-search.md](line-volume/spec-search.md) section 3); where it shows: a mock-up first. **Built 2026-11-16** (`--access`, on in the web form): the three states read "easy access", "cannot tell", "hard access" (the user's words); the grid of a large area is computed in blocks; a search too wide for the grid runs without the mark and says so (the user: no search is refused for a mark that filters nothing). Its parts in the result view come with that view. |
| Fewer, better anchors (2026-11-14, line volume) | Today's anchors stay (G-07 a). Lip anchors (K-26 'Rim anchors: the lip, steep pixel or not') are measured first with four truth-check passes; they become a search option only if they keep at least 98 % of the matched known lines (the user's closing answer; [spec-search.md](line-volume/spec-search.md) section 4). **Measured 2026-11-15: not taken.** Lip anchors keep 69.95 % of the known lines today's anchors match in the target rig (561 of 802) and 70.94 % with the square rule at 5 (537 of 757). |
| No cap and no heavy lane in the search (2026-11-14, line volume) | No cap of lines per spot in the search: the square rule decides what is stored, the page shows the best (G-12 a); if searches are still refused, K-13 'Beaten by a margin, not by a hair' is the cap to take. No heavy lane for large searches (G-05 a): no lane holds the goal case, the square rule does; the refusal advice was re-ranked instead. |
| A run's files (2026-11-14, line volume) | One Arrow store per run read by the page as columns (G-06 a); `lines.csv` and `lines.geojson` are exports made for each download, none kept; the text files and opening a map from disk (`file://`) end, `findaline.py view` opens a run through the app; brotli at saving (by pyarrow's own codec, no new package: the user's choice of 2026-11-15 after the packages were compared); old runs are removed, not converted, on the public site and on the PC, when the text files end, only on the user's word at that time after a `--dry-run` list ([spec-store.md](line-volume/spec-store.md) sections 1, 2, 4). The regression set's checksums stay: they are taken of the CSV export, the same bytes as today's `lines.csv`. **Changed 2026-11-23** (line volume's round 7, the user's "Size on Home only" and "No, keep asking the server"): brotli at saving and run files cached as immutable are not built; only the run's size on Home's card is (below, "Line volume round 7: open"). |
| Ranges of a kept line (2026-11-14, line volume) | With the square rule a kept line carries the least and the most of six values over the lines it stands for: length, clearance, highest point, A-frames needed with and without the no-fall zone, and the mean height (G-03 b; the user's closing answer); a filter on them never misses a found line; every other filter tests the kept line ([spec-store.md](line-volume/spec-store.md) section 3). **Dropped 2026-11-23** (line volume's round 7, the user: "Drop the ranges", after the measured gain and cost: "Line volume round 7: open" below): filters test the kept line; G-03 b stands as the count (`stands_for`) only. |
| "Best" and the tight mark (2026-11-14, line volume) | A spot's best line is the one with the highest mean height (the user: "mean", "Use mean"); clearance stays the test and a number in every row; a line under 1 m of clearance gets a mark, nothing is hidden (G-10 a; [spec-view.md](line-volume/spec-view.md) part A). |
| The result view (2026-11-14, line volume) | Mock-up 2, version 7, accepted: levels Auto, Area, Spots, Lines with "Best 10 / 30 / 100 / All"; numbered best lines; "Lines from here" for a press on an anchor; a list of numbered rows over a tree of sectors; spots fixed at saving (no regrouping in the page); at most 5 000 strokes drawn (D-11 d, D-12 a, G-08 a, G-12 a; [spec-view.md](line-volume/spec-view.md) part B). |
| "Top level only" (2026-11-14, line volume) | A filter of the result view, on at the start (G-08 a, the user: "default on"), by K-17 'Higher wins on a face' (the user's closing answer, as the mock-up). The user's note: K-18 'Higher wins unless clearance loses' kept 590 of the 592 matched known lines against K-17's 589, so it "might be useful for increasing % of lines found from slack map": a candidate to measure when the share of known lines found is worked on. |

## Order
Chosen to keep the cost and the risk of errors low: a safety net first, foundations before what builds on them, nothing built twice.

1. **Safety net** (done 2026-10-25): `tests/regression.py` runs the searches of `tests/regression.json` and compares the numbers (all 13 in about 3 min; the table in docs/regression-tests.md is generated from the JSON); `pytest` runs the offline tests (synthetic canyon, Żabi Koń clip) in about 25 s. `pyproject.toml` + `uv.lock` replace `requirements.txt`; the regression set gives the same numbers with the locked, newer library versions (numpy 2.5, rasterio 1.5, shapely 2.2). The start scripts come with stage 3.
2. **Cache layout and index** (done 2026-10-25, `cache.py`, `osm.py`): new paths with editions and tilings, `cache/LAYOUT`, `index.sqlite` per top-level folder (replaces the `.missing` files), `--data-dir` / `FINDALINE_DATA` (replacing `--cache-dir` and `--runs-dir`), `work/<id>/` per search (deleted unless the search crashed), the data used recorded in `run.json`, OSM themes `coastline` and `cliff` from Overpass, cached Nominatim answers. The old cache was deleted and downloaded again (only the OSM world file was moved), so old maps load the orthophoto online. `--refresh` stays until the update commands (step 6).
3. **Stage 0** (done 2026-10-25): `params.py` (pydantic schema, argparse generated), `search.py` (`plan_search`, `estimate_search`, `prepare_data`, `find_lines`, `save_run`, `run_search` with `on_event` and `confirm`), `area.py` (`Circle`, `Polygon`, masks instead of `center_row`/`radius_px`), progress listeners (`progress.subscribe`); `findaline.py` is the command line only. All 13 regression tests give the same numbers. The only visible change: `--ortho auto|always|never` replaces `--no-ortho-cache`. Left for later: messages printed inside `sources.py`, `coast.py` and `orthophoto.py` still go to stdout, not to `on_event`; `WcsTiles.tiles` picks the tiles under the circle inscribed in the grid, which must use the area's shape once polygons arrive (stage 2).
4. **Stage 1, minimal** (done 2026-10-25): repeatable `--point LAT,LON[,NAME]`, each point its own search, work folder and run; a point without lines does not stop the others (they are listed at the end). The "Other runs" panel and `lines.js` are not built for the folium map; they come with the stage 3 viewer and its per-run data format.
5. **Profiling, then stage 2**: measure where the time goes (downloading, gap/water filling, profiles, map) first. Profiled 2026-10-25 with cached data (cProfile): the line search itself is quick (R9: 3 s of 50 s); the time went to per-line Python work, line profiles (15 s, half of it rounding), grouping (10 s, every group scanned all lines), saving `lines.csv`/`lines.geojson` (12 s) and the folium map (7 s, 4 s of it compiling Jinja templates), plus 5 s of geoportal index queries in every Polish search. Done: exact rounding through `tolist()`, grouping with a grid of cells (only lines near the representative are tested), index answers cached per 0.25° tile; `lines.csv` and the maps of all 13 tests are byte-identical, R9 50 → 20 s, R4 8.6 → 3 s. Still to do for large areas: saving the results (see "Very large areas").

   **Stage 2 done 2026-10-25**: `--area coast|cliffs|<file>|osm:<name>` with `--buffer` and `--within`; tiles with an overlap of `--max-length` (+2 pixels), sized from the free memory (`--tile-size` to override; rounded to 500 m and kept in `progress.json` so a resumed run uses the same tiles); every finished tile saved as `tiles/<k>.pkl.gz` (not `.npz`: the results are dicts with profiles), an unfinished run of the same search is found and resumed automatically; confirmation with km², tiles and download; in maps of areas only the representatives have a profile, detailed orthophoto for `--ortho-detail` (50) groups. Data tiles (WCS, sheets) are picked under the area outline. Checked: R1 as a polygon gives exactly R1's 1262 lines, as one grid and in 15 tiles (R14), and after an interruption the resumed run too. Decided: the coast band covers both sides of the coastline (anchors at sea are flat anyway). Changed later the same day: `--within osm:<name>` no longer clips the band to the land of the named area (that lost the islets off Gozo's coast, the sea side and cliff edges: 2240 of 2305 lines at Dwejra); it takes the coastline or cliffs within `--max-length` of the area and reports the pieces up to twice as far; a box still clips. The app's estimate draws the area on the map. Differences from the plan: none of the area sources was left out. Then areas: GeoJSON file first, then `coast` and `cliffs` (they use the OSM themes from step 2), tiling and resuming last, with the tests ready (a polygon equal to the circle, a tiled area equal to one grid).
6. **Cache updates** (done 2026-10-25, `update.py`, `osmextract.py`): `findaline.py cache status [FOLDER]` (size, fetch and use dates, what is stale, OSM extracts, runs on changed data) and `cache update [FOLDER] [--all] [--bbox|--point]`; `--update stale|all` of a search replaces `--refresh`. Intervals in `cache.TTL_DAYS`: live tiles 730 days, sheet index 180, Overpass theme tiles 365, extracts 30, world water polygons 365 (the server regenerates them daily, so "conditional at every update" would mean 900 MB each time), missing 90; releases never. A file downloaded again with the same sha256 keeps its fetch time. geoportal.gov.pl: the index tile is asked again, newer surveys of the cached godła are downloaded and the older files deleted at once (also in a search). `findaline.py osm download REGION` (Geofabrik id or name; the extract goes into the country's folder) and `osm update` (replication diffs with pyosmium, `osmium` package); theme tiles are built from the extracts when their outlines cover the tile whole (border tiles need both countries), else Overpass, and are rebuilt after every download or update. Runs record the paths of the files they used (`data[].paths` in `run.json`); a run is on changed data when one of them was fetched later or deleted. Checked: the Malta extract gives exactly the Overpass features and geometries (coastline and cliff tiles); an extract from 2026-10-01 caught up with 22 diffs in 16 s; a cached older sheet of M-34-64-D-a-1-1 was replaced by the 2024 one by `cache update` and by a search, and the run on it was listed as changed.
7. **Stage 3** (local web application) with the TypeScript viewer, the "Other runs" panel and polygon drawing. The viewer's grouping and sag must match Python (checked with Node, as `Sag` is today). Docker and CI are not part of it (decided 2026-10-25). Decided: the viewer replaces the folium map for the command line too; esbuild, `viewer/dist` committed (users need no Node); Preact for the UI; order 3a viewer, 3b `lines.js` and "Other runs", 3c server.

   **3a done 2026-10-25** (`viewer/`): TypeScript + Preact + Leaflet, bundled by esbuild into `viewer/dist` (committed, copied to `runs/_viewer/`); a run's `map.html` loads it with `data.js` (`window.FINDALINE_RUN`: lines with profiles, area, orthophoto, grouping, rigging) and `../runs.js`. Everything of the folium map is there (layers with the cached orthophoto, search area, grouping panel, draggable popups, focus on a line, profile with the sag estimator, run panel); folium, branca and xyzservices are gone. `groupLines` now uses the cell index of `group_lines` (the old JS compared every pair). `tests/test_viewer.py`: sag to 1e-6 m, the same groups as Python, `dist` up to date.

   **3b done 2026-10-25**: every run also writes `lines.js` (all its lines without profiles, its CRS and area: `window.FINDALINE_LINES[id]`); `runs.js` lists runs without their data paths and outlines but with a box (`bbox`). The "Other runs" panel lists the runs with `lines.js`, those within 20 km first (box distance), the rest folded; a checked run adds its lines in its own colour (dashed over trees/buildings) and its area, loaded with a `<script>` tag. Decided: all lines of the other runs, grouped together with the current run's; when a shown run has another CRS, all lines are grouped in a local plane around the current run (otherwise in the grid CRS, exactly like Python); the choice is kept in `localStorage`. A line of another run has no profile; its popup links to its own map. Checked: the Żabi Koń clip as one run in EPSG:2180 and one reprojected to UTM 34N merges into the same spots (43 → 43), a third run nearby adds 4.

   **3c done 2026-10-25** (`web.py`, `viewer/src/app`): `findaline.py web` (plus `start.bat`, `start.command`, `start.sh`) serves the app on 127.0.0.1:8765. The page: the map (click a centre, draw polygons/rectangles with Leaflet-Geoman, an uploaded GeoJSON/KML/GPX shown on the map, or coast/cliffs/osm:name with buffer and within), the form generated from `SearchParams` (cli_only fields left out), *Estimate* (`estimate_search`), *Start*; a queue with live progress (SSE) and cancelling; the list of runs. Jobs are rows of `jobs.sqlite` in the data folder with their events; each phase runs in its own `spawn` process: `search.download_data` (new: the layers, the water mask and the coastline of the area, no grids) and then the search, one computing and one downloading at a time; a drawn area is saved in the job folder and named after the place. Guards: Host must be 127.0.0.1/localhost, changing requests need the session token of the page, CSP without inline scripts, no file paths from the web, `/cache/` serves orthophoto tiles only. Maps are served from `/runs/` and link back to the app. Added later: the *OSM* tab (regions at the map centre from the Geofabrik index, download and update as queue jobs); theme tiles count as covered when what the extracts leave out is open sea. Not done: a page of its own for the results (the run maps are used), stopping a running job other than by killing its process, limits on area and time per job (the user confirms the estimate; limits come with the public version), KML/GPX are read by GDAL (no defusedxml).
8. **Docker and CI** (taken out of stage 3; planned 2026-10-27 as part of stage 4, section 4 below): three branches, `cgroup-limits` (memory and cores from the cgroup), `ci` (GitHub Actions on Linux and Windows, macOS if it passes without changes; `pip-audit`, `npm audit`, `docker build`) and `docker` (multi-stage image, `compose.yaml` with `web` and `worker` from one image, hardened containers).
9. **Stage 4** (public website, decided 2026-10-27; done 2026-10-28, what remains is on the server: "Stage 4", *Open on the server*): the sections below, one branch each, in this order (see "Stage 4: public website"). The licences (FABDEM, Malta) are settled in section 6; Overpass is replaced by the Geofabrik extracts and Nominatim/Overpass get shared rate limits instead of own instances (see "Deferred").

Rules for every step:
- A commit is either a refactoring or a behaviour change, never both; only then do the regression tests tell something.
- The highest risk is in step 5 (tile borders, duplicate lines) and step 7 (viewer matching Python); step 1 must be done before them.

## Priorities (open)
1. **Obstacles on rock: what is left** - measured and closed 2026-11-04 (*Done: what was left of the obstacles on
   rock*, below): the rule stays A2 on the averaged surface model, no CHMv2 layer for it, no height cap.
2. **A slope threshold for the resolution** (added by the user, 2026-11-02; a task of its own, found while
   preparing the coverage map's 30 m vs 1 m contrast).
   - *What was seen* (until 2026-12-02, when the default went by the grid: *Decided* below):
     `--slope-threshold` defaulted to 45° at every resolution. At 30 m the slope comes from
     30 m blocks averaged from the data and is computed over 60 m (two pixels), so a 30 m wall gives about 27°: at
     Żabi Koń no 30 m pixel reaches 45° (the steepest 41.8°), so a 30 m search finds nothing there. The first
     version (4a99074, NASADEM 30 m) took anchors above `pixel * 1.15 + 6` degrees, 40.5° at 30 m, with lines of
     200-2000 m.
   - *Measured* (2026-11-02): nine places (Żabi Koń, Matterhorn, Preikestolen, Bastei, Verdon at the Imbut, Half
     Dome, Delicate Arch, Stawamus Chief, Aoraki), radius 400 m, lines 30-150 m with anchors at most 10 m apart in
     height; each place's 1 m data averaged to 30 m. A 30 m spot counts as real when a line of the 1 m search has
     both anchors within 30 m (45 m) of one of its lines. Of the 1730 spots at 1 m:

     | 30 m threshold | 30 m spots | Real (30 m / 45 m) | False (30 m / 45 m) | 1 m spots found (30 m / 45 m) |
     | --- | --- | --- | --- | --- |
     | 45° | 101 | 62 / 78 | 39 % / 23 % | 226 / 567 |
     | 40.5° | 127 | 76 / 93 | 40 % / 27 % | 291 / 685 |
     | 30° | 191 | 100 / 129 | 48 % / 32 % | 357 / 818 |
     | 20° | 241 | 114 / 153 | 53 % / 37 % | 403 / 903 |

     Measured again at 40.5° on 2026-11-24 for the animations (`tools/coverage_contrast.py`, today's search; the
     Stawamus Chief on British Columbia's lidar, which `--source auto` takes now, not HRDEM): 2010 spots at 1 m,
     107 at 30 m, 81 real (45 m), 794 of the 1 m spots found (45 m); the other thresholds not measured again.

     Small rocks gain the most from a lower threshold (Bastei: 2 spots at 45°, 19 at 30°, nearly all real); on
     big walls the threshold hardly matters (Matterhorn: 9-10 spots at every threshold, none within 30 m of a
     1 m line). Real 30 m data (FABDEM, Copernicus: radar, trees removed by estimate) are likely worse than this
     averaged lidar.
   - *Measured again* (2026-11-23; the same nine places and line settings; each place's 1 m grid averaged to
     2, 3, 5, 10 and 30 m and searched on that grid, the formula; a 1 m spot counts as found, and a coarse
     spot as real, when lines of the two have both anchors within 25 m; 1577 spots at 1 m):

     | Grid, threshold | Spots | 1 m spots found | Spots that are real |
     | --- | --- | --- | --- |
     | 2 m, 45° | 1831 | 97 % | 91 % |
     | 3 m, 45° | 2045 | 96 % | 87 % |
     | 5 m, 45° | 2086 | 93 % | 82 % |
     | 10 m, 45° | 1360 | 83 % | 78 % |
     | 10 m, 35° | 1698 | 86 % | 71 % |
     | 30 m, 45° | 100 | 20 % | 65 % |
     | 30 m, 40° | 125 | 23 % | 60 % |
     | 30 m, 35° | 148 | 26 % | 57 % |
     | 30 m, 30° | 175 | 28 % | 53 % |
     | 30 m, 25° | 199 | 30 % | 52 % |

     The threshold that marks the same area of anchors as 45° at 1 m is 45.7 to 46.8° on every grid (the
     median of the nine places). Up to 5 m every place lies within 43.4 to 47.7°; at 10 m Żabi Koń needs
     40.0°, and at 30 m the places spread from 32.7° (Żabi Koń) to 48.3° (the Matterhorn). At 30 m a lower
     threshold helps the small rocks (Żabi Koń, Delicate Arch, Bastei: 13 % found at 40°, 31 % at 25°, their
     real share falling from 94 to 72 %) and not the walls and rims (29 % found at 40° and at 25°, their
     real share falling from 55 to 45 %). Resampled to a 1 m grid the same data loses spots: 74 % found
     from 2 m and 66 % from 3 m, every spot real.
   - *Decided* (the user, 2026-11-23): "A lower default only at 30 m"; the value and its reach (the user,
     2026-12-02): **35°** on any working grid of 30 m or coarser, whatever the source (the sources whose default
     grid is 30 m: `europe`, `copernicus`, `nasadem`, `mrdem30`, `queensland_demh`; `--resolution 30` or coarser over
     finer data; a file of `--elevation-file` whose pixel rounds to 30 m or more: what the study measured, grids of
     30 m), 45° on every other grid; a threshold given always holds, 45 too. 35° was picked for most of the gain on
     small rocks (7 % to 20 % found, 95 % of them real) for the smallest loss on walls (real 62 % to 50 %) and 1.6
     times the pairs. The form's help: "Default 45°, 35° on 30 m data." Kept at 35° after the real-data counts
     below (the user, 2026-12-03).
   - *Real 30 m data* (2026-12-02; four places of the regression set, the Europe source's FABDEM and Copernicus DEM
     on their own 30 m grid, each place with its own entry's line settings, 45° given against the 35° default):

     | Place (entry's settings) | Anchors | Pairs checked | Lines | Spots |
     | --- | --- | --- | --- | --- |
     | Meteora (R11: radius 2000 m, lines 60-1000 m) | 257 → 692 | 886 → 4717 | 447 → 1619 | 83 → 281 |
     | Sella towers (R30: 400 m, 50-400 m) | 130 → 209 | 80 → 134 | 9 → 11 | 4 → 6 |
     | Żabi Koń (R1: 1000 m, 30-1000 m) | fewer than 2 → not recorded | none → not recorded | 0 → 0 | 0 → 0 |
     | Adršpach (R44: 600 m, 50-400 m) | fewer than 2 → 9 | none → 6 | 0 → 3 | 0 → 1 |

     Counts only: these places have no 1 m truth here, so no share found or real; each place has its own settings,
     so the rows are not pooled and give no rate. Meteora's pairs grew 5.3 times (its lines 3.6 times) where the
     decision above quotes 1.6 times the pairs from the study; the two small-rock places have fewer than two
     anchors at 45° on these data (the search stops with "Not enough steep terrain"), and Żabi Koń's search at
     35° ends with no line (its anchors and pairs were not recorded).
   - *Done* (2026-12-02): the threshold is unset by default and `search.plan_search` resolves it once the grid is
     known (`params.with_slope`); R11 re-baselined, R12 (NASADEM, with the OpenTopography key) on 2026-12-03. No rule from the
     resolution like the first version's (the study showed it wrong at 2 to 10 m). Stored searches take the new
     default (the user, 2026-12-03): jobs.sqlite's requests are not migrated, so one made before the change holds no
     threshold and, on a grid of 30 m or coarser, runs at 35° when it is searched again or leaves the queue after the
     update (a tiled one starts anew); a saved run keeps its number. A cell's search of the highline layer leaves a
     band's threshold out when it equals its grid's default (`countcube.cell_request`), so it keeps its bytes.
   - *To do*: perhaps longer default lines at 30 m; the threshold measured on more places of real 30 m data
     (FABDEM, Copernicus).
3. **"Nothing found" is the commonest failed search on the public site** (seen 2026-11-10 while measuring the
   opposite problem, too many lines; a task of its own, the user's word: into the roadmap).
   - *What is seen*: of the 33 failed jobs of the site's first 55 (2026-10-29 to 2026-11-08, 7 users), 25 found
     nothing: 17 `no_lines` (4 users), 2 `no_steep_terrain`, and 6 with the older texts for the same ("Not enough
     steep terrain", "No lines found matching elevation requirements"); 15 of the failures came on one day
     (2026-11-03). Only 2 failed for too many lines.
   - *Not known*: which settings and places they were (the numbers are aggregates of `jobs.sqlite`; the requests
     were not read), and how many came from the same person trying again.
   - *To do*: read the failed requests' settings by class (`tools/job_stats.py` could list failed jobs by code
     and class), then what the form could offer when a search finds nothing (the message names the settings to
     widen today), and whether the slope threshold of priority 2 is part of it.
4. **`tools/ui_shots.py` is slow** (added by the user, 2026-11-16, during the UX and UI design task; a task of
   its own).
   - *What is seen*: the user: "tools/ui_shots.py seems to be slow". Every review of a UI change runs it
     (.claude/rules/viewer.md), and the design task runs it more often (rendered checks, contact sheets, the
     screenshots the image comps start from).
   - *Known from the code*: one process shows one page at a time (device, then theme, then page). Each of the
     90 states opens a fresh page and waits a fixed 2.5 s (the event stream keeps the network busy, so there is
     no "network idle" to wait for), 0.4 to 0.6 s after every step, up to 10 s for map tiles and up to 60 s for
     the 3D view. Three devices and both themes are up to 540 page loads: about 22 minutes of fixed waiting
     alone (an estimate from these numbers). The site, its users and the clip's run are set up anew at every
     start.
   - *Measured* (2026-11-16, two runs of the design task under the shared test lock with other sessions at
     work, so indicative):
     - Screenshots of the main flows, three devices, both themes: 262 pictures in 38.8 min; 33 s until the
       first picture; a median of 5.5 s per picture.
     - Every state through the same loop, measured instead of photographed (the design task's
       `tools/ui_metrics.py`, about 0.2 s of measuring per state): 502 states in 62.5 min. Of the 3011 s spent
       inside the states, loading the page took 1672 s (56 %) and the steps 1235 s (41 %); a median of 4.5 s
       per state, 7.7 s at the 90th percentile.
     - **Waits for things the sample run cannot show** are the largest single loss: `c-result-rigging` waits
       its full 60 s in each of the six passes (about 390 s), the three `c-result-shore*` states wait 20 s each
       before they are left out (about 360 s), `c-basic-sea` on the desktop waited 48 and 68 s for the
       estimate. In the screenshot run this was about a third of the whole time.
     - 38 of the 540 states are never shown: 24 need another run (the shore states, `c-result-why`), 14 exist
       on one kind of device only.
   - *Decided* (the user, 2026-11-16, on the task's report: "Go with recomended route"): first no dead waits,
     times and fail-fast; then a measured run of the whole set; then waits that follow the page instead of fixed
     ones, in the tool only (no ready mark in the viewer). Not built now: map tiles recorded and replayed, passes
     in parallel, a site kept between runs, both themes from one load.
   - *Stage 1, done* (2026-11-16, tag `history/ui-shots-speed`): a page whose feature the run lacks is left out
     before any load (`run_features`, `NEEDS`); a summary of seconds per part and page, `--timings`, exit code 1
     after a timeout or a failed step; a wait that timed out shortens its later limits in the pass, `--strict`
     stops the run; a kept `--data-dir` keeps its clip run and cubes (about 4 s of a 13 s start: the search takes
     about 3 s on a warm PC); `--list`, `--exclude`, `--themes`; `tools/shots_diff.py` compares two folders of
     pictures. Measured on the result pages (`--only c-result,c-line,map --dark`, three devices, the same data
     folder, shared test lock): 1253 s before, 375 to 411 s after in three runs, 95 of the 96 pictures still
     shot the same (one map without tiles); of 404 s, 256 s are the fixed 2.5 s after each load. Found on the
     way: the coverage page's whole-page picture on the iPhone is over WebKit's 32 767 pixels; it is taken at
     one pixel per CSS pixel now, and the tool as it was could not get past that page.
   - *Stage 2, measured* (2026-11-17): two runs of the whole set (three devices, both themes, 496 pictures):
     2515 s under the exclusive test lock, 2398 s shared. Fixed sleeps were 73 % of it (the 2.5 s after each load
     alone 51 %), the real work about 7.5 min, and every wait but the estimate was already true when the 2.5 s
     ended. `c-basic-sea` explained: its first "Sea cliffs" estimate in a fresh data folder fetches the view's
     coastline from Overpass (about 160 s once, then cached in the folder). Two runs of the same code differ in 25
     of the 496 pictures (tiles, a map caught mid-zoom, the Admin page's per-start values).
   - *Stage 3, done* (2026-11-17, tag `history/ui-shots-waits`): no fixed sleeps. After a load and after each
     step the tool waits until the page has been settled for 150 ms (chosen by trial against 250 and 400 ms: the
     same pictures): no request in flight, no tile loading, no map moving, no CSS animation, no animation frame or
     short timer of the page, and the mark of the page's family. The limits are the user's choice: 30 s for a
     page's first-draw mark, 10 s for other waits, 240 s for `c-basic-sea`'s estimate; a failed estimate
     ("unavailable", "refused") ends its wait at once. The whole set: 1183 s under the exclusive lock, 2.1 times
     faster than stage 2. The pictures are stage 2's but for pages now shot after their movement ends (the
     coverage page's Europe zoom, the 3D view's activity pill on the iPhone) and noise; two runs of the new tool
     differ in 19 of 496.
   - *Open*: not built, by the decision above: map tiles recorded and replayed, passes in parallel, a site kept
     between runs, both themes from one load. A few pixels at a card's shadow on `c-home-limited` (desktop) differ
     from the old tool's pictures, cause not known. `view3d-valid` on the iPhone shows an empty scene (known
     bugs).
5. **A slimmer command line** (asked 2026-11-21: would dropping the command line lower the cost of development?).
   Not dropped: the search is shared with the worker, the command line's own code is small (about 150 lines in
   `findaline.py`, `CliOptions`, the matplotlib map in `mapping.py`) and its flags come from `SearchParams` like
   the web form. The regression set, the truth check, the studies, the `tools/perf_*` tools, `ui_shots.py` and
   about 15 test files run searches through it, and it starts `web`, `worker`, `country`, `cache`, `osm`,
   `sources`, `export`, `view` and `runs`. Recommended instead, a task of its own (effort low):
   - Remove the matplotlib window (`--plot`/`no_plot`, `mapping.py`'s static map) and the matplotlib dependency;
     the web map replaced it, and without a desktop session it blocks a search.
   - No questions: remove `ask`/`confirmer`, so `--yes` becomes the only behaviour (the flag kept, doing nothing,
     for the tools and scripts that pass it).
   - The search from the command line becomes a tool for the maintainer and the tests: README and
     getting-started.md document the web app only, which saves more in docs than in code.
   - Check: the full regression set keeps every checksum (no flag that changes results is touched).
6. **Step 1's label array of the whole grid** (added by the user, 2026-11-24; a task of its own, the next one
   after the access grid's). A tiled search's step 1 holds 4 to 5 B per pixel of its whole grid in memory; no memory
   check of a plan counts it, and on the public site `box_mpx_max` (550 Mpx since 2026-12-14) bounds that grid. What
   was measured, why it matters and the candidates: *Step 1's label array of the whole grid*, below the access grid's entry.
7. **`tools/ui_shots.py` pages for the lookup list and a first visit** (map-start's design review, N2; the user,
   2026-11-28: "On the roadmap"). No screenshot opens a picker or starts unpinned, so a visual review never sees the
   list of "Go to a place", "Named OSM area" or "Limit to", nor the time zone's start. Gain: later screen changes
   get a picture of both; small, as no screenshot draws iOS's keyboard pan, where the list's bug of 2026-11-28 lay.
   Effort low to medium (two states, desktop and both phones, light and dark).
8. **The search form's warnings** (the user, 2026-12-02: "Own task, mock-up first"; found by wave B-3's design
   review). **Closed 2026-12-03** (branch `form-warnings`; the mock-up's ten proposals: the user's "1-10 ok" of
   2026-12-02, three answers after the reviews and one after each of the second and third reviews, 2026-12-03). The
   form drew only the count of its warnings ("1 warning"), never their texts, since 2026-11-04, and counted the
   command line's cost lines among them. Built:
   - *Desktop*: the estimate's warnings written out above the bar's line and facts, each a plain line with the
     warn icon; the first two shown, the rest opened in place by "Show N more warnings" and closed by "Show fewer";
     no count.
   - *Phone*: a row of the count (44 px, "2 warnings") above the summary row; a tap unfolds the bar, where the same
     list stands at the top (one sentence, then the link: the user's answer of 2026-12-03, "A phone writes the first
     warning and "Show 3 more warnings"; the desktop keeps two"), above the summary, the facts and "Change settings";
     where it holds more than its room the unfolded part scrolls in one box, its lower edge fades while more lies
     under it ("the box's lower edge fades softly whenever more lies under it"), and "Start search" stays on the
     screen.
   - *Cost lines are facts, not warnings*: "about 310 MB" with "to download" from 1 MB on, "at least 310 MB" where
     the estimate knows a lower bound (the user, 2026-12-03: "the number is a floor, not an estimate"); "6.2 GB" with
     "of disk while it runs" only in the local app, over the command line's bound of 4 GB (the user, 2026-12-03:
     "nobody on the public site sees it, administrators included"). `/api/estimate` sends `at_least` and
     `disk_shown`; of the command line's lines (`reasons`, one of them with the work folder's path) it sends none:
     the key stays, always empty, for a page loaded before the change.
   - The last estimate's warnings stay drawn while the next one is asked for, and the facts keep the room they had
     when that estimate was ready (the planner's decisions after the second and third reviews: empty boxes of their
     sizes, "Estimating…" in the first, no stale fact), so neither the map nor "Start search" moves at every change of
     the request.
   - While a phone's bar is unfolded, the form's column above it is hidden whenever less than its first row (the
     tabs) would show (the user's answer of 2026-12-03, "Hide a strip too thin for the tabs"); a taller strip stays,
     cut by the bar's edge. A screen reader
     hears every sentence once. The choices are rows 139 to 141 of docs/DESIGN.md, "The pilot's look".
   - *Left*: at rest, measured on 412 x 839, 390 x 664 and 360 x 640, everything is in sight but the daily limit's
     line under a 40-character survey name with the link (3 px of it on 390 x 664, 19 px on 360 x 640: the edge
     fades there); held sideways one sentence fits. These and the other leftovers in docs/known-bugs.md ("The search
     form's bar: ...").

## Line volume: too many lines (2026-11-10 to 2026-11-14, branch `line-volume`)

In the rig people really use (the sag model with a fall zone of 6 m, a no-fall zone of 5 m at the ends, A-frames of
2 m) the search finds far more lines than the site can keep, send or show: 24 480 100 on the Gozo coast, the goal
case, against the public limit of 1.5 M lines; 3 of 16 reference cases passed the public limits. The user's aim: "set
of solutions for limiting observable effects. Both on server side and client (code and UI with UX)". The task
measured the effects, ran three gates of decisions with the user and two accepted mock-ups (the Basic search form;
how a result is organised), built the low-effort part and specified the rest.

- **Built** (rows in "Decisions" above): the sag model's fall zone of 6 m by default; the refusal's advice in the
  measured order, the square rule offered first when it is off; the square rule `--same-line-square` (off by
  default; with it the goal case keeps 503 651 lines in 90 s); the audit tool `tools/prune_study.py`.
- **Specified, not built:** [line-volume/spec.md](line-volume/spec.md), with its three parts (before and during the
  search; stored and sent; shown). It names every decision with the user's words, the open choices (its section 6.3)
  and phase 4's findings (its section 7; the bugs among them are in docs/known-bugs.md).
- **The order of building** (the specification's section 5): first the owed measurements (every goal with the square
  rule; an estimator of kept lines from a sample; lip anchors against the known lines, when the PC is free); then the
  next tier, largely in parallel: "best" by mean height and the tight mark in today's page, the Basic form with 'My
  rig' (the rigs' migration, then the page), the size from a sample, the access mark (after its mock-up); then the
  store: columns in the page from today's `data.js`, the Arrow store beside today's files, exports per download, then
  the end of the text files and of `file://` with old runs removed on the user's word; brotli and caching, the ranges
  and renaming a run beside them; last the result view of mock-up 2 (its first wave before the text files end).
- **A note for the share of known lines found** (the user, 2026-11-14): K-18 'Higher wins unless clearance loses'
  kept 590 of 592 matched known lines against K-17's 589 and "might be useful for increasing % of lines found from
  slack map": measure it when that share is worked on.
- **State on 2026-11-16** (the specification's section 5 has every step): built and in `main`: "best" by mean height
  and the tight mark, the Basic form with 'My rig', the size from a 2 % sample, the access mark, `LINE_BYTES` 900 B,
  the columns in the page and the Arrow store beside today's files, read by the result page. Open: exports per
  download, the end of the text files (old runs removed on the user's word), brotli and caching, the ranges,
  renaming a run, and the result view of mock-up 2.
- **Lip anchors: measured, not taken** (2026-11-15; the bar was 98 %, the user's). Four truth-check passes in the
  target rig at the 6 m fall zone, 1 912 known lines: lip anchors alone keep 561 of the 802 known lines today's
  anchors match (69.95 %), with the square rule at 5 m 537 of 757 (70.94 %); highlines 68.90 / 69.64 %, midlines
  77.23 / 80.00 %. They match 16 and 14 lines today's anchors miss. Recall, all types: today's anchors 44.3 %, lips
  31.9 %; with the square rule 41.8 % and 30.5 %. Lines kept with the square rule, lips against today's anchors:
  31.9-37.6 % on four cases. The prototype (`--lip-anchors off|only|add`) is kept under the tag
  `history/lip-anchors-p3`, never merged. Not measured: lips added to today's anchors (`add`).
- **State on 2026-11-17** (round 4; the specification's section 5): built and in `main`: the view's columns at
  saving (spots, sectors, the top-level flag), exports made for each download with the Download buttons, share links
  and runs outside the page's list reading the store, the sectors' term in the memory estimate (done: the user's
  decision of 2026-11-17), and the result view's map, list, details and "Lines from here" behind the flag `?view=b`
  (tried by the user: "ok, looks good"). Open: the end of the text files with old runs removed (store wave 4: what
  it waited for is built, share links read the store, so it can be built now; the removal itself needs the user's
  word on each host after the `--dry-run` list), brotli and caching, the ranges, renaming a run, and the result
  view's steps 3c (today's features joined, the list below) and 3d (the ported checks, then the view as the
  default).
- **State on 2026-11-18** (round 5): rounds 3 and 4 pushed and on the server (2026-11-17); store wave 4's first deploy
  in `main` and on the server (1b1f2f15, a0c511ac, a86b86e8: new runs keep no text files, `findaline.py view`,
  `findaline.py runs remove-old`, the disk notice, the mini maps and the tools from the store); the old runs removed
  on the PC and on the server on the user's word; then wave 4's second deploy in `main` (the end of the page's reader
  of `data.js`; on the server on the user's word). Next: brotli and caching, the ranges, renaming a run, step 3c after
  the UX session's pilot, 3d. Later: a way back to the app from a run's `map.html` whose store cannot be loaded (one
  sentence today; the app's result page has its Home button; *done in round 7, A6*); `RunActions`' unused
  `runFolder` / `folder` prop (left for the UX session's pass on the result view; *gone since its pilot*);
  `--html` removed after one release (store U10: accepted and ignored since a0c511ac; *done in round 7, A8*); a way
  to remove a tiled search stopped part-way (a folder without `run.json`, which `runs remove-old` skips);
  `linestore.read` of chosen columns (`tools/perf_country.py`, docs/known-bugs.md; *done in round 7, A4*).
- **State on 2026-11-22** (round 6, tag `history/view-3c`): the result view's steps 3c and 3d are built and the view is a
  run's page by default (`VIEW_DEFAULT`, on the user's word after gate 2's iPhone checks; today's page stays behind
  `?view=today` and for the runs the view cannot show). Step 3c joined today's features (the run's actions, the
  profile card and the phone's docks, favourites with folders, Compare drawn apart, Measure, links, the search area,
  the coast boxes as chips) with the design review's list below; step 3d ported today's checks (the parity lists:
  every feature of today's result page either the same, ported or different by a recorded decision) and brought the
  tools to the view (`tools/ui_shots.py` `VIEW_STATES`, `tools/ui_walks.py`, `tools/today_page.py`). Gate 2 added the
  sticky heads that sort, the list's star with folders, the sideways notice, no page zoom outside the map, the layers
  menu at half, the 2D credits pill, the store's retry when a phone's screen went off and the scrollers' layer. What
  it decided and left: docs/DESIGN.md rows 100 to 130, docs/line-volume/spec-view.md B.2 and B.10 ("as built in round
  6"), docs/known-bugs.md ("Line volume, round 6"), and the list below. Open: 2d, 2e, 2g. The UX task's G6 put the
  view's own closes, links and legend on the control family (DESIGN.md rows 131 to 136).
- **State on 2026-11-25** (round 7; the user's words in `local/line-volume-7-2026-11-23/user-inputs.md`): 2g built,
  renaming a run on the public site (Home's card menu and panel, the desktop result view's button; the name rule, the
  audit event without the name, the two privacy sentences the user approved); 2d reduced by the user to the run's size
  on Home's card ("Size on Home only") and the loading line counted in 10^6 bytes; 2e measured and dropped ("Drop the
  ranges"); with them the extras A3 (`tools/ui_shots.py` states of the filter editor and More filters), A4
  (`linestore.read` of chosen columns), A6 (a way back from a run that cannot load), A7 (Compare's causes and its
  list), A8 (`--html` removed) and B8 (the site on a phone's home screen, its bars by the theme chosen in the app);
  the readers handed a run read its run.json through `runs.read_meta` too (the user's "d" of 2026-11-24; a squash of
  its own, `run-readers-wait`), as the rename's own read does. What it
  decided: [spec.md](line-volume/spec.md) section 6.9; the looks: docs/DESIGN.md rows 22, 81, 98, 100, 108, 137 and
  R9; left: docs/known-bugs.md ("Line volume, round 7") and the list below. None of the specification's steps is open.

### Line volume round 6: open (2026-11-22)
From the gates and reviews of round 6, each with its source (the user's answers are in
`local/line-volume-6/user-inputs.md`); none started.
- **Fewer steps on a phone** (T7 "not met", the user's T a and G-E a): from a spot to a line of a chosen direction
  takes 5 steps on the clip's run and 6-8 on a run of 15 338 lines (4 without scrolls), against the target of 3; the
  sheet's raise and the scroll to the row are the steps beyond the three. The first result takes 5 pointer actions
  where today's page takes 4 (3 on a later visit). Parked: a design question for a later round.
- **Compare's other runs pressable in the view** (the user's P5 b, "known difference now"; effort medium-high): a
  hit test for other runs' lines on the canvas and a details panel for a line that is no spot of this run (today's
  page opens it with its "Run").
- *Done in step 3d G6 (DESIGN.md row 136).* **The level switch as a radio group** (the final design check's F6; effort medium-low): Auto, Area, Spots, Lines
  are four toggle buttons and four Tab stops; `ui/radios.ts` (`radioKeys`, `radioStop`) would make them one stop with
  arrows (DESIGN.md row 82), the buttons `role=radio` with `aria-checked` (`test_shell_c_view_map.py` reads
  `aria-pressed` and changes with it).
- *Done in line volume's round 7 (B8, DESIGN.md row 137).* **"Add to home screen" as a web app** (the user's 8 a at
  gate 2: a separate small task after the switch): a manifest, icons, a standalone display and portrait orientation,
  so a phone gives the page the address bar's and the navigation buttons' room. Portrait was dropped by the user on
  2026-11-26 ("Drop the lock"): the installed app turns sideways as a browser tab does.
- **"Top level" per spot as a possible search filter** (the user, 2026-11-22: "Ok add it to road map as a possible
  search filter"): today's flag (K-17) is decided per 8 m cell, so lines of one face about 30 m apart in height can all
  be top level when their anchors fall in other cells (the Gozo coast's re-run of 2026-11-22, spot 1858: the highest
  line, anchors 66 and 63 m, 254 m long, and two lines with anchors about 34-39 m, all three top level). Judged across
  a whole spot or face instead; measure the counts it keeps first, as round 1's K-17 study did, before a design.
- **The 3D view's orthophoto kept in the browser** (the user, 2026-11-22: "Roadmap only"): each opening of the 3D
  view downloads its aerial tiles again, because geoportal's high-resolution WMS and Malta's WMS send no cache
  headers (geoportal took about 9 s a tile that day); the addresses are already on the XYZ grid, and geoportal's WMTS
  base tiles are kept for 30 days. Options: B a Cache API store in the 3D page (a CSP `connect-src` change), C a
  service worker, D a tile route of our own through the worker within `net.HOST_RATES_OF` (shared and the gentlest to
  the providers, costs disk), E ask the providers for cache headers.
- **A cut store download resumed**: since gate 2 a run's store cut while the page was hidden starts again whole once
  the page is visible (`result/load.ts`); asking only for the bytes not yet in (a range) would save a slow phone's
  minutes; the gzip on the wire (nginx, the LAN tool) needs a plan for it. Round 7's A2, left here by the user ("Leave
  on the roadmap"): a range of a compressed answer cannot be decoded in pieces, so a resume needs its own design (the
  bytes as stored, or a compression a range can start in): larger than it looked.
- **Profiles asked ahead** (after gate 2's finding 2, which was the scrolling: fixed by the scrollers' layer): a step
  through a spot's lines draws the map once now; on a slow link a step's `/api/profile` round trip (an area's run
  keeps profiles only for each spot's first line) could still be saved by asking the next and the previous lines'
  profiles ahead; fewer elements in the page (about 460 icons on a long list) would cut the browser's own work.
- **"How to read the result" rewritten for the view** (the user's "5. a", 2026-11-16: hidden in the view until its
  text is rewritten): on what is now the default page a first-timer gets no result intro (the final design check,
  heuristic 10).
- **ui_shots states for the filter editor and More filters** (wave A's A4 proposed them): their R1 and R2 leftovers
  are measured by no state today (docs/known-bugs.md, "Line volume, round 6"). *States added in round 7 (A3):
  `c-view-editor`, `c-view-more`, `c-view-more-end`; on a phone part of More filters' middle is in none of them.
  Measured 2026-11-24 on the clip's run (light; the editor and `c-view-more`): on the phones no control under 44 px
  and no text under 12 px outside the map's credits, for the controls that run draws; the checkboxes, select and
  Rigging of richer runs and a set chip are not measured.*
- **The long list in the phone's sheet, its proper fix** (docs/known-bugs.md, "The phone's sheet moves in steps with a
  long list"; the user: "create a bug report for fixing it properly"): A the tree opened only around the selected row
  with about 60 rows a sector (recommended; the button's words the user's), B a virtual list (compare the libraries
  first), C one hidden name a row instead of four. The positioned rows (the user's variant 41) are the mitigation in
  place.

### Line volume round 7: open (2026-11-25)
From round 7's measurements, reviews and the user's answers (`local/line-volume-7-2026-11-23/user-inputs.md`); none
started.
- **The ranges of a kept line: measured, not taken** (2e; the user, 2026-11-23: "Drop the ranges"). The server half
  was built and accepted on the specification's six cases (BAH, GZp, MGp, KOB, BEL, DOL, the square rule at 5 m): no
  found line missed under 311 filters. What it would give, measured on four of them (KOB, BAH, GZp, MGp): with a strict
  "Clearance at least" (its limit at the kept lines' 95th or 99th percentile) 16 to 62 % more spots shown than
  today's test of the kept line, with "A-frame at most" without the zone up to 40 % more at middle limits (the 90th
  percentile), with the other filters 0 to 17 %; and rows whose own value contradicts the filter. What it costs:
  `lines.arrow` 30 to 34 % larger after gzip 5 with the seven columns today's filters read, 51 to 57 % with all twelve
  (28 and 48 B a kept line raw), on every run with the square rule (every Basic search). The branch is kept under the
  tag `history/line-ranges` (never merged; `linestore.read` of chosen columns was taken out of it, A4).
- **Brotli at saving: not built** (2d; the user: "Size on Home only"). nginx already gzips the store at level 5 (about
  2.3 times smaller, its configuration's comment says); the specification's own figures put brotli 5 about 10 % under
  gzip 6 (part P5's BAH store of 99.6 MB: 32.4 against 36.0 MB), against a second copy on disk (35 to 45 % more a
  run, estimate), a second way to send a file and its compression at every saving.
- **Run files cached as immutable: not built** (2d; the user: "No, keep asking the server"). A reopen already asks
  the server once and gets "not changed" without data when the browser kept its copy (read in Starlette's code; not
  tried through the real nginx); immutable would save that one request and skip the server's access check.
- **The warning before opening a heavy run** (A1; spec-store.md 4.2's T-34): left out of round 7 (the user's choice
  of the extras); it needs the user's limit (how large a run is "heavy").
- **A header layout for tablet widths** (the user's answer 6, 2026-11-25: "Known bug, design later"): from 768 to
  930 px the result view's header cuts the run's name (older, made worse by the Rename button), and with a coarse
  pointer it grows when the button comes (docs/known-bugs.md, "Line volume, round 7", with the measured widths). A
  mock-up first. A touch desktop's grid tried in round 7 was worse than today's layout from about 880 to 929 px and
  at 768 px (its review), and was not taken (the planner's decision of 2026-11-25).
- **The three faults of the result view's filters** (the user's answer 8: "Known bugs + roadmap"; docs/known-bugs.md,
  "Line volume, round 7"): mark the pressed main chip while its editor is open (as More filters' chip turns `u-on`);
  draw a range's empty track inside the editor's grey box; open the editor in sight at a phone's half height (raise
  the sheet, or scroll the editor in). Each a design look first.
- **Telling a person that the site can be added to a phone's home screen** (round 7's point 24: nothing on the site
  says so; an iPhone offers it only in its Share menu): a short how-to on the Account page would need its texts
  approved and a mock-up.
- **What the home-screen icon opens**: the manifest's start is "/", so an icon added from a run's `map.html` or from
  a share link opens "/" (Home for a signed-in user, else the sign-in page), not the run. Whether a share link's visitor
  should get the run: the user's.
- **The browser's own install offer**: Chrome and Edge offer to install the site by themselves (an icon in the
  desktop's address bar, "Install app" in Android's menu, possibly a bar at the bottom of a phone's screen after some
  use); a `beforeinstallprompt` handler in the bundle would hold it back, not on the server's pages. The user's.
- **A share link's "too large" page has no next step** (round 7's A6 kept it: Back is not offered to a share link's
  visitor, and "Try again" cannot help).
- **"Update Find-a-Line to open it." shows on the public site too** (a store of a newer format), where the visitor
  cannot update anything.
- **One form of a date per screen**: Compare's rows write "2026-11-24", the view's head "24 Nov 2026".

### Step 3c of the result view: the design review's list (2026-11-17)
The design reviewer read the whole view (docs/design-review.md) on its tree before the last fix rounds: nothing
blocks it behind the flag; these come before the view becomes the default. Two small ones were fixed before the merge (focus rings, unused
texts), and one was not a defect. With step 3c, beside today's features and the search area's outline (the user:
"4. a"). **Done in round 6** (2026-11-20 to 2026-11-22), each as the line after it says:
- The phone's first look puts the hint before the result (spec-view B.2 item 12): the headline and the top block
  first, the hint after; needs the user's word. *Closed: the hint stays first, as a plain line (the plan's 7 a).*
- Numbers pile up on the map at Best 30 and in the fan: measure how many overlap by a quarter, a third, a half of a
  box at Best 10 / 30 / 100 on the reference runs; the user picks when a number is left out. *Done:
  `tools/view_numbers.py` measured it; the user picked a third of a box, for the fan's numbers too (N1 b, N2 a;
  DESIGN.md row 115).*
- Values under marks and controls at Area (a square's value under a pick's diamond or the shore chip; on a phone on
  its side the scale over the shore chip). *Values done (`SpotMap.valueAt`: the square's middle, else the first clear
  place of eight inside it, else left out); the coarser chip no longer over the scale; the sideways phone's pair is a
  known bug (P c), behind the upright notice since gate 2.*
- The selected line under the phone's sheet after the sheet rises (to verify: the picture's selection was made by a
  script). *Verified 2026-11-20 on Playwright's iPhone 13 and Pixel 7 (the line tapped low was under the sheet at
  half); fixed by `useSheetKeeps`, and since the user's G-E a a line keeps one end in view by a pan at the same zoom.*
- Help only in tooltips (the level switch, Best, "Top level only", the column heads): a "?" each on touch. *Done: the
  map's one "i" and the list's two (DESIGN.md rows 102, 118).*
- One "?" shape for three meanings (cannot tell, help, the hint's reopen). *Done: the kit's info icon for help, the
  rope for the hint (row 14).*
- Words: "Held by you.", "choose 100", "Clear.", "Height diff.", "anchor squares", "pick"; the status texts are the
  specification's and need the user's word. *Done: the user's W1 to W14 at gate 1 (spec-view B.2 "as built in round 6").*
- Counts that compete on the desktop's first screen, and "hidden by filters" when only "Top level only" hides.
  *Done: the header's line count dropped (W8), "5 965 hidden by Top level only" (W7).*
- Over trees by colour alone in the lists, the fan and the table of spots (docs/DESIGN.md R4.2). *Done (row 7).*
- "No line passes the filters." without a next step. *Done: "Loosen one, or clear all." with "Clear all" (W9, row
  120).*
- Best greyed at Area without a reason on touch. *Done: the reason in the map's help (W11).*
- docs/DESIGN.md R5 to R7 (the type, radius and spacing scales) against the accepted mock-up: the user settles which
  holds. *Done by the UX task's pilot and G2 (rows 87 to 89).*
- The 44 px rule on touch (R2) and the smallest text (R1): the view's controls and text listed in docs/known-bugs.md
  (the user: "2. a"). *Done in the states `tools/ui_shots.py` measures, but for the kit's chip and the measured profile's
  two fields; the filter editor and More filters (today's components, no ui_shots state) are left: known-bugs.md,
  "Line volume, round 6". They have states since round 7 (`c-view-editor`, `c-view-more`, `c-view-more-end`), with
  the same qualifier as the list above.*

### An access grid that needs less memory (the user, 2026-11-16; closed 2026-11-26)
The user, on a search too wide for the mark: "add to roadmap for better algorith with lower memory cost". *Closed
2026-11-26 (tag `history/access-memory`; docs/performance.md, "Less memory for the grid in blocks"): the regions found in
strips with no label array of the grid, exact percentiles without the gathered heights, the masks as bits in files,
blocks only where the search area is, the open-ground passes cropped to own-data land. The rule in blocks counts 4 B
per pixel of the grid and 0.14 GB (12 B before) and 50 B per pixel of a window; in a compute slot the mark is left out
from a box of 34.2 km at 1 m and 69.1 km at 2 m (computed; 20.0 and 40.5 before); the wide box's stage 249 s against
383 s; 0 pixels differ everywhere.* Of the candidates of the first build: labels by strips and exact percentiles
built; skipping blocks without an anchor is the entry below; a smaller walk (float32 or quantised distances, 8 B of
a window's 50) not looked at; the one-pass gather in part: the batches of flat regions under `GATHER_PX` stay, but a
batch reads only its regions' strips and boxes (their records), not the whole grid.

### Blocks without an anchor (E2): a possible option (the user, 2026-11-24)
The grid in blocks computes every block whose core holds a pixel of the search area (E); the grid is read only at
the anchors, so a block with area but no anchor could be left out too. The user: "ok skip E2 for now - save it as
possible option in the future". Counted (2026-11-24, `tools/perf_access.py`; blocks with the area, then those with an
anchor):

| Block side | The Gozo coast (126 Mpx) | The Tatras circle (43.6 Mpx) | The coasts of Malta and Gozo (1 217 Mpx) |
| --- | --- | --- | --- |
| 500 m | - | 141 -> 139 of 196 | 568 -> 470 of 4 964 |
| 1 km | - | 43 -> 42 of 49 | 216 -> 200 of 1 258 |
| 2 km | 22 -> 21 of 40 | 15 -> 14 of 16 | 83 -> 80 of 323 |
| 4 km | 10 -> 9 of 12 | 4 -> 4 of 4 | 32 -> 31 of 90 |
| The rule's own side | 4 -> 4 of 6 | 4 -> 4 of 4 | 17 -> 17 of 30 |

So it skips nothing at the block sides a search gets with room in its budget, and up to 17 % of E's blocks at the
smallest side (a grid at the rule's limit). No memory moves; it saves the blocks that hold area but no anchor. How it
could be built: `block_grid`'s `needed` takes the anchors' pixels where they are known before the grid is made: a
search of one grid (`search._lines` finds them first) and a web job of a tiled area (`search._estimate_tiles` finds
every tile's anchors and drops them); a tiled search on the command line has no estimate and would stay at E or pay
step 2 once more (over the coasts of Malta and Gozo's 19 tiles 47.9 s, indicative). It touches `_lines`,
`_estimate_tiles` and two lines of `search_lines`; a block left out by mistake fails the search (`access.at` on a
255), never a wrong mark.

### The access grid: what the task of 2026-11 leaves
- **The mask loops' fresh arrays:** the two open-ground mask loops took 45 million first-touch faults on the coasts
  of Malta and Gozo (about 150 B of fresh arrays per pixel of the grid a pass), counted on wave 2a's code before the
  strips were cropped, so their seconds followed the machine's free pages; on the final code they take 22.3 s against
  the base's 76.4 to 76.7, their faults not counted. Buffers kept across strips might remove them (not tried).
- **`_Mask.window` reads its rows whole** (ceil(width / 8) bytes a row): on a wide grid in small blocks about 2.8
  times a mask's window bytes, about 100 GB from the file cache at 36 000 pixels wide in blocks of 500 m (computed).
  Reading only a window's byte range of each row would remove it (not tried).
- **int64 labels, a variant measured and not taken:** the pass 0 to 2 % of the stage faster, the regions' traced
  peak 32 to 48 MB higher (over the bound of 196 MB in the made-up worst strip); taking it means a full fuzz and the
  bound restated (docs/performance.md, "Measured and not taken").
- Not measured: a wide grid of float heights; Linux on a wide grid (the constant is Windows's there, computed).

### Step 1's label array of the whole grid (the user, 2026-11-24)
The next task after the access grid's (the entry above). The user: "add step 1's label array to the roadmap, as a
next step after this session". Nothing started.
- **What it is.** A tiled search runs step 1 once on its whole grid, in strips of rows (`search.search_lines`:
  `prepare_data(strips=True)`; "Very large areas", *Step 1 once per area*). The grids stay memory-mapped in the work
  folder, but three fillings label their regions in one int32 array of the whole grid held in memory, 4 B per pixel
  of the grid (`sources/filling.py`): the lakes (`_fill_water_rows`, only with a lake), the gaps filled from another
  grid (`_fill_rows`) and the gaps at a border (`_border_gaps_rows`).
- **Measured** (2026-11-23, gate 0 of the access grid's task, with its tool `tools/perf_access.py`; Windows, 7
  cores, the private bytes above the process's start):
  - the coasts of Malta and Gozo at 1 m, a grid of 36.1 × 33.7 km (1 217 Mpx), under a budget of 18 GB: 5.08 GB,
    4.18 B per pixel of the grid, the peak in the gap filling; step 1 took 272 s and its work folder 31.6 GB;
  - the Gozo coast at 1 m (126 Mpx) under a compute slot's budget: 0.65 GB, 5.15 B per pixel, in both runs.
  The working set beside them is 22 to 23 B per pixel: file pages of the memory-mapped grids.
- **Why it matters.** No memory check of a plan counts these bytes (read in `plan_search`, `_check_tiles` and
  `estimate_search`): the tiles are sized per pixel of a tile (`PIXEL_BYTES`), the estimate counts the work
  folder's disk. On the public site `box_mpx_max` (550 Mpx since 2026-12-14, 500 from 2026-12-09, 190 before;
  docs/performance.md, "The public site's `box_mpx_max`") bounds the whole grid of an area's search, so the array
  stays within about 2.8 GB there (computed from the two measurements: 5.15 B a pixel; 2.6 GB at 500 Mpx, under 1 GB
  at 190); a search without limits (the command line, the local app, an administrator) is bounded only by its
  machine. The limit of 200 km² on the area (100 until 2026-12-14) does not bound the array: it follows the box. The
  disk checks look only at the space free when a job is added and when a phase starts (`free_disk_gb_min`), not at
  the work folder the search will need; the public margin is 30 GB since 2026-12-09 (20 before; the user's choice),
  above the largest work folder a box of 550 Mpx can need by the search's own estimate (29.4 GB; 26.8 GB at 500 Mpx;
  docs/performance.md, "The public site's `box_mpx_max`").
- **Its place.** It is the ceiling right behind the access grid's: an access grid under about 4 B per pixel of the
  grid gains no wider box until this array is gone too. The country layer is not touched: each of its tiles runs
  step 1 on the tile's own grid, inside the worker's budget (`country.COUNT_PIXEL_BYTES`).
- **Candidates**, none evaluated; each leaves every checksum of the regression set as it is:
  - **The array memory-mapped in the work folder** (effort low), as the access grid's labels were until 2026-11-26:
    the 4 B per pixel leave the private memory for file pages and 4 B per pixel more of disk; the reads per region
    then go through the file.
  - **Regions labelled strip by strip and joined across the seams** (medium to high), no array of the whole grid:
    built for the access grid's own regions (`access._Regions`, 2026-11-26); whether that code can serve here
    depends on what each filling needs of a region (its ring, its median, its level).
  - **A term for step 1 in the plan's memory check** (low): a search that cannot fit is told so before it starts.
    It changes which searches the public site accepts, so the user decides.
- **First step:** a wide box in the worker's container under a slot's limit, to see what happens today; then the
  choice among the candidates.

### The public site's search limits (the user, 2026-11-28; specified 2026-12-03, the six builds built; the limits answered 2026-12-14)
The task checks the limits of `settings.PUBLIC` against measurements and looks for what would raise them. Decided so
far by the user: `anchors_max` 3 → 6 million (2026-11-29) and `area_km2_max` 50 → 100 km² (2026-11-30; 200 since
2026-12-14, below; docs/performance.md, "The public site's `anchors_max`" and "The public site's `area_km2_max`").
Open from both: a request for "everything" or for long lines on steep ground is now refused only at the estimate,
after minutes of a compute slot: **a cheaper estimate** (the 2 % sample computes the free directions twice per
anchor; a refusal before the sample where the anchors and the goal already tell) is one of the candidates the task
evaluates next. `box_mpx_max` (190 Mpx from 2026-12-01; 500 Mpx from 2026-12-09; 550 Mpx since 2026-12-14, the user's
choices) refuses an area whose grid over its bounding box is larger, because step 1 of a tiled search holds and
writes that whole grid (docs/performance.md, "The public site's `box_mpx_max`"; the entry "Step 1's label array of
the whole grid" above). `lines_max` went from 1.5 to 3 million on 2026-12-09 (docs/performance.md, "The public site's
`lines_max`"); `search.LINE_BYTES` went from 900 to 1 000 B with it (the user's choice of 2026-12-09).
The user's choice of 2026-12-01, "Two slots now, budget next": the public worker computes two searches at once until
**the worker's shared memory budget** is in (`Limits.memory_fixed_gb`, `memory_pixel_bytes`; docs/performance.md,
"The worker's shared memory budget"): a computing search starts only when what it reserves (a fixed part and a
part per pixel of its whole grid) fits beside the searches computing, the head of the queue waits for room and
nothing behind it starts first ("They wait too"; the head by today's order at every start, "As built": a held
search is passed only by one that ranks ahead of it then, a search of a user with fewer searches downloading or
computing, so only while its own user has another one downloading or computing, or one added earlier), and three
slots were to return with it (two stay: the user, 2026-12-09, "Two slots are the site (Recommended)"). Three slots
would then need a lower line limit or more memory: the largest public search (a
grid of 64 Mpx and 3 million lines) needs about 6.6 GB by `search.memory_needed`, a slot of three in a worker of
20 GiB with two download slots about 6.0 GB (`search.slot_memory`; computed). The budget's first values (1.0 GB, 125
bytes a pixel) were asked again once the storage question (direct I/O) was settled ("Set them after direct I/O"):
answered on 2026-12-13 (below).
**Specified** (2026-12-03) **and built**: [search-limits/spec.md](search-limits/spec.md), six builds in a fixed order,
each measured in docs/performance.md.
**In beside the builds** (the user, 2026-12-05): the worker's `GLIBC_TUNABLES: glibc.malloc.hugetlb=1` in
compose.yaml, transparent huge pages for the memory glibc hands out (docs/performance.md, "Huge pages for the
worker's own memory").
**The check of 2026-12-06, answered** (2026-12-09): the memory a line takes (`search.LINE_BYTES`, 900 B), read once
above the constant on a 1.5 km circle (1 104 B a kept line), was measured with its own tool
(`tools/perf_slot_memory.py`) on several shapes: slopes of 361 to 870 B a kept line, 640 B on that circle by the same
reading, and in a Linux container of the worker's shape 979 and 881 B by that reading (992 and 973 B against the
unique sets at step 2's end; single runs of one pair; docs/performance.md, "The public site's `lines_max`"); the
constant went from 900 to 1 000 B (the user's choice of 2026-12-09, "Raise to 1 000 B").
**Kept for later, the user's choices of 2026-12-03** (the specification's sections 8 and 9 have the reasons): a
search handing back the memory of the files it has written as it goes ("Keep for later": looked at only after
the build that removes step 1's own files is measured on the server). `box_mpx_max` and `lines_max` were answered
on 2026-12-09 (above).
**The budget's two values, answered** (2026-12-13): 3.0 GB and 45 bytes a pixel (were 1.0 GB and 125), the user's
word "3.0 GB + 45 B a pixel (Recommended)", asked after the build in which the access mark also weighs its blocks
in files where its grid is made at once was deployed and measured (the user, 2026-12-09: "Evaluate the access rule
first", then, after the evaluation on a branch that is never merged, "Build it"; built 2026-12-11, blocks in files
only where no way from memory is taken: docs/search-limits/spec.md 5.7) and the cases were measured again; two
compute slots stay (the user, 2026-12-09: "Two slots are the site (Recommended)").
**The area, the longest line and the box, answered** (2026-12-14): `area_km2_max` 100 → 200 km² ("200 km²
(Recommended)"), `max_length_max` 2000 → 3000 m ("3000 m for everything", chosen over keeping 2000 m and over 3000 m
for circles only), `box_mpx_max` 500 → 550 Mpx ("550 Mpx (Recommended)": the coast of the island of Malta at 1 m is a
box of 532 Mpx), asked together after the line limit with what they let through measured on the development PC at the
share of two compute slots (the user, 2026-12-09: "Lines first, then both"; docs/performance.md, "The public site's
`area_km2_max`", "The public site's `max_length_max`" and "The public site's `box_mpx_max`").
**Open after them:** the download limit for larger areas (`download_mb_max`, 3000 MB a search, unchanged: a compact
square of 200 km² is over it for 16 sources while nothing of it is cached, two of them Japanese and off the public
site, against 9 at 100 km²: computed); and a search of an area with long lines against the computing limit
(`compute_seconds`, 2 hours): lines to 3000 m cut an area into many more tiles, so such a search holds a compute slot
for a long time and on a slower machine can reach that limit, where it is stopped. Neither was measured on a server.
**Not built and not specified** (never offered at the gate; each would need its own measurement first): a search
of one grid keeping the estimate's free directions for its own pairs (0.4 to 3 s a circle, indicative; about 72
bytes an open anchor held through the access stage); prominence and drop left out of a one-grid estimate too (the
work is moved, not removed); the tile loop reading the free directions the estimate's pass computed (an estimate
of 1.7 s on the coast case and 9.4 s on the steep square; a file per tile). **Seen while measuring, not
followed** (the development PC, indicative): the estimate's pass copies every grid of a tile, water and coverage
too, which its sample never reads, and `helpers.downslope` is computed in both passes; the numpy part of
`linesearch.evaluate_lines` runs on the main thread (about 5 s of the steep square's step 3); the flushes of step
1's memory-mapped grids take about 3.3 s of the coast case's step 1. What was found and is a fault:
docs/known-bugs.md, "The search limits task: found on the way".

### Parked ideas of the line-volume task
Written down, not evaluated: 153 ideas parked at gate 2 (2026-11-13) and the items parked at gate 3 (2026-11-14). Each
keeps its id and title from the task's idea board (F: files and sending, K: what a line is, O: other, S: the search,
T: the search form and its texts, V: the view).

**Parked at gate 3 and by the specification**
- S-40 Admit large searches to a heavy lane
- S-28 Keep step 1 for a quick retry
- K-03 Lines you can slide between are one line
- K-10 Line prominence: keep lines that stand out
- Caps in the search: 10 lines per spot stored by mean height (G-12 b), or K-13 Beaten by a margin, not by a
  hair, stored (G-12 c)
- Patches of a kept line: K-04 A line becomes two anchor patches with ranges; the count, ranges, anchor patches
  and three examples (G-03 c)
- K-07 Guidebook order: sector, wall pair, span, variant
- F-21 Data and grouping in a Web Worker (revisited)
- F-20 Grouping core first, details later
- F-13 Keep opened runs in the browser (OPFS)
- F-31 Light view for share links and phones
- F-24 Tiered result for tens of millions of lines
- K-33 Three nested results by rigging
- F-32 Exports people can open (filtered exports, GeoPackage, KML)

**Lines that need the zone or A-frames**
- K-31 Zone-only lines: one per place
- K-32 Zone and A-frame lines as counts
- O-04 Run difference: only what a setting added
- S-18 Budget filled by the rigging a line needs

**Fewer, better anchors**
- K-29 Anchors need a wall under them
- K-55 Coarse places, one polished line each
- S-20 Cap partners per anchor and direction
- S-22 Coarse pass first, fine pass where it pays

**What counts as the same line**
- K-02 Distinct lines as small classes under spots
- K-09 A stable name for a line
- K-37 Fans: partners thinned by angle
- S-14 Per 5 m pair: best and highest line

**Which variants a place keeps**
- K-11 Unbeaten on clearance and length per spot
- K-12 The filter-proof set of lines
- K-38 A spread-out sample per spot
- K-51 A clear line beats its twin over trees
- S-15 Keep each place's Pareto front while searching
- S-17 A fair random sample per place, with counts

**Stacked levels and easy access**
- K-20 Easier to reach wins in a stack
- K-21 Snap a line up to the top edge
- K-24 Paths from OpenStreetMap as the access measure
- T-16 Ease of access as order, not filter
- V-19 Wall section: a spot's levels side-on

**The good line and its tests**
- K-15 The middle of a family, not its edge
- K-34 Least rigging wins among near-identical lines
- K-35 The most riggable line stands for a spot
- K-41 Quality tiers for lines and spots
- K-42 A good-line score with a visible recipe
- K-43 Line kinds: highline, midline, waterline
- K-44 Known lines as the private referee
- K-45 Learn what a rigged line looks like
- V-34 'Rigged nearby' badge without the line

**A cap on the result**
- K-39 A line budget shared out among spots
- S-11 Line budget: keep the best N
- S-12 Budget with a quota per place
- S-16 Thin the densest places only, as needed
- S-26 All lines below the limit, a budget above
- S-48 A budget in bytes from the size targets

**Place records, variants on demand**
- K-48 A spot record instead of a spot's lines
- K-54 The span map: a family as a picture
- S-30 Save places with summaries, not lines
- S-31 A place's variants recomputed on request
- V-56 Distinct lines first, variants on request

**Estimating lines before the search**
- S-04 Counted pre-flight between download and compute
- S-05 Line estimate in the form for cached places
- S-08 Open-direction share as a cheap warning
- S-09 Estimate from earlier searches and a model
- T-21 A sample count in the estimate

**Size told before Start**
- S-06 What-if table from one count or sample
- T-12 A size chip on every preset card
- T-18 Size meter: light, heavy, too large
- T-20 "What would help most": one-click lighter settings
- T-23 Refuse a too-large search at the estimate
- T-27 Edit shows the last outcome and the risk
- T-45 Help texts with measured multipliers
- T-46 Intro and limits name the line limit
- T-47 The command line gets the same warnings

**When a search reaches the limit**
- F-27 Store appended while the search runs
- S-01 Evaluate pairs while searching: a real early stop
- S-02 Line order independent of the visit order
- S-07 Refuse by projection, not by the count
- S-23 At the limit, keep what was found
- S-24 Even visit order, so a stop covers everything
- S-25 Promising anchors first (anytime search)
- S-49 A refused tiled search keeps its finished tiles
- T-26 Keep and show the partial result
- T-29 Live count of lines while searching
- T-30 "Stop and keep" during a search

**After a refusal or nothing found**
- S-27 A refusal leaves a density map
- T-24 Refusal texts that name the multipliers

**Run files and exports**
- F-06 The hand-over files become the saved run
- F-28 A tiled run's tiles are its store
- F-33 Export built in the browser from loaded lines
- S-43 Write each result file in parallel shards
- S-45 Store lines while searching, text files later
- S-46 Faster text building with a library

**Compact encoding of lines**
- F-36 Anchors as grid pixels, coordinates rebuilt exactly

**A big run into the browser**
- F-02 Read data.js as bytes, parse in blocks
- F-03 data.js written in parts under the limit
- F-11 nginx sends run files after the app's check
- F-14 Lines saved in grouping order: exact progressive spots

**Opening a large run safely**
- F-01 No script fallback above the limit
- F-15 A small first-view file, then the rest
- F-39 Overlays and comparisons from spots only
- O-03 Place links: share one place
- O-05 A size class per run, each with a way to open
- S-47 Tiles shown as they finish
- T-35 Open the light version by default
- T-36 Share link visitor: a summary first

**Big results in levels and pieces**
- F-16 Spot members in chunk files, loaded on open
- F-17 The worker filters and groups big runs
- F-18 Where 'small' ends: one line for static
- F-22 A range-readable run file with a spot index
- F-23 Zoom pyramid: density far out, lines close up
- F-40 A SQLite file per run on the server
- O-01 Three levels, each with its own budget
- S-29 Count first, lines where the user asks
- V-37 Overview-only result, lines per place

**Calm map: surface or fewer lines**
- V-02 Line footprint: where webbing would hang
- V-03 One best line per screen cell
- V-04 Spots shown by isolation, like peaks
- V-06 A spot drawn as a ribbon
- V-13 Stroke width and opacity carry counts
- V-18 Grouping distance follows the zoom
- V-46 Draw the typical line, list the best
- V-51 Bundled trunks across a gap

**Walls, gaps and anchors**
- K-08 The anchor graph: standing places joined by spans
- V-07 Anchor edges coloured, lines on demand
- V-38 Unrolled coast: a strip of the wall
- V-40 Wall-to-wall matrix

**Inside a place: direction and choices**
- F-25 Stored summary per spot, with a direction rose
- V-09 Direction rose at a spot or anchor
- V-10 Rose with rings: direction by level
- V-11 Compass filter for bearing
- V-17 Drill into a spot: sub-spots on demand
- V-41 Edge-to-edge chart of one spot
- V-47 Sketch or lasso to filter

**Where to start, how to choose**
- V-25 Calm first view, expert switches
- V-42 Scented filters and result chips
- V-43 Shortlist tray and side-by-side compare
- V-44 Sparkline and mini rose per list row
- V-48 List follows the map by default
- V-53 The view in the link
- V-55 Hover peek: a place's facts on the map

**On a phone**
- V-27 Phone: swipe cards under the map
- V-29 Phone: labels fanned around the finger
- V-30 Phone: 3D 'lines from a point' on
- V-54 Phone legends fold to chips

**Basic and Advanced search**
- T-02 Basic cut by experience, not by goal
- T-03 Basic cut by terrain type
- T-22 Ask for the result's size, not settings
- T-42 Soft guardrails in Basic
- T-43 Phone-aware Basic

**Goal presets**
- S-35 Basic presets that bound the count
- S-36 Measure presets with counts before choosing
- T-48 "Search like this" from shared runs

**Storage, memory and huge runs**
- F-29 Old large runs compacted, favourites kept
- O-06 Pin to keep: runs expire, places stay
- S-37 A memory check for every search
- S-39 Step 1 of large areas within the budget
- S-41 Check the run quota before saving
- S-42 Lines on disk for very large local runs
- T-37 Storage in searches, largest first
- T-44 Confirm before an uncapped heavy search

**Other**
- K-46 Favourites as votes for places
- O-07 Field verdicts on lines
- O-08 The layer as the public first screen
- S-10 Estimate from the country cube where one exists
- S-19 Budget floor fed back into the kernel
- S-50 Pixel checks of lines on a GPU. Measured for the country layer's count by a spike (2026-12-06 to 12-08,
  nothing built): both walks give the CPU's results on the card; a heavy tile alone is 1.25 to 1.36 times shorter,
  four workers sharing the card about 2 times, bound by the card's double-precision speed
  (docs/performance.md, "The pair search's pixel walks on a graphics card"). The user, 2026-12-08: worth a build
  plan for a GPU worker, then "Specification only". **Specified, not built**:
  [gpu-worker/spec.md](gpu-worker/spec.md) (`_evaluate`'s walk on the card for `country run`; a whole run about
  1.25 to 1.4 times shorter, an estimate). The build waits for the line-volume decisions and the user's word.
- S-51 The same sample also predicts 'no lines'
- T-31 Nothing found: show where lines were lost
- T-32 Nothing found: one-click relaxations

## Done: the no-fall zone at the ends and the A-frames (2026-11-06/07, branch `end-zone`)

The search missed lines in less steep terrain: every pixel between the anchors had to lie below the limit
(formula: `min(e1, e2) − 0.15·d − 6 m`; sag: the chord less the sag and the fall zone), so one metre from an
anchor the ground had to be 6.15 m lower already, a face of 81° or more. The user's two ideas (2026-11-06):
the first metres from each anchor tested less strictly (a **no-fall zone**: the loaded webbing must still clear
the ground there, but nobody falls that close to the anchor), and **A-frames** lifting the anchor point.

- **The rule** (`helpers.end_zone_rule`, every kernel and reference): a pixel passes when its strict margin
  `limit − terrain` exceeds `−lift − δ·[in the zone]`, `δ` the fall allowance (6 m under the formula, the fall
  zone under the sag model; `end_clearance` 0: the loaded webbing clears the ground). The limit's arithmetic is
  untouched, so at `--end-zone 0 --anchor-lift 0` (the defaults) every file and checksum is as before. The zone is
  `min(end_zone, L/4)` from each anchor (`ZONE_CAP`: a 30 m line keeps strict pixels at 20 m of zone); the lift
  is the same at both ends (a lift at one end only stays with the `structure-anchors` branch, 9e154d6).
- **Decided by the user**: zones up to 20 m ("do not check more than 20 m"), the test setting 5 m with 2 m
  A-frames, which are the public site's limits (`END_ZONE_MAX` 5, `ANCHOR_LIFT_MAX` 2; the command line allows
  20 and 3); the chart's zone look A (shaded bands with a dashed edge), the A-frame posts, the pill "needs
  A-frames of h m · without the no-fall zone: h' m", a filter "A-frame needed ≤ h" with a switch "without the
  no-fall zone", the details' Rigging row; no label may overlap another (`viewer/src/labels.ts`).
- **What a run keeps**: two values per line, `lift_needed` (the smallest A-frame that makes it valid with the
  run's zone, at most the run's lift) and `lift_no_zone` (without any zone, uncapped), from the smallest strict
  margin per bucket of a ladder (`zones`: the zone and the core) that `find_valid_lines` returns; exact for any
  lift, equal to a re-run (`tests/test_end_zone.py`). They go into `lines.csv`, `lines.geojson`, `data.js`
  and `lines.js` only when the run has the options (`ends` in the head), so runs without them stay byte for
  byte; the favourites carry them as optional values. With the options on, exactly tied lines (clearance and
  length: the first step from an anchor sets the clearance for many) are ordered by their anchors' pixels
  (`search._fixed_order`), so tiles give one grid's rows in one order. No migration: optional keys only.
- **Heights**: with A-frames the webbing stands `lift` higher, so `height_max`, `height_mean`, `high_pct` and
  a profile's `max_height` include it (added last, only when not 0).
- **The quarry lake** (49.80640, 19.57644, r 300 m: the user's test place, several 250 m+ lines expected across
  the water): today 0 lines at 45°, 35° and 30° (9 anchors with an open direction); zone 5 m: 992 lines,
  206 of 250 m or more, 8 spots; 5 m with 2 m A-frames: 11 849 lines, 3 321 of 250 m+, 22 spots;
  A-frames alone (even 2 m): 0. Every long line there needs the zone; the A-frames add spots. Żabi Koń at
  45°: 1 664 lines today, 146 484 at zone 5 m, 664 391 with 2 m A-frames too, 2 566 835 at 20 m / 2 m
  (`tools/end_zone_study.py`, local/end-zone-2026-11-06/study/).
- **Cost** (docs/performance.md, "The no-fall zone and the A-frames"): at the defaults nothing changes (the
  comparison subtracts exact zeros; measured with `tools/perf_profile.py`); with 5 m / 2 m the pair search
  visits every anchor's neighbourhood (the ring screen of a 1 m grid is decided by relaxed rings) and the lines
  multiply: the public site's `lines_max` and the memory budget refuse the largest searches sooner.
- **The country layer**: counted on sk-sulov's layer bands with and without the options (the table in
  docs/performance.md): lines ×3.1 (S ×166 from 44 k, M2 ×2.8, L ×1.5-1.7), spots ×1.4, tile seconds ×1.35,
  CPU ×1.6, memory unchanged, so about 22 CPU-h and 65-75 min for Slovakia if that square stands for the
  country; the cube's two fields of word B for the next recount are drafted in
  docs/country-precompute/contract.md, section 6 ("The key v2"); whether Slovakia is counted at the superset
  is the user's decision on those numbers (extra computing: the rule of 2026-11-05).
- Not done: a lift at one end only (towers: `structure-anchors`), the zone drawn in 3D, a lower default slope
  threshold for gentle terrain (priority 2 above decides the threshold per resolution; the end zone's gain at
  the quarry was the same at 45°, 35° and 30°).

## Done: shore faces from the surface model (2026-11-04)
- *What was seen*: in the 3D view a sea cliff of Gozo (Ta' Cenc, 36.018828, 14.246257) cut off sharply: a wall from the
  terrain's last pixel (20-50 m) straight down to 0 m.
- *Cause*: Malta's DTM 2018 has no data on the lower 5-15 m of its cliff faces (no ground returns), the DSM has it and
  equals the terrain there (bare rock: within 1 m on 84% of the coast's pixels where both have data); the OSM coastline
  runs 5-10 m inland along the cliff's top edge; `fill_water` set every pixel without terrain data within `--shore-buffer`
  (20 m) of the mapped sea to 0 m and `fill_gaps` leaves that zone alone. Along the coasts of Malta, Gozo and Comino
  (231 km, every cached tile): 202 cliff places with 26 526 pixels above 20 m set to 0 m (Dingli, Hal Far, Fomm ir-Rih,
  Ta' Cenc, Dwejra, Ghasri, Xlendi, Sanap), and 57 ships, moles and rock platforms that must stay at 0 m.
- *Options*: A the face from the surface model; B a guessed slope from the data edge to the coastline; C the exact
  shoreline from the surface model's sea surface; D `--shore-buffer 0` with FABDEM on the face; E a new source (the LiDAR
  point cloud, EMODnet); F the 3D view alone drawing the surface model there.
- *Decided* (the user, 2026-11-04): A + C. `sources.filling.fill_shore_from_surface` before `fill_water`: in the sea zone,
  where the terrain has no data, the surface model's sea surface (`water_with_data` on it) stays for the sea fill and the
  pixels above it reached from the terrain's data edge downwards (8 neighbours, each at most `FACE_TOLERANCE` 1.5 m above
  the neighbour it is reached from) take the surface model's heights; they are filled data (`filled_m`, `Data.covered`), not water, and no seam
  (the anchors at a cliff's top edge stand next to its face: as a seam they were lost, R15 606 -> 1 lines); the 3D patch takes the run's surface model for this (no obstacle surface). No migration: runs
  from before keep their files, a profile or patch computed again follows the new rule.
- *Done (2026-11-05)*: the uncertain shore shown live for the part of the map in view, not as
  one warning for the whole run: the run saves the shore segments where the terrain model had no data at the foot
  (the face taken from the surface model, or the sea fill standing in for it), the map draws them as a layer and
  counts the metres in the visible bounds on every move; per line `filled_m` already counts the faces. The user's
  own recognition in the 3D view is the reference: long vertical streaks of the draped orthophoto from the top edge
  straight down to the sea surface (a wall of one pixel's width per colour column), very clear to a person. Whether
  that can be detected automatically: the sea-fill rim (a water pixel whose terrain neighbour stands more than
  `SHORE_RIM_MIN` 5 m above it, `sources.filling.shore_rows`) is the same thing in the data, and it is what the run
  records (`shore_segments`: bands of the two kinds, the face from the surface model and the sea standing in) for
  the map's layer and note of the metres in view, and what the 3D view hatches from the patch's kinds; a detector
  from the heights alone (`view3d/shore.ts` `detectWalls`, a sample at the sea's level next to one 10 m higher)
  finds on Ta' Cenc 1 094 samples, 371 of them among the data's 3 367 (the rest stand at the foot of faces taken
  from the surface model, which the data count as explained, and the data also hold the faces themselves and the
  rims between 5 and 10 m): the data's kinds are what is shown, the detector a check of the "sea" kind.

## Done: the surface model above the terrain on steep rock (2026-11-02)
- *What was seen*: on bare rock nearly every line was marked as over trees or buildings (Cwm Silyn all 2854 lines,
  R27 Dinorwig, R40 Preikestolen 105 150 of 125 054, R41 Stawamus Chief all 19 348, R42 Castle Hill 2208 of 2238,
  the Tatras, South Tyrol); with `--nmpt reject` nearly every line from a wall was lost.
- *Cause*, two mechanisms: (1) a pixel of the surface model holds the highest point of its area while the terrain
  model holds the ground at its centre, half the pixel times the tangent of the slope on a plane, up to the wall's
  height where a wall crosses the pixel; a line needs a drop of 6.15 m to its first pixel (formula, 1 m), so that
  pixel is on a face of 81° or more and its surface stands about 3 m above the line's limit; (2) the rims of the
  surface model often stand 1-4 pixels beyond those of the terrain model (ground filters cut rims, overhangs and
  block tops; Norway's DOM more than 100 m above its DTM on walls).
- *Literature*: canopy height models (surface minus terrain) are known to be distorted on steep slopes (Khosravipour
  et al. 2015; the lidR book: raster subtraction less exact than normalising the points), practitioners see "trees"
  on cliffs (LAStools forum) and fix the classification of the points by hand; ground filters take cliff faces for
  objects (Pack et al. 2012); the progressive morphological filter's threshold grows with the slope and the window
  (Zhang 2003, PDAL `filters.pmf`); power line clearance uses classified vegetation points, not rasters; IGN's MNH is
  MNS minus MNT. No raster-only standard fix was found.
- *Measured* with `tools/obstacle_study.py` (the regression places with a surface model, Cwm Silyn, Dolina Złomisk,
  Mały Kieżmarski Szczyt, Mnich, Zamarła Turnia, Giewont, Sokolica and 38.658, -0.038 in Alicante; 602 115 marked lines, the
  production kernel checking every count): the envelope of 1 pixel (3 x 3) removed 58 % of the marks whose pixels
  CHMv2 and WorldCover call bare rock, 2 pixels 86 %, 3 pixels 94 %; a slope tolerance (as the morphological
  filter's), a slope mask, a zone around the anchors and CHMv2 did worse. Marks before the rule / with a radius of
  1 / 2 / 3 pixels: Cwm Silyn 2851 / 2266 / 256 / 18, Mnich 11 337 / 1901 / 21 / 3, Dolina Złomisk 896 / 511 / 71 / 20,
  Zamarła Turnia 56 364 / 27 396 / 7885 / 1993, Preikestolen 105 150 / 57 286 / 23 915 / 8367; forests: Berdorf and
  Lauterbrunnen unchanged, Będkowska 52 486 / 52 426 / 52 401 / 52 373, the Bode gorge 8495 / 7094 / 5063 / 4125.
- *Decided* (the user, 2026-11-02): radius 2 pixels and 1 m above the envelope (`obstacles.py`: `RULE`), balanced
  between marks left on rock and trees lost; water filled where the terrain model had no data never an obstacle
  (Malta's cliffs: the foot filled with 0 m, the face in the surface model); FABDEM + Copernicus compared as they are
  (`Source.obstacles`); the rule recorded in run.json (`params.obstacles`), a profile computed again uses its run's
  (runs before it: the surface model as it is); no option to switch it off. The regression set re-baselined.

## Done: what was left of the obstacles on rock (measured 2026-11-03/04)
The three sub-items of priority 1 (forest edges right at an anchor, CHMv2 as a layer, the rule on the data's own grid)
shared one cause: no trustworthy judge of what a tall pixel of the surface model is (CHMv2 puts trees on rock), and no
native-resolution data in the study's capture. Branch `obstacles-fine-grid` (tag `history/obstacles-fine-grid`): the
tool, not the rule, changed.
- *The tool* (`tools/obstacle_study.py`, `tools/study_landcover.py`, `tools/study_ortho.py`): the capture records the
  layers' cached files; `analyse` builds the surface model on its own lattice (0.5 m sheets) and warps it onto the grid
  with GDAL's `max` and `med` (what `sources.mosaic` would give with those instead of `average`), so the variants
  avg / max / h (native surface minus terrain, pooled by max, over the averaged terrain) / med / hmed are counted under
  the same rules; two more judges beside CHMv2 and WorldCover: OSM's land cover (a theme `landcover` of woods, forests,
  bare rock and scree as polygons, from Overpass only: a Land's polygons would make the extracts' `themes.json` 100 times
  bigger) and the source's orthophoto at zoom 19 (a green leaf index and the luminance on the grid, thresholds from each
  place's sure forest and sure rock); a verdict tree / rock / unknown / none per line (green counts as a tree only on
  terrain under 50 deg or where CHMv2 at the pixel reaches 3 m: grass and dwarf pine on rims are green too), the lines
  each rule un-marks and keeps by verdict, the subset whose marked pixels lie within 3 steps of an anchor, pictures with
  the orthophoto as a fifth panel and contact sheets per group. Measured on 25 places (the regression places with a
  surface model, the eight of 2026-11-02 and McIntyre Bluff R64) plus seven runs at 2 and 5 m; reports in the main
  checkout's git-ignored `local/obstacle-study-2026-11-04/`.
- *The judges are weak*: the green index separates forest from rock with an overlap of 0.32-0.69 of the references
  (leafless spring imagery in Poland and Lower Saxony, shadow on walls, lichen on granite), seven places have no
  orthophoto service and three no rock reference, so OSM's polygons decide most verdicts, and those are coarse (open
  pine savanna mapped as forest in BC). CHMv2 against the surface model over 62 Mpx of gentle ground: 85 % agree on
  "tree >= 3 m", CHMv2 alone sees trees 2.7 times as often as the surface model alone, |difference| median 3.9 m, p90
  10.4 m, the surface model 1.4 m higher; on steep ground CHMv2 sees trees on 1-7 % of the bare pixels of alpine rock
  (Giewont, Zamarla Turnia, Cwm Silyn) but on 64-96 % in forested crags (Zabi Kon, Bedkowska, Berdorf): it projects the
  forest beside a wall onto it. The contact sheets decide more than the counts.
- *Forest edges right at an anchor* are real where the forest reaches the rim: Hohenstein (R28) about 1400 of 3139
  lines, the Bode gorge (R29) about 3400 of 8524 (the last pixel holds a crown of 7-17 m by CHMv2, 2 of 3 and 4 of 6
  samples trees), Finstermunz 2 of 6; in alpine places (Giewont, Preikestolen, Zamarla Turnia, Cwm Silyn, McIntyre
  Bluff) the "trees" A2 un-marks at an anchor are the rim with grass or dwarf pine. A2+V2 recovers a fifth of them
  (R28 1397 to 1097). A2+T (A2, or CHMv2's tree on WorldCover's tree cover restores the mark) recovers nearly all (R28
  to 265, R29 to 618, R35 2008 to 101) but re-marks rock where CHMv2 is noisy: Preikestolen keeps 33 512 rock lines
  marked instead of 18 669, Trento +1500, Bolechowicka +280; over 17 places 15 700 fewer trees lost against 20 000 more
  marks on rock. *Decided* (the user, 2026-11-04): A2 stays; the loss of some trees right under an anchor in a forest
  is accepted; CHMv2 is not built as a layer for this rule (it remains a candidate for sources without a surface model:
  *United States*, below).
- *The data's own grid*: at 1 m from 0.5 m sheets `max` and `h` add thousands of marks on bare rock (Zamarla Turnia
  +14 485 / +19 829, all rock; Giewont +1378, 936 rock) because geoportal's 0.5 m pixels lie a quarter metre off the
  1 m grid and GDAL's `max` takes every overlapping fine pixel (a 1.5 m footprint); the median stays within a few
  percent of the average and recovers no crowns. At coarser grids the averaged surface hides forest: at 5 m A2 on
  `average` un-marks about 1000 lines over spruce at Giewont (120 of 3196 marked, 1124 with `max`), Bolechowicka and
  Bedkowska lose 19 and 55 lines of real forest, which `max` recovers without dropping any line, while on bare rock it
  adds 10-13 % false marks (Zamarla Turnia 5 m: 19 to 591 of 4246; 2 m: +2962 of 30 864); at 2 m from 1 m sheets Zabi
  Kon gains 106 trees and 7 rock lines. *Decided* (the user, 2026-11-04): `average` everywhere, as before; the
  under-detection of trees at grids of 2-5 m from finer data is known and accepted (`max` from 2 m up was the
  alternative on the table: consistent with the native 2-5 m products, a re-baseline of every such regression place).
- *A height cap* (A2+H: a pixel more than H above the terrain is a wall, not a tree): H60 un-marks 3958 of
  Preikestolen's 23 915 lines (its overhanging walls stand 93-98 m over their foot in the surface model, a ribbon wider
  than the 2 px envelope), H80 2056; forests keep their marks from H60 up; but McIntyre Bluff's surface model holds
  power lines 130 m above the ground (dotted straight lines; swisstopo excludes them, LidarBC does not), which are real
  obstacles a cap would hide. *Decided*: no cap; the overhang ribbon stays A2's known residual.
- *Lauterbrunnen (R19, R20): every line over trees* is a property of the data, not a bug (checked 2026-11-04 against
  the 2022 point clouds of tiles 2635_1160 and 2636_1160): the layers align to 3 mm, and the surface model's strip of
  100-170 m over the terrain at the foot of both valley walls (0.18 % of the pixels, 3 px wide) is vegetation hanging
  over overhanging walls, carried out over the floor by swisstopo's spike-free triangulation (98-99 % of those cells
  have a vegetation point within 5 m of the raster's height); the lines there cross real forest on the floor anyway.
- *Not solved*: overhangs in every 2.5D surface model (the lip over the foot: Preikestolen, Lauterbrunnen), and the
  orthophoto as a judge (a leaf-on index or a texture measure would be needed; the tool keeps both judges for the next
  question).

## Stage 0: refactoring
- `findaline.main(args)` becomes a library function `run_search(params, on_progress)`. One parameter schema (pydantic) is shared by the CLI, the API and the browser form, with types, defaults, limits and help texts in one place. argparse is generated from it.
- Area abstraction: `Circle(center, radius)` and `Polygon(geometry)`, both giving a boolean mask on the grid. Everything that now uses `center_row`, `center_col` and `radius_px` (anchor search, plots, orthophoto cache, run metadata) uses the mask instead.
- `progress.py` reports to a callback as well as to tqdm, so the server can forward progress.
- `run_search` is split into a download part (all tiles of the area into the cache) and a compute part, so the worker can download the data of the next job while the current one computes (stage 3).

## Stage 1: several points, overlaying runs
- `--point` may be given many times; the runs are computed one after another with the same parameters. `--lat/--lon`, `--northing/--easting` stay as the single-point form.
- Built in the stage 3 viewer (see Order): every run also writes `lines.js` (`window.FINDALINE_LINES[...] = {...}`), so a map opened from disk can load other runs with a `<script>` tag. It holds the spot representatives with their popup data, without profiles.
- Map panel "Other runs" (also in the stage 3 viewer): a checkbox per saved run (nearby ones first) adds its lines and its search area, drawn in the run's own colour. Clicking such a line shows its popup and a link to open it in its own map (with the profile).
- Tests: R1 and R13 unchanged; two points computed in one call, each with its own run.

## Stage 2: irregular areas
**Engine**
- The grid covers the bounding box of the area. Anchors are searched only inside the mask; the pair search is unchanged.
- Tiles: squares of about 2 km with an overlap equal to `--max-length`. A line belongs to the tile that holds its first anchor, so there are no duplicates. Each finished tile is saved in the run folder (`tiles/<i>.npz`), and a restarted run skips those.
- Before starting, the script shows the area (km²), the number of tiles, the download size and an estimated time, and asks for confirmation.
- Rough scale: the coast of Malta and Gozo is about 190 km, so a 100 m band is 20–40 km² at 1 m. With the numba search the line search takes minutes; downloading the data dominates.
- Orthophoto cache: the overview (up to zoom 16) covers the whole area, the detail strip (up to zoom 21) only the N best groups in the `--group-by` order (a parameter, about 50); the other groups load the orthophoto online.

**Area sources (`--area ...`)**
- `coast --buffer 100`: land within the given distance of the OSM coastline (world water polygons file, else the `coastline` OSM theme), limited to a country/island or a bounding box.
- `cliffs --buffer 100`: OSM `natural=cliff` (optionally `climbing=crag`) from the OSM themes of the cache, buffered.
- `file.geojson|kml|gpx`: polygons as they are; points and lines buffered by `--buffer`.
- `osm:"Gozo"`: polygon of a named object from Nominatim (`polygon_geojson=1`).
- Polygons drawn on the map arrive as GeoJSON (stage 3, or exported to a file before then).

**Tests**: R1 with an equivalent polygon gives the same lines as the circle. A polygon split into tiles gives the same lines as one grid. Resume after interrupting.

## Stage 3: web application (local)
- `findaline.py web` (decided instead of a separate `findaline_web.py`; plus `start.bat`, `start.command`, `start.sh`) starts FastAPI on `127.0.0.1` and opens the browser. Locally, the API, the queue (SQLite) and the worker run in one process tree.
- Pages: map for clicking points and drawing polygons (Leaflet-Geoman); parameter form generated from the schema; live Download/Compute progress (Server-Sent Events); list of runs; result viewer.
- Static viewer: one JS/CSS bundle shared by all runs. Data per run comes as JSON (lines, groups, profiles), plus `lines.js` for `file://`. Grouping and the `Sag` port move from the Jinja templates in `mapping.py` into this bundle, and stay in sync with Python as today.
- One job computes at a time (it uses all cores and much RAM); the next job may already download its data meanwhile. (Since 2026-10-31 the worker can run several of each phase, `FINDALINE_LIMIT_COMPUTE_SLOTS`/`_DOWNLOAD_SLOTS`, each computing job with its share of the memory, and claims the oldest job of the user with the fewest running ones: docs/performance.md, recommendations 2 and 3.) The others wait in the queue and can be cancelled. Each job has its own `work/<job-id>/`; concurrent downloads need WAL mode in `index.sqlite` and a lock so the same tile is not fetched twice.

## Stage 4: public website
Decided 2026-10-27 (decisions in the table at the top). Supersedes the earlier sketch (Caddy, Postgres, Redis, object storage for results): one machine with SQLite and the local disk behind a reverse proxy (SWAG at first; since 2026-10-29 nginx on a VPS); Postgres/Redis only with a second machine.

Why it is much work: today the security rests on listening on 127.0.0.1 and on one user. The page token stops CSRF but authenticates nobody; jobs, events and runs are shared (`/runs` serves the whole folder, `run.json` and pickles included); the estimate only advises and the worker answers "yes" to every question; circles are never tiled; NaN/Inf pass validation; `osm:<name>` and `within` call Nominatim/Overpass in the server process before any estimate; uploads are read by GDAL with any driver (an OGR VRT can read server files); server paths, exception texts and possibly the OpenTopography key leak into events and errors; run ids can collide between users.

Threat model: anonymous scanners; a malicious signed-in user (CPU, RAM and disk exhaustion, other users' data, abuse of Nominatim, Overpass and the data services); XSS and CSRF through foreign content, login CSRF included; after a possible RCE in a container, reaching the host, the provider's private network or its metadata service (the home LAN, while the plan was a home server).

**Sections** (one branch each, merged into `main` in order; the lines of `lines.csv` and their checksums must not change: new limits in `search.py` are off by default and only the web app turns them on):
1. `web-hardening` (both modes, no accounts): queue and worker moved to `jobs.py`; finite values and sane ranges in `SearchParams`; drawn areas as a validated geometry field (no GDAL, no files in `work/`); KML/GPX/GeoJSON read in the browser (`/api/area-file` and `python-multipart` gone); URLs in errors without query strings; unique run ids; viewer without inline styles (`style-src 'self'`); OSM extracts of countries and smaller only; temporary files from `tempfile`.
2. `web-worker`: `PRAGMA user_version` helper; SSE through `sse-starlette`; atomic job claim; `findaline.py worker` as its own process with a lease, cancelling by a column, killing the process tree; a work folder per job; estimates and profiles in a worker process ("quick" lane); time limits per phase (`limits.py`); housekeeping.
3. `web-public-mode` (public mode without accounts: everything but the page answers 401): `--public` with `PublicSettings`, `TrustedHostMiddleware`, `Origin` check, trusted proxy, security headers; `Limits` on request values; optional limits in `plan_search`/`_lines` before costly work (pixels, tiles, anchors, lines, the estimate in MB and km²); no server paths in public events.
4. Docker and CI: `cgroup-limits`, `ci`, `docker` (item 8 above).
5. `web-accounts`: sign-in with GitHub and Google (Authlib), own revocable sessions; jobs belong to their user (FastAPI dependencies, a test that every non-public route has one); run files behind access control (a `StaticFiles` subclass with a whitelist); share links `/s/<token>/`; demo runs and the anonymous page; quotas and rate limits with three account levels (user, user without limits, admin); admin tab; audit log, privacy and about pages.
6. `public-licences` (licence and attribution per source, in the run panel, the map and `ATTRIBUTION.txt`) and `public-osm-limits` (Nominatim 1 request/s and Overpass one at a time across processes; Nominatim cache with expiry of failed answers).
7. `deploy-home` (done 2026-10-28): SWAG proxy config (`client_max_body_size`, `limit_req`, SSE without buffering, gzip, masked `/s/<token>` in the log), a fail2ban jail, separate Docker networks for `web` and `worker`; `docs/deployment.md` (SWAG, firewall incl. `DOCKER-USER` rules against the LAN, OAuth registration, backups with `sqlite3 .backup` + `restic`); README "Public site". Also: the OpenTopography key as a Docker secret of the worker, the common User-Agent for orthophoto requests, `libexpat1` in the image (the first local build: rasterio's and osmium's wheels need it). Checked locally with Docker Desktop and SWAG's own image (`nginx -t`, headers, gzip, SSE, masking, `limit_req`, `fail2ban-regex`, a backup and restore); the firewall, DNS, certificates, the real OAuth apps and a real ban wait for the server.
8. `security-review` before opening the ports (done 2026-10-28): `/security-review`, `pip-audit`, `npm audit`, OWASP ZAP baseline, a second account trying to reach other users' data, a dynamic test of the compose stack behind SWAG's own image. The findings were fixed on two branches: `security-fixes` (the application) and `security-deploy` (the deployment: the accounts in a volume of the web service only and numba's cache in each service's tmpfs, a backup that works with the Docker root closed to uid 10001 and reports failures, no AAAA record until SWAG sees IPv6 addresses, the slow-client timeouts of our server block (they do not cover HTTP/1.1 headers, an optional SWAG-wide setting does), no secrets in nginx's error log, `Upgrade` refused, no swap, the stock ufw accepts of `before.rules` closed to the containers, CI actions pinned to commits, `deploy/` with LF line endings, disk and cgroup v2 in the docs). SSL Labs and the headers wait for the go-live.
9. `deploy-vps` (2026-10-29): the deployment moved from the home server behind SWAG to a VPS with Ubuntu 26.04 and nginx on the host (decision in the table at the top): `deploy/nginx` (the SWAG configuration carried over: limits, SSE, gzip, the masked log; now also its own TLS settings, HSTS once at the server level, `client_header_timeout` for every server, which closes the HTTP/1.1 gap of SWAG's default server, other names refused on 80 and 443), `deploy/fail2ban` for the host's fail2ban, the web service published on `127.0.0.1:8765` with the fixed gateway `172.30.0.1` of the network `web` as the trusted proxy (the network `findaline-proxy` and `compose.override.example.yaml` gone), the firewall without a LAN (the provider's private network and its metadata service instead), docs/deployment.md rewritten (SSH first). `tests/nginx_check.sh` runs the nginx and fail2ban files on Ubuntu 26.04's packages in CI, and CI checks that the published port's connections arrive from the gateway.

**Open on the server** (stage 4 is done in the repository; docs/deployment.md has the steps):
- The VPS: SSH with a key only, `ufw`, the `DOCKER-USER` block of `after.rules` and the rule of `before.rules`, then the container test of section 2 (the metadata service and the provider's private network blocked).
- DNS (an A record only, no AAAA), nginx and the certificate from certbot (`certbot renew --dry-run`), fail2ban; the OAuth apps of GitHub and Google with the real callbacks.
- restic: the repository, the first backup, the timer with its failure notice, a restore test.
- After go-live: SSL Labs, securityheaders.com, the checks of section 12 (headers, gzip, the masked log, SSE, the limits and the jail from outside, the visitors' real addresses, memory, sign-in), a real ban.
- CI: the `docker` job runs on GitHub only after the first push; check that it passes.

**Libraries of this stage**
| For | Library | Section |
| --- | --- | --- |
| KML/GPX/GeoJSON in the browser | `@tmcw/togeojson` (bundled) | 1 |
| structure of a drawn geometry (RFC 7946) | `geojson-pydantic`, plus own vertex and depth limits | 1 |
| event stream | `sse-starlette` (keepalive, disconnects, `send_timeout`) | 2 |
| settings and `Limits` from env and Docker secrets | `pydantic-settings` | 2 |
| Host check | `TrustedHostMiddleware` (Starlette) | 3 |
| direct imports from Starlette | `starlette` as an explicit dependency, ≥ 1.3.1 (CVE fixes) | 3 |
| OAuth GitHub and Google | `authlib` (≥ 1.8, client on `httpx2`), `itsdangerous` | 5 |
| run files with access control | `StaticFiles` subclass (Starlette) | 5 |
| rate limits in the web process | `limits` (memory) | 5 |
| Nominatim 1/s, Overpass one at a time, across processes | `pyrate-limiter` (`SQLiteBucket`) and `filelock` | 6 |
| off-site backups | `restic` (tool) | 7 |
| licences of the bundled libraries (`viewer/dist/THIRD-PARTY-LICENSES.txt`) | own code since 2026-12-02 (`viewer/licences.mjs`, called by `viewer/build.mjs`; no dependency): the user's choice over `license-checker-evergreen` 6.3.1 (56 packages; finds the files, the text's format stays ours), `@cyclonedx/cyclonedx-npm` 7.0.1 (an SBOM, not a notice file), `esbuild-plugin-license` 1.2.3 (esbuild's inputs only: it would miss 28 of the file's packages, among them Turf and lodash, which come prebuilt inside `@geoman-io/leaflet-geoman-free`; no release since 2024) and keeping `generate-license-file` 4.2.5 (chosen 2026-11-01; through `@npmcli/arborist` it brought 171 packages and the advisories on `glob`, `minimatch` and `tar` that no update could close, Dependabot alerts 3, 6 and 7). The switch kept the file's 62 packages and 61 of their texts as they were, compared as sets; the 62nd, `pmtiles`, had only its licence's name and now has its repository's text, kept by hand. | – |
| run folder names in ASCII (`runs._slug`) | `anyascii` (ISC, no dependencies; chosen 2026-11-04 over Unidecode (GPL v2+), text-unidecode (no release since 2019), python-slugify (text-unidecode or anyascii underneath) and a table of letters by hand (other scripts than Latin would still give "run")) | – |

FastAPI and Starlette stay pinned in `uv.lock` and are raised deliberately (FastAPI is 0.x and releases often). Own code stays where libraries fit worse: sessions (must be revocable, which a signed cookie is not; FastAPI-Users is in maintenance mode and needs SQLAlchemy), CSRF (`starlette-csrf` has no release since 2023), the job queue, the Nominatim cache, migrations (`user_version`), the admin tab, the audit log, reading the cgroup, and rounding a column of floats exactly as Python's `round()` does (`runs.round_floats`, decided 2026-10-31 by the user: no maintained library does it vectorised; `np.round` differs in halfway cases such as 2.675, `decimal` is about 5 times slower than `round()`, `round()` itself 6 times slower than the numpy path, 1.8 s against 0.3 s for the 9.3 million values of the Gozo coast's files; checked against `round()` on about 70 000 hard values in tests/test_units.py).

**Migrations of this stage** (each in its own commit):
| Data | Change | Migration |
| --- | --- | --- |
| `jobs.sqlite` | new columns (`worker_id`, `cancel_requested`, `user_id`), tables, indexes | automatic on opening; job history kept |
| `nominatim.sqlite` | time of each answer (failed searches expire) | automatic; existing rows count as successful |
| existing runs | new id format (suffix), `lines.geojson` without paths | none: old ids keep working, old files stay |
| existing runs in public mode | owner table `runs` | automatic: at start runs without a row belong to the first admin, private; nothing is deleted |
| `cache/` | no layout change (`LAYOUT` stays 1) | not needed |

**Deferred**
- An audit log viewer in the UI (the admin reads the log with `sqlite3`), overriding single limits per user, `--max-spots`.
- CI on macOS, if Linux and Windows suffice.
- A healthcheck of the worker in compose.yaml: its lease in `jobs.sqlite` (the `workers` table) renewed within `LEASE` (decided 2026-10-28: later).
- LRU eviction of the cache down to a size cap (decided 2026-10-28: later): today only the free-disk limit of new searches protects the disk, and an administrator deletes cache folders by hand.
- An allowlist of schemes and hosts for download URLs taken from upstream indexes (STAC `href` and `next`, geoportal's `url_do_pobrania`, the replication URLs of the extracts), so an index that is wrong or compromised cannot point the worker elsewhere (decided 2026-10-28: later).
- Renovate or Dependabot for the pinned image digests (Dockerfile) and the actions pinned to commits (CI) (decided 2026-10-28: later).
- **Dependabot cannot fix the advisories of the licence tool** (seen 2026-11-01): closed on 2026-12-02 by taking the tool out (the table above): `npm audit` in `viewer/` reports nothing, with the dev tools too.
- A CVE scan of the image in CI (trivy, its action pinned to a commit) (decided 2026-10-28: later).
- IPv6 for the site (an AAAA record): nginx on the host already sees IPv6 visitors' own addresses, but the limit zones must count per /64 and fail2ban ban the /64 first (decided 2026-10-28, again 2026-10-29: later; docs/deployment.md, section 2, *IPv6 for the site later*).
- Sign-in with an ISA account (a possibility, looked at 2026-11-01): the International Slackline Association's accounts ([isa-users](https://github.com/International-Slackline-Association/isa-users)) are an AWS Cognito user pool (`eu-central-1_iGaYGKeyJ`, hosted sign-in at `auth.slacklineinternational.org`) that the ISA's own apps (its account page, slackmap, SlackData) use through OpenID Connect, each with its own app client. Our side is one entry in `accounts.CLIENTS` as for Microsoft (`server_metadata_url` of the pool, scope `openid profile`: the `sub` and `name`, no e-mail; Authlib checks the fixed issuer), a secret, a button and the fake provider of the tests: about two hours. Blocked by the ISA: only its administrators can make the app client in their pool (callback `https://<site>/auth/isa`, flow `code`, scopes `openid profile`) and allow their logo on the button; and on 2026-11-01 the pool's discovery and JWKS answered 404 and the hosted sign-in "Domain does not exist" (moved or broken, to ask). Few accounts compared with Google or Microsoft, but exactly the site's audience. Next step: a mail to the ISA.
- Deleting one's own account (decided 2026-10-28: later): the account, its sessions, jobs and runs with their files, and an audit entry; until then users ask the contact of the privacy page.
- Orthophoto tiles the cache cannot have (planned 2026-10-30, branch `ortho-cache-bounds`): a map asks the cache first for every tile (`layers.ts`, `createCachedTile`) and takes the service's after a 404, so outside a run's area and zooms almost half of the requests to `/cache/` are 404s (182 of 402 when a map was zoomed from 17 to 10 on 2026-10-30, which also got its user banned: the tiles' own limit and the filter's `ignoreregex` since then). The map knows where the cache can hold tiles (`orthophoto.OVERVIEW_ZOOMS` over the area, `DETAIL_ZOOMS` near the lines): outside it, ask the service directly.
- Very large runs (numpy columns, a viewer served by the app; see "Very large areas"); this stage only limits the lines and compresses.
- **Own Nominatim and Overpass instances.** Used for: Nominatim for `osm:<name>`, run names and `country_code`; Overpass for the `coastline`/`cliff` theme tiles, which the Geofabrik extracts already replace. Needed when the traffic exceeds the public instances' policies despite the cache, quotas and limiters, or for areas without extracts. Cost (estimates): Nominatim is PostgreSQL+PostGIS, for the planet ≥ 64 GB RAM and about 900 GB NVMe, a country much less; Overpass for a region tens of GB of disk and a few GB of RAM; both need updating with diffs. A cheaper step first: `country_code` from the outlines of the Geofabrik index (to check at borders where the outlines overlap).

## Monitoring (planned 2026-10-31)

[monitoring.md](monitoring.md) holds the plan: what to watch on the VPS and in the application (the
table of rows A–G with their alerts, priorities and phases), the architecture, the storage and the
changes of the privacy page. Phase 1 (the host, Docker, nginx, systemd, the backup, an outside
heartbeat) needs no application code; phase 2 adds `/metrics` to the web process, migration 13 of
`jobs.sqlite` (the start times of the phases, `area_km2`, `country`), `users.country` in
`accounts.sqlite`, the area searched in the app and on the sign-in page, and the privacy page's
changes. Decided too: phase 1 before phase 2, Telegraf as the official Docker image with the
host's network, wollomatic/socket-proxy for Docker's API, healthchecks.io as the outside check,
`prometheus_client` for `/metrics`. Phase 3 (decided 2026-11-01, planned in monitoring.md
"Phases"): the outside services counted by the worker into a table of `jobs.sqlite` (F11), the
routes and event streams of the web process (F12), the housekeeping (F13), the coverage from an
outline of each search with a map in cells of 0.25° (F17), SSH logins straight to ntfy through
`pam_exec` (D4), and VictoriaLogs for the containers' output and nginx's error log (30 days).

## Lines list, group choice and favourites (done 2026-10-28)

- **List of lines** in the map (top right): one row per spot or line as the map shows them (after the filters), sorted by any value (`list.ts`), optionally only those in the view; the sort order is kept in the browser.
- **Another line of a group**: the user picks any member (thin variants clicked, ◀ ▶ in the popup, the group's row unfolded in the list); only the line shown changes, never the members, so `groupLines` still matches `mapping.group_lines`. Decided: the choice lasts until the map is closed (groups change with the distance and the filters, so a stored choice would be ambiguous); a favourite is the lasting way. `map.html#line=lat1,lon1,lat2,lon2` opens a line.
- **Favourites** (decided: on the server, per account, not in the browser's storage): table `favourites` of `jobs.sqlite` (migration 8, automatic), marked from a map served by the app (it gets the token of its changes from the GET of its favourites: a map is a static page without one, and `runs.js` could be included by a foreign page), listed in the app's tab *Favourites*. The map sends the line's values with it and the server keeps them (`FavouriteLine`: the user's own data, shown only to them), so the tab needs no run's `lines.csv`; the line itself is not checked against the run (at most `FAVOURITES_MAX` = 10000 per user bounds the rows). Maps from disk and share links have none. Priority of the line shown in a group: chosen in the session, then a favourite, then the representative. Export as GeoJSON/CSV in the browser (the columns of `lines.csv`).

## UI prototypes B, C and D (built 2026-10-29, branch `ui-prototypes`, merged into `main`; C kept, B and D removed on 2026-11-04)

Users found the app hard to navigate.
- **Review:** ten workflows, a diagnosis and three proposals with mockups (A guided steps, B map-first, C dashboard), in a private artifact (https://claude.ai/artifact/Lqu4f7ZfGctPjYbgzz2nNT).
- **Built:** B and C, both in one build next to the old app, chosen with `?ui=b` / `?ui=c` (remembered in the browser; `?ui=old` goes back). D was the default from 2026-10-29 (the user), C since 2026-11-04 (below); the old app was removed on 2026-10-30 (below).
- **Shared by both:**
  - one results panel: summary with legend, filter chips, an unfolded list sorted by clearance, line details with next/previous spot, profile with tap-and-drag, Share/Download/Compare/Measure;
  - a search panel: modes Point · Area · Along cliffs · File, presets (`params.PRESETS`), human labels and topics (the message catalogue `locales/en.json` since 2026-10-30; the fields of each topic: `params.TOPICS`), a live estimate instead of the Estimate button;
  - `GET /api/usage` for the quota meters.
- **Decided:**
  - `map.html` stays unchanged until one proposal wins (changed 2026-10-30: it shows D's result view; since 2026-11-04 C's, below).
  - New searches in B and C start with the "Typical highline" preset (30–150 m, Δh ≤ 10 m).
  - No search field "clearance ≥ x" (the results' filter does it).
  - No GPX export yet (to be compared with libraries first).
- **D (2026-10-29):** the user prefers C's home and new search with B's way of working with a finished run, above all the profile docked at the bottom; `?ui=d` combines them (B's result view is now `result/view/ResultWorkspace.tsx`, shared by B and D). B and C stay for comparison.
- **C the default (2026-11-04, task `ui-c-default`; mockups in a private artifact, https://claude.ai/artifact/D7eBph1R7gvxGnrawKpgay):** C's home and new search with its own result, which takes D's profile at the bottom and gets panels that can be resized and folded.
  - The result (`result/view/ResultColumns.tsx`, shared by the app and every `map.html`: from disk, from the app's server, share links; D keeps `RunOnMap`/`ResultWorkspace`): a header; the list on the left and the selected line's details on the right as side panels whose edge is dragged (260–560 and 300–600 px, the map at least 360 px), with an arrow tab at its middle folding the panel to a 36 px rail with a vertical label; a narrow window folds the details, then the list ("auto", never kept); the profile as a card over the bottom of the map: its top edge sets its height (at least about 190 px with a compact head: the line's facts in its bar, the most important first, the legend and the 1:1 scale under "Rigging and layers"; at most 70 % of the map), its side edges its width (the dragged edge moves, at least 360 px), ▾ folds it to its bar, × closes it until the next selection; folded in a map lower than 420 px, nothing kept from there; the attribution and the scale above it only where it covers them; the run's data credits fold behind *Data credits* while it is shown. Every edge is a separator after WAI-ARIA's window splitter (arrows, Shift, Home/End, Enter, double click). Phones keep the sheet, with the profile in it.
  - Taken from D: the 3D view button, the run's data credits (`credits.ts`, shared), the choice of nearby spots, no Compare on phones; "Copy link" gives no `?ui=` in C and D. The uncertain shore's overlay and control (`addShore`) are on C's map too.
  - **Decided:** the layout is kept in localStorage (`findaline.layout`), not in a cookie as first asked: the same per-browser memory, nothing sent to the server, it works in a `map.html` opened from disk (Chromium has no cookies on `file://`), and the privacy page stays as it is (it names no local settings, as for the theme and the filters). Our own `Splitter` (`ui/components.tsx`) instead of react-resizable-panels 4.18.0 (React only: `preact/compat`, rejected before for @dnd-kit; panes only, not the card), allotment 1.20.6 (React and six dependencies) or split.js 1.6.5 (no release since 2022-01). A `d` remembered from before is forgotten once (marker `findaline-ui-c-default`), so the browsers that kept D land on C; B and D stay for comparison.
  - Measured: the card's least height was 276–314 px with the profile's full head (its rows wrap in a card), hence the compact head in the card only (D's dock and the phones keep the full one).
  - Open: a run's map from disk remembers its own layout (each origin has its own localStorage).
- **B and D removed (2026-11-04, task `remove-b-d`, the user):** C is the app's only interface. Gone: `app/b/`, `app/d/`, D's result view (`RunOnMap`, `ResultWorkspace`, `workspace.css`), what only they used (`PlaceMap`'s `setRunOrtho`/`showFavourites`, `useCornersBesidePanel`, `ShareRun`, `shortWhen`, the props of `ResultColumns` no caller passed), the menus' "Try interface" and `ui.try`, and `ShellC` as a shell of its own (merged into `AppC`). **Decided:** the search panel's variant of B is gone with what only it used (the estimate's box, the compact meters, the sheet's floating and side modes: `Sheet` is the phones' bottom sheet only), `?ui=kit-search` shows C's panel, and C's estimate bar has the box's "Try again" link when the estimate is paused or unavailable; `Rail`, `Toast` and `Tabs` are gone from the kit (nothing used them). The behaviour only B's and D's tests checked moved to C's (`tests/test_shell_c_flows.py`: the place box, drawing, leaving a spot, the favourites' folders, picking lines; `test_shell_c.py`: sharing a result, a line link on a phone, the sheet's heights). Stored data unchanged: a remembered `b` or `d` gives C, problem reports keep their `ui` (new ones send `c`; another value is stored without it).
- **Open:**
  - The choice between B, C and D: C since 2026-11-04, B and D removed the same day (above).
  - Done (2026-10-29):
    - the orthophoto in B's results: `PlaceMap.setRunOrtho` puts the run's layer into the one map's layer switch while its result is shown (C and D had it already); `orthoForApp` is one function in `result/load.ts`.
    - a place-name box at the top of the search panel (B, C, D): a name looked up on Enter only (Nominatim's usage policy allows no lookups while typing), `POST /api/place` → the worker's quick lane (`jobs.quick_place`, `osm.places`: up to 5 matches with their boxes, cached in the table `places` of `nominatim.sqlite`, migration 2), the rate `place_rate` and the user's `nominatim_day_max`; picking a match moves the map, the centre is still set by a click. Decided: own component (`search/PlaceBox.tsx`), not leaflet-control-geocoder, which would still need an adapter to `/api/place`, brings its own light styles and sits on the map rather than in the panel. Since map-start (2026-11-27) its combobox is `search/NameBox.tsx`, shared with the two area pickers; its list lies under the field, and on a phone the form scrolls it above the keyboard (the user's answer of 2026-11-28 after the iPhone check, in place of P9 c's list above the field).
    - the sign-in, privacy and about pages (server-rendered, no script) in the kit's look: `ui/pages.css` in `/app/app.css`, the theme of the system (a page without a script cannot read the app's choice); the sign-in card with the providers' marks (Google's button after its branding guidelines, GitHub's mark monochrome), the demo runs as cards.
    - Two traps of the result view (B, D) and 21 more of the same kind found by an audit of the new UI (2026-10-30): a spot is left by a click beside the lines, Esc or × of its details; a profile closed with × comes back when the spot is selected again or with "Profile" (`model.profileClosed`); the drawing tool ends when draw mode is left (an unfinished polygon added an unseen shape to the search); the profile's point goes with its line; the selected spot stays in the list with "only in the map's view"; the focus stays on ‹ › and returns to the button of a closed popover, menu, filter editor or confirmation; ARIA `expanded` for buttons that open panels; measuring ends with a new selection and the phone's sheet goes down for it; folding sections, error banners and "Queued…" that never went away.
    - Folders of favourite lines (2026-10-30), as a browser's bookmarks: nested (at most 8 deep, 1000 per user), each favourite in one folder or at the top level; `jobs.sqlite` migration 9 (automatic: the favourites of before at the top level); the favourite button of a line's details picks the folder (the list's star uses the last one chosen, kept in the browser); C's/D's *Favourites* page is a folder tree with the chosen folder's contents, a ⋯ menu (Rename, Move to…, Delete with what is in it) and drag and drop. Decided: drag and drop with Pragmatic drag and drop (Atlassian, 4.0.0, Apache-2.0: small, does not move DOM nodes, made for trees; keyboard users have *Move to…*), not SortableJS (moves DOM nodes itself, against Preact) or @dnd-kit (needs preact/compat, no release since 12.2024). Not in `map.html`, Home's widget or B (flat, as before).
    - The beta notice after every sign-in and Report a problem (2026-10-30): the notice (an early beta; a break of the main is not part of the clearance; GitHub issues with templates, the site's e-mail, Report a problem) shows once after a sign-in (a cookie of 10 minutes that the page deletes); reports (kind, text, page, run and line, window, User-Agent) in `jobs.sqlite` migration 10, open from the account menu, a line's details and a search's ⋯ menu, read on the Admin page, kept until an administrator deletes them; rate `REPORT_RATE`.
    - Visual review of UI changes (2026-10-30, the user: desktop and phone, screenshots shown with recommendations): `tools/ui_shots.py` with Playwright (decided over own DevTools-protocol code for headless Edge and Selenium: device profiles of phones, WebKit for Safari's engine, Microsoft, Apache-2.0, monthly releases); a dependency group `ui` of its own, so CI and the image do not install it. The browser tests stay on headless Edge.
    - The old app removed (2026-10-30, the user: after the items above): `?ui=old` and its tabs (New search, Queue, Runs, Favourites, OSM, Admin; `SearchForm.tsx`, `Jobs.tsx`, `Favourites.tsx`, `Admin.tsx`, `OsmPanel.tsx`, `app.css`) are gone; a browser that remembered `old` gets D. B shows `AdminC` and `OsmC` (the extracts for administrators too, as C). `/api/schema` no longer sends the old form's `groups`; reports accept `ui` b, c or d (stored reports keep theirs). Its browser tests moved to D (drawn areas counted and cleared, KML/GPX files, the Favourites page, the account and Admin of the public site). `map.html` stays the run's own map (from disk, share links) until the winner's result view replaces it.
    - UI texts (2026-10-30, the user): the texts of the search panel, its "?" hints and the errors the page shows in simplified technical English with highliners' words (webbing, athlete, leash fall, anchors; the words to use and not: [wording.md](wording.md)), never command-line options or snake_case names; a "?" (`ui/Hint.tsx`) on every setting, with the site's bounds for limited users; two intros shown once per browser and opened again by a link: "How a search works" (`search/SearchIntro.tsx`: what the search does, the user's limits from `/api/usage`, now with the limits of one search, why narrow settings are fast, examples) and "How to read the result" (`result/view/ResultIntro.tsx`: spots, colours, filters, a map easy to read, checking on the spot); coded errors (`messages.UserError`, `ServiceError`, `Note`: the command line keeps its texts with option names, the web gets the catalogue's `error.<code>`; job errors keep their code in `jobs.sqlite` migration 11, automatic: older jobs show their stored text); "Try interface B/C/D" in every shell's menu. **Decided:** one catalogue per language, `locales/<language>.json` (i18next's JSON v4, flat namespaced keys), read by the page and by the server (`messages.py`, the same interpolation and plural rules: tested against each other); in the page i18next 26.4.6, the core only, with our own Preact usage (`viewer/src/i18n.ts`), chosen over Lingui (its macros need Babel or SWC, esbuild has neither), FormatJS (ICU messages would need an ICU parser in Python too), Paraglide (its own project folder and compile step; Python cannot use its compiled functions), preact-i18n and rosetta (unmaintained since 2022) and our own code (detection and fallback to maintain). A new language is one more JSON file with the same keys.
    - Open (UI texts): hard-coded English strings remain in the viewer (the result view's labels, the filters and their chips, the B/C/D shells and their menus, `app/files.ts`, the estimate bar's `withinLimits`, the job errors without a code: "interrupted", "time limit", "internal error, ref"); the server-rendered pages (sign-in, privacy, about) and a run's `map.html` are English only; choosing the language (`?lang=`, `navigator.language`) comes with the first translation.
    - The result view in `map.html` (2026-10-30, the user: D's, while B and C stay for comparison): a run's map (from disk, from the app's server, share links) is the app's result (`result/view/RunOnMap.tsx`, shared with D: the panel, the list, a line's details, the profile docked at the bottom, Measure, Compare, Download; on phones the sheet), its entry `viewer/src/map/main.tsx` with the run's data preloaded from `data.js`; the old map (`main.tsx`, `panels.tsx`, `LinesList.tsx`, `popups.ts`, `viewer.css`) and the copies of its logic in `result/model.ts` are gone. The pill leads back to `runs/index.html` from disk, to the app (`/#run=<id>`) from its server, nowhere from a share link; Compare only with other runs with lines in `runs.js` (a share link has none); Download and the credits take the run's own folder (a share link's is `/s/<token>/`). The data credits moved into `ResultWorkspace` (the map's attribution with *notices*, `ATTRIBUTION.txt`), so the app's result has them too. **Decided:** the bundle keeps its name, `viewer.js`/`viewer.css`, so every run saved before gets the new view without a migration (`map.html` loads `../_viewer/viewer.js`; the server serves `_viewer` from `viewer/dist`, locally `install_viewer` copies it on the next run); not kept from the old map (the user): the choice of other runs remembered by the browser, the export of favourites from the map's list (the app's Favourites page exports), the search centre's marker and the switch of the search area, the link to another run's map.
    - Admin and OSM in the new look (C and D): `app/c/AdminC.tsx` a page of panels without a map (server, users, searches, runs, a link to the extracts), `app/c/OsmC.tsx` the extracts beside the map (also for administrators of the public site, as the old Admin tab had them). B shows the same pages in its panel since the old app went.
  - Small fixes noticed (2026-10-29):
    - Done: on phones (B, C, D) a selected row leaves the sheet at half the map, and at full it stays below the top bar (`Sheet` measured its parent, which in the result is `display: contents`, so it had no height and grew with its content; it measures its positioned ancestor now, `top` keeps room for the bar).
    - Done: the map's controls in the dark theme, one set of rules in `ui/ui.css` for every prototype instead of copies per shell (D had none; Leaflet's light grey of focused and disabled buttons and the white layers box are covered).
    - Done: the B/C shell tests' rare failure was a canvas redraw after leaving a result ("clearRect of undefined": Leaflet binds the redraw when it asks for the frame); `ResultMap`'s renderers skip a redraw without a canvas.
    - Dropped (the user, 2026-10-29): one OpenTopoMap tile per mini map.
    - The tile usage policies of OpenTopoMap (and OSM) for the mini maps on the public site (see "To check").
  - Running the prototypes from the worktree with the usual data: `uv run findaline.py web --data-dir <main checkout>` (without it the worktree's own empty data folder is used).

## Coverage map and animations (built 2026-11-02/03, branch `coverage-map`)

Where the data is detailed, for people who never met an elevation model: a public page, a layer of the place map, the
README's GIF and images, and videos and images for Facebook and Instagram (README, *Coverage map*).
- **Prototypes** (stage A): three map looks, three quality scales, four stories, statics, a 30 m against 1 m
  contrast at nine famous places, in a private artifact (https://claude.ai/artifact/4EmmvkDpv8HaEPNXPoGAmj).
- **The user's picks**: statuses are the working sources and "the rest of the world at 30 m"; limitations only the
  data's quality; all three map views with a switch (the flat d3 map the default); the quality scale switchable in
  the legend (words, everyday sizes, stars; words the default); English and Polish for the coverage map only (its own
  catalogue, `locales/coverage/`); all four stories at 10, 18 and 26 s, 4:5 and 9:16, light and dark, ending with the
  logo, the address and a call to action; the renderer Playwright + ffmpeg of imageio-ffmpeg (group `ui`); Barlow
  Condensed bundled for the whole app. The 30 m side of the contrast uses the first version's rule (anchors from
  40.5°), counts spots and has a board "Is 30 m enough?" with the 45 m check (priority 2 above).
- **Decided along the way**: the data comes from the catalogue (`Source.coverage`, `tools/coverage_data.py --check`);
  Alaska is *detailed* (IfSAR 5 m statewide) with a note on its 1 m places, not hatched; Canada, Scotland, Tasmania
  and Queensland are hatched (detailed in parts); France's overseas regions and the Chatham Islands stay at 30 m; the
  sources on ArcticDEM (batch 3: Greenland, Svalbard and Jan Mayen, Nunavut, Iceland) are *detailed* at 2 m with trees
  "in the heights" (`trees="surface"`: a surface model only); Denmark is shown (the VPS has the Datafordeler key); the
  privacy page is unchanged (the page keeps its language, view and scale in the browser only); the media page is never
  in dist. Wave 2 (`tools/coverage_media.py`): credits keep each provider's wording (our "Data:" left out when it
  starts with a label of its own); a zoomed map is centred on the middle of its projected box (Equal Earth packs
  degrees towards the poles: Malta and Puerto Rico fell off the frame); the 9:16 videos keep their empty top band
  (Instagram's own header covers it); the poster's PDF is made by img2pdf (the user's pick over our own few lines; it
  brings pikepdf, MPL-2.0, with qpdf); all 96 videos take about 70 min, so only the set the user picks is rendered.
- **Wave 3** (review): on phones the lead goes below the map and its legend (the user's pick: the map starts at
  about a third of the first screen, not half), the Leaflet view's buttons take the whole row, the flat view's dots
  grow with the fourth root of the zoom; the end card lists the credits of every data a video showed; the captions
  name one area per source (Malta, Luxembourg, South Tyrol, Trento, the four ArcticDEM areas).
- **Open**: the music of the videos (a track with a licence, from the user; until then silent), then all 96
  rendered; posting the videos and images; Firefox shows a fallback font in a run's map opened from disk (fonts in
  `runs/_viewer/`, outside the page's folder).

## New data sources
Researched 2026-10-25 (how: docs/data-sources.md). Order: Slovakia (DSM needs a hosted copy, see below), then Switzerland (done first, 2026-10-26: it needed no hosting); Greece has no usable national source. The USA was researched on 2026-10-26 and its terrain added on 2026-10-30 (below); its surface model is still to come.

### Survey of 2026-10-31: Europe, the Americas, Oceania, Asia
- **What**: 231 sources (countries and regions) researched with quick read-only tests: [source-survey.md](source-survey.md), with notes per continent and the rows as data in `source-survey/`. 19 of high priority (1–2 m, open terms, automatic access, highline terrain), 41 medium, 63 low, 108 with nothing better than FABDEM (most of Asia, South America and the Middle East).
- **Second pass, 2026-11-24** (Africa for the first time; Asia and South America again, aimed at states, cities, other agencies and aggregators; two rows added 2026-11-28): 331 rows now. Built since in Japan: `yamanashi`, `kanagawa`, `miyagi` and nine Forestry Agency sources (`mie`, `yamagata`, `nagano`, `hiroshima`, `okayama`, `ishikawa`, `niigata`, `toyama`, `tokushima`; "Batch 6", "Built"). They wait: the prefectures' archive sets, and the sets that need a hosted copy (the Survey Act's Article 43: the planning body's approval). A mail first: Cape Town (2025 lidar, data on request, then own hosting), Cabo Verde (5 m DTM on an open WCS, no licence text), Argentina's IGN (5 m surface model: Bariloche, Los Gigantes, Cuyo), Georgia (a DEM behind a firewall). Colombia still waits: `mapas2.igac.gov.co` does not answer from abroad, and the new Chicamocha services lie on it. Not a source for cliffs: GEM-15 (Google, 15 m, CC BY 4.0; steep pixels are mostly empty), a possible filler. Spain's zeros at Ceuta and Melilla: fixed in `spain` on 2026-11-27 ([source-survey/africa.md](source-survey/africa.md)).
- **Proposal** ([sources-architecture.md](sources-architecture.md)): the 55 deliveries of high or medium priority combine 9 ways of finding files with 8 ways of reading them in 21 combinations, of which today's classes cover 5. Recommended: the sources as parts (indexes and readers) composed by a generic layer, one data-only Python module per source in a `sources/` package; first the package split and the parts without any change of results, then generated lists, `tools/check_source.py` and a source probe, then regions (ISO 3166-2) and neighbours across borders, then the sources in the survey's suggested order (England, Lower Saxony, Austria, Wales... then France, Norway, Canada, the ImageServer reader).
- **Decided** (the user, 2026-10-31): option B of the proposal (parts composed by a generic layer, one data-only module per source), and the refactoring and tools first (steps 1–3: the package and its parts without any change of results, generated lists, `tools/check_source.py`, the source probe), the sources after them in the survey's suggested order.
- **Libraries and tests** (the user, 2026-10-31; [sources-architecture.md](sources-architecture.md), "Ready implementations of the interfaces"): `pystac-client` for STAC indexes, pyogrio (GDAL's WFS and ESRIJSON drivers) for WFS and ArcGIS FeatureServer indexes, `obstore` for S3 bucket listings; own code, written from the official documents, for ArcGIS ImageServer, WMS-R, INSPIRE Atom, Metalink and GSI elevation tiles, WCS staying our `WcsTiles`. Tests come first: recorded answers (from GDAL's, OWSLib's, esridump's and pystac-client's tests and from the services), a local HTTP server with Range requests, and libraries not used at run time as oracles (GDAL's WCS driver, `feedparser`, GSI's text tiles).
- **Done 2026-10-31, steps 1–3** (no change of results: the regression set identical, caches compared file by file on empty caches): `sources.py` became the package `sources/` (wave 1); the layer classes are made of parts, an index (`sources/indexes/`: fixed tilings, `CachedIndex` of a listing with a version policy) and a reader (`sources/readers/`), composed by `sources/composed.py`, the old classes keeping their names and constructors (wave 2, with `tests/http_server.py`, recorded answers in `tests/data/recorded/` and `tools/cache_diff.py`); README's sources table and `--source` ids generated from the sources (`tools/source_docs.py`), `tools/check_source.py` (the data checks of a new source), `findaline.py sources check` (the probe). Found on the way: `tools/check_source.py` gives Moab higher medians than the hand-made check of 2026-10-30 recorded (1.41 against 0.85 m to FABDEM), whose method was not kept.
- **Done 2026-11-01, step 2b** (wave 3; the index answers identical, the regression set identical): `StacItems` searches with pystac-client (its `ItemSearch` over our `StacApiIO` headers, no retries; errors are `IndexUnavailable`), `WfsSheets` reads its GML answers with pyogrio (the requests stay ours; GDAL's WFS driver was not taken: it asks DescribeFeatureType itself and pages GetFeature by 100, so the requests no longer matched the recorded ones). Both imported only where a listing is asked, so the web process loads neither. Behaviour change (its own commit): an OWS exception report from a WFS sheet index (GetCapabilities or GetFeature) raises `IndexUnavailable` even with HTTP 200, so nothing is cached for the tile and the search uses the cached files; before, such an answer counted as "no sheets" and was cached for 180 days, hiding the tile's data. geoportal answers the errors we could provoke with HTTP 400 (recorded: `tests/data/recorded/wfs/geoportal-error`), so this guards against errors not yet seen. pystac 1.15 comes split into `pystac-core` and 23 `pystac-ext-*` packages (all stac-utils). Next: the sources in the survey's suggested order.

### Batch 1 of the survey's order (started 2026-11-01)
- **Plan** (the user, 2026-11-01): wave 0 regions and the blocks of big fixed files with Austria; wave 1 England and Wales, Lower Saxony and Saxony-Anhalt, South Tyrol (Bolzano), and the silent zeros below; wave 2 neighbours across borders, Hesse and Mecklenburg-Vorpommern, Luxembourg; wave 3 credentials per source and Denmark. New sources get English names as ids (`austria`, `england`, `wales`, ...), like the existing ones.
- **Regions, done 2026-11-01** (`Source.regions`, `choose.region_codes`): ISO 3166-2 codes in lower case; the country is looked up as before (Nominatim zoom 3, the same cache key), and only where a source of that country has regions a second reverse lookup at zoom 8 (county) names them: `ISO3166-2-lvl4` everywhere tried (GB-WLS, GB-ENG, DE-NI, DE-ST, also in mountains, forests and at sea off a coast) and `lvl6` where it exists (IT-BZ, whose lvl4 is IT-32); zoom 5 gives lvl4 only. A region's source wins over its country's whatever the order of SOURCES; offline, region boxes. A centre a few hundred metres from a region border takes the region of Nominatim's county polygon.
- **Austria, done 2026-11-01** (source `austria`, `sources.FileBlocks`): BEV's ALS DTM and DSM, 1 m, CC BY 4.0 ("Datenquelle: BEV - Bundesamt für Eich- und Vermessungswesen"), one national edition a year (Stichtag 15.09; 2019, 2021–2025 on the ATOM service feed), 55 COGs of 50 km per model in EPSG:3035 (50 001 px: neighbours share a pixel; pixel centres on whole metres, LZW, 512 px blocks, nodata -9999), read in blocks of 1 km (2–2.5 MB) by range requests. The working grid is EPSG:3035 with `grid_origin` 0.5, so the blocks are copied as they are: its scale error over Austria is at most 0.091 % (UTM 32 0.41 %, UTM 33 0.17 %); not conformal, directions off by up to 0.16°. Orthophoto: basemap.at Orthofoto up to zoom 19 (CC BY 4.0, "Datenquelle: basemap.at", no published limits). Data checks at Martinswand (R25): blocks identical to the files, best shift (10, 0) m against FABDEM (one step of the 10 m grid), (0, 0) for the DSM against Copernicus, 100 % valid at 1 and 5 m; on flat ground (Tullnerfeld) EVRF2000 is +0.10 m from FABDEM, no correction needed.
  - *New edition* (by hand): read the ATOM service feed (uuid 208cff7a-c8aa-42fe-bf4f-2b8156e37528) for the date and the tile names, set `BEV_EDITION` (and `BEV_FILES` if the tiles changed) in `sources/catalogue/austria.py`, update `DECLARED`/`PATHS` in `tests/test_catalogue.py`, write R25 again with `--update`; the old `cache/austria/als-*/<date>` folders are deleted by hand.
  - *Open*: whether BEV's EPSG:3035 model is a resampled mosaic of the Länder's own grids. Tirol's WCS ("Gelände Tirol") and its downloads are on gis.tirol.gv.at, which answered neither port 443 nor 80 from here on 2026-11-01 (twice); compare a window with another Land's own 1 m DGM, or with Tirol's from another network. Offline, Vorarlberg falls into Switzerland's box and the north-east beyond 16.8° E into Slovakia's (they come first; with a network lookup it does not matter).
- **Silent zeros, done 2026-11-01** (seen in wave 0 with 8 download threads against the test server): GDAL 3.12's /vsicurl/ keeps a 206 answer cut short (only a debug message), libtiff caches a strile offset it could not read as 0, and GTiff fills that block with nodata or zeros; rasterio only logs it. `net.gdal_errors` collects GDAL's errors per thread; `Windows` raises `Incomplete`, drops the file's cached ranges and reads again up to `RETRIES` times, then fails the block; the probe's window and `tools/check_source.py` fail with the error instead of a wrong share or difference. `_gdal_http` adds `GDAL_HTTP_RETRY_CODES` with 0 (no answer at all) and `GDAL_NUM_THREADS=1` (errors of GDAL's own threads go unseen). It relies on rasterio's log text "GDAL signalled an error"; `tests/test_windows.py` fails if a rasterio upgrade changes it.
- **England and Wales, done 2026-11-01** (sources `england`, `wales`, regions GB-ENG and GB-WLS; OGL v3). England: the Environment Agency's LIDAR Composite DTM and first-return DSM 2022, 1 m, by WCS 2.0.1 in 2 km tiles on the native grid (no SCALESIZE), EPSG:27700, nodata -3.4e38; the service answers HTTP 500 for a tile wholly outside its coverage (the DSM starts at E 133000, N 11000: the Isles of Scilly), now missing instead of failing the search, after `net._get`'s retries (about 8 s once per reader: a no-retry option is open). Wales: the Welsh Government LiDAR 2020–22 DTM and DSM as one national COG each (191 007 × 233 000 px, Deflate, 256 px blocks), read in 1 km blocks (`FileBlocks`), cache folders named after the release (2024-10-04); the metadata states no attribution, so the OGL's standard sentence is used. British National Grid's scale error is -0.040 to +0.046 %. No open orthophoto in either. Data checks: England (Stanage) best (-10, 10) m against FABDEM (1.09 m), 100 % valid; Wales (Dinas Cromlech) (0, 0), 2.00 m, blocks identical to the files. Open: surveys newer than 2022 (the EA's survey API: whole 5 km ZIPs, one ignored Range); Scotland and Northern Ireland have no source yet.
- **Lower Saxony and Saxony-Anhalt, done 2026-11-01** (sources `lower_saxony`, `saxony_anhalt`, regions DE-NI and DE-ST). Lower Saxony: LGLN's DGM1 and DOM1, 1 m, CC BY 4.0, from its two STAC APIs (`StacTiles` with an `item` regex and an `asset` key: the items name no gsd and no checksum), 1 km COGs of about 5 MB, newest survey per tile (newer surveys cover whole tiles: 0 % nodata at lot edges in the Harz, Weserbergland and Ems); orthophoto `opendata.lgln.niedersachsen.de/doorman/noauth/dop_wms` (`ni_dop20`); AGNB 7.2 asks for "© GeoBasis-DE/LGLN <year of download>, Daten geändert" (done 2026-11-01: `sources.YEAR` in the credit, its orthophoto's attribution and its note, filled with the run's year when the run is saved; the about page reads "<year of the run>"). Saxony-Anhalt: LVermGeo's DGM1 and DOM1, 1 m, dl-de/by-2.0, "© GeoBasis-DE / LVermGeo ST" (its terms, no year), by an ArcGIS WCS (multipart with bare LF, at most about 2000 px, 0 without nodata outside the Land in the DGM); orthophoto `ST_LVermGeo_DOP_WMS_OpenData`. Data checks: Lower Saxony (Oker valley) (0, 0) against FABDEM and Copernicus, 100 % valid, tiles identical to their files; Saxony-Anhalt (Bode gorge) one 10 m step against both, 100 % valid; at the border the two Länder differ by a median of 0.05–0.10 m without a shift.
- **South Tyrol, done 2026-11-01** (source `south_tyrol`, region IT-BZ, CC0, orthophoto the province's 2023 WMTS, CC BY 4.0): the province's DTM and DSM 2.5 m (the mountains surveyed 2004–2006) by GeoServer WCS 2.0.1, pixel centres on multiples of 2.5 m (`origin` and `grid_origin` 1.25 m), no SCALESIZE, 5 km tiles with Deflate; the pixels within 3 of the province's nodata edge are blended with 0 (false steps of up to 2213 m) and dropped (`edge_px=3`), the fallback fills them. Default resolution 2.5 m (the data's own). On steep rock the DSM is several metres above the DTM (median 5.9 m at 60–75°), so nearly every line there is marked over trees. Open: the 0.5 m coverages (settlements, the Adige 0.2 m 2024, glaciers 2023) composed over the 2.5 m one; a new provincial LiDAR (watch the Geokatalog).
- **Neighbours across borders, done 2026-11-01** (`Source.neighbours`, `filling.fill_from_neighbours`): the gap chain is the neighbours that apply, then `fallback`, then `more_fallbacks`, each filling what the ones before left, with the offset matched per gap. A neighbour applies to gaps on land that reach the edge of the search footprint and are at least 2500 m², where they lie in its `offline`/`bbox` boxes (since 2026-11-06 also its `border_boxes`: `Source.rough_boxes`), and only when it is available (Slovakia needs its tiles); it is fetched in the compute phase on a sub-grid around the gaps and credited only when it filled pixels (a filling layer that filled nothing, FABDEM too, is no longer credited). Its pixels are a seam (`Data.joined`, no anchors on the edge) but not filled gaps (`filled_m`, the map's filter): national data of the same quality (the user, 2026-11-01). Declared: Poland – Slovakia, Mecklenburg-Vorpommern; Slovakia – Austria; Austria – Switzerland, South Tyrol; England – Wales; Lower Saxony – Saxony-Anhalt, Hesse, Mecklenburg-Vorpommern. Border entries R34 (Tatras PL/SK, needs the Slovak tiles), R35 (the Inn at Finstermünz, AT/CH: swisstopo filled 1.19 km²), R36 (Brenner, IT-BZ/AT), R37 (Ecker valley, DE-NI/DE-ST); R13 now needs the Slovak tiles too. England/Wales rarely triggers: the national data reach kilometres across the border (the Welsh COG up to about 7 km into England). Open: tighter coverage outlines per source (Austria's offline box covers South Tyrol and northern Trentino, England's all of Wales: false hits only ask cheap indexes); neighbour data in the estimate and the download quota (fetched in the compute phase like FABDEM today; the user, 2026-11-01: later); `profile_of_line` on its smaller grid may take a border gap from FABDEM.
- **Hesse and Mecklenburg-Vorpommern, done 2026-11-01** (sources `hesse`, `mecklenburg_vorpommern`, regions DE-HE and DE-MV): DGM1 and DOM1, 1 m, both by WCS (the survey's "no automatic DSM" for Hesse was wrong: `inspire-hessen.de/raster/dom1/ows`, coverage `dom1`; Mecklenburg-Vorpommern's DOM has its own WCS, `dom_wcs`/`mv_dom1`, so no ATOM reader was needed). Hesse: HVBG, dl-de/zero-2.0, credited "HVBG, Daten geändert" (§ 18 HVGG: a credit given must point out changes), rasdaman, EPSG:25832, 0 outside the Land in the DOM; orthophoto `he_dop_rgb`. Mecklenburg-Vorpommern: LAiV, CC BY 4.0, "© GeoBasis-DE/M-V {year}" (the year of the run), MapServer, EPSG:25833, the sea and the extent outside the Land stored as 0 in both layers (`zero_is_nodata`; land at exactly 0.000 m on the lowest coasts, 0.005–0.03 % of a tile in single pixels, is filled like gaps); its orthophoto `mv_dop` carries "© GeoBasis-DE/M-V" in every tile, kept as Greece's watermarked one. R31 the diorite quarry at Waschenbach (Odenwald: Hesse's natural cliffs gave no lines), R32 the Königsstuhl on Rügen (a coast case). Data checks: Hesse (0, -10)/(10, 0) m, 100 % valid; Mecklenburg-Vorpommern inland (54.545, 13.600) (0, 0) for both layers (at the coast the shift search has nothing to match). Open: survey years (none in the WCSs).
- **Luxembourg, done 2026-11-01** (source `luxembourg`, `FileBlocks`): ACT's BD-L-Lidar2024 MNT and MNS, 0.5 m, CC0 (credited "Administration du cadastre et de la topographie (ACT), Luxembourg: Lidar 2024, CC0"), one COG per model on data.public.lu (float64, LZW, 128 px blocks, nodata -9999, NG95 heights, 40/43 GB), read in 1 km blocks (4.5 s, 11 MB read, 6–7 MB cached; 500 m blocks take twice the time per km²) and averaged onto the 1 m grid (`grid_origin` (0, 0): the data's edges every 0.5 m). Orthophoto geoportail.lu `ortho_latest` up to zoom 21 (CC0, no published limits: no `detail` cap). Data checks at Berdorf: (0, 0) against FABDEM (0.85 m) and Copernicus (0.70 m), 100 % valid, blocks identical to the files. R33 west of Berdorf (Mullerthal). *New upload* (by hand): the dataset's API or `data.public.lu/fr/datasets/r/<resource id>` (ids in the module) gives the new dated folder; set `LU_RELEASE`, update DECLARED/PATHS, write R33 again, delete the old cache folder. Neighbours: none yet (later Rhineland-Palatinate, Saarland, Wallonia, France).
- **Keys per source, done 2026-11-01** (`settings.ServiceKeys`, `service_key`, `Layer.keys`): keys, tokens and accounts are secrets of the worker (environment or Docker secret), read when a request is made, masked in every message, recorded URL, public text and log line (Telegraf); a source without its key is unavailable like Slovakia without its tiles. Open: an orthophoto that needs a key (Denmark, Finland) needs a map that uses cached tiles only (today the browser asks the WMS of data.js); the source probe still asks every WCS with 2.0.1 and no key (Denmark would fail there: `probe._coverage` should use `describe_params`/`coverage_params`, wave 3b); the CI's docker job writes the new example secrets: replay it in Docker Desktop before these commits reach `main`.
- **Denmark, built 2026-11-01 against fakes** (source `denmark`): Klimadatastyrelsen's Danmarks Højdemodel, terrain `dhm_terraen` and surface `dhm_overflade`, 0.4 m, CC BY 4.0 ("Danmarks Højdemodel (Terræn / Overflade), Klimadatastyrelsen, CC BY 4.0, processed", with links to the datasets), from Datafordeler's WCS 1.0.0 `https://wcs.datafordeler.dk/DHMNedboer/dhm_wcs/1.0.0/WCS` with the operator's API key (`datafordeler_api_key`): Dataforsyningen's `dhm_wcs_DAF` is on its closing list (see the lesson in docs/data-sources.md). Every request without a valid key answers 401, so the coverage names (from the old service), the format, the tile size, the sea's value and the meaning of BBOX are guesses until a key exists. The key: a free Datafordeler user, an IT-system with an API key, the server's IP (and the dev PC's, for the checks) on its allowlist, renewed every 2 years. Then: `tools/check_source.py denmark --lat 54.9700 --lon 12.5420`, `findaline.py sources check denmark` (after the probe fix), and R38 (reserved: Møns Klint, `--lat 54.9700 --lon 12.5420 --radius 400 --min-length 50 --max-length 400`, `needs_env: DATAFORDELER_API_KEY`; or Jons Kapel on Bornholm, 55.200, 14.708) written with `--update`. No orthophoto (needs the key in the browser).
- **Finland, done 2026-11-01** (source `finland`, countries FI and AX): NLS's elevation model 2 m (terrain only: no open surface model, lines over trees are not marked), CC BY 4.0 ("Contains data from the National Land Survey of Finland Elevation model 2 m {year}"), from CSC's Paituli mirror on Funet without a key (`mirrors.nic.funet.fi/index/geodata/mml/dem2m/2008_latest/`; CSC publishes a bulk script and a VRT for direct GDAL reads): 10 408 sheets of 6 × 6 km (tiled GeoTIFF, LZW, 256 px, EPSG:3067, N2000, mm values) whose names follow from the coordinates (`finland.tm35_sheet`, checked against the mirror's `dem2m_direct.vrt`), read in 2 km blocks (`FileBlocks`, folder `live`: sheets are replaced in place). Data checks at Korouoma: no systematic shift, 100 % valid, blocks identical to the files. R39 the Korouoma canyon at radius 1500 m (54 lines: Finland has few big walls; the user widened it). Open: the orthophoto (NLS WMTS `ortokuva`, needs `nls_api_key` and a cached-tiles-only map); a list of the existing sheets would save one 404 per block over the sea (missing blocks are remembered 90 days).
- **Sweden, on hold** (the user, 2026-11-01): Markhöjdmodell Nedladdning is CC BY 4.0, but its STAC files need a Geotorget account with a free "order"; the private account is "för privat bruk" and organisation accounts need a Swedish organisationsnummer, so the user asks geodatasupport@lm.se which account a foreign private operator of a public non-commercial site may use. No open surface model; the orthophoto is paid (Visning) or behind an approved application for personal data (Nedladdning).
- **Audit of the services, done 2026-11-01** (all services of the 24 sources, OSM and the map's base layers, checked by four research agents and verified by the coordinator: limits in numbers, closing services, licences; the findings with quotes and URLs were kept in the session's scratchpad). Exceeded and fixed (`net.HOST_RATES_OF`, `HOST_SLOTS_OF`): swisstopo (FSDI 2.3: 40/min on *.geo.admin.ch, 1200/min WMTS; we took up to ~1500 files/min), the Environment Agency (Defra DSP fair use: 200/min), Overpass (below 100 a day per application: a daily cap of 75, the extracts and the water polygons on the VPS), Funet (10 connections per address). Courtesy caps: BEV 2 (AGB §10), INSPIRE servers of Spain and Malta, LAiV, South Tyrol 4. Licences fixed: Slovakia's orthophoto (GKÚ Bratislava, NLC), Malta (CC BY 4.0 since 2026-02, also 2012: open to every user now), Spain ("Obra derivada de MDT05-cob1 2008-2015 y MDS05 2008-2015 CC-BY 4.0 scne.es"), OpenTopography's NSF acknowledgment, OSM's fixthemap link, basemap.at as a link, LVermGeo and LAiV "Daten geändert", Wales's OGL sentence, EA's "modified", USGS's requested sentence, FABDEM's modification note, a shared processed note for CC BY. Esri World Imagery removed (Esri's terms: Esri software or an ArcGIS subscription); a resolution comparison at 14 test places found Esri best where there is no national orthophoto (z19, 0.3–0.5 m), so it returns through ArcGIS Location Platform (the user's decision: an operator key with a referrer restriction, injected on the public site only, `maxNativeZoom` 19, "Powered by Esri", a terms sentence the user approves first; Google's 2D satellite tiles are blocked for EEA projects, Bing's free accounts ended 2025-06-30, MapTiler is much coarser in the UK and Malta). Closing or moving: Saxony-Anhalt's INSPIRE DGM WCS unlisted (switched to `ows_WCS_ST_DGM1`/`DOM1`, tiles equal to the bit), basemap.at's URLs until about the end of 2027 (watch its changelog), DataMapWales in beta (the COG URLs unchanged), LGLN replaced files in place in 2026-03 (folders now `live`), USGS Imagery Topo retired 2026-11-16 (we use Imagery Only). Alaska: no orthophoto until USGS answers about its SPOT imagery ("license restrictions"). Mails to BEV, USGS, Datafordeler, OpenTopoMap, swisstopo and Lantmäteriet are drafted in the user's private `local/mail-drafts.md`.
  - *Open*: answers of the providers (swisstopo: does 40/min cover file downloads; BEV; USGS on Alaska and rates; Datafordeler limits); Esri through ArcGIS Location Platform (done 2026-11-01 in code, branch esri-layer: the layer only with a key, the approved terms sentence on the about page, the phone's data credits folded; to do: the production key; Esri does not enforce the key's referrer list for these tiles, so short expiry and rotation); `cache update` for STAC tiles (`StacTiles.tile_of` is None: LGLN and swisstopo are re-fetched only by searches); `usgs10m` still shows the USGS imagery in Alaska; the whole-USA Geofabrik extract (12.2 GB) is not on the VPS: `osmextract.build_tile` loads an extract's whole themes file into every search process that builds a tile (per-state extracts, or theme features indexed per 0.25° tile, first); national orthophotos for countries without an elevation source (France IGN, Czechia, Netherlands; the user: not now); on phones the map's credits take 4–6 lines (fold the data credits behind a button? the OSM tile credit must stay visible).
- **Still open in batch 1**: LGLN's credit year from the run's date (`Credit` as a template); regression places checked against known highlines (SlackMap, under *To check*; R27 moved from Llanberis Pass, 32 short lines, to the Dinorwig slate quarries on 2026-11-01; checked on 2026-11-09 with `tools/truth_study.py places`: 13 of the 1 024 clusters of known highlines and midlines (54 known lines) lie within 2 km of a regression place, in 10 sources (geoportal, wales, england, france, new_zealand, slovenia, slovakia, bavaria, british_columbia, malta), none near a cluster of usa (155 clusters), spain (92), the 30 m fallback in Italy (72), swisstopo (63) or spain_canarias (52); its `places.md` ranks the candidates per country and source, the largest clusters 24 known lines on Italy's 30 m fallback, 18 in Poland, 14 in England, 12 each in Spain and the USA, 9 in France and Wales, 8 in Queensland and Slovakia: docs/truth-check.md); offline region boxes overlap (South Tyrol's falls mostly into Austria's, which comes first; Chester and Hereford into Wales's).

### Batch 2 of the survey's order (started 2026-11-02)
- **Plan** (the user, 2026-11-02): survey group 2 in waves by value, the cheaper access first: wave 0 research again
  (limits, terms, closing lists, live tests), wave 1 sources of existing parts (Norway, Canada, New Zealand), wave 2 new
  readers (France WMS-R, Czechia ImageServer, Saxony and Baden-Württemberg zipped grids), wave 3 new indexes (Bavaria and
  Rhineland-Palatinate Metalink, Scotland's S3 listing, North Rhine-Westphalia by its WCS, Trento, Tasmania). Out of it:
  Portugal and Sweden (accounts), ArcticDEM (a geoid correction), Ireland, Thuringia, and the sources whose terms are
  unclear (mails drafted: Bulgaria, Espírito Santo, Croatia, Japan; LINZ for New Zealand's orthophoto, theLIST).
- **Wave 0, done 2026-11-02**: every source of the batch can go. Checked live: Norway's WCS 1.0.0 equals its DTM1
  files bit for bit (also shifted by a pixel); IGN's WMS-R returns the stored LiDAR HD pixels on their edges (.25/.75)
  and the exact 2 × 2 mean at 1 m; the Géoplateforme's limits (cartes.gouv.fr/cgu, Annex 3, art. 3.2: WMS-R 40/s,
  WFS 30/s, WMTS none, downloads 5 per 5 s with a 5 min ban); North Rhine-Westphalia's WCS equals its DGM1/DOM1
  files; Rhineland-Palatinate's Metalink carries sha256 and the survey year in the names; Czechia's 2 m DMR 5G keeps
  the Adršpach towers (6 % of the pixels steeper than 70°). Decided (the user): Canada in its native EPSG:3979
  (no second resampling; the scale error said in the description), Bavaria's DSM from DOM20 averaged to 1 m, Scotland
  now.
- **Norway, done 2026-11-02** (source `norway`, R40 Preikestolen): Kartverket's NHM DTM 1 / DOM 1, 1 m, CC BY 4.0
  ("©Kartverket", the link to kartverket.no in the notice), from Geonorge's keyless WCS 1.0.0
  (`wcs.hoyde-dtm-nhm-25833`/`wcs.hoyde-dom-nhm-25833`, coverages `nhm_dtm_topo_25833`/`nhm_dom_topo_25833`,
  ArcGIS Server), EPSG:25833 for the whole country (lengths up to +0.3 % in the west, +0.4 % at Kirkenes), pixel edges
  on whole metres, tiles of 2000 px (about 2.5 s, 16 MB; no compression option, gzip on the wire). The sea and missing
  data are 0.0 in the DTM (`zero_is_nodata`), the DOM gives the water surface (about -0.1 m). The server refuses more
  than 4096 px a side (not its advertised 3840 × 2160) with HTTP 200 and an XML exception report, which fails as a
  raster and is never stored (`tests/test_norway.py`). No published limit: a courtesy cap of 4 connections. No
  orthophoto (Norge i bilder needs a token). Finland is its neighbour both ways. Data checks at Preikestolen: one
  10 m step against FABDEM, the DOM (0, 0) against Copernicus. The defaults give 200 000 lines there, so R40 takes
  50-300 m.
- **Canada, done 2026-11-02** (sources `canada`, `canada_2m`, `mrdem30`; R41 Stawamus Chief): NRCan's HRDEM national
  mosaic 1 m (DTM, DSM), OGL - Canada 2.0, read as `FileBlocks` of 1 km from its 500 km COGs on AWS
  (`canelevation-dem`, up to 1 TB a file, float32 LZW 512 px, nodata -32767) in their own EPSG:3979, so the pixels
  are copied without resampling; lengths are off by the Lambert's scale (-0.26 % at Squamish, -0.75 % at Canmore,
  +1.75 % on the Niagara Escarpment, about -3 % at 60-65° N), as the description says. The cells come from
  `I = floor(x / 500 km) + 6, J = floor(y / 500 km) + 3`; the larger cells (5_3, 7_8, 11_4; 6_10 of the 2 m) are read
  first where they reach into a cell without a file; a cell without a file answers 404 (missing). The mosaic is
  rebuilt in place (all 58 files in 2026) and grows: "live" folders, no list of cells. Gaps from the 2 m mosaic (it
  has surveys missing from the 1 m: 29 → 100 % in cell 8_2, and a DSM-only far north from ArcticDEM), then MRDEM-30
  (30 m, lidar plus Copernicus GLO-30, its record's Copernicus sentence in the credit) instead of FABDEM, so Canadian
  runs stay open. No orthophoto. Neighbours: usa, alaska, alaska_ifsar (which got Alaska's box as `bbox`, so a
  Canadian border gap asks its index only there). Canada's 6.5 GB OSM extract is left out on the VPS, as the US's.
  Data checks PASS at Squamish and Canmore (Canmore: 17 % of the circle without lidar, filled).
- **New Zealand, done 2026-11-02** (sources `new_zealand`, `nz8m`; R42 Castle Hill / Kura Tawhiti): LINZ's national
  composites "New Zealand LiDAR 1m DEM" and "... 1m DSM" (the newest survey of each place, 2008-2026, NZTM2000,
  NZVD2016) from the nz-elevation bucket of the AWS Open Data registry (no key, no published limits), `FileBlocks` of
  1 km from one LERC COG per Topo50 sheet (24 × 36 km; `topo50_sheet`: a sheet holds its south edge), rewritten in
  place as surveys are added ("live"). Gaps: LINZ's contour-interpolated 8 m DEM (2012) on the same sheets, source
  `nz8m` (4 km blocks from (0, 2000), so no block crosses a sheet edge), then FABDEM. Credit "Sourced from LINZ.
  CC BY 4.0" linked to LINZ's attribution page (LINZ is the licensor of the composites). Not covered: the Chatham
  Islands (another CRS; kept out by `bbox`), the Kermadec and subantarctic islands; parts of Fiordland (the Darrans)
  still have no lidar and are filled from the 8 m DEM. No orthophoto (LINZ Basemaps needs a key; mail drafted). Found
  on the way: `net._gdal_http` allowed only `.tif` (now `.tif,.tiff`), and FABDEM's URLs of 170-180° E were
  wrong (`...E180` instead of `...W180`), so FABDEM was missing for all of New Zealand, Fiji and Chukotka (checked
  against the whole bucket listing).
- **France, done 2026-11-02** (sources `france`, `france_rgealti`; R43 the Verdon, R53 Saut du Doubs on the Swiss
  border): IGN's LiDAR HD MNT / MNS (0.5 m, Licence Ouverte 2.0) by a new WMS-R reader (`WmsrReader`, layer
  `WmsrTiles`): GetMaps of raw float32 heights (`data.geopf.fr/wms-r/wms`, Lambert-93) on IGN's own 1 km tiles,
  fetched at 1 m: on the pixel edges (x .75 / y .25) the server's 1 m answer is the exact 2 × 2 mean of the 0.5 m
  pixels (checked on whole tiles to 1.5e-4 m, float32), 2.8 MB a km² with `FORMAT_OPTIONS=compression:deflate`, about
  1 s a tile; a 0.5 m fetch only for grids finer than 1 m (`ResolutionTiling`: one `WcsTiling` per fetch
  resolution). RGE ALTI 1 m by the same reader fills the holes of a programme not yet finished (the Beauce: every
  tile missing, filled) and the sites closed to the public, then `europe`. Lambert-93's lengths are -0.1 % in the
  middle to +0.3 % in Corsica and the far north. IGN's servers answer LayerNotDefined (400) or 502 for a layer they
  have in about 2-3 % of the requests, in bursts of 1-2 s: the reader gives such answers two more rounds of
  `net._get`. The CGU's per-IP limits (WMS-R 40/s) make 2160 requests a minute for the host (no WFS is used).
  Orthophoto: IGN's BD ORTHO WMTS. Neighbours: swisstopo, luxembourg, spain, baden_wurttemberg; LiDAR HD reaches a
  few hundred metres into Switzerland (R53: swisstopo fills 0.02 km²). Offline, the Jura and Haute-Savoie fall into
  Switzerland's box. Open: per-tile edition dates (the WFS's `date_edition`; the credit takes the run's year), the
  overseas departments. The VPS keeps Geofabrik's 5.1 GB France extract (the user, 2026-11-02: its coast and cliffs
  then need no Overpass).
- **Czechia, done 2026-11-02** (source `czechia`, R44 Adršpach): ČÚZK's DMR 5G (terrain) and DMP 1G (surface), 2 m,
  CC BY 4.0, credited "ČÚZK, <year of the run>" (the terms' format; the services name no edition), from its keyless
  ArcGIS ImageServers (`ags.cuzk.gov.cz/arcgis2/rest/services/dmr5g|dmp1g/ImageServer`) by a new reader of Esri's
  "Export Image" (`ImageServerReader`, layer `ImageServerTiles`: tiles of a `WcsTiling` on the service's own grid,
  `format=tiff`, `pixelType=F32`, `noData=-9999`, nearest neighbour, `bboxSR=imageSR=5514`; `mosaic_rule` and
  `lock_raster_ids` ready for Ontario, Sicily, Queensland and Colombia). Each model has its own grid (DMR 5G pixel
  edges at 0.4/1.88 m mod 2, DMP 1G at 1.69/1.98): the working grid is EPSG:5514 on the terrain model's pixels, the
  surface model is interpolated onto it by the mosaic. The answers name a `LOCAL_CS` (the CRS is forced) and
  errors come as HTTP 200 JSON labelled `image/tiff` (the TIFF magic is checked; never stored). On its grid the
  service returns the stored values exactly (a box equals its halves and a shifted box; checked again at Prachovské
  skály). Without `noData` it answers 0 outside the country. Courtesy cap of 4 connections. Orthophoto: ČÚZK's Web
  Mercator tiles up to zoom 20 ("ČÚZK – on-line"). Neighbours: geoportal, slovakia, austria, saxony. The family
  comes first in FAMILIES: its offline boxes lie inside Poland's and Slovakia's. The towers of Adršpach survive at
  2 m (6 % of the pixels steeper than 70°).
- **Saxony and Baden-Württemberg, done 2026-11-02** (sources `saxony`, region DE-SN, R45 the Schrammsteine;
  `baden_wurttemberg`, DE-BW, R46 Beuron): GeoSN's and LGL's DGM1/DOM1, 1 m, dl-de/by-2.0 ("Quelle: GeoSN, Daten
  geändert"; "Datenquelle: LGL, www.lgl-bw.de, Daten geändert"), as ZIPs of 2 km tiles named by their south-west
  corner: GeoSN one GeoTIFF per ZIP on its Nextcloud share (about 16 MB; the share tokens are not official: the
  probe sees a change as a 404), LGL four 1 km XYZ grids (space-separated, centimetres, member names with a year)
  or four GeoTIFFs per ZIP at odd kilometres east (14.5 / 12 MB). A new layer, `ZippedTiles` (`ZipTiling`: a
  `MetricTiling` with an `origin`, the ZIP's URL from the corner), reads them through `SheetFile` with a members
  regex: every matching member merged on its pixels in the layer's CRS (LGL's DOM1 names a compound CRS with
  DHHN2016), byte caps on the download and on each unpacked member; Poland's sheets read as before (R1-R5 and R13
  unchanged, also on an empty cache). LGL's DGM1 WCS answers whole metres on 1.002 m pixels and is not used.
  `tools/check_source.py` compares the tiles with the members read by GDAL's own drivers: equal to the last bit.
  Neighbours: Saxony with geoportal, saxony_anhalt, czechia; Baden-Württemberg with hesse, swisstopo, france.
  Offline, Leipzig falls into Saxony-Anhalt's box, Heidelberg and Mannheim into Hesse's and eastern Saxony into
  Poland's. Open: GeoSN's official download-link index (an ArcGIS MapServer) instead of the share tokens; a
  streaming byte cap in `net._get`.
- **Merging wave 2**: `TIFF_MAGIC` is defined once in `sources/readers/__init__.py` (both new readers had it);
  `tests/test_neighbours.py::test_declared_neighbours` looks for any pair of touching boxes, not only the first
  offline boxes (Czechia's first box does not reach Saxony).
- **Bavaria and Rhineland-Palatinate, done 2026-11-02** (sources `bavaria`, region DE-BY, R47 Pottenstein;
  `rhineland_palatinate`, DE-RP, R48 Dahn): LDBV's DGM1 (1 m, CC BY 4.0, "Bayerische Vermessungsverwaltung –
  www.geodaten.bayern.de, Daten geändert") and DOM20 (0.2 m, image matching, 0.4-0.6 m), and LVermGeo RP's DGM1 and
  DOM1 (1 m, ALS, dl-de/by-2.0, "©GeoBasis-DE / LVermGeoRP <year>, dl-de/by-2-0, www.lvermgeo.rlp.de [Daten
  bearbeitet]"), all 1 km GeoTIFFs listed with size and SHA-256 by Metalink 4 documents (RFC 5854): Bavaria's
  `09.meta4` (22 MB, 4.2 MB gzipped, 71 979 tiles) and seven Regierungsbezirk documents for the DOM20 (there is no
  statewide one); RP's `dgm1_tif_07.meta4` and `dom1_tif_07.meta4` (12 and 7.6 MB, the survey years 2022-2025 in the
  names). A new listing, `MetalinkFiles` (own code from RFC 5854), fetches the documents once per TTL for all 0.25°
  tiles and keeps the matching files in `<top>/metalink/<key>.json.gz`; a new version policy, `ShaPerTile`, knows a
  file by its SHA-256 (Bavaria's files are replaced in place without a year: a new checksum is downloaded again and
  the older file deleted; the newest year per tile wins in RP); the layer is `MetalinkTiles`. `Download` gained
  `average` (Bavaria's DOM20 averaged 5 × 5 to 1 m before caching, the mean of the valid pixels: 49 MB read, 2.2 MB
  cached per km², 0.7 s, about 34 MB peak; the user's decision) and `crs` (RP's DGM1 names ETRS89 / UTM 32N +
  DHHN2016, written as EPSG:25832). Orthophotos `by_dop20c` and `rp_dop20` (WMS, no key). Neighbours: Bavaria with
  austria, hesse, saxony, baden_wurttemberg, czechia; RP with hesse, luxembourg, france, baden_wurttemberg,
  north_rhine_westphalia. The probe reads the first KB of an answer across chunks (LVermGeo RP's MapServer sends
  its XML declaration alone as the first one). Open: falling back to the `download2` mirror; the mean or the
  maximum for the DOM20 over trees.
- **Scotland, done 2026-11-02** (source `scotland`, region GB-SCT, R49 the Old Man of Hoy): the Scottish Remote
  Sensing Portal's open bucket `srsp-open-data` (AWS Open Data, OGL v3), listed by our own S3 ListObjectsV2 code
  (`sources/indexes/s3listing.py`, plain `requests`, no obstore) per 0.25° tile: the OS 1 km names give the prefixes
  (`osgrid.py`: the 100 km square and the tens of kilometres east). Three collections of 1 km files at 0.5 m in
  EPSG:27700, composed newest first per 1 km block (`S3Blocks`: `ComposedBlocks` + `Windows`), by their flight dates
  from the portal's catalogue API: the coastal survey (Feb-Mar 2026), the National LiDAR Programme (from May 2025;
  COGs clipped at the coast, their overviews never read) and Orkney 2023 (uncompressed strips, PixelIsPoint with the
  corners on whole metres). A file's ETag is part of its name, so a re-uploaded file changes its block's key. The
  credit uses the catalogue's statements ("Crown copyright Scottish Government © Crown copyright and database right
  (2025)"; Orkney the OGL's default sentence). About 10 % of Scotland is covered (Galloway, Kintyre, Arran, Islay, the
  east coasts, the Small Isles, Orkney); Ben Nevis, Glen Coe and Skye wait for the releases of 2027. Phases 1-6, the
  Outer Hebrides and HES are left out. No orthophoto. Its offline boxes come before England's. Arran (Cir Mhor) gave
  10 lines, so R49 is on Hoy (lines of 50-250 m). Open: the national programme's empty DSM files (1285 bytes), the
  islands' height datum (ODN assumed).
- **North Rhine-Westphalia, done 2026-11-02** (source `north_rhine_westphalia`, region DE-NW, R50 Bruchhauser
  Steine): Geobasis NRW's WCS 2.0.1 (`wcs_nw_dgm`/`nw_dgm`, `wcs_nw_dom`/`nw_dom`, axes x/y, EPSG:25832, pixel edges
  on whole metres), 2 km tiles of 1 m, bit for bit the 1 km files (checked three times); the DOM answers 0 outside
  the Land (`zero_is_nodata`, DEFLATE asked), the DGM -9999. dl-de/zero-2.0, credited "Geobasis NRW, Daten geändert";
  orthophoto `nw_dop_rgb`; "live" folders; a courtesy cap of 4. Neighbours: hesse, lower_saxony,
  rhineland_palatinate.
- **Trento, done 2026-11-02** (source `trento`, region IT-TN (a lvl6 code, like IT-BZ), R51 the Colodri wall above
  Arco): the province's LiDAR 2014 DTM and DSM of first returns, 0.5 m ESRI ASCII grids of 500 m named
  `5h<E/100 m><N/100 m>` from the south-west corner (pixel centres on .25, edges on whole metres; checked again), no
  CRS in the files (EPSG:25832 imposed), read by `ZippedTiles` with a plain `SheetFile` (no members). CC BY 4.0,
  "Provincia autonoma di Trento - Servizio Geologico, LiDAR PAT 2014"; folder `2014`; a courtesy cap of 4; no
  orthophoto. Neighbour: south_tyrol (which wins in the overlap of the offline boxes; online the region decides).
  Open: `ZippedTiles` now also reads plain files (a better name).
- **Tasmania, done 2026-11-02** (source `tasmania`, region AU-TAS, family `australia`, R52 Cape Hauy and the Totem
  Pole): the State's Tasmania 2 metre DEM of 2021-08-14 (CC BY 3.0 AU, "The LIST © State of Tasmania"), officially an
  ELVIS order only, read from the only open copy, Alex Leith's verbatim upload to Source Cooperative (2023-11-29):
  one COG of 95 GB (457 618 × 284 791 px, float32, LZW, 512 px tiles, nodata -FLT_MAX, AHD, EPSG:28355, pixel edges
  at (0.6017318, 0.9) off whole metres; `grid_origin` the same), read in `FileBlocks` of 2 km (about 2 MB each; 1 km
  blocks would read twice the file tiles per km²), folder dated `20210814` (a static copy). No surface model. About a
  third of the State is interpolated from 10 m contours, without a mask; the note points to theLIST's "LiDAR
  Coverage Index - All Projects". Gaps from `europe`. Orthophoto: theLIST's ArcGIS tile cache (CC BY-NC-ND 3.0 AU,
  no key) shown unchanged, which rests on the site being non-commercial (kept: the user, 2026-11-02). Elsewhere in Australia `--source auto`
  gives `europe`. Open: the mirror promises no maintenance (the mail to theLIST, drafted, asks for streaming access
  and a lidar/contour mask).
- **Merging wave 3**: `rhineland_palatinate` and `north_rhine_westphalia` are neighbours both ways. Seen in wave 3's
  web app: a source note's "©" shows as "�" in an estimate's messages on Windows (likely the worker's stdout
  encoding; not checked on the VPS).
- **Open from wave 1**: a check of a block's ETag or Last-Modified against a file rewritten in place while it is read
  (Canada, New Zealand; GDAL keeps a file's header between reads); the acknowledgement of ArcticDEM (Polar Geospatial
  Center) for the DSM of Canada's far north in the 2 m mosaic; a link to kartverket.no in the map's attribution
  (`Credit.url` is the licence's); offline, Finland's box takes Finnmark and eastern Troms south of 70.1° N
  (Finland's border is too irregular for a few boxes; the online lookup decides); "Could not delete the work folder ...
  filled.npy (WinError 32)" when gap filling covers a whole search (seen in the Darrans); the surface models stand
  several metres above the terrain models on steep rock (the Stawamus Chief: now the first of the roadmap's *Priorities (open)*).

### Batch 3 of the survey's order (started 2026-11-02)
- **Plan** (the user, 2026-11-02): wave 0 research (Slovenia, Ontario, Sicily, Queensland; the German Länder left;
  the Arctic), wave 1 Slovenia, Brandenburg with Berlin, Schleswig-Holstein and Queensland, wave 2 the Arctic
  (ArcticDEM in UTM with an EGM2008 geoid correction, no DSM, Copernicus GLO-30 as the open gap filler: Greenland,
  Svalbard, Iceland, Nunavut; done 2026-11-03). Not now: Ontario and Sicily (the user), Saarland and Hamburg later, Thuringia (its
  download host answers a maintenance page; mail drafted) and Bremen postponed. Mails drafted to GURS (CLSS),
  Queensland (the licence's version), TLBG and SITR (`local/mail-drafts.md`, 14-17).
- **Slovenia, done 2026-11-02** (source `slovenia`, SI, R54 the Osp gorge): ARSO's lidar survey of 2011-2015 (LSS),
  its DMR 1 m as plain `x;y;z` text tiles of 1 km (`https://gis.arso.gov.si/lidar/dmr1/<block>/D96TM/TM1_<E>_<N>.asc`,
  about 26 MB each; a file in the wrong block answers 404), points on whole metres (pixel edges on .5, `grid_origin`
  0.5), heights to the centimetre, EPSG:3794, read bit for bit by GDAL's XYZ driver (`ZippedTiles` without members).
  The block of each tile comes from a static table of the official LIDAR_mreza_D96 index (21 263 tiles in 19 blocks,
  827 runs in the module); a tile outside it is missing without a request (`ZipTiling`'s `url` may give None). No
  surface model (the survey's is Esri zLAS only); no published limits: a courtesy cap of 2 connections (four at once
  from one IP, two data folders downloading together, stalled the server for minutes). Credit "Agencija Republike
  Slovenije za okolje, LiDAR DMR 1 m, 2011-2015" (CC BY 4.0; ARSO's terms PDF is served over HTTP only, named in the
  notice). Orthophoto GURS's DOF050, whose WMS answers 1.3.0 in EPSG:4326 with white images and needs 1.1.1 with
  lon-lat order (`OrthoService.wms_version`, also in `data.js` and the viewer; checked live). Before Austria in
  FAMILIES; Austria is its neighbour both ways. Open: the vertical datum (SVS2000 presumably, not named in the files);
  the CLSS 2023-25 survey (0.5 m, with a surface model) is in a viewer only (LAZ, 20 downloads a day): the mail to GURS.
- **Brandenburg with Berlin, done 2026-11-02** (source `brandenburg`, regions DE-BB and DE-BE, R55 the Rüdersdorf
  quarry): LGB's INSPIRE WCS 2.0.1 (`el_dgm1_wcs` / `el_dom1_wcs`, coverage `el_elevationgridcoverage`, axes x/y,
  EPSG:25833, pixel edges on whole metres), 2 km tiles of 1 m with DEFLATE (about 8 MB), bit for bit LGB's and
  Berlin's files. The DGM answers 0 outside the Länder (`zero_is_nodata`, as in M-V: the pit of Rüdersdorf crosses
  0 m NHN, so its 94 px of exactly 0.00 m are filled), the DOM -9999 untagged; the DOM is the lowest of each 5 × 5
  pixels of the 0.2 m image-matching bDOM. The extent comes with 0.01 mm of noise, so `WcsReader` reads extents to
  the millimetre (the edge tiles, answered HTTP 400, are missing rather than failed). dl-de/by-2.0 with LGB's example
  credit word for word ("© GeoBasis-DE/LGB, dl-de/by-2-0; © Geoportal Berlin, dl-de/by-2-0 (Daten geändert)").
  Orthophoto `bebb_dop20c`; "live" folders; a courtesy cap of 4. Neighbours: geoportal, saxony, saxony_anhalt,
  mecklenburg_vorpommern, lower_saxony. Little highline terrain: R55 finds 3 lines of 22-27 m on the quarry's north
  wall (the research's point, 1 km away, had none), kept as the source's test.
- **Schleswig-Holstein, done 2026-11-02** (source `schleswig_holstein`, region DE-SH, R56 Helgoland): LVermGeo SH's
  DGM1 only (the 0.2 m bDOM is uncompressed, about 105 MB per km², without Range). The whole Land's GeoJSON index
  (9 MB, 18 685 tiles, the survey year 2005-2025 in each link) is read once per TTL by `GeoJsonFiles` (a
  `MetalinkFiles` of GeoJSON), newest per tile. The files are plain "x y z" text (27 MB, no Range), read by `XyzFile`
  streamed with a byte cap, `text/plain` only. An outdated link answers HTTP 200 with an HTML page ("Die verwendete
  Massendownload-Datei ist veraltet"): an error, never cached, and the kept index and its 0.25° answers are forgotten
  so the next search reads it again. The server sends no intermediate certificate: D-TRUST BR CA 1-20-1 2020 is in
  `sources/certs/` and trusted for that host only (`net.HOST_CA_OF`, `net.verify`; valid to 2035-02-11, the server's
  leaf to 2027-04-15; checked live: without it Python fails the handshake). The sea has no gaps: in the newer surveys the
  North Sea is a constant 1.30 m written by the provider (one value, flat to the centimetre over whole tiles:
  Helgoland and Büsum 2025, Sylt 2024; its meaning unpublished), which counts as water through `Source.sea_fill`
  (the user's choice of 2026-11-03 among keeping it, a generic rule for flat fills and cutting it out: the heights
  stay, so lines over it are measured from 1.30 m, about high water); the Baltic and the surveys of 2005-2007 give
  the sea about 0 m, water by `SEA_LEVEL_TOLERANCE`. A first reading of "a water surface of 0.7-2.9 m" was the strip
  at the shore. Credit
  "©GeoBasis-DE/LVermGeo SH/CC BY 4.0 (Quelle verändert)"; orthophoto `sh_dop20_rgb`; a courtesy cap of 4.
  Neighbours: lower_saxony, mecklenburg_vorpommern, denmark. The probe reads the first KB of a tile (strategy `text`).
- **Queensland, done 2026-11-02** (sources `queensland` and `queensland_demh`, region AU-QLD, R57 Frog Buttress): the
  State's DEM time series ImageServer (ArcGIS 11.5, 536 rasters, one per project). The lidar DTMs (`product_type = 8
  AND res_value <= 1`: the type also holds photogrammetric 5-25 m DEMs and a bathymetry) by the service's ZOrder
  (newest first with a few exceptions the provider chose, kept) are asked by exportImage in GDA94 / MGA of the place
  (zones 54-56, `mga_crs`, `ImageServerTiles(zones=...)`) at 1 m, nearest neighbour: every project is stored in Web
  Mercator at 1.13-1.14 m, so the service resamples once; a box equals its halves. 1 km tiles of about 4 MB. Gaps
  from the same service's DEM-H (`queensland_demh`, 30 m), never FABDEM (BY-NC-SA cannot be combined with BY-SA).
  The terms (checked again live): the item info's "available publically under Creative Commons
  Attribution-Share-Alike licence (CC BY-SA)" without a version (data.qld.gov.au says CC BY 3.0: the mail asks); the
  services' Copyright Texts verbatim as the credits (the DEM's and the imagery's differ in punctuation; both end in
  the year 2026, kept verbatim: read them again when the service changes them), the no-warranty acknowledgement as
  the notice, the note says derived results are shared under CC BY-SA where they are an adaptation. Orthophoto the
  State imagery's tile cache to z20 (CC BY-SA too). A courtesy cap of 4. check_source all PASS in zone 56
  (Tibrogargan) and 55 (Townsville, my check). Open: DEM-H was not exercised by a search (only the probe and a
  recorded tile), zone 54 only by a recorded tile.
- **The Arctic on ArcticDEM, done 2026-11-03** (the user's choice: UTM, no DSM, Copernicus as the open gap filler):
  - *Geoid*: ArcticDEM's heights are above the WGS84 ellipsoid (the sea at 27-32 m), so `sources/vertical.py` moves
    them to EGM2008 before they are cached: PROJ's 2.5' grid `us_nga_egm08_25.tif` (80.6 MB, its sha256 checked)
    downloaded once into `cache/geoid/egm2008/` and read with rasterio, bilinear on its points; `FileBlocks` /
    `Windows(geoid=...)` cache each block as h - N (tag `vertical`, folder `-egm08`), N on a 9 x 9 lattice per 2 km
    block (within 1.5 mm of N at every pixel, 60-90 deg N). Never PROJ's own lookup: pyproj gives N = 0 without a word
    when it lacks the grid. Checked against GeographicLib's GeoidEval (Nuuk, Longyearbyen, Qikiqtarjuaq: within
    8 mm, my check) and by check_source against Copernicus (also EGM2008): Sam Ford (0, 0), median -0.26 m;
    Hafragil (0, 0), median -0.01 m.
  - *ArcticDEM v4.1 mosaic 2 m* (PGC, August 2023, CC BY 4.0 with PGC's NSF acknowledgement verbatim and the
    dataset's citation, both checked on its policy page): one COG per 50 km subtile of a 100 km tile of EPSG:3413 on
    PGC's AWS bucket (no key, no published limits), named from the block's position (`arcticdem_files`; four names
    of the research reproduced, a subtile over the ocean answers 404, three files checked live), read in 2 km blocks
    (about 2.5 MB, under a second each). A photogrammetric surface model with voids on the steepest faces; the
    sources have no surface model (the tree check is off) and fill the voids from open data only, never FABDEM.
    Each source's working grid is the UTM zone of its centre (one resampling).
  - *greenland* (GL, R58 Tasermiut: 35 506 lines, the best 346 m with 58 m of clearance; gaps from `copernicus`,
    a new source of GLO-30 alone sharing europe's surface folder): six offline boxes before Canada's, clear of
    Iceland; no open orthophoto. *svalbard* (regions NO-21 and NO-22, R59 Templet: 35 lines, sedimentary slopes):
    the Norwegian Polar Institute's orthophoto tiles in Web Mercator to z17, "© Norwegian Polar Institute" with a
    link to npolar.no, CC BY 4.0 by its terms (they except only the service in EPSG:25833, CC BY-NC 4.0, which is
    not used; the one used is the same imagery in Web Mercator: a question to NPI); Geofabrik's norway extract holds
    both regions. *nunavut* (region CA-NU, option B: R60 Sam Ford, 33 203 lines at r 350 m, the best 71 m with 64 m
    of clearance): gaps from `mrdem30`, `canada` its neighbour both ways; `canada_2m` now credits PGC too (its far
    north is ArcticDEM moved to CGVD2013). Its Geofabrik extract (1.5 GB, mostly coastline) is left out on the VPS
    like Canada's. Open: a sub-pixel shift check against NRCan's lidar around a Nunavut community (GLO-30 fits too
    badly on 1000 m walls: Tasermiut and Uummannaq disagree; under *To check*); NPI's 5 m DTM of Svalbard as its gap
    filler.
  - *Iceland* (source `iceland`, IS, R62 Hafragil): ArcticDEM, its voids from `islandsdem10`, then `copernicus`.
    `islandsdem10` (by hand, R61) is the Natural Science Institute of Iceland's (Natturufraedistofnun, formerly LMI)
    IslandsDEM v1.0: one national COG (3 GB: 52 000 x 37 000 px, float32, ZSTD with predictor 2, decoded by the
    wheels' GDAL on Windows and in the image; heights above sea level, merged from ArcticDEM strips, lidar and
    GLO-30), read in 5 km `FileBlocks` on its own pixels in EPSG:8088 (Lambert 2016: scale within 0.035 % over
    Iceland); exactly the file's values, check_source (0, 0) against Copernicus. Credit in the open data page's
    pattern ('"IslandsDEM v1.0" by Natturufraedistofnun is licensed under CC BY 4.0', its Icelandic name in the files
    and the map) with the Copernicus sentence. The orthophoto "Grunnkort - Loftmynd" (25 cm or better, not yet the
    whole country; CC BY 4.0 by its metadata record) comes from the institute's MapCache, a WMS 1.1.1 serving
    EPSG:3857 only and answering PNG to a JPEG request: `OrthoService.wms_crs = "EPSG:3857"` asks each tile's
    Mercator box (server and viewer; `data.js` names it only when not EPSG:4326) and non-JPEG answers are cached as
    JPEG over white. It is slow (about 1 s a tile: R61's circle took 51 min for 12 498 tiles), so detailed tiles are cached for the
    20 best groups only, circles too (`detail`, as swisstopo; the user, 2026-11-03). Courtesy caps of 4
    for ftp.natt.is and gis.natt.is. At Hafragil 2 m gives 965 lines with at most 2.2 m of clearance where 10 m gave
    7 492 with 16.5 m: both models agree on the canyon's section, its walls are about 60 deg, and 10 m smooths them
    into sharp edges. Open: IslandsDEM 2 m (no index or URL pattern: ask natt@natt.is).

### Batch 4 of the survey's order (started 2026-11-03)
- **Plan** (the user, 2026-11-03): wave 0 research of Colombia, British Columbia, Saarland and Hamburg; wave 1
  Saarland and British Columbia. Hamburg not built: its DGM1 2022 and image-matching bDOM 2022 (one 1.3 GB ZIP each,
  dl-de/by-2.0) are readable by the same ZIP part, but the city has no highline terrain (at most 13-14 m of relief
  within 11 m at Blankenese); worth it only to close the coverage map's hole (built in batch 6, coverage only).
  Colombia waits for IGAC: its MDT
  ImageServers (CC BY 4.0 per the open data catalogue, the services name no licence) are on mapas2.igac.gov.co, which
  refuses connections from outside Colombia, and mapas.igac.gov.co/image answered 502 for an afternoon; Suesca's rocks
  have 10 m only. Mails drafted to LVGL, LidarBC and IGAC (`local/mail-drafts.md`, 21-23).
- **Saarland, done 2026-11-03** (source `saarland`, region DE-SL, R63 the Michelbach quarry at Schmelz): LVGL's
  lidar DGM1 and DOM1 of 2025 (1 m, float32, cm, DHHN2016, EPSG:25832, pixel edges on whole metres), open data under
  dl-de/by-2.0 ("© GeoBasis DE/LVGL-SL {year}, dl-de/by-2-0, Daten geändert"), in six district ZIPs per model on
  LVGL's Nextcloud share (5.5 and 6.2 GB). No WCS, ATOM or per-tile files exist (the 2016 DGM's INSPIRE feed hands out
  WMS pictures), so a new part reads one member at a time by HTTP Range: the archives' central directories (35-106
  kB each) kept per TTL with their ETags, one Range of about 2 MB a tile, CRC-32 checked (`ZipDirectories`,
  `ZipMember`, `ZipMemberTiles`; own code on the standard library: remotezip and fsspec make their own requests
  outside `sources.net`, without host slots, rates, retries or `servicecounts`, and keep no directory between
  runs). The share's token is resolved from its stable redirect (`cloud/freiegeobasisdaten`; the link of 2025 is 404);
  the 12 archive names are fixed in the module. The survey holds patches at 0 m with falling rims (327_5485, 343_5457:
  a ramp of five pixels), so heights below 100 m and 6 px around them are no data (the user: 6 px), filled from
  `europe`; the lowest ground found is the Moselle at Perl, 140.5 m. Orthophoto LVGL's DOP 2025 (WMS `sl_dop`,
  DOP20, white beyond the Land). Data checks: 12 PASS at the quarry and at R63. The first place tried, the
  Felsenwege at Saarbrücken (Buntsandstein walls of 18-25 m), gives no lines: its walls face the Saar, not each
  other. At Kleinblittersdorf LVGL's tiles reach some 300 m into France. Before `rhineland_palatinate` in SOURCES
  (its offline box holds the Land); neighbours RP, France, Luxembourg; Geofabrik's `saarland` extract (0.05 GB). Open: a patch
  at a tile's edge leaves its rim in the next tile (rare: apply the rule on the mosaic if one shows up); LVGL's
  answer on limits and the stable link (mail 21).
- **British Columbia, done 2026-11-03** (source `british_columbia`, region CA-BC, R64 McIntyre Bluff at Oliver):
  GeoBC's LidarBC DEM and DSM (1 m; BCTS 2016 2 m), OGL-BC ("Contains information licensed under the Open Government
  Licence – British Columbia.", the licence's default: LidarBC names none), GeoTIFFs per BCGS 1:20 000 sheet or 1:2 500
  tile and survey year on GeoBC's object storage, NAD83(CSRS) / UTM 8-11 (2023+ files name the compound EPSG:6653/6654
  with CGVD2013: `windows._same_crs` takes a compound CRS by its horizontal part). Found through the "Access Only"
  FeatureServer `LiDAR_BC_S3_Public` (the user's choice) and confirmed by a ListObjectsV2 per (sheet, survey folder),
  which drops its wrong entries (LAZ listed as `.tif`, "2011" paths that answer 404) and gives the ETags; answers
  kept 30 days (monthly publication). Blocks of 1 km composed newest first; the working grid NAD83(CSRS) / UTM of the
  place; gaps from `canada` (HRDEM 1 m), `canada_2m`, `mrdem30`, never FABDEM. It adds the provincial programme's
  2023-2025 surveys (212 000 km² published, monthly more; HRDEM had a value at 5 of 42 random points there), newer
  surveys in the Okanagan (2024/2025 against HRDEM's 2018/2019), raster DSMs on the programme's tiles, and older
  places HRDEM lacks (Kinnaird Bluffs, Castlegar). At the Chief it holds the same surveys as HRDEM (72 % of a 500 m
  window from LidarBC, no raster DSM there): R41 is pinned to `--source canada` (unchanged), and `canada` is not
  British Columbia's neighbour (R41 would fill its border pixels from LidarBC). R64 narrowed to r 300 m and 50-200 m
  (108 228 lines in 522 spots; r 600 m gave 210 425). Geofabrik's `british-columbia` extract (1.2 GB, the fjords' coastline) is left out on the VPS as Canada's
  (`OSM_EXTRACTS_SKIP`, 2026-11-04). Offline Victoria and Vancouver stay with the USA's boxes (as for
  `canada`). No orthophoto (BC's imagery WMS is "Access Only"). Open: the "PixelIsPoint" files of 2015-2018 and
  2021-2022 lie half a pixel off the "Area" ones (Chief 2016 against 2019 (-0.5, +0.5) px, Skaha 2017 against 2024
  (+0.5, -0.5) px) and `GTIFF_POINT_GEO_IGNORE` does not fix it: which is right needs an independent reference (and
  LidarBC's answer, mail 22); the 2022+ 1:20 000 sheets are one-row strips (about 30 MB read per 1 km block): wider
  blocks along the rows, or measure jobs first; `ComposedBlocks` keys a block by the files within the search's
  bounds, so another extent reads it again (key it by every file over the block); on BC's DSM (its DTM on bare
  ground) `obstacles.RULE` keeps 97 % of the rock-only lines clean but misses 54 % of the lines over a tree at R64
  (pines within the 2 px envelope of the walls; `tools/obstacle_study.py`): McIntyre Bluff goes into the places of
  the obstacles task (branch `obstacles-fine-grid`, its forest-edge case) before any change of the rule.

### Batch 5 (started 2026-11-14)
- **Plan** (the user, 2026-11-14/15; the list of what was left after batch 4, the licences of the doubtful rows
  rechecked live on 2026-11-14): 17 sources chosen. Ireland was dropped at gate 0 (only Dalkey Quarry and Howth of 16
  crags have tiles). Wave 1, existing parts: French overseas, Caribbean Netherlands, TINITALY, Sardinia, the
  Netherlands, Faroe, Australia, Uruguay. Wave 2, new parts: an Esri LERC elevation-tile reader (Northern Ireland's 2021
  coastal DTM at Fair Head and Rio de Janeiro's 5 m DTM), Mexico (INEGI's 5 m lidar DTM/DSM), Tuscany (all sheets,
  credited per owner: MATTM's are CC BY-SA), Cyprus (the 2019 tiles reprojected by DLS: resampled twice), Estonia,
  Madeira (own mirror copy) and Valle d'Aosta (own copy of the one 9.85 GB ASC, the DSM later by hand). Batch 6:
  Wallonia (0.5 m; averaged to 1 m from 2026-11-22, its own 0.5 m again since 2026-11-26) and Hong Kong (0.5 m) as
  own copies. Mails drafted (local/mail-drafts.md 27-30): DAERA, IPP,
  Valle d'Aosta, DLS.
- **Wave 1, done 2026-11-15** (in main as one commit, its commits under tag `history/new-sources-5-w1`; R66-R73;
  every existing regression entry unchanged):
  - *French overseas* (`france_guadeloupe` with Saint-Barthélemy and Saint-Martin, `france_martinique`, `france_guiana`,
    `france_spm`): IGN's RGE ALTI 1 m by WMS-R, one layer each in its native CRS, chosen by bbox (Nominatim says "fr"
    in every territory). Guadeloupe's, Martinique's and SPM's pixel centres lie on whole metres (`origin` 0.5), French
    Guiana's edges (recorded answers pin each). Geofabrik's guadeloupe, martinique, guyane extracts by source; SPM's
    is Canada's. R66: the gorge above the Grand Saut d'Eau (446 lines).
  - *TINITALY* (`tinitaly`, INGV's 10 m WCS, CC BY 4.0): `--source auto` in Italy outside its regional sources (europe
    before), and South Tyrol's and Trento's gap filler before `europe` (behaviour change: R30's grid margin is now
    filled by TINITALY, so that run is credited to INGV and is CC BY; no entry's numbers changed). Neighbour of
    swisstopo and slovenia only: austria and france already declare six (`countcube.PARTNERS`). R67: Gaeta (98
    lines). *Sardinia* (`sardinia`, region it-88): the coastal lidar DTM/DSM 1 m 2008 through a GeoServer WFS of tile
    ZIPs (`WfsFeatures`, `WfsFeatureTiles`), gaps from tinitaly then europe; France's Corsica box starts at 41.32 (La
    Maddalena to Sardinia). R68: Cala Gonone (21 846 lines in 624 spots).
  - *The Netherlands* (`netherlands`, PDOK's AHN4 WCS, CC0) and *Caribbean Netherlands* (`saba`, `sint_eustatius`,
    `bonaire`: whole-island 0.5 m files naming only a LOCAL_CS, read with `FileBlocks(force_crs=True)` on a 2 m grid:
    the DTM has pinholes under forest), all chosen by bbox (Nominatim says "nl" in the islands and in Sint Maarten,
    which falls in no box). `netherlands` comes before `germany` in FAMILIES with 43 offline boxes that keep off German
    and Belgian land (93 % of the European Netherlands; a strip along the German border still falls to Germany
    offline). Neighbour of NRW only (Lower Saxony declares six). R69: the ENCI quarry (2 724 lines, most across the
    quarry lake and the DTM's holes filled from FABDEM), R70: The Quill (299). *Faroe Islands* (`faroe_islands`): the
    Environment Agency's 2 m DSM 2015 (an upsampled ArcticDEM) as terrain, gaps from copernicus; R71: Enniberg (1 039).
  - *Australia* (`australia`, Geoscience Australia's 5 m lidar DEM by WCS 1.0.0 in EPSG:4283: `GeoPixelTiling`,
    `GeoWcsReader`, `GeoWcsTiles`): about 3 % of the country, so a static mask of the cells with data
    (`sources/catalogue/australia_dem5m_cells.npz`, `tools/au_coverage.py`, refreshed by hand when GA adds surveys)
    gives `has_data_near` and `instead_without_data="europe"`; no neighbours (Queensland is CC BY-SA, never mixed with
    FABDEM). R72: North Head (230 lines). *Uruguay* (`uruguay`, IDE's 2.5 m photogrammetric DTM, 6 597 sheets named
    from their cell, whole-file downloads resampled per sheet): R73 Arequita (109 lines; Quebrada de los Cuervos gives
    none at 2.5 m).
- **Open from wave 1**:
  - basisdata.nl (Caribbean Netherlands' files) blocked this network's address on 2026-11-15 after about 18
    parallel window reads per island at 4 connections (a block, confirmed 2026-11-23; the public site's server is
    not blocked): the host is at 1 connection per data folder and 54 requests a minute, every range request in
    its turn through our own range reader (the user's decisions of 2026-11-23 and 24; untried against the real host
    from here); the islands' `check_source`, probe and R70's re-run wait (the sources stay in main, the user's
    choice); mail 31 to Het Waterschapshuis drafted, waiting to be sent.
  - The six-neighbour cap of the country cube (`countcube.PARTNERS`) kept TINITALY from Austria and France and the
    Netherlands from Lower Saxony: their border strips fill from 30 m data. Raising it changes the cube's format: a
    task of its own later (the user, 2026-11-15).
  - Réunion and Mayotte (RGE ALTI layers exist; built in batch 6), the overseas DSM (MNS Correl only resampled), AHN5 and AHN6 (licence
    and URL pattern: a mail to info@ahn.nl), filling the AHN DTM's wall gaps from its own DSM instead of 30 m data,
    TINITALY's surface gaps (South Tyrol's and Trento's surface gaps in Italy take TINITALY's terrain, no trees).
  - The VPS downloads every new OSM extract (italy 2.25 GB, isole, australia, netherlands, ...: the user kept them all,
    2026-11-15; `OSM_EXTRACTS_SKIP` unchanged). docs/images/coverage-* not re-rendered (`tools/coverage_media.py readme`).
- **Wave 2, done 2026-11-15** (five branches merged into `new-sources-5-w2`, each reviewed for scope and code and
  fixed by its worker; into main as one commit on the user's word; R74-R82; the existing entries the agents ran again
  unchanged, R74 re-baselined twice within the wave):
  - *Northern Ireland's coast* (`northern_ireland`, region gb-nir): DAERA's 2021 NI 3D Coastal Survey DTM (0.25 m
    lidar, the intertidal zone and about 200 m inland, OGL) is published only as an Esri elevation tile cache (LERC1
    tiles of 257 × 257 corner samples in Web Mercator): a new part, `LercTiles` (`MercatorTiling` at the level whose
    cell on the ground suits the grid, at most 19; `LercTileReader`: one GET per tile, no Range, 1 MB cap, no data from
    the blob's own mask, valid 0 m kept), reprojected once onto ITM (EPSG:2157); a static cells mask
    (`northern_ireland_dtm_cells.npz`, `tools/lerc_coverage.py`) decides which tiles a search asks and, with `near_m`
    100, where `--source auto` takes it. Chain: `northern_ireland_10m`, then europe; `instead_without_data`
    `northern_ireland_10m`. Offline boxes split at 5.85 W so the Mull of Kintyre, Southend and Sanda stay Scotland's.
    No orthophoto (DAERA's would load from tiles-eu1 in visitors' browsers, outside the promised rate). R74: Fair Head
    (2 522 lines in 31 spots). Behaviour change in the wave: `mosaic.src_pixel_m` counts an EPSG:3857 pixel at its
    ground size (times the cosine of the grid centre's latitude), so NI's level-17 tiles (1.19 m, 0.68 m on the
    ground) are averaged onto a 1 m grid, not interpolated; only the two LercTiles sources are in EPSG:3857.
  - *Northern Ireland inland* (`northern_ireland_10m`, the user's words of 2026-11-15: "If there is - use it"):
    OSNI's Open Data 10 m DTM (interpolated from the Enhanced DTM 2014-2016, OGL), six OpenDataNI ZIP archives of
    "x y z" sheet members, read one member at a time by Range (`ZipSheetTiles`: `ZipSheetIndex`, `ZipSheetReader`);
    the stable links redirect to signed Cloudflare R2 URLs, resolved again for every read and never stored or
    printed (`cache.clean_url`/`clean_error` mask X-Amz-* and Signature=). Irish Grid TM75 (EPSG:29903), no offline
    boxes (chosen through `northern_ireland` only), gaps from europe. R82: Binevenagh (8 lines in 6 spots). R74
    re-baselined: its 1.10 km² of gaps now from the 10 m DTM, not FABDEM (lines and spots the same, anchors 45 171 →
    43 425).
  - *Rio de Janeiro city* (`rio_de_janeiro`, bbox of the city): Instituto Pereira Passos' 2019 lidar DTM degraded to
    5 m (CC BY 4.0), the same `LercTiles` part from a city project's layer on tiles.arcgis.com (level 15, floor -5 m
    for the sea's artefacts, its own cells mask), onto SIRGAS 2000 / UTM 23S; `instead_without_data` europe (Niterói
    is in the box). R75: Pão de Açúcar and Morro da Urca (536 lines in 34 spots).
  - *Mexico* (`mexico`, before `usa`): INEGI's 5 m lidar terrain and surface models (2006-2012, editions 2011-2012,
    about half the country), one ZIP of an ArcInfo GRID per 1:10 000 sheet (`InegiSheets`: the download viewer's
    undocumented JSON per sheet, a static mask of the sheets' cells `mexico_sheets.npz` from `tools/mx_sheets.py`,
    each GRID cut to its cell + 10 m: the files' TIN edges reach 73 m off), working CRS Mexico ITRF92 / UTM of the
    place (no resampling); neighbour of usa (both ways), offline boxes as a staircase off US land plus
    `border_boxes`; `instead_without_data` europe (the Copper Canyon, Basaseachi). R76: El Potrero Chico (60 375
    lines in 3 027 spots, 13 374 over trees: the DSM's crests).
  - *Tuscany* (`tuscany`, region it-52, after sardinia, before tinitaly): Regione Toscana's cartoteca, 1 m (some 2 m)
    lidar sheets of 2004-2017 of two owners (`CartotecaTiles`: the WFS type `rt_cartoteca.lidar2k`, one
    GetFeatureInfo per survey for the files' hashed URLs, every survey of a sheet that adds data to the newer ones,
    newest first: footprints are partial). Each run is credited by the owners whose files wrote a pixel
    (`Layer.used_entries`, `credits_by_pixels`): Regione Toscana CC BY 4.0, the Ministry (MATTM, also the 351 sheets
    co-owned with the Pisan municipalities, owner read from the licence PDF in each ZIP) CC BY-SA 3.0 IT with a
    share-alike notice (the user's gate 0, 4 a). Chain: tinitaly, then copernicus, never FABDEM. R77: the Carrara
    marble basins (29 333 lines in 517 spots, all Regione Toscana's 2012 sheets).
  - *Cyprus* (`cyprus`, government-controlled area): DLS's 2019 DTM 1 m and DSM 0.5 m (CC BY 4.0) from its INSPIRE
    download folder, 2.5 km tiles that DLS reprojected into ETRS89 degrees, read in 1.25 km blocks and warped back
    onto Cyprus LTM (EPSG:6312) by `Windows(warp=)` (nearest for the DTM, average for the DSM: resampled twice, some
    steps on walls a pixel off). R78: Avakas gorge (8 lines in 3 spots; Cape Greco gave none).
  - *Estonia* (`estonia`): Maa- ja Ruumiamet's DTM 1 m (5 km sheets read by our own range requests,
    `Windows(ranged=True)`: the PHP download address is no .tif for /vsicurl/ and answers errors as 206 HTML pages)
    and DSM 1 m (1 km sheets downloaded whole, `MetricSheetTiles`); the release folder `20260409` is set by hand;
    the Board's orthophoto. R79: Pakri cliff (23 lines in 9 spots; Rummu's quarry gave no open anchor).
  - *Madeira* (`madeira`, region pt-30, before spain) and *Valle d'Aosta* (`aosta_valley`, region it-23, DTM only):
    own copies in the local mirror (the user's gate 0, 5 a and 6 b), cut by `tools/mirror_tiles.py` into 2 km tiles on
    each dataset's own pixel grid (`GridTiles(origin=)`; Madeira 235 tiles with data, 0.33 GB; Aosta 914, 1.46 GB):
    DROTe's MDT 2 m (photogrammetry 2018-2019, "No conditions apply", Madeira island only, gaps from europe) and the
    region's DTM 2005/2008 2 m (CC BY 4.0, one Deflate64 ZIP of a 9.85 GB ASCII grid, gaps from tinitaly then europe).
    Behaviour change: `choose_source` gives an unavailable source's place to the next available source of that place,
    else europe (without the mirror Valle d'Aosta takes TINITALY; Slovakia and Madeira europe as before). R80: Cabo
    Girão (10 458 lines in 132 spots), R81: Arnad (123 lines in 29 spots), both skipped without the mirror's folders
    (`needs_path`).
- **Decided by the coordinator, not asked of the user** (2026-11-15): Tuscany's last filler is copernicus, not FABDEM
  (MATTM's CC BY-SA and FABDEM's CC BY-NC-SA in one run, as Queensland is kept apart); the cos(lat) correction of the
  resampling choice is limited to EPSG:3857 (degrees still count as 111 320 m: no existing result moved; under *To
  check*); OSNI's 10 m DTM for inland Northern Ireland follows the user's words of 2026-11-15 (above).
- **Open from wave 2**:
  - Valle d'Aosta's DSM (DSM0508_002) comes by hand later (the user, 2026-11-14; batch 6: waits for mail 29).
  - Valle d'Aosta and Madeira need their folders in the local mirror (`FINDALINE_MIRROR`, docs/deployment.md section
    16): the VPS's mirror holds Slovakia's only (the user, 2026-11-15), so there Valle d'Aosta falls back to TINITALY
    and Madeira to europe until `madeira/` and `aosta/` are copied next to `slovakia/`.
  - Done 2026-11-15 (the user's gate 2): `aosta_valley` and `swisstopo` are neighbours both ways, swisstopo's sixth
    and last slot; in swisstopo's list before `tinitaly` (neighbours fill in turn and TINITALY's box holds Valle
    d'Aosta; no Switzerland cube exists, so no partner index moved). `tools/border_study.py boxes`: 100 % both ways.
  - Tuscany: the share-alike notice's wording (`TOS_MATTM_CREDIT`) kept as it is (the user, 2026-11-15); open: the
    2021 image-correlation DSM (EPSG:7791) as an option, and the noRT layer (the 2019-2021 lidar, for public bodies
    only).
  - Mexico's DSM has crest spikes (1 259 px more than 30 m above the DTM at R76; 22 % of its lines marked over
    obstacles, median surface clearance -32 m). The user's decision (2026-11-15): search for a fix of the spikes
    (cleaning the DSM against the DTM, or another rule for this source); obstacles stay on until then. A new
    INEGI edition comes only through a search with `--update` (`cache update` never touches the frozen sheets).
  - Rio covers the city only; IPP's layer is a project's and may vanish (the source then falls back to europe); its
    1 m and 2024 files are asked by mail 28.
  - Northern Ireland: DAERA's tiles at the 54/min the mail promises (`net.HOST_RATES_OF`) until DAERA answers (mail
    27). The cells masks of both LERC sources are refreshed by hand (`tools/lerc_coverage.py`).
  - Porto Santo, the Desertas and the Selvagens could come from the 5 m ZIP of the same DROTe record (not used; the
    2 m covers Madeira island only, and Madeira's offline box does not reach the Selvagens). Built in batch 6.
  - Estonia: a new upload of the whole country needs `EE_RELEASE` changed by hand.
  - Mails 27-31 drafted, not sent (DAERA, IPP, Valle d'Aosta, DLS, Het Waterschapshuis).
  - The VPS will download the new Geofabrik extracts: nord-ovest (Valle d'Aosta), portugal (Madeira), centro
    (Tuscany), ireland-and-northern-ireland, sudeste (Rio de Janeiro), mexico, cyprus, estonia.

### Batch 6 (started 2026-11-15)
- **Plan** (the user, 2026-11-15, from the list of sources still waiting: "Wallonia;Hong kong; Valle d'Aosta, surface
  model; Porto Santo, Desertas; Portugal mainland + Azores; New South Wales; Italy's national lidar - give link i will
  check; Thuringia; Saint Vincent; ACT, South Australia's coast; Bremen, Berlin; Réunion and Mayotte; Shizuoka and
  Tokyo:;Ontario - can we check if it is better data?; Ireland; Hamburg"): manual downloads by the user, automatic
  sources built, "Store native resolution, with our usual compression", and the area download window grouped
  "Continent -> Country -> Country Area / dataset". Berlin was built already (in `brandenburg`). Spain's finer models
  and the USA's OPR DEMs are other sessions'; hosting the mirror and deploying are outside the batch. What stays
  unbuilt is specified in [new-sources-6/spec.md](new-sources-6/spec.md), so that a later session builds each
  without new decisions.
- **Built** (2026-11-15/16, its commits under the tag `history/new-sources-6`, each part reviewed for scope and code):
  - *The area download window* (`tools/area_rows.py`, `tools/area_download_tui.py`): Continent → Country → area; a
    country level only for a country of two or more rows (the user: "No, only countries with multiple options"); a
    territory under the continent where it lies ("move them to correct continent": Guadeloupe, Martinique and the
    Caribbean Netherlands in North America, French Guiana in South America, Réunion and Mayotte in Africa) and under
    its country's group there; the Canary Islands, Madeira, Svalbard and Jan Mayen stay in Europe ("Windows ok",
    gate 0). 84 rows. Since 2026-11-18 also a row per state of the USA (50) and per province and territory of
    Canada (13), parts of the country-wide sources `usa` and `canada` and no areas of the map, the rows of each of
    those two sources downloading in turn: 146 rows (docs/country-precompute.md, section 3, "The USA and Canada by state and
    province").
  - *La Réunion and Mayotte*: `france_reunion` (IGN's LiDAR HD MNT / MNS 0.5 m by WMS-R, fetched at 1 m, gaps from
    `france_reunion_rgealti`, RGE ALTI 1 m), R93 Cilaos (4 226 lines in 50 spots); `france_mayotte` (RGE ALTI 1 m),
    built with the sea floor rule below; no entry (no line).
  - *Hamburg* (`hamburg`: LGV's DGM1 and image-matching bDOM1 2022, members of two ZIP archives by Range) and *Bremen
    and Bremerhaven* (`bremen`, `bremerhaven`: Landesamt GeoInformation Bremen's DGM1 / DOM1 of 2017 and 2015, XYZ
    members of a ZIP per city and model, two areas `de-hb`, `de-hb-bhv`): coverage only, no entry.
  - *Tokyo and Shizuoka* (`tokyo`, `shizuoka`): 0.5 m lidar terrain grids in sheets of the plane rectangular grid,
    Tokyo's from a static table of 18 891 sheets (`tools/tokyo_sheets.py`), Shizuoka's LP grids from its bucket's
    listing, composed newest first; no surface model. R84 Okutama (9 lines in 5 spots), R85 Jogasaki (1 002 in 22).
  - *Yamanashi* (`yamanashi`, jp-19; built 2026-11-26, tag `history/yamanashi`): the prefecture's 0.5 m lidar grids
    of 2019-2022 from AIGID's `japan-pointcloud` bucket (CC BY 4.0), terrain (folder 03) and the surface model
    without wires (DSM2, folder 02; the user's choice), listed per 1/50000 block; neighbours Tokyo and Shizuoka.
    Known: lakes are no data in the terrain and are filled as land from the 30 m models; "2024" is the files'
    publication label. R95 Mizugaki-yama (3 286 lines in 151 spots).
  - *Kanagawa and Miyagi* (`kanagawa`, jp-14; `miyagi`, jp-04; built 2026-11-27, tag `history/japan`), read on
    demand, terrain only. Kanagawa: the prefecture's 0.5 m MESH grids of 2019-2024 from its bucket
    `kanagawa-pointcloud` (fixed-width `.lem` text), newest folder first; neighbours Tokyo, Shizuoka, Yamanashi;
    its surface model exists for the 2022 area only and is not built. R97 Jogashima (353 lines in 10 spots).
    Miyagi: the prefecture's 1 m grid from `gic-miyagi`, listed by a table shipped in the repository and
    refreshed by hand; the rows its files flag -9999 hold heights the provider interpolated (a lake's level, a
    block on a cliff) and are kept (the user, 2026-11-27: 115 lines with them at R98, 98 without); where no
    sheet lies within 2 km of a search's centre the 30 m source takes over. R98 Banji-iwa (115 lines in 14
    spots). The sets published as large archives (Kyoto, Tottori, Toyama, Nagano, Hyogo) are not built: the
    user, 2026-11-27, dropped the archive reader for now and asks the providers whether a tiled copy may be
    hosted (the Survey Act's Article 43: a copy receivable by the public needs the planning body's approval).
  - *The Forestry Agency's areas* (`mie`, `yamagata`, `nagano`, `hiroshima`, `okayama`, `ishikawa`; built
    2026-11-27/28, tag `history/japan-forest`; stage 3a, 2026-11-28: `niigata`, `toyama`; stage 3b: `tokushima`):
    the Agency's 0.5 m
    DEMs of forest planning areas and of its disaster surveys (PDL 1.0), one source per prefecture (the user,
    2026-11-27), read in blocks of 500 m from
    tiled quarter files; each covers part of its prefecture, and the 30 m source takes over where no data lie
    within 2 km of a search's centre. `nagano` is the Inadani area alone and becomes the middle layer of
    Nagano's stack when the prefecture's own sets are built (its entry R105 may move then). R100 Gozaisho (541
    lines in 25 spots), R101 the Asahi range's foot (12 in 1), R102 a man-made pit beside the Ota river (45 in
    1; three places tried), R103 below the Nariwa reservoir (7 in 2), R104 the coast at Kami-Ozawa (1), R105
    above Komagane (11 in 1). Stage 3a (the user, 2026-11-28: small sources of the two disaster surveys' data
    beyond their prefectures): `niigata` (r6's 11 zone VIII files, 1 286 km² of Niigata's land: Nagaoka and the
    hills around it, from Tokamachi to Sanjo and the Yahiko hills), R107 a gully between Mt. Kakuda and Mt. Yahiko
    (10 in 1; the second place tried); `toyama` (r6's zone VII files again in a layer and folder of its own, 419 km²
    of Toyama's land), no entry (three places, no line: rounded forested hills); offline the new boxes, cut by
    OpenStreetMap's outlines, stand before ishikawa's; an area download leaves out about 7 km² of Toyama's land with
    data (4.5 in no box, 2.8 in ishikawa's), as Yamanashi's about 3 % along its borders. The land numbers: OpenStreetMap's
    prefecture outlines cut by Natural Earth's coast (`japan_forest.py`, LAND_NUMBERS). Not built: Tottori, dropped
    by the user on 2026-11-28 once this was measured: h30's zone V cells over Tottori's land are 31.8 km² (Natural Earth's border, kilometres off
    there, had suggested 220), none wholly inside, and where pixels were read (three searches and 9 blocks on
    Tottori's border, 5 blocks on Hyogo's, 2026-11-28) the data stop at Okayama's border (no pixel deeper than about 0.6 m
    inside); between those places nothing was read. Stage 3b (2026-11-28): `tokushima`, one layer over Tokushima's
    own record (the Naka-Kaifugawa area, FY2018-2020, 10 of 10 files) and Yoshinokawa's two downloadable files
    (04GE4: Iya; 04GG1: the hills from Kamiyama to Tokushima city's south-west; FY2019-2022), 1 822.5 km² of
    Tokushima's land (43.8 %); the data cells over Kochi's land (13.9 km²) straddle the line and the pixels stop at it
    (12 blocks read along the border: at most 3.3 m beyond it). The ten own files have a pixel of 0.49999987 m and
    corners 1-2 cm off the 0.5 m grid: the user's decision "3. a", in the option's words "On their own pixels: no height
    changes, positions off by at most 2.7 cm.", built by the window reader's per-layer slack (`Windows(pixel_slack=)`,
    0.055 px for this layer only, at least the default 0.01 px and below 0.5; the default everywhere else and always
    for the OPR path; docs/resampling.md); the table stores each file's offset (`offset_px`) and refuses a file
    beyond its layer's slack. Measured: at the worst 2.70 cm per axis; as a distance 3.14 cm at 04HG2's far corner,
    where the file holds no data; over the data cells at most 2.43 cm per axis and under 2.73 cm as a distance.
    The user accepted them the same day (under 2.73 cm as a distance where the files hold data, 3.14 cm only at an
    empty corner). R106 at Iya (9 lines in 2 spots, on
    Yoshinokawa's file, which lies on the grid); R108 on the off-grid files (04GF3 and 04HF1, Naka; 93 lines in 3
    spots), which proves their read only when run cold. Yoshinokawa's 14 other
    files still answer 500 (2026-11-28): the 30 m source fills their area. Held by the user until the provider's files
    answer again (HTTP 500 since 2026-11; Oita's file 403 on 2026-11-28): Aichi (Owari-nishimikawa's files can be read,
    Higashimikawa's not) and Oita. Open: Hyogo's part of h30 (15.1 km² of cells)
    gets no source (the user); a cached block's folder names the table's state, so a re-published file is read again
    only after `tools/forest_files.py` made the table again; flat ground wholly enclosed by empty tiles would be
    taken for no data (none found in six records); the stage-2 numbers of land across a border (okayama's boxes'
    "Tottori 77 km²", ishikawa's boxes' "Toyama 7 km²") rest on Natural Earth's admin-1 (by LAND_NUMBERS 30.4 and
    10.8); 87 km² of Ishikawa's land with data lie in no offline box (82 with toyama's).
  - *Madeira's other islands* (`porto_santo`, `desertas`, `selvagens`): DROTe's 5 m ZIP, a mirror dataset per island
    group cut by the reworked `tools/mirror_tiles.py` (3.5 MB in all, final and verified, copied into the local
    mirror 2026-11-16); before `madeira` in pt-30, chosen by their boxes. R86 Porto Santo (7 184 lines in 431 spots),
    R87 Deserta Grande (784 in 130), R88 Selvagem Grande (972 in 114), skipped without the folders.
  - *Hong Kong* (`hong_kong`): CEDD's 2020 lidar DTM and DSM 0.5 m read on demand from the CSDI Portal's sheet ZIPs
    of 750 × 600 m over a static table of the index (`tools/hong_kong_sheets.py`: 3 253 terrain and 3 310 surface
    sheets; 57 sheets have a surface model and no terrain); heights above HKPD, lowered by 1.30 m on the grid (the
    decisions below). R91 Lion Rock (8 lines in 3 spots).
  - *Wallonia* (`wallonia`, built 2026-11-23): SPW's Relief de la Wallonie MNT and MNS 2021-2022 (lidar, 0.5 m,
    heights in the DNG), CC BY 4.0, credited with the records' "Source :" sentences; the ten province ZIPs fetched by
    `tools/cdd_fetch.py` on the user's server, cut on the PC by `tools/mirror_tiles.py` at their own 0.5 m only,
    nothing averaged (the user, 2026-11-26: "store native", "0.5 m only"; it replaced the decision of 2026-11-22, 1 m
    only, the mean of each 2 x 2 block by `Product.average`, which no product uses now), the 1 m working grid
    averaging 2 x 2 of the tiles' pixels as Luxembourg's; published with the row of U96, amended 2026-11-26
    (docs/mirror-hosting/spec.md); orthophoto SPW's ORTHO_LAST (CC BY 4.0); neighbours Luxembourg, North
    Rhine-Westphalia (with a border box of the Eifel) and the Netherlands. Cut on the PC on 2026-11-27 (4548 tiles
    with data a model, 65.8 and 88.8 GB, both verified; every seam shared by two provinces identical; no floor:
    every value below 0 m lies in a quarry), published the same day (9096 tiles; the remote verify 0 faults, the
    live check 0 failures); `check_source` at Freyr 12 PASS; the regression entry R99 (the Rochers de Freyr,
    `needs_path`), its lines on the rock ribs above the Meuse (a hillshade of the tiles and SPW's orthophoto):
    docs/new-sources-6/spec.md, section 2.
  - *Ontario* (`ontario`): to the user's question "Ontario - can we check if it is better data?" wave 0 measured the
    province's data against `canada`'s HRDEM mosaic: the same lidar on land to 1-3 cm, at twice the resolution and on
    the surveys' own grid (canada's EPSG:3979 reads lengths 1.8-2.6 % long), more of the small walls (Rattlesnake
    Point: 84 pixels over 80° at 1 m against 9), but fewer projects (the province lacks 4 of 18 crag points canada
    has); its ImageServer's guide calls the service "not a data distribution tool". Built from the province's package
    ZIPs (gate 0, below): single 1 km tiles by Range in NAD83(CSRS) / UTM 15-18, the newest survey first, an older
    provincial one filling its holes, then `canada`; `ontario` only where the province has a tile within 2 km. R90
    Lion's Head: 702 lines in 47 spots against 419 with `--source canada` (whose lengths read 1.7 % long there). Two
    projects' terrain (CLOCA 2018, SNC 2018-19: 1 404 members) is Deflate64 and left out. The shared ZIP-member
    reader now reads an archive's directory again once when a member's bytes are not the directory's, or on a 416
    (Saarland, Hamburg, Bremen and Bremerhaven too; their tile bytes unchanged).
  - *Tools*: `tools/cdd_fetch.py` (the bulk fetch of Portugal's CDD lidar models with an account and of Wallonia's ten
    province ZIPs; standard library only, for the user's home server), `tools/mirror_tiles.py` reworked (datasets of
    many inputs: URLs, placed files, the fetch tool's folders; a product cut once, below), `tools/tokyo_sheets.py`,
    `tools/hong_kong_sheets.py`.
- **Decided by the user**:
  - *The sea floor of IGN's overseas models* (2026-11-15: "Sea floor in IGN's 1 m overseas models (Guadeloupe,
    Martinique, French Guiana, Saint-Pierre-et-Miquelon, Réunion's filler, Mayotte): a)"): heights below -1 m are no
    data on those layers (`OVERSEAS_FLOOR`, `Layer.nodata_below`), so the sea fill puts 0 m there; not the mainland's
    layers, not LiDAR HD. A behaviour change measured: Saint-Pierre (Martinique) 9 445 false lines → 0, Fort-de-France
    harbour 4 097 → 0, Mayotte's north-west shore 315 → 0, the Bouéni mangrove 1 528 → 0; R89 Grand'Rivière pins it
    (its 6 lines are the same with and without the rule). Applied where the tiles are read onto the grid, never when
    one is written: no migration. "Réunion's bad offshore lidar pixels a)": left, a known finding
    (docs/known-bugs.md).
  - *Madeira's islets* (2026-11-15, "b)" of three floors): below -1 m is no data in the mirror datasets `desertas` and
    `selvagens` (set when the tiles are cut; their coast pixels near -490 m were averaged with -999); Porto Santo none
    (its lowest value -0.84 m).
  - *No line, no regression entry* (2026-11-15: "keep Hamburg as a coverage-only source without a regression entry
    (the unit tests and data checks still guard it)"): a source whose terrain holds no line is coverage-only, guarded
    by unit tests and data checks: Hamburg, Bremen, Bremerhaven, Mayotte.
  - *Réunion stored at 1 m* (2026-11-15: "store 1m as france"): a 1 m grid caches the service's 1 m answers, as the
    mainland's source does, not the 0.5 m tiles.
  - At gate 0 (2026-11-15: "1. a 2. c 3. a 4. a 5. a 6. a 7. a"): *Bremen as two sources*, each on its own grid,
    terrain and surface; *Ireland dropped again* (why: the spec, "Ireland"); *Ontario from the package ZIPs* (the
    province's official download route, single tiles by Range, `canada` filling gaps); *Hong Kong without a mirror
    copy* (an automatic source now; mail 33 asks CEDD about a hosted copy); Valle d'Aosta's surface model by mail 29
    (one file, as the terrain); the Selvagens included; Thuringia built when its server answers (mail 16).
  - *The Australian orders* (gate 0: "manual download limitted to 15GB per request. Write mail including question
    about bulk download permision / methods, i will send it."): no order until mails 34 and 35 are answered.
  - *Portugal and Wallonia on the user's server* (2026-11-15: "I choose my mirror"; "option b)": the whole mainland and
    the Azores, terrain and surface; on the cutting: "do it there", "Also i would like do it with wallonia"; the
    server plan: "server fetches and cut all", "hosted mirror", "i will delete them by hand"): fetched by
    `tools/cdd_fetch.py` and cut by `tools/mirror_tiles.py` on the user's home server, all their data under the
    folder of the script; this PC and the site read them only through the hosted mirror; the tools delete no fetched
    file; the code reaches the server from GitHub (main and a push first, each on the user's word). Wallonia since:
    the server only fetched (all ten ZIPs, 2026-11-20); the cut and the publish run on the PC that holds the master
    (2026-11-21), at 1 m only, the mean of 2 x 2 (2026-11-22: "lets change, and cut it to 1m resolution", "1 m
    only"), then at its own 0.5 m only (2026-11-26: "store native", "0.5 m only"); its catalogue entry and publishing row are built (spec, section 2). Portugal's catalogue entry is not.
  - On five open questions (2026-11-16: "1. a) and add it to repo anyway; 15+TB free", "2. a", "3. a", "4. a",
    "5. a"): the user copies `tools/cdd_fetch.py` to the server by hand (it is in the repository as well; the server
    folder has more than 15 TB free, so nothing is deleted for space); *Bremerhaven's surface model shifted half a
    pixel* onto its terrain's grid, copied, not interpolated (`TransformFix.shift`; (+0.5, +0.5) m by convention, a
    measurement against the city's own terrain did not decide; each tile cut to its kilometre); *Tokyo's island
    sheets floored at -1 m*, the mainland never (`Layer.floor_of`, a floor per cached file; R92 Mikurajima: 263 lines
    in 20 spots, the 47 lines across the seabed gone); Bremerhaven's *constant planes left*, a known finding; *Hong
    Kong's heights lowered by 1.30 m* on the grid (`Layer.height_offset`; R91 re-baselined: the same 8 lines, each
    anchor 1.30 m lower). What each leaves behind: docs/known-bugs.md.
- **Decided by the coordinator** (2026-11-16, after two code reviews of the cutting tool found wrong or stuck states
  in the cut-while-fetching path): `tools/mirror_tiles.py` cuts a product once, when every input is there, in a
  staging folder, and makes it final by one rename into `<dataset>/<product>/<res>m/` (`sources.TileBases` takes a
  dataset as there once that folder exists); changed inputs are a new edition. A product's fetched files stay until
  it is final and verified. Madeira 2 m, Valle d'Aosta and Slovakia are byte for byte unchanged.
- **Open** (the first two are the user's decisions, specified in the spec's "Open decisions"; the last two are
  noted, not asked):
  - A Deflate64 reader for Ontario's two projects (a library: the user's decision after a comparison).
  - A guard in `tests/regression.py --update` against a baseline on the coastline fallback: built 2026-11-24 with
    the `unverified` outcome (docs/regression-tests.md, "How to run").
  - The VPS's Geofabrik extracts: a suggestion to leave kanto, chubu and ontario out as British Columbia's
    (docs/deployment.md, section 9), waiting for the user's word.
  - LEAP 2009 (Ontario) is in CGVD28 beside CGVD2013 data: its offset is not measured.
  - Wallonia has no border fill from or to France (its longest border: 1 889 km² of strip within 5 km, Givet and the
    Meuse valley) nor Rhineland-Palatinate (184 km²): both declare six neighbours, the most of the country cube's
    partner index (`countcube.PARTNERS`), and neighbours are declared both ways, so their gaps there take 30 m data
    (the user, 2026-11-23: "Leave it, note in roadmap"). Two ways out, neither chosen: Wallonia in place of one of
    their six (pinned results near that border change, and the country cube is counted again), or a study of a
    seventh neighbour or a one-way declaration (the cube's cost measured first).
- **Waiting** (mails drafted in the user's private `local/mail-drafts.md`, sent by the user): 16 TLBG (Thuringia), 29
  Valle d'Aosta (the DSM as one file), 32 SPW Wallonia (a notice), 33 CEDD Hong Kong (a re-tiled copy), 34 NSW
  Spatial Services (a re-tiled copy, the licence, bulk download), 35 ELVIS (bulk download), 36 DGT Portugal (a
  whole-country copy), 37 AIGID (Shizuoka's file formats), 38 Landesamt GeoInformation Bremen (DOM1: licence and
  address). Italy's national lidar (PST): the user tries the portal first. Saint Vincent: a manual download, not
  made yet. Portugal: the fetch and the cut on the user's server. Wallonia: fetched there, cut and published from
  the PC (spec, section 2).

### Switzerland (swisstopo): sheet-like files from STAC
- **Data**: swissALTI3D (DTM, 0.5 m and 2 m) and swissSURFACE3D Raster (DSM, 0.5 m), whole country and Liechtenstein; 1 km tiles as COG GeoTIFF float32 (mm), LV95 EPSG:2056 with LN02 heights; pixel edges on whole metres (`grid_origin` 0); about 26 MB (0.5 m) or 1 MB (2 m) per tile. Licence: open government data, commercial use allowed, "© swisstopo" required.
- **Access**: no elevation WCS exists. swisstopo recommends its download service for offline use: the STAC API `https://data.geo.admin.ch/api/stac/v1` (collections `ch.swisstopo.swissalti3d`, `ch.swisstopo.swisssurface3d-raster`; items `swissalti3d_<year>_<E>-<N>`, bbox in WGS84, 100 items per page). Files on S3/CloudFront, about 40 MB/s, sha256 in the item (`file:checksum`). Fair use: no bulk bot traffic, exponential backoff with jitter.
- **Versions**: every tile exists per survey year (2019, 2024, 2025...), not every year for every tile; DSM tiles of neighbouring areas may be of different years.
- **Overhangs** (checked 2026-11-04): swissSURFACE3D Raster is a spike-free TIN of the classes ground, vegetation, buildings, bridges and more (power lines excluded), so vegetation hanging over an overhanging wall is carried out over its foot: at Lauterbrunnen a strip 3 px wide and 100-170 m above swissALTI3D along both valley walls (0.18 % of the pixels; the layers themselves align to 3 mm). Every line there is over trees anyway (forest on the floor). Details: *Done: what was left of the obstacles on rock*.
- **Plan**: a layer on the `SheetTiles` pattern: STAC answers cached per 0.25° tile (policy `sheet-index`), the newest year per tile, older years deleted when a newer one is downloaded; the 2 m files for working grids of 2 m and more, 0.5 m below. Orthophoto: SWISSIMAGE WMTS in EPSG:3857 (`https://wmts.geo.admin.ch/1.0.0/ch.swisstopo.swissimage/default/current/3857/{z}/{x}/{y}.jpeg`: the map's own tiling, CDN), with a lower default `--ortho-detail` to respect the fair-use terms (decided).
- **Tests**: a regression test with the DSM (e.g. the cliffs of Lauterbrunnen), the data checks of a new source (shift against Copernicus, coverage at 5 m, a tile against its file); pytest with a fake STAC (newest year, deleting older ones).
- **Done 2026-10-26** (`sources.StacTiles`, source `swisstopo`): the index logic of `SheetTiles` became a base class, `IndexedTiles`, shared by both. An item holds a COG and an XYZ zip at each resolution (`gsd`); only the COGs are used, stored as published in `switzerland/<product>/<res>m/<year>_<E>-<N>.tif` and checked against `file:checksum` (sha256 multihash `1220…`). Files: float32 metres, nodata -9999, pixel edges on whole metres, DTM values finer than mm, DSM in cm; 2 m tile 1.3 MB, 0.5 m 17–20 MB, about 0.5 s each from CloudFront. A 0.25° index tile in the Alps is about 1300 items in 14 pages (9 s), so it is cached as planned. At Lauterbrunnen the DTM has 2019 and 2025 surveys per tile, the DSM 2022. Data checks: no shift against Copernicus GLO-30 (DSM) or FABDEM (DTM) in a ±200 m search, 100% valid pixels at 2 and 5 m, a 2 m mosaic identical to its files. SWISSIMAGE WMTS has imagery up to zoom 20 (21 answers 400): `OrthoService` got `url=None` (base tiles only, cached up to its last zoom, enlarged by the map above it) and `detail` (20 groups, circles too; `--ortho-detail` overrides). Regression tests R19 (2 m) and R20 (1 m: the 0.5 m terrain files). Since the default resolution became 1 m (2026-10-26) a default search uses the 0.5 m terrain files (about 37 MB per km² with the DSM instead of 18); the 2 m files serve `--resolution 2` and coarser. `cache update` replaced a 2019 tile by its 2025 survey and deleted the older file.

### Slovakia (ÚGKK SR): own hosted tiles of DTM and DSM
- **Data**: DMR 5.0 (DTM) and DMP 1.0 (DSM), 1 m, whole country (ALS 2017–2023); DMR 6.0 / DMP 2.0, 0.5 m, 2nd cycle (16 of 73 lots in 10/2026, not the Tatras). Licence CC BY 4.0, author ÚGKK SR (checked: the licence PDF inside the ZIPs says only this). Heights in S-JTSK [JTSK03] EPSG:8353 with Bpv EPSG:8357, or ETRS89-TM34 EPSG:3046 with ellipsoidal heights (about 43 m higher).
- **Access as published**:
  - an INSPIRE WCS for the DTM only (`https://inspirews.skgeodesy.sk/geoserver/el/ows`, coverage `el__EL.GridCoverage`, EPSG:3046 ellipsoidal heights, cm, 2 km in about 5 s, 404 beyond the coverage, server-side scaling unreliable); no WCS for the DSM;
  - static ZIPs on `opendata.skgeodesy.sk`: one compressed TIFF per country or lot (DMP 1.0 155 GB, DMR 5.0 198 GB, a 2nd-cycle lot 7–14 GB): no random access, unusable on demand;
  - MAPKA export up to 400 km², delivered by e-mail: manual only.
- **Decided**: host our own copy of both DTM and DSM as tiles (heights in Bpv, one mechanism, no dependence on the WCS); the app reads them as a fixed grid of 2 km tiles (`sources.GridTiles`; 2 km rather than 1 km keeps each product at about 13k files, far below Hugging Face's 100k per repository), converted by `tools/sk_tiles.py` (download, cut straight from the ZIP, upload; the user's NAS as working space only). Hosting (decided 2026-10-25): a public Hugging Face dataset only, no copy on the user's NAS (no maintenance, no load on the home uplink, FABDEM already comes from Hugging Face); tiles in subfolders (fewer than 10k files per folder, 100k per repository), licence `cc-by-4.0` with ÚGKK SR as author in the dataset card.
- **Trial (LOT04 DMP 2.0, 0.5 m)**: the ZIP (9.1 GB) downloaded in 12.4 min (12 MB/s); 7-Zip extracted the TIFF (Deflate64, which Python's zipfile cannot read) in 17 s; the TIFF inside is tiled (128 px, LZW). Cut into 1 km COG tiles in the source grid: 918 tiles with data, 4.94 GB, 4 min. Encodings compared on 30 tiles: LERC_ZSTD with a maximum error of 5 mm gave 5.5 MB per tile in 0.2 s (float32 DEFLATE: 9.4 MB, lossless; int32 cm DEFLATE: 5.8 MB but 15 s). Estimate for the whole country: about 65–70 GB per model at 1 m, about 265 GB per model at 0.5 m. Script: a `tools/` converter still to be written (download, 7-Zip, cut, index JSON with checksums, upload).
- **Orthophoto**: WMS `https://zbgisws.skgeodesy.sk/zbgis_ortofoto_wms/service.svc/get?`, layer `1`, EPSG:4326, CC BY 4.0.
- **Tests**: a regression test on the Slovak side of the Tatras with the DSM; the data checks of a new source (shift against Copernicus and against the WCS DTM, coverage); pytest for the tile layer against a fake server.
- **Changed 2026-10-26: a local copy first, Hugging Face later.** The tiles are kept on the user's disk until the upload (`C:\Users\Krzysiek\findaline-mirror\slovakia`, laid out as the dataset, with its card); the ZIPs are downloaded to C: (`C:\Users\Krzysiek\findaline-work\sk-zips`), cut there and then kept on the NAS (`Z:\Udostępnione tymczasowo\krzysiek\Find-a-Line\sk-zips`). Whether the upload goes to a dataset repository or a Storage Bucket (as FABDEM's mirror) is decided at upload time; the layout and `index.json` suit both. 1 m (1st cycle) only; the 0.5 m lots of the 2nd cycle later. Checked: both national ZIPs are plain Deflate (DMR 5.0: 198 GB with a 157 GB TIFF and a 47 GB `.ovr`; DMP 1.0: 155 GB, TIFF 122 GB), so GDAL `/vsizip/` reads them without 7-Zip. Measured 2026-10-27: too slowly. The TIFF inside is LZW in 128 px blocks; through `/vsizip/` a 128 px block row of the country took 15–20 s and a 2 km band 9 min (one core, about 7 MB/s; 15 h for DMP 1.0), and opening it 4 min. Python's `zipfile` inflates the same member at 400 MB/s, so `sk_tiles.py extract` unpacks the TIFF beside the ZIP (DMP 1.0: 13 min) and `cut` reads the plain file, writing a band's tiles in parallel: 30 s per band. Downloads: about 8–10 MB/s per ZIP from opendata.skgeodesy.sk (DMP 1.0 in 5.3 h, DMR 5.0 in about 6 h); two at once are not faster in total.
- **Done (code) 2026-10-26**: source `slovakia` (`sources.GridTiles` with `mirror=`, EPSG:8353, ZBGIS orthophoto WMS, which has imagery at zoom 20 and more); `FINDALINE_MIRROR` names the folder above `slovakia/`, and a search copies the tiles it needs into `cache/slovakia/dmr5/5.0/...` and `dmp1/1.0/...` (static releases), checking each against the sha256 of the mirror's `index.json`; a tile not in the index yet is an error, never "missing". Without a copy set up, `--source auto` uses `europe` and says why. Moving to Hugging Face: cut, upload, add the base to `sources.SLOVAK_TILES`.
- **Done (data) 2026-10-27**: both products cut into the local mirror, 12 826 tiles with data each on the same 2 km grid (DMP 1.0 73 GB, 5.7 MB per tile; DMR 5.0 61 GB, 4.8 MB), 34 min per product from the extracted TIFF; both ZIPs kept on the NAS (copies checked by size and 33 samples), the extracted TIFFs deleted. The TIFFs name their CRS only (`LOCAL_CS`, DMP "S-JTSK [JTSK03] / Krovak East North", DMR "S_JTSK_JTSK03_Krovak_East_North"; DMR's pixel 0.999999999998 m), so the tiles get EPSG:8353 and exact 1 m pixels. Data checks passed (regression doc: no shift against Copernicus/FABDEM, heights above sea level, 100% valid at 1 and 5 m, tiles within 5 mm of the source). R21 (Súľovské skaly, skipped without `FINDALINE_MIRROR`), the ZBGIS orthophoto in the map and a job in the web app checked. Still open: the Tatras test (the DSM over the dwarf pine) and the upload.
- **Changed 2026-11-15: our own data server instead of Hugging Face** (the user's decisions; specified, then built on 2026-11-16 in the task `mirror-hosting-build`, live from the rollout's steps 4-5: [mirror-hosting/spec.md](mirror-hosting/spec.md), and *The project's data server* below). The tiles of the sources kept as own copies (Slovakia, Madeira, Valle d'Aosta, later ones) are to be served over HTTPS from the user's home server, to every installation and to the public site's worker, which then keeps no local copy. This reverses "a public Hugging Face dataset only, no copy on the user's NAS (no maintenance, no load on the home uplink)" of 2026-10-25: both costs are real now and bounded by the server's limits. Hugging Face stays possible as a second base (the specification's own choice, not a decision of the user). Until the build, everything above holds as written (a local folder, `FINDALINE_MIRROR`).

### Greece: no national source that can be downloaded
- The Hellenic Cadastre has a 5 m DEM (2007–09), a 2 m DEM (2014–16) and a 0.8 m DSM of 58 towns, given only to public bodies on request (national security rules). No WCS, download portal or index. A new LiDAR survey (1 m DTM/DSM, about 47% of the country, planned 2024–2025) had no distribution announced.
- **Decided**: keep FABDEM/Copernicus 30 m; add the Cadastre orthophoto WMS as the map background despite its watermark (`http://gis.ktimanet.gr/wms/wmsopen/wmsserver.aspx`, layer `BASEMAP`, EPSG:4326; EPSG:900913 returns blank images). The ArcGIS tiles behind maps.ktimatologio.gr (no watermark) are not a published service: not used.
- **To do outside the code**: watch whether the new LiDAR is published (expect sheet files on the EGSA87 grid: the Polish pattern); write to the Cadastre's Geospatial Information Department for the 2 m DEM of chosen places (non-commercial use).

### United States (USGS 3DEP): terrain done 2026-10-30, surface model later
**Done 2026-10-30** (sources `usa`, `alaska`, `alaska_ifsar`, `usgs10m`; the research of 2026-10-26 follows below)
- **Decided** (the user, 2026-10-30): terrain only, the DSM later; the gaps from the USGS 1/3″ DEM (10 m, public domain), not FABDEM, so a US run stays public domain; S1M later (below); Alaska's IfSAR now.
- **Decided** (the user, 2026-11-22): S1M is not used. It is built from the same surveys as the per-project 1 m DEM (QL2 or better); beyond them it is backfill from the 1/9″ or 1/3″ DEM at 1 m pixels; and where both exist it is the worse input (Albers, so resampled onto the UTM grid; heights blended at the seams; behind the newest surveys). The evidence, and when to look again: [usa-data.md](usa-data.md#why-the-seamless-1-m-dem-s1m-is-not-used).
- **Program status** (https://www.usgs.gov/3d-elevation-program and its maps: [FY26 status as of 2026-10-01](https://www.usgs.gov/media/images/fy26-status-3dep-quality-data), [FY27 partnerships as of 2026-10-19](https://www.usgs.gov/media/images/usgs-3d-elevation-program-fiscal-year-2027-partnerships), [collection year](https://www.usgs.gov/media/images/3dep-quality-data-collection-year-0)): QL2+ lidar "available or in progress" over CONUS, Hawaii, PR/VI, Guam and American Samoa ("some areas are restricted"); FY27 still marks the baseline in progress in western Oregon/Washington, patches of Montana and Colorado and part of North Carolina. Alaska: IfSAR statewide (5 m, 2012–2019, the [Alaska Mapping Initiative](https://www.usgs.gov/ngp-user-engagement-office/alaska-mapping-initiative)) with lidar patches.
- **Coverage of the 1 m DEM** (a 1.5° lattice, 673 points; a point counted where the 1/3″ DEM exists): about 94% of CONUS land. The points without it are mostly sea, the Great Lakes, Mexico or Canada; about 20 are US land: tribal lands (restricted) and the areas in progress above (OR, WA, MT, ND). Hawaii 4 of 4 points, Puerto Rico and the Virgin Islands yes (PR_PuertoRicoUSVI_D24, 2018); Guam, American Samoa and Alaska none: the TNM API lists no 1 m DEM anywhere in Alaska (its lidar is published as OPR products only), so `--source auto` took `alaska_ifsar` there until wave B-3 (2026-12-01): since then `alaska` is `usa`'s stack, where a lidar file's box reaches into the search's own circle or area (1 m, IfSAR and 1/3″ for the gaps), `alaska_ifsar` elsewhere, and a 1 m DEM wins there the day USGS publishes one ([usa-data.md](usa-data.md#alaska-on-the-stack-wave-b-3-2026-12-01)). Newest survey per point: mostly 2016–2021.
- **Access**: no whole file is downloaded. All 3DEP files are tiled (new ones COG with 512 px blocks, older ones 256 px blocks with the IFD later), so GDAL's `/vsicurl/` reads a window by HTTP range requests: about 2 s for 1 km of the 1 m DEM. `sources.TnmBlocks` (an `IndexedTiles`: the TNM Access API per 0.25° tile, cached in `usa/sheet-index/<dataset>/`, asked again after 180 days; since wave A of the USA (2026-11-23) the 1 m DEM's, and since wave B-1 OPR's, by `cache update` after 28 days (on the public site by `findaline-usa-renewal.timer` of `deploy/vps.sh`, which runs `cache update usa` every week, so what is older than 28 days is renewed: 35 days after the timer's own renewal, 28 to 35 after a search's or a hand run's: docs/deployment.md, section 13), and every answer under an area (OPR's only where cached, since wave B-2) at each start of an area download row and before a country cube's first tile, `sources/renewal.py`; a search never renews) caches blocks on a fixed grid in each file's CRS, `usa/3dep-1m/<epsg>/<i/10>_<j/10>/<year>_<i>_<j>_<key>.tif`; `sources.DegreeBlocks` reads the 1/3″ DEM in blocks of 0.1° from the fixed URL of each 1° file (`usa/3dep-13/live`, checked after 2 years).
- **Projects composed per block**: a newer project often covers only part of a 10 km tile (Yosemite x26y418: SouthernSierra_2020 a 10 MB sliver, YosemiteNP_2019 291 MB, the whole tile; Boulder 3 projects, Moab 2–3), so keeping the newest file per tile, as for the Polish and Swiss data, would lose data. Each block takes the newest file (survey year from the project name, else its `B22`/`D23` suffix, else the publication year) and fills its holes from the older ones, read only while holes remain; the key in the name stands for the set of files, so a new project over a block makes it read again (`cache update` or a search after the index was renewed) and the older file deleted. A run records the files read (`source_files`) and their years.
- **Working grid**: NAD83 / UTM of the centre (`grid.nad83_utm_crs`, `Source.local_crs`), the CRS of the 1 m files, whose pixel edges are on whole metres: the blocks are copied onto the grid as they are. A tile crossing two zones is delivered in both; the blocks of the working zone come first. Old file names give no zone (`USGS_one_meter_x47y443_...`): the zone is the one in which the tile's extent lands on its box.
- **Alaska's IfSAR** (`Alaska IFSAR 5 meter DEM`): cells of varying extent in Alaska Albers on whole 5 m pixels, in a CRS that names only the GRS80 ellipsoid (`sources._same_crs` takes it as EPSG:3338); blocks of 5 km. Resampled onto the UTM grid.
- **Gaps in turn**: `Source.more_fallbacks` and `sources.fill_gaps_chain`: Alaska fills from its IfSAR, then from the 1/3″ DEM; every other source has one fallback as before.
- **Data checks** (radius 1500 m, 10 m grid): 1 m DEM against FABDEM at Moab median |d| 0.85 m with no shift (Copernicus 0.93 m), at Yosemite 5.6 m with the best shift (0, +10 m) within FABDEM's 30 m (against Copernicus 9.7 m, d −8 m: the trees of the DSM); IfSAR at Juneau 3.7 m against FABDEM, best shift (0, −10 m); 1/3″ no shift. 100% valid pixels at 1 and 5 m everywhere checked. Cached blocks of all three layers are identical to the windows of their files. 1 m minus 1/3″ at Yosemite: median −1.5 m, p5–p95 −8.0 to +2.5 m (fill_gaps matches the offset per gap).
- **Measured**: El Capitan (R22) on an empty cache 18 s with 9 blocks of 1 km, 15 MB (the two files hold 560 MB); Moab Rim (R23) composed from 2020 and 2018; Mount Juneau (R24, removed 2026-12-01) 2 IfSAR blocks of 5 km, 4 MB. `cache update usa` with the index aged: the index and the 1/3″ blocks checked, nothing changed. A job of the web app at Yosemite: estimate and run through the queue.
- **Orthophoto**: USGS Imagery (NAIP) tiles up to zoom 16 (`base_max_zoom`); the USDA NAIP WMS did not answer (2026-10-30).
- **Measured 2026-11-07/08** ([usa-data.md](usa-data.md)): coverage of the 1 m DEM, OPR DEMs and point clouds (95 % of CONUS land each, the same projects; western Oregon has lidar but no 1 m DEM), OPR formats (0.5–3 m, feet and State Plane in places), the DSM options with a trial DSM from the EPT copy at the Oregon coast (works with a cap on height above the terrain; the Planetary Computer DSM stands 3.8 m low under trees), Alaska's IfSAR DSM (ZIPs only). The fixes for the five places a user reported are tasks in [tasks-usa.md](tasks-usa.md): the fallback made visible, a sag rig for long lines, a hint to the end zone, OPR as a terrain layer, a DSM from the point clouds.
- **Decided** (the user, 2026-11-22, after the measurements of [usa-data.md](usa-data.md#where-the-1-m-dem-is-missing-and-what-could-fill-it)): three steps to fill the 1 m DEM's holes, in this order. (1) The app reads the listing of USGS's bucket too: 1410 of its 127 289 1 m files are not in the TNM index (in Utah they cover nearly all the "holes"); with it the renewal of the index: a started download row and `country run` ask again on every start, the public site every month, a search never. (2) The OPR DEMs as a second, lower-ranked member of `usa`'s and `alaska`'s own terrain, only where the 1 m DEM leaves holes, files of 1 m or finer only, the height unit measured per file, nothing marked at the seam. (3) The 1/9″ DEM (3 m, frozen) as a third member, once the rule for terrain coarser than 1 m is measured (reversed on 2026-12-02: not used, the next point). Step (1) is built (wave A, 2026-11-23: the list of the unlisted files in `sources/layers/tnmbucket.py`, the renewal in `sources/renewal.py`; on the public site a weekly timer runs `cache update usa`, which asks again what is older than 28 days). Step (2) is built in three waves. First (wave B-1, 2026-11-27) the OPR reader and the source `usa_opr` for single searches (`sources/layers/oprsurveys.py`, `tnm.OprBlocks`: a survey's height unit measured once per survey and guarded per file, each file brought onto the 1 m blocks by its own pixel size; [usa-data.md](usa-data.md), [resampling.md](resampling.md)). `usa` reads OPR in the 1 m DEM's holes since wave B-2 (2026-11-28: `usa.nmt` a stack of the two, `sources/layers/stack.py`; the partly empty blocks too, the user's choice; the delete of cached OPR blocks the 1 m DEM later covers at a pass's or `cache update`'s end, W2; usa-data.md, "OPR in `usa`'s terrain: the stack"); `alaska` does since wave B-3 (2026-12-01: the same stack; `--source auto` takes it only where a lidar file's box reaches into the search's own circle or area (the shape itself: the user, 2026-12-02), else `alaska_ifsar`; it stops with the user's sentence when USGS's index cannot say whether lidar is near; on a day a survey near the place cannot be measured it keeps `alaska` where lidar blocks lie in the cache in the search's circle or area and reads them, else takes `alaska_ifsar` with the user's warning, stored with the run; usa-data.md, "Alaska on the stack"). Step (3) is not built: wave C was closed without a build (the next point).
- **Decided** (the user, 2026-12-02): the 1/9 arc-second DEM is not used ("Not used (Recommended)": "Wave C is closed without a build"; it reverses step (3) above, "Yes, as the last wave" of 2026-11-22). The measuring gate of that day: about 51 500 km² of CONUS land has it and no lidar the app reads (mostly North Carolina and Oregon), of which about 3200 km² is at 30° or more and about 130 km² at 45° or more on the 10 m DEM (*est.*), nearly all in Oregon and Washington; at six places the 1 m search found no line, and real 3 m files made spots at one steep place only, none of them in the 1 m search. The evidence, and when to look again (proposed, not yet confirmed by the user): [usa-data.md](usa-data.md#why-the-19-arc-second-dem-3-m-is-not-used).
- **Open**: the surface model (below: Planetary Computer or our own from the point clouds; see usa-data.md); Guam and American Samoa (1/3″ only, `--source usgs10m` by hand); the Aleutians west of 180° (outside the Alaska box: `usa` and 1/3″); the overviews of the files for coarse grids (a 5 m search reads the 1 m blocks).

**Summary**
- **Terrain (DTM): yes, at 1 m.** USGS (3D Elevation Program, 3DEP) publishes free 1 m ground elevation for nearly all of the USA, in the public domain. Each 10 km tile is a file, and a newer survey of the same place is another file. It could be added like the Polish or Swiss data.
- **Surface (DSM: trees, buildings): no national 1 m model.** The choice is a ready 2 m model from Microsoft's Planetary Computer, or a model computed from the USGS point clouds. The Planetary Computer model covers older surveys only and is missing in places such as Yosemite. Computing our own is exact, but means large downloads and new code.
- **States** mostly deliver their laser scans to USGS, so the national terrain already holds them. A few states (Utah, Kentucky) also publish a DSM, each in its own format.
- **Orthophoto**: USGS imagery tiles (NAIP, public domain) are cached up to zoom 16.

Checked at Yosemite (El Capitan), Moab and Boulder (Flatirons) with the TNM API, HTTP range reads and a few image requests. No data was compared with Copernicus yet.

**Terrain (DTM), national: USGS 3DEP.** All 3DEP products are public domain; credit "USGS 3DEP" anyway.
- *1 m DEM per project* (TNM dataset `Digital Elevation Model (DEM) 1 meter`):
  - Tiles are 10×10 km in UTM / NAD83 with NAVD88 heights, float32.
  - Files are `https://prd-tnm.s3.amazonaws.com/StagedProducts/Elevation/1m/Projects/<project>/TIFF/USGS_1M_<zone>_x<E>y<N>_<project>.tif`, 10–285 MB each.
  - One tile can exist in several projects, that is, surveys: Moab 3, Boulder 2 (2020 and 2023). These are versions, as with the Polish sheets.
  - Newer files are COGs: GDAL ghost header, 512 px blocks, LZW with the floating-point predictor, overviews. Older ones have their IFD at the end of the file (Yosemite 2019), so range reads need one more request.
  - The index is the TNM Access API: `https://tnmaccess.nationalmap.gov/api/v1/products?datasets=<name>&bbox=W,S,E,N`. It answers JSON with title, publication date, size, download URL and box.
- *OPR DEM* (`Original Product Resolution (OPR) Digital Elevation Model (DEM)`, `.../Elevation/OPR/Projects/...`):
  - Each project's own resolution and tiling: at Yosemite, 1.5 km tiles of about 12 MB.
  - Smaller files, but the CRS and units differ between projects.
- *Seamless 1 m DEM (S1M)*, TNM dataset `Seamless 1-m DEM (S1M)`, new in 2025:
  - 10 km COG tiles in EPSG:6350 with NAVD88 (GEOID18) heights, built from the best 1 m DEMs of each place.
  - Voids wider than 10 m are filled from the 1/3″ or 1/9″ DEMs. One file per tile, so no surveys to choose between
    as for the 1 m projects; but a tile is not fixed (checked 2026-11-14 with the TNM API and the bucket's listing):
    its files are named `S1M_<tile>_<yyyymmdd>` (`.tif`, `.xml`, `.gpkg`, `.jpg`), each tile's folder holds one set
    only, and the date changes. The ten tiles of the southern Sierra (-118.6..-118.4, 36.4..36.6) carry 20261030,
    20261104 and 20261109, uploaded 2026-11-02 to 2026-11-13, although S1M covered the southern Sierra on 2026-10-30:
    files there were made again under new names and the older ones removed (likely; their names of 2026-10-30 were not
    recorded, so not proven tile by tile). A layer of it would need an index renewed as `usa`'s (`TnmBlocks`: `sources/renewal.py`, 28 days)
    and a tile's newer name read again in `cache update`, as for geoportal's newer sheets.
  - "Limited availability": the API returned nothing at any of the three places.
  - Not used (the user, 2026-11-22): [usa-data.md](usa-data.md#why-the-seamless-1-m-dem-s1m-is-not-used), which also keeps the counts of its tiles by date.
- *ImageServer* `https://elevation.nationalmap.gov/arcgis/rest/services/3DEPElevation/ImageServer`:
  - Best available data, 1 m where it exists, in any CRS, float32 TIFF or LERC, up to 8000×8000 px per request.
  - `exportImage` of 2×2 km at 1 m in EPSG:26911 took 11.5 s (17 MB).
  - No version information. Its mosaicking and resampling are not checked. USGS also announced WCS and WMS interfaces for it.
- *1/3″ (about 10 m) seamless DEM*: all of CONUS, Hawaii and the territories; the natural gap filler instead of FABDEM.
- *Possible way in*: an `IndexedTiles` layer over the TNM API, with the newest project per tile, so that `cache update` finds newer projects. Window reads of the COGs (range requests) would spare downloading a 250 MB tile for a small circle. The alternative is `WcsTiles`-like requests to the ImageServer. Decide after the data checks.

**Surface (DSM): nothing ready nationally at 1 m.**
- *CHMv2 as the surface for sources without one* (Meta/WRI canopy heights, CC BY 4.0, measured against 23 lidar surface models on 2026-11-04, *Done: what was left of the obstacles on rock*): on gentle ground 85 % agreement on "tree >= 3 m", heights within 3.9 m (median) / 10.4 m (p90), CHMv2 alone seeing trees 2.7 times as often as the lidar alone; on steep ground it projects the forest beside a wall onto it (trees on 64-96 % of the bare pixels of forested crags). Usable as a flag "over trees" with crowns spread 1-2 px onto rock, not for the clearance margin; a task of its own (a new kind of layer on z10 quadkey COGs in EPSG:3857, credit, probe).
- *Planetary Computer* `3dep-lidar-dsm` (STAC `https://planetarycomputer.microsoft.com/api/stac/v1`):
  - 2 m COGs made with PDAL from the 3DEP point clouds, noise removed.
  - The STAC search needs no account. The files (Azure blobs) need a free SAS token from the Planetary Computer API.
  - Projects of 2012–2022 only. Found at Moab (UT Southern QL1 2018) and Boulder (2013, older than the 2020/2023 terrain). Not found at Yosemite (2019), Smith Rock or New River Gorge.
  - The items give no CRS or vertical datum.
  - Related collections: `3dep-lidar-dtm` (SMRF ground) and `3dep-lidar-hag` (height above ground).
- *Point clouds* (TNM dataset `Lidar Point Cloud (LPC)`):
  - 1 km LAZ tiles of 200–500 MB at Yosemite and Boulder, wherever the 1 m DTM is.
  - A DSM would be computed by us: the highest first return per 1 m pixel, noise classes excluded, cached as small tiles with the LAZ deleted.
  - Costs: a new dependency (laspy + lazrs) and 1–2 GB of downloads for a 1 km circle.
  - The EPT copy on AWS (`s3://usgs-lidar-public`, Web Mercator, readable by octree node) lags behind: Yosemite 2019 and the Colorado 2023 project are missing.
- *OpenTopography*: 3DEP point clouds and the 1 m DEM by API. The 1 m DEM is for academic users only. Free keys allow 50 calls per day (200 for academics), and a 1 m request is limited to about 250 km².
- *Copernicus GLO-30 as the surface over a 1 m DTM*: its 30 m pixels on cliff rims would make obstacles everywhere. Not usable.

**State sources**
- Most state lidar is flown with 3DEP (state partners) and ends up in the national DTM. States add mainly DSMs and sometimes a finer resolution, each through its own portal and format.
- Examples:
  - Utah UGRC: statewide acquisitions 2016–2020 with DTM and first-return DSM at 0.5–1 m; Wasatch Front 2013–14 at 0.5 m in 2 km `.img` tiles.
  - Washington DNR lidar portal (`lidarportal.dnr.wa.gov`): projects with DTM and DSM, interactive download.
  - Kentucky KyFromAbove: AWS open data with a STAC API, 2 ft DEM, COPC point clouds, public domain with attribution.
  - Tennessee (`lidar.tn.gov`): `.img` DEMs and `.zlas` point clouds.
  - NOAA Digital Coast: coastal lidar and DEMs.
- A state source would make sense only for a statewide DSM in a ready format (Utah, Kentucky).

**Orthophoto**
- USGS `https://basemap.nationalmap.gov/arcgis/rest/services/USGSImageryOnly/MapServer/tile/{z}/{y}/{x}`: EPSG:3857, USDA NAIP, public domain. The cached tiles answer up to zoom 16; zoom 18 answered 404.
- For more detail: NAIP 0.6 m from the USDA ImageServer (exportImage), not checked.

**To check before deciding**
- Georeferencing and heights against Copernicus (NAVD88 against EGM2008), see docs/regression-tests.md, "Data checks for a new source".
- ImageServer pixels against a 1 m file.
- Choosing between the projects of one tile.
- Range reads of the files that are not COGs.
- S1M again only if USGS retires the per-project 1 m DEM, or if S1M tiles built from lidar appear where the 1 m DEM has none (2026-11-22: neither; usa-data.md, "Why the Seamless 1 m DEM (S1M) is not used").
- The 1/9″ DEM again (proposed on 2026-12-02 with the decision not to use it, not yet confirmed by the user) if the app gains, for another reason, a search on a coarser grid of its own; if a measurement shows real lines on ground of the kind measured (the 1/9″ DEM and no lidar the app reads); or if USGS stops publishing lidar for that land (usa-data.md, "Why the 1/9 arc-second DEM (3 m) is not used").
- How a search should run on terrain coarser than 1 m (OPR surveys of 2 to 3 m; the 1/9″ DEM at 3 m, not used since 2026-12-02): at the Oregon cove the 3 m data gave 161 spots on its own grid and 25 resampled to a 1 m grid. Measured on 2026-11-23 on each data's own grid (*A slope threshold for the resolution* under Priorities): 97 % of the 1 m spots found at 2 m and 96 % at 3 m, against 74 % and 66 % when the same data is resampled to a 1 m grid. Surveys whose pixels do not nest in the 1 m grid (the OPR surveys' real sizes, 0.5 to 3 m and sizes in feet) and a search with 1 m data beside coarser data were measured on 2026-11-24 (resampling.md, "Surveys of 0.5 to 3 m in a 1 m search"); decided: OPR files of 1 m or finer only (2026-11-24), those of 0.75 to 1.0 m off the grid by cubic (2026-11-26).
- The land gained by the 1 m files the TNM index does not list, outside Utah; a seam between the 1 m DEM and an OPR survey of 0.75 to 1.0 m brought onto the grid by cubic (a real seam of two surveys on one lattice was measured on 2026-11-28 to 30: resampling.md, "A real seam between two surveys"; usa-data.md, "Open questions").
- OPR surveys the reader does not reach (usa-data.md, "Open questions"): surveys in USGS's bucket that the TNM index does not list, the mosaics cut at 4 GB, and the Northern Marianas' survey outside the handled UTM zones.
- How often lines in US places pass over trees or buildings, that is, how much a missing DSM would change the results.

## The project's data server (specified 2026-11-15, built 2026-11-16)
The data server of the sources kept as own copies: the stack on the home server (`deploy/mirror/`), the publish tool
(`tools/mirror_publish.py`), the client (`sources/readers/tilebases.py`), the VPS's checks C7 and C8
([mirror-hosting/spec.md](mirror-hosting/spec.md); the operator's steps: docs/deployment.md, section 17). The
rollout (the specification's section 11, each step on the user's word): 1 the stack on the home server, SWAG and its
certificate, `mirror_check.sh --live`; 2 the first publications (Madeira, its islets Porto Santo, the Desertas
and the Selvagens, Valle d'Aosta, Slovakia); 3 the measurement M2 on the real path; 4 the squash into `main` and the
VPS updated; 5 the VPS's `FINDALINE_MIRROR_DIR` taken out of `.env`.

Follow-ups, not part of the build:
- **The VPS's own copy removed** (rollout step 6): `/srv/findaline-mirror` after a number of good days the user names.
- **Batch 6's other datasets** (rollout step 7, planned in its own task; its Madeira islets are published with
  the build, step 2): published with the same tool when cut, each with
  its `PUBLISHABLE` row and the user's approval: datasets at a native 0.5 m ("0.5m" folders, already served), several
  products under one dataset with one card, folder names with a hyphen. A dataset that cannot be published and is
  kept as an own copy reaches the site only through a local copy on the VPS, an exception to U4 the user decides then.
- **Spain at 2 m and 0.5 m** (CNIG's MDT02, MDS02, MDT50cm, MDS50cm; from 2026-12-04, its commits under the tag
  `history/spain-mirror`): the fetch and how it follows CNIG's lists, the user's decisions (the fetch in
  `tools/cdd_fetch.py`, Java's User-Agent, no HEAD requests, no mail, all four products, native 0.5 m, a changed zone
  a new edition: M1) and what the trial found: [mirror-hosting/updates.md](mirror-hosting/updates.md). The trial
  ended on 2026-12-17 and a retry of the damaged files on 2026-12-18 brought 335 whole: 55 968 listed files held and
  decoded, 518 of the user's copies kept where CNIG's came damaged, 766 sheets CNIG serves damaged (asked again by
  `spain-fetch --retry-served`, on the user's word). Open: the cut
  stage in its own plan (rows marked gone, five CRSs, V2's walls and the version each sheet is cut from, a
  sample cut for the sizes, the `PUBLISHABLE` row and the catalogue on the user's approval).
- **Valle d'Aosta's DTM 2022** (a candidate, the user's note of 2026-11-23): the region's download page offers a "DTM
  2022" of the Dora Baltea valley (`DTM2022_DORA`, read 2026-11-23) beside the 2005/2008 model on the mirror; its
  extent, pixel and licence not looked at (found by the mirror's watch, docs/mirror-hosting/watch.md).

Parked (the specification's section 13: what the design keeps possible, nothing decided):
- **Country cubes** (about 5 GB a country): a manifest with a sha256 per array, a streamed and resumable download, a
  swap into a new build folder, and a decision on publishing them at all; `/v1/cubes/` is reserved.
- **The cache of a country precompute** (Poland about 1.75 TB): a permission per source to redistribute and a machine
  with that disk; `/v1/cache/` is reserved, and the host name of its own lets the server move.
- **A second base** (Hugging Face or another mirror): `TileBases` keeps a list of bases.
- **Tokens**, if anonymous access is abused: a header checked by the server under the same addresses (CC BY's
  "technological measures": the user's decision then).
- **Slovakia's second survey cycle** at 0.5 m: a later dataset, a new edition.

## Cache layout and updates
The top level of `cache/` stays one folder per country or per global dataset, so a user can free space by deleting a folder. Everything about that country or dataset, its metadata included, is inside it.

**Decisions**
| Topic | Decision |
| --- | --- |
| Location | `cache/`, `runs/` and `work/` stay in the repository folder; `--data-dir` / `FINDALINE_DATA` moves all three together (maps reach cached orthophoto tiles by a relative path from `runs/`). |
| Path | `<country or global dataset>/<dataset>/<edition>/<tiling>/<tile>`. |
| Edition | Versioned releases use their version (`2018`, `2021`, `v1-2`): content never changes, a new release goes into a new folder. Services that always serve the current state (IGN, WMS orthophotos) use `live`: an update overwrites the tile, its dates are kept in the index. |
| Tiling | CRS, resolution, tile size and format (e.g. `epsg2180-1m-2000px-tif`); a format change matters because IGN GeoTIFFs are whole metres and ASCII grids keep centimetres. Corrections applied when tiles are placed on the grid (`MALTA_2012_SHIFT`) are not part of it. |
| Metadata | `index.sqlite` in every top-level folder, one row per file keyed by its path (which names dataset, edition and tiling): status (`ok`, `missing`), fetched/checked/last-used times, ETag, Last-Modified, sha256, date of the source data, processing version. Replaces the `.missing` files. URLs are stored without secrets (no OpenTopography key). A row without a file means missing; a file without a row is adopted. |
| Updates | Never during a search. `--update stale|all` or `findaline cache update [folder] [--point/--bbox]`; `findaline cache status` lists folders with size, last use and stale tiles. Missing tiles are re-checked by `update` like any other (after 90 days). Checks never stop a search: offline or on errors the cached data is used with a warning. |
| OSM | Themes (coastline, cliffs, crags...) in `osm/themes/<theme>/<tile>.geojson` on a fixed 0.25° grid, filled from Overpass by default. `findaline osm download <country>` adds a Geofabrik extract in `<country>/osm-extract/`; when present, themes are built from it and `findaline osm update` applies the daily diffs. Fallbacks as today: world water polygons, then Overpass, then the Copernicus mask. |
| Tile encoding | Decided and built 2026-11-06: every float elevation tile is cached as LERC_ZSTD with an error bound of 5 mm (`sources.layer.MAX_Z_ERROR`), the providers' float files too (their sha256 is checked on the downloaded bytes first); integer files and the Slovak mirror's tiles (LERC already; its averaged 2 m and 5 m tiles lossless) stay as they are. About 40 % less disk; a study of 9 regression places lost or added no spot, the full set 4 lost and 4 added spots of one or two lines at 0-1 cm of clearance, and every `lines.csv` checksum changed (re-baselined; counted on 2026-11-05: 55 of the 64 entries moved). Migration automatic: a search re-encodes the old tiles it reads before reading them, `cache migrate` the rest; paths, `cache/LAYOUT` and the index's schema unchanged, so older code reads a migrated cache. |
| Runs | Each run records the data it used (`data` in `run.json`: folder, number of files, oldest and newest fetch time, survey years of sheets) and, since the data record (2026-11-24), each file's sha256 from the index and the other inputs (`identity`); `cache status` lists runs computed on data that has changed since, one line per run (`update.changed_runs`, the user's C5 "Exact now"): exact for a run with the record (a file changed when it or its row is gone or the index's checksum differs; another checksum with a fetch time no later than its entry's `fetched.newest`, taken when the run read the file, counts as re-encoded, `cache migrate`, and as changed without such a time; a checksum missing on either side "not known"; a run.json that cannot be read is named as not checked, and only a run whose folder is gone since the runs were listed, a run being removed, is left out; the world coastline file's edition, the coastline's and the area's OSM tiles, Nominatim's answers, local files by size and modification time "may have changed", a resumed search whose sessions read different data), a run made before by fetch times and marked approximate; read-only, one connection per index. |

**Layout**
```
cache/
  LAYOUT                                   # layout version; a mismatch tells the user to delete the cache
  poland/        index.sqlite, nmt/<year>_<sheet file>.tif, nmpt/<year>_<sheet file>.tif (sheets never change: no edition level), ortho/live/wm256/{z}/{x}/{y}.jpg, osm-extract/
  malta/         index.sqlite, dtm/2018/epsg32633-1m-2000px-tif/<i>_<j>.tif, dtm/2012/epsg25833-..., dsm/..., ortho/2018/wm256/...
  spain/         index.sqlite, mdt05/live/epsg25830-.../, mdt05/live/epsg4083-.../, mds05/live/..., ortho/live/...
  copernicus30/  index.sqlite, 2021/dem/, 2021/wbm/       # the AWS bucket serves the 2021 release (since 2022-05-09)
  fabdem/        index.sqlite, v1-2/
  nasadem/       index.sqlite, v1/
  osm/           index.sqlite, water-polygons/<date>/, themes/<theme>/<tile>.geojson, nominatim.sqlite
runs/
work/<id>/                                 # per search, deleted unless it crashed
```

**How each dataset is checked**
| Policy | Datasets | Check |
| --- | --- | --- |
| `static` | Malta 2012/2018, FABDEM, Copernicus, NASADEM (OpenTopography allows 50 calls/day) | never; a new release is a code change |
| `conditional` | world water polygons, S3/HTTP files | `If-None-Match` / `If-Modified-Since` |
| `sheet-index` | geoportal.gov.pl NMT/NMPT | the sheet index WFS (below): a newer sheet of the same godło exists |
| `ttl` | WMS without dates, Overpass tiles, `missing` | age of the last check |

When a server gives no dates, the tile is downloaded again and only its check time changes if the sha256 is the same.

**geoportal.gov.pl sheet index** (checked 2026-10-24): WFS services `PZGIK/NumerycznyModelTerenu{KRON86,EVRF2007}/WFS/Skorowidze`, `PZGIK/NumerycznyModelPokryciaTerenu{KRON86,EVRF2007}/WFS/Skorowidze` and `PZGIK/ORTO/WFS/Skorowidze` have one layer per year (`gugik:SkorowidzNMT2024`, `SkorowidzNMPT2026`, `SkorowidzOrtofomapy2025`...). A sheet has `godlo`, `akt_rok` (year only), `nr_zglosz`, `char_przestrz` (1 m, 5 m...), `uklad_h`, `zrodlo_danych` and `url_do_pobrania`. The NMT/NMPT cache holds sheet files, which never change: a new survey is a new file. An update asks the index for the sheets over the cached area and downloads the ones that are newer than the cached sheet of the same godło; the older file can then be pruned. The orthophoto (WMS tiles) stays `ttl`, or the orthophoto index can mark tiles over a newer sheet as stale. The KRON86 indexes end in 2019; newer surveys are only in the EVRF2007 ones (see "To check").

**Moving to it**: the existing folders are moved by hand once (no migration code), `cache/osm/coastline` is deleted, saved maps get the new orthophoto paths. README, regression-tests.md (`--update` instead of `--refresh`) and getting-started.md are updated.

### Sheet indexes: one cached file, several listings (2026-12-17)
Found by stage 2 of the code review (docs/code-review/spec.md) and changed on 2026-12-17 (`main` cb651207, tag
`history/sheet-versions`; the public site runs it since that day). It concerns the sources whose index lists one file
per sheet and survey and keeps the newest (`NewestPerSheet`: geoportal.gov.pl, Sardinia's lidar, swisstopo, Lower
Saxony).

**What the pruning did before.** It took two listings of one file that differed in the URL, the checksum or the
format for two surveys, and deleted the "other" one after each download: the file just fetched. Such a pair comes
from a sheet on the edge of two index tiles whose cached answers were asked at different times, or from one answer
that lists a sheet twice. The sheet was then downloaded and deleted in every search over it, and its place filled
from the fallback, with the line "N older surveys replaced by newer ones (deleted)" as the only sign. On 2026-12-17
no such pair was listed in the eight sheet indexes of the project's cache nor in the six the public site held;
whether one ever was is not known. Now a cached file is deleted only when its path is not that of a sheet in use.

**Decisions (the user, 2026-12-17)**
| Topic | Decision |
| --- | --- |
| Two differing listings of one cached file | The listing in the index answer asked on the later day (UTC) is used. Answers asked on one day count as asked together: the time stored with an answer has whole seconds and a search asks several tiles at once, so a finer rule would go by the timing of threads. |
| Listings tied on the day, and one answer that lists a sheet in two formats | The URL that sorts first, then the checksum (none first), the CRS and the resolution: never the order of an answer or of the tiles. |
| A listed sheet whose file name is empty or holds a slash, a backslash, a colon or a control character | Left out, the same on every system, with one printed line; another survey of the sheet, or the fallback, covers its place. |

Tests: `tests/test_sheet_versions.py`. What stays: docs/known-bugs.md, "Sheet indexes: what the change of 2026-12-17
leaves".

## Installation and platforms
The goal is Windows, Linux and macOS (Intel and Apple Silicon), installable by people with little technical knowledge.

- **One lock file, two ways to run it.** `pyproject.toml` + `uv.lock` (uv) replace `requirements.txt`; both ways below install exactly the same versions.
  - **Users, R&D, Windows:** install uv with one command, then double-click `start.bat` / `start.command` (macOS) / `start.sh` (Linux). uv downloads the right Python by itself, so there is no system Python, PATH, venv or PEP 668 trouble (Debian 12 ships Python 3.11, the project needs 3.12+). getting-started.md shrinks to two steps.
  - **Docker (maintainer, server):** multi-stage `Dockerfile`. The build stage uses the official uv image and `uv sync --frozen`; the runtime stage is slim, has no uv and runs as non-root. `docker compose up` runs the public version: `web` and `worker` from the same image, SQLite in one data volume (stage 4; no Postgres/Redis on one machine). Keep the data folder (`cache/`, `runs/`, `work/`) in a Docker volume, not a bind-mounted Windows folder (memmap is much slower there), and give Docker Desktop enough RAM and cores.
- **Platform rules for the code:**
  - The worker is a separate process and uses the `spawn` start method on every OS, so Linux behaves like Windows/macOS. (Python 3.14 changes the Linux default to `forkserver`.)
  - Each job gets its own work folder, and memmapped files are closed before they are deleted: Windows cannot delete or overwrite an open file.
  - `pathlib` for paths; `webbrowser` to open the browser.
- **CI**: GitHub Actions on `ubuntu-latest` and `windows-latest` (`macos-latest` too if it passes without changes; else deferred) runs `pytest` (fixture rasters, no network, the web app) and the viewer checks, plus a Docker build and `pip-audit` / `npm audit`. Done 2026-10-27 (`.github/workflows/ci.yml`, not run yet: nothing is pushed): Linux and Windows with Python 3.13 (3.15 since 2026-11-13) and Node 24, the audits in their own job; macOS left out (deferred); the Docker build job comes with the `docker` branch.
- **macOS:** a downloaded `start.command` may need right-click → Open the first time (Gatekeeper) and can lose its executable bit when unzipped; the guide covers both.
- **Resources** are shown before a search: the cache needs several GB (the OSM water polygons alone are 1.2 GB), large areas need a lot of RAM.
- Not planned: signed installers (PyInstaller/Briefcase), which mean 300–500 MB packages, SmartScreen/Gatekeeper warnings without paid signing, and antivirus false positives. The public website (stage 4) is the no-install option.

## Language
Python stays. It has the best geospatial stack (GDAL/rasterio, pyproj, shapely, scipy), binary wheels for all three platforms, the working code and the regression baselines. Other languages considered:
- **Rust:** fast, a single binary, can compile to WASM. But GDAL needs a system library, which loses the easy install, and it would be a full rewrite.
- **Go:** weak geospatial and numeric ecosystem.
- **C++:** native GDAL but the hardest to build and maintain on three platforms.
- **TypeScript/Node:** no usable GDAL or numeric stack at this scale.

Speeding up:
- Done (2026-10-24): the pair search is in numba (`linesearch.py`): free directions per anchor, bucketed pairs, early-exit line check. Same lines as before, the pair search is about 150–750× faster (R4: 201 s on 23 processes → 0.3 s; R5 with the sag model: 283 s → 2 s).
- Now the time goes to downloading, gap/water filling, profiles and the map. Profile these before large areas.
- If ever needed: a **Rust extension (PyO3/maturin)**; the same code could be compiled to WASM for the viewer, ending the duplicated `Sag`/`groupLines` code in Python and JS.

The static viewer (stage 3) is written in **TypeScript**.

## Web architecture: options considered
| | Pros | Cons |
| --- | --- | --- |
| **A. FastAPI + queue + worker (chosen)** | Typed validation with limits (pydantic); OpenAPI docs; heavy computing never blocks the server; the same code runs locally and publicly (SQLite queue on one machine; Postgres/Redis only with a second one); easy to add endpoints. | Accounts, CSRF and rate limiting come from extra libraries; more dependencies. |
| B. Django + Celery / Django-Q | Best security defaults (accounts, CSRF, sessions, headers), admin panel, migrations. | Heavy for a single-purpose tool; live progress needs Channels or polling; most work up front. |
| C. Flask + HTMX | Least code at the start. | Security assembled from extensions, easy to miss something; long jobs still need a queue; grows messy. |
| D. Computing in the browser (Pyodide/WASM) | No server cost, nothing to trust. | Large rewrite (Web Workers instead of multiprocessing), slower; WCS services may block CORS (a proxy is needed anyway); large areas impossible. |

## Security
These apply from stage 3 on, the local version included. *Not yet* marks what stage 3 does not do (checked 2026-10-27) and names the stage-4 section that implements it.
- **Abuse of computing power is the main risk.** Every request goes through `estimate_search` with limits on area, pairs, minimum resolution and time. Jobs have a timeout and can be killed (since section 2: time limits per phase and for estimates and profiles, `FINDALINE_LIMIT_*`, none locally; the worker kills a job's whole process tree); the queue has per-user limits; the public version adds rate limiting. Since section 3 the worker enforces `Limits` (the public site's defaults in `settings.PUBLIC`): request values (`web.check_request`), and before the costly work the size of a `within` box or Nominatim area (before Overpass), the area, the pixels of a grid or tile, the tiles, the download, the anchors and the lines (`search.plan_search`, `check_estimate`, `_lines`); orthophoto over `ortho_minutes` is not cached. *Not yet*: per-user limits and rate limiting (section 5).
- **No file paths over the web.** `--elevation-file`, `--surface-file` and `--data-dir` are CLI only. Results are addressed by unguessable ids (a random part of 64 bits since 2026-10-27; older runs keep their ids), with no directory listing; `lines.geojson` carries no list of cache files and drawn areas no paths. Since section 5 the public site serves only the listed files of a user's own runs (`web.RunFiles`; `run.json`, `progress.json` and tiles never) and share links `/s/<token>/` whose token is stored as its sha256; locally `/runs` is still the whole folder. Since section 3 the public worker's events, errors and answers pass `jobs.Redact` (the data folder becomes relative, other absolute paths `<path>`), and an unexpected exception shows "internal error, ref <job>" while its traceback goes to the log.
- **No user-supplied URLs.** The server talks to a fixed list of services only (SSRF).
- **Area files**: KML/GPX/GeoJSON are read in the browser (`@tmcw/togeojson`, the browser's XML parser; at most 5 MB); the server takes no files, only a geometry checked by `geojson-pydantic` with vertex, depth and range limits and by shapely (`area.check_geometry`), so GDAL never reads data from the web and `defusedxml` is not needed. The request body is limited to 2 MB by nginx (`client_max_body_size`, section 7).
- **XSS / CSP**: names from Nominatim and user input are escaped, run ids in links too. The static viewer allows a strict Content-Security-Policy without inline scripts or styles (`style-src 'self'`: popup colours are set through the CSSOM, `runs/index.html` used `_viewer/index.css` until store wave 4).
- **The local server is reachable by any website the user visits** (CSRF, DNS rebinding). The server checks the `Host` (`TrustedHostMiddleware`) and, for changes, the `Origin` headers and requires a session token.
- **Secrets** (OpenTopography key) stay in server environment variables or Docker secrets (the key: the worker's only, since section 7) and never reach results or logs. Errors of requests report their URLs without query strings (`cache.clean_error`).
- **Public deployment**: HTTPS only, security headers, non-root read-only containers, pinned dependencies checked with `pip-audit`, audit log. Since section 3: `--public` (only the public host, `Origin` required for changes, `X-Forwarded-*` from the proxy only, since section 5 sign-in with GitHub/Google through Authlib, own revocable sessions with a CSRF token each, every route behind a FastAPI dependency (`current_user`, `require_admin`, `run_access`), jobs and runs per user); the headers of `web.SECURITY_HEADERS` in both modes (CSP with `base-uri 'none'` and `form-action 'self'`, COOP and CORP `same-origin`, `Permissions-Policy`, `Referrer-Policy: strict-origin`: the origin only, also to our own pages, so a share link's token never leaves in a Referer, while the tile servers still get the one they ask for). Since sections 4, 5 and 7: non-root read-only containers, the audit log, the site behind SWAG (rate limits per address, a fail2ban jail, HSTS, logs without share tokens) in a network of its own, containers kept from the LAN by `DOCKER-USER` rules (docs/deployment.md); since section 9 behind nginx on the host of a VPS (the same limits, jail and log; TLS settings of its own, other names refused), the web service on the host's loopback only, the containers kept from the host, the provider's private network and its metadata service. Since section 8: the accounts and sessions in a volume only the web service mounts, numba's compiled code in each service's own tmpfs (neither service loads what the other could plant; the worker still writes the runs, `data.js` included: an accepted risk), the host closed to the containers in ufw's `before.rules` too, nginx's error log without share tokens or sign-in codes.
- **Rates and bounds on the public site's routes (2026-12-16, `main` 0ad01f20, tag `history/public-rates`; the
  first fix task of the code review programme, docs/code-review/spec.md).** Built on the user's decisions of that
  day: the queue's, the accounts' and the audit log's database connections close after each use; the two favourites
  lists read in one connection, pass stored values through, are built a few at a time and have a rate
  (`FAVOURITES_RATE`); a rate for changes of favourites, folders, rigs, share links and run names (`EDIT_RATE`);
  "run again" counts against the rate of started searches; the estimate's rate is checked before its request; a
  search or quick request stored at the moment of a block is cancelled; the web process only reads Geofabrik's
  index (a worker's job fetches it); the web service runs with two malloc arenas (docs/performance.md, "Two memory
  arenas for the web process"). What a later change keeps: `.claude/rules/web-rates.md`. Left open, not built: a
  guard test that every route which changes state names a rate (feasible: it would read `app.routes` for a
  dependency that calls `within_rate`); what the pages show of a refusal and the wait the rate texts name:
  docs/known-bugs.md.
- **No shell anywhere**: the worker calls `run_search()` directly.

## Code review, stage 1: what waits (the gates of 2026-12-15 and 2026-12-16)
Stage 1 of the code review ([code-review/spec.md](code-review/spec.md)) asked the 25 questions of
[code-review/sweeps.md](code-review/sweeps.md) of the code at `main` 1a5412f3 (one question's first three runs
at a435535c, in the pilot). What it found stays in the programme's private record (the specification, section
4.1), apart from the two known-bugs entries the user chose to publish; a finding about the public site or the
data server stays there until its fix is deployed (section 3.11). No line here names a place. This section
holds the user's decisions on the groups of findings that have no fix task, neither from the two gates nor
started since: a later task in one of these areas asks for the group's list before it starts. A group with a
fix task, decided at a gate or started since, is not listed: each task records itself. Each line gives the
group's area, the questions its findings come from, their count and the user's answer; grades and verdicts are
in the private record.

- **Remote data** (the first gate; the question FL3): 13 findings. *Later*, beside the two items already in the
  roadmap: the allowlist of hosts for download URLs (*Stage 4: public website*, "Deferred") and the streaming
  byte cap of a download (*New data sources*, batch 2).
- **The data sources** (the second gate, as all below; the questions SW3 and SW8, one finding of SW6): 13
  findings. *Later.*
- **The job queue's worker** (the questions FL5, FL4, SW6 and SW10): 13 findings. *Later.*
- **The pages when a request to the server fails** (the questions FL1 and FL8): 14 findings. *Later*; a screen
  changes, so the fix goes through the design reviewer.
- **The country layer** (the questions FL9, SW10 and FL1): 6 findings. *Later, before a second country is
  counted or a neighbour is added to a counted one.*
- **Keyboard and layout of the pages** (the question FL12; measured on the desktop and the iPhone profiles, the
  Pixel profile left uncovered by the user's choice): 20 findings, most on the older result page. *Later*, with
  the next UI task of each page; a fix starts by showing the findings read from the code in a browser. Not
  asked on its own: whether the older result page is meant to stay.
- **Edges of the search's results** (the questions SW1, SW7 and FL6): 9 findings: 3 stand behind the two new
  entries in [known-bugs.md](known-bugs.md) (the grid's margin under the obstacle rule's reach; a raster off the
  grid's columns, found twice), 3 are the older entries those two name, 3 more are in the private record.
  *Known bugs*: the group is fixed together the next time the regression set is re-baselined for another reason.
- The other findings without a fix task stay in the programme's private record: most in its register, by the
  default the user approved (the specification, section 12, item 48), two on the user's own answer. Five
  hypotheses about speed were not picked for measuring.
- **The run folder of a tiled search (2026-12-17, `main` 7ddcd9bf, tag `history/tiled-resume`; a fix task of this
  stage, recorded here by the task itself; on the public site since that day).** Built on the user's decisions of
  2026-12-16 and 2026-12-17: a tiled run is held by the process that computes it (an OS lock in `runs/_locks/`),
  and a search that meets a run in use leaves it alone; a saved run is never taken up; an unfinished run is taken
  up only when it was cut from the same (the grid, the tiles' cores, the area's outline, the obstacle rule, the
  results version with its digest: `search.RESULTS_DIGESTS`, one row per re-baseline); a kept tile size is checked
  against the site's limits and a compute slot's budget; the kept record of a tiled search holds every session's
  data; the queue refuses a search equal to one of the same user's that still waits or runs (409 `same_search`).
  What it closed and what stays known: docs/known-bugs.md, "Tiled area searches: what a resume could take up
  before 2026-12-17". What a later change keeps: `.claude/rules/run-resume.md` and the queue's bullet in
  `job-queue.md`. Left open, not built: a way to remove unfinished folders that are no longer taken up (with the
  item "a way to remove a tiled search stopped part-way" of *Line volume*, above); a way from the refusal's line
  to the search it names; the second key of `search._search_keys`, which matches no run that is taken up any more
  (for the programme's stage on unused code).

## Code review, stage 2, first group: what waits (the gate of 2026-12-16)
Stage 2's first group read nine units of the sources' area, each twice (D1, D10, D2, D3, D11, D4, D12, D15 and
D9 of [code-review/units.json](code-review/units.json); the commits: the specification's status). As for stage
1, what it found stays in the programme's private record, and no line here names a place. This section holds
the user's decisions of 2026-12-16 and 2026-12-17 on the findings that have no fix task: a later task in this
area asks for the list before it starts. Findings with a fix task, started or decided, are not counted here.

- **The data sources**: 22 findings. *Later.* 12 of them are of the kind of stage 1's group of that name,
  above, and join it.
- The other findings without a fix task stay in the programme's private record, in its register, by the
  default the user approved (the specification, section 12, item 48).

## Code review, stage 2, second group: what waits (the gate of 2026-12-17)
Stage 2's second group read the three units of the public surface (W1, W2 and W3 of
[code-review/units.json](code-review/units.json); the commit and how they were read: the specification's
status). As for the groups before, what it found stays in the programme's private record, for these units
until its fix is on the public site (the specification, section 3.11); no line here names a place. This
section holds the user's decisions of 2026-12-17 and 2026-12-18 on the findings that have no fix task: a later
task in this area asks for the list before it starts. Findings with a fix task, started or decided, are not
counted here.

- **The public surface** (W1 to W3): 11 findings as filed (some are one place, found by two or three
  readers). *Later.* Some of them join what stage 1 left for later, above, and some of those are findings
  stage 1 already counts, found again; the private record says which.
- The other findings without a fix task stay in the programme's private record, in its register: most by the
  default the user approved (the specification, section 12, item 48), a few on the user's own answer.

## To check
- **R17 after the change of `osmextract.py` of 2026-12-16** (`main` 0ad01f20): `.claude/rules/osm.md` asks for R17
  by name after any change of the module; it was not run (it needs Overpass, which that task did not ask). What
  tile building reads of the change is `index_path`, the same path as before.
- **The other 3D page tests under the dump-dom harness** (task ring-stall, 2026-12-06; the user: "Ring only, view3d
  measured after"): done. CI's ring job stalled because its page's wait nearly stopped under headless Edge's
  `--dump-dom` harness on the hosted runners; its three launches go through Playwright in real time
  (`tests/edge_real.py`). The `view3d` job showed the same stall (73 of 87 jobs green up to 2026-12-05); after two
  runs on CI (47838628342 of 2026-12-07, 48010347740 of 2026-12-08) its launches go the same way
  (`test_view3d.real_dom`), the part installs the `ui` group and has a limit of 45 min: docs/known-bugs.md, "How it
  ended". The cause of the stall under the harness was not found.
- **The profile card's own Playwright test has no ceiling** (task ring-stall, 2026-12-08; the user: "A roadmap entry,
  file as measured", then "B1: stacks only", then "-v on the two 3D parts"): closed without a ceiling. A test that
  drives its own Playwright browser (`tests/test_view3d_profile.py::test_view3d_card_text_whole`, and the Playwright
  tests of the keyboard, layout, link, loading unit, press, profile sizes and touch files) has a timeout on each wait
  and none over the whole test: an `evaluate` or a close that hangs lasts until the job's limit. No such hang was
  seen on CI. What was looked at: pytest's `faulthandler_timeout` prints every thread's stack after N seconds, but
  for a test waiting in Playwright only the event loop's (the test's own line sits in a suspended greenlet);
  pytest-timeout ends the whole pytest process on Windows (no summary, no later test); a watchdog of our own in the
  launch wrappers was not built. CI's two 3D parts run with `-vv` (one level of verbose beside the step's `-q`): a
  test's name is printed when it starts, so a job cut at its limit names the test that hung.
- **Content-Security-Policy violations after the page's snapshot** (task ring-stall, 2026-12-08; the user: "A roadmap
  entry", then "Build the fix"): done. `tests/test_web.py` `CSP_STUB` writes the list of violations into
  `<pre id="csp">` once, 30 s after the page started; `tests/edge_real.py` `page_html` now reads the page's live list
  after the page's HTML and puts it into that element, so a launch longer than 30 s (the two long launches of
  `tests/test_view3d_point.py`; on CI now and then a launch of the ring's or of another file) returns the violations
  of its whole length (`tests/test_edge_real.py`). The harness's tests keep the snapshot. On CI (48243179915,
  2026-12-09) the two point launches took over 30 s (46.5 and 46.4 s) and passed with no violation; no launch of the
  ring's passed 30 s in that run.
- **`test_view3d.UNTIL_JS`'s helpers for virtual time** (task ring-stall, 2026-12-08; the user: "C1: measure first",
  then "Yes, remove the loop"): done. While a poll waited for its frame a small file kept loading (which held the
  virtual time under the dump-dom harness) and a guard timer 1 virtual ms ahead was armed; in real time neither did
  anything useful (locally the loop made about 1300 requests in the 16 tests of `tests/test_view3d.py`). Both are
  removed: a poll is one animation frame and then 100 ms. CI run 48147573615 (2026-12-08) ran the two 3D parts in
  copies without the loop and with it in the same run: without it 8 of 8 `view3d` jobs and 8 of 8 ring jobs were
  green, 240 of 240 and 24 of 24 launches passed, the slowest 48.8 s and 34.0 s; with it 4 of 4 and 4 of 4 were green,
  the slowest launch 50.4 s and 36.1 s; the `view3d` jobs took 15.4 to 19.3 min without it and 15.7 to 19.0 min with
  it: no difference in time measured. The two screenshots by hand (`FAL_SHOT`, `FINDALINE_RING_SHOT`), which started
  an Edge of their own under the harness, are taken through the same real-time launch (the user: "Move them to
  Playwright"; `tests/edge_real.py` `page_html`'s `screenshot`).
- **Figures of the user's docs that nobody re-measured when the README was split** (2026-11-28; the user: "Keep, and list them for a later check"). Each stands as it was written:
  1. docs/data.md, *Notes per country*: on steep rock South Tyrol's 2.5 m surface model stands metres above its terrain model, so most lines there are marked as over trees or buildings (the regression entry R30 can tell).
  2. docs/data.md, *Notes per country*: England's surveys newer than the LIDAR Composite exist only as 5 km archives.
  3. docs/highline-layer.md: Slovakia's download, "DMR 5.0 alone is about 60 GB"; the size with DMP 1.0, which the count also downloads, is not stated.
  4. docs/command-line.md, *Run time and data size* and *Aerial photos for offline use*, and docs/examples.md: the seconds, megabytes and tile counts of the examples; "two to three times as many in R2-R5" in docs/how-it-works.md.
  5. docs/public-site.md, *Limits of the web app*: "a compute slot's 4.95 GB" in the access mark's note, against "about 9.0 GB each" in `.env.example` (two compute slots since 2026-12-09; "about 5.35 GB each" before; the VPS limits task measures the slots).
- **A surface model that covers less than the terrain: one rule for every source** (the user, 2026-11-27: "Do 3
  and puth 4 into roadmap", after Spain's zeros; tag `history/spain-zeros`). Around Ceuta and Melilla IGN's MDS05 holds
  only zeros (no data since that branch) over land MDT05 covers. Five things were seen there; `spain` got a switch
  for the first (`Source.fallback_surface_with_terrain`), the rest is as it was. All five are general rules, so
  each needs measuring before it changes: the regression set says how many entries move.
  1. *The fill of the surface.* `filling.fill_gaps` returns at once when the terrain has no gap on land, and
     fills **every** gap of the surface from the fallback when it has one: in a 2 km search at Melilla 38 px of
     terrain gap gave 155 697 px of surface (the whole city) to the 30 m radar model, and a 5 km search at Ceuta
     marked 2 923 of 4 797 lines "over trees". So whether a surface gap is filled depends on a gap elsewhere in
     the grid. The rule `spain` has: a fallback fills a surface pixel only where the terrain was a gap when that
     fallback started (Ceuta: 0 over trees, all 4 797 lines "not measured", 281 clear spots). As the rule of
     every source the switch goes away. First: which sources can have surface gaps beyond terrain gaps (by the
     catalogue: a surface layer with `zero_is_nodata` where the terrain has none, Hesse and North
     Rhine-Westphalia; both layers with it, Mecklenburg-Vorpommern, Denmark, Norway; different products for the
     two, Estonia; 50 of 89 sources have a surface layer) and how many entries move.
  2. *A line partly over an empty surface.* `helpers.evaluate_line` and `linesearch._evaluate` take the lowest
     surface clearance over the pixels that have a surface: a line is "not measured" only when none has. At
     Melilla 445 of 2 554 lines cross sea the terrain model has no data for (`fill_water` gives that sea a surface
     of 0 m), so they read clear with a number from their sea pixels alone, on 429 of them above the terrain's
     clearance (by up to 56 m), a median 40 % of their span unknown. The user chose to keep and document it
     (2026-11-27). The general rule would be: a land pixel without a surface under the span makes the line "not
     measured" (the kernels, `lineprofiles._profiles` and `line_profile` together; checksums move wherever a
     surface model has holes), or a mark "partly measured" per line (a new column and a viewer change).
  3. *The warning's share.* `search.prepare_data`'s surface coverage counts the filled sea as having a surface:
     Ceuta's 5 km search shows 54 % without a surface model where 96 % of the land has none. A land-only share
     leaves out `fill_water`'s mask; only the printed number changes.
  4. *The 3D view.* `canopy_of_line` draws an empty surface as 0, the same as bare ground: "no trees" and "not
     measured" look alike. The profile's chart joins the surface band across an empty stretch.
  5. *A surface fill with nothing to match.* `_fill` shifts a filled gap by the median difference in a ring
     around it; where the surface has no pixel at all, its gaps are filled without a shift while the terrain on
     the same pixels is shifted. Measured on the filled land beyond Spain's data: Ceuta, terrain shifted by
     -0.44 m, the filled surface a median 1.20 m above the filled terrain; Melilla, terrain +2.21 m, the surface
     a median 2.02 m **below** it (84 % of the pixels: bare ground reads as no obstacle either way, but the
     opposite sign would make obstacles of it). No line of the stored searches runs over that land. A possible
     rule: the surface's gaps take the terrain's shift when the surface has nothing to match against.
- **The check of cached tiles by folder for every search** (a possible improvement, noted on the user's word of
  2026-11-18; docs/performance.md, "The check of cached tiles"). A pass of `tools/area_download.py` asks whether its
  tiles' files are there by one listing per folder (`sources.layer.EXISTING`, `cache.due_many(exists=)`): Utah's
  207 897 tiles on a share took 390 s file by file and 51 s by folder. A search, the web worker and the country
  prefetch still ask file by file: the user chose the change for the downloads only, so that no search's path
  changed. Making it the rule (`Layer.missing` always through `versions.existing`, also `cache.states`) is a small
  step, since the helper and its threshold are there and already serve every search in one place
  (`versions.existing`, `LISTING_FROM` 64 paths of a folder, behind both prunes), but it needs measuring first:
  what the tiles of a search cost in a huge flat folder with that threshold (Poland's sheets lie in one folder per
  model, tens of thousands of files once a country is downloaded: a search asking 64 of them would list them all),
  the same on a local SSD
  (where a question takes about 0.01 ms and nothing is to be gained), and the country prefetch on a share, which
  is where it would pay; and the regression set as the proof that nothing else changed.
- **Data faults met while measuring the line counts** (2026-11-10, the line-volume session; none checked further):
  - *Bełchatów's pit*: a straight north-south step of 20-30 m, one pixel wide and about 1.5 km long, along
    easting 510 904 (EPSG:2180); heights across one pixel 19 → 38 m, 10 → 31 m, 2 → 31 m. The 25 best spots of a
    2.5 km window of the saved run of 2026-10-25 all end on it. Probably a seam between survey sheets of different
    years in an active mine (not confirmed); a run of October's code.
  - *The quarry lake at 49.80640, 19.57644* is stored as terrain (flat at 305.9 m) and is not in the water mask,
    so lines over it count no metres over water.
  - *Malta's heights are whole metres*: 78 % of the anchors of a 1 km circle at Il-Bahrija are one-metre steps
    (field terraces, rubble walls), each a "wall" for the slope test.
  - *The same search five days apart differs by 127 lines* (Mała Gańkowa, 2026-11-05 and 2026-11-10: lines valid
    without the no-fall zone that the earlier run lacks); the cache's re-encoding of 2026-11-06 (5 mm bound) lies
    between them and is the likely cause, not confirmed.
  - *Two searches of the public site (USA, 3DEP 1 m) counted again locally differ by 344 of 2 065 286 and 20 of
    1 248 674 lines*; three others (Poland, Malta) are equal to the line. Candidates not tested: other data or
    cache state on the server, and one of the two running in 2 tiles there against one grid here.
- **The test lock behind a long heavy run** (seen 2026-11-10): a waiting exclusive command holds every later shared
  one; behind a heavy run whose estimate is far too short (0.6 min for a country run of more than four hours)
  that queue stood for 22 minutes until the exclusive entry was withdrawn. Should a heavy run that has outlived
  its estimate many times stop counting as "about to end" for the commands behind it?
- **"Over trees/buildings" on bare rock**: done 2026-11-02 (*Done: the surface model above the terrain on steep rock*).
- **Slovenia's LSS DMR service** (2026-11-08): gis.arso.gov.si/lidar answered 503 (HAProxy's, and a maintenance notice on the portal) for every path on 2026-11-08: is it back, or has the LSS DMR moved to GURS (clss.si offers the 2023-2025 CLSS as LAZ per sheet, no 1 m raster)? No code change until then (`slovenia` in the catalogue as it is).
- **The Environment Agency's 0.0 without a nodata tag** (2026-11-08): where its granules exist but hold nothing (open sea 20 km off Northumberland, Cardiff) the WCS answers 0.0 without a nodata tag; `_england` keeps `zero_is_nodata=False`: at sea `fill_water` takes them as water, and over Wales the neighbour fill from `wales` applies only where the grid has no England data, so a search on England's grid reaching into Wales keeps those zeros as land at 0 m. Check a border search (Hay-on-Wye, Chepstow) for lines ending on such zeros before changing the flag (zero_is_nodata would also drop real heights of 0.0 on the coast).
- **Known highlines from SlackMap** (the user's idea, 2026-11-01): [SlackMap](https://slackmap.com), the International Slackline Association's community map of lines and spots (open source, GPL-3.0: github.com/International-Slackline-Association/slackmap; also an iOS app), lists rigged highlines with both anchors. Two uses: (1) choose the regression places of new sources where highlines are actually rigged, not only where the search finds many lines; (2) check the search against them: which known lines does it find (with which clearance and wall angles), which not and why (the data's resolution, trees in the DSM, the limits), per country and per source. Its data were out of reach on 2026-11-01: slackmap.com has no A record, the map's GeoJSON files (`data.slackmap.com/geojson/lines/all.geojson`, `.../spots/all.geojson`, as the web app's `web/src/app/api/constants.ts` names them) point to a CloudFront distribution without addresses, and `api.slackmap.com` answers details by id only. Try again later or ask the ISA for an export; check the data's licence (user contributions) before keeping a copy in the repository. Candidates measured for R27 in Wales then (radius 400 m, lines of 50–400 m): Dinorwig slate quarries at Llanberis (53.1245, -4.1100) 934 lines in 20 spots of 51–101 m, Cwm Silyn (53.0300, -4.2150) 2854 lines in 42 spots of 200–389 m, Dorothea quarry 19, Pen-yr-Orsedd quarry none. **Done 2026-11-09** (the truth check, docs/truth-check.md): the data were in reach again on 2026-11-08 (the two GeoJSON files without authentication; no licence published for the data, so a private copy in the data folder's cache, nothing of them in the repository or on the site, the ISA asked: a draft in `local/mail-drafts.md`). `tools/truth_study.py` searched 1 024 clusters of the 1 912 known highlines and midlines in the countries the catalogue covers with the sag model and diagnosed every miss on the search's own grid: recall highline 43 %, midline 11 %, all 33 % (47 %, 17 % and 40 % of the lines on terrain at both ends); 34 % of the misses are lines anchored on a building, a tower or a tree, 31 % fail the clearance near an anchor (with a 5 m no-fall zone 239 of the 412 clearance misses would pass), the 30 m fallback matched none of its 183, and 721 of the 1 314 misses lie in places where the search found no line at all. Waiting for the ISA's answer: the overlay of known lines, any copy or list of them, the published statistics, the details' heights against the sag model; 3 searches to repeat (a byte order mark in three Polish sheets, a bug of `sources/readers/sheetfile.py`, fixed 2026-11-14; the 35 Slovenian places that failed on ARSO's 503 were searched on 2026-11-10 and are in these numbers).
- **ArcticDEM's position to a fraction of a pixel** (the user, 2026-11-03): check_source's shift search against Copernicus GLO-30 found (0, 0) at Sam Ford and Hafragil, but on 1000 m walls (Tasermiut, Uummannaq) GLO-30's 30 m pixels fit too badly to tell, and its step of a whole pixel cannot see half a metre. Compare ArcticDEM 2 m (EGM2008, as cached) with NRCan's HRDEM lidar 1 m (CGVD2013) around a Nunavut community that has both (Iqaluit, Pond Inlet or Clyde River): a sub-pixel shift search (0.25 m steps, gentle slopes only, as the gap fill's offsets) and the median of the height difference after the shift (CGVD2013 minus EGM2008 is a few decimetres there: take it from the two geoid models, not from the data). A shift above 0.5 m or a height offset above 1 m goes into the layer like `MALTA_2012_SHIFT`; otherwise the result goes into the Arctic entry under *New data sources*.
- **Interpolating to a finer grid lowers the number of lines** (seen 2026-11-01 in South Tyrol, R30 at the Sella towers): the same search at the data's 2.5 m found 11 347 lines in 115 spots, at `--resolution 1` (bilinear from 2.5 m) 295 lines in 6 spots. Find out which is closer to the truth: more pixels sampled under each line at 1 m, or a clearance check that the interpolation makes stricter (smoothed rims, lower anchors); compare with a place that has both 2.5 m and 0.5 m data (South Tyrol's settlements, or Switzerland's 0.5 m averaged to 2.5 m and interpolated back).
- **Slovakia's orthophoto WMS drops requests asked six at once** (seen 2026-11-05 in the 3D view, the user's report of brown, untextured terrain after opening several lines of a Tatras run one after another): the 3D view asks `zbgisws.skgeodesy.sk` for its imagery tiles from the browser, six at a time (the browser's limit per host). One open of a line at level full in headless Chromium against the local app: 260 tile requests, 112 answered, 148 failed with `ERR_HTTP2_PROTOCOL_ERROR`; the failed ones came when asked again. A probe from Python (`requests`, HTTP/1.1, the app's own kind of headers, 1, 2, 4 and 6 at once) got only connection resets from this PC the same evening, so it says nothing about a rate the service accepts; ÚGKK SR's terms were not read again for a request limit. Shipped against it in round 2 of the 3D view (main cae03f1): the pill names the tiles that did not load, with "Try again"; a chunk none of whose tiles came is shaded; a service failing `REFUSED_AFTER` (8) times in a row is not asked for its other tiles (`viewer/src/view3d/imagery.ts`). To do, on the user's word: (1) the provider's terms and service page for a limit in numbers (docs/data-sources.md, section 1); (2) measure the page's failures at 2, 3 and 4 requests at once to that host, then pace the loader for it and let it ask a failed tile once more by itself; (3) see whether `orthophoto.download` (the 2D map's cache of a Slovak run, `DOWNLOAD_THREADS` 4 at once, each attempt through `net.rate_turn`) meets the same and needs a rate for that host in `net.HOST_RATES_OF`; (4) whether the browser keeps the service's tiles between opens (its cache headers) is not known: if not, every open of the same place asks all of them again, where the run's cache folder has none.
- **Obstacles lowered by averaging the DSM**: measured 2026-11-04 with the variants max / h / med of tools/obstacle_study.py (*Done: what was left of the obstacles on rock*): real at 2-5 m grids from finer data (forest crowns hidden), harmful at 1 m from 0.5 m sheets (false marks on rock); `average` kept everywhere.
- **GDAL's warper once a release carries OSGeo/gdal#15451** (the user's decision of 2026-11-08: `sources.mosaic.WARP_KWARGS` stays, nothing posted upstream): when rasterio's wheels ship a GDAL with the fix (GDAL 3.14, or a 3.13.x point release if it is backported), measure `reproject(num_threads=WARP_THREADS)` against `WARP_KWARGS` again on a stitch of several tiles and keep the faster: the crash's reason is gone then, but the kwargs path took 16-38 % less time on such stitches (docs/performance.md, "The workers' crashes"), so it may stay on its own merits.
- **A neighbour's rough boxes bounded in the working CRS** (seen 2026-11-09, round 5 of the country layer, wave 15): `sources.filling._box_ranges` (and `country.neighbour_boxes`, whose boxes must hold every window it gives) takes the bounds of a WGS84 rough box transformed into the grid's CRS, its corners' rectangle, larger than the box: Poland's (49.0-54.9° N) in Slovakia's Krovak reaches down to 48.5° N, so Slovak border tiles near the Czech and Hungarian borders get geoportal windows with no sheets, and the prefetch's geoportal grids ask 144 index answers per layer online (the WFS sheet index, cached for 30 days) for them. A tighter bound (the box transformed as a densified polygon, not its corners' bounds), in both places together, is a later improvement: no sheet lies there, so no line changes.
- **Water flags that depend on the tile grid** (seen 2026-11-11, round 5 of the country layer, wave 17): the S band's 30-300 m is one search in both profiles counted on Slovakia, yet 26 of its 2122 tiles differ; 17 in the water flag and the metres-over-water bin and 7 in that bin only, because the `user` profile's tile grids are larger (7604 px against 6204) and the water filling at a grid's edge differs (the other two: two lines in other cells, and the partner rule fixed by 0e082e4). Not assigned.
- **Territories of the partner rule** (wave 19, 2026-11-12): a line across a border names the declared neighbour of the smallest territory holding its far anchor; a nested region the source does not declare as a neighbour takes its parent's index (`sources.filling.resolve_partners`' docstring). A neighbour's fill reaching into a third country (0.24-5.1 % of the filled pixels in the L2 tiles at Slovakia's tripoints) is labelled by its place while its heights stay the filler's; whether `fill_from_neighbours` should prefer the neighbour of the pixel's territory (it would change heights, not only labels) is open. Not assigned.
- **The country workers' budget is a cover per pixel** (wave 19, 2026-11-12): `country.COUNT_SURFACE_PIXEL_BYTES` 48 covers every tile of both Slovak profiles (the steepest needs 44.8 B/px), but a tile's peak follows its anchors, not its pixels, so a steeper country may need more; the surface model's own share could not be told apart from the superset's, and `COUNT_PIXEL_BYTES` 32 (without a surface model) was not measured on this code. Not assigned.
- **Python 3.15** (round 5 of the country layer): done 2026-11-13 (`python-315`, the user's word "do it"): CI's three version lines and the image's base (`python:3.15.2-slim-trixie` by its index digest; the uv image unchanged) in one commit; the A/B had shown no speed gain (pure Python about 10 % faster, about +11 MiB per process), and Windows ran 3.15.2 in every worktree since round 5. Checked on the dev PC: `uv lock --check` (the lock unchanged); `ldd` of the image's venv (321 shared objects, only numba's optional `omppool`/`tbbpool` unresolved); CI's `docker` job replayed step by step on the commit's tree, every step passed (the clip search 1301 lines in 43 spots, as `tests/test_offline.py`); the whole `pytest` on Linux in a container of the new image (4 CPUs, 16 GB, a user without root, `uv sync --frozen --group tui`, every warning shown): 1582 passed, 163 skipped (Node, Edge, the group `ui`), one failed only because the slim image has no curl (`test_ssh_login_notice_runs`; with curl `tests/test_deploy.py` passed whole); no deprecation warning, and against the same run on 3.13 (1583 passed) one new ResourceWarning, "Implicitly cleaning up <HTTPError ...>" of the standard library, from `tests/test_test_lock_page.py`'s `call`, which reads an `HTTPError` without closing it; the image 21 MB larger (1.485 GB). Not checked: the viewer's tests on Linux with 3.15 (they need Node; they passed on Windows on 3.15.2). `.python-version` (3.15) since 2026-11-14 (the user's word of 2026-11-13): uv builds an environment on the version CI and the image run without being told; `requires-python` stays `>=3.12`.
- **The main checkout's venv on Python 3.15, then a `.python-version` file** (the user's "yes" of 2026-11-13): done 2026-11-14. The main checkout's `.venv` ran 3.13.7 while CI, the image and every worktree ran 3.15.2, so an A/B between the checkout and a worktree compared two interpreters as well. The venv first, by a rename: `uv sync --python 3.15` in place, or the file with the old venv still there, starts removing a venv that every session's `tools/test_lock.py` wrapper and the user's lock page run from, Windows refuses, and the venv is left half-removed with every session's lock broken. A relocatable 3.15.2 environment was built beside it (`uv venv --relocatable --python 3.15 <folder>`, then `UV_PROJECT_ENVIRONMENT=<folder> uv sync --frozen --group tui --python 3.15` from the main checkout), brought up to the lock of 28d53b7 (pytest-xdist 3.8.0 and execnet 2.1.2, which the old venv lacked, so a full pytest from it had run serial), checked to work after its folder was renamed, and swapped in at 11:27 when nothing but the lock page ran from `.venv`: a script stopped the page's scheduled task (killing its process would only make the task start it again), renamed both folders on one volume, checked the version, the lock tool's imports and `test_lock.py status`, and started the page again (on 2026-11-13 it had waited two hours for such a moment in vain, with six to eight wrappers of other sessions at any time; on 2026-11-14 the first rename was refused and the second, 40 s later, went through). Then the file: uv 0.13.6 reads the `.python-version` of the project it runs in, never one of a folder above (tried on a project nested as the worktrees are), so a worktree changes only when its own branch holds the file; CI names its version itself (setup-uv) and the image's build sets `UV_PYTHON`; whoever manages Pythons with pyenv needs a 3.15 there. Checked: the new `.venv` holds the lock's 111 packages, `uv sync --frozen --group tui --dry-run` makes no changes, the whole `pytest` on it under the test lock (now in parallel, 8.5 min): 1813 passed, 9 skipped. The old venv (0.64 GB) was removed.
- **Retries with backoff when nothing answers at all** (seen 2026-11-13, the test-speed task; the user's word: into the roadmap): `sources.net._get` makes `RETRIES` (3) attempts and sleeps `_sleep(attempt)` (0.5-1.5 times 2^attempt s) after a failure, whatever the failure was, also a connection that is refused outright (no network, a dead proxy), where a second attempt a second later cannot do better. Measured where it shows, the country tests, which run `country.run` behind a dead proxy (127.0.0.1:9): `relief.fetch_relief_tiles` took 202 s over 19 calls, 103 s of it in the backoff (48 sleeps) and 98 s in 80 refused connects (2.02-2.06 s each on Windows, the system's own retry of a refused loopback connect), before `country._set_weights` says "the tiles' weights from the relief failed" and keeps the tiles in their order. So a `country run` started offline waits about 10 s a relief fetch (the tests' figure; not measured on a PC without a network, where the failure may be a DNS error or a timeout instead) before going on as it would have at once, and every other `net._get` behind a refused connection waits the same way. To decide: whether a refused connection (and a name that does not resolve) is retried at all, or once without backoff, while timeouts, resets and 5xx keep the three attempts with backoff (swisstopo's fair use asks for the backoff: `_sleep`'s docstring); or whether `_set_weights` skips the relief when the search is known to be offline. Not assigned.
- **minimatch in the viewer's dev tools** (Dependabot alert 3, medium, dismissed as a tolerable risk on 2026-11-14; the user's word: into the roadmap to fix): fixed on 2026-12-02. It came only through `generate-license-file`, which `viewer/licences.mjs` replaced; `viewer/package-lock.json` holds no minimatch, glob or tar any more.
- **A geographic raster's pixel counted at 111 320 m both ways** (found 2026-11-15, batch 5 wave 2, the review of the LERC tiles): `mosaic.src_pixel_m` takes a degree as 111 320 m for the mosaic's choice of resampling (average when the data are finer than `FINER` 0.75 of the grid's pixel, else bilinear), but a degree of longitude is that times the cosine of the latitude, so a geographic raster counts its east-west pixel too coarse by 1/cos(lat) (FABDEM, Copernicus GLO-30, GA's 5 m DEM in EPSG:4283: at 50° N FABDEM's 1″ is 30.9 m north-south but 19.9 m east-west), and the mosaic may pick bilinear where average would apply. Only EPSG:3857 got the cosine (3c80a85: Northern Ireland's LERC tiles). A fix moves existing results (every entry whose grid takes a geographic layer near the threshold): measure first which entries change, then decide. Not assigned.
- **Noted in batch 6 of the new sources** (2026-11-15/16; not assigned):
  - `docs/images/coverage-*` were not rendered again (`tools/coverage_media.py readme`) by any batch since e881195,
    while batches 5 and 6 added areas to the coverage map. Done 2026-11-24 (tag `history/readme-graphics`): rendered
    again with four new views (South America, East Asia, Africa, the Caribbean), Europe widened, dots sized by the
    zoom and merged on the world, and level 2 up to 10 m (Italy's TINITALY had the 30 m colour).
  - `tests/test_web.py::test_search_panel_on_a_phone` fails now and then in a loaded full run (KeyError 'phone').
  - `CachedIndex._listed` is kept per process and keyed by the grid alone, not by the data folder: a test that lists
    one grid in two data folders must clear it.
  - A tile lock taken inside another (`sources/indexes/metalink.py` and `zipdir.py`, the directory's or table's lock
    inside a tile's) can make a search wait on itself when both names hash to one lock file (1 in 4096); Ontario's
    and Shizuoka's own nested locks were removed in the batch.
- **Hugging Face for the Slovak tiles** (parked 2026-11-15: the project's data server serves them; Hugging Face stays possible as a second base, the specification's section 13): dataset repository or Storage Bucket (FABDEM's mirror is a bucket); the docs disagree on a soft cap per public repository (300 GB or 1 TB) and on limits for anonymous downloads; check before uploading (134 GB at 1 m as cut, 2 × 12 826 files plus two indexes; about 530 GB with the 0.5 m cycle).
- **geoportal.gov.pl sheet files instead of WCS** (done 2026-10-25, `SheetTiles`: newest sheet of 0.5–1 m per godło, cached as GeoTIFF, working grid aligned to the sheet pixels, offline from the cached sheets; the Polish regression tests now take 3 min instead of 15). Findings: the EVRF2007 NMT index covers all of Poland (63 465 sheets 1:5000 of ≤ 1 m in PL-1992, plus PL-2000 sheets in some cities), the NMPT about 85% (53 846, all laser scans, `.asc`); the newest NMT sheet is `.asc` for 94% of the sheets, `.xyz.zip` for most others; in 56% of the sheets it is labelled "aerial photos", but in a sample these held the values of the earlier laser scan (4 of 5 identical, 1 within ±3 cm). Before: the EVRF2007 WCS spends 30–50 s generating each 2 km ASCII tile (75 MB, 55 s in all; four parallel requests take as long as one), while the sheet files linked from the WFS indexes (`url_do_pobrania` on `opendata.geoportal.gov.pl`) download at about 17 MB/s: a 1 m NMT sheet of about 2.3×2.3 km (37 MB) in 2 s, roughly 30× faster per km². It is also the download path the geoportal pages describe, and the cache would then match the units GUGiK updates (sheet, year, `nr_zglosz`). To check first: whether the EVRF2007 indexes cover all of Poland with 1 m sheets, the sheet formats (`.asc`, `.xyz.zip`, `.zip`), the NMPT sheets, and choosing between sheets of different years and sources (laser scan vs aerial photos). The geoportal pages give no limits for parallel requests; technical contact: service.desk@gugik.gov.pl.
- **geoportal.gov.pl height system** (done 2026-10-24: switched to EVRF2007 at native resolution, averaged locally, Polish tests re-baselined; the server's own downsampling left most of the Tatras empty at 5 m): the sources used the KRON86 coverages (`DTM_PL-KRON86-NH_TIFF`, `DSM_PL-KRON86-NH`), whose sheet indexes end in 2019. The WCS also has `DTM_PL-EVRF2007-NH` (ASCII grid only) and `DSM_PL-EVRF2007-NH`. Checked on 2026-10-24 by comparing 200×200 m windows of both coverages with the sheet files (difference of differences, so the resampling of the WCS cancels out): the difference between the two coverages equals the difference between the newest KRON86 and the newest EVRF2007 sheet (residual median 0.00 m, p5–p95 about ±0.2 m) at Żabi Koń (2013 vs 2023), Kasprowy (2012 vs 2025), Sokoliki (2012 vs 2025) and Gdańsk (2018 vs 2024); in Warsaw the EVRF2007 coverage matches the 2025 sheet within ±0.1 m. So **the KRON86 coverage holds surveys up to 2019 and the EVRF2007 one the newest**, 5–13 years newer in these places. Before step 2: switch NMT and NMPT to EVRF2007 (NMT only as ASCII grid: `fmt="image/x-aaigrid"`) and re-baseline the Polish regression tests. To watch: some newest sheets come from aerial photos, not laser scanning (Sokoliki 2025); at Żabi Koń the 2024 "aerial photo" sheet holds exactly the values of the 2023 laser scan.
**Before going public**
- **Data licences** (checked 2026-10-24; FABDEM, Copernicus and NASADEM 2026-10-27). Done 2026-10-27 (`public-licences`): `sources.Credit` per source and per filling layer (water mask, FABDEM, Copernicus) and for OSM; every run records the credits of the data it used (`run.json` `attribution`, `data[].credit`), shows them in the run panel and the map's attribution line and writes `ATTRIBUTION.txt`. Orthophotos keep their own attribution in the map (licences not recorded yet).
  - FABDEM V1-2: CC BY-NC-SA 4.0. The [data.bris.ac.uk record](https://data.bris.ac.uk/data/dataset/s5hqmjcdj8yo2ibzi9b4ew3sn) says so in its description, ships the CC BY-NC-SA 4.0 text as `license.txt`, and its `readme.txt` (also in the Hugging Face mirror) explains it: no commercial use, adaptations under the same licence, plus the Copernicus notice and disclaimer. Only the record's licence field (a CKAN choice) says "Non-Commercial Government Licence for public sector information"; both are non-commercial. Commercial use: fabdem@fathom.global.
  - Copernicus DEM GLO-30 (and its water body mask): [licence](https://docs.sentinel-hub.com/api/latest/static/files/data/dem/resources/license/License-COPDEM-30.pdf) free for any use; adapted data needs the notice "produced using Copernicus WorldDEM-30 © DLR e.V. 2010-2014 and © Airbus Defence and Space GmbH 2014-2018 provided under COPERNICUS by the European Union and ESA; all rights reserved" and the liability disclaimer (Art. 6).
  - NASADEM: NASA open data without restriction (EOSDIS data use policy); citation NASA JPL (2020), doi:10.5067/MEaSUREs/NASADEM/NASADEM_HGT.001; OpenTopography asks to be acknowledged.
  - OpenTopography API keys (checked 2026-10-29): one user, one key; users may not share their keys or make them public, nor embed a key in an application or service that lets third parties bypass that rule. Locally every user brings their own key (`--opentopo-key`, `OPENTOPOGRAPHY_API_KEY`; none is built in, the demo key is not used). On the public site the server's key is the operator's own: `nasadem` is an administrator-only source (`web.ADMIN_SOURCES`, refused with 400 for others), `auto` never picks it, profiles of a run from it are computed for administrators only (`web.profile_problem`: a demo run could otherwise make the server download a tile with the key), and the key is the worker's Docker secret only, never in results, logs or error messages. Decided (the user, 2026-10-29): keep it so. To watch: with more than one account in `FINDALINE_ADMINS` the key would serve several people; then limit NASADEM to the key's owner or leave `opentopography_api_key` empty. Demo runs from NASADEM show derived lines only (NASADEM itself is open data), but are better avoided.
  - Malta 2018: the INSPIRE records say no conditions on access and use, and the data portal lists it as a High Value Dataset (Regulation 2023/138, which requires CC BY 4.0 or more permissive). Malta 2012: the MSDI records were reported as CC BY-NC-ND 4.0, the INSPIRE ones as no conditions; unresolved.
  - IGN: CC BY 4.0 (Orden FOM/2807/2015), attribution with product, date and "CC BY 4.0".
  - swisstopo: open government data, free use including commercial, "© swisstopo" required; the download service asks for no bulk bot traffic (backoff with jitter, few detailed orthophoto tiles).
  - GUGiK: free for any use; the source must be stated (geoportal terms § 3.2).
  - ÚGKK SR (Slovakia, ALS models and ZBGIS orthophoto): CC BY 4.0, author ÚGKK SR (the licence PDF in the ZIPs; the WMS capabilities say the same).
  - OSM: ODbL, attribution.
  - Esri World Imagery: Esri Master License Agreement; the layer is not meant for offline tile export (there is a separate "for Export" layer), so it stays online only.
- **FABDEM licence** (settled 2026-10-27): CC BY-NC-SA 4.0 for V1-2 (see above); the description of `europe` says so. For a public site: non-commercial only, the credit and licence shown with every result made from it (run panel, map, `ATTRIBUTION.txt`), and those results shared under the same licence.
- **Tile policies for a public site, to check**: Esri World Imagery (terms of use for a public, non-commercial web app, attribution, request volume) and the OSM tile servers (tile usage policy: valid `Referer`/User-Agent, no heavy use, attribution; possibly another tile provider).
- **Public services:** the public Nominatim and Overpass instances forbid heavy use. Decided for stage 4: the Nominatim cache, shared rate limiters (section 6), Geofabrik extracts instead of Overpass on the server; own instances deferred (see "Stage 4", Deferred).
- **Accounts** (stage 4): decided 2026-10-27 (OAuth with admin approval, see Decisions).

## Resampling to the working resolution (measured 2026-10-26)
- **What is cached**: only the data as the services deliver it (Polish sheets at 1 m, Malta tiles at `fetch_res` 1 m, Spain at 5 m, swisstopo files at 0.5 and 2 m); the same files serve every working resolution. The two fixed conversions on download (MDS05's 5.0045 m grid to 5 m, Malta 2018 served at 1 m by the WCS) do not depend on the chosen resolution. Bringing the data onto the working grid happens in every search, into `work/<id>/` (`nmt.npy`, `nmpt.npy`, masks), deleted when the search ends.
- **Updates**: `cache update` / `--update` replaces source files only, so nothing derived needs to be invalidated; the next search builds its mosaics from the new files. Saved runs record the files they used (`run.json`), and `cache status` lists the runs whose files changed since (by their checksums; runs made before the data record by fetch times, marked approximate); they are not recomputed automatically.
- **Cost** (cached data, numba warm, one process; time of `build_mosaic`, split into tiles copied onto the grid and tiles resampled):

  | Search | Without downloads | Resampling | Share |
  | --- | --- | --- | --- |
  | Żabi Koń r 1 km, 1 m (default) | 1.7 s | 0.04 s (water mask only) | 2.5% |
  | Żabi Koń r 1 km, 2 m | 0.8 s | 0.28 s | 35% |
  | Będkowska r 1 km, 1 m (R4) | 1.3 s | 0.04 s | 3% |
  | Lauterbrunnen r 400 m, 1 m (R20) | 1.3 s | 0.17 s | 13% |
  | Lauterbrunnen r 400 m, 2 m (R19) | 0.3 s | 0.09 s | 24% |
  | Dingli r 1 km, 1 m (sea filling) | 16.3 s | 0.04 s | 0.2% |
  | Montserrat r 1 km, 5 m (R9) | 17.2 s | 0.01 s | 0% |
  | R1 circle as an area in 600 m tiles, 1 m (R14) | 7.7 s | 0.45 s (water mask) | 6% |

  At the default 1 m the Polish and Maltese data is already on the grid and only copied; Switzerland averages its 0.5 m files (13%). At 2 m the share is larger only because the whole search takes under a second. The start of the process and the imports (a few seconds) are not counted, so the share of the time a user waits is smaller still.
- **Decided**: no cache of resampled tiles: it would save at most a few tenths of a second per search.
- **Possible optimisation for large areas**: in an area computed in tiles (R14) building the mosaics takes about a third of the time (2.1 s of 7.7 s), all of it copying: every tile, with its overlap, reads the same sheets again.
- **To evaluate: cubic as the method for every reprojected layer at about the grid's pixel size** (the user, 2026-11-26: "save a roadmap point to evalute global change"). Today data reprojected at 0.75 to 1.1 of the grid's pixel go bilinearly, and a neighbour's data at a border by nearest (2026-11-05). For the USA's lidar files of 0.75 to 1.0 m that are not on the 1 m grid the user chose cubic, for those files only; [resampling.md](resampling.md) holds the comparisons behind it (on simulated surveys bilinear finds the fewest true spots at every size, cubic finds more with no false spot from 0.91 m up, nearest finds the most and invents when the survey's lattice is turned). Before any change of the general rule: (1) which sources and pinned results it moves: the regression set run with the change, the list shown to the user; (2) the border rule: the border study of 2026-11-05 run again with cubic beside nearest (on real data nearest was the closest to the neighbour's own grid); (3) GDAL's widened kernel for data finer than the grid (the warp options `XSCALE` and `YSCALE`): it matters at 0.76 of the pixel, not at 1.0; (4) one check on real lidar finer than 1 m, since every survey of the comparison was 1 m data resampled. Not planned; no place in the order yet.

## Very large areas (measured 2026-10-26, Switzerland)
- **What happened**: the first tile (8 km core, 1 m) of a search over Switzerland gave 12.49 million lines in 79 529 spots (about 157 lines per spot). The worker held about 18.6 GB, grouping took 7 min 18 s, and then the tile file (`tiles/<k>.pkl.gz`, 836 MB) was written for about 11 minutes on one core with no progress at all: gzip at level 9. On a tile of Gozo (690 000 lines, 141 MB pickled) level 1 gives 53 MB in 1.6 s, level 6 44 MB in 4.6 s, level 9 42 MB in 37.7 s; reading takes about 0.35 s at every level, pickling 1.7 s. Threads would not help much: pickling holds the GIL, and at level 1 compressing takes about as long as pickling.
- **Done**: tile files at level 1, pickled in chunks of 100 000 lines with progress for saving and loading; the step shown while a tile is saved or loaded; step 5 counts lines instead of files (`lines.csv`, `lines.geojson`, `data.js`, `lines.js` are written in chunks, with the same text as before).
- **Still open: the size of the results.** Per line (Gozo, 237 040 lines): `lines.csv` 140 B, `lines.geojson` 610 B, `lines.js` 154 B, `data.js` about 195 B, plus about 2.4 KB per profile of a representative. All lines of that one Swiss tile: about 14 GB of results; only the representatives: about 270 MB. A `data.js` of gigabytes is beyond what a browser can parse (V8 strings end at about 0.5–1 GB), so the map of such a run does not open. Saving also builds every row in memory (tens of GB for millions of lines).
- **Options**:
  - (a) **Lines as numpy columns** (done 2026-10-31, `helpers.LineTable`, `mapping.Groups`; files the same byte for byte) instead of one dict per line (about 100 B instead of about 1.5 KB per line): lowers the peak of a tile and makes tile files fast. Care needed: the order of `group_lines` must stay that of `groupLines` (ties included: a stable `np.lexsort`), `round` of Python and `np.round` differ (convert with `tolist()` before rounding, as the profiles do), `None` of `clearance_nmpt` becomes NaN and must be written back as `None`, profiles are kept apart (index → profile).
  - (b) **Only the representatives saved** above a number of lines, each with its group size and the ranges of length and clearance. Lost in the map: grouping again with another distance or order, filters applied before grouping, the thin variants, the view without groups; at tile borders the greedy grouping needs a band of all lines, or groups there may differ a little from one grid (R14 would need a new definition).
  - (c) **A viewer served by the app for large runs**: all lines stay in a compact file on disk; the page asks for the lines in view, variants, profiles (`/api/profile` exists) and exports when needed. Grouping of the visible part only is quick but may differ at the edges of the view from grouping the whole run; groups for the run's own distance would be computed once when saving. This reverses, for large runs only, the decision that the viewer works from `file://` for the command line too (small runs keep the static `data.js`), and frees such runs from keeping `grouping.ts` in step with Python.
- **Proposed order**: (a) first, as the base of both; then (c); (b) only if (c) is dropped.
- **The VPS's worker killed for memory (2026-10-31)**: a drawn area in Utah (41 km², 3DEP 1 m, 10 tiles of 1.0-1.5 million lines) reached the worker's 8 GiB at 2.6 million lines of earlier tiles and 1.1 million of the next one (lines_max was 3 million, checked only after a tile was loaded). Measured: a line of step 4 about 2.6 KB at the peak, one held between tiles 1.8 KB. Done: the limit counts the earlier tiles' lines before step 4, one memory model of a search (`search.memory_needed`: 100 B per pixel of the grids, 2.5 KB per line) refuses lines that would not fit into the memory free at the start and warns at the worker's start, the public `lines_max` lowered to 1.5 million. (a) was done the same day on `perf-concurrency` (lines as numpy columns, `helpers.LineTable`, the files written chunk by chunk from them): `LINE_BYTES` 2.5 KB → 500 B (measured 421 B at the peak of step 4, 236 B held, 382 B in step 5, where a dict per line had taken 3.1 KB); a circle's profiles of every line are counted apart (about 19 KB each at 1 m, `PROFILE_POINT_BYTES`). The memory-admitted compute slots of `perf-concurrency` (docs/performance.md there) should take a job's need from `memory_needed` too. Measured again 2026-11-01 (wave 4 of the line search, docs/performance.md): step 3 had reached the 500 B too (the pairs and lines copied where they were joined and sorted) and now holds about 195 B, step 4's peak is the grouping (439 B), so `LINE_BYTES` 500 has a margin; F7 stops a search at `lines_max` or the memory budget as soon as it is over it, before the table of all its lines is built. After wave 5 (the same day): the grouping's cell index as arrays and its loop in numba, step 5's rows ordered part by part in chunks of 1 000 lines, a tiled search's lines joined column by column (`concat` had held them twice, unseen by the model) and the pixel columns dropped after step 4's profiles; the largest peak is step 4's profiles (R9's 389 B), `LINE_BYTES` 450 B.
- **Done meanwhile (2026-10-27)**: limits in the search that keep only prominent lines (next section), so a mountain area need not produce millions of lines; (a)-(c) stay open for searches without them.
- **Opening runs of hundreds of thousands of lines (done 2026-10-29)**. Filtering and grouping happen in the browser (filters before grouping, so a filter changes the groups and their representatives); a page holding only the representatives (the idea of loading a group's lines when it is clicked) would give that up, so it belongs to (b)/(c), for runs of millions. Measured on Gozo (695 142 lines, 4243 spots, `data.js` 120 MB, Node 20) before → after: grouping 2.9 s → 0.6-0.8 s, the model built 3.6 → 1.3 s, a filter changed 3.8 → 0.9 s, the grouping distance changed 5.4 → 0.9 s, a favourite marked 3.6 s → 40 ms, a spot selected 170 ms → 0; in headless Edge `map.html` from disk is drawn after 1.8 s instead of 3.0 s. How: `groupLines` works on indices and typed arrays (a hash table of linked lists for the cells, grouped lines leaving them; the same groups, checked against the old code for five distances and orders on these lines); `ResultModel` groups again only when the filters, the grouping or the runs shown change (favourites and choices are sets of line objects, `groupOf` compares objects, the filters' ranges of the values are kept), and so do the old map's counts and ranges. **Decided against**: `data.js` as `JSON.parse("...")`: scanning the string literal costs as much as the object literal on a first load (1.19 s vs 1.16 s; only a cached script parses faster); a Web Worker (no shorter total, no worker from `file://`); groups saved by Python (after the faster grouping only ~0.7 s to gain, for a new column). Still open for larger runs: parsing (~1.3 s) and memory (~1.1 GB of heap for these lines), which only (a)-(c) or a column format solve.
- **Tiles of a large area in parallel processes: deferred (2026-10-31)**, docs/performance.md ("Recommendation 4 deferred"): a public tile's grids fill a compute slot's memory, smaller tiles cost more work in their overlaps, and with a full queue the other slots use the cores already.
- **Step 1 once per area (2026-11-04, branch `perf-r4-step1`)**, docs/performance.md ("Done, wave 4" of round 3): a tiled search's step 1 (the mosaics, the sea mask, the filling, the obstacles, the statistics) ran per tile on the tile's grid with its overlap, 2.5-38 pixels per pixel of the area. It runs once on the whole grid now, in strips of rows of about 4 Mpx with memory-mapped grids and one int32 labels array, each tile copying its window for steps 2-4; an area's gap offsets, lake levels and border gaps are the area's, as a search of one grid gives them (the Tatras' Slovak border fill changed by up to a metre on its side: one ring median per border gap instead of one per tile's piece; R14 and R16 re-baselined). The Gozo coast 48 → 37-39 s with 5 km tiles and 60 → 48 s with the VPS's tiles, R16 13 → 9 s, R14 10 → 4 s, a Tatras area 102 → 75 s; step 1 about 23 B per pixel of the area of RSS (mostly reclaimable mapped pages) and 27 B/px of disk, plus a tile's copies. Open: whether the tiles may grow now that step 1 costs nothing per tile (`PIXEL_BYTES` for steps 2-3 is unchanged), an offset per border gap that follows a trend along a long border, and 4b (the tiles in parallel, next round).
- **The line search's own speed (2026-11-01)**, docs/performance.md ("Order of elimination"): measured on 15 searches, the order of the tests within a pair and of the pixels was close to optimal; the time went to visiting partners that cannot pass, the repeated writing pass and the rings' reads in closed sectors. Done on `line-kernels` with the same lines, order and counters (but "Candidate pairs", see docs/monitoring.md): F1, F2a/F2b/N1/N3, F8a/F5a, N4 and F6 for lines of 130-1024 px; then F1′ (one pass with a buffer per anchor) and the profiles of a search as numpy arrays computed in parallel (R9 11.8 → 5.2 s, its peak 818 → 408 MB). Measured and left out: L (the partners' data in cell order, 3-11 % of the pair search). Then (wave 4, branch `lines-memory`): steps 3 and 4 hold one copy of the pairs and lines (step 3 about 195 B a line instead of 500; swiss-long's step 3 peak 1087 → 697 MB), `LINE_BYTES` measured again (500 kept, now 14 % over the largest peak, `mapping.group_lines`), and F7 (the evaluation stops as soon as the lines are over `lines_max` or the memory budget, also for users without limits: "more than N lines"; `FINDALINE_LIMIT_LINES_EARLY_STOP`, on by default). Then (wave 5, branches `group-memory` and `save-memory`): `group_lines`' cell index as arrays and its loop in numba (`grouping.py`; swiss-long's grouping 17.7 → 0.75 s, 380 → 267 B a line), step 5 and the join of a tiled search's lines (step 5 about 5 MiB above its lines instead of 60-100 MiB, the join 560 → 319 B a line), `LINE_BYTES` 500 → 450 B. Then (wave 4 of round 3, 2026-11-03, branch `perf-r4-pairs`): F8c (the cells outside the anchor's open sectors or without a partner open towards it, and per partner the anchor's largest ring and the partner's open sectors, skipped before the candidates are counted; every result byte for byte, the pair search 17-52 % faster, "Candidate pairs" 20-49 % of before); the order of lines over 1024 px and `_evaluate` measured and left (under the noise; memory-bound). Open: the representatives' profiles counted apart from `LINE_BYTES` (they weigh more per line in small groups: R9's 22 lines per group 389 B at the peak, the larger searches' 158-167 about 310 B).
- **Next steps for large runs, in this order** (proposed 2026-10-29, not started):
  - **Browser cache of a run's files** (small): a saved run's `data.js`/`lines.js` never change, so `web.RunFiles` could send `Cache-Control: private, max-age=...` (ETag is sent already, so a revalidation is a 304), and a run opened again is not downloaded again (120 MB, ~29 MB gzipped, for Gozo; nginx compresses it anew at every open). Precompressed files would need the app to serve them: nginx's `gzip_static` does not apply to proxied responses.
  - **Columns instead of a row per line** (large): `data.js`/`lines.js` as one array per value (or `Float64Array`s from base64), `toLine` and the model reading columns: parsing and memory several times smaller (about 1.1 GB of heap → a few hundred MB), but a new format for everything that reads the rows (`types.ts`, other runs, favourites' keys, the tests), with old runs still read as rows.
  - **Only the representatives in the page, a group's lines when it is opened** (large; the user's idea): (b)/(c) above, for runs of millions of lines; filters then act on whole groups (each with the ranges of its members) or move to the server.

## Country layer (pilot: Slovakia, started 2026-11-02, branch `country-precompute`)
The user's idea (2026-11-01): search whole countries offline in fixed tiles, keep only the counts of lines and spots per cell (no line positions or profiles), sum the cells into coarser levels and show them as a filterable layer of the map. The feasibility report is docs/country-precompute.md (data, download and computing time of Poland, Switzerland and Utah, legality, effort); the pilot's design is docs/country-precompute/contract.md. The branch stays out of `main` until the idea is finished (then one squash commit, its commits under `history/country-precompute`).
- **Decided 2026-11-02 (the user)**:
  - Slovakia first: the whole national ALS is on the local mirror, so nothing is downloaded but the Copernicus water mask.
  - Bands, each on its own grid, searched with the band's lengths:
    - S 30-300 m at 1 m, formula, anchors of 60°;
    - M 300-1000 m at 2 m, sag, 60°. Its top was moved from 2000 to 1000 m (the user's proposal): in steep terrain 45-82 % of M's lines are 1-2 km, and those cost about twice as much per line at 2 m as at 5 m;
    - L 1000-5000 m at 5 m, sag, 45°;
    - a control band M2 (1000-2000 m at 2 m, 60°) is counted to measure what L's coarser grid loses (`country compare`).
  - Rig: Silk 99 (41.0 g/m, 2.1 %), with a pretension T(L) growing with the span (300 m 2.5 kN, 1.5 km 6 kN, 5 km 15 kN).
  - A spot is a pair of 50 m anchor clusters. The cube keeps 7 dimensions: length, prominence of the weaker anchor, wall angle of the steeper, clearance, webbing height, over trees, over water. Its cells are 1 km squares of the country's CRS, with levels of 2, 4 and 8 km.
  - The layer lives in the local app (page `#layer`, the local user and administrators).
  - A run resumes per tile. SQLite holds only the manifest; the counts are numpy files.
  - **The pilot runs without the surface model**: C: had 107 GB free, and copying the mirror into `cache/` takes 134 GB (DMR 61, DMP 73). Hard links of the mirror's files were offered and declined. The trees dimension stays in the cube, empty for Slovakia.
- **The Highline Explorer (done 2026-11-04, branch `layer-explorer`)**: `#layer` browses every country's cube at once (docs/country-precompute/contract.md, section 5, "The page as built"):
  - the filters on the left;
  - the histograms of the view on the right: the length bins and four small ones, each counted under the other filters, a click setting the filter (`/api/countries/<id>/histogram`);
  - every filter and the view in the hash;
  - the level chosen by the client with hysteresis;
  - the world view: below 2000 m per pixel the countries' outlines filled by their total per km² (`/outline`).
- **The layer's look (settled 2026-11-04, the user on mock-ups)**:
  - sharp 1 km squares, with a colour scale fitted to the view: four log10 breaks between the 2nd and 98th percentile of a padded box's cells, kept while the view stays inside that box, eased over 0.5 s at a refit;
  - "Fixed classes" as the alternative;
  - tried on mock-ups and not taken: a blur of the whole layer or of the cells' joins, leaflet.heat, hexagons (H3, d3-hexbin).
- **Round 4 of the performance work (2026-11-04)**: the pilot's runs profiled and three stages planned (docs/performance.md, "Round 4"): stage 1 the heavy tiles' threads, all bands in one run, the border gaps once and none inside the outline; stage 2 step 1 in strips per tile (the memory per worker) and an averaged mirror for the coarse bands; stage 3 the weights of a first band from the relief, "other" measured, step 1 per group of tiles. Stages 1 and 2 done (2026-11-04: "Done, stage 1" and "Done, stage 2" there), of stage 3 the weights of a first band from the relief, one core per light tile with no worker cap, what "other" holds, with a tile's grids kept from the disk, and the anchors' values left to a tile's first line (2026-11-05, "Done, stage 3": also how to fit the workers to a country's relief and to a computer): Slovakia's S band 45.6 → 18.6 min and M2 46.8 → 30.4 with the counts byte for byte, what a band writes to the disks 685 → 4 GB in S, a tile's private bytes at most 3.75 → 0.99 GiB in M2 (most of that OpenBLAS's reservations), the L band counted again on the averaged 5 m tiles.
- **Round 5 of the performance work (2026-11-07/08)**: stage 1 measured without code (docs/performance.md, "Round 5"): the first run of all four bands took 64.7 min, its tail one tile of 4.1 min, so the heaviest core is not split; 16 workers are no faster than 12 on this PC; the surface model costs sk-sulov 1.30× the tile seconds, all in step 1; the counter is 1.7 % of the tile seconds; a country on the network share Z: is not bound by the link at 12 workers. Stage 2, five branches that keep every count byte for byte:
  - the workers' OpenMP threads no longer spin (`OMP_WAIT_POLICY=PASSIVE`);
  - prominence and drop of the lines' anchors only, and the ladder of end zones in the count (the superset's two values per line, ready for cube v2);
  - a dry tile's water mask without its reprojection, and a border tile's gap filling;
  - the stitching without GDAL's mask and straight into the mosaic;
  - a pair buffer of 8192 per anchor in the count, the numpy around `evaluate_lines` on a thread pool, and one listing per folder in the prefetch's prune;
  - all four bands in one run with the five together: 64.7 → 52.5 min, 11.93 → 9.33 tile hours and 22.27 → 16.20 CPU hours, every count the same; its tail still one tile, M2's Tatras tile alone for 3.9 min.
- **Next for the layer (stage 3 of round 5, the recount bundle)**: Slovakia counted once more with all of it in one `countcube.VERSION`. Done 2026-11-10/12: Slovakia counted with the `lead` profile on cube v2 (docs/performance.md, "Round 5", "The recount: two profiles of Slovakia" and "The border recount: partners by territory"); its tiles and cube are in the scratch data folder `C:\fal-data\lead`, not yet in the user's `countries/slovakia` (the user's to decide):
  - cube v2 (branch `cube-v2`: the eight new parameters, the lines across borders, the global lattice; docs/country-precompute/contract.md, section 6); done: waves A to C (f9ab017, d5a6d7d, 509046b, a0b682e, 2026-11-07/08) and the partners by territory (0e082e4, 2026-11-12), tag `history/cube-v2`;
  - step 1 per group of tiles (B3): measured on 2026-11-08 and not taken (slower on S, no gain on M2): docs/performance.md, round 5, "B3: step 1 per group of tiles (measured, not taken)";
  - the surface model (`nmpt: mark`, the DMP copied into the cache first); done: counted in both profiles' runs;
  - the superset (`options.end_zone` 5, `options.anchor_lift` 2; the count already keeps `lift_needed` and `lift_no_zone`); done: counted in both profiles' runs;
  - the band study's profile of bands; done: two profiles counted on all of Slovakia, the user chose the `lead` profile on 2026-11-12 (`country.PROFILE`, 5dcab11; see Decisions).
- **Slovakia's cube and the border changes**: its tiles were counted before a neighbour's data at the grid's own resolution were reprojected by nearest (e0c4c5b) and before the border boxes (41377c2), and `config_hash` sees neither. Main's code still counts every one of its tiles the same: W1, every band run of round 5 on d466347 and the all-bands run on the five squashes matched the user's tiles, border tiles included. No border gap inside Slovakia's outline reaches a neighbour's data: the worker logs show the border-gap stages and no attempt to fetch a neighbour's tiles, so the runs' dead proxy played no part. The land beyond the outline comes from FABDEM, outside the footprint. Both changes reach the counts of a country whose own data stop short of its border.
- **New parameters in the cube (the user's decision, 2026-11-05)**: a parameter of the search goes into the cube when the count needs no extra computing for it (docs/country-precompute.md, section 6.3, with the measured costs). That is eight more with the next count of every tile: metres over water, the heights of both anchors, the mean height of the webbing, the stronger anchor's prominence, the drop, the share of the line high above the terrain and the height difference of the anchors; and the clearance over trees as a value where a surface model is used. It needs a key of two int64 and a new `countcube.VERSION`, so it goes with the band study's recount. Done in cube v2 (f9ab017, `countcube.VERSION` 2; word B's edges 2fa987c, the user's choice of 2026-11-08) and counted with Slovakia's recount.
- **When the line-volume task's rules land** (the decisions of 2026-11-12, see Decisions): the resolved search parameters go into the country's config hash (`country.form_params` pins 14 search fields today, so a changed default would change counts under an unchanged hash; not before then, as it would send every tile of `C:\fal-data\lead` back to pending); the cube's identity of a line and of a spot (`spot_ids`: 1.5″ clusters today) aligned with the app's; a full recount (cheaper where the anchors are thinned); a new field (word B has 30 free bits) only with a new `countcube.VERSION`; rules that need neighbouring lines do not fit the count mode (no table of lines, tile-independent results).
- **Open**:
  - **T(L) as an option of the app's search** (the user, 2026-11-02): a field of `params.py` (span:kN points), `sag.TensionTable` (done for the country layer), `viewer/src/sag.ts` (the same solver: Python and the browser must match to 1e-6 m), the form, README. The profiles of `/api/profile` and the map's sag line follow it.
  - **Lines across a border**: only lines with both anchors in the country are counted, so a line with an anchor on each side is lost by both countries. Measured on 2026-11-05 (`tools/border_study.py`; tables and pictures in local/border-study-2026-11-05/): the layer's bands over a box across the Polish-Slovak border, on the Slovak data and grid with the Polish side from geoportal.gov.pl (the neighbour fill), the lines whose first anchor lies in the box by the countries of their anchors.
    - *Tatras* (182 km², the border on the main ridge): 29.1 M of 1.06 G lines (2.7 %) and 135 k of 2.04 M spots (6.6 %) cross it, almost all of 1-5 km (3-5 km: 18 %; under 1 km: 0.1 %). *Pieniny* (55 km², the border on the Dunajec in its gorge): 51 % of the lines and 55 % of the spots, less certain: 15 % of the Polish side's pixels came from the fallback FABDEM and Copernicus (the Tatras': none).
    - The run's lines with both anchors in Slovakia equal Slovakia's cube in every cell away from the box's edge; the Polish data and grid (EPSG:2180) find the same lines across (300-1000 m: 251 k against 252 k; spots matched 98 % and 89 %).
    - *Slovakia*: 37 M lines (3.1 % of its cube) and 0.19 M spots (5.3 %) lost at the Polish border (32.6 M measured, the rest the Western Tatras' ridge at the Tatras' ratio); next to nothing at the other borders (the cube's lines within reach of a border: Poland 423 M, Hungary 0.75 M, Czechia, Austria and Ukraine under 0.05 M together).
    - Nominatim's outlines of Slovakia and its five neighbours share their borders exactly (median 0 m, no overlap); one stored simplified (over `osm.MAX_ANSWER_BYTES`) would not.
    - Done on 2026-11-05, without counting anything again: the explorer never adds a study area to a country (`study` in `cube.json`, `activeCubes`; `country run` names overlaps); outlines as a partition (never simplified, less the countries set up before: `_partition`); border cells clipped to the outline with their true km² (`Cube.cut`).
    - Decided on 2026-11-05 (docs/country-precompute/contract.md, section 6: the contract of cube v2, code after the band study is in `main`): lines across a border counted on both sides, each as owned (its first anchor by lon/lat in the country) or the partner's, the layer showing the partner's set only while the partner has no cube; one global lattice of 30″ cells for every cube (lon/lat: square on the map at every latitude, the density per true km² since R5; an equal-area CRS per continent and a DGGS library were analysed and not taken); one layer profile fixed after the band study; a common computing CRS of a region rejected (resampling every pixel: the SK and PL grids differ by 2-11 % of the cross-border spots, the half-pixel pitfall). All of it with the cube's new parameters in one `countcube.VERSION` and one recount. Before the code of R3, the resampling of the partner's data is measured (bilinear, nearest, cubic, against the partner's grid as the reference) at places the user picks: the Elbe Sandstone (DE-CZ: 1 m against 2 m, a rotation of 1-2°), the Wetterstein or the Untersberg (DE-AT: a half-pixel offset, hardly any rotation), the Zillertal ridge (AT-IT: a 2.5 m partner), Trient (CH-FR: 0.5 m against 1 m, a rotation of about 3°); in reserve the Karawanks (SI-AT), the Krkonoše (PL-CZ) and Gavarnie (FR-ES, a 5 m partner, the L band only).
    - Measured on 2026-11-05 (tag `history/partner-resampling`; docs/performance.md, "The resampling of a neighbour's data"; the runs in local/partner-resampling-2026-11-05/) at the Tatras, the Wetterstein and the Elbe Sandstone: for data finer than the grid (the M band against 1 m sources) the mosaic's own choice, the average, finds 99.2-99.7 % of the spots the neighbour's own grid finds and no method is better by more than 0.5 points; at the same resolution (the S band) its own choice, bilinear, loses 25-42 % of the neighbour's lines and 4-11 % of its spots, cubic recovers about half, nearest finds 98.3-99.5 % of the spots; the lines across the border hardly depend on the method. Decided by the user and built the same day: a neighbour's data at the grid's own resolution are reprojected by nearest (`filling.NEIGHBOUR_SAME_RESOLUTION`; every search at such a border, the regression tests re-baselined), coarser data bilinearly as before (the Zillertal ridge, South Tyrol's 2.5 m data on Austria's grid: nearest makes a wall of every step between two coarse pixels, 73 867 lines on the 1 m grid where the data's own grid finds 28); Slovakia's averaged 2 m and 5 m tiles go only to a grid of their own CRS (on Poland's 2 m grid they were reprojected bilinearly on top: 12 % of the Slovak side's spots lost, 4 % with the 1 m tiles); the owner's own pixels beyond the outline count as partner anchors in the contract (every S line across the border in the Tatras ends on them). The rough boxes of the neighbours that stopped short of their borders (`tools/border_study.py boxes`: 17 of 108 declared directions under 95 %, Czechia's 20-42 %: the Saxon grid got 30 m data at Hřensko) were done on 2026-11-06 for every search: `Source.border_boxes`, a second set of boxes for the neighbour fill only (the offline boxes keep off a neighbour's land on purpose), for Czechia, Scotland, Rhineland-Palatinate, Saarland, Schleswig-Holstein, Denmark, Norway, Slovenia, British Columbia and Nunavut; every declared direction is at 98 % or more (two of the 17 were the measure's: the USA's outline held Alaska). At Hřensko the Saxon grid's Czech side now comes from ČÚZK's 2 m model (a third more anchors, the same lines).
    - Built in cube v2 (wave B d5a6d7d, wave C 509046b, tag `history/cube-v2`) and labelled by territory since 0e082e4 (2026-11-12: a line across a border names the declared neighbour in whose territory its far anchor lies); Slovakia's recounted cube holds 12 824 257 owned and 51 222 409 partner lines across its borders (docs/performance.md, "Round 5", "The border recount: partners by territory").
  - **The surface model in the cube**: decided for the recount bundle (the user, 2026-11-07), with `--nmpt mark` once the DMP is in the cache (the obstacle rule is settled: A2 on the averaged surface, 2026-11-04). Its cost on sk-sulov's four layer bands: 1.30× the tile seconds and 1.18× the CPU seconds, all in step 1; about 1.7× for Slovakia's S band, 1.3× for M and M2, 1.2× for L (*est.*, docs/performance.md, "Round 5"). Done: Slovakia's recount counted with `nmpt: mark` (round 5's wave 17).
  - **Many countries: the cubes' arrays memory-mapped in the web process** (a future improvement, not now: the user's decision of 2026-11-08). `countcube.Cube` reads a cube's arrays into memory when first used, since Windows refuses to replace a file a process has mapped and `country build` writes the next cube where the last one was; that cost little at cube v1 (Slovakia 12.9 MB), but cube v2 at the edges the user chose on 2026-11-08 holds about 775 MB of arrays for Slovakia alone (*est.*: the 58-tile sample's arrays, 91.9 MB at those edges against 1.53 MB as v1, scaled to the whole v1 cube, `local/country-perf-2026-11-07/stage3/A/sk-r2/`; about 340 MB at the working edges used until then; without the growth of the clearance over trees and of the two A-frame fields, which the sample did not hold) and Poland roughly five times that (*est.*), so the cubes of a few countries no longer fit the web process as plain arrays. The target then: the arrays mapped read-only, each build written into a new folder and swapped in by name (the web already takes a cube by its folder and mtime, `web.Countries`), the old folder removed once no process maps it; wave A's web check (`stage3/A/web-check*.json`) checked the answers on a v2 cube, not the time or memory of its reads, so those are measured first. A query engine (DuckDB) only if the queries grow. Measured on 2026-11-12 on the real v2 cube (wave 20: 4.877 GB of arrays for the `lead` profile): "The explorer's speed and memory on a real cube" below. **Done on branch `explorer-mmap` (2026-11-13, stage 2 of the explorer's speed; docs/performance.md, "The explorer's speed")**: each build writes its arrays into `cube/build-<UTC start>-<random>/` and `cube.json` last, naming it (`arrays`; never removed first, so the layer answers from the cube before during a build); `Cube` maps them read-only, a cube built before where it is (no `countcube.VERSION` change, no rebuild; code older than this does not find a new build's arrays: the server's code goes first, docs/deployment.md); `countcube.remove_stale` removes the earlier builds (the builder, and the web once it has dropped the old maps; what another process maps on Windows stays for the next attempt); `deploy/push-cube.sh` copies the named build. The lead cube with every level touched: 0.58 GB private instead of 5.13, the OS peak 0.63 instead of 5.15; in a container with the web service's 1 GB it answered the page and every row of lines_1 without an OOM kill (provisional, a Windows bind mount). Open: the cgroup's own figures in that container (Docker Desktop's VM is cgroup v1 here); the page's warm open, slower on the branch in four of five rounds and faster in one, within that afternoon's spread under load and not shown to be the mapping's (docs/performance.md): both best seen on the VPS or an idle PC.
  - **The server's cell guard** (`web.COUNTRY_CELLS_MAX`) counts the view clipped to the cube's bounds plus a degree (`Cube.box`), not to the bounds: a view mostly outside the country is refused sooner than its cells need. The page mirrors that rule (`layerState.requestCells`, 16000 with a margin); counting the box clipped to the bounds would let both ask more at once.
  - **The explorer's speed and memory on a real cube** (measured 2026-11-12, wave 20, under the shared lock: docs/performance.md, "Round 5", "The explorer on the v2 cube"): it works on both profiles' cubes, but a histogram took 4-9 s on every pan or zoom down to zoom 12, and the web process held 5.50 GB with every level of the `lead` cube loaded (9.20 GB the `user` cube's). **The user's decision of 2026-11-13: the lean code first, then memory-mapping.** Stage 1 done on branch `explorer-speed` (2026-11-13, docs/performance.md, "The explorer's speed"; provisional timings, shared lock): `Cube.histogram` and `Cube.cells` in plain numpy, in chunks, the same answers (a frozen oracle of today's code in the tests; 0 of 454 HTTP and 0 of 45 in-process answers on the real cube differ), the arrays held once, and a bound on the work in flight (`web.LayerSlots`: two computations at once, a request stopped between chunks when its client goes away); the page's first histogram 7.2 → 0.5 s, zoom 9 4.3 → 0.3 s, the server's OS peak 11.3 → 5.1 GB, a quick zoom +6 GB → +0.02 GB. A library compared first (DuckDB, Polars: slower single-threaded, a converted copy of each cube; numpy stays). Stage 2 done on branch `explorer-mmap` (2026-11-13): the arrays memory-mapped, each build in a folder of its own ("Many countries: the cubes' arrays memory-mapped" above); 0 of the 454 answers differ; private with every level touched 5.13 → 0.58 GB, the OS peak 5.15 → 0.63 GB, an array's first request 0.18-1.35 → 0.01-0.06 s; warm requests within 0-6 % in one process (provisional, shared lock). Next: the smaller row with the next cube version (key v3 of docs/country-precompute/contract.md, section 6).
  - **The page's readability on a real cube** (wave 20's pictures, `local/country-perf-2026-11-07/stage3/E/pictures/`): billions as "4.6 G", log-scale bars all at 85-100 % of their height, the tooltip's long numbers ("353,414,803 lines · 39,231,482 per km²"), most Tatras cells in the darkest class at zoom 10, the desktop map about 380 px wide between the 400 px and 620 px panels: a UI task, with mock-ups first. Step 3c's group C (2026-11-19, the user's picks on a mock-up: docs/DESIGN.md, choices 70 to 72) closed the map's width (575 px between panels of 340 and 485); the charts' text is built (12 px, a count only where a bar has room), on the test cube, not checked on a real cube; open: the billions' unit, the log bars' heights, the tooltip's long numbers and the darkest class at zoom 10.
- **The data of every current source** (2026-11-03/04, branch `window-reads`): 54.9 TB to download for the terrain, 83.5 TB with the surface models, 24.3 / 33.9 TB in the cache (docs/country-precompute.md, section 2, "Every source of the catalogue"). The largest part of the difference, about 37 TB, was the blocks read by windows of big remote files: a 1 km block reads every internal tile it touches (2.35 times the file's bytes, measured: Austria 5.5 MB/km² against 2.3, Canada 9.3 against 3.9). Of three remedies (the arguments in docs/performance.md, "Window reads") the user chose:
  - **B, done**: the country prefetch reads in groups of `country.PREFETCH_GROUP_M`, each file once per group through range requests of our own (`sources/readers/ranges.py`), the same cache files byte for byte;
  - **C, done for three sources**: range by range through GDAL's cache of ranges, the blocks in squares, where that was faster too (Austria, Luxembourg, British Columbia); elsewhere it saves bytes but costs time (Canada 1.5x, the USA 3x slower);
  - **A, deferred**: blocks aligned to the files' internal tiles. Every file starts its own grid of tiles, which divides neither the files nor a regular grid of blocks (Austria's 50 000 px, Canada's 500 000, New Zealand's 24 000 px against 512); the second and later files of a block (3DEP's projects, Canada's larger cells, Scotland's collections) would stay unaligned; the requests of the latency-bound sources would not shrink; and the cache layout of those layers would change (new folders, everything downloaded again). Worth it only if ordinary searches came to need the bytes B saves for the country layer.

## Prominent lines (done 2026-10-27)
In steep mountains a user wants the outstanding lines, not every line. New values per line, all saved (`lines.csv`, `data.js`), shown in the popup and filtered in the map, and the same as search limits (all off by default):
- **Heights of the webbing above the terrain** (`height_max`, `height_mean`, `high_pct` of `--high-above` 20 m): the webbing of the clearance model (decided: with `--model sag` the chord minus the sag under the athlete, so the values follow the rigging; with the formula `min anchor − 0.15 × distance`); computed in the same pass as the clearance, so free. `--min-height`, `--min-mean-height`, `--min-high-share` drop lines right after the final check, before they become Python objects. `--group-by height` shows the highest line of a group.
- **Angle to the wall** at both anchors (Horn gradient): `--max-wall-angle`, applied to pairs before their pixels are checked.
- **Prominence and drop of the anchors** (`terrain.py`): prominence is the height above the level at which the anchor's rock joins terrain wider than `--prominence-span` (300 m; bounded, so tiles give one grid's values: grids and tile overlaps grow by that margin); drop is the height above the lowest terrain within `--drop-radius` (50 m). `--min-prominence` (one anchor), `--min-prominence-both`, `--min-drop` act on the anchors before the pairs, which saves the most. Union-find over all pixels: under 1 s at 2601 × 2601 px, about 20 s on a random 8000 × 8000 grid (worst case).
- **Measured** at Montserrat (R9, 5 m, cached data, whole search with the map):

  | Limit | Lines | Spots | Pairs checked | Time | data.js |
  | --- | --- | --- | --- | --- | --- |
  | none | 85 671 | 3 972 | 549 299 | 15.2 s | 107 MB |
  | `--min-height 50` | 72 739 | 3 006 | 549 299 | 13.2 s | 97 MB |
  | `--min-mean-height 30` | 73 638 | 3 054 | 549 299 | 13.4 s | 97 MB |
  | `--min-high-share 80` | 68 500 | 2 900 | 549 299 | 12.5 s | 92 MB |
  | `--max-wall-angle 45` | 58 778 | 3 034 | 286 739 | 10.5 s | 73 MB |
  | `--min-prominence 10` | 1 963 | 215 | 19 945 | 1.8 s | 3 MB |
  | `--min-prominence-both 10` | 7 | 2 | 218 | 1.3 s | 0 MB |
  | `--min-drop 50` | 73 403 | 3 245 | 408 375 | 13.0 s | 93 MB |
  | `--min-height 50 --min-prominence 10` | 1 581 | 169 | 19 945 | 1.8 s | 3 MB |

  Montserrat's lines are high anyway (85% reach 50 m), so the height limits remove little there; the prominence of an anchor (towers) cuts the lines 40-fold. At Żabi Koń, a tower joined to the hillside by a high saddle, the prominence is mostly 0–6 m (17 m at most) and the drop (25–50 m) shows its exposure better: neither measure alone describes every "prominent" rock.
- **Later**: `--max-spots N` (the N best spots instead of thresholds), skipping low pairs already in `_line_ok` if pairs ever become the cost; access and other filters: "Elevation filters", below.

## Elevation filters (done 2026-11-03)
A user who knows the band of a valley's walls, or wants the upper part of a massif only, filters by the anchors' heights. Three variants were weighed (the analysis of 2026-11-03): the height above sea level, the height above the search area's mean, and the height's percentile in the area. All three are a band of anchor heights in metres; they differ in where its limits come from.
- **At search time**: `--min-elevation`/`--max-elevation` (off by default) keep the lines whose anchors both lie within the band, in the height system of the source (sources on different datums differ by up to about a metre). The anchors outside it are dropped in `search._lines` right after they are found, before the prominence, the drop and the pairs; the funnel's `anchors_kept` counts them. It takes milliseconds, and since pairs join anchors of similar heights only, the time of the pair search falls with the anchors dropped.
- **In the viewer** (*More filters*, Anchors):
  - the upper anchor's bound in metres (the lower one existed);
  - the anchors' percentile in the search area: the lower anchor at least p_lo, the upper at most p_hi;
  - the area's range and mean, as information;
  - each anchor's percentile in the line details.
- **The statistics** (`hypsometry.py`):
  - The land with data of the whole search area: the main source's own terrain before any filling, less the water with data of `fill_water`'s rule (the lakes of the water body mask, the sea zone at most 1 m high).
  - An exact histogram of 0.1 m bins, summed over the tile cores, so tiles give one grid's values.
  - The mean, 101 quantiles and the km² go into run.json, data.js and lines.js: about 1 KB per run, nothing per line.
  - The rank shown is max{p : q_p ≤ z}, which is floor(100·F(z)), with no interpolation.
- *Decided* (the user, 2026-11-03):
  - At search time only absolute heights. A percentile there would need a pass over a tiled area before the search, an estimated 5-15 % of a job. An absolute band is the same on every machine and comparable between runs.
  - The reference is the whole search area, never a tile:
    - a tile's size follows the free memory (`tile_core_size`), so per-tile statistics would give other lines on another machine;
    - an anchor in an overlap would be judged by another tile's statistics;
    - circles have no tiles.
  - The mean is information only. The height above the mean depends on the area's extent and composition (a plain with one ridge, the bands of `--area coast`/`cliffs`), which makes it the weakest of the three. The percentile depends on the extent too, but it is robust and needs no knowledge of the terrain.
  - Lines of runs saved without the statistics (all before 2026-11-03) pass the percentile filters, as lines of a run without a surface model pass the filter of the clearance above trees and buildings. Their details say "percentile not known". No migration.
- **Later** (each with its effort):
  - *Azimuth of the line* (low): the bearing between the anchors, as a filter in the viewer (sun, wind, the view).
  - *Height above the surroundings within a radius R* (TPI, medium-high): the anchor's height above the mean, or its percentile, within R metres, independent of the area's extent. A box filter (summed-area table) over the grid, read at the anchors only; R adds to the tiles' overlap.
  - *Access* (high): the anchors' distance from an OSM path or road, from a new `highway` theme. Moved here from "Prominent lines".
  - *Protected areas* (high): national parks and reserves where highlining is banned or regulated. OSM's `boundary=protected_area`; WDPA's terms still to check. A flag per line and a filter.
  - *Rock or forest at the anchor* (medium): the surface above the terrain at an anchor (`obstacles.obstacle_surface` has it), telling trees to rig on from rock to bolt.
  - *A rigging platform behind the anchor* (medium): ground behind the anchor, away from the line, gentle enough to stand and rig on.
  - *Lines over roads, railways and power lines* (high): OSM themes that cross a line, as a flag and a filter (safety, permits).

## Open pits and other terraced walls (looked at 2026-10-25, Bełchatów)
- The Bełchatów and Szczerców pits (200–250 m deep, walls of benches, about 20° overall) gave lines of 1.1 km at most, all near the bottom: the rims have no pixels of 45° or more, and with 5.5 kN and 70 g/m the sag is about 45 m at 1 km, 114 m at 2 km, 207 m at 3 km and 475 m at 5 km, deeper than the pits for lines from rim to rim. With 10 kN and 45° lines of up to 1.9 km appear across the Bełchatów pit.
- Considered, not chosen for now: anchors on edges (the terrain drops by X m within Y m) instead of the slope of one pixel, so that the rim of a terraced wall is an anchor. *Measure* in the map (two points, the profile from the run's data, anchors above the ground) was built instead, to see why a line expected there is missing.

## Property maps as an overlay (idea, from the original README)
The original README's wish, kept here when the README became a landing page (2026-11-28): "It would be nice to overlay with property maps." Not looked at.

## Shaded terrain with edges in the 2D map (idea, 2026-11-02)
The 3D view of a line gets a map mode "Edges" (shaded terrain on light paper with its silhouettes, creases and the
mesh's feature edges, docs/3d-view-contract.md); the user decided that the 2D map stays as it is for now and wants
the same idea for it written down here.
- **What**: a base layer of the result's map (and the app's place map) drawn from our own elevation data: hill
  shading on a light ground with the terrain's break lines (cliff edges, gullies: where the slope or the curvature
  changes sharply), optionally contour lines; light lines on dark ground in the dark theme. A 2D map has no
  silhouettes (they need a viewpoint), so its "edges" are the break lines.
- **Options**: (a) tiles rendered by the worker from the cache (an endpoint like the orthophoto's, `/cache/` or a
  new `/terrain/{z}/{x}/{y}.png`, cached per source and zoom; costs the server's CPU and disk, works for every run
  and the place map); (b) one image per run written with the run (its grid is in memory during the search: cheap,
  but it adds to every run's size and covers the run's grid only); (c) drawn in the browser from heights fetched
  like `/api/patch` (no server cache, but megabytes per view at 1 m over a large area).
- **To decide**: which option, the zooms and resolution (1 m data at zoom 17-18), the edge detector (slope or
  curvature thresholds, as the 3D view's), contour interval, the disk budget on the VPS, and whether the 3D view's
  thresholds and colours should match.
