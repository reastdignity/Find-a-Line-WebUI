# Running a public site

For whoever runs a public Find-a-Line site for others. This page holds its settings, accounts, limits, what it stores and its metrics.

## How it runs

The public site runs in Docker. `Dockerfile` builds one image: Python and the locked dependencies, no build tools; it runs as uid 10001. `compose.yaml` runs it twice:

| Service | Command | Good to know |
| --- | --- | --- |
| `web` | `findaline.py web --public` | Serves the site behind a reverse proxy. `--host` other than 127.0.0.1 only with `--public`. The accounts and sessions are in a volume of this service alone, `/accounts`. |
| `worker` | `findaline.py worker --public` | The worker, which `web --public` never runs itself |

Both share the data volume (`/data`) and have read-only root file systems: the work goes to the volumes and `/tmp`.

nginx on the host serves it over HTTPS: [docs/deployment.md](deployment.md) has the whole setup, and `deploy/vps.sh` runs its steps (`setup`, `update`, `check`).

The web service publishes its ports on the host's loopback only: the site's (`127.0.0.1:8765`), where nginx finds it, and its metrics' (`127.0.0.1:8766`), which Telegraf of the monitoring reads, never through nginx. On your own computer the page of a test is at `http://127.0.0.1:8765/`, with `FINDALINE_PUBLIC_URL=http://127.0.0.1:8765`.

`docker compose up -d --build` needs `findaline.env` and `secrets/`; `.env` is optional.

## Settings

### findaline.env and secrets/

`findaline.env` (from `findaline.env.example`) is read by both services. Secrets go into `secrets/` instead: one file per secret, listed in `secrets/README.md` (empty ones in `deploy/secrets.example/`). They reach the services as Docker secrets, never the image. The settings of the site and of the sign-in may come from the environment or from a Docker secret.

| Variable | Set in | Default | What it sets |
| --- | --- | --- | --- |
| `FINDALINE_PUBLIC_URL` | `findaline.env` | Required | The site's address, `https://...` (`http://` only on localhost, for tests). The worker's requests name it in their User-Agent. |
| `FINDALINE_TRUSTED_PROXY` | `findaline.env` | Required | The address nginx's connections arrive from: the gateway of the network `web`, `172.30.0.1`. IP addresses or networks, comma-separated. |
| `FINDALINE_CONTACT` | `findaline.env` | Required | The operator's e-mail or URL, added to the User-Agent of every request ([below](#requests-to-other-services)) |
| `FINDALINE_CONCURRENCY` | `findaline.env` | 400 | Connections and requests the web service handles at once, an open page holding one for its event stream; more are answered with 503 |
| `FINDALINE_SESSION_SECRET` | `secrets/findaline_session_secret` | Required by `web` | At least 32 random characters |
| `FINDALINE_GITHUB_CLIENT_ID` and `FINDALINE_GITHUB_CLIENT_SECRET` | `findaline.env`; the secret in `secrets/findaline_github_client_secret` | None | The GitHub OAuth app. Callback address: `<FINDALINE_PUBLIC_URL>/auth/github`. |
| `FINDALINE_GOOGLE_CLIENT_ID` and `FINDALINE_GOOGLE_CLIENT_SECRET` | `findaline.env`; the secret in `secrets/findaline_google_client_secret` | None | The Google OAuth client. Callback address: `/auth/google`. |
| `FINDALINE_MICROSOFT_CLIENT_ID` and `FINDALINE_MICROSOFT_CLIENT_SECRET` | `findaline.env`; the secret in `secrets/findaline_microsoft_client_secret` | None | The Microsoft Entra app. Callback address: `/auth/microsoft`. |
| `FINDALINE_ADMINS` | `findaline.env` | None | The administrators: `github:<numeric user id>`, `google:<sub>`, `microsoft:<sub>`, comma-separated |
| `FINDALINE_ACCOUNTS_DIR` | compose.yaml (`/accounts`, for `web`) | The data folder | The folder of `accounts.sqlite`: off the worker's volume |
| `FINDALINE_SIGNUP` | `findaline.env` | `approval` | New accounts: `approval` (they wait for an administrator), `open` (approved at once) or `closed` (only the administrators can sign in) |
| `FINDALINE_LAYER` | `findaline.env` | `users` | Who may open the [*Highline layer*](highline-layer.md): `users` (every approved user) or `admins` (the administrators only); read when `web --public` starts |
| `FINDALINE_LIMIT_<NAME>` | `findaline.env` | The public site's values | The limits: [Limits of the web app](#limits-of-the-web-app) |
| `FINDALINE_MIRROR_URL` | `findaline.env` | `https://mirror.findaline.lukawski.org` | The project's data server, where the worker downloads the project's own tiles; `off`: none |
| `FINDALINE_OVERPASS_URL` | `findaline.env` | `https://overpass-api.de/api/interpreter` | The one Overpass server asked, in place of the default |
| `FINDALINE_OVERPASS_DAY_MAX` | `findaline.env` | 75 | Overpass queries per UTC day per data folder, all processes together |
| `FINDALINE_WARM_UP` | `findaline.env` | On | `0`: the worker does not compile its kernels at its start; the first search does |
| `FINDALINE_3D_RING`, `FINDALINE_3D_RING_URL` | `findaline.env` | `off` (`FINDALINE_3D_RING`) | The 3D view's terrain ring: [below](#the-3d-views-terrain-ring) |

