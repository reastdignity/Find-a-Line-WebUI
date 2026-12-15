# Code map: tools run by hand

What the modules of this area hold, in detail: tools run by hand. Moved out of CLAUDE.md on 2026-11-12; nothing loads
this file by itself, so read the entry of a module before a large change to it. What must stay in sync and the
pitfalls are in `.claude/rules/` (the rule of the area a tool belongs to).

## `tools/check_source.py`

Run by hand: the data checks of a new source (docs/regression-tests.md) as one command: shift search against FABDEM /
Copernicus / a file, valid share at 1 and 5 m, cached tiles against their source files, alignment with `grid_origin`,
whole-metre heights, tiles without data (a ZIP member read again by Range through `net` and opened by GDAL, never
`/vsizip//vsicurl/`); on a grid of `search.plan_search(with_margin=False)`; PASS/WARN/FAIL, `--json`; an OPR layer's
files (`Windows(opr=)`) read by the method each file's header takes and times its survey's factor;
`tests/test_check_source.py`

Batch 5 (wave 2): it also reads an INEGI sheet's whole ZIP (`_read_grid`: zipfile, the GRID cut as the layer cuts
it), a `ranged` layer's files through our own ranges (`_read_ranged`), a `warp` layer's files with its resampling, a
cartoteca sheet's grid inside its ZIP (`_gdal_path`: `<zip>/<member>` by `/vsizip/`), and LercTiles and
ZipSheetTiles as services (no source files to compare).

Batch 6: a ZIP member (`ZipMemberTiles`, `PackageTiles`) is read again by Range under its own rule, never through the
layer's `TransformFix` (`_zone_free`: an easting with the zone in front without it), so a wrong fix shows; an XYZ
member in columns with points missing read in rows (`zipmember.xyz_rows`); a `PackageTiles` tile's member taken in the
tile's own CRS (its zone's), as the layer writes it.

## `tools/au_coverage.py`

The static cells mask of Geoscience Australia's 5 m lidar DEM (`sources/catalogue/australia_dem5m_cells.npz`):
the WCS grid sampled every 88 × 80 of its pixels (about 485 ×
412 m) in 2 × 2 requests of at most 4096 px, a cell of 4 × 4 samples (about 1.9 × 1.65 km) has data when any sample
is non-zero; `GeoWcsTiles.has_data_near` reads it. Run it again when GA adds surveys and commit the file
(`tests/test_australia_uruguay.py` pins the places).

## `tools/lerc_coverage.py`

The static cells mask of an Esri elevation tile cache (a `LercTiles` source's `cells`:
`sources/catalogue/northern_ireland_dtm_cells.npz`, `rio_de_janeiro_dtm_cells.npz`): the cache walked from level 10
(`START_LEVEL`) to 13 (`LEVEL`) over the source's boxes, a tile with a valid sample opening its four children; at
level 13 each tile split into 8 × 8 cells (`PER_TILE`), a cell True when a valid sample lies in it; one request at a
time, 1.1 s apart, through the layer's reader; `--check-box` asks every level-13 tile of a box and counts the cells
the mask missed (must be 0). Read by `LercTiles.has_data_near` and `MercatorTiling` (no tile asked far from data).
Northern Ireland's took 795 tiles in 1 025 s (2026-11-15). Run it again when the provider adds surveys and commit
the file (`tests/test_lerc_tiles.py`).

## `tools/mx_sheets.py`

The static mask of the cells of INEGI's lattice that hold a 5 m sheet, per model
(`sources/catalogue/mexico_sheets.npz`, read by `InegiIndex`): the download viewer's two lists (`getFormato10k.do`,
mod T and S) read once; it stops if a centroid's cell does not carry its sheet's name. The models are frozen
(2006-2012): run it again only if INEGI publishes new sheets (`tests/test_mexico.py`).

## `tools/tokyo_sheets.py`

The static table of the Tokyo Digital Twin's 0.5 m grid sheets (`sources/catalogue/tokyo_sheets.npz`, read by the
`tokyo` layer: a sheet outside it is never asked, since the bucket answers 403, never 404, for a key it does not
have): every sheet with the folder it lies in (2023: Tama and the islands; 2024: the 23 wards; a sheet may be in
both), from the publisher's index vector tiles (Mapbox vector tiles at zoom 12, fields MESH_NO and URL) read with
GDAL's MVT driver through pyogrio. Every code must be a 1/500 sheet of zone IX (`japan.jp_cell`) and its URL the
folder's address of that code, or it stops. One request at a time, at least `PAUSE_S` apart; `--count` says how many
tiles a run asks without asking any. The surveys are frozen: run it again only when Tokyo publishes more sheets,
check the tests' places and commit the table (`tests/test_japan.py`).

## `tools/usa_unlisted.py`

The copy shipped with the code of the list of the USA's 1 m DEM files that USGS's bucket holds and the TNM index does
not list (`sources/catalogue/usa_unlisted_1m.json`, read where no list is cached: a fresh install, the public site
before its first renewal), made by the function a renewal uses (`sources.layers.tnmbucket.make_unlisted`): the
bucket's 1 m projects (about 990 requests), the index over the USA and its territories (about 420 requests, about 620
MB of answers) and a header read for each unlisted name without a zone that its project does not tell (about 300),
each part 4 requests at a time: about 8 minutes (2026-11-23: 481 s, 1,410 files, 285 GB, none left out, 49 files of
two projects without a year in their folders dated by their listed siblings, none by their upload). It refuses an
index that lists clearly fewer files than the list before (`--allow-drop` after checking; `--cached` renews a cache
folder's own list instead of the shipped copy through `sources.renewal.renew_list`, forced, so the departures,
carried files of a renewal apply: a real shrink accepted at once on an installed machine) and names the projects
dated by their upload and the files left out. Run it again before a release and commit the file
(`tests/test_usa_unlisted.py::test_shipped_copy`).

## `tools/hong_kong_sheets.py`

