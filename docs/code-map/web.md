# Code map: the web app, metrics

What the modules of this area hold, in detail: the web app, metrics. Moved out of CLAUDE.md on 2026-11-12; nothing
loads this file by itself, so read the entry of a module before a large change to it. What must stay in sync and the
pitfalls are in `.claude/rules/` (web-app, job-queue, metrics).

## `web.py`

`findaline.py web` (`main(argv, open_path="/")`: the page the browser opens, `findaline.py view`'s `/#run=<id>`): FastAPI on 127.0.0.1 (`TrustedHostMiddleware`, Origin and session token for changes;
`create_app(lan_origins=())`, the local app only and never set by the command line: full origins such as
`https://192.0.2.5:8443` whose hosts join the allowed hosts and whose changes are taken with the page's token, for
`tools/lan_app.py`'s phone test on the local network; a bad origin, a wildcard or the public mode raise,
`tests/test_lan_app.py`;
`SECURITY_HEADERS` incl. CSP; `--public`: the public host, trusted proxy, sign-in with GitHub/Google/Microsoft
(`/login/<provider>`, `/auth/<provider>`, `POST /logout`), the token of a change is the session's CSRF token, a
sign-in page (`signin_page`, no script, nothing that changes state but signing out) with the demo runs for visitors
and accounts not approved; who may open a run: `may_open` (owner, administrators, anyone for a demo), used by
`run_access` and `RunFiles`; favourite lines (`/api/runs/<run>/favourites`: GET the user's lines of a run with the
token a map's changes need, a map being a static page; POST marks or unmarks one (into a folder), its values checked
by `FavouriteLine` (`lift_needed`/`lift_no_zone` optional, `OPTIONAL`: null dropped), `/favourites/folder` moves one;
`/api/favourites`: all of them in runs the user may open, with the user's folders, `may_open` asked once per run with
the runs' rows of one query (`Jobs.favourites_stored`) and each favourite's stored values put into the answer as
stored text, never parsed (`jobs.readable_text` tells whether a browser reads it, the list leaves out those it does
not), only for the runs `may_open` admits; the run's GET reads only the lines
and their folders (`Jobs.favourite_lines`); both GETs count against `favourites_rate` (`favourites_user`, before
anything of the list is read; the run's GET names it before `run_access`) and share `FavouriteListSlots` (at most
`FAVOURITES_AT_ONCE` answers built at once in the process, built in a pool thread and given back by that thread when
its build ends; a further request waits without a thread, first come first served, until its deadline (`wait`,
`FAVOURITES_WAIT` unless given; 503
`favourites_busy`, `Retry-After` `FAVOURITES_RETRY`) or until its client goes away (`_disconnect`)); `/api/favourites/folders`: make,
rename/move (POST `/<id>`), delete with what is in it; audit `favourite`, `favourite_folder`), the saved rigs of
the Basic form (`/api/rigs`: GET the user's with `max`, POST makes one (`jobs.rig_name`, `params.check_rig`, and
`rig_within`: the user's bounds of the search, `at_most`/`at_least` as the search refuses, so a saved rig never blocks
every Basic search; the local app without limits keeps SearchParams' bounds); POST `/<id>` renames and/or changes it,
DELETE; another's or a gone rig 404 `rig_missing`, the 11th `rigs_max` (409); audit `rig` with `do` only, no name or
value); the eleven routes that change favourites, folders, rigs, share links and run names (POST and its folder move of
a run's favourites, the folders' three, the rigs' three, the share link's two, the rename) count against one rate,
`edit_rate` (`edit_user`, each route's first dependency, before `run_access` or `own_run`: a refused request reads
nothing of the route; 429 `rate_edit`); `POST /api/jobs/<id>/again` ("run again") in `POST /api/jobs`' order: the
rate `job_rate` (`starting_user`, before `own_job`; one budget with new searches), the quotas (`admitted`), then the
stored request validated; after a job is stored (`queue`) or a quick task (`quick`) the user's status is read once
more (`blocked_now`, the public site, not for an administrator or a link's visitor): a user blocked meanwhile has the
job cancelled (audit `job_cancel`, `reason` blocked, when this request's own cancel took effect; a job the
administrator's route cancelled already is in its `user_status` row only) or the task deleted (audit `refused`), and the request is 403 as
`current_user` answers one; `/api/estimate` counts `estimate_rate` before it validates the request; the admin tab's
`/api/admin/*` (status, users, runs), `/api/osm` and the demo flag behind `require_admin` (`/api/osm`'s GET and a
download's POST read Geofabrik's index from the cache only, `osm_index` with `osmextract.cached_index`; without the
file 503 `osm_index_missing` and one job `OSM_INDEX_JOB` queued unless one waits or runs, which the worker's
`run_phase` runs (`osmextract._index`); the worker refuses a continent's download too); `/api/runs` (the user's runs
and the demo runs, locally all: `id`, `name`, `created`, `summary`, `has_map`, `description`, `shared`, `own`,
`demo`, and since line volume's round 7 `bytes`, run.json's `store.bytes` as an integer, else null: Home's size); the Admin page is
`viewer/src/app/c/AdminC.tsx` (public site only), the OSM extracts `app/c/OsmC.tsx` (locally and for administrators)),
the highline layer of a country (`Countries`: one `countcube.Cube` per version of
`<data>/countries/<id>/cube/cube.json`, its folder and mtime, ids `COUNTRY_ID` only, the arrays memory-mapped; a newer
build's Cube replaces the old one, which is closed (`Cube.close`) and kept in `_retired` until no computation maps it
(`Cube.mapped`), then `_tidy` runs `countcube.remove_stale` in the caller's thread of the pool (also at a folder's
first cube in the process), never raising, logging nothing; `GET /api/countries` (cube.json
without `config`, `origin` and `arrays`), `/api/countries/<id>/cells` (mode, `bbox` = Leaflet's `toBBoxString()`, else the
cube's bounds grown by the layer's reach (`Cube.reach_m`: the partner lines' cells beyond the outline); `level=auto` →
`Cube.auto_level`, an explicit level over `COUNTRY_CELLS_MAX` (20000) cells in view a 400 "too many cells"; the
filters of `countcube.Filters.parse` with `border=all|own` (all by default: the interior, owned and partner lines;
own: interior and owned) and `Countries.replaced` (the partners of cube.json's `neighbours` whose own cube is in the
data folder: readable, no study area, the same `profile`; their own lines replace this cube's partner lines); a row
per cell and side `[i, j, count, lat, lon of SW, SE, NE, NW, side]` (`Cube.cells(sides=True)`: side 0 the country's
own lines, 1-7 the partner index of its partner lines, so a cell the border cuts gives two rows) rounded to
`COUNTRY_DECIMALS`, `total`, `max`, `cut`: `"i,j"` a side-0 row's part inside the outline (`Cube.cut`), `"i,j,out"` a
partner row's part beyond it within the layer's reach (`Cube.cut_outside`), none for a whole cell),
`/api/countries/<id>/histogram` (the query of cells through `Countries._view`: `Cube.histogram(summary=True)` of the
cells reaching the bbox (`view=`, corners rounded to `COUNTRY_DECIMALS`) with `level` and `cell_deg`: each dimension's
bins, both modes' `totals` and the lines' `border` split, interior, owned, partner), `/api/countries/<id>/outline`
(`Cube.outline_simplified`; 404 also without its area.geojson), `/api/countries/<id>/request`
(`countcube.cell_request`), all `layer_user` (`current_user`; on the public site the administrators only when
`AccountSettings.layer` is "admins", the page's user meta `layer` saying whether the menu offers it; a limited user
within `Limits.layer_rate`), the work in `run_in_threadpool`, cells and histograms through
`LayerSlots` (at most `COUNTRY_SLOTS` at once, the others waiting without a thread `COUNTRY_WAIT_MAX` at most: 503;
`COUNTRY_SECONDS_MAX` each: 504; stopped between two chunks of rows when the client goes away, a task awaiting
`http.disconnect`: the page aborts its fetch on every move; the thread by `anyio.to_thread.run_sync(abandon_on_cancel=True)`,
so a request cancelled while it computes returns at once and its thread stops at its next chunk; every user alike;
`layer_answer`: a `countcube.CubeChanged` (the cube built again while the request computed, its old build's array not
mapped yet gone) answers from the new build once, 503 with `Retry-After` when no newer build is there); a
ValueError a 400 with its text, a
country without a readable cube 404; only countcube imported), the requests the page may send, SSE events
(`sse-starlette`: keep-alive, send timeout; `EventHub`: one poller per process, while a stream is open, reads the new
events of all jobs with their owners (`Jobs.owned_events`) and `worker_alive` once per `TICK` and hands each stream
its user's (`seen_by`); a stream reads by itself only from its start or `Last-Event-ID` to where the hub stood when it
subscribed, `Jobs.events(until=)`), `/api/estimate` (`jobs.quick_estimate`'s answer: the notes with their codes, the
source, grid, tiles, area, `download_mb` with `at_least` (a lower bound), `work_gb` with `disk_shown` (over
`search.CONFIRM_DISK_GB` and not a public site's lane, compared there: the form shows the disk by it); never the
command line's cost lines, `Estimate.reasons`, one of which names the work folder: the answer's `reasons` is always
empty, kept for a page loaded before 2026-12-02), `/api/profile` (a line's profile computed again; `/api/patch`:
the 3D view's heights around a line from the quick lane, `patch_body` frames them as uint32 N | N bytes of JSON meta |
the deflated heights after checking their sha256, rate `patch_rate`, its own nginx route group `patch`; with
`part=canopy` the block of trees and buildings of the same grid (up to about 0.2 MB), `search.canopy_of_line`, 400
`patch_no_surface` without a surface model; `/api/reach`: the reach of one anchor (a few KB), `search.reach_of_anchor`, the header
`X-Findaline-Reach`, the patch's checks and `reach_anchor`, its own rate `reach_rate`, framed by `patch_body` as the
patch; share links (`POST /api/runs/<id>/share` makes or renews one, shown once; `DELETE` revokes it): `/s/<token>/<file>`
is a `RunFiles` over `run_of_link`, `/s/_viewer/` the viewer, `/s/runs.js` the flags without `FINDALINE_RUNS` (the
map shows its own run only; `/runs/runs.js`, `runs_js`: `profiles` and `view3d` for everyone, `favourites` for approved
users), `/s/index.html` redirects to `/`; a share link's visitor asks these three with the link's
token in `X-Findaline-Share` (`SHARE_HEADER`, never in
a URL; `run_or_link`, their one access rule: a present header decides whoever is signed in, its token must be the
link of the query's `run` (`run_of_link`), else 404; without it `current_user` first (its sub-dependency
`user_unless_link`, so 401/403 come before the run is read, as before), then `run_access`; a demo run's visitor (not
signed in, pending, blocked; the query's `run` a demo: `may_open(None, run)`, 2026-11-30) without the header is let in
there too, with the run's same `link:<run id>` budget), as a `LinkVisitor`
(no id, not an administrator: `profile_problem` refuses `admin_sources()`, `ADMIN_SOURCES` and
`sources.HELD_SOURCES`, which the public form also offers to administrators only; limited: `within_rate` keys the link's rates
`link_<kind>_rate` on `link:<run id>` (`rate_key_of`), 429 `rate_link_<kind>`; `refused` audits it with no user and
the run as the target; its quick tasks have `user_id` NULL and `jobs.QUICK_ORDER` claims users' first; the
answers are counted by caller, `quick_answers[(result, caller)]`); every rate's 429 carries `Retry-After`
(`retry_after`: past the limiter's window reset; a rate of 0 its window), and so does a 429 `quick_waiting` (another
estimate, profile or 3D view of the user's still waiting): 5 s, `QUICK_WAITING_RETRY`; `/view3d`: the 3D view's page `VIEW3D_HTML`, for everyone on the public
site (the user meta `user.public()` of an approved user, else `{"visitor": true}`: the page's visitor mode, 2026-11-30),
and `/s/<token>/view3d` (`link_run`: 404 for a dead link) the same page with the user meta
`{"link": true}` for a share link's visitors; both addresses (`view3d_page`) get its CSP from
`page_csp` (the ring's origins, `ortho_origins`, only while `settings.ViewSettings.ring` is on), its
Permissions-Policy from `PAGE_PERMISSIONS` (the phone's motion sensors), `no-store`, or of two points measured on the
map: `search.profile_of_line`) and `/api/place` (the place box: `osm.places`; with `"areas": true`, a bool or a 400,
the two area pickers' areas: `osm.areas`, through `jobs.quick_place`; the same rate `place_rate` and quota) answered by
the worker's quick lane;
`/api/usage` (the user's use of the quotas and the quotas: `Jobs.usage`: the Mpx (and km², with that quota),
downloads and Nominatim requests of the last 24 hours, the searches started in 24 hours and those waiting or running,
the GB of their runs, each with its quota (`null` without one: users without limits, administrators and the local
app, whose one user has no quotas); `search`: the limits of one search (area, radius, longest line, box, the
cells of an area's box: `AREA_KM2_MAX`, `RADIUS_MAX`, `MAX_LENGTH_MAX`, `BBOX_KM_MAX` and `BOX_MPX_MAX` as
`box_mpx`), null when unlimited; `area`: the km² of the user's finished searches, `Jobs.area`;
`country`: the account's; read-only, no audit event); `POST /api/me/time-zone` (the browser's IANA zone →
`users.country` through `accounts.country_of_zone`, audit `country` only when it changed, rate `time_zone_rate`;
locally nothing stored); the sign-in page's total of everyone's searched km² (`Jobs.area_of_everyone`, kept
`EVERYONE_SECONDS`); `/api/reports` (a problem report: `checked_report`, the User-Agent added by the server,
`report_rate`; `/api/admin/reports` lists, marks done and deletes them; audit `report`); the sign-in leaves
`WELCOME_COOKIE` for the beta notice; `/api/schema` also gives the form's labels, units, hints, choice labels and
topics (from the message catalogue, `messages.text`; the fields of each topic: `params.TOPICS`) and the goals of the
Basic form and Advanced's cards (`params.PRESETS`: best, long, first, sea, everything and custom, each with all
eleven `PRESET_FIELDS` = `GOAL_FIELDS`, `preset_values`; `web.presets`: unavailable when a value it sends is outside the
user's bounds or not allowed, or a default it leaves is outside them); the privacy and about pages
(`privacy_page`, `about_page`, `PAGE_HTML`; server-rendered, no script; the sign-in page's, the examples', the area
total's, the about page's and the footer's words from the catalogue's `page.*` through `page_text`, the privacy
page's in Python); `/coverage` (public in both modes,
`COVERAGE_HTML`: a shell of `dist/coverage.js`, nothing stored); every page's head (the five templates and
`runs.MAP_HTML`) carries `runs.HOME_SCREEN_HEAD` (line volume's round 7: the manifest, the iPhone's icon, `theme-color`
in the page's ground by the system's theme; the files are in `APP_DIST` under the public `/app`); `font/woff2` and
`.webmanifest` (`application/manifest+json`) registered with `mimetypes` (Python on Windows has no type for the first); the audit log through `record`; the page is `viewer/src/app`

Exports (store wave 3, docs/line-volume/spec-store.md 1.4: made for each download, none kept): `POST
/api/runs/<run>/export` with `{"format": "csv"|"geojson"}` (`run_access`: the owner, administrators, a signed-in
visitor of a demo run; a share link has no session; a run without run.json's `store` 409 `export_failed`; audit
`run_export` with the format, once it is made) after `within_rate("export")` (`export_rate`, 429 `rate_export`) queues the quick kind `export` and waits as
`quick` does (503 without a worker, 504, 429 `quick_waiting`), answering `{"url": "/api/runs/<run>/export/<token>.<ext>"}` from the lane's `{"name"}`; `GET
/api/runs/<run>/export/<name>` (`run_access`; `EXPORT_NAME`: 22 URL-safe characters and the extension, so no path and
no other run's file) takes the file from `work/exports/` by renaming it (`take_export`: the name read first, a file older than
`jobs.EXPORT_KEEP_SECONDS` deleted and 404, a rename refused or a file gone meanwhile 404, the taken file's mtime set
to now (a refused mtime sends it all the same) so no clean-up deletes it while it is sent;
`SENDING`: a second request 404s at once) and sends it as `SentOnce` (a `FileResponse` that sends the whole file
whatever the Range and deletes it afterwards, also when the client breaks off or the sending raises),
`EXPORT_MEDIA`, `content_disposition` (run.json's name, else the run id: `filename*` in UTF-8 and an ASCII
`filename` without what `PLAIN_UNSAFE` refuses after NFKD). Neither route imports `linestore` or pyarrow.

Renaming a run (line volume's round 7, docs/line-volume/spec-store.md section 5): `POST /api/runs/<run>` with
`{"name"}` (`own_run`: the owner alone, an administrator who is not the owner 404 too; the public site only, the local
app 404 "runs are renamed on the public site"; a plain `def`, as `runs.rename_run` may wait); the name by
`runs.run_name` (400 `run_name` for a refused or missing one, 422 for a body that is not an object), `runs.rename_run`
(404 "no such run" without a readable run.json, 409 "the run is in use: try again in a moment" when a file cannot be
replaced now); answers `{"ok": true, "name": <as stored>}`; audit `run_rename` with the run id, never the name; no
rate limit.

## `messages.py`, `locales/`

The message catalogue of the web interface: `locales/<language>.json` (English only now: `en.json`), flat namespaced
keys (`field.<name>.label`/`unit`/`help`, `choice.<field>.<value>`, `topic.<id>`, `preset.<id>` and `goal.<id>.text`
(the goals), `basic.*` and `rig.*` (the Basic form, its rigs), `hint.*`, `error.<code>`, `ui.*` (the app's pages:
`ui.common.*` the words several share, `ui.app.*` the pages' names, `ui.kit.*` the kit's, `ui.panel.*` the side
panels'), `page.*` (the server-rendered pages: `web.page_text`)), i18next's JSON v4 (`{{name}}`, plurals `_zero`/`_one`/`_other`); `messages.text` formats it
on the server as i18next does, `viewer/src/i18n.ts` (i18next core, no React bindings: `t`, `label`, `parts` for a
text with an element or a value as a part of its own) in the page. Since step 3d's G4 the words of the files
`tests/test_texts_in_catalogue.py` names and of web.py's sign-in, examples, area total, about page and footer come
from it; English still in code: line volume's result-view files, today's result page, the kit's demo pages, the
privacy page and the coverage page's shell in web.py, and the Python texts outside the moved pages
(docs/known-bugs.md). The
CLI keeps its own texts (`params.py` descriptions). Coded errors and notes: `messages.UserError` (a ValueError),
`ServiceError` (a RuntimeError), `Note` (a str: a search's warning), `search.SearchError` and `jobs.QuotaExceeded`
carry `code` and `params` (`messages.Coded`): str() is the command line's text (option names), `web_text()` the
catalogue's `error.<code>` (a `field` parameter gives its `label`; `public=True`: `error.<code>_public` where it exists, and `info`/`detail` then give `{code, key, params: {}}`, the page reading `key`); `messages.user_error` unwraps pydantic's
`ValidationError`; HTTP errors answer `{message, code, params}` (`web.error_detail`), job errors keep the code in
`jobs.sqlite` `error_info`, estimate messages as a third element; the page renders them with `i18n.ts`
`errorText`/`detailMessage` (`api.ts` `ApiError`, `jobError`), the map of a run shows `message` (`errors.ts`, no
catalogue in its bundle)

## `accounts.py`

Accounts of the public site: `accounts.sqlite` (`users`: (provider, subject) with name and status
pending/approved/blocked, no e-mail, `country` of the browser's time zone (`set_country`, `country_of_zone`: tzdata's
`zone.tab` and the links of its `tzdata.zi`); `sessions`: sha256 of the token, CSRF token, created/seen;
`MIGRATIONS`), `Accounts` (`sign_in`, `new_session`, `session`, `revoke`, `set_status`, `set_unlimited`,
`first_admin`), `User.limited` (the tier: users without limits and administrators are not), `LOCAL` (the local app's
one user, an administrator), Authlib's OAuth clients (`oauth_clients`, `identity`), `local_path` (`next`)

Its connections, `audit.py`'s and `jobs.py`'s: each use opens one with `_use()` (committed at the end of the block,
rolled back on an error, then closed; `jobs.Jobs._write` for a BEGIN IMMEDIATE transaction), or `_db()` followed at
once by `try: ... finally: db.close()`, or `with contextlib.closing(self._db()) as db:` (a read without a
transaction: `Jobs.quick_take`'s look, `quick_waiting`, `run_quick`'s reader); never `with self._db() as db:`, which commits and leaves the connection open
(`tests/test_public_rates.py` reads the three modules for it)

## `audit.py`

The audit log of the public site: `audit.sqlite` (its own database: the web server and the worker write it, the worker
never opens `accounts.sqlite`), `Audit.log(action, user_id, target, detail)` with the actions of `ACTIONS` (`run_export`: an export asked, its format), no IP
addresses; `purge` after `KEEP_DAYS` (90) in `Scheduler.housekeeping`; no viewer, read with `sqlite3`

## `jobs.py`

The web app's job queue (`run_facts(path)`: what jobs.sqlite knows of each run for `findaline.py runs remove-old --dry-run`, read from a copy outside the data folder (checked, made again up to `FACTS_TRIES` times; None when unreadable), never through `Jobs`, which sets the journal mode and migrates; `Jobs`, `jobs.sqlite` with the jobs and their owners (`user_id`), their area, country and
outline (`area_km2`, `country`, `area_outline`: `note_area` in `run_phase`'s download phase for every user, its lookup
outside the user's Nominatim quota, the outline from `area.outline_geojson`, simplified to about 50 m; `request_area`
filled those of before in migrations 13 and 14; `Jobs.area`, `area_of_everyone`), the requests of the worker's
processes to outside services (table `service_requests`, running totals per host and outcome: `add_service_requests`,
the writer of `servicecounts`, enabled in `run_phase` and `run_quick`) and the starts of their phases
(`downloading_at`, `computing_at`, set by `claim`; `ready_at` by `set(..., "ready")`), their source and resolution
(`set_search`, F19), the seconds of their computing steps (table `job_steps`: `set_steps`, `StepClock` from the
progress bars' states, `STEP_KEYS`; migration 16: `cpu_seconds` per step, table `job_stages` (seconds and CPU seconds
per `STAGE_KEYS`, the stages of steps 2 and 3) and table `job_funnel` (`FUNNEL_STEPS`, from `Plan.funnel`), from
`StepClock.cpu`/`stages`, written by `_write_statistics` after the phase, never failing it), the tiles of the layers
downloaded (table `layer_downloads`: `add_layer_downloads`, the writer of `servicecounts.tiles`, F18), the runs'
owners, visibility, share-link hash and size (table `runs`: `add_run`, `adopt_runs`, `runs_of`, `set_share`,
`shared_run`, `set_visibility`/`demo_runs`: private or demo), the events and the workers' leases; the favourite lines
(table `favourites`: `favourites`, `favourites_stored`, `favourite_lines`, `set_favourite`, `move_favourite`, at most
`FAVOURITES_MAX` per user, deleted with
their run, the local user's (NULL) given to the first administrator by `adopt_runs`), the saved rigs (table `rigs`,
migration 18: `rigs`, `add_rig`, `change_rig`, `delete_rig`; `RIGS_MAX`, `RIG_NAME_MAX`, `rig_name` stores a name
composed (NFC), `rig_key` compares it once per user casefolded; the local user's given by `adopt_runs` while the administrator holds fewer than `RIGS_MAX` and none of
the name), the removed searches (migration 19: `jobs.removed_at`, written by `remove` for a cancelled job, its owner's
`POST /api/jobs/<id>/remove`, audit `job_remove`, and by `delete_run` for the jobs of a deleted run (`delete_run`: the folder renamed to `runs/_removing-<id>` first, under the runs lock, then `forget_run`, the rows, then the folder deleted; a folder left is returned); `all(user_id)`
leaves them out and those whose run.json is gone, told at every listing as `run_gone`; everyone's list keeps both, and
`/api/jobs` gives each job `own` by `own_job`'s rule; the rows stay, so quotas, usage, area and metrics count them),
the users' problem reports (table
`reports`: `add_report`, `reports`, `set_report_status`, `delete_report`; `REPORT_CATEGORIES`, `REPORT_TEXT_MAX`) and
the folders of favourites (table `favourite_folders`, nested: `folders`, `add_folder`, `change_folder`,
`delete_folder` with what is in it; `FOLDERS_MAX`, `FOLDER_DEPTH_MAX`, `FOLDER_NAME_MAX`; `folders.ts` repeats the
moves allowed); `add(..., check=)` runs a quota check in the job's insert transaction (`admission`: the user's quotas
and the server's safeguards, `QuotaExceeded` with its HTTP status; `same_search`: a search equal to one of the same
user, NULL the local app's, that waits, downloads or computes is refused for everyone, 409 `same_search`, equal by
`compared`: every field of the validated `SearchParams` with the geometry, the name left out, an OSM job or a stored
request that cannot be validated today never; a stored row of the same area as written is validated by `_SameArea`,
without the area's own check, which the new request passed; web's `queue` runs both), `use` counts Mpx, km² and uncached Nominatim
requests in the table `usage` (`charge_area`, `nominatim_quota` in the worker), `delete_run`; its schema steps in
`MIGRATIONS`) and the worker (`Scheduler`: in the `web` process or `findaline.py worker`; one process per job and
phase, `run_phase`: download, then compute (`save_run` → `add_run` → `_write_statistics` → "done" → the lines released
→ `_orthophoto_after`: the orthophoto for offline use with `ortho_confirm`, its messages and progress as events of the
job, its errors never touching the job or its run, then its seconds as the row `orthophoto` of `job_steps`, the other
rows as written at "done"); `Limits.download_slots`/`compute_slots` of each at once (`Scheduler.running`: a list per
phase; `_occupied`: a compute process whose job is done already, downloading the orthophoto, holds no slot
(`Jobs.statuses`, one query a tick), keeps its time limit (the kill ends the download only: the job's status is
guarded by `when`) and is killed by `stop` like the others; it holds its imports only, so `slot_memory` reserves
nothing for it), several compute slots each with `Scheduler.memory` = `search.slot_memory` (an equal share of the
memory free at the worker's start, less a grid of 6000 × 6000 pixels for the profiles measured on a map and 0.8 GB
per download slot) passed to `run_phase` and
`run_quick` (an estimate's tiles as its job's); `Jobs.claim` takes the oldest waiting job of the user with the fewest
running jobs (NULL users as one, `_HEAD`), one `UPDATE` in a write transaction; the shared memory budget (several
compute slots and `Limits.memory_fixed_gb`/`memory_pixel_bytes`: `Limits.reservation`, `Scheduler.budget`, a `Budget`
of `search.compute_room`, the room `slot_memory` divides, from the same one reading at the start): `claim(budget=)`
takes that head only when its reservation (`_RESERVES`: fixed + per pixel × `jobs.box_mpx`, migration 20, set by
`set_search` in the download phase; NULL the whole room) fits beside those of the jobs this worker computes
(`_RESERVED`, their sum, which `reserved_bytes` also gives the metrics), or when it computes none (`_FITS`, in the
same statement; nothing behind the head starts first; the head is the order above, taken anew at every claim, so a
held job is passed only by one ranking ahead of it then: a user with fewer jobs downloading or computing, or a
job added earlier), and clears `held_at`; else `_check` calls `hold`, which reads its condition first (`_HELD_HEAD`: the head,
ready, unmarked, not fitting) and only then marks that head `held_at` with a status event carrying `HELD`
(`error.memory_wait`), listed by `all` as `held` while the job is ready; the card's line of a waiting job:
`viewer/src/app/useJobs.ts` `waitingLine`; without a budget the statement is the one of before, word for word; `_publish_budget` writes
`work/compute-budget.json` (`BUDGET_FILE`) for the metrics; cancelling through `cancel_requested`,
`kill_tree`; the quick lane: one long-lived process, `run_quick`, serving estimates and profiles and the 3D view's
patches (`quick_patch`; `Redact.RAW` keeps its base64url `heights` out of the key masking) from the table `quick`
(idle it only reads, `quick_waiting`, and claims with a write transaction when a task waits; `quick_take` reads before
it deletes), and exports (`quick_export`: `linestore.export` of a run with a store into `work/exports/` as
`<run id>-<token>.<ext>`, `EXPORTS`, `EXPORT_TOKEN_BYTES`, `EXPORT_EXTENSIONS`, answering the name; refused 503
`export_disk_full` when the free space less the file's estimated size (`export_bytes`: the store's lines times
`EXPORT_LINE_BYTES`, measured) would fall below the server's `free_disk_gb_min` (`LANE_LIMITS`, set by `run_quick` for
every task), `export_failed` without a store; what the folder holds since `export_sweep_age()` (the hour less two
`EXPORT_SWEEP`s, so none outlives the privacy page's hour) goes before each export, at the worker's start, every
`EXPORT_SWEEP` seconds in its loop and first in `housekeeping`: `remove_old_exports`; `_remove_old` survives a listing
that fails); `Scheduler.housekeeping`: old events, `.part` files, work folders, the cache's size per top-level folder
(`write_cache_sizes` → `work/cache-sizes.json`), the coverage of the finished searches (`coverage` →
`work/coverage.json`: the union's km² on the ellipsoid, searches per 0.25° cell) and what the round removed
(`work/housekeeping.json`), all for `metrics.py`; `Scheduler.memory` is measured at the worker's start (`_begin`),
never by the public web process's scheduler, which does not run; `_begin` also starts the numba warm-up
(`warmup.warm_up`) in a daemonic process of its own when `Scheduler(warm_up=True)` (`findaline.py worker` and `web`:
`warm_up_wanted`, off with `FINDALINE_WARM_UP=0`; the tests leave it off), jobs claimed meanwhile, killed by `stop`,
its folder `work/warmup/` removed after a day by the housekeeping; `--public`: `Redact` of events, errors and answers,
"internal error, ref <id>" for unexpected exceptions)

## `servicecounts.py`

Counts of the requests to outside services (docs/monitoring.md F11) in the memory of a process by host and outcome
(`OUTCOMES`), with bytes and seconds, and of the tiles of the elevation layers (F18: `tiles` by layer and role,
`ROLES`, `role_of` a download label; counted in `sources.layer.download_layers`, pixels and km² from the cached file's
header by `_extent`); `request` (a context manager: `got(response)`, `add` for streamed bytes, `outcome` to override),
`get`, `call`, `record`; `flush` adds them to `jobs.sqlite` `service_requests` (a failed write keeps them); only after
`enable(writer)` (the worker's `run_phase` and `run_quick`, flushed at the end of each phase and task and every
`FLUSH_SECONDS` by a thread): the command line counts only into the file `FINDALINE_SERVICE_COUNTS` names (`counted_into`; `tests/regression.py` sets it for each entry, for its run log). Hooked into `sources.net._get` (every
attempt), the listings of `sources/indexes/listings.py`, `WcsReader`'s DescribeCoverage, `Windows` (one per file read
for a block; GDAL's own requests unseen), `osm._ask`, the Overpass queries, `osmextract` (index, extract, pyosmium's
replication through `_replication_server`), `coast`'s world file and `orthophoto._get`; `tests/test_servicecounts.py`

## `metrics.py`

The application's metrics for the monitoring (docs/monitoring.md F1-F19): `Metrics`, a `prometheus_client` collector
with its own registry (`registry`), reading `jobs.sqlite` (also `service_requests`), `accounts.sqlite` and
`audit.sqlite` through read-only connections at each scrape (aggregates only, totals counted from the rows),
`work/cache-sizes.json`, `work/housekeeping.json` and `work/coverage.json` (written by `Scheduler.housekeeping`; their
metrics absent before its first round), `work/compute-budget.json` (the worker's shared memory budget:
`findaline_jobs_held` always, from `_budget` inside `_jobs`; `findaline_compute_room_bytes` and `_reserved_bytes` with
the file, from `_compute_budget`, a part of its own, the bytes by `jobs.reserved_bytes`: a file it cannot read leaves
out those two only), the free disk and the web app's own counts: the quick lane
(`app.state.quick_answers` by result and caller, `web.QUICK_RESULTS`, `QUICK_CALLERS`: `user`, or `link` for a share
link's visitor), the requests per route template, method and status class
(`web.RouteCounts` in the `guard` middleware, `web.route_template`; `unmatched` without a route, methods outside
`HTTP_METHODS` as `other`, the event stream left out of the time) and the open event streams (`EventHub.listeners`);
F19: Mpx and seconds by resolution, seconds and CPU seconds per step (`findaline_compute_step_[cpu_]seconds`), per
stage of the line search (`findaline_compute_stage_[cpu_]seconds`), its funnel (`findaline_line_funnel`) and the searches
refused for too many lines by step (`findaline_line_refusals`, the rows of `jobs.REFUSED_STEPS`), every
label value present; `serve`: `start_http_server` in a thread of `web` (`--metrics-port`, 8766 by default with
`--public`, `0.0.0.0` in the container; compose.yaml publishes `127.0.0.1:8766`, never behind nginx; locally only when
given, on 127.0.0.1); no label with a user id, IP address, title, place name or path (`tests/test_metrics.py`)

## `settings.py`

`Limits` (pydantic-settings, `FINDALINE_LIMIT_*`; nothing set means no limit, as locally): time limits of the worker's
phases and of the quick lane, the worker's slots (`compute_slots`, `download_slots`: 1 and 1 unless set, also on the
public site; compose.yaml sets them from `WORKER_COMPUTE_SLOTS`/`WORKER_DOWNLOAD_SLOTS` of `.env`; their shared memory
budget `memory_fixed_gb`, `memory_pixel_bytes`, `reservation()`), limits on request
values (`check_request`: the fields not allowed, on the raw names; `check_params`: the bounds of `BOUNDS`, radius and
resolution too, on the validated `SearchParams`; `bounds`, `not_allowed`; `Limits.load(public=True)` starts from
`PUBLIC`, time limits too, `None` instead of a `Limits` means unlimited), the cost of a search (`bbox_km_max`,
`area_km2_max` also for circles, ...), a user's quotas (`jobs_active_max`, `jobs_day_max`, `mpx_day_max`: km² /
resolution² (`jobs.plan_mpx`, the page shows it as km² at the search's resolution), `km2_day_max` (off on the public
site), `download_mb_day_max`, `runs_gb_max`, `nominatim_day_max`) and rates (`estimate_rate`, `profile_rate`,
`place_rate`, `report_rate`, `time_zone_rate`, `patch_rate`, `reach_rate`, `export_rate`, `job_rate`, `layer_rate`,
`favourites_rate`, `edit_rate`: the `limits` library's notation), the
server's safeguards for everyone (`queue_max`, `free_disk_gb_min`, also checked by the worker before each phase),
`lines_early_stop` (F7, true unless set: the line search stops as soon as its lines are over `lines_max` or the
memory; false: refused at the end with their exact number); `PublicSettings` of `--public` (`FINDALINE_PUBLIC_URL`,
`_TRUSTED_PROXY`, `_CONTACT`, Docker secrets); `AccountSettings` of `web --public` (session secret, OAuth clients,
administrators, sign-up, who may open the highline layer (`FINDALINE_LAYER`), `FINDALINE_ACCOUNTS_DIR`: the folder of `accounts.sqlite`, by default the data folder);
`ServiceKeys` (keys of data services; `ViewSettings` of the 3D view (`FINDALINE_3D_RING`, off, and
`FINDALINE_3D_RING_URL`: the ring of terrain from Mapterhorn's tiles; the environment only, read once by
`web.create_app`): `opentopography_api_key` (the default of `--opentopo-key`), `datafordeler_api_key`,
`lantmateriet_user`/`_password`, `nls_api_key`; each from the environment variable in upper case or the worker's
Docker secret of that name), `service_key(name)` (read when needed, never at import), `missing_keys`, `key_setting`,
`redact` (masks their values: used by `cache.clean_error`/`clean_url` and `jobs.Redact`). Named `settings.py`, not
`limits.py`: that would shadow the `limits` library
