# 3D view: the contract of the waves

The shared names and formats of the agents that build the 3D view of a line (plan: `docs/3d-view.md`,
"Decisions"; the coordinator's plan file holds the waves). Every agent reads this first. Anything not settled here
is asked of the coordinator, not decided alone. The coordinator updates this file between waves.

## Branches and ownership
- Integration branch `line-3d-view` (never `main`). Each agent works in its own worktree
  `.claude/worktrees/l3d-w<N>-<name>` on branch `l3d-w<N>-<name>` made from `line-3d-view`; the coordinator merges.
- Never edited by agents: `locales/en.json` (every text below is already there), `docs/3d-view*.md`, `CLAUDE.md`,
  `tests/data/patch_zabi_kon.*`, `tests/data/make_patch_fixture.py`. Need a new text or a change here: report it.

| Wave 1 agent | Owns |
| --- | --- |
| S1 server | `search.py` (`patch_of_line`), `jobs.py` (`quick_patch`, `QUICK`, the exemption in `Redact`), `web.py` (`/api/patch`, `/view3d`, `VIEW3D_HTML`, the per-path CSP and Cache-Control in `guard`, `RATE_NAMES`), `settings.py` (`patch_rate`), `README.md` (the limits row), `deploy/nginx/*` (the group), new `tests/test_patch.py`, and the needed rows in `tests/test_public.py`, `tests/test_web.py`, `tests/test_units.py`, `tests/test_deploy.py`, `tests/test_metrics.py`, `tests/test_monitoring.py`, `deploy/monitoring/*` where groups are listed |
| V1 viewer | `viewer/package.json` and its lock, `viewer/build.mjs`, new `viewer/licences/`, new `viewer/src/view3d/`, the button in `viewer/src/result/view/ResultWorkspace.tsx`, `LineDetails.tsx` and `viewer/src/app/d/AppD.tsx` (the first and the last removed with interface D on 2026-11-04: C's `ResultPage` gives `LineDetails` the button), `viewer/dist` (rebuilt), the Node tests in `tests/test_viewer.py` |

## Names
| What | Name |
| --- | --- |
| Page | `GET /view3d`, its hash `#run=<id>&line=<lat1>,<lon1>,<lat2>,<lon2>` (as `/api/profile`'s `line`, 7 decimals) |
| Template | `web.VIEW3D_HTML`: `<div id="view3d" class="ui"></div>`, `/app/view3d.css`, `/app/view3d.js`, the favicon, `<meta name="findaline-user">` (as `APP_HTML`), `key_meta` (`findaline-esri-key`), `<meta name="findaline-3d-ring" content="on|off">` (off until wave 3), no token (the page only GETs) |
| Bundle | esbuild entry `view3d: "src/view3d/main.ts"` → `dist/view3d.js` and `dist/view3d.css` |
| Data | `GET /api/patch?run=<id>&line=<4 numbers>&step=<1|2>` with the request header `X-Findaline-Patch: 1` |
| Quick kind | `patch` (`jobs.QUICK`), `search.patch_of_line` |
| Rate | `Limits.patch_rate`, public default `"10/minute;120/hour"`, `web.RATE_NAMES` "patch", code `rate_patch` |
| Ring switch (wave 3) | `FINDALINE_3D_RING` (`on`/`off`, default off) |
| Phone level | `(pointer: coarse)` → phone; override `?level=phone` or `?level=full` before the hash |

## `/api/patch`
- **Checks**, in `/api/profile`'s order (`web.py` `/api/profile`): `run_access` (another user's run 404),
  `current_user`, the header (403), four finite numbers (400 `patch_line`), on the public site the bounds of
  `profile_problem` with the patch codes (`patch_outside`, `patch_admin_only` for `ADMIN_SOURCES`), the rate (429
  `rate_patch`), then the quick lane. One quick task at a time per user (the page sends patch and profile one after
  another).
- **Grid**: the run's source, resolution, filling and water settings rebuilt from run.json as `profile_of_line`
  does, the run's surface model only for the shore faces the terrain lacks (`sources.filling.fill_shore_from_surface`), no obstacle surface; a square polygon (`SearchParams(geometry=...)`) centred on the line's middle, its corners
  on the run's pixel edges (`Source.grid_origin`). Side in samples at step 1: `512·n + 1` with
  `n = ceil(side_m / res / 512)`, `side_m = max(1536, length + 500)`; refused above `MAX_MEASURED_PX`
  (`patch_too_large`, params `km`, `max`); another CRS than the run's: `patch_crs`; no finite height: `patch_no_data`;
  relief above 3276.7 m: `patch_relief`. `step=2` takes every second sample of rows and columns, starting with the
  first (`[::2, ::2]`).
- **Answer** (200, `Content-Type: application/octet-stream`, `Cache-Control: no-store` as every `/api/*`):
  `uint32 little-endian N` | `N bytes of UTF-8 JSON meta` | `the deflated heights`.
- **Meta** (JSON object):

  | Key | Value |
  | --- | --- |
  | `width`, `height` | samples in a row, rows |
  | `step` | 1 or 2 |
  | `res` | metres between samples (the run's resolution × step) |
  | `crs` | the run's CRS as its store's head (data.js before store wave 4) holds it |
  | `left`, `top` | the outer edges of the sampled grid in the run's CRS: sample (row i, column j) has its centre at `x = left + (j + 0.5)·res`, `y = top − (i + 0.5)·res` |
  | `base_dm` | integer decimetres the values are relative to |
  | `anchors` | `[{"x", "y", "h"}, {…}]`: the line's anchor pixels in grid metres (pixel centres, as the store's `x1…y2`) and the DEM's height there in metres (2 decimals, as `e1`/`e2`) |
  | `affine` | `[a0, a1, a2, b0, b1, b2]`: `lon = a0 + a1·x + a2·y`, `lat = b0 + b1·x + b2·y` (x, y grid metres), least squares over a 5 × 5 lattice of the patch |
  | `rigging`, `model` | the run's, as its store's head |
  | `slope`, `leash_fall` | the formula model's constants as the store's head has them (round 2: the page's profile chart) |
  | `surface` | true when the run has a surface model (round 2: the page may ask `part=canopy`) |
  | `group_distance` | the run's grouping distance in metres (round 2: the lines from a point grouped as the result's spots) |
  | `ortho` | the run's `ortho` entry exactly as `mapping.ortho_entry` writes it into the store's head (`null` without one) |
  | `attribution` | the run's data credits as the store's head `attribution` |
  | `sha256` | hex sha256 of the deflated heights |

- **In the quick table** the answer is `{"meta": {...}, "heights": "<base64url, no padding>"}`; `Redact` must leave
  the `heights` field alone (it masks secrets inside strings); the endpoint checks the sha256 before sending
  (mismatch: 500 with code `patch_damaged`).

## Body: the heights
Reference implementation and fixture: `tests/data/make_patch_fixture.py` (`encode`, `decode_values`, `decode`),
`tests/data/patch_zabi_kon.bin` and `.json` (513 × 513, the last 16 × 16 samples no data, `values_sha256`).
- Values: `v = rint(h · 10) − base_dm` as int16 (decimetres above `base_dm = floor(min(h) · 10)`), `−32768` for no
  data; heights back: `h = (v + base_dm) / 10` (error ≤ 0.05 m).
- Row-major from the top row; within a row horizontal deltas `d[0] = v[0]`, `d[j] = v[j] − v[j−1]`, int16 wrapping;
  little-endian; zlib format (RFC 1950: Python `zlib.compress`, the browser's `DecompressionStream("deflate")`).
- Decoder in JS: `acc = 0; for each j: acc = ((acc + d[j]) << 16) >> 16; v[j] = acc` per row.
- Equal means equal decoded values (`values_sha256`), not equal deflated bytes.
- **The uncertain shore** (since 2026-11-05, runs with water filling): after the heights the body carries the kinds of the
  patch's samples (`sources.filling.shore_rows`: 0 none, 1 the face from the surface model, 2 the sea fill standing in
  for a cliff's foot), one byte a sample row-major from the top, deflated (zlib) by `search.encode_shore`; the meta's
  `shore_bytes` is their length (the heights are the body less them) and `shore_sha256` their sha256; the meta's
  `sha256` stays that of the heights alone. Without water filling neither field is set and the body is the heights.
  The page (`decode.ts` `decodePatch`) keeps them as `Patch.shore` when any is set and hatches them (`view3d/shore.ts`).

## Geometry in the page
- **Scene axes**: the local origin is the patch centre `(cx, cy)` in grid metres and the height `h0 = base_dm / 10`;
  `X = x − cx` (east), `Y = h − h0` (up), `Z = −(y − cy)` (south). Keeps float32 exact to centimetres.
- **Chunks**: the decoded grid is padded with no data to `512·k + 1` on both sides and meshed in chunks of 513 × 513
  samples with one shared `Martini(513)` (vendored `@mapbox/martini` 0.2.0, ISC); no triangles over no data; skirts at
  chunk edges; the anchors' and the line's footprint samples forced into the mesh (their errors set to `Infinity`
  before `getMesh`).
- **Webbing**: `geometry.ts` (pure, tested in Node): from the two anchors `(x, y, h)` and the meta's rigging,
  `span = hypot(Δx, Δy)`, `dh = h1 − h2`; `sag.ts` `estimate(span, dh, rigging)`, `athlete(x)`; a point at distance
  `s` along the span with drop `d` is `(x1 + Δx·s/span, y1 + Δy·s/span, h1 − d)`. The athlete starts at the largest
  sag of the envelope (`f`, `sag`).
- **No-fall zone and A-frames** (2026-11-06, the end-zone task): the meta has `end_zone` and `lift` (metres) only for
  a run searched with them (`search._end_keys`; a run without: neither key, everything as before). `anchors` stay the
  ground's heights; the page raises both by `lift` for every webbing it draws (`geometry.ts` `raised`: the found
  line, the other lines, the lines from a point), so the webbing, the athlete and the pin start on the A-frames'
  tops, and draws an A-frame at each anchor (`aFrame`: two legs half the height apart along the line). The handles, the
  reach and the profile requests keep the ground's points: the server applies the run's rule itself, so a dragged
  anchor's webbing starts at `heightAt + lift`. The zone is not drawn in 3D; the profile card's chart shows both.
- **Lat/lon**: grid metres → lon/lat with the meta's affine; lon/lat → Web Mercator for texture UVs.

## Texts (already in `locales/en.json`)
`ui.view3d.open`, `.title`, `.back`, `.loading_server`, `.loading_download` (`{{done}}`, `{{total}}`), `.loading_download_unknown`, `.unpacking`, `.building`, `.loading_imagery` (`{{done}}`, `{{total}}` tiles), `.loading_profile`, `.error_title`,
`.no_webgl`, `.context_lost`, `.reload`, `.imagery`, `.imagery_ortho`, `.imagery_esri`, `.imagery_shaded`,
`.no_imagery`, `.walker`, `.walker_position`, `.walk`, `.stop`, `.speed`, `.speed_value` (`{{times}}`),
`.reduced_motion`, `.length` (`{{m}}`), `.sag` (`{{m}}`), `.clearance` (`{{m}}`), `.over_trees`, `.edit_hint`,
`.edited`, `.reset`, `.phone_level`, `.level_full`, `.credits`, `.preview_note`; errors `error.patch_line`,
`patch_admin_only` (`{{source}}`), `patch_outside`, `patch_too_large` (`{{km}}`, `{{max}}`), `patch_crs`,
`patch_no_data`, `patch_relief`, `patch_damaged`, `rate_patch`. The page renders them with `viewer/src/i18n.ts`
`t`; server errors come as `{message, code, params}` (`api.ts` `ApiError`).

## Loading stages (2026-11-04)
Until the terrain is drawn the status over the stage names the stage with a bar (`main.ts` `Stage`, the root's `data-stage`): `server` (the patch's request until its headers: the quick lane's queue and step 1, a moving bar), `download` (the body by XMLHttpRequest, `download.ts`, x of y MB from Content-Length: nginx does not gzip application/octet-stream), `unpacking` (the sha256 checks and the inflation), `building` (the mesh, after a paint), then `done`. The imagery's status counts the tiles loaded of all the chunks' tiles. Measured in docs/performance.md, "Loading a run in the browser".

## Budgets
- Per open: about 1–1.5 MB of heights at 1.5 km and 1 m (desktop), a quarter at step 2; all data ≤ ~4 MB desktop,
  ≤ ~1.5 MB phone.
- Phone: ≤ 130k vertices, ≤ 18 MB of textures, `devicePixelRatio` ≤ 2; desktop: ≤ 300k vertices, ≤ 60 MB.
- Code: `view3d.js` about 0.2 MB gzip (three.js and martini; 3DTilesRendererJS joins in wave 3).

## After wave 1 (2026-11-02)
- **Versions** (each at least two weeks old): `three` 0.186.1, `@types/three` 0.186.0, `three-mesh-bvh` 0.9.16,
  `3d-tiles-renderer` 0.5.3 (its optional React/Babylon peers not installed); martini vendored in
  `viewer/src/view3d/martini.ts`, its licence through `viewer/licences/martini.txt`.
- **Server:** `search.patch_of_line` (+ `encode_heights`), `mapping.ortho_entry` (factored out of `save_map`),
  `jobs.quick_patch` with `Redact.RAW = {"heights"}`, `web.patch_body`, `PAGE_CSP` chosen per path in `guard`,
  `/view3d` in `PUBLIC_ROUTES` treating visitors as `/`. Codes: `patch_line` also stands for a run without an area
  box and for a line longer than the run's longest line; a `step` other than 1 or 2 is a plain 400.
- **`ortho.cache`** is set whenever the source has an orthophoto (run.json does not record `--ortho`), so a run made
  with `--ortho never` answers 404 from `/cache/`. 404s are harmless for fail2ban (it counts 401, 403 and 429, and
  ignores 429 of `/cache/`), but avoid them where the cache cannot have tiles: zoom ≤ 16 cache first; zoom 17 over
  the patch straight from the service; zoom 19 in the corridor of ±60 m along the line cache first (the run caches
  zoom 17–21 only 30 m around its best groups).
- **Affine:** a plane over the projection: about 2 cm at the corners of 513 m, 17 cm at 1.5 km, growing with the side
  squared; fine for texture UVs, the found line's anchors come exact from `anchors`.
- **Page (V1):** `main.ts`, `page.ts`, `decode.ts`, `terrain.ts`, `view.ts`, `geometry.ts`, `martini.ts`,
  `view3d.css`; Martini's error 0.5 m desktop, 1.5 m phone (to tune within the budgets); only chunk (0, 0) drawn
  so far, no skirts, no forced vertices, `meta.sha256` not checked in the browser yet (wave 2). On a level line
  the envelope has two equal maxima: either is the athlete's start.

## Wave 2
Two agents in parallel on the page; the shared types are in `viewer/src/view3d/scene-api.ts` (`Scene3D`, `Chunk`,
`Credits`) and the imagery's entry point in `viewer/src/view3d/imagery.ts` (`createImagery`, a stub with the final
signature): change neither signature without the coordinator.

| Agent | Owns |
| --- | --- |
| V2a scene core | `main.ts`, `view.ts`, `terrain.ts`, `page.ts`, `geometry.ts`, `view3d.css`, new `scene.ts` (implements `Scene3D`), new modules for the webbing and the athlete, the Node tests it adds to `tests/test_viewer.py`, new `tests/test_view3d.py` (Edge) |
| V2b imagery | `imagery.ts` (replaces the stub), new `tiles.ts` (tile URLs, coverage, UVs) and `credits.ts` (the credits' HTML), pure helpers split out of `viewer/src/layers.ts` if needed (`PROCESSED_NOTE` stays defined in `layers.ts`, a test reads it there), new `tests/test_view3d_tiles.py` (Node tests through `test_viewer.run_ts`) |

Both rebuild `viewer/dist`; at the merge the coordinator rebuilds it again.

**V2a, the scene core**
- `scene.ts` builds every chunk (padded grid, one shared `Martini(513)`), skirts along chunk edges, the anchors' and
  the line's footprint samples forced into the mesh (their errors `Infinity` before `getMesh`; the footprint: every
  sample the straight line between the anchors crosses), no triangles over no data. Martini's error within the
  budgets (desktop ≤ 300k vertices, phone ≤ 130k): start at 0.25 m desktop, 1.5 m phone.
- Each chunk's material takes a texture through `Chunk.setTexture(texture, uv)`: UVs from each vertex's grid metres.
  Without one: shaded terrain (the 2D map's terrain colour `--terrain`, lit from the north-west).
- Drawing on demand only (`invalidate`, `onFrame`, `keepDrawing`), `devicePixelRatio` ≤ 2, `webglcontextlost`
  handled (`ui.view3d.context_lost`, Reload), everything disposed on `pagehide`.
- After the patch, `/api/profile` for the found line (header `X-Findaline-Profile: 1`, as `result/model.ts`
  `fetchProfile`, one request at a time): the webbing in the 2D map's colours (`--clear`, `--trees` of
  `viewer/src/ui/tokens.css`), the readout (`ui.view3d.length`, `.sag`, `.clearance`, `.over_trees`); until it
  answers, a neutral colour and `ui.view3d.loading_profile`.
- The webbing: `Line2` (`three/examples/jsm/lines`) whose 61 points are written in place (no new buffer per change),
  the loaded curve with the athlete at s (`geometry.ts` `loadedAt`), the unloaded one faint.
- The athlete: a 1.7 m mannequin of three.js primitives standing on the webbing at s, facing along the line; it
  starts at the envelope's largest sag; a slider (`ui.view3d.walker_position`) in `scene.toolbar` moves it. The
  walk itself and dragging come in wave 3.
- The camera: an oblique view across the line framing it, orbit/pan/zoom (`OrbitControls` or `MapControls`),
  never below the horizon.
- Calls `createImagery(scene, {runId, esriKey})` once the terrain is drawn; `esriKey` from
  `<meta name="findaline-esri-key">` or null. Shows `ui.view3d.preview_note` in the page.
- Phone level: step 2 (already in `page.ts`), the coarser error, no anchor dragging later.
- Tests: Node tests of the pure parts (chunks, skirts, forced vertices, the athlete's placement);
  `tests/test_view3d.py`: the local app with a run of the clip (the fixtures of `tests/test_patch.py`),
  `/view3d#run=…&line=…` in headless Edge (`--disable-gpu`), a ready marker set by the page, triangles drawn, no CSP
  violation (the `CSP_STUB` way of `tests/test_web.py`), the readout filled from `/api/profile`.

**V2b, the imagery**
- `createImagery`: the kinds available (`ortho` when `meta.ortho`, `esri` when a key, `shaded` always; default the
  first), a segmented control (`ui.view3d.imagery`, `.imagery_ortho`, `.imagery_esri`, `.imagery_shaded`) in
  `scene.toolbar`, `ui.view3d.no_imagery` when only `shaded`; switching re-textures every chunk.
- Textures per chunk: chunks with `hasLine` at the zoom whose tiles fit 2048 px (zoom 19 at 1 m data, else lower),
  the others at zoom 17; on phones zoom 17 everywhere; one canvas per chunk, ≤ 2048 px, ≤ 60 MB of textures on the
  desktop, ≤ 18 MB on phones. `crossOrigin = "anonymous"` set before `src`; a tile failing CORS is retried once with
  a cache-busting query parameter (responses the 2D map cached without `Vary: Origin`).
- Orthophoto tiles as the 2D map asks for them (`viewer/src/layers.ts` `createCachedTile`, `CachedTiles`,
  `CachedWMS`; `result/load.ts` `orthoForApp` resolves `meta.ortho.cache` for the run): our cache
  `<cache>/{z}/{x}/{y}.jpg` first for chunks with the line (zoom 19), the service straight for zoom 17; base tiles
  `{z}/{x}/{y}` with the WMS (1.3.0, EPSG:4326, `bbox=south,west,north,east`) drawn over them where both exist.
- Esri: `https://ibasemaps-api.arcgis.com/arcgis/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}?token=<key>`,
  native zoom ≤ 19 (as `layers.ts`).
- Credits through `scene.credits`: the run's data credits (`meta.attribution`, as `layers.ts` `creditsHtml` shows
  them on the 2D map, without importing Leaflet into `view3d.js`), the orthophoto's attribution (and its link), for
  Esri "Powered by Esri" and its source line (`layers.ts` `ESRI_NAME`, `ESRI_SOURCE`).
- Tests: Node tests of the pure parts (which tiles cover a chunk at a zoom, their URLs for cache, WMS, base and Esri,
  the UVs, the zoom choice within 2048 px, the credits' HTML).

**At the merge (coordinator):** `tools/ui_shots.py` pages of `/view3d` (a `{line}` placeholder, `?level=`), the
visual review on the desktop and both phones, and the privacy/About wording proposals for the user.

## After wave 2 (2026-11-02)
- **Scene core (V2a):** `scene.ts` (`createScene` → `SceneCore`, which implements `Scene3D`), `terrain.ts` (every
  chunk from one `Martini(513)`, skirts, forced samples: the anchors, the line's footprint and the edges of no data;
  the error raised ×1.5 until the vertices fit the budget, the page's `data-max-error`), `view.ts`, `line.ts` (the
  readout), `webbing.ts` (`Line2`, 61 points written in place), `walker.ts` (the mannequin), `main.ts` (the body's
  sha256 checked; `/api/profile` after the patch; `createImagery` after the first frame).
- **`onFrame(fn)`:** `fn(seconds)` gets the seconds since the previous frame drawn (0 on the first) and runs only
  while some owner keeps drawing: an animation calls `keepDrawing(owner, true)` while it runs and `false` after.
- **Imagery (V2b):** `imagery.ts`, `tiles.ts` (the tiles of a chunk at a zoom, their URLs, the UVs,
  `planTextures`), `credits.ts`. `viewer/src/layers.ts` has no Leaflet any more (the credits' HTML, `esriKey`,
  `ESRI_*`, `esriTileUrl`, `PROCESSED_NOTE`); the base layers moved to `viewer/src/baselayers.ts`, imported by the
  2D map's modules. The line's chunks take zoom 18 at 50° N (zoom 19 does not fit 2048 px). `view3d.js` holds no
  Leaflet: 695 KB, 185 KB gzip.
- **At the merge:** `main.ts` takes `esriKey` from `layers.ts`; `lookAcross` (scene.ts) also fits the line into
  the view's width (on a Pixel 7 held upright both anchors were cut off); `tools/ui_shots.py` pages `d-line`,
  `view3d`, `view3d-shaded`, `view3d-phone`, `view3d-full` (a `wait:` step, the `{line}` placeholder). WebGL works in
  Playwright on Windows, WebKit too.
- **Visual review, for wave 3:** the athlete is hard to find at the framing distance (about 6 px tall at 190 m;
  invisible on phones); on phones the bar below the canvas takes about 40 % of the screen (the readout on two
  lines, the slider, the imagery control and two notes on rows of their own); the sky is the page's flat
  background (kept).

## Decisions at the wave-2 checkpoint (2026-11-02, the user's)
The approved texts go in word for word (English, as below); nothing else on these pages changes.
- **Privacy page** (`web.privacy_page`, the bullet of the facts on public services): its last sentence becomes
  "Maps in your browser and the 3D view of a line load background tiles and imagery (OpenStreetMap, OpenTopoMap,
  Esri, orthophoto services) directly: those services see your IP address. The 3D view's terrain comes from this
  site; it is computed for the view and not stored."
- **About page, Esri** (`web.esri_terms`; its first sentence stays): "By using the satellite imagery (in the map or
  in the 3D view of a line) you agree to comply with Esri's terms of use for it (<the link as now>). In particular,
  it may only be viewed in this map and in the 3D view of a line: it may not be downloaded, stored, copied or
  passed on."
- **About page, Software:** "The maps, the app and the 3D view include open-source libraries (Leaflet, Preact,
  i18next, three.js and others); their licences and copyright notices: <the link as now>."