The static table of CEDD's 2020 lidar sheets of Hong Kong (`sources/catalogue/hong_kong_sheets.npz`, read by the
`hong_kong` layers: a sheet outside it is never asked, a 404 for one in it is that tile's error), from the CSDI
Portal's FeatureServer (layers 0 DTM_2020 and 1 DSM_2020: TILE_NAME, Filename, URL and the footprint, paged by
3 000: four requests). Every row is checked (the code a sheet of the scheme, `hong_kong.hk_cell`, whose box is the
footprint; the URL the layer's folder and its file name; the name starting with the code), else it stops; the file
names are kept as published (map 17's kilometre pairs are not those of the sheet's box). One request at a time, at
least `PAUSE_S` apart, each under one of the host's slots of the data folder (`net.host_slot`); the answers kept in the
work folder; `--count`. The survey is frozen (2020): run it again only when CEDD publishes more sheets
(`tests/test_hong_kong.py`).

## `tools/mirror_tiles.py`

Run by hand under the test lock with `--resource data` (or in a container of the project's image on another
machine: the docstring's example mounts the clone's `tools/`, which `.dockerignore` keeps out of the image): own
copies of elevation models that cannot be read in parts from their provider, for the mirror. `DATASETS` holds
`Dataset` records (a folder of products `<dataset>/<product>/<res>m`, names in `[a-z0-9_-]+`, each `Product` with its
CRS, `origin`, inputs, masks and overlap rule) and two dicts of before that `dataset()` makes records of (`madeira`,
DROTe's MDT 2 m, one ZIP of one BigTIFF; `aosta`, Valle d'Aosta's DTM 2005/2008 2 m, one Deflate64 ZIP of an ASCII
grid with decimal commas: their index keys and published cards `MADEIRA_CARD`/`AOSTA_CARD` stay; a fixed card covers
one product). Madeira's 5 m ZIP gives three datasets: `porto-santo` (EPSG:3061, the sea 0), `desertas` (EPSG:5016
over the file's EPSG:3061 label) and `selvagens`, both with a floor of -1 m. `wallonia` (`_wallonia`): SPW's five
province ZIPs per model (fetch-list groups MNT, MNS) cut at their own 0.5 m (the user's decision of 2026-11-26),
overlap "agree" (the provinces' rasters are full-width strips, read through a tiled copy in `--work`; -9999 outside
the province; edges on whole half-metres, origin (0, 0); their shared pixels identical, measured with
`tools/raster_overlap.py` before the cut; no floor: every value below 0 m lies in a quarry, 2026-11-27); the card's
heading the approved row's title, `Dataset.heading`. `Product.average` (no product
today: Wallonia's until 2026-11-26) cuts at a whole multiple of the inputs' pixel (`input_res`: footprints, masks and
the overlap rule on the inputs' pixels, then `_block_means`); the factor in the index, the journal rule and the card
only when it is not 1; verify also compares up to `EDGE_BLOCKS` blocks of each of `EDGE_KINDS` per sampled tile
(partly valid, on a seam, joined from two rasters that touch), found from the inputs by `_edge_blocks`, those
compared counted in verify.json (found but none compared: a fault). Inputs: `Url` (one GET at a time under a
lock in `--work`, through the app's headers, rate and counting; a resume by `Range: bytes=N-` only below
`resume_below`; a 200 to a Range rewrites from the start; never past the known size, `SizeChanged`), `Placed` (one file
matching a glob in `--inputs`, either case), `Fetched` (a folder tools/cdd_fetch.py fills: manifest.jsonl's rows of a
collection, or a fetch-list group counted in status.json, each file an input once done.jsonl records it whole, its
sha256 checked when read), each with its ZIP `members`. A product is cut once, when `resolve` finds it complete
(`--without <ids>`: sheets never delivered, recorded as `missing_inputs`), in a staging folder (`staging_folder`:
`--work/staging/...`, or `<out>/.staging/...` when a folder does not rename from `--work` into `--out`), with an
append-only journal (`Journal`, `--work/journals/`, one per mirror folder: a line per finished tile after its file is
synced, with its feeders in order and the product's rule, `product_rule`); a restart keeps a tile whose file matches
its line, whose feeders and rule are the same, and cuts every other one again (`_cut_staged`);
`_finalize` writes index.json, renames the folder into the mirror in one `os.replace`, then writes the card. A final
product is never cut again. `WRITE_SITES` names every write a stop could interrupt (`_site`, `HOOK`: the tests stop
the run at each). `assemble` reads every raster covering a tile, masks it (`mask`) and joins them by `overlap`;
`--threads` writers and GDAL's cache within `--max-memory-gb` (an estimate, `_workers`); tools/sk_tiles.py's encoding.
Caches only: `State` (footprints, checked files) and `WorkFiles` (unpacked members, tiled copies of ASCII grids and of
wide strips, made again when their source changed; `clean` removes only these, through `_remove`). `check_folders`
keeps `--work`, `--inputs` and `--out` apart. `verify` (final products): every sha256, unlisted files, the tiles the
inputs' own bounds touch against the index, the inputs against the journal's feeders, sampled tiles (1 %, 8 to 500,
`--seed`) re-assembled and `POINTS` pixels read straight from the inputs (`_point_problems`), judged against the
inputs the cut read (`inputs.jsonl` in the final folder, `INPUTS_FILE`: an input that came later is no part of the
edition); tiles whose inputs are gone or changed are not checkable, and a verify that compares no tile with data is
"not checkable" (keeping an earlier passing `verify.json` of the same index); the result in `verify.json` beside the
index. A journal line's rule carries `CUT_VERSION` (raised by hand when a change could change a cut's output).
`status` (final / cutting / ready / waiting; every staging folder listed), `all` (cuts every complete product, a
waiting one is no failure; a final verified one skipped), `clean` (a final product's staging folder, or with
`--staging` one no run cuts now). One run at a time per `--work` and per product (`_locked`, the product's lock in
`<out>/.locks`, never inside a dataset's folder: `Busy`). A product's `crs`, `res` and `origin` equal the catalogue layer's (`GridTiles(origin=)`), its source's default
resolution a whole multiple of its pixel and at least 1 m (`tests/test_mirror_tiles.py`).

## `tools/cdd_fetch.py`

Runs on another machine (a home server, a stock Python container), not in the app: standard library only, no
import of the project. Bulk copies for the mirror into `downloads/` beside the script: `plan` walks the CDD's public
search (Portugal's MDT/MDS 50 cm and the Azores' 1 m models; pages by the `next` body's token; the newest version of
each sheet; no address stored: a search mints a new one each time), `fetch` signs in through the Keycloak form
(`CDD_USER`, `CDD_PASSWORD`; only https to the site's and the realm's hosts, at most 6 an hour, 60 s apart, kept
across restarts in `signins.json`), resolves addresses 20 ids per search and fetches one file at a time, 1.5 s
between requests to a host, https only, none after a stop (TIFF magic and stated size, sha256 into `done.jsonl`; a
session lost means one sign-in and one retry, three credential sendings without a file stop; 429/503 wait; an error
before an answer's headers is an outage of the step that failed (sign-in, address search, download; waits
doubling, up to `--outage-hours`, ended only by that step coming through), one after them that file's attempt (three, then failed); no proxy; five failures in a row, low disk or SIGTERM stop cleanly; `fetch.lock`: one fetch per
folder, `--no-lock` for a filesystem without locks), `fetch-list wallonia` the embedded list of SPW's ten province
ZIPs (no Range: a broken file starts again), `status` every area. Spain (CNIG's MDT/MDS at 2 m and 0.5 m, the area
`downloads/spain/`): `spain_name` reads product, zone, sheet and release from a file's name whatever its separators
and case (collections `<product>-h<zone>`, zones 27 to 31; WGS84 files in none), `spain_version` is CNIG's id and the
list's size text; `spain-lists` keeps list answers whole under `lists/` with `lists.jsonl` (`--jnlp`: one GET of the
tool's own `SPAIN_LIST_URL` per JNLP, the download id masked the moment it is read and never written, `User-Agent:
Java/21.0.11` and `Accept: */*` on every Spanish request and no cookie sent back, no redirect or retry, a bad
answer refused whole; `--import`: answers on disk), the newest list naming a product with a zone speaks for it
(`spain_current`), the highest release of each sheet is wanted (`spain_wanted`). Held (`spain_held`) = the id's last done row whole and its
file at its path: the ledger alone never holds a file ("recorded, file missing" is counted and fetched again), and a
file at a path no whole row describes is never recorded. Every rename, link and removal of the area's files (rasters,
old/, lists/, the manifest, `.part`; not the state files or `--json FILE`) passes `_guard` (below the area's own
folder by identity: `_below` compares each parent with os.path.samefile, so `\\?\`, 8.3 names, case and
junctions fall under one rule); `_move` is the one rename, never over a file; `_aside` files a file in `old/` as
`<id>.<version tag>.tif`, `.damaged` or `<id>.unrecorded.tif`, `.2`/`.3` when taken. Nothing is made or opened
before its guard (an item's folder, the `.part` files, status.json, diff.json, the manifest's dated copy); a refused
path is that file's error in spain-fetch (`SpainJob.trouble`: failed.jsonl, exit 1) and spain-check. Where the
filesystem gives no file identity (`st_ino` 0) the guard refuses everything, by design. The inventory is format 1
version 2 (`_inventory` refuses one holding a line without `"v": 2`; an "unread" line is no line;
`_inventory_problem` gives a refusal's reason). `spain-adopt` hard-links an earlier fetch's files decoded "ok" with
no open_messages (`--take-sparse`, `--take-messages` widen it) into the area, never a copy, `list_fit` in its rows,
"no checksum: not verified" counted apart, every refusal counted by reason, and with `--link` a damaged row
(`was_sha256`, `adopted: false`) for a failed or zeros file (a sparse or open-messages one only counted: no row, so
a later flag takes it or the fetch asks for it), every copy of an id looked at before a damaged row is written, the
link target always guarded; the area and `--from` never one
inside the other by identity. Several lists must be kept lists and are ordered by their `taken` in lists.jsonl, not by
the command line; `_adopted_entry` records a file under the newest list whose size text its bytes fit, else the oldest
(so a size text changed since the fetch shows as "changed"); the files fitting lists of different CNIG ids are counted
apart; `_gone_from` (missing or changed under `--from`) also decides whether a sparse copy still bars a damaged row. `spain-diff` (a report: new, changed by id or size with `fits_new`, superseded, gone,
damaged, served, missing, same, kept, `held_misfit`, case clashes of the lists and the ledger; diff.json) and
`spain-plan` (manifest.jsonl, held files no longer listed kept as `gone`, refused beyond `--allow-gone` and always on a case
clash); `spain-fetch` (`SpainJob`, `SpainRun`: plain GETs of CNIG's file server only, http allowed there, a rename that
fails that file's error (`trouble`, cleared when a later attempt fetches it; the `.part` it left removed first),
Content-Length and TIFF magic checked, ETag and Last-Modified into done.jsonl; a file at the path hashed first: a held
whole copy (the sha256 of the id's whole last row) stays and the new version goes to `new/` (check first, below),
any other file to `old/` as `.unrecorded`; `SpainJob.place`: bytes equal
to the last damaged row's `was_sha256` (non-null only for bytes shown damaged: "failed", "zeros", a fetched file's
unreadable header) are not kept and give a
"damaged as served" row, not asked again until the manifest's version changes or `--retry-served`, which records
what comes as fetched with `"retried": true`; `SpainJob.served_zeros`: a `ZeroStart` answer (first 8 bytes zero,
nothing written) with a Content-Length, of an id whose last row says its first bytes were zero, gives such a row at
once, `was_sha256` and sha256 null, neither a failure nor a break in the failures in a row; any other start without
the magic stays a failed file); `spain-check` marks rows decoded (with `checked`, `blocks_sparse`, `verified`) or
damaged from an inventory of the area (a sha256 not the row's, the line still current, moves the file to
`.unrecorded`, `was_sha256` null; a damaged file moved to `old/` before its row, so tools/mirror_tiles.py's
`Fetched("spain", collection=...)` counts it missing; a move that fails is that file's error, exit 1; `_check_damage`:
a failed decode or zeros, and for a fetched file a header unreadable for its own sake (`_UNREADABLE`: GDAL's "not
recognized as being in a supported file format", libtiff's "<Function>:" messages such as "TIFFReadDirectory:Failed to
read directory", GTiff's "Cannot open TIFF file with", a missing codec of code 0; never with `_NOT_THE_FILES`: no such
file, permission, a file in use, out of memory, an I/O error; another missing codec or a CRS call is no verdict), is
"damaged as served" at once when
the row's check is "fetched" (the bytes as CNIG sent them: not asked again, `--retry-served` asks), "damaged" in an adopted,
kept or earlier "decoded" row; a kept row found whole is left as it is). spain-check, spain-adopt `--link` and
spain-restore `--apply` close a torn last line of done.jsonl (`_repair`) before their first row. `spain-restore` (once,
after a round whose fetch moved held copies to `old/` for versions CNIG served damaged; `--inventory` repeatable, the
lines matched by sha256 (`_lines_by_sha`), `--apply`, `--json FILE`, without `--apply` a report: no lock, nothing
written in the area): a candidate is an id not held in the manifest's version whose last row is "damaged as served"
for it (`_served`; a "damaged:" row never), or whole under an older version with nothing at its path and a zero start
in failed.jsonl (`_ZERO_STARTS`: the running tool's `it starts b'\x00\x00\x00\x00'` or ZeroStart's words, exactly)
dated after that row and after manifest.jsonl's mtime (`_after`; a page, an empty body, any other failure, an older
line or none is reported by id, never kept); its held copy (`_held_copy`) is the newest whole row whose sha256 is no
later row's `was_sha256`, found by `_old_copy` where `_aside` filed it (`_old_base`, shared), hashed again, its
inventory line decoding; per id the copy is hashed, a journal line appended to restore.jsonl (`_restore_journal`,
`_journal_done`), the copy renamed back (`_move`, never over a file), then the kept row appended (`_record_kept`, its
one writer: the listed version, `kept_version`, `served_sha256`, the check by `_kept_check`: "older heights" when the
two copies' headers differ in width, height, dtype or nodata, or in res or origin by more than 1 mm (`_within`), never
the CRS code; "headers not compared" without the served copy's header); a file at an id's path is taken only for an id
whose newest journal line has no kept row yet and only with that line's sha256 (a kill between the rename and the row;
a kill before the rename moves the copy again). The report names every zero-start candidate and every id not restored
with its reason; "no held copy" only for an id with an older whole row, the rest apart. A kept row (`_kept`) is
whole, so held: spain-fetch and `--retry-served` do not ask it, spain-diff and status count it as kept, mirror_tiles
reads it as the listed version's input. Check first, then replace (the user's S24, wave 2b): `SpainJob.address`
routes a held whole copy's new version to `new/<collection>/<folder>/<id>.<version tag>.tif` (`_free_name`: `.2`,
`.3`; the download goes there through the `Job.into` hook), `SpainJob._wait` renames it in and appends its
incoming.jsonl row ("waiting"; no done row, so the held copy and its row stay). While a copy waits, tools/mirror_tiles.py
(which reads only the manifest's paths and the done rows, never new/) reports the id as "a newer version in the
manifest": not an input until spain-check takes the copy or keeps the held one. `_spain_incoming` reads the rows by
their new/ path (the last holds); `spain_waiting` gives {id: rows} of the ids with a copy waiting, of any version (a
promote or keep begun and not finished included): `SpainRun` asks no such id at all ("waiting for spain-check",
logged and counted; `--retry-served` neither), spain-diff counts it "waiting" (not "changed", nothing to fetch),
status "waiting for spain-check", spain-restore leaves it (reported apart). spain-check's held pass skips new/ names,
an id whose waiting copy left new/ only when its path holds that copy's bytes (hashed: a promote stopped after its
rename), and a line of the bytes a taken copy replaced; it files a damaged kept row's bytes under their own version
(`_own_version`: `kept_version`), and the ids whose file it could not move are `troubled`. Then `_check_waiting`: a
copy of the listed version whose line (by its new/ name, its sha256) decodes, its bytes hashed again, takes the path
in four steps ((1) the held file to `old/` under its own version, (2) the copy in, (3) a "decoded" done row,
`_promoted_row`, with the copy's ETag, Last-Modified and `fetched`, (4) the state "taken"); a damaged one, when a line
of the held copy's bytes in the same inventory decodes (`unkept`; else it waits, as for a troubled id), goes to
`old/` as `.damaged`, then a kept row (`_kept_or_served`: `_record_kept`, `served_sha256` the copy's, `kept_version`
the held bytes' own, passed on by a kept row, `_kept_check` against the held copy's line) or, with no held copy at the
path (the held pass moved it aside as damaged), a "damaged as served" row, then the state "kept" or "damaged"; a copy
of a version the manifest no longer names (a newer list came before the check) goes unjudged to `old/` as `.stale`
(state "stale"), other bytes than its row's as `.unrecorded`, one found nowhere is "missing"; without a line, a
decode, or manifest.jsonl, or with bytes changed since the scan, it still waits (named). A rerun after a kill between
two steps completes them: the copy's row already the last (only the state), the copy at the id's path (hashed: its
row from a decoding line of its bytes), in `old/` as `.damaged` (hashed: its kept or damaged row), as `.stale` (its
sha256) or `.unrecorded` (its line's other bytes; only the state, with that old path). spain-restore looks a held
copy up in `old/` by `_own_version` too (the running tool's rows are never kept rows: their version), then for a kept
row under its listed version (`_old_copy(also=)`: where an older tool files it). incoming.jsonl's
torn last line is closed (`_repair`) by the fetch and spain-check; the queue walks new/ only to remove a `.tif.part`
left by a kill, and no command reads a file in new/ as a held file.
`_CookiesNotSent` (Spain's `Http(cookies=False)`) adds no cookie to an http or https request while its jar still
learns them.
`Http(headers=, hosts=, redirects=, cookies=)`, `download(meta=, need_length=)` and the `Job` hooks (`new_run`, `queue`,
`into`, `place`, `served_zeros`: never for them) serve Spain without changing Portugal's or Wallonia's paths. How a round runs on real data:
docs/mirror-hosting/updates.md. Secrets are masked in every output (`Scrub`);
`tests/test_cdd_fetch.py` runs it against a fake CDD, `tests/test_cdd_fetch_spain.py` against a fake CNIG.

## `tools/raster_inventory.py`

Run by hand, read-only (a provider's downloads known file by file before a cut: Spain's 2 m and 0.5 m GeoTIFFs).
`scan` lists a folder (`list_files`: names below it, `--include`/`--exclude` fnmatch in either case; `order_files`:
`--first-written A B` first, then by name) and appends one JSON line of version 2 per file (`inspect_file`, never
raising but for `Stopped`): sha256, `magic_of` (tiff, bigtiff, zeros, other; "unread" when the bytes could not be
read), the header (`_header`: crs, grid, dtype, nodata, area_or_point, compression, predictor, tiled, block,
overviews, datetime, software), GDAL's messages at open (`open_messages`, through rasterio's `catch_errors` into
`_ThreadErrors`), every block of band 1 (`_decode`: sparse when GDAL's `BLOCK_OFFSET_<x>_<y>`/`BLOCK_SIZE_...` give
0; failed when a read raises or GDAL only logs an error; for a DEFLATE file (`CHECKED_COMPRESSIONS`) each block's raw
bytes (`_RawBlocks`: the bytes held or a seek on disk) through `zlib.decompress` and its length (`_check_block`):
`checked`, `checksum`; zero when it decodes to 0.0 alone; a block above `BLOCK_CAP` read in parts of rows), the valid
values' range, valid and zero share; `decode` derived by `_verdict` (ok, sparse, failed; skipped for `--no-decode`, an
unreadable header or a decode given up for memory, `GivenUp`). A file that fits `--max-memory-gb` with
`DECODE_RESERVE` is read once (`MemoryFile` over the bytes, no copy), a larger one hashed in `CHUNK`s and decoded from
disk; files start in order within the bound (`_cost`). `GDAL_SETTINGS` (PAM off, one GDAL thread, no folder listing)
are set before rasterio's import when run as a script, and by `gdal_settings` for the time of `scan()` from Python;
`out_refusal` refuses an `--out` whose parent is the folder or below it by `os.path.samefile`, or with more than one
link. Resumable (`_held`: `"v": 2`, a sha256, bytes, mtime, and not "skipped" with a header when decoding), Ctrl-C
keeps whole lines. `summary` (`summarize`, `format_summary`, `--json`): files and bytes by magic and decode, ok files
verified or without a checksum, the files GDAL passed and the check refused, open messages, header variety (software,
datetime by month), origins modulo `TILE` and the pixel per crs and res, the files not ok, the unverified ok files
with pixels of 0, the unread ones; first-build lines counted apart. `tests/test_raster_inventory.py`.

## `tools/mirror_publish.py`

Run by hand on the PC that holds the master (docs/mirror-hosting/spec.md, solution B): publishes the mirror's datasets
to the home server's `<root>` over rclone (1.76 or newer, `PATH` or `FINDALINE_RCLONE`; an SFTP remote of the user's
own rclone config with `hashes = sha256`, `sha256sum_command = sha256sum`). `verify` (a folder: hashed here, `readme_notes` noting a dataset's `README.md` that is not the served card,
U57; a
remote: `rclone checksum sha256` by the server), `publish` (refusals first, then under the lock `staging/.lock` with a
token read back: the server's sha256 proven on the lock file (U35), "published already" unless `--same-values`, free
space; the listed files copied into `staging/`, the card, the staged copy verified, two checked moves through
`trash/`, `datasets.json` through a hidden name), `unpublish` (a takedown), `clean` (trash older than `KEEP_DAYS`),
`stats` (the server's log: requests and bytes per day and dataset, refusals per limit, client versions by
`client_version`; never an address). `PUBLISHABLE`: one approved row per dataset (Slovakia,
Madeira, Valle d'Aosta, Porto Santo, the Desertas, the Selvagens, Wallonia; the attribution from the catalogue), `cards()` the cutting tools' texts, `required_folders` from `GridTiles(averaged=)`.
Prints its own lines only, never rclone's or the remote's name. `tests/test_mirror_publish.py` (rclone's local backend
as the server; skipped without rclone), `tests/test_mirror_pairs.py`.

## `tools/mirror_watch.py`

Run by hand or by the monthly workflow `.github/workflows/mirror-watch.yml` (docs/mirror-hosting/watch.md; standard
library only, no import of the project): whether the providers of the mirror's datasets replaced a file or published
a successor. `WATCH`: per dataset its signals, `File` (a HEAD: size, Last-Modified, ETag), `Feed` (an ATOM feed's
matching entries: `updated`, enclosure lengths) and `Listing` (the set of strings patterns extract from a page, feed
or record); `Http` asks each address once a run, 1.5 s after the host's previous answer, without redirects, cookies
or a proxy, nothing after `RUN_SECONDS` (each socket wait bounded by the time left), a body cut short of its
Content-Length not checkable (a Listing's also by its `form`: XML parses, HTML ends with `</html>`); `read` makes
any reader's failure that signal's "not checkable", never the run's; `compare` takes nothing that only follows from
an unreadable piece for a change. `check` (one line per dataset, exit 0/1/3/2; `--json`, `--json-out`, `--previous`: a first "not
checkable" does not make exit 3), `adopt` (rewrites the datasets' records in the committed `tools/mirror_watch.json`,
refusing a signal not checkable), `list`. `tests/test_mirror_watch.py` (against `tests/http_server.py`, the real rows
on cuts of the providers' answers, the workflow's YAML), `tests/test_mirror_pairs.py`.

## `tools/mirror_sizes.py`

Run by hand (M1 of the mirror hosting; under the test lock with `--resource data` on the mirror; standard library
only, so also on the mirror's server): read-only sizes of a mirror folder (`--mirror`, default `FINDALINE_MIRROR`)
from its `index.json` files and one `os.scandir` per block folder, never opening a tile: per product folder the
tiles with data and null, bytes, tile sizes (min, median, mean, p90, p99, max), files not listed and listed tiles
missing; the tiles and MB a square search of 2, 5, 10, 20 km asks of the mirror over every placement on a `--step`
lattice whose centre lies in data (`axis_groups` and summed-area tables; a square covers every tile it touches from
the index's `origin`), per product and the products of a dataset together (products on different grids: a line
saying they were left out); whole-dataset totals. A "partial" folder is listed and left out of the rest; so is one
without index.json, with an unreadable one or one without "tiles", with a note, and the exit code is then 1. Table on
stdout, `--json` (the mirror named `<mirror>`; refused inside the mirror by any spelling: `inside`, realpath and
normcase); `tests/test_mirror_sizes.py` (a brute-force walk over the lattice, `weighted_rank` by hand)

## `tools/offline_boxes.py`

Run by hand, read-only: a region's offline boxes (`Source.offline`) from the coverage map's outline (shapes.json):
bands of `--band` degrees, in each the runs of `--cell` cells inside the outline shrunk by `--margin` and `--off`
degrees off every other country's outline; `--check` an unsimplified Natural Earth admin-1 ZIP, the boxes holding
another unit's land with their km². Wallonia's `WALLONIA_OFFLINE` is its output with the defaults
(`tests/test_offline_boxes.py`).

## `tools/raster_overlap.py`

Run by hand, read-only (a dataset's gates before its cut: Wallonia's G1 and G2): rasters of one pixel grid
(`check_one_grid`: pixel, CRS, edges whole pixels apart; files, `/vsizip/` paths, a ZIP of one `.tif`). For every pair
whose boxes overlap, over the shared box (`compare`): valid in both, in one only, the largest absolute difference and
a histogram (`BINS`: 0, at most 5 mm, 5 cm, 0.5 m, 5 m, above); per raster (`low_values`): valid pixels, the lowest
value and its pixel's centre, and per `--below` threshold the pixels below with their box. Valid: finite, not the
file's nodata tag nor `--nodata`. Bands of rows within `--max-memory-gb` (`rows_per_band`, `BYTES_PER_PX`); a table,
`--json FILE`; exit 2 off one grid. `tests/test_raster_overlap.py`.

## `tools/source_docs.py`

Writes docs/data.md's "Data sources" table and the ids of docs/command-line.md's `--source` row from `Source.listing` and the catalogue,
and docs/data.md's credits table ("Credits and licences", `credits-table` markers): every `Credit` of the sources and their `nmt`/`nmpt` layers word
for word once, in the catalogue's order, with the ids of the sources that carry it, then `WATER_MASK_CREDIT` (`credits()`, the about
page's reading of web.py; not `OSM_CREDIT`), `sources.YEAR` as `YEAR_TEXT`, the cells escaped by `cell()` (`--check`);
`tests/test_catalogue.py::test_docs_list_every_source` reads the table back against the catalogue.

## `tools/coverage_data.py`, `coverage_shapes.py`, `coverage_contrast.py`, `coverage_media.py`

The coverage map (/coverage): `coverage_data.py` writes `viewer/src/coverage/coverage.json` from `Source.coverage`
(without `sources.HELD_SOURCES`, the sources held off the public site; `--check`; `tests/test_coverage.py`; no git read: `Coverage.added` holds the dates), `coverage_shapes.py` the
outlines `viewer/src/coverage/shapes.json` from Natural Earth 5.1.1 (sha256 pinned, downloads to the temp folder; a
country split at `Coverage.box` or its source's `bbox` into a `rest` feature at 30 m; a region without an admin-1 unit
cut from its country by a box, `CUT`: Jan Mayen; `small` under 10 000 km²). Run by hand: `coverage_contrast.py`
(`search` the nine places at 1 m and at 30 m with anchors from 40.5°, `write` docs/coverage/contrast/: hillshades,
spots, the 45 m check, the credits dated with the year of the searches), `coverage_media.py` (group `ui`: the media
bundle of `node build.mjs --media` in a temp folder with `contrast/`, served on 127.0.0.1 with `web.SECURITY_HEADERS`
and driven through `window.FAL_MEDIA` in headless Chromium, a page or console error stops it; PNG frames piped to
imageio-ffmpeg's ffmpeg, nothing stored between: the MP4 stories (H.264 yuv420p BT.709 30 fps CRF 18), the README's
GIFs (one palette) and images in docs/images/ (`readme`), the carousel, Stories and the A3 poster (PNG of 300 dpi, a
PDF of img2pdf holding the PNG's IDAT data); every output read back with `ffmpeg -i`; `tests/test_coverage_media.py`)

A source's coverage changed or added: run `coverage_data.py` and `coverage_shapes.py`, then `node build.mjs` in
`viewer/`.

`coverage_media.py` needs the group `ui`, Chromium for Playwright, and Node with `npm ci` in `viewer/` (to build the
page). The stories are four (the 30 m against 1 m contrast, the map filling up, how the map grew, a mix), each 10, 18
or 26 seconds, 4:5 or 9:16, light or dark, English or Polish, written with `+faststart`. `--music` is cut to the video's length
and faded out over its last second (AAC), without it there is no audio. The output goes to `--out`, by default
`<data folder>/work/coverage-media/`.

```
uv sync --group ui
uv run playwright install chromium
uv run tools/coverage_media.py video --story contrast|fill|timeline|mix --length short|medium|long \
    --format 4x5|9x16 --theme light|dark --lang en|pl [--place <id>] [--music <file>] [--out <folder>]
uv run tools/coverage_media.py gif [--theme light|dark] [--lang en|pl]
uv run tools/coverage_media.py images [--group readme|carousel|stories|poster] [--theme ...] [--lang ...]
uv run tools/coverage_media.py all [--music <file>] [--force]    # 96 videos, the GIFs, every image
uv run tools/coverage_media.py readme                            # docs/images/coverage-*
```

## `tools/sk_tiles.py`

Run by hand: ÚGKK SR's national ZIPs → 2 km COG tiles + `index.json` + dataset card (the local mirror, later Hugging
Face); `average <product>` writes the same tiles at 2 m and 5 m (`FACTORS`) into `<product>/2m`, `<product>/5m` with
their own `index.json` (resumable): each pixel the mean of the valid 1 m pixels of its block
(`sources.readers.download._block_means`, `Download(average=)`'s rule), float32 without further loss in
`AVERAGED_PROFILE` (ZSTD at `ZSTD_LEVEL` with the floating point predictor, 256 px tiles; deflate until 2026-11-08,
which took 1.6-1.8 times as long to decode: `tests/test_sources.py::test_slovak_tiles_averaged`);
`recompress <folder> ...` writes the averaged tiles made before in that profile, resumable (a file already ZSTD
skipped): each through a `.part` compared bit for bit (values, georeference, nodata, tags), then replaced; a file that
differs or stays open is listed and left, a LERC tile refused; a mirror's folder gets the new sha256 and encoding text
in its `index.json` and the dataset card, a cache's folder (a `LAYOUT` above it) the new sha256 in its index rows by
`cache.reencoded` under the tile's lock (`test_slovak_averaged_tiles_recompressed`)

## `tools/ui_shots.py`

Run by hand: screenshots of the app's pages for a visual review (Playwright, group `ui` of pyproject.toml): a desktop
(Chromium) and two phones (iPhone 13 on WebKit, Pixel 7 on Chromium) with their device profiles, light and dark, on a
public site of a scratch data folder (a temporary one is removed at the end) with an administrator signed in (and a
run's `map.html`, also by its share link) (the `-limited` pages: an approved user with the site's limits; HTTPS with a
certificate of the run: WebKit sends no Secure cookie to http://localhost); the pages `c-layer`, `c-layer-world` (both
cubes in view), `c-layer-study` (the study area alone), `c-layer-end` (the phones' column at its histograms),
`c-layer-cell` (a cell selected), `c-layer-collapsed` (the left panel a rail, `LAYER_LAYOUTS`), `c-layer-chips` and
`c-layer-fold` (two filters of the fold set: its chips, then opened) and `c-layer-border` (a cell the border cuts
selected, its card and the notes: `border_view`) over three cubes v2; `--run <folder> --line <lat1,lon1,lat2,lon2>`
shows a saved run (copied into the shots' data folder) with that line open: the pages `c-result-rigging` (the rigging
filter) and `c-line-profile` (the profile card), with `c-line` and `view3d` of made-up counts of
`tests/test_country_web.py::sample_cube` (`slovakia` and `testland`, as its fixture, and the study area `sk-part`).
A page whose feature the run lacks (`NEEDS`: `c-result-rigging` a no-fall zone or A-frames, the `c-result-shore*` pages
an uncertain shore, `c-result-why` the square rule; `run_features` reads run.json before any browser) is left out
without a load, and a page whose step `need:<expression>` is false once the result is drawn as well. Selection:
`--only`, `--exclude` (substrings), `--themes light|dark|both` (`--dark` = both), `--list` (the pages and which the run
leaves out, no browser). `--readme --run <folder> [--line ...]`: the pictures of docs/examples.md's Żabi Koń example
(`README_SHOTS`: the result view, the line with its profile, over the orthophoto, the 3D view; desktop, light) written
into docs/images/ under the names it shows by `readme_images` (none when a page failed or timed out; the orthophoto
and 3D pages wait longer: `SLOW_MARKS`). No fixed sleeps: after a load and after each step `settled` waits for a quiet time with no
request in flight (Playwright's events, the event stream ignored), no tile loading (a failed one is not waited
for), map move, CSS animation, busy spinner, animation frame or short timer (`WATCH`, an init script) and the mark of
the page's family (`page_family`, `PAGE_STATE`), at most 30 s after a load and 10 s after a step, then shot and noted "not settled"; a `wait:` waits at
most 10 s, a first-draw mark (`FIRST_DRAW`) 30 s, `c-basic-sea`'s estimate 240 s (`SLOW_MARKS`); a mark that can no
longer come (`GIVE_UP`: the estimate "unavailable" or "refused") ends its wait at once, as a timeout. Each picture is
printed with its seconds, then a summary (set-up parts, passes, the ten slowest pages, the pages left out, timeouts,
failed steps, the pages not settled); `--timings <file>` the same as JSON; a timed-out wait
gets a quarter of its limit for the rest of the pass, a step that raises fails only its page, `--strict` stops at
the first; exit code 1 after a timeout or a failed step (a page whose click finds nothing after a wait timed out is
"timed out", not "left out"); a whole page too tall at the device's pixel ratio (WebKit's
32767 px) is taken at one pixel per CSS pixel, a note. For a caller that measures the prepared pages: `shoot_all` (the
passes' loop, rows kept as made, `on_row` called with each), `pass_context` (a pass's context, the caller's options passed on, the place map's first view pinned: `tools/start_view.py`) and `shoot_page`'s
`act` (in place of the screenshot, its dict in the row). A `--data-dir` used before can be used again: its marker
`ui-shots.json` (the clip run shown and `data_key`, a sha256 of the root `*.py`, the tool, the cubes' test module, the
clip's files and the checkout's path, which the clip run's files name) keeps the clip run and the cubes while the key is the same (`--fresh` makes them anew and removes the
clip run made before: one in the folder, a failed removal retried at every start, the problem report made again);
each start ends the tool's users' sessions before making theirs (one run at a time per folder); the Basic
form's riggers get only the rigs they do not have yet, the problem report is added once. The runs open from their
store over http (no `file://`): the clip run's credits go into run.json and the store's head (`with_credits`; a
run's data.js only when it has one: a `--run` of a run saved before store wave 4), and the lines naming the 3D
view's pages come from the store (`first_line`; data.js for such an old run; printed: `lines_read`)

The result view's map states (`c-view*`: the first view, Area, Spots, Lines, Best 30, All refused, Lines held, several
spots under one press, the map's controls open, a phone's sheet raised to half) open with the page's flag: `VIEWS` names the
pages whose `findaline.view` `page_storage` sets to "b" (every other page of the pass has "today": today's result page
pinned whatever `VIEW_DEFAULT` is, `tools/today_page.py`), each waits for
`window.FINDALINE_VIEW` (`VIEW_READY`), and a run whose store has no column `spot` leaves them out (`NEEDS` "view":
`store_has_view`); `tests/test_ui_shots_view.py`. Its panels' states: `c-view-selected` (a phone: the low
sheet's head; `-half`: its details), `c-view-fan`, `c-view-sector`, `c-view-all-levels`, `c-view-why`, `c-view-start` (a
phone's sheet at full height for the list's states: `VIEW_HALF` twice); their steps are scripts and waits only.
`VIEW_STATES` (line volume's round 6, step 3d): the view's states of steps 3c and 3d (the search area's outline, the
favourites' halos, a measured line, Compare's other run, a selected line with its card or dock, the star's folders,
the closed profile, the list's stars and help, the spot stepper, the sort's direction, the empty state, the coast
states `c-view-boxes`, `-chips-held`, `-box-coarser`, `-box-shore`, `-link-centre` with `--run` of a coastal run:
`tools/ui_coast_run.py`); `tests/test_ui_shots_view_states.py`. Line volume's round 7 (A3) added `c-view-editor`
(Length's editor open under the chips), `c-view-more` (More filters open) and `c-view-more-end` (More filters scrolled
to its end: the list's body on a desktop, the sheet's body on a phone; a wait proves the section's last control wholly
in view), on every device with a phone's sheet at full, right before `c-view-note`: they change no filter, and the
states after them set filters the pass keeps (`findaline.filters`).

Line volume's round 7 (renaming a run, the failed and loading pages, Compare's causes): Home's `c-card-menu`,
`c-card-menu-search` (an owner's card with its search: "Edit & run again" in the menu), `c-card-menu-low` (a low
card's menu on a phone, the page scrolled), `c-card-rename`, `c-card-rename-refused` (named `c-card-*`, so a part
`c-home` picks Home alone); the view's `c-view-rename`, `c-view-rename-refused`, `c-view-rename-focus` (the button's
ring after a real Shift+Tab and Tab: a step `key:<key>` presses a key through Playwright's keyboard, then the settled
wait; only this state has key steps) and `c-view-compare-causes` (three runs Compare cannot show, the owner's header:
a job stub); the page family "run-wait" (`RUN_WAITS`, drawn once the box shows a failure's sentence or a bar of a
known amount): `map-failed`, `map-failed-shared`, `map-too-large`, `c-run-failed` (the app's view of a run whose
store the server answers with 404), `c-run-loading`, `c-run-loading-gb` (a store that keeps loading, of a total in MB or GB). They set,
share, delete or store nothing; only the two `-refused` states send a name, one the server refuses
(`tests/test_ui_shots_round7.py`). The search form's bar with an estimate (the form's warnings, 2026-12-02 and its fix
round): `c-form-<state>` and `c-form-<state>-open` (a phone's bar unfolded) for the states none, two (the limited
user), four and local, with `/api/estimate` answered in the page (`form_estimate`: the notes with their codes, 310 MB
to download, `disk_shown` as the server says it: never on the tool's public site, in "local" as a local app's answer;
`reasons` filled as a server of before did, so the same pages show a bundle of before); `c-form-four-more` (the list's
link pressed on a desktop), `c-form-four-open-more`, `-open-focus` (a `key:` step from the summary row: the ring of the link "Show fewer" in the box) and `-open-refused`
(a start answered in the page as a full queue: nothing is queued); `c-form-four-small`, `-small-open` (the tool's
phones turned to 360 x 640 by the "sideways:" step) and `c-form-two-side-open`, `-side-refused` (667 x 375)
(`tests/test_ui_shots_form.py`).

## `tools/home_screen_icons.py`

Run by hand (line volume's round 7, B8): the site's home-screen icons in `viewer/home-screen/` (`apple-touch-icon.png`
180 px, `icon-192.png`, `icon-512.png`, `icon-maskable-512.png`): the logo's mark (`viewer/src/ui/logo/mark.svg`) on
white in the light theme's colours, drawn by Playwright's Chromium (group `ui`), saved opaque by Pillow; beside
`viewer/src`, not in it (tests read every file there as text); `viewer/build.mjs` copies them into dist. Run again
after a change of the mark, its `.u-l*` rules in `ui.css` or `--ink`/`--clear` (`tests/test_home_screen.py` compares
the files with a fresh drawing).

## `tools/ui_coast_run.py`

Run by hand: a coastal run for `ui_shots.py`'s coast states of the result view: a copy of the Żabi Koń clip's run of a
ui_shots data folder under a run id of its own, given a made-up uncertain shore (a segment of each kind) and coarser
terrain (one region over the south half) in its store's head and its run.json, as the tests' `_with_boxes` does; the
pictures show the boxes and chips, not a real coast (`tests/test_ui_coast_run.py`).

## `tools/today_page.py`

Today's result page pinned, for the tests and tools that check it (step 3d of the result view): `SCRIPT` (an init
script that leaves "today" in the browser's `findaline.view`, so every load of the context opens today's page),
`VIEW` (the other answer, "b"), `today(url)` (`view=today` in the address's query, for a browser started on an address,
headless Edge's `--dump-dom`, or a page whose storage is blocked) and `view_default()` (`SpotColumns.tsx`
`VIEW_DEFAULT` as the source has it). Both answers are the page's own: no new query word or key.

## `tools/start_view.py`

The place map's first view pinned, for the tests and tools that open a page with it (the new search, Edit & run again,
Search a cell, the OSM page, the highline layer, the kit's search page): `KEY` (`findaline.map.view`, startView.ts
`VIEW_KEY`), `VIEW` (Żabi Koń at zoom 13, the map's start before the remembered view) and `SCRIPT` (an init script that
leaves `VIEW` under `KEY`, in try/catch). Unpinned, a fresh profile opens at its time zone's city at zoom 6 (Warsaw on
this PC) or at the whole world (CI's UTC). It stands in `tests/test_web.py`'s `CSP_STUB` (every stub page of the app
derives from it), `tools/ui_shots.py`'s `pass_context` (so `ui_metrics.py` too), `tools/ui_walks.py`'s context and
`tools/android_lists.py`'s `_load`; it
runs at every load of a document, so a reload opens at Żabi Koń again while a hash change keeps a moved view.
`tests/test_start_view.py` checks that the page reads its JSON as Żabi Koń at zoom 13; its own page tests open unpinned.

## `tools/held_port.py`

A server's port held from its pick to the server's stop, for the servers the tests and the tools start in their own
process (the port race of 2026-12-05: a port picked by binding port 0 and closing the socket was taken by another
worker's server before uvicorn bound it). `HeldPort()` binds 127.0.0.1 port 0 and keeps the socket (exclusive on
Windows), so `port` is known before the app is made; `serve(app, **config)` (a context) or `start`/`close` run uvicorn
on that very socket in a thread (`Server.run(sockets=[sock])`), wait at most 30 s and fail with the thread's end and
uvicorn's lines; `bound_socket(host)` alone for a tool that runs uvicorn in its main thread (`lan_app.py serve --port
0`). `ChildLines(process)` reads a child process's lines to the end and waits for one (`line(i)`, `wait_for(pattern)`),
failing as soon as the child ends without it, with its exit code and last lines; `stop()` ends the child and its
descendants, those it remembered while the child ran too (a child that ended first leaves them running), a process
already gone skipped (the `--port 0` child-process tests, `tests/regression.py`'s check_browser). Used by `tests/test_web.py`'s `_server` and `held` fixture and every other in-process test server,
`ui_shots.py`, `view_numbers.py` and `perf_run_load.py`. A start, a ChildLines wait or a `bound_socket` that fails with
Windows' "no buffer space" (WSAENOBUFS, 10055) carries a snapshot of the PC's sockets as a note of its error
(`no_buffer_space_note`, `socket_snapshot.py` below; no retry). `tests/test_held_port.py` tests it and holds the source
check: no file of tests/ or tools/ picks a port and gives it up (a socket's `getsockname()`, a server's
`server_address` or `server_port`; what it does not cover is in `port_picks`' docstring), none binds a number it did
not bind as port 0 itself but the commented exceptions of `NUMBER_BINDS_KEPT` (`test_window_groups.py`'s second server
on the first one's port, the tools that serve the port their user gives).

## `tools/socket_snapshot.py`

A snapshot of this PC's sockets in counts only, for a test that meets Windows' "no buffer space" (WSAENOBUFS, 10055;
Edge's `net::ERR_NO_BUFFER_SPACE`; docs/known-bugs.md, flaky-tests item 4). `once(why, test=...)` (at most one per
test, keyed by PYTEST_CURRENT_TEST or the caller's key; None off Windows) and `take(why)`: TCP by state and by owner
kind (edge, python, system, none, other), loopback and its TIME_WAIT, the dynamic range's ports in use, size and
excluded ports (netsh), UDP by owner kind, the non-paged pool, the System log's Tcpip/AFD/resource-exhaustion events of
the last 10 minutes by id and time. Never an address, a connection's port, a process name, a user or a path; a part
not read says so with its error's type or a command's exit code (never as an empty answer; stderr never read); never
raises. Each command's output is read from its start by a thread of its own (`Command`: no answer waits for
another command's read, wevtutil's large one drains as it comes); a command not read through 1.2 s after its start
is killed, and the killed ones are waited for 0.5 s more in all; 0.08-0.13 s measured
(2026-12-06, beside another session's tests and beside a load of 6), 0.08-0.09 s with the readers (2026-12-09, beside
a search). `met(error, text)` tells the error (the object's
10055, or a text naming it, never a bare 10055). Called by `held_port.py` (a note of the error) and
`tests/browser_hosts.py` (a section of a failed test's report); `python tools/socket_snapshot.py` prints one;
`tests/test_socket_snapshot.py`

## `tools/android_lists.py`

Run by hand: the new search's lookup lists ("Go to a place", "Named OSM area", "Limit to") with Android's real
on-screen keyboard. Chrome on an Android emulator is driven over adb: its DevTools through `adb forward` to
`chrome_devtools_remote` and Playwright's `connect_over_cdp`, the local app through `adb reverse`, and real taps and
keys through `adb shell input`.

For each field it pins the start view (`_load`, `start_view.SCRIPT`) and scrolls the form so the field's row ends at
`--at` of the page's height. A calibrating tap lands on a cover over the page, which gives the screen's pixels
(`device_point`, `screen_size`). Then a real tap on the field, the name typed by Gboard and Enter. It reports the
viewport's numbers and `LIST_IN_SIGHT`, takes screenshots with `--out`, and exits 1 on `failures` (the keyboard not
up, the list out of the form's flow, `follows_rule` broken).

`LIST_IN_SIGHT`, `LOOKED_UP` and `follows_rule` are the ones `tests/test_name_pickers.py` imports. The emulator's start
(under the test lock, 4 GB) is in the docstring. Measured on 2026-11-28 (Pixel 7 AVD, Android 16, Chrome 133):
Chrome pans the visual viewport for the keyboard as iOS does, and every row was in sight. The offline parts are
tested by `tests/test_android_lists.py`.

## `tools/zone_places.py`

Run by hand after a tzdata upgrade: the place map's time-zone table, `viewer/src/app/zonePlaces.json` (`{zone: [lat,
lon]}`, 0.01°, one zone per line in sorted order, LF by `.gitattributes`), read by startView.ts for a first visit (the
browser's zone at zoom 6). From the installed tzdata package: `zone.tab`'s coordinates (ISO 6709, `±DDMM±DDDMM` or
`±DDMMSS±DDDMMSS`) and the links of `tzdata.zi` to those zones (tzdata 2026.5: 418 zones and 131 of its 253 links,
549 names; UTC and the Etc zones have no place), but `OWN_ZONE`'s names at their own zone: CLDR's spellings a browser
reports (Africa/Asmera, America/Coral_Harbour, Pacific/Truk, Pacific/Ponape; Pacific/Yap) whose tzdata link leads to
the zone they were merged into, in another country (`accounts._zones` still takes those links). `sources()` names
each entry's zone.tab zone. Standard library and tzdata only. `tests/test_zone_places.py` compares the committed file
with a fresh table byte for byte and checks every name Edge reports (`Intl.supportedValuesOf`) against ICU's country
of it (`Intl.Locale` `getTimeZones`); rebuild `viewer/dist` after it (the table is bundled into
`app.js`: 17.6 KB raw and 6.7 KB gzipped on its own; with startView.ts app.js grew by 18.7 and 7.4 KB).

## `tools/view_numbers.py`

Run by hand: how the result view's numbers pile up per state (a run, `ui_shots`' devices, the first view and whole
zoom levels in, Best 10 / 30 / 100, "Lines from here"): wanted, drawn, left out by today's rule (a third of a box) and
the pairs overlapping by more than 1/4, 1/3, 1/2 of the smaller box, under today's rule, a quarter, a half and never.
It runs `SpotMap.ts`'s greedy again in Python on the places the live canvas reads out (no hook) and counts a state
only when the greedy at today's rule gives the page's own numbers; `--sheets` shows the rules side by side on the
page's map. Its copy of the rule (`RULES["today"]`, `COLLECT_JS`) changes with `SpotMap.ts`
(`tests/test_view_numbers.py`, `tests/test_view_values.py::test_the_numbers_rule_and_its_copy`).

## `tools/lan_app.py`

Run by hand: the local app on the local network for a phone's test of the result view (gate 2 of line volume's round
6). `prepare --from <data folder> --data-dir <scratch> [--run ID ...] [--no-clip] [--coast]` fills a scratch data
folder with copies of the named runs (`web.RUN_FILES` and run.json), the clip's run, with `--coast` the Gozo coast's
run searched offline on the copy, the list of runs and a copy (never a link) of the cache files those runs read again,
and writes its mark `lan-app.json`; nothing is written into `--from`. `serve --data-dir <scratch> [--port 8443]
[--esri]` starts `web.create_app` with its worker on every address of the PC over HTTPS with `device_page.py`'s
certificate (kept in the data folder while it runs), never on the app's own port, and only on a folder with the
mark; `--port 0` binds a free port first (`held_port.bound_socket`), serves that socket and names the port in the
addresses it prints. It sends no token and has no sign-in, so it refuses what would start work on the PC (a search, "Edit & run
again", an OSM download: 403 with a plain reason); its page is a scratch build of the viewer with `VIEW_DEFAULT` true
(`build_viewer`, as `tests/test_view_default.py` builds it), the repository's `viewer/dist` never written; a run's
store goes out gzipped with its size before compression (`compressing`), as the public site sends it; the Esri key
only with `--esri`. Ctrl+C or Ctrl+Break stops it. Open points: docs/known-bugs.md ("Line volume, round 6")
(`tests/test_lan_app.py`, `tests/test_lan_gzip.py`).

## `tools/record_check.py`

Run by hand: the completeness check of the data record (docs/regression-tests.md, "The completeness check of the data
record"). `record_check.py <entry> ... [--out <folder>] [--keep] [--also <cache path>] [--reverse] [--copy]`: per
regression entry a scratch cache built only from its stored record (`tests/regression-data.json`) by a hard link per
file (a copy only with `--copy`), each file with a recorded checksum checked against it first (`build`: a file gone,
other bytes or a name not relative to the cache is a `RecordError` naming it), the files' index rows, the "missing"
marks of the folders the record touches, the recorded Nominatim answers only; the empty mirror stand-in
(`mirror_stand_in`) and dummy keys. A file written in place (`written_in_place`: databases, locks, `LAYOUT`...) is
never linked (`place_file`), and `shared_with_real` checks it after the build. Then `tests/regression.py <entry>
--cache <scratch> --cold --no-seed --keep` (`harness_command`) with the network blocked (`block_env`, every proxy
variable; checked first for requests, urllib and GDAL over http and https by `check_block`). The verdict from the
run log's line (ok, data "same", no tile downloaded), the requests tried per host, the first error lines and whether
the run's own record equals the stored one. The real cache is only read (`update._query`); the scratch folder is
removed whatever stops an entry, links as links, a read-only link by the delete that ignores the attribute
(`remove_tree`, `delete_ignoring_read_only`) (`tests/test_record_check.py`).

## `tools/shots_diff.py`

Run by hand: two folders of screenshots (`tools/ui_shots.py`'s, before and after a change) compared file by file:
only in one, sizes that differ, or the share of pixels whose largest channel difference exceeds `--threshold` (8 of
255) and the largest difference; a table sorted by that share and a line of totals, exit code 0 always (it reports,
map tiles differ from run to run); `--out` a difference picture per file that differs (the first picture dimmed, the
changed pixels red). Pillow and numpy (`tests/test_shots_diff.py`)

## `tools/ui_metrics.py`

Run by hand: counts and measurements of the UI for design work, with no pass or fail (the user picks thresholds from
the numbers; the bounds are parameters). `static` reads the source only: viewer/src's CSS by its own scanner (no
nested rules), the .ts/.tsx code without comments and regular expressions, `locales/en.json`: distinct font sizes
(`var()`/`calc()` "unresolved"), radii, z-index values, the px lengths of padding, margins and gaps with those off R7's
steps and their places (`R7_STEPS`; a length inside `calc()` or `env()` not counted), normalised colour literals
outside `ui/tokens.css` (in the CSS also its 148 named colours, `CSS_COLOUR`), the monospace font and its uppercase, "the same grey box" per selector, characters used as
icons or joints (those in an `aria-label` or `title` apart, the demo pages left out unless `--with-demos`), dense
strings per literal, the catalogue's words per group with the texts over R10's limits (`r10_over`: `R10_LIMITS` by the
key's kind, `R10_BY_ROLE` by role, the coverage page's catalogues too; `tests/test_words.py` fails on the same lists),
.tsx files with English text and no `t(`. `pages` measures every state of
`ui_shots.PAGES` through `ui_shots.serve`, `select_pages`, `left_out_by_run` and one `shoot_all(act=,
bypass_csp=True)` per device and theme (axe-core cannot be injected under the app's CSP; the screenshot tool's own
contexts never bypass it), on a `--data-dir` of its own (one run per data folder; `--fresh` builds it anew; a kept
folder is only safe while the checkout that made it exists). Per state, where the screenshot would be taken: every
control's target size (with an absolutely positioned `::before`/`::after` that grows it, a checkbox or radio by its
largest label, the part no ancestor clips, per axis and from the containing block up; unreachable ones apart; covered
ones marked with the element hit at the centre of their seen part, still counted; a link or button in a sentence
apart: inline, and its block holds words outside controls; signatures without state classes, `BASE_CLASSES` kept by
hand); every visible text's rendered size (SVG scaled) with its zone (a map's credits or scale) and nearest named
ancestor; the document's width; elements that scroll sideways; rendered grey boxes among containers; axe-core's
violations and "incomplete" by impact (`viewer/node_modules/axe-core/axe.min.js`, a development dependency; without it
the axe part is left out with one line). `pages-states.jsonl` keeps every size and a `definitions` number, so
`--summarise --controls 40 --text 11` cuts at other bounds without a pass and names a log of older definitions; a
state whose wait timed out or that failed is "not measured" with its reason and never counted; a state a device or
the run cannot show is "left out" with its reason; a stopped pass leaves its remaining states recorded. `pages.json`
and `pages.md`: totals per device and theme, page families by name prefix, lists by signature; `pages-run.json`: the
seconds and whether each pass finished. Exit code 1 when a state was not measured or a pass did not finish. Known and
left: docs/known-bugs.md, "The UI measuring tools" (`tests/test_ui_metrics.py`)

## `tools/ui_walks.py`

Run by hand: task walks through the app, counted. Each walk of `WALKS` (a user of `ui_shots.serve()`, a device of
`ui_shots.DEVICES`, what the browser remembers, a start address, its steps) is driven with Playwright on `serve()`'s
public site. Before each action it counts the surface's visible, enabled controls and words, then times the action to
its expected state and checks for feedback within 300 ms. Per walk: screens, taps or clicks, keystrokes, changes
between pointer and keyboard, decision points (an action among more than 4 controls), words, waits, dead ends. Writes
a screenshot per step (share links masked), `walks.json` and `walks.md`; `compare` checks two runs' counts; `probe`
lists a surface. No walk starts a search. The data folder must be a fresh one: a folder that holds a job or a
favourite is refused (R4 saves a favourite, and Home then counts differently) (`tests/test_ui_walks.py`). A walk's
`page` names the result page it opens ("today", the default: today's page pinned through `tools/today_page.py`, or
"view"); `VIEW_WALKS` (`--view`: VR2, VF2, VR3, VR4, VR4 last as R4 is among today's) are today's result walks done in
the view, each with `mirrors` naming today's walk it counts against; today's and the view's walks never run together,
each needs a fresh data folder (`tests/test_ui_walks_view.py`). Every context has the place map's first view pinned
(Żabi Koń, zoom 13: `tools/start_view.py`) whatever the walk's memory: the walks press the clip's place.

## `tools/perf_*.py`

Run by hand: the measurements of docs/performance.md: `perf_run_load.py` (a run's result and its first line's 3D view
opened in headless Chromium on the local app over a scratch data folder, the runs copied and the cache linked: the
page's User Timing measures, `viewer/src/perf.ts` "fal:run:*"/"fal:3d:*", the long tasks and heap, data.js as a script
against fetch + JSON.parse (a run saved since store wave 4 has no data.js: left out, said in the report), gzipped
sizes and their times at 10/50/200 Mbit/s; a run needs run.json and its store or data.js, its first line from the
store (`first_line`, data.js for a run saved before it; `line_read` says which); `tests/test_perf_run_load.py`),
`perf_profile.py` (cores and memory of a search per stage, a timeline chart; `--cores N` like a worker container;
`--memory BYTES` the budget of a compute slot (`search.available_memory` answers it), so an area's tiles are sized as
the web worker sizes them; a bar of parts (`progress.compute.update(n, part=...)`) is listed per part),
`perf_download.py` (the download phase on an empty cache with N threads), `perf_sqlite.py` (`jobs.sqlite` under K jobs
and M open pages), `perf_lines_memory.py` (bytes per line of steps 3, 4 and 5, from a capture of
`perf_line_funnel.py`: `--call`, or of the join of a tiled run's tiles and, for tile files that still hold the pixel
columns (written before 2026-11-01's wave 5), its steps 4 and 5: `--tiles`; the traced heap of one process; step 5
`save_step5`: what `save_run` writes since store wave 4, `mapping.view_columns` and `linestore.write`, or a
`--repo` without linestore.py (a checkout before the store) its text files; `tests/test_perf_lines_memory.py`),
`perf_slot_memory.py` (the memory of one search's whole process tree, as `search.LINE_BYTES` counts it: the search
through `perf_profile.py` in a child process with hooks (the stages, `mapping.view_columns`, `linestore.write`,
the plan's pixels, the square rule's `peak_rows`; `saving.py`'s hooks and hand-over term went with it in store wave
4), the tree sampled every 0.2 s (working sets, private bytes, `--uss` unique sets, the machine's used memory); the
peaks and where they fell, and the unique sets' peak (`peak_tree_uss_mb`, the measure);
`--cores`, `--memory`, `--worker` for a compute slot's shape (the search's own plan only); a refusal as its code, a
missing record or run as a warning; `tests/test_perf_slot_memory.py`, which also pins `perf_country.py`'s copy of
`LINE_BYTES`);
`perf_access.py` (the access grid's memory and seconds, docs/performance.md "The access grid's memory"; another
tree's code through `PERF_ACCESS_REPO`: `plan` the rule's answer without data (what it counts: `ACCESS_AREA_BYTES` x
pixels + `ACCESS_FIXED_BYTES` + 50 B x the largest window; `--area-bytes`, `--area-fixed` replace them for one run),
`stages` step 1 then the grid at once ("once"), in blocks as the search makes them ("blocks": the search area passed
as `search._access_grid` passes it, `--every-block` without it) or every block unsplit ("full"), in a chosen order,
sampled every 20 ms by a sidecar process (numba's kernels hold the GIL): the working set, the private bytes, the file
pages exactly (Windows: less the private working set), the work folder's files on disk, the cgroup's memory and cache
in a container; the grid-wide pass split per pass into mask, regions and after by wrapping access.py's private
functions (those found listed under "hooks"), every block apart; the grid at once against the blocks by rule (a)
(where computed, the area's pixels never left out) and rule (b) (every pixel); `--empty-start`, `--keep-grid`;
`pieces` the masks' pieces strip by strip, the shares of heights, area and blocks, `--capture` the masks as bool
grids; `masks` one mask memory-mapped, bit-packed and in a plain file, each in a child process; `compare` the pixels
that differ, `--files A B --rule a|b` for two kept grids; `tests/test_perf_access.py`, which relies only on
`access_grid`, `block_grid` and `_answers`);
`perf_profile.py --tracemalloc` the heap per stage; `perf_window_reads.py` (the bytes, requests, seconds and memory of
a window layer's blocks over a circle on an empty scratch cache, each mode in a child process: `blocks`, `group=<m>`,
`serial=0|1`, `order=squares|tasks`, `cache=<MB>`, `multirange=`, `gdalthreads=`; GDAL's network statistics through
ctypes into rasterio's GDAL library, our own range requests counted at `ranges.get_range`; the files' internal tiles
as the prediction, per block and each once; `tests/test_perf_window_reads.py`), `perf_reach.py` (the reach of one
anchor over a 3D patch's lattice by batched numpy and by `linesearch.evaluate_lines`, both checked against
`helpers.evaluate_line`: seconds, memory, numba's one-time costs, the representatives of three rules, an answer's
size; what `search.reach_of_anchor`'s engine was chosen on; a run's lines through `run_rows`: the CSV export of its
store into a temporary folder by a child process (the measuring process stays as before step 1), or the lines.csv
of a run saved before the store (its three named cases, `find_run`: in `<data>/runs/`, then in
`--reference-dir`, default `<data>/local/reference-runs`), the results' `lines_read`; `tests/test_perf_reach.py`),
`perf_cached_check.py` (where the time between the start of an area download's pass and its first tile goes, for one
area of a state folder on its real data folder: the plan (`area_download.plan_of(area, work)`, its work folder a
scratch one), `layer.tiles`, the paths, the files asked one by one and by one listing per folder, the index rows
asked one by one and in one query, each pair's answers compared, then `layer.to_download` as a search asks it or,
with `--by-folder`, as a pass does (`sources.layer.EXISTING`), and the prune at a pass's end with `cache.forget`
replaced by a counter (`dry_prune`: nothing deleted); `--only <step>`; it stops when an index answer is not cached;
the cache is written only where a file without a row is adopted by `check`; `tests/test_perf_cached_check.py`)

`perf_run_load.py --view` opens the result view (the page's flag) and reports its phases ("fal:view:*") and which page
drew the run; `--interact` times changes on the open page from the call to two frames later, with their part in script
(the view: a filter, "Top level only", Best, a held level, "Lines from here"; today's page: a filter, the grouping
distance); `tests/test_perf_run_load_view.py`.

## `tools/perf_country.py`

Run by hand: the measurements of docs/country-precompute.md (a country-wide offline layer of line and spot counts):
`bench` (an offline benchmark of a machine on the Żabi Koń clip mirrored into a 4800 × 4800 px mosaic: two fixed
searches through `perf_profile.py` and K searches at once, `bench.json`), `profile` (one search through
`perf_profile.py` with its plan, funnel and counts into `samples.json`; `--tension-by-length`: a pretension by span, a
`sag.TensionTable` assigned as `sag.EnvelopeTable` for the run), `compare` (lines and spots per cell and length band
against a reference run), `cube` (the keys of a sparse counter cube per km²), `relief` (Copernicus GLO-30 of the
catalogue's `europe` layer over each country's OSM outline and each sample: per block of about 1 km the share of 45°
pixels and the relief over windows of 1, 3 and 5 blocks, `relief.tile_blocks`; the countries' km² per bin, joint for
steep share × relief, and the samples' 1 km cells with their edge fraction; `virtual_cells` for a place measured only
at another grid) and `estimate` (country totals: strata of the steep share, the relief below 0.5 %, lines per km² from
the cells, a bootstrap over the places; times from `time_model` per band and grid; `inputs.json` names the strata,
machines, data and services); a run's lines (`read_lines`) from its lines.npz (`profile --lean` until store wave 4;
`--lean` is accepted and does nothing since), its store (`linestore.read`'s columns in memory, since line volume's
round 7 only `STORE_COLUMNS`, the ones it uses, decoded (`read(columns=)`), grouped and in
lines.csv's order: length, clearance, height and the first anchor's coordinates unrounded, so a line at a band's or
cell's edge may take another key than its lines.csv's rounding) or the lines.csv of a run saved before the store,
`lines_from` in compare's, cube's and relief's results; a lines.csv over 200 MB packed once into
`perf_country_cache` in the system's temporary folder, never beside the run;
`tests/test_perf_country.py`

## `tools/perf_line_funnel.py`, `tools/line_funnel_kernels.py`

Run by hand: where the line search's work goes (docs/performance.md, "Order of elimination").
`capture -- <findaline options>` runs a search with `linesearch.find_valid_lines` wrapped and saves the inputs of its
calls (`call-<k>/inputs.npz`, `params.json`, `timings.json` of its three bars; `--calls`, one call per tile);
`analyse` rebuilds the kernels' arguments (`rebuild`, a mirror of `find_valid_lines`' set-up), checks that
`linesearch._free_rings` and `_pairs` still give exactly the results of the frozen references
`ref_free_rings`/`ref_pairs` (copies of 975a1b7) and counts the funnel: rings and pixel reads, every visit of a
partner and the test rejecting it, the visits candidate skip rules would save (none may skip a pair checked pixel by
pixel; F8c as production applies it since 2026-11-03), the work of the anchors with lines, the pixel tests of
`_line_ok` under other orders → `funnel.json`, `funnel.md`; integer counters per anchor, so any thread count;
`tests/test_perf_line_funnel.py`

## `tools/device_page.py`

Run by hand: the 3D view on a real phone (docs/3d-view-contract.md, "Wave 4"): `record` takes the `/api/patch` (steps
1 and 2) and `/api/profile` answers of a few lines of a data folder's runs (`run_anchors`: from the store, or the
data.js of a run saved before it; the index's `lines_read`) from the local app in-process, `serve`
serves them again over HTTPS on the LAN (a self-signed certificate per start, the 3D page as `web.VIEW3D_HTML` gives
it with the app's headers and CSP, `/cache/` read-only, GET only, no accounts) with an iPhone checklist, `measure`
gives the data of one open per line and level (the imagery planned by the page's own `tiles.ts` run in Node, cached
tiles measured, service tiles sampled); `tests/test_device_page.py`

## `tools/obstacle_study.py`

Run by hand: which rule tells trees and buildings of the surface model from the terrain's own rock (docs/roadmap.md,
priority 1). `run <regression ids> --place NAME=OPTIONS --out <scratch>` searches each place in a child process
(`capture`) with its own data folder (cache/ linked, as tests/regression.py), `find_valid_lines` captured as
`perf_line_funnel.py` does (with `obstacles.RULE = None`: the raw surface) plus the grid's georeference and what its
layers came from (`grid.json` with `layer_meta`: `source`, `grid_origin`, the cached files under the grid
`nmt_files`/`nmpt_files`, `ortho`, `area_wgs84`) and the lines (`lines.npz`); a captured place is searched again only
with `--again`. `analyse` (`study.json`, `study.md` of a place): the pixels above each marked line's limit and which
of them each rule keeps (`rule_flags`: A<r> the envelope, A1+W<deg>/<px> the band around steep terrain (radius 1
given), A<r>+V<k> crowns around, B<k> slope tolerance, C<deg> slope mask, D<k> anchor zone, F and F-trees with CHMv2,
A2+T (CHMv2's trees on WorldCover's tree cover stay), A2+H<m> (`HEIGHT_CAPS`: a pixel stays while the surface stands
at most m above the terrain)); the kernel checks (`linesearch.evaluate_lines` over the raw surface gives the captured
clearances, over `obstacles.obstacle_surface` of radius 1 and 2 the marks of A1 and A2; A2 and the raw marks on every
variant); the surface model's own pixels where finer than the grid (`fine_grid`: `fine-nmpt.npy`/`fine-nmt.npy`
memmaps on the finest file's lattice by `sources.mosaic.build_mosaic`, then `warp_max` onto the grid, blocks of rows,
with GDAL's `Resampling.max` and `med` (`FINE_FILES`: `s-max`, `h-max` (surface less terrain), `s-med`, `h-med`),
`fine.json`; GDAL takes every fine pixel overlapping a grid pixel at all, also by half: one more row and column where
the files' edges lie half a fine pixel off), the surface variants avg/max/h/med/hmed (`VARIANTS`, `fine_surfaces`)
counted under `VARIANT_RULES`, with the table of the lines each variant adds over avg (`OVER_AVG_RULE` A2); Meta/WRI's
CHMv2 and ESA WorldCover (range requests here only, kept as `chmv2.npy`/`worldcover.npy` in the call folder), CHMv2's
shift (`chm_shift`) and CHMv2 against the surface's height above the terrain (`chm_against_surface`); the judges
unless `--no-judges` (`judge_layers`: `tools/study_landcover.py` and `tools/study_ortho.py` from the cache of
`analyse --data-dir`, by default the place's `data/`; the orthophoto's thresholds set on the reference masks
(`reference_masks`) into `ortho.json`; `pixel_classes`: green is a tree only on terrain gentler than `TREE_SLOPE` or
where CHMv2 at the pixel reaches `TREE`; `line_verdicts` tree/rock/unknown/none per line and variant; the verdicts of
what each rule un-marks and keeps, also of the lines whose pixels above the limit all lie within `ANCHOR_NEAR` steps
of an anchor; `judge_failure`/`judge_group`: a place summed under the orthophoto, under OSM only (no orthophoto split)
or failed (listed, never summed)); pictures of `--chips-rule`'s groups (A2 by default; with the judges those of
`VERDICT_GROUPS`) in `chips-<rule>/`, five panels (terrain, surface less terrain, CHMv2, the profile, the orthophoto
by `ortho_patch`), and contact sheets `sheets/<rule>-<group>.png`; `report` (`<out>/study.md`);
`tests/test_obstacle_study.py`

## `tools/study_landcover.py`

Run by hand (and by `tools/obstacle_study.py`): OSM's land cover on a captured call's grid (`grid.json`) →
`landcover.npy` (uint8: `NONE` 0, `FOREST` 1 (natural=wood, landuse=forest), `ROCK` 2 (natural=bare_rock,
natural=scree), rock painted after forest; a pixel is the class of the area holding its centre); `landcover_on_grid`
(`osm.theme("landcover")` over the grid's WGS84 box, `osm.polygons`, `area.project`, rasterio's `rasterize`),
`write_landcover` (an empty array, the reason printed, when the theme's tiles cannot be had: Overpass down,
`osm.OverpassDayMax`); Overpass only, one query per new 0.25° tile: the data folder's cap of 75 a day is the limit of
a study run; `tests/test_study_landcover.py`

## `tools/study_ortho.py`

Run by hand (through `tools/obstacle_study.py`): the orthophoto as a judge of trees and rock.
`greenness_on_grid(grid, source_id, lines, cache_dir, zoom=ZOOM)`: the source's orthophoto at `ZOOM` (19; a service of
base tiles only at its `base_max_zoom` at most) in `orthophoto.strip_tiles` around a call's lines, the missing tiles
downloaded by `orthophoto.download` into the data folder's cache (shared with the maps), the GLI (2G - R - B) / (2G +
R + B) and the luminance of each tile pixel put onto the working grid (`Resampling.average` per tile from its
`mercator_box`, a pixel on two tiles weighted by the valid pixels each covers, `Resampling.sum`; NaN outside the
strips or for a failed tile); `threshold(gli, lum, forest, rock)`: `tau` halfway between the median GLI of sure forest
and of sure rock, `overlap` (the share on the wrong side), `bright` (halfway between the luminance medians) and
`bright_overlap`, `dark` (the forest luminance's 5th percentile), None under `MIN_PIXELS` (50); `write_greenness` →
`ortho-gli.npy`, `ortho-lum.npy`, `ortho.json` in a call's folder; `tests/test_study_ortho.py`

## `tools/band_study.py`

Run by hand: which grid and anchor angle each length range of the country layer needs (docs/country-precompute.md, "8.
The band study"). `setup` writes the `country.json` of each study area (`AREAS`: squares of a country, `box_of` as the
option `within`; every band of `BANDS`, the current layer's as layer bands; `PAIRS` of a variant and its reference;
the surface model marking lines over trees), counted by `findaline.py country run <area>`; `analyse --out` compares
each pair over all lines and over those not over trees: lines, spots matched within `TOLERANCE` clusters at both ends
in either order (`matched`), the 1 and 4 km cells with a spot lost and added, Spearman of spots per cell, per length
bin of the cube, the bands' tile and CPU seconds and memory → `study.json`, `study.md`,
`pictures/<area>-<variant>.png`; `tests/test_band_study.py`

## `tools/border_study.py`

Run by hand: the lines the country layer loses at a border, where its outline is a hard limit for both anchors
(docs/roadmap.md, "Country layer", "Lines across a border"). `run <place>` (`PLACES`: boxes across the PL-SK border,
the Elbe Sandstone (DE-CZ), the Wetterstein (DE-AT) and the Zillertal ridge (AT-IT, a neighbour coarser than the
grid); `Place`, `Side`: a source and an outline each) counts each layer band of a country (`country.COUNTRIES`,
Slovakia's by default) over the box grown by the band's longest line with one source's data and grid (`--primary`; the
other side's data from the neighbour fill, `border=True` for every tile), in the layer's fixed tiles and count mode
(as `country.TileWork`), the first anchors in the box only (`counted_box`; so none misses a partner), each line into a
`countcube.TileCounter` of its class (`CLASSES`: both anchors in A, both in B, one in each, other; `BorderSink` reads
the outlines' masks on the tile's grid), `fill_check` where each side's heights came from; resumable per tile
(`<out>/<place>-<primary>/tiles/<band>/<tile>.json`); `exposure <cube>` a built cube's lines and spots within reach of
each neighbour's border (`near_border`: a bin's longest line plus half a cell's diagonal, each cell to its nearest
piece, `border_pieces`); `report` the classes per band and length bin, near the border and per km of it, the two
primaries' spots across the border matched after reprojection (`reframed_spots`, `band_study.matched`), the estimate
for the exposure's cube (the lines and spots across measured in the boxes plus the cube's within reach outside them
times a place's ratio, from bins of `MIN_NEAR` lines of A near the border: it carries over only to a border of the
same kind, a ridge or a gorge) and a run's lines of A against that cube in the cells deeper in the box than a bin's
longest line (`check_against_cube`: equal on Slovakia's) → `study.json`, `study.md`, `pictures/<run>.png`;
`run --resampling <method>` counts with the neighbour's data reprojected by a method of `sources.mosaic.RESAMPLINGS`
into `<place>-<primary>-<method>` (each tile's CPU seconds and peak memory in its meta, `_Peak`), and `report`
compares every run with the other primary's run without a method (`resampling_rows`: *side*, the lines and spots with
both anchors on that reference's side, which the run finds on resampled data and the reference on the data themselves,
and *across*; the cost of each run); `boxes` lists every declared pair of the catalogue (`Source.neighbours`) with the
share of the neighbour's land within `BOX_REACH` of the border that lies inside the neighbour's rough boxes
(`Source.rough_boxes`; `box_reach`, `strip_share`, from the coverage map's outlines, a country's less the regions
other sources cover, the USA's without Alaska: outside them `neighbour_window` never asks the neighbour, and the
border gap gets the fallback's data; every direction is at 98 % or more since the border boxes of 2026-11-06);
`tests/test_border_study.py`

## `tools/truth_study.py`

Run by hand: the truth check (docs/truth-check.md): the search measured against the highlines people have rigged,
SlackMap's known lines, read by `tools/slackmap_data.py` (the ISA's two GeoJSON files without authentication by a
conditional GET built from `sources/net.py`'s pieces (`net._get` sends no If-None-Match and raises on a 304), checked
again after `TTL_DAYS` (30), in the data folder's `cache/slackmap/` (`geojson/lines.geojson.gz`, `spots.geojson.gz`,
`details/<id>.json` one id a second (`DETAILS_INTERVAL`), an upper-case letter written as `^x`; a new top-level folder
under the existing layout, no migration), `KnownLine` with the flags `no_length`, `length_mismatch`, `coarse_anchor`;
`net.HOST_SLOTS_OF` `data.slackmap.com` 2, `api.slackmap.com` 1, a courtesy cap; no licence of the data is published:
nothing of them (ids, names, coordinates, a cluster's id or centre, pictures of a place) in the repository or on the
site until the ISA answers, the tests' lines synthetic, the docs aggregates only): `fetch`; `cluster` (highlines and
midlines, the user's decision: a midline a sub-class, every count total and per type; `--types`; per country in its
source's CRS, anchors within `LINK_M` (300 m) joined (`cKDTree.query_pairs`, union-find), a circle over `RADIUS_MAX`
(1500 m) bisected, the radius the farthest anchor + `MARGIN_M` and at least `RADIUS_MIN` (200 m); options
`--min-length max(15, 0.8 x shortest)`, `--max-length max(100, 1.1 x longest)`, `--source` of `choose_source` at the
centre (`--country-from-lines`: Nominatim only for regions), `--extra` (the pass: `--model sag`); `clusters.json`, ids
`<cc>-<lat>n<lon>e`); `places` (ranked per country and source with the nearest test of `tests/regression.json`,
"covered by" within `NEAR_M` 2 km: `places.md`); `run` (each cluster by `findaline.py` in a child, `search-child`,
with `search._lines`, `search._anchors` and `helpers.find_significant_slopes` wrapped to write the capture:
`grid.json`, `grids.npz`, `anchors.npy`, `lines.npz`, `capture.json` (done; no_lines, a result; failed, with the first
coded error and its message, the child's stderr in `output.log` after `--- stderr ---`), resumable (`--again`,
`--failed`, `--status`, `--ids @FILE`), one data folder `<out>/data` whose `cache/` `studylib.linked_data_folder`
links to the real cache, `--parallel N` children in it (each with its own work folder `work/truth-<time>-<hex>/`,
removed once its process tree ended, since findaline.py on Windows leaves the work folder of a search without lines;
`jobs.kill_tree` at `--timeout` and Ctrl+C), a run's line files (`RUN_FILES`: the store, map.html, ATTRIBUTION.txt
and the text files of a run saved before store wave 4; 31 GB on the first pass) deleted once its capture is written, run.json kept (`--keep-runs` keeps them all); a pass under `tools/test_lock.py run --heavy`);
`analyse` and `report` call `tools/truth_analysis.py` (the match in the grid's CRS: both anchors within
`tol = max(TOL_M 10 m, TOL_SHARE 10 % of L)` either way round (raised to the coordinate quantum for coarse anchors:
matched with a doubtful geometry) and the length within it too, `tools/coverage_contrast.matched` with a radius per
line, `match` the nearest candidate, `best_match` the one of the highest clearance; one reason of `REASONS` per miss
on the captured grid, the first that holds (`structure_anchor`: the obstacle surface `STRUCTURE_M` 3 m above the
terrain at an end without a steep pixel; the ends' pairs, at most `MAX_END_ANCHORS` per end and `MAX_PAIRS`, through
the search's tests in its order: `length_range`, `height_difference`, `clearance_near_anchor`/`clearance_mid` by
`helpers.evaluate_line` with the run's model, sag table and fall zone, `surface_obstacle` under reject, `wall_angle`);
`zone_lift` of a clearance miss (`ZONES` 0-20 m x `LIFTS` 0-3 m by `helpers.valid_at` on the bucket minima, checked
against `evaluate_line`); `--profiles` (`search.profile_of_line` with the saved run's run.json); `study.json`,
`study.md` (recall, clean and terrain recall per type, country, source, length bin and resolution, the reasons, the
zone x lift tables, the failed searches; written from study.json alone), `pictures/`), and `tools/studylib.py` holds
the helpers moved from `tools/end_zone_study.py` (`to_pixel`, `pixels_wgs84`, `disc`, `slope_degrees`, `margins`,
`profile_chip`, imported there again) with `linked_data_folder` and `grid_namespace` (the object
`end_zone_study.diagnose_line` reads, from a capture); the outputs outside the repository (`local/`);
`tests/test_slackmap_data.py`, `tests/test_studylib.py`, `tests/test_truth_study.py` (the Żabi Koń clip offline, also
with `--parallel` and the sag model), `tests/test_truth_analysis.py` (synthetic captures whose lines are
`find_valid_lines`' on the same grid)

## `tools/prune_study.py`

Run by hand: what a pruning rule keeps of a saved table of lines and an audit of what it drops (line-volume study,
K-49), offline, nothing written beside the run: `<run folder> --rule <name> [--param k=v] [--rules-file F.py]
[--radius M] [--known <truth-check pass folder>] [--terrain F.npz] [--pictures] --out <folder>`; rules are functions
from the table to a mask of kept lines, registered with `rule` (`higher_wins`, `best_per_cell_pair` shipped);
`table.terrain` the grid under the anchors for rules that judge an anchor by the ground; the table of a run's store
(the CSV export in a temporary folder, the search's order and unrounded values from `linestore.read`: `Table.source`
"store") or of a run saved before it (lines.csv, with lines.js "lines.js"); places by `mapping.group_lines`; `audit.json`, `audit.md`, `violations.csv`, the same on every run and number of threads; known
lines as counts only; `tests/test_prune_study.py`

## `tools/estimate_study.py`

Run by hand: the size of a search estimated from a sample before its pairs (`search.sample_estimate`, the web
worker's estimate, docs/line-volume/spec-search.md section 2) against the exact count, per case, fraction and seed,
in both designs (anchors: the lines found, part P4; the square rule's squares: the lines kept, part M2), offline from
the cache: `[--fractions F,..] [--seeds N] [--seed-rule study|search] [--owner USER] [--designs anchors,squares]
[--square M] [--exact] [--limit N] [--name NAME] [--out F.json] -- <findaline.py options>`; step 1 once, each tile's
window and anchors as the search's, one `sample_estimate` per design, fraction, seed and tile; seeds of the studies
(`default_rng([1000 + s, tile])` anchors, `[2000 + s, tile]` squares) or the search's own (its hash, with the job's
owner); `--exact` the lines found, kept after the join, kept per tile before it and the keys seen from their first
square; `--limit` the band's verdict; JSON written whole then renamed, no coordinates; `study()` in Python;
`tests/test_estimate_study.py`

## `tools/area_download.py`

Run by hand: the elevation models of a whole area into a data folder's cache, nothing else (`country run` then finds
them cached), resumable and for weeks:
`run <name> --area osm:<name> --source <id> --resolution <m> --data-dir <data> --state-dir <state> [--host-slots host=N] [--min-free-gb G] [--max-memory-gb G] [--queue key] (`plan_of`: the outline clipped to `Source.coverage_boxes` by `area.clip_outline_file` into the pass's work folder, the km² left out printed; the stored outline unchanged)`
a supervisor (one per area, a `FileLock`) starting passes, each a process of its own below the normal priority with
`GDAL_CACHEMAX` 512 MB unless the environment sets it (`CachedIndex.tiles` remembers an index out of reach as None for
the process, which would skip the whole layer: a pass names that a failure). A pass plans the source (`plans_of`:
`plan_of`, and the stand-in's plan where `Source.instead_without_data` names one (alaska → alaska_ifsar, which
`choose_source` never applies to a source given by name; alaska's own plan holds `usa`'s stack, so its row lists
OPR over every square without a 1 m block), its layers labelled "terrain (alaska_ifsar)", the totals
over both: `Reporter.next_plan`; a stack's source (usa, alaska) is downloaded in two phases by `download_layers`:
its first member (the 1 m DEM) listed and fetched as any layer, then each lower member (OPR) lists its blocks only
over the squares the cover leaves to it and fetches them (`sources.layer._lower_phase`; `on_listed`:
`Reporter.lower_listed`, `on_lower`/`on_lower_failed`: `Failures`, never counted as failures in a row; the cover and
the phases: `Stack` in docs/code-map/sources.md), the covered lower blocks deleted after the downloads
(`delete_covered`); a pass asks each layer's `to_download` for its counts and hands the first plan's
answers to `download_layers(listed=)`, so the source's own layers are asked once (a stand-in's ask again before
their download, hours later), and asks about the files by folder, `run_pass` setting `sources.layer.EXISTING` for
the pass and giving it back: docs/performance.md, "The check of cached tiles"; every pass of a start asks the
index of each plan's layers that renew again before the listing until the start's renewal went through (`_renew`:
`sources/renewal.py` with the start's time, the state's `renewal_since` set by pass 1, as `since`, so a later pass
asks only the answers the start has not yet asked successfully; the state's `renewal` the row's text while it runs
and `renewed` the start's totals, `passes` (the pass's number), `asked` (this pass's asked and skipped), `open`,
`through`, carried by `Reporter` to the start's later passes, which once it went through do not call the renewal;
pass 1 writes the state as it begins, so no later pass takes an older start's time; a failure of it never a stop),
inside
its `try`: a `SearchError`, `ValueError`, `RuntimeError` or `OSError` of
planning (Denmark's key, an unknown outline) is a `Stop` with its text; the window layers' groups are
`country.PREFETCH_GROUP_M` times the finest native resolution of the plan's grouped layers (`_group_m`: a group's
window is read on the files' own pixels, whatever the grid's; Luxembourg's and Scotland's 0.5 m float64 files at the
app's 1 m minimum took about 5 GB a thread in 10 km groups and the passes were OOM-killed on a 62 GB server; 5 km for
them). Exit codes: `EXIT_DONE` 0, `EXIT_FAILED` 3 (tiles that failed, in `<name>.failed.json`; a failed tile goes on:
`sources.download_layers(on_error=)`, `Failures`), `EXIT_STOPPED` 4 (`Stop`: the plan, an index out of reach,
`FAILURES_IN_A_ROW`, a disk under `--min-free-gb`), `EXIT_RESTART` 5 (`Stop(code=EXIT_RESTART)` at the first tile
after the beat saw the process over `--max-memory-gb` (`memory_gb`, a quarter of the machine's memory by default, 0 no
budget), or holding `BIG_PASS_GB` (2) or more while the machine has less available than `machine_free_gb` keeps
(`MACHINE_FREE_SHARE` 5 %, at least 2 GB: four big areas at once filled the Unraid server, 2026-11-14), and only
when it is the largest running pass of the state folder (`biggest_running`: the other areas' states written within
`RUNNING_STATE_S`, stage listing or downloading; a tie by name), so big areas restart one a beat; the message
keeps the sample that crossed: the supervisor starts the next pass at once and counts `restarts` in the state),
`EXIT_NOTHING` 6 (no tile under the outline, or every tile without data). After the pool `_count_missing` (`cache.count_missing`: the rows
"missing", one query per top-level folder) puts each layer's tiles without data into the state (`layers[k].missing`,
`tiles_missing`: the table, the page and the window's row show them). The supervisor: `EXIT_DONE` ends; `EXIT_RESTART`
at once when the pass made progress (`tiles_done` or `mb` grew), else after `RETRY_SECONDS`, and `ATTENTION_PASSES`
restarts without progress in a row "needs attention" (the budget too small); a restart never counts towards the other
attention rows; `EXIT_NOTHING` "needs attention" (exit 2); any other code after `RETRY_SECONDS`, and
`ATTENTION_PASSES` passes in a row ending the same way (`EXIT_FAILED` with the same tiles; `EXIT_STOPPED` with the
same message: Slovenia looped 37 passes at "50 failures in a row", Denmark 13 on a missing key; a crash, any other
code, with the same last line of the log, `_last_line`) "needs attention". A pass without `FINDALINE_CONTACT` warns in
the log and in the state's message (`NO_CONTACT`) until its first tile. The `Reporter` (the listener of the bars and a
thread every `STATE_SECONDS`) writes `memory_gb`/`memory_peak_gb` and a fourth column of the history CSV (old rows
read as before); its index counter lists this area's 0.25° tiles once per pass (`sources.indexes.cached.index_tiles`
when present, else the grid's box) and counts only their answers in the shared folder (`_index_folders`,
`_index_counts`). `--host-slots` sets `net.HOST_SLOTS_OF` and `layer.DOWNLOAD_THREADS` of this process only; the
outline in the state folder, never in `countries/` (`country._partition` would take it off the next country's
outline); `status [--watch S]`, `stop <name>`, `<state>/status.html` (one page for every area of the folder, from
disk), `<name>.state.json`, `.history.csv`, `.log`. On a network share: the data folder local (SQLite's WAL does not
work over a share) and the tile folders symbolic links to it; `tui --settings <file>` the window below;
`tests/test_area_download.py`; the window's Start says which rows ask USGS's index again (`area_rows.renews`) and
a row in a renewal shows its text (`state_text`)

The queue (`run --queue <key>`, `Area.queue`; the window passes the source of a row whose source has parts): the
areas of one key download one at a time, in the order their supervisors were started. Before each pass a supervisor
takes its turn (`_take_turn`: the `FileLock` `<key>.queue.lock` of the state folder, the key's characters unfit for
a file name replaced; an OS lock on a local disk, so a killed supervisor's is free at once; the state folder is
never on a share, where filelock may fall back to a lock file that a kill leaves behind): its state says `queued`
with its ticket (`queue`, `queued_at`: `_ticket`, the starter's time in `FINDALINE_QUEUE_TICKET`, which
`area_rows.start` sets so that rows started in a loop keep the rows' order, else the supervisor process's creation
time; then the name), written again every `STATE_SECONDS`. It tries the lock every `POLL_SECONDS` and, holding it,
keeps it only when no area waits in the same queue with an earlier ticket (`_ahead`: a state `queued` written within
`RUNNING_STATE_S`, so one killed while it waited is passed over; the other states are read only with the lock in
hand, never while another area downloads: fifty waiting supervisors read nothing), else gives it back. With the
turn its state says `listing`, so no later area takes it for waiting (a state left at `queued` held the next area
back for `RUNNING_STATE_S` and made the tests pass without the lock: the code review of 2026-11-18). The first time
it waits `QUEUE_SETTLE_SECONDS` before trying, so supervisors started together have written their places: the
one-at-a-time rule is the lock's, the order as good as those states. The turn is kept for a pass started again at
once (`EXIT_RESTART` with progress) and given up for a wait of `RETRY_SECONDS` and at the end (`rest`); the ticket
stays, so the area is the next again. The stop file ends a queued area as a running one. `summary` gives a queued
area no speed or time left; the window calls it live (`LIVE`), so Stop works on it and Start does not start it twice,
and counts it apart ("1 downloading, 49 queued").

## `tools/area_download_tui.py`, `tools/area_rows.py`

The window of the area download (`area_download.py tui --settings <file>`, Textual, the group `tui`: not in a plain
`uv sync` nor in the image; `area_download.py` imports it only for that command): the coverage map's areas
(`area_rows.catalogue`: `coverage.json` and the areas of `sources.HELD_SOURCES`, continents and km² from `shapes.json`, a region takes its country's
continent; `COUNTRIES` the titles, `sources.AREA_NAMES` each area's Nominatim name (also the country layer's
territories), each checked once against the outlines: an administrative boundary of the area, larger on a coast by the
territorial waters), the parts of the country-wide sources (`area_rows.parts`, `PARTS`: the 50 states of `usa`,
"United States: Texas" / `united-states-texas`, and the 13 provinces and territories of `canada`,
"Canada: Alberta (NRCan)" / `canada-alberta-nrcan` showing "Alberta · canada" beside the regions of the map of the
same provinces; rows only, no areas of the map; their km² a table of land areas; Nominatim's name
"<part>, <country>" unless the table gives another: "New York State", "Washington State", since the plain names give
the city and the District of Columbia, each checked against its outline on 2026-11-18; `PART_NAMES` keeps the name a
part's download ran under before, Utah's `utah`; the country-wide row of such a source keeps its place with
"(slow)" after its label, `SLOW`, and the Start question says why, `slow_note`: the user's word of 2026-11-18)
plus the settings' `extra` (one of a part's name replaces the
part), grouped Continent → Country → area (`Group`, a `Collapsible`, per
continent holding one per country of two or more rows, with rows of `Checkbox` subclasses: a `DataTable`'s first click
only moves its cursor, a `SelectionList` has no cell to click for the target). A country of one row (after `PARENTS`
and the extra rows) has no group: its row sits in the continent by its title, in the countries' order, so nothing moves
when it gains a second row (`SINGLE_ROW_COUNTRY_LEVEL`, False by the user's word of 2026-11-15). `Row.country` is
`COUNTRIES`' name after `PARENTS` (a territory under its country: Saint-Barthélemy, Saint-Martin,
Saint-Pierre-et-Miquelon under France, Puerto Rico and the US Virgin Islands under the United States, Åland under
Finland; an empty table gives each code its own country). A row's continent is where it lies (the user's word of
2026-11-15): its own outline's, else `REGION_CONTINENTS` (Guadeloupe, Martinique and the Caribbean Netherlands in North
America, French Guiana in South America, Réunion and Mayotte in Africa, Tokyo and Shizuoka in Asia), else its
country's; so a country may have a group under two continents
(`group-europe-france`, `group-north-america-france`). `Row.label` is what a row in a
country's group shows (the region's or territory's name, a country-wide row "Whole country · <source>"); the title and
name stay the full ones. An extra row's country is its `"country"`, else its title's part before ": " when that is a
known name, else its title (a territory's name through `PARENTS`); continents, and countries within one, whose names
slug alike are one (`_one_spelling`: the group ids are slugs). Sorted by `CONTINENTS`, country, the country-wide row first, label. Each group's title
carries its count and ticked count; at start the continents open and a country's group only when one of its rows has a
state (`FOLD_AT_START`); the filter matches title and country, opens the groups with a match, hides the others and
gives the folds back when cleared; up and down walk the visible titles and boxes. A checkbox
only chooses; Start and Stop ask first (`Confirm`, the focus on Cancel). A finished row can be ticked and
started again (the user's word of 2026-11-18; its box was disabled before): the question says "again"
(`start_word`) and that only what is missing or new is downloaded, which is how a row gets a layer or a
stand-in its source gained after it was done. A row's name is its name in the state folder
(`slug` of the title: `poland`, `czechia`, as the downloads started by hand). The settings (a JSON file outside the
repository: the docstring of `area_rows.py`) name the state folder, a contact (`FINDALINE_CONTACT` of what starts,
never on a command line; an e-mail address with a dotted domain or an http(s) address, `contact_ok`, else a
`SettingsError`), the targets (`data_dir`, `min_free_gb`, `max_memory_gb`, `tiles`: the folder on a share) and rows'
targets, `host_slots` and `max_memory_gb` (the row's over the target's, as `--max-memory-gb` of `command_of`; neither:
the downloader's default); the target chosen in the window is kept in `tui-targets.json` of the state folder. Start:
`links_of` (a share's tile folders, `Layer.folder`, a stack's every member's, `layer_folders`: `usa/3dep-1m` and
`usa/3dep-opr`, as links from the data folder's cache; a real folder with tiles
stops that row; the folders of the source's stand-in by the same rule, `link_folders`: a download fetches the stand-in as well, `usa/3dep-13/live` for a state, `usa/ifsar-5m` for Alaska, and a stand-in's folder left on this disk would keep every later row of the source there; a row whose stand-in's link could not be made is not started either), `make_links` (LAYOUT first, or a new cache with links in it is refused as another layout;
`os.symlink`, else one UAC window on Windows without Developer Mode: `_elevated`, a script with its BOM for PowerShell
5.1), then `start`: `area_download.py run` detached (`_detached`: a hidden console of its own on Windows, a new
session on Linux, so it outlives the window and its terminal); a row of a source with parts (`usa`, `canada`: the
states, the country-wide row, Puerto Rico, the US Virgin Islands and an extra of that source) in the queue of its
source (`command_of`: `--queue <source>`; a row whose turn has not come shows "queued"), the rows of every other
source at once as before (Finland and Åland, one source, still start together). State from the state folder (`ad.areas`), as `status`.
Everything has a key (a text console has no mouse); `tests/test_area_rows.py`, `tests/test_area_download_tui.py`

## `tools/job_stats.py`

Run by hand (also on the VPS host with its `python3`: standard library only): where the computing time of the finished
searches goes, read-only from a `jobs.sqlite` (`--immutable` for a copy): by model, resolution, longest line,
circle/area and goal of the form (its copy of `params.PRESETS`; the three presets before the goals as "typical (old)",
"long (old)", "short (old)" for the searches made with them), the computing seconds (sum, median, p90), seconds and CPU seconds per step and per stage, the
funnel's ratios; `--phases`: the seconds between a job's timestamps (the waits for a download and a compute slot, the
phases), the computing seconds outside its steps, the steps `orthophoto` and `other`, and the tiles of an area
(number, the largest one's Mpx) from its "--- Tile k of N" lines; jobs from before migration 16 from their info
events; no ids, titles or places; `tests/test_job_stats.py`

## `tools/wesm_summary.py`

Run by hand: counts of USGS's table of surveys (WESM, one row per 3DEP survey; `--csv` a file or its address, one
GET with the app's User-Agent): by default the lidar surveys that have an OPR DEM and no 1 m DEM (357 on
2026-11-22), `--all` every lidar survey with an OPR DEM (2,207), counted by the 1 m DEM's status and reason, the
height unit and the kind of vertical CRS, the kind and unit of the horizontal CRS, the pixel class and the state;
`--json` writes the counts and each row's classes. Read-only; made for the plan of OPR DEMs for the USA
(docs/usa-data.md); `tests/test_wesm_summary.py` (a small CSV fixture)

## `tools/stack_seams.py`

Run by hand (gate B-2a of the USA's OPR task, spec-b2.md A12): from a data folder's cache only (no index asked, nothing
written there: counts in memory, rows read read-only; `--fetch-slope` downloads into `--out`), `squares` lists the
squares a stack's first member leaves to the lower one over a circle (their kind: no first-member block, a missing
block, a partly empty block; beside first-member data; the pixels the lower block wrote; its MB; the 1/3″ DEM's mean
slope), steepest first; `seam` gives one square's numbers (the lower member minus the first where both have data, the
step across the seam against the steps inside, the steep pixels and a run's anchors within 3 pixels) and a picture;
`tests/test_stack_seams.py` (made-up members)

## `tools/test_lock.py`, `tools/test_lock_page.py`

The test lock of parallel sessions and agents:
`run [--exclusive | --heavy] [--memory GB] [--resource NAME] [--first] -- <command>` waits in one
first-come-first-served queue (SQLite in `<git common dir>/findaline-locks/`, an OS lock per entry, so a killed
wrapper leaves nothing behind; `PRAGMA user_version` 1: the kinds of `uv run --frozen ...` with uv's own options
skipped, 2: full pytest runs with -n of kind `pytest-all-xdist`, older rows migrated each time (`_migrate`); a new table by `SCHEMA`'s `CREATE TABLE IF NOT EXISTS`, a new column of `entries` by the
`ALTER TABLE` loop of `Queue.__init__`, so older wrappers keep working), `status` lists it (the user's state first,
then the RAM line: free, total, the lock's budget); three modes (`MODES`): shared commands (`SLOTS` 6, below the
normal priority, threads capped to cores / `THREAD_SHARE` 3 whatever the slots: chosen from the lock monitor's data of
2026-11-01..03, a median of 0.8 cores busy per shared command), heavy ones (`--heavy`: big runs that measure nothing,
one at a time beside the shared ones, no slot, normal priority and all threads; a waiting heavy one keeps no shared
one out, only later heavy and exclusive ones, which pass it by their estimate) or one exclusive (normal priority,
nothing beside it); `--first` waits ahead of the waiting ones, never of a running one; `startable` decides, with
backfill: a later command passes a waiting one when it is expected to end at most `SLACK` (120 s) after the running
ones holding that one up that did not pass it, so passing never adds up (`--expect S`, else the times of the same
command or its kind in the table `history`, to pass the longest of its kind's last runs; without an estimate, first
come first served); the RAM guard (psutil optional: without it nothing is sampled or guarded): each wrapper samples
its command tree's RSS every `POLL` (`_tree_rss`, the tree listed again at most every `TREE_EVERY`: 75 ms with 600
processes on Windows), writes it to `entries.rss_bytes` (`Queue.touch`, with the read of `stop`) and the peak to
`history.peak_bytes`; `Queue.peak` (`--memory GB`, else the largest of the same command's last peaks, else its kind's
90th percentile) against `memory_budget` (the smaller of available − `RAM_MARGIN` 2 GiB and `RAM_SHARE` 0.8 of all
memory (the user's setting, table `settings`, read at every look so a change reaches waiting wrappers at once:
`test_lock.py ram-share [90|--reset]`, the page's "RAM limit" choice, `POST /api/ram-share`; `SHARE_MIN`/`SHARE_MAX`
0.5-0.98; `status` and the page show the limit, what the running commands may still grow by, and the budget) − used,
less what the running ones with a peak may still grow by and the peaks admitted before): a shared or heavy one that
does not fit waits "for memory" (counted toward `--wait`) with a reservation from the running shared and heavy ones
with a peak, so a later shared one that fits passes it; exclusive ones and those without a peak are not guarded; the
default `--timeout` the mode's (`TIMEOUT`: 1 h shared, 3 h heavy and exclusive) or `TIMEOUT_FACTOR` 1.5 × the estimate
when longer (`_timeout`, said on stderr); the user's state (table `state`, row `user`: `free`, `heavy-ok`, `busy` or
`quiet`, `STATES`, none = free; `until` and `after` (free unless given) resolved by every reader,
`user_state`/`resolve_state`, no timer;
`state [free|heavy-ok|busy|quiet] [--until HH:MM|'YYYY-MM-DD HH:MM'|+2h|+90m] [--after S] [--note T]` prints or sets
it, from any checkout): `startable(state=)` holds a waiting exclusive while `busy` or `heavy-ok`, a heavy one while
`busy` (while `heavy-ok` it starts tamed, `tames`: below the normal priority, `HEAVY_TAMED_THREADS` 16 threads at
most, `FINDALINE_TEST_LOCK=heavy-tamed`, `entries.tamed`; one started while free keeps its threads and priority,
"running untamed" in `status` and on the page, `untamed`) and every waiting one while `quiet` (`held`: not admissible,
it holds nobody up and has no reservation, so the shared ones behind it start as if it were not there, without an
estimate; `blockers` never names it), never a running one, `--first` among the admissible ones; the time held does not
count toward `--wait`; the wrapper's "waits" lines name the state (`describe_state`: "the PC is in use (busy since
14:02, until 18:00, then free)") or the RAM guard's need ("waits for memory: needs ~12.0 GB, 7.3 GB free for it (RAM
48.1 of 64.0 GB used, limit 80 %)"); a stop from the page (`entries.stop`, `Queue.request_stop`): the wrapper waits
for its command in rounds of `POLL`, reads its row (`stop_requested`), kills the tree and exits 125 (`STOPPED`), a
code never recorded into `history` (no estimate shortened); the page (`test_lock_page.py`: standard library and
`test_lock` from its folder, a `ThreadingHTTPServer` on 127.0.0.1:8771 (`FINDALINE_LOCK_PAGE_PORT`), meant for an Edge
app window): `GET /`, `/page.css`, `/page.js` (CSP `default-src 'self'`, nothing inline, dark and light),
`GET /api/state` (the state with its text, `now`, `slots`, the live entries of `Queue.live()` with `expected_end`,
`held_by` (busy, quiet, memory: `Queue.admission`), `reason`, `stop`, `tamed`, `untamed`, `memory`, `rss`, `peak`; the
top-level `memory`: available, total, budget, or null without psutil), `POST /api/state`
`{value, until, after, note}`, `POST /api/stop` `{id}` (a running entry, else 404); a POST needs the header
`X-Test-Lock: 1` and an own or absent Origin, else 403, a Host other than 127.0.0.1/localhost at the port 403, other
methods 405, other paths 404, a failing request 500 with the server going on; the slots and the RAM line in its
header, the buttons Free / Heavy OK / Busy / Quiet, the "until" choices (1, 2, 4 h, 18:00, 07:00, any time, then a
state), Stop asked once, a refresh every 3 s; `serve [--port N]`, `install` (Windows: the scheduled task "Find-a-Line
test lock page" at logon and every 5 minutes while it is not running (the restart settings act only on a failed
start: Windows closing it before an update's restart counts as a finished task), the main checkout's `.venv` pythonw
and its copy of the script, restarted every minute on failure, started at once, by PowerShell's `Register-ScheduledTask`; the desktop shortcut `Test lock.lnk` running
`msedge --app=http://127.0.0.1:8771/`, Edge from the registry's App Paths), `uninstall`, both with `--dry-run` (an
agent runs neither for real: the user installs it); a full pytest in parallel processes (pytest-xdist): a command
of kind `pytest-all` (no test chosen: `_selects`; the tests folder itself named counts as none, `_whole_suite`)
gets `-n MODE_WORKERS[mode] --dist loadfile` after the word pytest when it is queued
(`parallel_command`; 6 workers shared, 8 heavy and exclusive), unless it names its own `-n`/`--numprocesses`/
`--dist`/`--tx`/`--maxprocesses` or `-p no:xdist` (`-n 0`: a serial full run), gives one of `SERIAL_ONLY` (--pdb,
--trace, -s, --collect-only, --looponfail, --stepwise) or its Python has no xdist (`xdist_available`: a probe import;
a line says it runs serially); kind `pytest-all-xdist` (`PARALLEL_KIND`, `pytest_workers`), so its estimates and
peaks stay apart; `WORKER_THREADS` 3 threads a worker (`_environment(workers=)`; tamed: `tamed_workers`, at most
`HEAVY_TAMED_THREADS` in all, the entry's command rewritten, `Queue.set_command`); a shared one counts
`slot_weight` = ceil(workers / `WORKERS_PER_SLOT` 2) slots and, waiting for them, keeps them reserved in `startable`
(a later shared one passes it only by the backfill rule, so it is never starved); with no history its peak is
`MEMORY_BASE_GB` 6.0 + `MEMORY_PER_WORKER_GB` 0.65 a worker; `status` adds "6 workers x 3 threads, 3 slots"
(`_parallel_text`); `tests/test_test_lock.py`, `tests/test_test_lock_parallel.py`, `tests/test_test_lock_page.py`

## `tools/test_times.py`

Run by hand: where a pytest run's time goes, from its JUnit files (`show`: seconds per file and per test with shares,
the counts at ≥ 1/5/10/30 s), two runs compared id by id (`compare A B`: ids in one only, outcomes that differ,
seconds per file side by side; exit 1 on a difference; a serial and a pytest-xdist run write the same ids), and setup
/ call / teardown from pytest's `--durations` lines (`durations LOG`); standard library only;
`tests/test_test_times.py`

## `tools/review_units.py`, `tools/review_*.py`

Run by hand: the code review programme's helper (docs/code-review/spec.md, section 5.3), one command line over git,
`ast` and the unit map; files read from a commit through git, never the folder tree; output only outside a
repository or under an ignored folder (`review_common.private_dir`). `review_units.py`: `check`, `sizes`, `ledger`,
`validate` (the account in the form of instructions/common.md, whose two examples a test runs; `check_account`, a
function's line tied to one entry by its file block, module or range: `_tie`, a `not read:` name by its file block or
module: `_not_read_entries`, a problem where that file's line says all read, names only: `_not_read_names`;
`place_rows`, a second table's rows by their shape, a root file by the part's places or their header, with
`--places` the rows against the part's places: `compare_places`; with an account the findings' files and lines against the commit:
`check_finding_files`) and the command line; `review_common.py`: git, the map's patterns, the outline (Python by `ast`, the
viewer by TypeScript 7's API in `viewer/node_modules`), the count of an account's `<all>` (`counted_entries`, which
`packet` prints and `validate` checks), rules, imports, `LATE_PER_RUN` (150); `review_measures.py`: `measures`
(section 3.9), `unused` (section 3.8); `review_places.py`: `places` (its `SIGNATURES` and sweeps.md's ids are a
pair), `packet` (the counts an account copies: `job_files`; the area's digest and its overflow as digest-more.md;
the leads of `PACKET_LEADS` only, `--all-leads`; a sweep's part and a run of late places: in digest.md the items
that concern their places, every other item of their areas in digest-more.md, only their places' leads:
`digest_matcher`, `place_spans`; `--digest-matched-only` leaves the other items out); `review_changed.py`: `changed`
and the catch-up's forms (section 3.13);
standard library only; `tests/test_review_units*.py` (made-up git repositories, `tests/test_review_units_tree.py`)

## `tools/flaky_repeat.py`

Run by hand, wrapped in `test_lock.py run --heavy`: a failure rate of one test or a few, `k failed of n runs (load K)`
as docs/known-bugs.md counts it; `--runs N` pytest processes one after another (`-p no:cacheprovider`, each its own
`--basetemp ROOT-<i>`, default ROOT `C:\fal\rep`, and `--junitxml OUT/run-<i>.xml`; a ROOT or `ROOT-<digits>` that
exists, an `--out` over them, or a `--basetemp` / `--junitxml` among the pytest arguments, refused), the environment
without `ESRI_API_KEY`, `PYTEST_XDIST_WORKER` and `_COUNT`, with `--env NAME=VALUE` added (values never printed or
recorded; `--env FINDALINE_TEST_TRACE=1`: a failed test's Playwright traces in its kept basetemp's `traces/`,
`tests/browser_trace.py`, a traced rate not comparable with an untraced one); each run in a process group of its own
(POSIX: a session), on Windows started as `-c RUN_BOOT` (its interpreter joins a job of its own, kill on close, and
takes Ctrl+Break as Ctrl+C): what a run leaves running is
ended with it; an interrupted run (Ctrl+C / Ctrl+Break / SIGTERM to the tool) is asked to stop as a console would
(its teardown runs), then after `GRACE` (5 s) its tree is ended (`stop_run`, `end_tree`); `--load K` processes
spinning one core each (`LOAD_CODE`, mark `flaky-repeat-load:<token>` in their command line) from before the first
run to after the last, each ending when its standard input, a pipe only the tool holds, closes: so also after an
interruption, a raise, or the tool killed (a killed tool's run is not ended by it); a run passed with status 0, failed
with 1 and a complete JUnit file naming a failed test (`junit_failures`, `result_of`; the names in its line and
`summary.json`), else "not run" (counted apart; the tool exits 2); a run that cannot be started: one line, exit 2; a
passed run's basetemp, log and JUnit file removed (`--keep-logs`), a failed or interrupted one's kept and recorded;
`--out` (default `ROOT-out-<time>`) holds them and `summary.json` (written after every run); `--until-fail`; the
docstring says what such a rate means beside a parallel full pytest; standard library only;
`tests/test_flaky_repeat.py`

## `tests/browser_hosts.py`, `tests/browser_trace.py`

The browser tests' pytest plugin (registered by `tests/conftest.py`; `-p browser_hosts` in a run without it), rule
`browser-tests`. `browser_hosts`: the tests' browsers ask no outside host (`install()` wraps Playwright's `launch`
and `launch_persistent_context`: Chromium's resolver rules, WebKit's refusing proxy; headless Edge's command lines
carry `edge_offline()`), and a test whose page asks a host off the allowed list fails at its teardown, naming it (the
guard: a `request` listener on every context, `flush()`, `begin`/`end` in `pytest_runtest_protocol`). A request that
fails with Edge's `net::ERR_NO_BUFFER_SPACE` (the `requestfailed` listener in `watch()`) takes a snapshot of the PC's
sockets (`tools/socket_snapshot.py`, keyed by the module's own test), which a failed report of that test carries as a
section (`pytest_runtest_makereport`, after a `flush()`): in the log, not in a JUnit file; no retry.
`browser_trace`, called from its wrappers and hooks: `FINDALINE_TEST_TRACE=1` traces every context the plugin
reaches, and a failed test keeps `<basetemp>/traces/<node id>-<n>.zip` (`playwright show-trace`), a passed one
nothing; kept off while a page key (`KEYS`: `settings.WebKeys`) is set or the 3D ring's URL holds a query
(`RING_URL`); BrowserContext.close, Browser.close and Page.close wrapped only when on; its docstring: the closing
cases, the costs, what is not covered;
`tests/test_browser_hosts.py`, `tests/test_browser_trace.py`

## `tests/edge_real.py`

The launch of all the 3D page tests (`tests/test_view3d_ring.py` directly, the seven other files through
`test_view3d.real_dom`), rule `browser-tests`: `page_html` opens a page in the installed Edge through Playwright in
real time (not the dump-dom harness, whose wait stalled on CI), waits for its result elements under one ceiling,
takes `reduced_motion` (the page's prefers-reduced-motion; none: Playwright's default) and `screenshot` (a PNG of the
viewport once the elements came: the pictures by hand, `FAL_SHOT` and `FINDALINE_RING_SHOT`), returns the
Content-Security-Policy violations of the whole launch in `<pre id="csp">`, a watchdog killing only the
launch's own msedge processes (`_launched` reads the browser's `--user-data-dir=` argument, `_of_profile` finds its
processes, `_end_profile` kills them), one `EDGE-REAL` line per launch; `need_playwright()` skips without the group
`ui`, fails on CI; `tests/test_edge_real.py`

## `tools/clean_temp.py`

Run by hand: what tests and sessions leave in the system's temporary folder, by kind with sizes (`-v` every path),
`--delete` removes it: `tests/regression.py`'s folders (kept after a difference or with `--keep`), `ui-shots-*` of
runs that did not end, the extension packages new browser profiles leave (`Cr24` `<uuid>.tmp`), and the scratchpads of
this repository's ended Claude Code sessions (`<temp>/claude/<project>/<session>/`: no running process in any
`~/.claude*/sessions/<pid>.json` names it; without such files none counts as ended); only what nothing wrote into for
`--hours` (2) / `--session-hours` (24); links inside removed as links, never followed (a regression test's `cache` is
a junction to the real cache: Windows PowerShell 5.1's `Remove-Item -Recurse` would empty it);
`tests/test_clean_temp.py`

## `tools/record_answers.py`, `tools/cache_diff.py`

Run by hand: record small real answers of the index services (WFS, STAC, TNM; `bucket1m-usgs`: USGS's bucket and the
TNM index as `tnmbucket.make_unlisted` asks them, read back by `tests/test_usa_unlisted.py`; `tnm-opr`: OPR's answer
at the Oregon cove with an extract of WESM beside it, `wesm.csv` by `_wesm_extract`, read by `tests/test_opr.py`) into
`tests/data/recorded/<interface>/<case>/` with the index JSON the code writes for them (`expected.json`; served again
by `tests/http_server.py`, the fixture `http_server` of `tests/conftest.py`: Range requests, recorded answers, a
request log); compare two cache folders (files, bytes, `index.sqlite` rows but for the times): a search on an empty
cache with the old and the new code of a refactoring of `sources/`