`web --public` needs the session secret and the OAuth client of at least one provider: both its client id and secret. A provider without them is not offered.

The data services' keys and the satellite layer's key are files of `secrets/` too:

| File | Service | What it holds |
| --- | --- | --- |
| `esri_api_key` | `web` | ArcGIS Location Platform, the maps' satellite layer; empty: no such layer |
| `opentopography_api_key` | `worker` | For `--source nasadem`, administrators only |
| `datafordeler_api_key` | `worker` | Denmark |
| `lantmateriet_user`, `lantmateriet_password` | `worker` | Sweden, not used yet |
| `nls_api_key` | `worker` | Finland's orthophoto, not used yet |

A source whose key is missing is not offered by `--source auto` (it says why) and refused by `--source <id>`.

### .env

`.env` (from `.env.example`) is optional. It sets:

| Variable | Default | What it sets |
| --- | --- | --- |
| `WEB_CPUS` / `WEB_MEMORY` | 1 / `1g` | The web service's cores and memory |
| `WORKER_CPUS` / `WORKER_MEMORY` | 3 / `8g` | The worker's cores and memory: the number of cores minus one, and what the host can spare |
| `WORKER_COMPUTE_SLOTS` / `WORKER_DOWNLOAD_SLOTS` | 1 / 1 | Searches computed / downloaded at once: 2 / 2 on 8 cores with `WORKER_MEMORY=20g` (about 9.0 GB a compute slot; the largest public search needs about 6.6 GB). They set `COMPUTE_SLOTS` / `DOWNLOAD_SLOTS` of the limits; with several compute slots the computing searches also share one memory budget (`MEMORY_FIXED_GB` / `MEMORY_PIXEL_BYTES` below). |
| `FINDALINE_MIRROR_DIR` | None | A local copy of the project's own tiles, mounted read-only into the worker as its `FINDALINE_MIRROR` (`/mirror`); without it the worker downloads them from the project's data server, `FINDALINE_MIRROR_URL` in `findaline.env` |
| `CONTAINER_DNS_1` / `CONTAINER_DNS_2` | `9.9.9.9` / `1.1.1.1` | The DNS resolvers of both services: public ones, because the firewall keeps the containers away from private addresses |
| `WEB_PORT` | 8765 | The host's port of the web service |
| `METRICS_PORT` | 8766 | The host's port of its metrics |

### Requests to other services