- **Mapterhorn, only while `FINDALINE_3D_RING` is on** (otherwise the pages stay as they are):
  - privacy page, a fact after the one above: "When the 3D view shows the terrain around its patch, your browser
    loads it from Mapterhorn (tiles.mapterhorn.com), which logs each request with its IP address, referrer and
    browser for up to 30 days."
  - about page: "Terrain around the 3D view: © Mapterhorn (mapterhorn.com/attribution), from open elevation data
    under the licences of its sources." ("mapterhorn.com/attribution" links to https://mapterhorn.com/attribution);
  - the 3D view's credits: "© Mapterhorn" linking to https://mapterhorn.com/attribution (their TileJSON's
    attribution).
  - Their privacy policy (https://mapterhorn.com/privacy-policy/, updated 2026-07-07, read 2026-11-02) logs the
    source IP, referrer, user agent and more for up to 30 days; no usage policy or limit is published.
- **The athlete:** always at true scale; when it is smaller than about 20 px on the screen, a contrasting marker
  (a pin) shows above it, gone again when the camera comes closer.
- **The phone bar** (the coordinator's default, not objected to): the readout on one line, the athlete's slider and
  the imagery control in one row, the notes in small type.

## Wave 3
Three agents in parallel (the plan's V3b split in two, so that no file has two owners), each in its own worktree
`.claude/worktrees/<branch>` on a branch from `line-3d-view`:

| Agent | Branch | Owns |
| --- | --- | --- |
| V3a scene interaction | `l3d-w3-scene` | `viewer/src/view3d/` `main.ts`, `view.ts`, `scene.ts`, `terrain.ts`, `page.ts`, `geometry.ts`, `line.ts`, `webbing.ts`, `walker.ts`, `view3d.css`, new modules of its own (e.g. `edit.ts`, `walk.ts`, `pin.ts`); new `ui.view3d.*` texts in `locales/en.json` if one is missing (none expected: wave 0 wrote them); its Node tests in `tests/test_viewer.py`; `tests/test_view3d.py` |
| V3b ring (viewer) | `l3d-w3-ring` | `viewer/src/view3d/` `ring.ts` (replaces the stub), `imagery.ts`, `tiles.ts`, `credits.ts`, new modules of the ring; `tests/test_view3d_tiles.py`, new `tests/test_view3d_ring.py`, test data it makes under `tests/data/` |
| V3c server and texts | `l3d-w3-server` | `settings.py` (`ViewSettings`), `web.py`, `README.md`, `findaline.env.example`, the 3D page's and the pages' rows in `tests/test_public.py`, `tests/test_web.py`, `tests/test_units.py` |

The coordinator's only: `viewer/src/view3d/scene-api.ts`, `docs/`, `CLAUDE.md`, `package.json` and its lock (no new
dependency: `three-mesh-bvh` 0.9.16 and `3d-tiles-renderer` 0.5.3 are pinned already; a need for another: report).
Every agent rebuilds `viewer/dist`; at the merge the coordinator rebuilds it again. `tests/test_view3d.py` keeps
`READY_SCRIPT` and `_page(data, run_id)` as they are (V3b's test imports them); add new helpers beside them.

**In the base already (the coordinator, for all three):** `Scene3D.beforeDraw(fn)` (before every frame drawn, on
demand or not), `Scene3D.camera` and `Scene3D.renderer` (read-only for the modules); `ring.ts` a stub with the
final signature (`ringUrl()`, `createRing(scene, imagery, url)`, `Ring.dispose()`), called by `main.ts` after the
imagery when `ringUrl()` gives a URL, disposed on `pagehide`.

**Names shared by the three**
- The meta `findaline-3d-ring` of `web.VIEW3D_HTML`: `off`, or the ring's tile URL template with `{z}`, `{x}` and
  `{y}` (HTML-escaped by the server); `ring.ts` `ringUrl()` reads it.
- `settings.ViewSettings` (pydantic-settings, the environment only, no Docker secret, `extra="ignore"`):
  `ring: bool = False` from `FINDALINE_3D_RING`; `ring_url: str = "https://tiles.mapterhorn.com/{z}/{x}/{y}.webp"`
  from `FINDALINE_3D_RING_URL` (https; http only to 127.0.0.1 or localhost; holding `{z}`, `{x}` and `{y}`);
  `ViewSettings.load()`, read once by `web.create_app`.
- The 3D page's Content-Security-Policy: with the ring off as every page's (SECURITY_HEADERS'); with it on,
  `connect-src` adds the ring URL's origin, `https://ibasemaps-api.arcgis.com` and the origins of every orthophoto
  service of the catalogue (`OrthoService.url` and `.base_url` of `sources.SOURCES`). Nothing else is added: a need
  for `blob:`, `worker-src`, `wasm-unsafe-eval` or more is reported, not added.
- The ring's credit in `scene.credits`: id `"ring"`, order 3 (the data credits are 1, the imagery's 2), the HTML
  `<a href="https://mapterhorn.com/attribution">© Mapterhorn</a>` built from constants (approved).
- `Imagery.onChange(fn: (kind: ImageryKind) => void): () => void` (V3b adds it to `imagery.ts`; V3a does not use it).
- No request to `tiles.mapterhorn.com` or to Mapterhorn's downloads while building: the maintainer has not been
  asked yet (draft 7 of the user's mails). Tests make their own Terrarium tiles. Esri's and the orthophotos'
  services are not asked by tests either (the visual review is the coordinator's).

**V3a, scene interaction**
- Anchor editing at level `full` only: a handle at each anchor; dragged with the pointer over the terrain (a
  raycast on `pickTargets` with `three-mesh-bvh`'s `acceleratedRaycast`/`computeBoundsTree`), the orbit controls off
  while dragging; the anchor's height from `heightAt`, never off the patch (over no data it stays where it was). The
  webbing re-solved on every move with the code of the found line (`geometry.ts`, `webbing.ts`); while edited the
  readout shows `ui.view3d.edited` and the webbing a neutral colour. On release, after 300 ms without another
  release, `/api/profile?run=…&line=<lat1>,<lon1>,<lat2>,<lon2>` for the new anchors (through `scene.lonLat`; the
  header `X-Findaline-Profile: 1` as `fetchProfile` of `main.ts`; at most one request in flight: releases during
  it wait and only the newest is sent), then `setProfile` (colour and readout as for the found line); an error
  answer (e.g. 429) shows its message (`detailMessage`) and the line stays neutral. `ui.view3d.reset` ("Back to
  the found line") brings back the found anchors and their profile, kept from the start (not asked again);
  `ui.view3d.edit_hint` says how. Nothing is saved.
- The athlete: dragged along the line at level `full` (from the pointer to the nearest point of the span); the slider
  on both levels. The walk: a `ui.view3d.walk` / `ui.view3d.stop` button, from the athlete's place towards the second
  anchor at 1 m/s along the span, `ui.view3d.speed` switching ×1/×4 (`ui.view3d.speed_value`), stopping at the
  end; Walk at the end starts again from the first anchor. `keepDrawing("walk", …)` only while it walks, `onFrame`
  seconds advance it. Under `prefers-reduced-motion: reduce` no walk: `ui.view3d.reduced_motion` instead; the slider
  stays.
- The pin (approved): the athlete always at true scale; while its height on the screen is under 20 CSS px a
  contrasting pin shows above it (a sprite with `sizeAttenuation: false`, or a DOM marker moved each frame drawn:
  no style attributes, the CSSOM only), gone when it is larger; readable over imagery, shaded terrain, light and
  dark.
- The phone bar (approved): at level `phone` and on narrow screens the readout on one line, the slider and the
  imagery control (the `.u-row` V3b keeps in `scene.toolbar`) in one row, the notes in small type; the canvas gets
  the rest.
- Tests: Node tests of the pure parts (the walk's stepping, a pointer's place along the span, the request queue);
  `tests/test_view3d.py`: level `full` has the handles and the walk button, level `phone` neither handle; the pin's
  state at the first framing as a data attribute of the root (e.g. `data-pin="1"`); no CSP violation; an edit by
  synthetic pointer events if they work in headless Edge, else its logic in Node.

**V3b, the ring (viewer)**
- `createRing(scene, imagery, url)`: a `TilesRenderer` of `3d-tiles-renderer` 0.5.3 over the Terrarium tiles at
  `url` (Mapterhorn: Terrarium-encoded WebP of 512 px in Web Mercator; the top zoom depends on the source: z16 for 1 m data, about 0.77 m
  ground pixel at our latitudes, up to z18 in Mapterhorn's download list; corrected 2026-11-05) through the package's plugin for such
  elevation tiles (look in the installed package's exports and docs; report which), updated only when the camera
  changes (`UpdateOnChangePlugin` or the like) with `tiles.update()` in `scene.beforeDraw`, `keepDrawing("ring",
  true)` while tiles load, `invalidate()` per tile loaded.
- Extent and budget: about 6 km from the patch's centre at level `full`, 3 km at `phone`; coarse levels only; at
  most ~1.5 MB of tiles per open on the desktop and ~0.6 MB on a phone (Terrain and imagery together; measured in the
  Edge test from `PerformanceResourceTiming.transferSize` or the plugin's events; report the numbers).
- Placement: from the tiles' frame into the scene's (`toScene`: origin at the patch's centre, X east, Y up, Z
  south) through `meta.affine` and `geometry.ts` (`mercator`, `lonLat`); heights as the tiles give them (report the
  offset to the patch's heights along its edge, median and p90, on the test tiles and from the code's reasoning for
  Mapterhorn's datums). Measured 2026-11-05, Poland only (Tatras, Żabi Koń, Mazovia, z16): the median difference
  to GUGiK's NMT is within 5 mm at all three; other countries' datums are not measured.
- Cut out under the patch: no ring triangle over the patch's rectangle (clipping planes with `clipIntersection` and
  `renderer.localClippingEnabled`, or a discard in the shader); the patch's skirts hide the seam.
- Imagery: the ring's overlay follows `imagery.current` and `onChange`: Esri through the package's XYZ overlay
  (`layers.ts` `esriTileUrl`, zoom ≤ `ESRI_MAX_ZOOM`), the orthophoto through its base tiles (`{z}/{x}/{y}` in Web
  Mercator) or its WMS where the package has a WMS overlay, shaded without one (the ring's material in `--terrain`
  as the patch's). Our cache is not used for the ring.
- Credits: `"ring"` as in "Names", set when the ring is created, removed by `dispose`.
- `Ring.dispose()`: the tiles disposed, listeners and the credit removed.
- Tests: Node tests of the pure parts (the placement, the cut-out, the overlay's URLs per imagery);
  `tests/test_view3d_ring.py`: `test_view3d`'s page with the meta set to a same-origin template of a few Terrarium
  tiles the test makes from the clip (PNG or WebP through Pillow, served from the run's folder), the ring drawn
  (a data attribute of the root, e.g. `data-ring="loaded"`), its bytes within the budget, no CSP violation.
- Report the bundle's size (`view3d.js` gzip): above ~0.35 MB the coordinator decides about a bundle of its own.

**V3c, server and texts**
- `settings.ViewSettings` as in "Names", with the README's rows of the settings.
- `web.create_app` reads it once: `/view3d` gets `html.escape(ring_url)` or `off` in its meta; the 3D page's CSP from
  the ring's state (built in `create_app` and used by `guard`; the module's `PAGE_CSP` may stay as the ring-off
  default), the catalogue's orthophoto origins computed from `sources.SOURCES`.
- The approved texts word for word ("Decisions at the wave-2 checkpoint"): the privacy fact and the about page's
  Esri and Software sentences always; the Mapterhorn fact and line only while the ring is on (`privacy_page(...,
  ring=)`, `about_page(..., ring=)`).
- README: a section on the 3D view of a line (what it shows, the levels and `?level=`, the data per open, the
  imagery, `FINDALINE_3D_RING`/`_URL`: off until Mapterhorn's maintainer agrees) and one on the local app's satellite
  imagery with the user's own ArcGIS Location Platform key in `ESRI_API_KEY` (read what README says today first).
- `findaline.env.example`: `FINDALINE_3D_RING` commented out, with one line on why it is off.
- Tests: the meta off and on, the 3D page's CSP off (= SECURITY_HEADERS') and on (the origins), the origins equal to
  the catalogue's, the privacy and about texts with the ring off and on, `ViewSettings`' checks; `/` and `/api/jobs`
  keep their headers.

## After wave 3 (2026-11-02)
- **V3a** (`edit.ts`, `walk.ts`, `pin.ts`, `interact.ts` pure and Node-tested, `screen.ts` the overlay): handles on
  a DOM overlay over the canvas, the pin and the athlete's grip there too; `SceneCore.stage`, `View.setControls`;
  the root's `data-edit`, `data-walk`, `data-pin`, the readout's `data-verdict`, `data-colour` for tests. A line's
  verdict (`webbing.ts` `verdictOf`): `fits` (`--clear`), `terrain_only` (`--trees`), `no_fit` (`--bad`, the new
  text `ui.view3d.does_not_fit`: a moved anchor can give a negative clearance).
- **V3b** (`ring.ts`, `ringmath.ts`, `tiles-plugins.d.ts`): `TerrariumMeshPlugin` from `3d-tiles-renderer/three/plugins`
  (its types leave it out), a level of detail of our own by the distance from the patch's centre (the same tiles
  wherever one looks: `RING` in ringmath.ts, 6 km at zoom 12 on the desktop, 3 km at zoom 10 on phones),
  `ImageOverlayPlugin` with `XYZTilesOverlay`/`WMSTilesOverlay`, clipping planes over the patch's data rectangle,
  `Imagery.onChange`; the root's `data-ring`, `data-ring-tiles`, `data-ring-offset`. **Depends on 0.5.3's
  internals:** `RingTerrain` clamps the plugin's private `_maxSourceLevel`; check it on an upgrade. On the test
  tiles (from the clip): 8 terrain tiles 132 KB and 36 imagery tiles 27 KB on the desktop, the edge's offset
  0.21 m median, 0.95 m p90 (phones 1.2 / 5.5 m). Mapterhorn's own sizes, measured 2026-11-05 in Poland at z16 (not at the ring's zooms 10-12): 17-27 KB (flat farmland), 73-125 KB (Żabi Koń), 125-196 KB (Tatras), one z15 tile 121.5 KB; at more than ~165 KB a WebP
  tile the desktop's 9 tiles pass 1.5 MB (the knob: `RING`); about 100k vertices more on the desktop.
- **V3c**: `settings.ViewSettings` (`ring_origin`), `create_app(view=)`, `web.page_csp`, `web.ortho_origins`
  (13 origins today, pinned in `tests/test_public.py::RING_ORIGINS`), `ESRI_TILES_ORIGIN`,
  `MAPTERHORN_ATTRIBUTION`; the approved texts in; README's two sections; `docs/deployment.md` section 8 (the
  coordinator's line). The Mapterhorn texts assume the default `FINDALINE_3D_RING_URL`: another server needs its own
  approved texts.
- **At the merge:** the loaded webbing drawn once more through the terrain, faint (a slope hid the last ~11 m at
  the second anchor, whose handle the overlay draws above the canvas); `preserveDrawingBuffer` (Playwright's WebKit
  showed the frame before the last until another was drawn: the webbing grey after its profile, 2 opens in 4);
  `ui_shots`' `wait:` step as a function (an expression needs eval: the CSP). `view3d.js` 979 KB, 270 KB gzip.
  Full pytest 634 passed (3 skipped: platform), the 3D tests 40 passed after the fixes.
- **For wave 4:** the phone bar at 390 px: the readout's one line scrolls (cut after "clear of the ter…") and the
  imagery control touches the right edge; the iPhone test of the walk's smoothness with `preserveDrawingBuffer`;
  the ring's bytes with Mapterhorn's tiles once its maintainer agrees; CLAUDE.md (code map: view3d's modules, the
  patch endpoint, `ViewSettings`; sync rules: the body's encoder and decoder, the page's CSP and the catalogue's
  orthophoto origins, `RING_ORIGINS`, the Mapterhorn texts behind the switch, the 0.5.3 internals of the ring).

## Wave E: the "Edges" look (2026-11-02, the user's decisions)
A fourth kind of imagery, `edges` (`ui.view3d.imagery_edges` = "Edges"), after `shaded` in the control; the default
stays the first available kind. The look is the prototype's variant M (branch `l3d-edges-proto`, deleted after wave E: its
`viewer/src/view3d/edges.ts` and its changes of `view.ts` and `scene.ts` are the reference; the renders:
https://claude.ai/artifact/G9VFV9yjC3mNNZ4ojWAE5z):
- the terrain on paper: light grey `#eceae4` in the light theme, dark grey `#4a504c` in the dark one (a `--paper`
  token of the page), lit as `shaded`;
- bold lines from a screen-space pass (silhouettes: the distance from the camera jumps, relative 0.012–0.035;
  creases: the normals differ, 1 − dot 0.10–0.28; creases at 0.75 strength) in `--ink` (dark on light, light on dark),
  over the terrain alone (a layer of the chunks; the webbing, athlete and overlay never make edges);
- thin feature edges of the mesh (`EdgesGeometry`, faces turning by more than 28°) in `--muted`, made when the look is
  first chosen and hidden in the other kinds;
- the ring (when on) takes the same look: its tiles on the terrain's layer, on paper, without an overlay.
One agent (VE) on `l3d-wE-edges`; it owns, for this wave: `edges.ts` (new), `view.ts`, `scene.ts`, `scene-api.ts`
(add what the imagery and the ring need, e.g. `setEdges(on)`, the terrain's layer, the paper's colour), `imagery.ts`,
`ring.ts`, `ringmath.ts`, `view3d.css` (the `--paper` token only), `locales/en.json` (`ui.view3d.imagery_edges`), one
sentence in README's "The 3D view of a line", the pages `view3d-edges` (and its dark and phone screenshots come from
`--dark` and the devices) in `tools/ui_shots.py`, the Edges tests in `tests/test_view3d.py` and
`tests/test_view3d_ring.py`, Node tests of pure parts in `tests/test_viewer.py`. Not `main.ts`, `line.ts`,
`walk.ts`, `edit.ts`, `pin.ts`, `screen.ts` (wave 4). Lines one CSS pixel wide at every pixel ratio (the pass samples
at `devicePixelRatio` texels, at most 2); the colour target multisampled at level `full` only; drawn on demand only
(one more render of the terrain and one full-screen pass a frame while Edges is on); disposed, resized and freed on
context loss with the rest. Tests: switching to Edges draws (the root's `data-imagery="edges"`), only on demand, no
CSP violation, back to Shaded removes the pass; the ring's Edge test once with Edges.

## Wave 4 (2026-11-02, started without a stop after wave E: the user's word)
- **V4b, the device test page** (in parallel with wave E; branch `l3d-w4-device`): `tools/device_page.py` with a test
  `tests/test_device_page.py`. `record`: from a scratch data folder with runs (R2 Dolina Bolechowicka and R19
  Lauterbrunnen of `tests/regression.json`, searched there by the agent), the answers of `/api/patch` (steps 1 and 2)
  and `/api/profile` for a few lines of each run, taken from the local app in-process (as the tests do), saved with
  their headers. `serve`: HTTPS on `0.0.0.0` (a self-signed certificate whose SANs hold the PC's LAN addresses, made
  per start, as `tools/ui_shots.py` makes its own), the 3D page as `web.VIEW3D_HTML` gives it with the app's headers
  and CSP (`web.SECURITY_HEADERS`, the page's own), `/app/view3d.js|css` from `viewer/dist`, the recorded answers by
  run, line and step (anything else 404), `/cache/` read-only from the data folder, an index page of the recorded
  lines with links for both levels; `ESRI_API_KEY` put into the page when set (never into a file); GET only, no
  accounts, nothing else of the app. A checklist for the user's iPhone in its docstring (and printed at start): the
  certificate warning, Windows' firewall prompt, open/orbit/zoom, the athlete's slider and the walk, both levels,
  imagery kinds incl. Edges once wave E is in, five minutes without a reload, rotate the phone. It also reports the
  data per open of each recorded line: the patch's bytes per step, the profile's, and the imagery's tiles counted
  by `tiles.ts`' plan with their bytes (cached tiles measured, service tiles sampled): R2 and R19, desktop and phone.
  It owns only those two files (and `.gitignore` if it needs a line); it changes nothing of the app or the viewer.
- **V4a, the phone bar** (after wave E, so with four kinds of imagery): at 390 px the readout fits (shorter readout
  on narrow screens or two lines, never a hidden scroll), the imagery control fits (four kinds: e.g. a native select
  under 600 px), "No imagery" and the notes never overlap the buttons; owns `main.ts`, `line.ts`, `walk.ts`,
  `view3d.css` and the imagery control's markup in `imagery.ts`.
- **The coordinator**: the data per open at R2 and R19 (from V4b's tool), the Edges thresholds on those real patches,
  the visual review, CLAUDE.md (code map, sync rules), `docs/3d-view.md`'s status, full checks, the report.
- **Measured (V4b's `measure`, 2026-11-02)**: R2 took 13.3 MB of imagery a desktop open (5.8 MB a phone open):
  geoportal.gov.pl's HighResolution WMS as a transparent PNG (~83 KB a tile) over every WMTS base tile (~5 KB).
  A WMS limited to the line's corridor (4b3da63) gave 1.6 MB but a patchwork of two flights (the base's darker,
  blurrier imagery around the corridor's): rejected. The same WMS tile as JPEG is ~11 KB (zooms 16-18 at R2).
- **V4c, the orthophoto as the 2D map's cache composes it** (in parallel with V4a; branch `l3d-w4-ortho`): for a
  service with a WMS and base tiles, each tile mirrors `orthophoto.tile_content`: the WMS as JPEG first; all white
  (no imagery there) → the base tile; any white 8×8 block (the coverage's edge) → the transparent PNG over the base;
  else the JPEG alone. The browser's white test (a pure function over the decoded pixels, a small tolerance for
  decoders) matches `orthophoto._white_blocks` on the same pixels; the WMS everywhere again (the corridor rule out);
  a WMS without base tiles as now; our cache first as now. Owns `tiles.ts`, the tile drawing of `imagery.ts`
  (`compose`, the loader; not the control's markup, which is V4a's), `tests/test_view3d_tiles.py`, the imagery
  estimate of `tools/device_page.py measure` (JPEG sizes sampled; base and PNG counted for the white shares) and its
  test. Measure R2 and R19 again; screenshots of R2's orthophoto for a uniform look.

## After wave E and wave 4 (2026-11-02)
- **E (VE)**: `edges.ts` (the pass; thresholds as the prototype's constants; `featureEdges` of our own instead of
  `EdgesGeometry`, which drew the outline and the skirts along chunk seams; the normals from `MeshNormalMaterial`
  per source material, so the ring's displaced and clipped tiles take part; a half-float colour target against
  banding on dark paper: the look needs `EXT_color_buffer_float` or `_half_float` and is offered only then);
  `Scene3D.edgesSupported`, `setEdges`, `edgesOn`, `terrainLayer`, `paper`; the root's `data-edges`,
  `data-imagery`. On real patches: R2's rocks read well; R19's 2 m walls take dense hatching from the mesh's
  feature edges (28°): a higher angle is the knob if wanted.
- **4b (V4b)**: `tools/device_page.py` (`record`, `serve`, `measure`), its test; the recordings of R2 and R19 in the
  coordinator's scratch folder.
- **4c (V4c)**: the orthophoto composed as `orthophoto.tile_content` composes the 2D map's cache (JPEG first,
  `whiteBlocks` with `WHITE_MIN` 250; the corridor rule of 4b3da63 reverted); data of an open (`measure`): R2 2.5-2.6
  MB desktop, 1.2 MB phone (imagery 1.7 / 0.9 MB, was 13.3 / 5.8); R19 3.1-3.2 MB and 0.75-0.85 MB. No white or edge
  tile turned up in R2's samples: the base and PNG path is checked by tests only.
- **4a (V4a)**: under 600 px a short readout (`ui.view3d.*_short`), the imagery as a native select (`.v3-select`),
  notes on lines of their own, narrower buttons; the data credits fold behind the 2D map's "Data credits" toggle
  below ui.css's 767 px (the imagery's and the ring's never fold); `tools/ui_shots.py` writes the clip's credits
  into its run.json too.
- **Open after wave 4**: the user's iPhone test (`tools/device_page.py serve` and its checklist: the walk's
  smoothness with `preserveDrawingBuffer`, Edges on a phone's GPU); Mapterhorn's answer and then the ring's bytes (tile sizes at the ring's zooms 10-12 and other countries' datums
  still unmeasured);
  the 2D map's Edges (roadmap). When the user ends the idea: the tag `history/line-3d-view` and one squash commit
  into `main` (CLAUDE.md, conventions).

## Wave F: the athlete's view (2026-11-02, the user's decisions)
Two camera views besides the orbit one, chosen with a switch in the bar (`ui.view3d.view_orbit` "Orbit",
`view_eyes` "Athlete's eyes", `view_behind` "Behind the athlete"; the orbit stays the default and the only view
where anchors are dragged):
- **Eyes**: the camera at the athlete's eyes (its feet on the loaded webbing + 1.6 m), looking along the line
  towards anchor 2 and a little down at first; the mannequin, its pin and grip hidden; a wider field of view
  (about 70°). **Behind**: the camera a few metres behind and above the athlete, the mannequin in view, looking
  ahead along the line. Both follow the athlete: the slider, dragging it in the orbit view and the walk (the
  webbing's sag moves the camera, as walking would); leaving either view gives back the orbit camera as it was.
- **Looking around by dragging** (mouse or finger) in both views: yaw and pitch of the gaze (eyes) or of the
  camera around the athlete (behind), the orbit controls off meanwhile; the pitch clamped (never upside down).
- **Phone motion** on top (the user's choice; tested later on the user's iPhone): a button (`ui.view3d.motion`
  "Phone motion") shown where `DeviceOrientationEvent` exists; iOS asks for permission
  (`DeviceOrientationEvent.requestPermission()`) inside the button's click; turning the phone turns the gaze,
  relative to how it was held when switched on, the screen's orientation (portrait or landscape) taken into
  account; dragging still adds to it; denied or absent: a short note (`ui.view3d.motion_denied`), dragging only.
- **The server**: the 3D page's own `Permissions-Policy` (every page's sets `accelerometer=()`, `gyroscope=()`,
  `magnetometer=()`): for `/view3d` `accelerometer=(self), gyroscope=(self), magnetometer=(self)`, everything else
  as every page's, chosen per path as `PAGE_CSP` is (`web.py`, a test as the CSP's: other pages unchanged). The
  sensors' readings never leave the browser: nothing stored or sent, so the privacy page stays as it is.
- One agent (VF) on `l3d-wF-walkerview`; it owns `viewer/src/view3d/` modules of the views (new, e.g. `views.ts`,
  `look.ts`, `motion.ts`), `view.ts` (switching the controls), `walker.ts`, `main.ts`, `walk.ts`, `pin.ts`,
  `edit.ts` (only to stay out of the athlete views), `view3d.css`, `scene-api.ts` (what it needs), new `ui.view3d.*`
  texts in `locales/en.json`, the `Permissions-Policy` of `/view3d` in `web.py`, the tests of all that
  (`tests/test_viewer.py` Node tests of the pure parts: the camera poses from an athlete pose, the gaze from a drag
  and from device angles; `tests/test_view3d.py` an Edge check of each view, `data-view`, no CSP violation;
  `tests/test_public.py` or `tests/test_web.py` the header). Not `edges.ts`, not the feature lines of `scene.ts`
  (the coordinator changes the Edges look in parallel), not `imagery.ts`, `ring.ts`, `tiles.ts`.

## Wave F2: zoom in the athlete's views (2026-11-02, the user's decisions)
- **Eyes' field of view as a horizontal angle**, the same on every screen: 60° by default (the user's choice: the
  perspective closest to judging distances on the spot; 70° vertical had made about 106° horizontal on a desktop,
  about 52° on an upright phone). The camera's vertical angle follows from the canvas's aspect
  (2·atan(tan(h/2)/aspect)), again on every resize.
- **Zoom**: Eyes narrows the horizontal angle like binoculars, from about 110° (wide) to about 8° (×8 of the
  default; the indicator shows the factor against 60°, e.g. "×2"); Behind moves the camera nearer or farther
  along its line to the athlete, 1.5 to 30 m (default 5 m; the indicator in metres, the camera still at least 1 m
  above the terrain). Mouse wheel, two-finger pinch, and +/− buttons with the indicator beside the view switch
  (shown in the athlete's views only); each view keeps its zoom while the page is open; the orbit view unchanged.
- One agent (VF2) on `l3d-wF2-zoom`; it owns `look.ts`, `views.ts`, `view.ts` (only what the zoom needs),
  `view3d.css`, new `ui.view3d.*` texts (`zoom_in`, `zoom_out`, the indicators), the tests of all that (Node:
  the vertical angle from a horizontal one and an aspect, the zoom's clamps and steps, the pinch's factor; Edge:
  wheel and buttons change `data-camera`'s angle in Eyes and its distance in Behind, no CSP violation, the phone
  bar still fits at 390-412 px).

## After waves F and F2 (2026-11-02/03)
- **VF** (`look.ts` pure and Node-tested, `views.ts` the switch, the drag and the motion): the view switch first
  in the bar (icons, their names from 600 px on; under 600 px on a row of its own with the phone's motion); the
  eyes 1.6 m over the athlete's feet on the loaded webbing (its mannequin, pin and grip hidden), behind 5 m back
  from its chest along the gaze, never under the terrain; both placed before every frame, so they draw on demand
  as the rest; leaving them gives back the orbit's camera (`View.setOrbit`, `place`). The phone's motion is a
  toggle where `DeviceOrientationEvent` exists and the pointer is coarse; a note when denied or silent for 2 s;
  changes under 0.15° draw nothing. The root's `data-view`, `data-motion`, `data-camera`; `ui_shots` pages
  `view3d-eyes`, `view3d-behind`, `view3d-motion` (Chromium given the sensors' permissions). `web.PAGE_PERMISSIONS`
  as decided; the privacy page unchanged (the readings stay in the page).
- **VF2**: `look.ts` `zoomRange`, `zoomStep`, `zoomBy`, `wheelFactor`, `pinchFactor`, `eyesAngle`,
  `behindDistance`, `verticalFov`, `cameraFov`, `zoomLabel`; the eyes from 110° to ×8 of 60° (about 8.3°); the
  wheel kept from the page in the athlete's views only; a pinch turns nothing until every finger is lifted; a drag
  in the eyes turns by the camera's vertical angle per stage height, so the world follows the finger at every
  zoom; `data-camera` adds the horizontal angle and the distance to the point looked at.
- **At the merges**: the Edges' walls back at 35 % (`WALL_OPACITY`, the user's choice from the orbit videos);
  `test_view3d_interaction[full]` failed once under load (wave P); the athlete's slider about 95 px on a Pixel 7
  in the athlete's views (wave P).
- **`main` merged into the branch on 2026-11-03** (1056134: new sources batch 2, obstacles on rock, performance
  round 3's wave 1): the ring's orthophoto origins 13 → 21 (`RING_ORIGINS`), `tests/test_patch.py::
  test_patch_loads_no_numba` (the quick lane never loads numba, the patch neither); the profile of a run saved
  after 212c7a0 applies its obstacle rule (`Plan.obstacles` in run.json), so the 3D view's verdict follows it.
  Later that day the branch was rebased onto `main`, a432d15 and then edca9a1 (also line picking on the map,
  performance round 3's wave 2, the test lock's slots, the public grid limit, new sources batch 3), which left
  no merge commits: the merge's own changes are the commit 390c051.

## Wave P: polish after wave F2 (2026-11-03)
The coordinator merges `main` into the branch meanwhile (new sources, obstacles on rock, performance round 3; none
of this wave's files) and writes the docs. One agent (VP) on `l3d-wP-polish`:
- **The phone bar in the athlete's views**: since F2 the athlete's slider is about 95 px wide at 412 px (Pixel 7)
  beside the zoom's −, indicator and +. Give it back at least the width it had in those views before F2 (measure
  at eaea8fd), keeping the user's decision (the zoom's buttons and indicator beside the view switch, in the
  athlete's views only), at 390-412 px without a horizontal scroll; the orbit view's bar and the desktop's as they
  are.
- **The look hint names the zoom**: `ui.view3d.look_hint` becomes "Drag to look around, scroll to zoom." and a new
  `ui.view3d.look_hint_touch` "Drag to look around, pinch to zoom." is shown where the pointer is coarse (the test
  the page's level uses); `motion_denied` stays.
- **The iPhone checklist** (`tools/device_page.py` `CHECKLIST`): the athlete's views (Eyes and Behind, dragging to
  look, the slider and the walk carrying the camera), Phone motion (iOS asks inside the button's tap; turning the
  phone turns the gaze, in landscape too; a denial shows the note; with the self-signed certificate iOS may refuse
  the sensors: to be noted, not a failure of the page), the zoom (pinch and +/− in both views, the indicator), and
  Edges without "(once wave E is in)".
- **The flaky `test_view3d_interaction`**: `[full]` failed once on 2026-11-03 while three sessions ran pytest and
  passed alone; its assertion was not kept (an earlier failure, on 2026-11-02, was the walk's: `walked` 0 after
  half a second, no frame drawn). Reproduce it under load (several copies at once), then wait for conditions with
  deadlines instead of fixed times; never loosen what it checks.
- It owns `view3d.css`, `views.ts` and `look.ts` (for the hint and the bar only), the two texts in
  `locales/en.json`, `tools/device_page.py` and its test, `tests/test_view3d.py` and `tests/test_viewer.py` (where a
  Node test needs it); `viewer/dist` rebuilt. Not `web.py`, `jobs.py`, `search.py`, `CLAUDE.md`, `README.md` or this
  contract (the coordinator's, merged with `main` meanwhile). Checks: tsc, `node build.mjs`, `tests/test_viewer.py`,
  `tests/test_view3d.py`, `tests/test_device_page.py`, and `tools/ui_shots.py`'s 3D pages on both phones in Eyes and
  Behind, light and dark (the screenshots' folder in the report; never with Esri's imagery chosen).

## After wave P (2026-11-03)
- **VP** (52edd35): under 600 px a break before the views' switch (`.v3-toolbar::before`, the rows' gap as margins,
  so it adds no height); the athlete's slider at 412 px (Pixel 7) 73.7 px before F2 and at e340305 (the switch
  shared its row, F2 had not shrunk it), 187.7 px in the athlete's views after; at 390 px (iPhone 13, WebKit) 159.7
  px throughout. The look hint names the zoom (`look_hint`, `look_hint_touch` where the pointer is coarse).
  `tools/device_page.py` served `/view3d` with every page's Permissions-Policy, which turned the motion sensors
  off: now `web.PAGE_PERMISSIONS` (its test checks it); its checklist has the athlete's views, Phone motion and the
  zoom. `test_view3d_interaction` was not reproduced under load (12/12 and 24/24 with CPU burners); its script
  polled with plain timers, under which headless Edge draws no frame unless something loads (the canvas's redraw
  after the readout fills in places the handles it drags): it polls with a small fetch and drags once no frame
  came for a second (15 s limit, `settled` asserted).
- **At the merge (fbed384, the coordinator)**: the break in the orbit too (its slider 74 px at 412 px beside the
  switch; now as wide as in the athlete's views, the bar as high in every view); the look hint at the phone level
  as well, in place of its note (`v3-phone-note`, hidden in the athlete's views as the anchors' hint is), so the
  bar keeps its height when the view changes.
- **To watch on the iPhone** (checklist item h): in Playwright's WebKit a bar 4 px higher after a view switch left
  the canvas blank while frames were counted (fixed by the constant height); a resize of the canvas, e.g. turning
  the phone, deserves a look.

## After the rebase onto main edca9a1 (2026-11-03)
New sources batch 3 (main 07207a6) brought two options of an orthophoto's WMS, `OrthoService.wms_version` ("1.1.1":
EPSG:4326 in lon-lat order only, Slovenia's and Iceland's services) and `wms_crs` ("EPSG:3857": Iceland's
gis.natt.is serves Web Mercator only, and answers PNG when JPEG is asked). The 3D view asks them as
`orthophoto._get_map` does:
- `tiles.ts` `wmsTile`: version 1.3.0 with `crs` EPSG:4326 in lat-lon order, 1.1.1 with `srs` in lon-lat order;
  EPSG:3857 the tile's Mercator box (`mercatorBox`, `orthophoto.mercator_box`), x before y in both;
  `tests/test_view3d_tiles.py::test_wms_versions_and_crs_as_the_cache_asks` compares the four combinations with the
  server's parameters. The JPEG asked is drawn over white (`TileImage.white`, `imagery.ts` `drawImage`; the white
  test's probe too), as the server lays a PNG answer on white (`orthophoto._on_white`): its parts without imagery are
  white in our cache and in the service's tiles alike (`test_wms_tiles_drawn_over_white`).
- The ring: `ringmath.ts` `overlaySpecs` gives a WMS's `version` and `crs`, which 3d-tiles-renderer's
  `WMSTilesOverlay` takes (its `WMSImageSource` writes SRS or CRS and the axis order of each). A PNG answer's
  transparent parts show the ring's own colour there (the library composes the overlays; the far field only).
- `mapping.ortho_entry` (the store's head, data.js's before store wave 4, and the patch's meta) writes both options since 07207a6;
  `RING_ORIGINS` 21 → 27 (Svalbard's npolar, Iceland, Brandenburg, Schleswig-Holstein, Queensland, Slovenia).

## The iPhone test (2026-11-03)
The user opened the device page (`tools/device_page.py serve`, at 1428dfe) on their iPhone (iOS 18) over the
home network: 15 lines recorded from five runs (Dolina Bolechowicka, Gryffenbach, Mürren's rim, Kozie Czuby,
Serra de Bernia), each at the levels phone and full, with the checklist of wave P (the athlete's views, Phone
motion, the zoom, the phone turned, five minutes open). The user's verdict: "Looks good. Everything works."

## Round 2 (2026-11-05, the user's nine points)
After using the view the user listed nine points. Branch `view3d-round2` from `main` 94f1777, the agents'
branches `v3r2-<name>` from it, each in its own worktree `.claude/worktrees/v3r2-<name>`. The coordinator owns this
contract, `docs/`, `CLAUDE.md`, `README.md`, `viewer/src/view3d/scene-api.ts` and `chrome.ts`, `package.json` and its
lock (no new dependency is expected: report a need), and merges. The mock-up the decisions were taken on:
https://claude.ai/artifact/R7B3LuhJyj9pboyDk5JeXX.

**Decisions (the user's, 2026-11-05: the recommendations of the mock-up)**
1. *The athlete's marker*: the pin's tip stands above the straight (unloaded) webbing at the athlete's place,
   about 14 px over it (over the head where that is higher), with a thin half-transparent leader from the
   head to the tip; shown as before (while the athlete is under 20 px high, never in the Eyes view); the
   unloaded webbing's opacity 0.4 → 0.25.
2. *The imagery's counter*: in the activity pill at the top's middle of the stage (a spinner, "Imagery 12 / 84", a
   small bar), no longer a text of the toolbar. The same pill shows the other waits of round 2.
3. *"Only valid lines"*: a switch; with it on, the reach of the fixed anchor (where the other anchor may stand) is
   an overlay on the terrain and the dragged handle rests on valid samples only. Valid: the clearance as
   `/api/profile`'s verdict gives it (over the terrain; "over trees" a class of its own) and the run's limits of
   length and height difference; none of the search's anchor rules (slope, prominence, drop, wall angle). Computed
   by the server (`/api/reach`); its engine is chosen after agent M's measurement.
4. *The profile*: the 2D result's chart (`viewer/src/Profile.tsx`) in a card over the stage's bottom, folded by
   default, its state kept in the browser; the chart's cursor and the athlete follow each other.
5. *Saving a line*: into the favourites at once, no folder asked; the found line is the 2D result's own
   favourite, a moved line a favourite of its new anchors; the 2D result opens a favourite that is not among the
   run's lines as a measured line; "Back to the map" and "Copy link" carry the moved anchors.
6. *The credits*: a clearly readable box whose data credits fold behind "Data credits" at every width, the state
   kept in the browser; the imagery's and the ring's credits never fold (the providers' terms).
7. *Several lines*: the user's favourites of the run inside the patch (a switch "Saved lines") and the lines of the
   same spot handed over by the 2D result in the address (`&also=`), at most 20, as thin unloaded webbings in their
   stored verdict's colour with a label; a click makes one the active line. The patch stays as it is.
8. *Trees and buildings*: the run's obstacle surface less the terrain as a block of its own, asked for only when
   the switch goes on, drawn as a half-transparent canopy mesh; no switch for a run without a surface model.
9. *Lines from a point*: a tool; a click on the terrain asks `/api/reach` for that point and shows the overlay, a
   fan of webbings to the representatives and their list (length, clearance, height difference, over trees); the
   representatives are the 2D result's spots (`grouping.ts`); level `full` only.
0. *Where the new controls stand*: a tool strip at the stage's top left (`Scene3D.tools`), icons alone at the phone
   level and under 600 px; the bar below keeps the athlete, the walk, the imagery and the views.

**In the base already (the coordinator, before wave 1)**
- `scene-api.ts`: `Scene3D.activity` (`set(id, text, fraction?)`, `clear(id)`: the entry set last shows),
  `Scene3D.tools` (`add({id, label, icon, order, toggle?, onClick})` → `ToolButton` with `setPressed`, `setLabel`,
  `setIcon`, `remove`; `icon` is the `d` of a path in a 16 × 16 box), `Scene3D.card` (the slot of the card, in the
  column `.v3-bottom` under the credits, so the credits stand above an open card); `chrome.ts` implements the first
  two, `main.ts` `frame` makes the elements (`.v3-activity`, `.v3-tools`, `.v3-bottom` > `.v3-credits`, `.v3-card`).
- `line.ts` `LineView`: `onAnchors(fn(anchors, edited))` after every `setAnchors`, `onProfile(fn(profile | null))`
  after every `setProfile`, the fields `edited` and `profile`.
- The tools' ids and order: `valid` 1, `point` 2, `trees` 3, `others` 4, `profile` 5, `save` 6.
- Activity ids: `imagery`, `profile`, `reach`, `trees`.
- Texts in `locales/en.json`: `ui.view3d.tools`, `.activity_imagery` (`{{done}}`, `{{total}}`),
  `.activity_profile`, `.profile`, `.profile_hide`, `.profile_waiting`, `.save`, `.save_moved`, `.saved`,
  `.saved_moved`, `.saved_moved_short`, `.save_failed` (`{{message}}`), `.copy_link`, `.link_copied`. A text that
  is missing: add it under `ui.view3d.*` and name it in the report.

**Wave 1** (in parallel)

| Agent | Branch | Points | Owns |
| --- | --- | --- | --- |
| U1 | `v3r2-ui` | 1, 2, 6 | `viewer/src/view3d/` `pin.ts`, `line.ts`, `interact.ts`, `webbing.ts`, `imagery.ts`, `scene.ts` (`creditsBox` only), `view3d.css`; its Node tests in `tests/test_viewer.py`; `tests/test_view3d.py` |
| U2 | `v3r2-profile` | 4, 5 | new `viewer/src/view3d/profilecard.tsx`, `save.ts` and a stylesheet of their own imported by them (not `view3d.css`); `viewer/src/view3d/main.ts`, `page.ts`, `decode.ts` (`PatchMeta`); `viewer/src/Profile.tsx`; `viewer/src/result/model.ts` and a new module for `measuredLine`; the profile's rules of `viewer/src/result/view/result.css` moved to a stylesheet both bundles import; `viewer/src/app/c/` where the 2D result opens a favourite; `search.py` (`patch_of_line`'s meta only); `tests/test_patch.py`, a new `tests/test_view3d_profile.py`, `tests/test_shell_c.py` |
| M | `v3r2-reach-measure` | 3, 9 | new `tools/perf_reach.py`, `tests/test_perf_reach.py` (a measurement, nothing of the product) |

- *U1, the marker*: a pure function of `interact.ts` gives the pin's tip from the screen points of the athlete's
  head and of the unloaded webbing above the athlete (Node-tested); the leader is an element of the overlay placed
  through the CSSOM; `data-pin` as before.
- *U1, the pill*: `imagery.ts` reports its tiles through `scene.activity.set("imagery", t("ui.view3d.activity_imagery",
  …), done / total)` (at most every `COUNT_MS`) and clears it when done or stopped; `.v3-imagery-status` goes.
  The loading stages before the terrain is drawn (`main.ts` `Stage`) stay as they are.
- *U1, the credits*: `creditsBox` folds the data credits at every width behind the existing "Data credits" button
  (`ui.credits.toggle`), open by default on screens of 768 px and wider and folded under it, the user's choice kept in
  `localStorage` (`findaline.view3d.credits`, try/catch, the page right without it); 12.5 px type on the surface's
  full colour with a border and the shadow, inside the stage's corner; the imagery's and the ring's entries always
  in sight.
- *U2, the patch's meta*: two more keys, `slope` and `leash_fall`, the run's as data.js writes them (what
  `Profile.tsx`'s formula model needs); `decode.ts` `PatchMeta` and `tests/test_patch.py` with them. The body is
  not touched.
- *U2, the card*: `ProfilePanel` rendered into `scene.card` with `render` of `preact` (never `preact/compat`),
  `compact`, behind the tool `profile`; a `Line` for it from the profile and the anchors through the moved
  `measuredLine`; its hover sets the athlete (`line.setWalker`), whose moves set its cursor (a new
  optional prop of `ProfilePanel`; the 2D result's chart unchanged without it); a new profile (`line.onProfile`) redraws
  it, between a move and its profile it shows `ui.view3d.profile_waiting`. Folded by default, kept in `localStorage`
  (`findaline.view3d.profile`). The 2D result must look as before: its chart's rules only move files.
- *U2, saving*: the tool `save`; the token from `GET /api/runs/<run>/favourites` (`favourites.ts`
  `loadRunFavourites`), the POST through `saveFavourite`; the found line's key is the page's `line` exactly as the
  address gives it (the 2D result's key), a moved line's `lineParam` of its anchors; the values from the profile
  (`favouriteData` of the measured `Line`). Pressed while the current line is saved, pressed again it removes it.
  The readout's "edited" text becomes `ui.view3d.saved_moved` while a moved line is saved (`line.ts` is U1's: do it
  from `save.ts` through the readout's element, or ask the coordinator for a hook). A failure shows
  `ui.view3d.save_failed` in the readout's place for errors. `page.ts` `backUrl(page, line?)` and a "Copy link"
  button in the top bar (`navigator.clipboard.writeText` inside the click, its rejection caught) carry the current
  line. In the 2D result `model.openLinked` measures a line that is not among the run's (where the map may ask
  profiles) instead of only saying so. Stored data: a favourite's row as today, no new field, no migration.
- Checks for both: `node node_modules/typescript/bin/tsc --noEmit`, `node build.mjs`, `tests/test_viewer.py`,
  `tests/test_view3d.py`, `tests/test_view3d_tiles.py`, `tests/test_view3d_ring.py`, `tests/test_patch.py`; U2 also
  `tests/test_shell_c.py` (alone: it times out now and then on `main` too) and `tests/test_units.py -k "catalogue
  or labels"`; no CSP violation on the 3D page; the size of `view3d.js` gzip in the report.

**After M (2026-11-05)**: `tools/perf_reach.py` (23ab1ae) measured the reach of one anchor on the Żabi Koń clip and
three real runs (the machine shared, medians of three): a batched numpy evaluation and `linesearch.evaluate_lines`
both give exactly `helpers.evaluate_line`'s validity and clearance; on a patch of 1537² at 1 m numpy takes 26 s
(formula) to 122 s (sag, 1.65 M targets) for every sample, the kernel on two threads 2.3 s and 17 s, on every second
sample 0.8 s and 4.4 s; step 1 for the patch 0.5 to 1 s more, the sag table 2.4 to 3.7 s once a process; numba costs
the lane about 5.5 s of compiling once (cold cache) and 41 MB; an answer deflates to 2 to 3 KB. The spots rule gives 1
to 27 representatives a point. The full tables: the user's `local/view3d-round2-2026-11-05/reach-measure/`.
**The user's choice: the numba kernel, the lattice by the number of targets** (every sample up to about 300 000
targets, every second one above).

**Wave 2**

| Agent | Branch | Points | Owns |
| --- | --- | --- | --- |
| S | `v3r2-server` | 3, 8, 9 (server) | `search.py` (new functions; not `patch_of_line`'s meta, which U2 and the coordinator change), `jobs.py`, `web.py`, `settings.py`, `warmup.py`, `README.md`'s rows of the limits, `error.*` texts of `locales/en.json`; new `tests/test_reach.py`, `tests/test_canopy.py`; the rows of the new route in `tests/test_public.py`, `tests/test_units.py` (the `rate_` kinds) |
| R | `v3r2-reach` | 3 (page) | `viewer/src/view3d/` `edit.ts`, `scene.ts`, new `reach.ts` (pure) and `overlay.ts`, a stylesheet of its own; new `tests/test_view3d_reach.py` |
| V | `v3r2-canopy` | 8 (page) | new `viewer/src/view3d/canopy.ts` (and a pure part of its own), a stylesheet of its own if needed; new `tests/test_view3d_canopy.py` |
| P | `v3r2-point` | 9 (page), after R | new `options.ts` (pure), `fan.ts`, `optionlist.ts` |
| K | `v3r2-others` | 7, after U2 | new `others.ts` (pure), `otherlines.ts`; `page.ts`; `viewer/src/app/c/ResultPage.tsx` |

`main.ts` stays the coordinator's in wave 2: a module exports `create…(scene, line, …)` and the coordinator calls
it at the merge; a module reads the run and the line of the page from `page.ts` `currentPage()`.

*`GET /api/reach`* (S; the page: R and P)
- Query: `run`, `line` and `step` exactly as the page asked `/api/patch` (they name the patch), `anchor`
  (`<lat>,<lon>`, 7 decimals: the fixed point) and `as` (1 or 2: which end of the line the fixed point is). Header
  `X-Findaline-Reach: 1`. Checks in `/api/patch`'s order, the anchor's too (`reach_anchor`: outside the patch or over
  no data); its own rate (`reach_rate`, `"12/minute;200/hour"` on the public site, 429 `rate_reach`); the quick lane's
  kind `reach`.
- Grid: the patch's square at step 1 rebuilt as `patch_of_line` builds it, but with the run's obstacle rule
  (`plan.obstacles` as `profile_of_line` sets it). The fixed anchor is the pixel holding the point. Targets: the
  samples of a lattice (every `lattice`-th row and column from the first) within the run's limits of length and
  height difference as `linesearch._pairs` tests them; `lattice` 1 while they number at most `REACH_FULL_TARGETS`
  (300 000), else 2.
- A target's value: the line between the two pixels evaluated as `helpers.evaluate_line` decides it, **in the
  order the page will ask `/api/profile`** (`as` 1: the fixed point first; 2: the target first), so the mask and the
  verdict after a release agree (the two directions differ: up to 1.7 m of clearance under the sag model). The
  run's surface mode holds: where it rejects, a line over trees is not valid; where it marks, it is valid with the
  flag. None of the search's anchor rules.
- Engine: `linesearch.evaluate_lines`, imported inside the function: the quick lane loads numba at its first reach
  task only (`tests/test_patch.py::test_patch_loads_no_numba` stays as it is), on `REACH_THREADS` (2) threads.
- Answer: as the patch's, `uint32 LE N | N bytes of JSON meta | the deflated values`. Meta: `width`, `height` (the
  lattice's samples), `lattice`, `res`, `left`, `top` (the patch's at step 1: value (i, j) belongs to the patch's
  sample (i·lattice, j·lattice), whose centre is at `left + (j·lattice + 0.5)·res`, `top − (i·lattice + 0.5)·res`),
  `anchor` (`{x, y, h}`: the fixed pixel's centre and height), `as`, `min_length`, `max_length` (the run's), `valid`
  and `trees` (counts), `quantum` (0.5), `sha256` (of the deflated values). Values: one uint8 a sample, row-major
  from the top: 0 not valid; else the low 7 bits `min(127, ceil(clearance / quantum))` (at least 1) and the high
  bit set when the line passes over trees or buildings; zlib. In the quick table `{"meta": …, "mask": "<base64url>"}`
  (`Redact.RAW`).
- Tests: the mask against `search.profile_of_line` for a sample of targets in both orders (valid exactly where the
  profile's `min[1] > 0`, the flag where `min_nmpt` says so, the clearance within the quantum); the limits; the
  lattice's switch; the route's access rule, rate and error codes; a reach after `warmup.warm_up` compiles nothing
  (or, if that cannot be had, the report says what the first reach costs).

*The block of trees and buildings* (S; the page: V)
- `GET /api/patch` with `part=canopy` (the same checks, rate and quick kind as the patch; `run`, `line`, `step` as
  the page's patch): the answer is framed as the patch's with the meta `part` ("canopy"), `width`, `height`,
  `step`, `res`, `left`, `top` (the patch's own for that request), `quantum` (0.5), `min_height` (1), `rule` (the
  run's obstacle rule, null without one), `cells` (samples above 0), `sha256`. Values: one uint8 a sample,
  row-major from the top: the run's obstacle surface (`obstacles.obstacle_surface` of its rule; without a rule the
  surface model as it is) less the terrain, in units of `quantum` rounded, 0 below `min_height`, over no data and
  on bare pixels, capped at 255; zlib. A run without a surface model: 400 `patch_no_surface`.
- The patch's meta gets `surface` (true when the run has a surface model): the coordinator adds it after U2's merge;
  until then the page reads it as an optional field.

*R, the switch and the overlay*: the tool `valid` (order 1, a switch). On: the reach of each anchor as the fixed
one is asked (one request at a time and never while a profile is in flight: the public site allows one waiting
quick task a user), the activity `reach` meanwhile; the overlay (`Scene3D.setOverlay`: a picture over the whole
terrain, `--ok` at about 45 % where the line fits, `--trees` where it passes over trees; implemented in `scene.ts`
by R, not drawn in the edges' pass) shows the reach of the anchor that stays while a handle is dragged, and of
anchor 1 before any drag. A dragged handle goes to the centre of the nearest valid sample near the pointer's hit
(a pure function of `reach.ts`), else it stays where it was; after a release the profile is asked as before and
then the moved anchor's reach again. Off: everything as today. A failure shows `ui.view3d.reach_failed` and the
handles move freely. `edit.ts` also exports what P and K need: setting a line's anchors from outside (the found
anchors kept for "Back to the found line") and reading the current one.

*V, the canopy*: the tool `trees` (order 3, a switch) only when the patch's meta has `surface`; on: the block is
asked once (`download.ts`, the activity `trees`), checked against its sha256 and kept; drawn as a half-transparent
lit mesh in `--tree-fill` on a regular lattice of about 2 m (4 m at the phone level, coarser until it fits the
triangle budget it reports), a cell drawn where the canopy is at least `min_height`, its top at the terrain's
height plus the cell's largest value; never a pick target, not in the edges' pass. A failure shows
`ui.view3d.trees_failed` and the switch goes off.

**After U1, U2, V and R (2026-11-05)**: merged in that order (fce8f5f, 12817bf, 960cbe0 and R's ac7d030). The
coordinator added the patch's `surface`, `LineView.key` (the key of a line taken from outside, `setAnchors`' third
argument: `save.ts`' current key and `edit.ts`' profile request use it) and `Edit.setAnchors(anchors, key?)`.
R's overlay is one more mesh a chunk on the chunk's own buffers (kept once made: freeing a geometry that shares
buffers would free the chunk's); its snap radius is 28 px at the hit's distance, at least 1.5 cells, at most 80 m;
`data-reach` names the fixed anchor whose reach shows. V's canopy: cells of 2 m (4 m at the phone level), coarser
until 100 000 vertices (43 000) hold it (a wood over a whole patch of 1537²: 6 m cells, 134 000 triangles); a
depth-only pass before the colour pass at 70 %. U2 added `ui.view3d.profile_rigging` and, in the 2D result,
`ResultColumns.tsx`'s part of opening a link to a line outside the run. Under the machine's load
`test_view3d_draws_the_line` and the ring tests fail now and then with no first frame drawn, on an untouched `main`
as well (1 of 3 runs): not this round's.

**Wave 2b** (K and P in parallel; each owns the files of its row, `main.ts` stays the coordinator's)

| Agent | Branch | Point | Owns |
| --- | --- | --- | --- |
| K | `v3r2-others` | 7 | new `viewer/src/view3d/others.ts` (pure), `otherlines.ts`, a stylesheet of their own; `save.ts`, `page.ts`; `viewer/src/app/c/ResultPage.tsx` (and the model's method it needs in `viewer/src/result/model.ts`); new `tests/test_view3d_others.py` |
| P | `v3r2-point` | 9 | new `viewer/src/view3d/options.ts` (pure), `fan.ts`, `optionlist.ts`, a stylesheet of their own; `edit.ts`, `overlay.ts`, `reach.ts` (what the tool needs added to them); new `tests/test_view3d_point.py` |

*K, several lines* (`createOthers(scene, line, edit, …)`, both levels):
- The lines: (A) the user's other favourites of the run, from the one favourites request `save.ts` already makes
  (expose its answer; never a second request); (B) the lines of the address, `&also=<line>;<line>…` after `line`
  (each `lat1,lon1,lat2,lon2`; `page.ts` `PageRequest.also`, at most `OTHERS_MAX` = 20 kept; "Copy link" carries
  them, "Back to the map" does not). The 2D result's "3D view" link adds the other lines of the opened line's spot
  in the model's order of the group, at most 20.
- Drawn: a line whose two anchors lie in the patch over terrain data (lon/lat to grid metres by the inverse of the
  meta's affine, a pure function; the heights from `scene.heightAt`), not the active line, at most 20: the
  address's first in their order, then the favourites nearest the active line's middle. Each as its unloaded
  webbing only, 2 px at about 60 %: a favourite in its stored verdict's colour where the favourites request gives
  its values (`--clear`, `--trees`, `--bad`), else and for the address's lines `--muted`; a label in the overlay
  at about 70 % of the line with its length (a favourite's with a star), placed after every frame drawn, hidden
  outside the orbit view.
- The address's lines show from the start. The tool `others` (order 4, a switch, `ui.view3d.others`) shows and
  hides the favourites; offered when the run has another favourite; on with none of them in the patch: the note
  `ui.view3d.others_none`. Its state is not kept.
- A click on a label makes that line the active one: `edit.setAnchors(anchors, key)` (the athlete, the handles, the
  profile of that key; saving shows it saved when it is a favourite). The line that was active, when it has a key
  (the found line's is the page's `line`, else `line.key`), is drawn among the others from then on; "Back to the
  found line" works as before.
- The root's `data-others`: the number of other lines drawn.

*P, lines from a point* (`createPoint(scene, line, edit)`, level `full` only):
- The tool `point` (order 2, a switch, `ui.view3d.point`). On: the note `ui.view3d.point_hint`; a click on the
  terrain (the primary button pressed and released within a few pixels: a drag still turns the camera) picks the
  point by a raycast on `pickTargets` and asks its reach, `anchor` the point and `as` 1, through the same lane as
  the switch "Only valid lines" (never two quick requests at once, never beside a profile request), the activity
  `reach` meanwhile. While the tool is on its overlay replaces the switch's.
- With the answer: the overlay of that reach; a marker at the point; the representatives; a fan of their unloaded
  webbings from the point (thin, about 55 %, `--clear` or `--trees` by the class, the one under the pointer or the
  list's pointer full and thicker); and their list in a panel at the stage's right (scrolling inside itself, never
  wider than the stage): the title `ui.view3d.point_title` with their number, columns `ui.view3d.point_length`,
  `.point_clear` (the mask's clearance, an upper bound within its quantum: shown with "≤" or "about", say which),
  `.point_dh` (the target's height less the point's, signed) and `.point_trees`; a click on a column's head
  sorts by it; rows and webbings highlight each other.
- The representatives (`options.ts`, pure): the candidates are the valid samples of the mask as lines from the
  point (at most the 20 000 of the largest clearance); the representatives are the groups' first lines of
  `viewer/src/grouping.ts` `groupLines` over those candidates with the run's grouping distance (if the patch's
  meta does not carry it: read it as an optional field of the meta with the parameter's default, and say so; the
  coordinator adds it), lines clear of trees before lines over them, at most `FAN_MAX` = 40.
- A click on a row or on a webbing's end makes it the line: `edit.setAnchors([point, target])` (no key: a moved
  line), the tool goes off, its overlay, fan and list go, the profile is asked as for any moved line. Off without
  a choice: everything of the tool goes and the switch's overlay returns if it is on. A failed request:
  `ui.view3d.reach_failed`.
- The root's `data-point`: the number of representatives shown ("" while the tool is off).

**After S, K and P (2026-11-05)**
- **S** (efeea3d): `search.reach_of_anchor`, `canopy_of_line` and `_patch_plan` (the patch's square, repeated
  beside `patch_of_line` so as not to touch it: to be folded into one), the quick kind `reach`, `GET /api/reach`,
  `/api/patch?part=canopy`, `Limits.reach_rate`. The reach calls `linesearch.evaluate_lines` with the fixed anchor
  and the targets as `[0, k]` (`as` 1) or `[k, 0]` (`as` 2), on two threads set for the call and restored after it;
  a reach compiles nothing after `warmup.warm_up`; numba loads at the lane's first reach (4.1 s for it on the clip
  with the sag table, 0.6 s afterwards; the canopy 0.3 s; answers about 2 KB and 190 KB at step 1); the reserve of
  `search.slot_memory` covers it (about 90 MB at the first reach, 40 MB a call). `step` of `/api/reach` is checked
  and unused (the grid is step 1); a damaged answer is `patch_damaged`; the route counts in nginx's group `api`.
- **K** (7876c7e): the per-run favourites request gives keys and folders, no values, so other saved lines are
  `--muted` until one was the active line (its profile's verdict is kept for its colour). Of the 20 lines the ones
  that were active come first (at most 5), then the address's, then the favourites nearest the active line: a
  line visited is not crowded out (K's choice against the contract's "the address's first"). New texts
  `ui.view3d.other_label`, `.other_make`.
- **P** (842a4e7): the tool's hint, failure and list stand in its own panel at the stage's right, under the pill;
  a pick is a press and release within 5 px with the primary button and no modifier in the orbit view; Escape
  switches the tool off; the list's clearance reads "≤ 2.0 m" (the mask's upper bound within its quantum); `group_by`
  is "clearance". The lane got a third slot for the point's reach; `data-reach` is "point" while its overlay shows,
  `data-fan` the webbings drawn. New texts `ui.view3d.point_m`, `.point_clear_value`, `.point_clear_title`.
- **The coordinator**: `main.ts` creates every module; the patch's meta carries `group_distance`;
  `Credits.fold()`: opening the profile's card folds the data credits, which open covered the line beside the
  card; the chart's athlete line follows `--ink` (it was near black on the dark surface, in the 2D result too); a
  lower chart at the phone level; `ui.view3d.loading_imagery` removed (the pill's `activity_imagery` took its
  place); `tests/test_view3d_flow.py` runs the page against the app's own routes (the reach of anchor 1 and the
  canopy arrive and show); `tools/ui_shots.py` has the pages `view3d-profile`, `-valid`, `-trees`, `-point`,
  `-others`, its sample run given the clip's surface model.
- **Checked**: on the clip the found line's second anchor is a valid sample of the reach of its first (clearance
  within 4 m; with the surface model marked over trees); of 245 valid samples 15 lie within 10 m of it: the reach
  of real terrain is sparse, small spots on rims and towers, not areas.
- **Tests on the merged branch**: every test of the 3D view with the server's of the round 147 of 150 (the three:
  the several-lines tests' handle on the wired module, fixed; `test_view3d_edges[full]` once, passing alone);
  `tests/test_public.py`, `test_web.py`, `test_units.py`, `test_entry_points.py`, `test_keys.py` 339 passed, 1
  skipped; `tests/test_shell_c.py` 7 passed. `view3d.js` 310 KB gzip (283 KB before the round).
- **Open**: `tools/device_page.py` records the patch and the profile only: on its phone page the favourites, the
  canopy and the reach have no answers (the tools hide or fail with their note); `_patch_plan` beside
  `patch_of_line`; a favourite's values for the other lines' colours would need the favourites request to give
  them; the other lines of the run's spots inside the patch (docs/3d-view.md, "Several lines in one view", C).
- **After the user's try of the branch (2026-11-05)**: imagery tiles that fail are named in the pill
  (`Activity.notice` with "Try again", `data-imagery-failed` on the root), a chunk without any tile is shaded, and a
  service failing `REFUSED_AFTER` (8) times in a row is not asked on (`imagery.ts`). The cause seen: Slovakia's
  orthophoto WMS dropped 148 of 260 requests asked six at once; what is left to measure and decide is in
  docs/roadmap.md, "To check" ("Slovakia's orthophoto WMS drops requests asked six at once").

## Step 3c, group B: the pilot's look (2026-11-19)
The UX and UI design task brought the app's accepted look to this view with its layout kept (docs/DESIGN.md, "The
pilot's look", rows 40 to 49). Of the decisions above, these moved: the credits' box (round 2, U1) is 13 px type on the
surface, raised without an edge, its "Data credits" button a 44 px target on a touch screen; the imagery's counter (round
2, decision 2) reads "Imagery 12 of 84"; the labels of other lines (decision 7) are pills of at least 28 px with a 44 px
target on a touch screen, as are the fan's dots and the anchors' handles (their drawn sizes stay); the list's column
"Over trees" and its clearance "up to 2.0 m"; the tool strip (decision 0) keeps its place and its icons alone at the
phone level, its buttons 44 px wide on a touch screen; the phone's bar keeps its rows and its equal height in every view.
Three layout questions of the phone (the bar and the strip held sideways, the strip over the card, the notes under the
bar) were answered by the user on a mock-up: the next section.

## Step 3c, group B: the phone's layout (2026-11-19)
The user picked one option for each of three questions on a mock-up (docs/DESIGN.md rows 37 to 39;
`tests/test_view3d_layout.py` fails when one is taken out). Each moves decisions recorded above.
- **A phone held sideways and a touch tablet: one row** ("A: one row"; of a tablet upright, after the design review's second look, the user, 2026-11-20: "C: the one-row bar of a phone held sideways"). On a touch screen wider than 600 px at the phone level (a touch tablet at its default level, a phone held sideways) or at most 480 px high (a phone held sideways at the full level) the bar is the readout's line (its sentences, not the short form), ONE row and the safety sentence's line (the next but one bullet); the row: the views' switch as icons, in the athlete's views the zoom and the phone's motion, the slider, the walk, the speed, the imagery's select. Moved: the phone bar (waves 3 and 4: "the slider and the imagery control in one row") gains the views' switch in that row there; the switch shows icons alone there (wave F: names from 600 px on) and the imagery is the select (V4a: under 600 px only); the tool strip shows icons alone there at the full level too (decision 0: at the phone level and under 600 px). Kept: the bar as high in every view (96.1 px in the orbit and both athlete's views, with two and with four kinds of imagery, at 844 x 390 and 667 x 375: 80.5 px and the sentence's 15.6 px; the stage 232.9 and 217.9 px, where the wide bar's words left 144.6 px at 844 x 390 in the athlete's eyes). The row wraps when its pieces do not fit, never overlaps: in the athlete's views with four kinds of imagery it holds at 620 px of width and wraps at 610 px (measured at 610, 620 and 640 x 360: there the bar is 159.6 px in the athlete's views and 115.6 px in the orbit; at 667 px the select is 113 of its 133 px, the slider 68 px); a touch screen at most 600 px wide keeps the two rows of V4a (the class `v3-row`, set by `chrome.ts` `oneRow`, the one place of the condition, asks for the negation of `(max-width: 600px)`: no width is left between the two, and WebKit before Safari 16.4, which drops a query in range syntax, reads it). A mouse keeps the bar with words, the desktop's `?level=phone` too; a tablet at `?level=full` keeps its full bar. On the tablets (2026-11-20) the row holds in every view with two and four kinds of imagery, the bar 96.1 px: the stage 866.9 px at 768 x 1024, 1022.9 at 820 x 1180, 442.9 at 1024 x 600, 662.9 at 1180 x 820; with the wide bar's words the walk, the speed and the imagery stood outside the window at 768 x 1024 in the athlete's views. Moved there: wave F's names of the views from 600 px and V4a's segment of the imagery (the select instead) on a touch tablet.
- **The profile card steps aside** ("A: the card steps aside"). Where the open card would reach the tool strip (its top less than 8 px under the strip's foot) and the strip shows icons alone, the card's slot starts 8 px right of the strip (60 px in; 108 px with two columns); where it would not (390 x 844 with three tools), the card keeps its full width. A strip higher than the stage stands in two columns (five tools held sideways: four and one). Moved: decision 4's card slot (the full width of the stage's bottom) and decision 0's strip (one column). `chrome.ts` `stepAside` makes the test with the class off, in one pass before a frame, so it is always made at the card's full width: the narrower, higher card never feeds it (no loop), and a card that gets lower gets its width back. It publishes the strip's right edge and 8 px as `--v3-strip` on the stage; the pill's notice starts there too. `optionlist.ts` and the pin read the boxes as before (a frame is drawn after a change). Cost at 390 x 664 with five tools: the chart 52 px narrower (350 to 298 px), the card 37 px higher. Not covered: a strip with its labels (a wide touch screen at `?level=full`, a short desktop window) still lies over a card that reaches it, as before. The test is held by a sweep of the window's height up and down (`test_view3d_card_aside_the_same_both_ways`: the same answer both ways).
- **The notes behind "About this view"** ("A: info button beside \"Data credits\""; after the reviews the user, 2026-11-20: "Keep that one sentence in the bar" and, of the credits, "Open as before"; after the design review's second look "Keep open, as you chose"). On phones (the phone level; a touch screen at most 600 px wide or at most 480 px high; never a mouse window at the full level, which keeps its lines under 600 px too) the notes that explain are not in the bar: the preview's note but for its safety sentence, the phone level's, the look hint, the anchors' hint, the valid lines' hint, "No imagery for this result" and the hatching's. The sentence "Check every line on the spot" has a key of its own (`ui.view3d.check_note`; `ui.view3d.preview_note` is without it) and stays in the bar on phones, one line of 12 px under the controls; on the desktop the two are one paragraph as before. A 44 px button "About this view" at the start of the credits' box (beside "Data credits", open or folded; the box shows there even without credits and keeps right of the tool strip) opens a box over the stage's bottom with the notes (`info.ts`: copies of the bar's notes with their classes, without the sentence, made while it is open, so the notes' own state and the views' rules decide what shows). The box is as wide as the credits may be (560 px) and as high as its notes; while it is open the credits' box is hidden where the box would overlap it (`visibility`: their place kept, so nothing placed by them moves), else they stand clear above it with the pressed button, and closing brings them back (the design review's P9: the box grew to the credits' top before, up to 439 px for three sentences). Its head stays while the notes scroll. The button says whether the box is open (`aria-expanded`), the focus goes to the box's "Close" and comes back; "Close", Escape, a press beside the box and Tab out of it close it, and it closes itself when the page stops showing it (a window widened past the phone's width). Escape closes the box first and nothing else: with "Lines from a point" on, the first Escape closes the box and the second switches the tool off (wave P above: "Escape switches the tool off"). What failed or answers a tap stays in the bar: the trees', the valid lines' and the saving's failures, "No other saved lines", the motion's refusal, reduced motion. Moved: the phone bar's "notes in small type" (waves 3 and 4) and wave F's "the look hint in place of the phone note, so the bar keeps its height": the bar has the sentence alone and is as high in every view for that reason (148.1 px at 390 px; the stage 454.9 px at 390 x 664 and 634.9 px at 390 x 844, 404.1 and 584.1 px before the branch; 15.6 px less than with the sentence in the box). Held sideways the stage is 232.9 px at 844 x 390 (217.3 before the branch) and 217.9 px at 667 x 375 (114 before). The credits' box (U1) is 44 px high on a touch phone when folded (36 before); open it is as high as its text, the info button drawn as high as its first line (28 px) with an invisible 44 px target (the design review's P10: 16 px less than with 8 px above and below the list). The data credits' default is as on main (round 2, point 6: open from 768 px), a phone held sideways at 844 x 390 included: open they take 560 x 139 px of the stage's 844 x 233 px there (60 % of its height, 40 % of its area; the found line and its pin lie under them at the first sight, and the user kept them open) and, opened by hand at 667 x 375, of its 667 x 218 px (64 % and 54 %); folded 167 x 44 px. The desktop keeps its lines; a touch tablet opens at the phone level and gets the button; the desktop's `?level=phone` too.
- **The marks, after the code review** (2026-11-20; decision M of the section above). A press on a mark's own drawn box goes to that mark; the nearer centre decides only a press on no drawn box, between the marks whose targets hold it (`screen.ts` `pressedMark`: before, the nearer centre alone decided, and with a mouse a click 2 px inside a wide label's end went to the label beside it). A fan dot near the stage's edge keeps its whole target inside the stage. An anchor's handle keeps the press's offset from its centre while it is dragged (a press on the rim of its 44 px target moved the anchor by that offset too).

## Share links (2026-11-26)
The user: "I would like to have 3d view and all line profiles in the shared link." (docs/3d-view.md, "Where": the
reversal). The user's answers: every line's profile computed on demand on a share page (D1); the link's 3D view keeps
every tool, dragging, "Only valid lines" and trees, without Save, "Saved lines" and Report (D2); Measure too, no flag
split (D3: `/s/runs.js` sends `{"profiles": true, "favourites": false}`); per-link rates of their own (D4); the quick
lane serves signed-in users' tasks before a link's (D5); Esri and the ring as for users (D6); the Share panel and the
privacy page unchanged (D7, D8).
- **Two addresses of one page**: the app's `/view3d` and a share link's `/s/<token>/view3d` (web.py: the dependency
  `link_run`, 404 for a dead, renewed or revoked link or a blocked owner; the 3D page's CSP and Permissions-Policy,
  `Cache-Control: no-store`; the user meta `{"link": true}`, no token, no CSRF). The page is in **link mode** when its
  path is a link's (`viewer/src/sharelink.ts` `shareToken`, the same reading as the header's token): Back goes to the
  link's `map.html#line=…` (relative, the 2D page's own hash, the moved line after a drag); Copy link gives the link's
  own 3D address; the data credits' notices are the relative `ATTRIBUTION.txt`; Save and the tool "Saved lines" are not
  made (`createOthers` with `favourites: null`; the address's `&also=` lines are drawn). The 3D page has no Report on
  either address.
- **The header**: every computed request of a share page and of a link's 3D page carries `X-Findaline-Share: <token>`
  (`sharelink.ts` `computedHeaders`): `/api/profile` (the 2D profile, Measure, the 3D profiles), `/api/patch` (also
  `part=canopy`), `/api/reach`. The token is in no `/api` address. A present header decides on the server, whoever is
  signed in (`run_or_link`): valid and naming the query's `run`, the request is the link's (limited, no administrator:
  NASADEM refused as for users), else 404.
- **Rates of a link** (`Limits`, the key `link:<run id>`, one budget for every visitor of a run's link; renewing the
  link does not reset it): `link_profile_rate` `"30/minute;500/hour"` (`FINDALINE_LIMIT_LINK_PROFILE_RATE`, 429
  `rate_link_profile`), `link_patch_rate` `"10/minute;120/hour"` (`FINDALINE_LIMIT_LINK_PATCH_RATE`, 429
  `rate_link_patch`; the canopy counts as a patch), `link_reach_rate` `"12/minute;200/hour"`
  (`FINDALINE_LIMIT_LINK_REACH_RATE`, 429 `rate_link_reach`); the texts `error.rate_link_*` of `locales/en.json`
  end "Try again in {{wait}}." with the server's wait (the user's T1; the page shows the server's text unchanged, also
  while it waits); a link's 503 without a worker says `error.no_worker_link` (T2); after a drag a link's readout says
  "Anchors moved" / "Moved" (`ui.view3d.edited_link`, `edited_short_link`: nothing to save there, T3), users' pages
  keep "not saved".
- **After a 429** (users' and links' pages alike): every rate's 429 carries `Retry-After` (whole seconds; a user's
  `quick_waiting` 5 s). The page asks nothing more of that kind (`profile`, `patch` with the canopy, `reach`) until it
  has passed (60 s when an answer has none) and gives the server's text again where the error shows (`sharelink.ts`
  `Backoff`: a deadline compared before a request, no timer). The one-request lanes (`reach.ts` `reachLane`,
  `interact.ts` `profileQueue`) are unchanged. A later 429 never shortens a longer wait of its kind (the later
  deadline is kept). The wait is kept in memory only, per page (the session's decision of 2026-11-26, after the code
  review): a reload, Back from the 3D view or the 2D page's "3D view" starts without it, so at most one request per
  navigation is refused again. The found line's refused profile shows its reason over the readout, as a moved line's.
- **The 2D share page**: `map/main.tsx` gives the result its 3D button only under a link (`view3d/page.ts`
  `view3dLink("view3d")`, relative: `/s/<token>/view3d#run=…&line=…&also=…`); the app's result takes
  `view3dLink("/view3d")`; a run's own `map.html` had none (on the public site `/view3d` since 2026-11-30: "Demo
  runs" below).
- Tests: `tests/test_view3d_link.py` (Node units, the link's page in Playwright over stubbed and the app's answers,
  the wait after a 429, and a real link end to end on the public app with its worker),
  `tests/test_view_link.py::test_share_page_profiles_and_3d`, the server's in `tests/test_public.py`.

### Demo runs (2026-11-30)
The user: "make it also for demo runs", "the same rules as for shared link". A demo run's visitor (not signed in,
pending, blocked) is a share link's visitor on the server: `run_or_link` (its dependency `user_unless_link`) lets a
computed request without the header in as `LinkVisitor(run)` when the query's `run` is a demo (`may_open(None, run)`);
any other run refuses as before (401, 403, 404). The link's texts (D1: no new texts) and rates, keyed `link:<run>`
(D2: one budget per run with its share links); a signed-in, approved user on a demo run keeps their own. `/view3d` is
served to everyone on the public site, a visitor's user meta `{"visitor": true}`: the page's **visitor mode**
(`view3d/page.ts` `PageMode`, `pageMode`): as link mode no Save, no "Saved lines", the link's "Anchors moved" texts;
Back to the run's own `/runs/<id>/map.html#line=…`; Copy link `/view3d#…`; no header (the server knows the visitor by
the demo run); a patch refused 401 or 403 (a run that is no demo) sends the page to `/` (`signInInstead`), as the
redirect did before. `runs.js` gives everyone `profiles: true` and `view3d: true` (D3: every map of the public site gets
*3D view*, `/view3d`, the owner's too; `map/main.tsx`); `/s/runs.js` unchanged, a link's map keeps its relative link;
locally and from disk no button on a map. Tests: `tests/test_public.py` (`test_demo_run_visitors_compute`,
`test_demo_run_rates`), `tests/test_view3d_link.py` (`test_visitor_mode`, `test_demo_run_end_to_end`),
`tests/test_view_details.py::test_map_page_view3d_on_the_public_site`.

## How to work
- Python: the main checkout's venv, `C:\Users\Krzysiek\Documents\Prywata\Find-a-Line\.venv\Scripts\python.exe`, run
  from your worktree (no editable install; `uv.lock` unchanged). Node: `npm ci` in your worktree's `viewer`, then
  `node node_modules/typescript/bin/tsc --noEmit` and `node build.mjs`.
- Tests, builds and searches under the test lock, from your worktree:
  `"C:\Users\Krzysiek\Documents\Prywata\Find-a-Line\.venv\Scripts\python.exe" "C:\Users\Krzysiek\Documents\Prywata\Find-a-Line\tools\test_lock.py" run --owner <your branch> --timeout 1800 -- <command>`.
  Anything that starts Edge (most of `tests/test_web.py`, `tests/test_public.py`, the shell tests) from PowerShell:
  headless Edge prints nothing from Git Bash. Stop only test browsers (by their `--user-data-dir`).
- Commits: English, the repository's style, ending with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`;
  stored-data decisions stated (none expected). Never push, never touch `main`, never merge: the coordinator does.
  `viewer/dist` is always rebuilt, never edited by hand.
- Report at the end (at most ~400 words): what was built, the files, the tests run with their results, deviations
  from this contract and open questions. Stop and report instead of deciding anything outside this contract.