Every request names Find-a-Line, its version and who runs it in its User-Agent: `Find-a-Line/<version> (highline finder; self-hosted)` from the command line and the local app, the site's address (`FINDALINE_PUBLIC_URL`) from a public site's worker. A public site sets `FINDALINE_CONTACT` (an e-mail or URL) to add its operator's contact, as the Nominatim and Overpass usage policies ask.

## Accounts

### Sign-in and sign-up

Visitors sign in with GitHub, Google or Microsoft, whichever providers the site has set up. With `FINDALINE_SIGNUP=approval` new accounts wait for an administrator's approval. With `open` the sign-in page's note leaves out the wait, and accounts still waiting are approved when `web --public` starts.

Each user sees only their own searches and runs; an administrator sees every search. When `web --public` starts, the runs without an owner go to the first administrator of `FINDALINE_ADMINS`, as private runs: those of the command line and of the local app in the same data folder, with the local app's favourite lines.

### Kinds of account

| Kind | Good to know |
| --- | --- |
| User | Has all the limits of the table [Limits of the web app](#limits-of-the-web-app) |
| *Without limits* | An administrator makes a user so. The limits on options, the search limits, the quotas and the rates do not apply to them, and they may set the options of `NOT_ALLOWED`. They still see only their own searches and runs, and have no administrator's rights. |
| Administrator | Named in `FINDALINE_ADMINS`; without limits too |

Every user opens the [*Highline layer*](highline-layer.md) from the account menu (within `LAYER_RATE`), unless `FINDALINE_LAYER=admins` keeps it for the administrators.

The time limits, `QUEUE_MAX` and `FREE_DISK_GB_MIN` apply to everyone. The sources `nasadem` (it uses the server's OpenTopography key) and `usa_opr` (USGS's lidar surveys' own DEMs alone) are offered to administrators only.

Japan's sources (every source of Japan in [*Data sources*](data.md#data-sources)) are held off the public site for now: there `--source auto` takes the global 30 m data in Japan, the form offers them to administrators only, only administrators compute profiles and 3D views of their runs, and the coverage map leaves Japan out; the local app and the command line use them as before.

### The Admin page

Administrators find *Admin* in the account menu.

| Part | What it holds |
| --- | --- |
| *Server* | The worker, the free disk and the queue |
| *Users* | Approve, block and unblock, *Without limits*, *End sessions*. Blocking ends the user's sessions, cancels their waiting and running searches and drops their estimates, profiles and other requests waiting for the search service; one the user sends at the moment of the block is refused, and what it stored is cancelled or, unless the search service works on it already, dropped |
| *All searches* | Every search with its owner (cancel) |
| *Runs* | Every run with its owner and a switch *Demo (open to everyone)* |
| *Problem reports* | The users' problem reports: done or open, delete |
| *OpenStreetMap extracts* | A link to them; also in the account menu, for administrators and the local app |

### Example runs

A run whose switch *Demo (open to everyone)* is on is an example for the site's users: its map is open to everyone, also without an account. Its visitors without an account (or whose account waits or is blocked) compute on it as a share link's visitors do: every line's profile, *Measure* and the 3D view, within the `LINK_*_RATE` limits of the run; a signed-in user keeps their own. What a visitor and a user see of it is in [Using the app](using-the-app.md#on-the-public-site).

## Limits of the web app

Each limit is an environment variable `FINDALINE_LIMIT_<NAME>`; nothing is limited by default (the local app). The public site (`--public`) starts from the values below instead, and each can be changed the same way (`none`: no limit). The form shows them as the smallest and largest values of its fields, and leaves out what is not allowed. *How a search works* lists a user's limits.

| Variable (`FINDALINE_LIMIT_...`) | Public site | Limits |
| --- | --- | --- |
| `DOWNLOAD_SECONDS` / `COMPUTE_SECONDS` | 3600 / 7200 | Time of the download / computing phase of a search (it fails with "time limit") |
| `OSM_SECONDS` | 7200 | Time of a download or update of an OpenStreetMap extract |
| `QUICK_SECONDS` | 120 | Time of an estimate or a profile (the page waits at most this long for each one ahead of it and its own, plus 30 s, at most 10 min) |
| `KEEP_EVENTS_DAYS` | 90 (also locally) | Days the messages and progress of a finished search are kept |
| `COMPUTE_SLOTS` / `DOWNLOAD_SLOTS` | 1 / 1 (also locally) | Searches the worker computes / downloads the data of at once; with several compute slots each search gets an equal share of the memory free at the worker's start, less a grid of 6000 × 6000 pixels for the profiles measured on a map and 0.8 GB per download slot (its tiles and `LINES_MAX`'s memory check use that share), and the worker warns at its start when the largest search the limits allow does not fit into one; compose.yaml sets them from `WORKER_COMPUTE_SLOTS` / `WORKER_DOWNLOAD_SLOTS` of `.env`. The waiting search of the user with the fewest running searches goes first (the oldest one of those); with several compute slots it starts computing only when its memory fits too (`MEMORY_FIXED_GB`) |
| `MEMORY_FIXED_GB` / `MEMORY_PIXEL_BYTES` | 3.0 / 45 | With several compute slots the searches computing also share one memory budget: what the slots' shares divide (the memory free at the worker's start, less the same reserve), taken once. A computing search reserves this many GB plus this many bytes per pixel of its whole grid (a circle's grid, an area's bounding box with its margin, known once its data is downloaded), and starts only when that fits beside what the searches computing reserve; a search alone always starts. Until then it waits with its data ready and the note "Waiting for other searches to finish. It starts by itself." on its card, and no search behind it in the queue starts first. The queue's order is the one of every start (the user with the fewest searches downloading or computing first, then the one added earliest), taken anew at each start: a held search is passed only by a search that ranks ahead of it then, one of a user with fewer searches downloading or computing (so only while its own user has another one downloading or computing) or one added earlier, and that search starts if it fits. A search queued before these settings existed (its size not stored) reserves the whole budget. Each search still gets its slot's share for its tiles. The public values were sized from the worker's memory measured on the public site's server and in the worker's container shape; `none` for either, or one compute slot, claims as before (also locally, where both are unset) |
| `BUFFER_MAX` | 500 | Largest `--buffer`, m |
| `MAX_LENGTH_MAX` | 3000 | Largest `--max-length`, m. In an area searched in tiles each tile's overlap grows with the longest line, so lines to 3000 m make many more tiles than lines to 2000 m, and such a search computes for much longer; with such lines a wide area, or a large `--prominence-span` or `--drop-radius`, at a fine `--resolution` can be refused by the plan (`TILES_MAX`, `BOX_MPX_MAX`, `GRID_MPX_MAX`) (docs/performance.md, "The public site's `max_length_max`") |
| `PROMINENCE_SPAN_MAX` / `DROP_RADIUS_MAX` | 1000 / 1000 | Largest `--prominence-span` / `--drop-radius`, m |
| `SLOPE_THRESHOLD_MIN` | 30 | Smallest `--slope-threshold`, degrees |
| `GROUP_DISTANCE_MIN_RES` | 2 | Smallest `--group-distance`, in multiples of the resolution |
| `ORTHO_DETAIL_MAX` | 50 | Largest `--ortho-detail` |
| `RADIUS_MAX` | 3500 | Largest `--radius`, m |
| `RESOLUTION_MAX` | 30 | Largest `--resolution` (also the data's own when none is given), m |
| `END_ZONE_MAX` / `ANCHOR_LIFT_MAX` | 5 / 2 | Largest `--end-zone` / `--anchor-lift`, m |
| `REGION_KM2_MAX` | 2500 | Largest bounding box of a `--within` box or of a named OpenStreetMap area, km² (checked before OpenStreetMap is asked for the coastline or cliffs in it) |
| `AREA_KM2_MAX` | 200 | Largest search area (a circle's too: π × radius²; `RADIUS_MAX` keeps a circle at 38.5), km² |
| `BBOX_KM_MAX` | 75 | Longest side of the bounding box of a search (its area, then its grid with the margin), km; checked before any service is asked for data in it |
| `GRID_MPX_MAX` | 64 | Most pixels of the grid of a circle, or of a tile of an area with its overlap, in millions (about 50 bytes of memory each; the tiles are made smaller to fit) |
| `TILES_MAX` | 300 | Most tiles over the bounding box of an area |
| `BOX_MPX_MAX` | 550 | Most pixels of the whole grid of an area's search, in millions: the area's bounding box at the search's resolution with its margin, its empty parts too (a thin coast in a wide box counts the box), checked before the tiles; the first step of a search holds and writes that grid whatever its tiles. 550 is a square grid of about 23.5 km a side at 1 m (46.9 km at 2 m), or a band of about 7.3 km over the 75 km of `BBOX_KM_MAX` at 1 m; the coast of the island of Malta at 1 m is a box of 532 |
| `ANCHORS_MAX` | 6000000 | Most anchors of a grid or a tile |
| `LINES_MAX` | 3000000 | Most lines of a search (all its tiles), before their coordinates and profiles; the refusal names what finds fewer, of what applies to the search, the strongest first: `--same-line-square 5` while it is off (it kept 1.5 to 4.2 % of the lines where measured), then (as measured on 15 refused searches) `--end-zone 0` with `--anchor-lift 0`, `--end-zone 0`, `--model formula`, `--max-anchor-diff-m 5` (or half of both height differences), `--anchor-lift 0`, `--slope-threshold` 10° higher, at most four of them, then a smaller area or a lower `--max-length`; a search is also refused when its lines and grids would not fit into the memory free when it started (or its compute slot's share) (about 1 000 bytes per line, plus about 100 bytes per point of the profile a circle keeps for each line, and 50 bytes per pixel; also up to about 0.37 GiB for sorting the spots into sectors, all of it from 10 000 lines on), and the worker warns at its start when these limits do not fit into its container's memory. With `--same-line-square` both count the lines kept, not the lines found (those are never held) |
| `LINES_EARLY_STOP` | true (also locally) | A search over `LINES_MAX`, or over the memory without the profiles (the memory also for users without limits), is stopped as soon as the lines checked so far exceed it ("more than N lines"), instead of after all the pairs it found are checked; `false`: refused only then, with the exact number of its lines |
| `DOWNLOAD_MB_MAX` | 3000 | Largest download of a search (its estimate), MB |
| `ORTHO_MINUTES` | 10 | Orthophoto that would take longer to download is not cached (the map loads it online) |
| `NOT_ALLOWED` | `["update", "threads", "tile_size", "source", "water", "shore_buffer", "fill_gaps", "coastline", "ortho", "ortho_detail"]` | Options (or values of them) the page may not set, a JSON list |
| `JOBS_ACTIVE_MAX` | 2 | Searches of a user waiting or running at once |
| `JOBS_DAY_MAX` | none | Searches a user may start in 24 hours (*run again* counts too); `JOB_RATE` still applies |
| `MPX_DAY_MAX` | 2500 | Millions of pixels of the search areas of a user in 24 hours: km² / resolution², so 2500 km² at 1 m or 62500 km² at 5 m (counted by the worker once it knows the area and the resolution, circles too); what a search's computing costs follows its pixels |
| `KM2_DAY_MAX` | none | km² of the search areas of a user in 24 hours, whatever their resolution (counted the same way) |
| `RUNS_GB_MAX` | 5 | GB of a user's saved runs; no new search above it (*Delete…* in a search's ⋯ menu frees it) |
| `DOWNLOAD_MB_DAY_MAX` | 50000 | MB a user's searches may download in 24 hours: the estimate of each (the tiles not cached yet), counted when its download starts |
| `NOMINATIM_DAY_MAX` | 200 | Requests to Nominatim not answered from its cache (`osm:` areas, run names, countries, place lookups) of a user's searches, estimates, profiles and lookups in 24 hours |
| `ESTIMATE_RATE` / `PROFILE_RATE` | `20/minute;300/hour` / `30/minute;500/hour` | Estimates / profiles a user may ask for (the notation of the `limits` library), estimates refused for their values too; one estimate or profile of a user waits at a time |
| `PATCH_RATE` | `10/minute;120/hour` | Terrain of the 3D view of a line a user may ask for; it waits in the same queue as estimates and profiles, one of a user at a time |
| `REACH_RATE` | `12/minute;200/hour` | Reaches of an anchor in the 3D view (where the other anchor of a line may stand: *Only valid lines*, *Lines from a point*) a user may ask for; they wait in the same queue, one of a user at a time |
| `LINK_PROFILE_RATE` / `LINK_PATCH_RATE` / `LINK_REACH_RATE` | `30/minute;500/hour` / `10/minute;120/hour` / `12/minute;200/hour` | Profiles (*Measure* too) / terrain of the 3D view (its trees too) / reaches the visitors of one share link may ask for, all of them together and whoever is signed in (the link's limit, not theirs; a new link of the run keeps it), and of the run while it is an example (its visitors without an approved account: one budget per run); they wait in the same queue behind the signed-in users' tasks, without the rule of one at a time |
| `EXPORT_RATE` | `4/minute;30/hour` | Downloads of a run's lines as CSV or GeoJSON a user may ask for (each file is made for its download in the same queue, one of a user at a time, and kept until it is fetched, for one hour at most) |
| `PLACE_RATE` | `10/minute;100/hour` | Place lookups (the place box and the two area pickers of a new search) a user may ask for; their uncached Nominatim requests count toward `NOMINATIM_DAY_MAX` |
| `REPORT_RATE` | `3/minute;20/day` | Problem reports a user may send, refused ones too |
| `TIME_ZONE_RATE` | `5/minute;20/day` | Time zones a user's app may send (the country of the account), refused ones too |
| `JOB_RATE` | `10/minute;60/hour` | Requests to start a search a user may send, *run again* too (one budget), refused ones too; both are refused by a spent quota before their request is checked |
| `LAYER_RATE` | `240/minute;3000/hour` | Requests of the [*Highline layer*](highline-layer.md) a user may send (its cells, charts and outlines, and the search of a cell); the page sends one or two after each move or click once the map stands still (measured: 38 to 57 a minute while browsing, at most 182 when panning or clicking the charts briskly) |
| `FAVOURITES_RATE` | `60/minute;600/hour` | Requests for a user's favourite lines a user may send: the list of all of them (the *Favourites* page, Home's side panel) and a run's (each map or 3D view opened, *Compare*) together, refused ones too |
| `EDIT_RATE` | `120/minute;1200/hour` | Changes a user may send, all kinds together, refused ones too: a favourite line marked, unmarked or moved to a folder, a folder of favourites made, renamed, moved or deleted, a rig saved, changed or deleted, a share link made, renewed or revoked, a run renamed |
| `QUEUE_MAX` | 50 | Searches waiting or running on the site at once (everyone) |
| `FREE_DISK_GB_MIN` | 30 | No new searches while the data folder's disk has less free space, GB (everyone); a search fails when it is short before its download or its computing. 30 holds the largest work folder a box of `BOX_MPX_MAX` can need by the search's own estimate (at most 29.4 GB, under 30 for every source; it would hold boxes up to about 561 Mpx, so little is left to spare); the check looks at the free space, not at the folder a search will write. The same margin gates the exports of a run's lines (CSV or GeoJSON, `jobs.quick_export`): one is refused when the free space less the file would be under it |

Other rules of the public site:

| Rule | Good to know |
| --- | --- |
| A profile computed on a map | Must lie in the run's area (with a margin of its `--max-length`) and be at most `--max-length` long. On runs from `nasadem` (example runs) and `usa_opr` only administrators compute profiles. |
| The access mark | With a compute slot's 4.95 GB, the mark is left out where the box around the area is larger than about 34 by 34 km at 1 m data, about 69 km at 2 m (computed) |
| A search started twice | A search equal to one of your own that still waits or runs is refused (409): every setting compared as the search reads it, the drawn or uploaded area as it was sent, the run's name left out. For everyone, the administrators and the local app too, whatever the limits; *run again* likewise. Once the first has ended, the same search can start again. Not a setting. |
| The favourites lists | The favourites lists are built a few at a time; a request that waits too long for its turn is refused (503) with a note to try again in a few seconds (`web.FAVOURITES_AT_ONCE`, `FAVOURITES_WAIT`; not settings). A favourite whose stored values are not readable JSON is left out of the list of all of them; its run's map still shows it. |

## What the site stores

| What | What is kept, and for how long |
| --- | --- |
| An account | The site keeps the provider's user id and display name of an account, no e-mail address, and the country of the browser's time zone, which the app sends after a sign-in (only the country code, from tzdata's `zone.tab`; the account menu shows it) |
| A session | A session lasts 30 days, or ends after 7 days without a visit |
| A search | The worker stores the area of every search in km², its outline (simplified to about 50 m) and the country it lies in: the account menu and the home page show your km² of today, of the last 30 days and in total (finished searches), and the public site's sign-in page the total of everyone |
| A search's messages | The messages and progress of searches that ended more than 90 days ago are deleted (the searches stay in the queue): `KEEP_EVENTS_DAYS` |
| Problem reports | Administrators find the reports on the Admin page (done or open, delete), and they are kept until an administrator deletes them. What a report holds: [Using the app](using-the-app.md#reporting-a-problem). |
| Share links | Only a hash of the link: [Using the app](using-the-app.md#sharing-a-run) |
| The metrics | Aggregates only: the queue, the worker, finished jobs, accounts by status and country, km² by country, the worker's requests to outside services per host and outcome, the site's requests per route, open event streams, what the housekeeping removed, the area searched at least once and the searches per cell of 0.25°; no user ids, addresses or titles ([Metrics](#metrics)) |

### The audit log

The site keeps an audit log (`audit.sqlite` in the data folder), with the user id and no IP address, for 90 days. It records:

- sign-ins and sign-ups, approvals and blocks;
- searches and cancels;
- share links;
- runs renamed (not their names) and deleted;
- exports of a run's lines made (CSV or GeoJSON: the format, not the content);
- the demo flag;
- favourite lines and their folders (not the folders' names);
- rigs saved, changed and deleted (not their names or values);
- problem reports (not their text);
- changes of an account's country;
- administrators' actions and refusals by a limit or of a search started twice (a share link's with its run, not the link).

There is no viewer in the app: `sqlite3 audit.sqlite "SELECT * FROM audit ORDER BY id DESC LIMIT 50"`.

## Metrics

`web --public` also serves the site's statistics for its monitoring in the Prometheus format on its own port, `--metrics-port`: 8766 by default with `--public`, on every address of its container; `0`: none. The local app serves them only when given, on 127.0.0.1.

compose.yaml publishes it on the host's loopback ([How it runs](#how-it-runs)). What the metrics hold is under [What the site stores](#what-the-site-stores); the monitoring is in [docs/monitoring.md](monitoring.md).

## The 3D view's terrain ring

The 3D view of a line can also show the terrain around its patch, a coarse ring of a few kilometres that the browser loads itself from a tile server of Terrarium-encoded elevation (Mapterhorn by default). It is a setting, off by default: an operator switches it on.

While it is on, the page's Content-Security-Policy lets the browser fetch the ring's tiles and their imagery (the tile server, Esri and the orthophoto services of the catalogue), the privacy page says that the browser asks Mapterhorn, and the about page credits it.

| Variable | Default | Setting |
| --- | --- | --- |
| `FINDALINE_3D_RING` | `off` | `on`: the 3D view shows the terrain around its patch (read when the web app starts) |
| `FINDALINE_3D_RING_URL` | `https://tiles.mapterhorn.com/{z}/{x}/{y}.webp` | The ring's tiles: a URL template with `{z}`, `{x}` and `{y}` (https; http only to 127.0.0.1 or localhost, for tests) |
