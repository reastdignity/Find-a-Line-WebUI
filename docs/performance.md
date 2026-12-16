# Performance of the public site under many jobs

Measured 2026-10-31 on the development PC (12 cores / 24 threads, Windows 11, NTFS, the cache on a
local SSD). The public worker runs in a container with `WORKER_CPUS` (default 3) and
`WORKER_MEMORY` (default 8g). The VPS of findaline.lukawski.org has 8 cores and 24 GB, so its
worker gets 7 cores (`WORKER_CPUS`: the cores minus one) and about 20 GB. "3 cores" and "7 cores"
below are this PC restricted to that many physical cores (CPU affinity and `--threads N`), which is
what `search.line_threads` gives the worker in its container.

The question: one worker runs one job downloading and one computing at a time
(`jobs.Scheduler`, `running` keyed by phase), the quick lane beside them, and claims jobs first in,
first out. What limits it when many people queue jobs?

## How to measure again

| Script | What it does |
| --- | --- |
| `tools/perf_profile.py --out <dir> --name <n> [--cores N] -- <findaline options> --data-dir <scratch>` | Runs a search in its own process, follows the progress bars and samples CPU time and memory every 0.1 s: a table per stage (wall s, CPU s, cores busy, peak memory) and a timeline chart |
| `tools/perf_download.py --out <dir> --osm-from cache/osm --threads 2 4 8 -- <findaline options>` | The download phase (`search.download_data`) on an empty cache (only the OSM themes and Nominatim answers copied), with `sources.layer.DOWNLOAD_THREADS` set |
| `tools/perf_window_reads.py --out <dir> --source <id> --lat .. --lon .. --radius 800 --mode blocks --mode group=5000 ...` | The blocks of a layer read by windows of big remote files on an empty scratch cache, each mode in a child process: bytes and requests (GDAL's network statistics and our own range requests), seconds, peak memory, and what the files' internal tiles predict ("Window reads") |
| `tools/perf_sqlite.py --out <dir> --jobs 1 4 8 16 --pages 30 [--burst]` | `jobs.sqlite` with the real `jobs.Jobs` under K phase processes, the worker, the quick lane and M open pages |
| `tools/perf_profile.py ... --tracemalloc` | The same, with the peak of Python's heap per stage (numpy arrays included, memory-mapped grids not; several times slower) |
| `tools/perf_slot_memory.py --out <dir> --name <n> --cores 7 --memory 4947666090 --uss [--worker] [--remove-run] -- <findaline options> --data-dir <scratch>` | One search's whole process tree sampled every 0.2 s: working sets, private bytes, unique sets, the machine's used memory; the peaks and their stages, and the unique sets' peak (`search.LINE_BYTES`: "The memory constant"; until store wave 4 also saving's children and their hand-over files, counted once: `uss_plus_handover_mb`) |
| `tools/perf_lines_memory.py --call <capture>/call-<k> --out <dir> [--repo <checkout>]` | A call captured by `tools/perf_line_funnel.py` through steps 3, 4 and 5 by the code of a checkout: the traced heap per line of one process at the peaks of step 3, of step 4's coordinates, groups and profiles, held, and at the peak of step 5 (what `save_run` writes since store wave 4: the result view's columns and the store; a checkout without the store: its text files) |
| `tools/perf_lines_memory.py --tiles <run>/tiles --out <dir> [--repo <checkout> --legacy]` | The tiles of a tiled run joined as `search.search_lines` joins them, and (tile files written before wave 5, which still hold the pixel columns) their lines through steps 4 and 5 by the code of a checkout: bytes per line as found, at the peak of step 4, held, at the peak of step 5 (as `--call`'s) |

The searches ran on cached data (a scratch data folder whose `cache` is a junction to the real one)
with `--ortho never`, one at a time. Their results equal the regression table: R13 566 lines / 143
spots, R9 85 671 / 3 972, Gozo 403 026 / 2 734 (the run of 2026-10-28).

## 1. Cores used by one job

| Job | Size | 24 threads | 7 cores (VPS) | 3 cores | peak memory |
| --- | --- | ---: | ---: | ---: | ---: |
| small: R13 Kasprowy Wierch | 5 m, r 500 m, 566 lines | 1.9 s, 3.5 cores | | 1.7 s, 1.1 cores | 0.2 GB |
| medium: R9 Montserrat | 5 m, r 1 km, 85 671 lines | 15.7 s, 2.3 cores | 15.7 s, 1.5 cores | 16.8 s, 1.2 cores | 1.0 GB |
| large: Gozo coast ±100 m, 1 m | 9.65 km², 6 tiles, 403 026 lines | 129-131 s, 2.3 cores | 125 s, 1.4 cores | 134-135 s, 1.2 cores | 5.6 GB |

(Wall time and the mean number of cores busy.)

(R4, the 1 m Dolina Będkowska, takes 3 s and behaves like R13.) Times are of the search alone; the
worker adds a spawned process per phase (about 1 s of imports each).

**The line search is not the problem.** It is the only parallel code (numba `prange` in
`linesearch.py`) and uses the cores well (21-22 of 24, 3 of 3), but it is 6 % of the Gozo job on 24
threads and 12 % on 3 cores; on R9 it takes 0.6 s of 16. Everything else runs on one core, so 24
threads make the large job only 5 % faster than 3 cores. A job keeps 1.2 of 3 cores busy, 1.4 of
the VPS's 7: **on the VPS about 80 % of the worker's cores are idle while one job computes.**

![Gozo on 24 threads](perf/gozo-24.png)

![Gozo on 3 cores](perf/gozo-3.png)

![R9 on 3 cores](perf/r9-3.png)

Where the large job spends its time (24 threads, all 6 tiles together; cProfile for the parts
between the bars):

| Stage | Wall s | Cores | Where |
| --- | ---: | ---: | --- |
| gap filling (`sources.fill_gaps`) | 44 | 1 | 19 s in `scipy.ndimage.median` over the whole tile, 7 s own numpy, 11 s the FABDEM/Copernicus mosaic |
| anchor prominence and drop (`terrain.py`) | 20 | 1 | union-find in plain `@njit` (12 s) and an `argsort` of every pixel (5 s) |
| mosaics (`build_mosaic`: terrain, surface, water mask) | 9 | 1 | half of it `rasterio.warp.reproject` with GDAL's one thread |
| saving results and the map (`runs.save_results`, `mapping.save_map`) | 14 | 1 | CSV, GeoJSON, `json` of 403 026 lines |
| grouping, coordinates, tile files | 9 | 1-1.5 | |
| filling sea and lakes, sea mask | 8 | 1 | |
| line search (free directions, pairs, checking) | 7 | 18-22 | numba `parallel=True` |

R9 (a circle) has a different profile: line profiles 7.1 s (one `line_profile` per line, all 85 671
lines of a circle), saving 5 s, line search 0.6 s.

**A cheap fix found on the way.** `fill_gaps` calls `ndimage.median(values, ring, index=...)` on the
whole tile; scipy sorts every pixel, label 0 included. Passing only the ring pixels
(`ndimage.median(diff[ring > 0], ring[ring > 0], index=...)`) gives identical medians: on a
7 600 × 7 600 tile with 2 958 gaps, 10.5 s → 0.15 s. That is about 15 % of the Gozo job, with
the same lines (the regression checksums would not move).

## 2. Downloads

The download phase (`search.download_data`) does only network and file work: the layers one after
another (terrain, then surface, then the water mask), each with a pool of `DOWNLOAD_THREADS = 4`.
It keeps 0.1-0.3 cores busy (1.8 at 8 threads on Malta's WCS).

| Area, service | 2 threads | 4 threads (today) | 8 threads |
| --- | ---: | ---: | ---: |
| Gozo coast, Malta WCS (50 tiles, 196 MB received) | 66 s | 25 s | 15 s |
| Jura r 2 km, geoportal.gov.pl sheets (18 sheets, 662 MB) | 285 s | 181 s | 121 s |
| two Jura areas at once, 4 threads each (17 + 18 sheets, 1 250 MB) | | 286 s and 315 s | |

- Each connection is slow: about 1 MB/s per geoportal sheet (earlier measurements gave 17 MB/s,
  docs/roadmap.md: the service varies), and Malta's WCS spends most of a request generating the
  tile. More threads help both, almost linearly up to 8.
- Two jobs downloading from geoportal at the same time got no more in total (1 250 MB in 315 s,
  4.0 MB/s) than one job with 8 threads (5.5 MB/s): the service (or the path to it) is the limit,
  not the number of jobs.
- The terrain and surface layers are downloaded one after the other, so a job waits for the slowest
  sheet of each layer twice.
- With one download slot, a slow download blocks everyone: the next job's download starts only when
  this one ends, even if it needs a different service or nothing at all (cached data).

Is it safe to run two download phases at once? Yes: each download writes its own `.part` file and
renames it (`cache.py`), `index.sqlite` is in WAL mode, and Nominatim and Overpass are already
limited across processes (`osm._ask`, `osm._overpass_turn`). What is missing is a lock per tile:
two jobs over the same area download the same tiles twice (correct, but wasted), and no limit per
host across jobs.

## 3. SQLite

| Database | Written by | Settings |
| --- | --- | --- |
| `jobs.sqlite` | worker (events, claims, heartbeat, quick lane), web (jobs, favourites, reports, usage) | WAL, `timeout=60`, a new connection per operation |
| `accounts.sqlite` | web (sign-ins, sessions: `seen`) | WAL |
| `audit.sqlite` | web and worker, one row per change | WAL |
| `cache/<top>/index.sqlite` | downloads, one row per tile | WAL |
| `cache/osm/nominatim.sqlite` | Nominatim answers | rollback journal (no WAL) |
| `cache/osm/nominatim-rate.sqlite` | pyrate-limiter's bucket | its own |

`jobs.sqlite` under load (`tools/perf_sqlite.py`, 30 s each; a phase writes a progress event every
0.3 s and an info event every 2 s, the worker its heartbeat every 5 s and its claims every 0.5 s,
the quick lane `quick_claim` every 0.05 s, each page reads its events and `worker_alive` every
0.5 s):

| Jobs at once | Pages | Events/s | event write, median / p99 | page read, median / p99 | errors |
| ---: | ---: | ---: | --- | --- | ---: |
| 1 | 30 | 4 | 2.3 / 18 ms | 14 / 22 ms | 0 |
| 4 | 30 | 17 | 6.6 / 60 ms | 6.8 / 23 ms | 0 |
| 16 | 30 | 66 | 5.1 / 117 ms | 4.4 / 24 ms | 0 |
| 4 | 100 | 17 | 12 / 85 ms | 17 / 175 ms | 0 |
| 4 | 400 | 17 | 11 / 86 ms | 122 / 307 ms | 0 |
| 4, no pauses | 30 | 429 | 5.0 / 114 ms | 17 / 30 ms | 0 |

- **SQLite is enough** for one machine, as decided (docs/roadmap.md: Postgres only with a second
  machine). The writes of 16 jobs at once are 66 events/s, a sixth of what four writers without
  pauses reach on this PC (429/s); no `database is locked` anywhere.
- **The limit is the web process, not the database:** every open page polls on its own (two
  queries every 0.5 s, each on a new connection with `PRAGMA journal_mode`). At 400 pages the
  reads queue behind the GIL of one process (median 122 ms) while the writes stay at 11 ms. The
  web container has one CPU (`WEB_CPUS=1`).
- The idle quick lane opens a write transaction (`BEGIN IMMEDIATE`) 20 times a second, the
  busiest writer when nothing happens; harmless now, but it competes with every other write.

## 4. Memory of a job

A search needs memory for its grids (step 1-3: the terrain, surface, water and gap grids of a
tile and their temporaries, `search.PIXEL_BYTES` per pixel) and for its lines (steps 4 and 5).
Until 2026-10-31 a line was a `helpers.Line` of Python floats and then a dict of its coordinates,
and step 5 built every row of `lines.csv` and `data.js` at once; the worker on the VPS was killed
at 3.7 million lines. Lines are now numpy columns (`helpers.LineTable`) from the line search to
the files, which are written chunk by chunk from them (the files are the same byte for byte:
R4, R9, R13 and the Gozo coast in tiles compared with the old code).

Bytes per line, the 403 026 lines of the Gozo coast through steps 4 and 5
(`tools/perf_lines_memory.py`, the grids apart):

| | a dict per line (before) | columns (now) |
| --- | ---: | ---: |
| the line search's output | 760 | 144 |
| peak of step 4 (coordinates, groups) | 2 213 | 421 |
| held between tiles | 1 605 | 236 |
| peak of step 5 (saving) | **3 050** | 382 |

Step 5 was the highest peak, above the 2.5 KB that `search.LINE_BYTES` counted; it is now
500 B (450 B since wave 5 of the line search). The whole search (no tracemalloc, tiles of 5 km, the same lines):

| Gozo coast, 403 026 lines | before | now |
| --- | ---: | ---: |
| peak memory of step 4 | 1.71 GB | 0.78 GB |
| peak memory of step 5 | 1.67 GB | 0.48 GB |
| peak memory of the job (step 1, the grids of a 50 Mpx tile) | 3.87 GB | 3.48 GB |
| wall time | 125 s | 112 s |

- **The grids now decide the peak** of an area: about 65-85 bytes per pixel at the gap filling of
  step 1 (50 Mpx: 3.5 GB, 65 Mpx: 5.6 GB), within the 100 B of `PIXEL_BYTES`. Recommendation 1
  (the median of the gap filling) also takes a full-size temporary out of that peak.
- **A circle keeps the profile of every line** (the map from disk shows each), about 100 B per
  point and up to 203 points: 3 KB on average at R9's 5 m, 19 KB at 1 m. R9's 85 671 lines hold
  about 0.45 GB of profiles (its peak 1.02 → 0.81 GB). The memory model counted none of this, so a
  public 1 m circle with a million lines would have needed about 20 GB; `search.memory_needed`
  now counts a circle's profile points (`PROFILE_POINT_BYTES`) and refuses lines that would not
  fit with them. Since 2026-11-01 a profile is held as arrays, 21-30 B per point ("Done, wave 3" of
  the order of elimination).
- **The largest public search** (`grid_mpx_max` 36 Mpx, `lines_max` 1.5 million) now needs
  3.6 + 0.75 = 4.35 GB where it needed 3.6 + 3.75 GB by the model (and about 8.2 GB in step 5);
  since wave 5 of the line search (`LINE_BYTES` 450 B, "Done, wave 5" below) 3.6 + 0.68 = 4.28 GB.

## The VPS: 8 cores, 24 GB

The worker gets 7 cores and about 20 GB (24 GB less the web service's 1 GB, the system, nginx and
the page cache that the memory-mapped grids rely on).

- **Cores.** One job at a time uses 1.4 of 7. Four compute slots would keep about 5-6 cores busy
  (each job 1.2-1.5, the line search of several jobs sharing the cores now and then), leaving
  room for the download slots and the quick lane.
- **Memory.** A worst-case public job (a 36 Mpx tile and 1.5 million lines) needs 4.28 GB (4.35
  GB before wave 5 of the line search), a
  job like Gozo about 3.5 GB, R9 0.8 GB, R13 0.2 GB. Beside the computing jobs the worker holds the
  quick lane (a profile measured on the map builds a grid of up to 6 000 × 6 000 px,
  `MAX_MEASURED_PX`: up to 3.6 GB) and its download processes (a few hundred MB each). Of about
  20 GB, some 15 GB are left for computing:
  - **three compute slots of 5 GB each** fit the worst case without any estimate; before the
    columns a worst-case job needed 7.4-8.2 GB, so only two would have fitted;
  - **four slots** fit only with admission by an estimate (the pixels of the largest tile are
    known when the job is planned, its lines are not: a slot reserves `memory_needed(pixels,
    lines_max)`, which for most jobs is far less than 5 GB).

  Each slot's search must then be checked against its own budget, not against the memory free
  when it starts (`Plan.memory = available_memory()` today): jobs started one after another would
  each count the same free memory.
- **Throughput.** With one slot, a Gozo-sized job (about 2 minutes on cached data) holds the
  queue; with four slots and fair claiming, three other users' small jobs pass it meanwhile.
  Jobs per hour grow about 3-4 times when the queue holds several jobs; one job alone is not
  faster (that needs recommendations 1, 4 and 5).

## Conclusions

1. **The worker wastes most of its cores.** A computing job keeps 1.2 of 3 cores busy, because only
   the line search is parallel. Even with more cores the job would barely be faster (Gozo: 129 s
   on 24 threads, 135 s on 3).
2. **Throughput is one computing job at a time**, and a large job blocks small ones (first in, first
   out, no fairness between users): behind a Gozo job (2-3 minutes with cached data), every small
   search waits.
3. **Downloads are limited by the services**, not by the worker; one slot means a slow service
   blocks the downloads of all other jobs.
4. **SQLite fits**; the web's polling per page is what grows with many users.
5. **Memory per job is now set by its grids**, not its lines: the lines as columns take about a
   seventh of the memory (500 B per line instead of 2.5-3 KB; 450 B since wave 5 of the line
   search), so a worst-case public job needs 4.28 GB instead of 7.4-8.2 GB, and three of them fit
   the VPS's worker. A circle's profiles of
   every line are the exception (about 19 KB per line at 1 m) and are now counted.

## Recommendations (ranked by gain against effort)

| # | Change | Gain | Effort |
| --- | --- | --- | --- |
| 1 | `fill_gaps`: the median over the ring pixels only | ~15 % of a large job, less memory; identical results | a few lines |
| 2 | Compute slots per worker, each with a memory budget that its search is checked against (`Plan.memory` = the slot's budget, also for the tile size): on the VPS three slots of 5 GB (or four admitted by `memory_needed(largest tile, lines_max)`), on the default 3 cores / 8 GB one slot, or two of about 2 GB with smaller tiles; and two or three download slots | ~3× jobs per hour on the VPS; small jobs no longer wait for a large one | `Scheduler.running` per slot, the budget into `plan_search`; medium |
| 3 | Fair claiming: the oldest job of the user with the fewest running jobs (round robin, already in docs/roadmap.md) | small jobs of other users are not stuck behind one user's queue | one SQL query; small |
| 4 | The tiles of a large area in parallel processes (each tile is independent until the merge) | large jobs ~N× faster with N tiles in memory | medium (memory as in 2) |
| 5 | Parallel single-core stages: `reproject(num_threads=...)`, the prominence's `argsort` (numba parallel or per band), profiles of a circle in numba `prange`, writing `lines.csv`/`lines.geojson`/`data.js` in parallel | 10-25 % each where they dominate | small to medium each |
| 6 | Downloads: one pool for both layers, 8 threads per job, a limit per host across all jobs (a file lock or a semaphore in SQLite, like Overpass), a lock per tile so two jobs never fetch the same tile | shorter downloads, politer to the services | small to medium |
| 7 | The web: one poller per process reading new events every 0.5 s and handing them to the open streams, instead of a query per page; the quick lane waits longer when idle | hundreds of open pages on one CPU | small |

The measurements apply to this PC; the VPS's cores are slower or faster per core, but the shape
(one busy core most of the time) does not depend on it. Worth checking on the VPS itself: the
`.env` there (`WORKER_CPUS`, `WORKER_MEMORY`) and one large search with `tools/perf_profile.py`.

## Done (2026-10-31)

Recommendations 1, 2, 3, 6 and 7, with the lines as numpy columns (section 4); 4 and 5 stay open.

| Branch | What | Measured |
| --- | --- | --- |
| `perf-concurrency` | lines as columns (`helpers.LineTable`, `mapping.Groups`), files written chunk by chunk, `LINE_BYTES` 500, a circle's profiles counted and kept only while they take at most `CIRCLE_PROFILES_BYTES` (500 MB) | section 4 |
| `gap-median` | 1: the median of the ring pixels only | Gozo 125 → 105 s, peak 3.9 → 3.2 GB |
| `compute-slots` | 2 and 3: `FINDALINE_LIMIT_COMPUTE_SLOTS` / `_DOWNLOAD_SLOTS` (default 1; the VPS: 3 and 2, docs/deployment.md), a memory budget per compute slot (`search.slot_memory`: the worker's memory less the quick lane's largest grid and 512 MiB per download slot, divided by the slots), `Jobs.claim` the oldest job of the user with the fewest running jobs | two jobs computing at once (tests) |
| `download-pools` | 6: one pool of 8 threads for the layers (their indexes listed in parallel), at most 8 tiles at once per host across all processes (`sources.host_slot`, filelock), a lock per tile (`sources.tile_lock`), a new `index.sqlite` opened by many threads at once no longer fails | Gozo 15.0 → 13.0 s and Jura 193 → 109-150 s at 8 threads; two Jura areas at once 411/388 → 219-244/322-343 s; the same area by two jobs downloaded once. The geoportal sheet index (12-150 s a run) is now the most variable part |
| `sse-poller` | 7: one event poller per web process (`web.EventHub`), the idle quick lane only reads | the web's CPU at 50 / 200 / 400 open streams 40 / 168 / 253 % → 3 / 12 / 32 %, the delay of an event bounded by TICK; idle quick lane 19 → 0 writes per second |

All together on the Gozo coast (cached data, tiles of 5 km): 125 → 95 s on 24 threads, 134 → 102 s on
3 cores, the peak memory of the job 3.9 → 2.7 GB; regression R1, R2, R4, R9, R10, R13-R16, R18, R19 ok.

## Recommendation 4 deferred (2026-10-31)

The tiles of a large area in parallel processes are left for later:
- **Memory.** The grids of a tile now set a job's peak (a public 36 Mpx tile about 3.6 GB), and a
  compute slot on the VPS has about 5.2 GB: one tile fits. Two tiles at once would mean fewer slots
  or smaller tiles.
- **Smaller tiles mean more work.** Each tile reads `--max-length` and the margin around its core:
  with a 5 km core and about 1 km around it a tile has about twice the pixels of its core, with a
  2.5 km core about 3.4 times.
- **It helps when the site is idle.** With the queue full the other slots already use the cores;
  only one large job alone would finish sooner.
- **Effort**: resuming, progress per tile, the same tiles in both phases, R14 (tiles equal one grid).

To reconsider if the site is mostly idle and large areas are common: lending free compute slots to
the tiles of a running job.

## Done, second wave (2026-10-31)

Recommendation 5 without the circles' profiles (only circles would gain, at the cost of a numba copy
of `line_profile` to keep in step):

| Branch | What | Measured |
| --- | --- | --- |
| `warp-threads` | GDAL's reprojection of a mosaic on `WARP_THREADS` (the cores numba may use, at most 8; the same values with any number) | the Gozo coast's gap fill mosaics 10.6 → 3.4 s |
| `terrain-speed` | the prominence only on the pixels within `span - 1` of an anchor (the union of their windows: equal values, `terrain.py`'s docstring has the reasoning), the drop a numba van Herk / Gil-Werman minimum evaluated at the anchors | the stage "anchor prominence and drop" 22.3 → 3.5 s, its peak memory 2.0 → 0.9 GB (the windows cover 17-32 % of Gozo's tiles) |
| `faster-saving` | step 5's line files built as text column by column (`csv.writer`, the texts shared by the files, rows built once, `runs.round_floats`: Python's `round()` on whole columns) | step 5 of the Gozo coast 20.4 → 4.7 s, R9 5.7 → 3.0 s; the files the same byte for byte |

All together on the Gozo coast (cached data, tiles of 5 km): 95 → 61 s on 24 threads, 102 → 74 s on
3 cores (from 125 and 134 s before the first wave); the peak memory of the job stays 2.7 GB (the gap
filling of step 1). R9 on 3 cores 16.8 → 14.9 s (its circle's profiles, one core). Regression R1,
R2, R4, R9-R11, R13-R16, R18-R20 ok; the four files of the Gozo coast the same as before.

## Still open (2026-10-31)

- The VPS's `.env`: `WORKER_CPUS=7`, `WORKER_MEMORY=20g`, `WORKER_COMPUTE_SLOTS=3`,
  `WORKER_DOWNLOAD_SLOTS=2` (docs/deployment.md), then one large search there with
  `tools/perf_profile.py` to check these numbers on its cores.
- The peak memory of a job is now the gap filling of step 1 (`sources.fill_gaps` and its mosaics).
- A circle's profiles of every line are computed on one core (R9: 7 s of 15). Done 2026-11-01
  ("Done, wave 3" of the order of elimination, below).
- The geoportal sheet index is the most variable part of a download (12-150 s a run).
- Four compute slots admitted by an estimate of each job's memory (three fixed slots now).
- Recommendation 4, the tiles of a large area in parallel: deferred, see above.

## Order of elimination (2026-11-01, branch `line-order`)

The question: is the order in which the line search drops potential lines optimal, how can that be
checked, and what should the server collect so the code can follow what users run?

### How it was measured

`tools/perf_line_funnel.py` (with `tools/line_funnel_kernels.py`) measures the line search without
changing it. `capture -- <findaline options>` runs a search with `linesearch.find_valid_lines`
wrapped and saves the inputs of each call (a grid, or one call per tile): copies of its grids,
anchors and masks, its parameters, and the wall and CPU seconds of the bars "free directions",
"anchor pairs" and "checking lines". `analyse` rebuilds the arguments the kernels get and first
checks that production's `_free_rings` and `_pairs` give the results of frozen reference copies
(rings, per-anchor counts and the pairs written: equal arrays). It then runs instrumented copies
with integer counters at each anchor's own index (so the counts do not depend on the threads):

- the free directions: rings, pixel reads and atan2 calls (also those whose sectors were all
  closed already), per ring the anchors and sectors still alive, and the reads a scan of the alive
  sectors only would make;
- the pair search: every visit of a partner slot and the test that rejects it, in today's order
  (dedup, strong, max and min length, height difference, wall angle, the rings of each anchor,
  `_line_ok`); on the same visits, without applying them, the visits candidate rules would skip,
  alone and cumulatively, and the pairs checked pixel by pixel each rule would skip (must be 0: a
  rule may skip only what fails before `_line_ok`, so the lines and the regression's counters
  stay); the share of the work held by the anchors that find lines;
- `_line_ok`: for every checked pair (every M-th anchor's with `--sample-every`) the test of every
  pixel, the tests until the first failure under six orders, and where the first failure lies.

The candidate rules: **F2a** cells with no partner the dedup rule keeps (the cell's largest index
<= i; in a tile the cells left of the anchor's), **F2b** cells whose nearest pixel is beyond
`max_length` + 2 px, **N1** partners beyond 2R+1 px of an anchor whose rings stop at R, **F8c**
cells entirely in closed sectors of the anchor or with no partner open towards it, **cell Δh**
cells whose anchors' heights all miss e ± D0 (D0 = min(ratio · L, `max_dh`)), **N3** the height
difference tested before `hypot`. **F1** is the writing pass of `_pairs` restricted to the anchors
that found lines (today both passes run over every anchor of a chunk).

15 searches on cached data: R4, R5, R9, R13, R14, R16, R21, R22 as in the regression set; the Gozo
coast at 1 m (`--area coast --buffer 100 --within osm:Gozo --slope-threshold 60 --tile-size 5000`, the
first two of six tiles); "swiss-long", a 1 m circle of 2 km in the Lauterbrunnen valley with lines
of 150-2500 m (`--lat 46.55 --lon 7.88 --radius 2000 --resolution 1 --min-length 150 --max-length
2500 --slope-threshold 60`); and the web form's presets `typical` (30-150 m, Δh 10 m) and `long`
(100-400 m) at R20's, R22's and the Gozo coast's places. Counts from shared runs of the test lock;
times from `--exclusive` runs of `tools/perf_profile.py`.

### The funnel today

| Search | anchors | open | visits | dedup kept | length kept | Δh kept | candidates | rings kept | checked | found of checked | pixel tests per checked |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| R13 | 2 797 | 86 % | 5.5 M | 50 % | 86 % | 7.5 % | 177 k | 4.9 % | 9 k | 6.6 % | 4.7 |
| R9 | 27 401 | 77 % | 399.8 M | 50 % | 61 % | 11.8 % | 14.5 M | 3.8 % | 549 k | 15.6 % | 8.5 |
| R4 | 20 460 | 14 % | 8.6 M | 50 % | 99 % | 57.2 % | 2.4 M | 1.5 % | 37 k | 5.3 % | 13.0 |
| R5 | 20 460 | 51 % | 109.9 M | 50 % | 99 % | 58.6 % | 31.9 M | 4.1 % | 1.3 M | 4.0 % | 20.7 |
| R14 | 129 270 | 14 % | 1.6 M | 50 % | 92 % | 55.6 % | 403 k | 3.5 % | 14 k | 9.0 % | 8.3 |
| R16 | 65 681 | 63 % | 35.3 M | 50 % | 75 % | 78.6 % | 10.3 M | 5.1 % | 528 k | 4.9 % | 12.8 |
| R21 | 62 990 | 4 % | 6.5 M | 50 % | 73 % | 8.3 % | 199 k | 3.6 % | 7 k | 23.0 % | 20.3 |
| R22 | 150 738 | 19 % | 752.2 M | 50 % | 72 % | 3.2 % | 8.5 M | 3.1 % | 262 k | 7.2 % | 8.7 |
| R20-typical | 27 953 | 7 % | 2.4 M | 50 % | 60 % | 5.7 % | 42 k | 7.9 % | 3 k | 22.3 % | 24.5 |
| R20-long | 27 953 | 7 % | 3.5 M | 50 % | 61 % | 7.2 % | 77 k | 11.4 % | 9 k | 22.3 % | 43.5 |
| R22-typical | 150 738 | 19 % | 371.7 M | 50 % | 57 % | 1.6 % | 1.7 M | 8.0 % | 136 k | 14.7 % | 10.2 |
| R22-long | 150 738 | 19 % | 749.2 M | 50 % | 60 % | 3.5 % | 7.9 M | 2.5 % | 200 k | 3.7 % | 7.5 |
| gozo | 166 351 | 31 % | 436.5 M | 53 % | 57 % | 54.0 % | 71.4 M | 8.1 % | 5.8 M | 4.4 % | 48.6 |
| gozo-typical | 123 673 | 33 % | 54.4 M | 49 % | 54 % | 14.0 % | 2.0 M | 6.8 % | 140 k | 17.2 % | 17.9 |
| swiss-long | 522 387 | 19 % | 9.8 G | 50 % | 75 % | 7.9 % | 289.5 M | 15.7 % | 45.4 M | 3.7 % | 45.9 |

(Visits: partner slots of the 11 × 11 cells around each anchor, one pass; the kept shares are of
what reaches each test.)

### Where the time goes

A least-squares fit of the bars' CPU seconds over seven captures gives about **3.8 ns per visit,
8.7 ns per pixel test of `_line_ok` and 5.7 ns per pixel read of the free directions**. The visits
are 97-100 % of the pair search's CPU on R9 and R22, 64-67 % on R5 and swiss-long, 40 % on the Gozo
coast (long lines over the sea: 48.6 pixel tests per checked pair). For the short lines of
`typical` the free directions are the largest part (R22 `typical`: 3.9 of 6.6 CPU-s on 7 cores):
they scan up to 64 rings whatever the lines' length.

The whole jobs (`tools/perf_profile.py`, cached data, `--exclusive`):

| Job | cores | wall s | CPU s | line search wall | line search CPU | free directions / pairs / checking, CPU s |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| R9 | 24 threads | 12.0 | 28.7 | 0.5 (4 %) | 12.7 (44 %) | 4.3 / 7.6 / 0.8 |
| R22 | 24 threads | 5.1 | 31.0 | 1.1 (22 %) | 21.2 (68 %) | 7.0 / 13.2 / 1.0 |
| R22 `typical` | 24 threads | 4.4 | 23.2 | 0.8 (18 %) | 14.0 (60 %) | 7.5 / 5.8 / 0.7 |
| R22 `typical` | 7 | 4.7 | 11.5 | 1.3 (28 %) | 6.6 (57 %) | 3.9 / 2.6 / 0.1 |
| Gozo coast | 24 threads | 69.3 | 201.9 | 3.8 (5 %) | 79.7 (39 %) | 27.8 / 45.7 / 6.2 |
| Gozo coast | 7 | 70.7 | 122.7 | 6.5 (9 %) | 41.3 (34 %) | 16.7 / 22.7 / 1.9 |
| swiss-long | 24 threads | 57.5 | 278.6 | 9.7 (17 %) | 211.8 (76 %) | 18.6 / 170.3 / 22.9 |
| swiss-long | 7 | 64.3 | 165.2 | 16.3 (25 %) | 111.4 (67 %) | 12.9 / 88.8 / 9.7 |

(R9 and R22 corrected the same day: their first runs had compiled numba's kernels, R9 those of steps
2 to 4 and R22 `_evaluate` without a surface model, about 11 s and 1 s of their wall time; these two
rows are of a second run with the cache warm, as the others were.)

The line search is the only parallel part of a job, so it is a small share of the wall time but
**a third to two thirds of a job's CPU on 7 cores**: on the VPS, where three compute slots share 7
cores, it is what limits the jobs per hour of these kinds. (On 24 threads the CPU seconds of the
hyperthreads inflate it; the 7-core rows are one thread per core.)

### Answers

1. **The order of the tests within a pair is right.** Cheap tests come first and `_line_ok` last.
   The height difference is the most selective after the length in the mountains (it keeps 1.6-14 %
   of the pairs that pass the length; 54-79 % in the Polish valleys and on the Gozo coast), so
   testing it before `hypot` (N3) makes most visits cheaper, but they remain visits.
2. **The order of the pixels is close to optimal.** 75-98 % of the checked pairs that fail, fail at
   the first pixel next to an anchor, mostly the higher one's (swiss-long: 1.63 M at the higher end,
   0.53 M at the lower; the limit follows the lower anchor's height, so the terrain beside the higher
   anchor is too high). Orders that start in the middle or run along the line need more tests
   (natural 1.2-6.7 times today's, middle-out 1.6-19 times; the unscreened middle first and a plain
   bit reversal are better only on R16 and R5, 72 %, and worse up to 14 times elsewhere). Only long
   lines across bays and valleys fail in the middle often enough to matter: two pixels at each end,
   then a bit-reversal order needs 35 % of today's tests on the Gozo coast, 46-63 % on R4, R5 and
   R16, 83-103 % elsewhere. The rings' screen covers the failures: 0-10 % lie
   outside the screened zone, so a screen beyond 64 rings would gain little.
3. **The time is lost in the enumeration and the repetition, not in the order.**

| Search | F2a | +F2b | +N1 | +F8c | +cell Δh | N3 alone | checked skipped | F1: visits / pixel tests of anchors with lines | ring reads in alive sectors | atan2 for dead sectors only | best pixel order vs today | first failure at the 1st pixel |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| R13 | 37 % | 39 % | 39 % | 74 % | 77 % | 82 % | 0 | 10 % / 82 % | 23 % | 49 % | 85 % (two ends bit reversal) | 92 % |
| R9 | 42 % | 56 % | 67 % | 83 % | 89 % | 80 % | 0 | 38 % / 97 % | 19 % | 56 % | 98 % (two ends bit reversal) | 97 % |
| R4 | 39 % | 39 % | 51 % | 70 % | 70 % | 10 % | 0 | 9 % / 71 % | 26 % | 49 % | 63 % (two ends bit reversal) | 95 % |
| R5 | 39 % | 39 % | 40 % | 63 % | 63 % | 10 % | 0 | 19 % / 83 % | 31 % | 51 % | 46 % (two ends bit reversal) | 75 % |
| R14 | 37 % | 37 % | 68 % | 78 % | 78 % | 5 % | 0 | 20 % / 89 % | 21 % | 52 % | 85 % (two ends bit reversal) | 96 % |
| R16 | 44 % | 51 % | 57 % | 71 % | 71 % | 0 % | 0 | 20 % / 84 % | 37 % | 34 % | 58 % (two ends bit reversal) | 78 % |
| R21 | 41 % | 45 % | 51 % | 74 % | 80 % | 76 % | 0 | 8 % / 91 % | 25 % | 51 % | 93 % (two ends bit reversal) | 94 % |
| R22 | 42 % | 48 % | 49 % | 76 % | 79 % | 93 % | 0 | 10 % / 95 % | 33 % | 36 % | 94 % (two ends bit reversal) | 97 % |
| R20-typical | 44 % | 50 % | 50 % | 67 % | 67 % | 88 % | 0 | 11 % / 96 % | 38 % | 22 % | 100 % (ends inward) | 86 % |
| R20-long | 40 % | 40 % | 40 % | 56 % | 57 % | 77 % | 0 | 7 % / 98 % | 38 % | 22 % | 100 % (ends inward) | 91 % |
| R22-typical | 43 % | 55 % | 56 % | 82 % | 87 % | 97 % | 0 | 9 % / 97 % | 33 % | 36 % | 100 % (two ends bit reversal) | 98 % |
| R22-long | 42 % | 48 % | 49 % | 76 % | 79 % | 93 % | 0 | 6 % / 89 % | 33 % | 36 % | 91 % (two ends bit reversal) | 96 % |
| gozo | 32 % | 50 % | 60 % | 79 % | 79 % | 15 % | 0 | 19 % / 82 % | 38 % | 26 % | 35 % (two ends bit reversal) | 88 % |
| gozo-typical | 39 % | 50 % | 56 % | 73 % | 73 % | 78 % | 0 | 12 % / 96 % | 37 % | 25 % | 98 % (two ends bit reversal) | 94 % |
| swiss-long | 40 % | 45 % | 45 % | 71 % | 76 % | 90 % | 0 | 20 % / 95 % | 33 % | 32 % | 83 % (two ends bit reversal) | 97 % |

   Half of all visits are rejected by the dedup rule, which a cell's largest index decides before
   any of its partners is read; the cell rules together would skip 57-89 % of the visits, and no
   rule skipped a single checked pair in any of the 15 searches. The writing pass repeats the work
   of every anchor although the anchors with lines hold 6-38 % of the visits (but 71-98 % of the
   pixel tests). 62-81 % of the free directions' pixel reads lie in sectors closed already. The
   prominence and drop of the open anchors only (F4) give the same values in 0-43 % less time of
   that stage, at most 0.2 s a grid.

### Recommendations

All of them keep the lines, the order of the found pairs (the stable sorts carry it into
`lines.csv`) and the regression's counters; `analyse` checks each against the frozen references.
Effort as for an agent: low, medium, high.

| # | Change | What the measurements say it removes | Effort |
| --- | --- | --- | --- |
| F1 | the writing pass only for the anchors with lines | 62-94 % of the second pass's visits | low |
| F2 + N1 + N3 | cells skipped by the dedup rule (a `searchsorted` within the cell), the distance and the anchor's own reach; the height difference before `hypot` | 39-68 % of the visits skipped, most of the rest cheaper in the mountains | medium |
| F8a | the free directions over the alive sectors only (sector masks instead of atan2) | 62-81 % of the ring reads | medium |
| F6 | `_line_ok` from the higher anchor's end, two pixels at each end, then bit reversal | 0-65 % of the pixel tests (most on coasts) | low |
| F8c | cells outside the anchor's open sectors, or without a partner open towards it; per partner the anchor's largest ring in the cell's sectors and the partner's open sectors | a further 10-35 % of the visits; done 2026-11-03 (wave 4 of round 3): 55-73 % of the visits left after F2 + N1, the pair search 17-52 % faster | high |
| F1′ | one pass with a buffer per anchor | the second pass's pixel tests (95 % of all on swiss-long) | medium |
| L | the partners' data in cell order | the cost per visit (to be measured) | medium |

By the fit above, F1 with F2 + N1 takes about 45 % off the pair search of swiss-long and 70 % off
R22's (whose pairs are nearly all visits), F8a about two thirds off the free directions, and on the
Gozo coast F6 adds the most (65 % fewer pixel tests). Together, F1 + F2 + N1 + F8a (and F6 on
coasts) would take roughly 45-70 % off the line search's CPU and 15-40 % off these jobs' CPU (R22
and R22 `typical` about 40 %, R9 about 30 %, swiss-long 30-38 %, the Gozo coast 15-22 %, where step
1 is the larger part), with the same results. Not recommended: F4 (small); a screen beyond 64 rings
(few failures there, and it would change the counters); other SECTORS or RINGS (they change the
counters); other cell sizes (L/16 saves 0-25 % of the visits, less than the cell rules, and the
found pairs are written cell by cell, so their order and that of `lines.csv` would change); and an
order chosen at run time (the best order is the same in every search measured).

### Done (2026-11-01, branch `line-kernels`)

Waves 2-5 below came into `main` as one commit; their commits one by one, as the branches had
them, are kept under the tag `history/line-kernels` (`git log history/line-kernels`).

F1, F2 + N1 + N3, F8a with F5a, N4 and F6, one commit each in `linesearch.py`. Each was checked by
the self-check of `analyse` on the 15 captures (the rings equal to the references' capped at
`largest_need`, the useful anchors, the checked and found counts per anchor and the written pairs
equal); all of them together by `pytest` (`test_free_rings_match_reference`,
`test_pairs_match_reference`, `test_line_ok_matches_reference` and the tests before), the regression
set (R1-R5, R9, R13, R14, R16, R21, R22: the same checksums, open and checked counts) and byte for
byte (R9, R22, R22 `typical`, the Gozo coast with `--tile-size 5000` and swiss-long, on 24 threads
and on 7 cores).

| # | In the code |
| --- | --- |
| F1 | `pair_chunk`: the counting pass over a chunk, the writing pass over its anchors that found lines |
| F2 + N1 + N3 | `_pairs` skips the cells without a partner of a higher index (with a tile's `first`, those left of the anchor's) and starts within a cell at the first higher index (a binary search); per row of cells it visits the columns that can lie within `max_length` + 2 px only; it skips the partners farther than 2R + 1 px from an anchor whose largest ring R is below `largest_need`, and it tests the height difference against its bound at `max_length` before `hypot` |
| F8a + F5a | `_free_rings` with the sectors of every ring pixel as a bit mask (`_sector_masks`: the old atan2 and asin expressions, computed once), no read of a pixel none of whose sectors is open, rings up to `largest_need` (half the longest line in pixels, at most 64) |
| N4 | `free_directions`: `_free_rings` on 65 536 anchors at a time, the rings kept as uint8 for the anchors with an open direction only (`slot`: their row) |
| F6 | `_line_ok`: lines of more than 129 and at most 1024 steps test two pixels at each end, then the others in bit-reversal order; the other lines as before |

The kernels alone (the first call of each capture, 23 threads, median of 3, `--exclusive`; free
directions s / the two passes of the pair search s; about ±5 % from run to run):

| Change | Gozo coast | swiss-long | R9 | R22 | R22 `typical` | R5 |
| --- | --- | --- | --- | --- | --- | --- |
| before | 0.47 / 0.69 | 1.01 / 7.66 | 0.17 / 0.30 | 0.47 / 0.46 | 0.46 / 0.22 | 0.13 / 0.28 |
| F1 | 0.48 / 0.50 | 1.00 / 5.22 | 0.17 / 0.21 | 0.47 / 0.28 | 0.47 / 0.13 | 0.12 / 0.19 |
| + F2, N1, N3 | 0.48 / 0.42 | 1.00 / 2.93 | 0.17 / 0.12 | 0.47 / 0.08 | 0.47 / 0.03 | 0.12 / 0.20 |
| + F8a, F5a | 0.09 / 0.46 | 0.20 / 3.19 | 0.03 / 0.11 | 0.08 / 0.08 | 0.09 / 0.03 | 0.02 / 0.19 |
| + N4 | 0.10 / 0.42 | 0.22 / 2.88 | 0.04 / 0.12 | 0.08 / 0.09 | 0.08 / 0.04 | 0.02 / 0.23 |
| + F6 | 0.10 / 0.36 | 0.22 / 3.16 | 0.03 / 0.11 | 0.08 / 0.08 | 0.08 / 0.03 | 0.02 / 0.18 |
| less, both together | 60 % | 61 % | 70 % | 83 % | 84 % | 52 % |

The whole jobs (`tools/perf_profile.py`, cached data, `--exclusive`, numba's cache warm before and
after; the line search: its three bars):

| Job | cores | wall s | CPU s | line search CPU s | free directions / pairs / checking, CPU s | peak RSS MB |
| --- | --- | ---: | ---: | ---: | --- | ---: |
| R9 | 24 threads | 12.0 → 11.6 | 28.7 → 21.6 (-25 %) | 12.7 → 5.1 (-60 %) | 4.3 / 7.6 / 0.8 → 1.2 / 3.1 / 0.8 | 817 → 820 |
| R22 | 24 threads | 5.1 → 4.1 | 31.0 → 14.3 (-54 %) | 21.2 → 4.6 (-78 %) | 7.0 / 13.2 / 1.0 → 1.9 / 2.3 / 0.4 | 388 → 411 |
| R22 `typical` | 24 threads | 4.4 → 3.7 | 23.0 → 13.8 (-40 %) | 14.2 → 4.0 (-72 %) | 7.4 / 6.4 / 0.4 → 2.2 / 1.4 / 0.4 | 345 → 342 |
| R22 `typical` | 7 | 4.8 → 3.6 | 11.9 → 6.4 (-46 %) | 6.9 → 1.5 (-78 %) | 3.9 / 2.9 / 0.1 → 0.9 / 0.5 / 0.1 | 341 → 343 |
| Gozo coast | 24 threads | 70.7 → 66.6 | 199.7 → 158.2 (-21 %) | 79.0 → 38.5 (-51 %) | 28.0 / 45.2 / 5.8 → 6.2 / 26.5 / 5.8 | 2775 → 2822 |
| Gozo coast | 7 | 71.9 → 66.1 | 124.4 → 99.0 (-20 %) | 41.7 → 17.2 (-59 %) | 16.9 / 22.8 / 2.0 → 3.0 / 12.3 / 1.9 | 2869 → 2736 |
| swiss-long | 24 threads | 58.0 → 51.6 | 283.7 → 163.6 (-42 %) | 215.4 → 97.2 (-55 %) | 19.0 / 171.9 / 24.5 → 5.3 / 67.4 / 24.5 | 1186 → 1192 |
| swiss-long | 7 | 66.1 → 54.3 | 169.7 → 98.6 (-42 %) | 114.1 → 44.1 (-61 %) | 13.1 / 91.1 / 9.9 → 2.4 / 32.0 / 9.7 | 1317 → 1114 |

- **CPU**: the line search takes 51-78 % less CPU, the jobs 20-54 % less (the forecast above: 45-70 %
  and 15-40 %). The wall time drops by 3-25 % only: the line search was a small part of it, and the
  rest of the steps is mostly on one core. "checking lines" (`_evaluate`) is unchanged and now a
  quarter of swiss-long's line search.
- **Memory**: the rings take 4 B per anchor and 65 B per open anchor instead of 256 B per anchor,
  plus 4 MB for a chunk of `_free_rings`. One `find_valid_lines` call peaks 119 MB lower on
  swiss-long's 522 000 anchors (psutil's peak working set, 960 → 841 MB) and 30 MB lower on the Gozo
  coast's first tile (142 000); a tile of 3 million anchors, the public site's `anchors_max` then, would
  hold about 700 MB less. The jobs' peak RSS stays within the noise of its sampling (about ±100 MB):
  the rings were never its largest part.
- **F6**: production's order needs 35 % of the pixel tests of the order before on the Gozo coast,
  57-65 % on R4, R5 and R16, 99.5 % on swiss-long and 99.8 % on R9. Starting at the higher anchor's
  end saves nothing (99.4-99.9 % of the tests: the loop tested the first pixel of both ends first
  already), so it was left out. The bit reversal stops at lines of 1024 steps: on swiss-long's lines (up to 2500 px) it
  saved 18 % of the tests but cost 8 % more time, its jumps along a long line missing the cache. A
  helper function for the pixel test made the pair search 2-3 times slower, so `_line_ok` writes the
  test out twice.
- **"Candidate pairs"** no longer counts the pairs N1 skips (they fail the rings' test, which comes
  after the count): 46 % of the count before on R14, 77 % on R9, 80-86 % on R4, R16 and the Gozo
  coast, 97-99 % on R22, R22 `typical` and swiss-long. Open, checked and found are unchanged; F19's
  `candidates` changed alike (docs/monitoring.md).
- **Still open**: F8c (high effort); F1′ (the writing pass is still about a third of swiss-long's pair
  search); L; the middle of lines over 1024 px in an order kinder to the cache; `_evaluate`.

### Done, wave 3 (2026-11-01, branch `line-kernels`)

F1′, and the profiles of a search as arrays computed in parallel, one commit each; L was measured as
a prototype and left out. Both were checked as wave 2 was: the self-check of `analyse` on the 15
captures, `pytest` (also `test_pair_buffer_overflow_matches_reference`,
`test_line_profiles_match_line_profile` and `test_line_profiles_independent_of_threads`), the
regression set and byte for byte (R9, R22, R22 `typical`, the Gozo coast with `--tile-size 5000` and
swiss-long, on 24 threads and on 7 cores).

| # | In the code |
| --- | --- |
| F1′ | `pair_chunk`: one pass of `_pairs` over a chunk, each anchor's first `PAIR_BUFFER` (1024) pairs held in a buffer (int32, at most `PAIR_BUFFER_BYTES`, 16 MB, a chunk) and copied in the order of `todo`; the writing pass of before only for the anchors that found more |
| profiles | `lineprofiles.line_profiles`: the profiles of all wanted lines in one numba kernel (`prange` over the lines), held as numpy arrays (`helpers.Profiles`; one line of it is a `helpers.Profile`) and rounded as `helpers.line_profile` rounds; `line_profile` stays for `profile_of_line` (a profile measured on the map, the lines at tile edges) |

- **F1′, the buffer.** On the 15 captures the anchors with lines found a median of 2-31 pairs each,
  a p99 of 10-577 and at most 1221 (swiss-long). 1024 holds every pair of 99.96 % of swiss-long's
  anchors with lines (99.5 % of its pairs) and of all of them elsewhere; swiss-long's largest chunk
  (496 anchors) takes 4 MB. The 16 MB cap matters from 2048 anchors a chunk (more than about 410 000
  open anchors in one call): a tile of 3 million anchors with a fifth of them open would hold about
  700 pairs per anchor.
- **F1′, the pair search alone** (old and new interleaved in one process, chunk by chunk, median of
  3, `--exclusive`; 23 / 7 threads):

| Capture | before (two passes) | F1′ |
| --- | --- | --- |
| swiss-long | 3.06 / 4.90 s | 2.04 / 3.32 s (-33 / -32 %) |
| Gozo coast | 0.364 / 0.587 | 0.267 / 0.429 (-27 %) |
| R9 | 0.111 / 0.181 | 0.076 / 0.119 (-31 / -34 %) |
| R5 | 0.168 / 0.246 | 0.121 / 0.178 (-28 %) |
| R22 | 0.084 / 0.151 | 0.077 / 0.139 (-8 %) |
| R22 `typical` | 0.031 / 0.051 | 0.030 / 0.047 (-2 / -8 %) |

- **L, left out.** The partners' row, column, elevation, `strong`, `down`, rings and largest ring
  copied into cell order and read by position (the best of three variants) was exact and never
  slower, but only 3-11 % faster than F1′ (swiss-long -8 % on 23 threads and -10 % on 7, the Gozo
  coast -8 / -11 %, R9 and R22 -7 to -8 %), below the 10 % asked for. It would cost 29 B per open
  anchor, and 65 B more while the rings are held twice. To reconsider with F8c, which changes the
  same loop.
- **The profiles.** `helpers.line_profile` returned a dict of Python lists per line (83-129 B per
  point), and `search._lines` called it line by line on one core: R9 (a 5 m circle keeping the
  profile of each of its 85 671 lines) spent 7.0 of its 11.6 s there, and its profiles were about
  0.5 GB of its 820 MB peak. As arrays a point takes 21-30 B, up to 77 B while the profiles are
  computed (tracemalloc, 20 000 lines):

| Lines | dicts of lists, held | arrays, held | arrays, peak |
| --- | ---: | ---: | ---: |
| 40 points, surface and water | 129 B | 30 B | 77 B |
| 40 points, terrain only | 83 B | 21 B | 68 B |
| 101 points, surface and water | 115 B | 27 B | 51 B |

  The memory model is unchanged (`PROFILE_POINT_BYTES` 100, `CIRCLE_PROFILES_BYTES` 500 MB), so the
  same circles keep every profile; it now counts more than they hold.

The whole jobs, wave 2's code against wave 3's in one session (`tools/perf_profile.py`, cached data,
`--exclusive`; a warm-up run of each version first, then the two in turn, alternating which went
first; every run byte for byte the same as the reference runs):

| Job | cores | wall s | CPU s | anchor pairs CPU s | line search CPU s | line profiles wall / CPU s | peak RSS MB |
| --- | --- | ---: | ---: | ---: | ---: | --- | ---: |
| R9 | 24 threads | 11.8 → 5.2 | 21.4 → 16.5 (-23 %) | 3.3 → 2.5 (-24 %) | 5.3 → 4.5 (-15 %) | 7.0 / 7.0 → 0.3 / 2.7 | 818 → 408 |
| R22 | 24 threads | 4.4 → 2.7 | 14.9 → 15.1 (+1 %) | 2.9 → 2.6 (-10 %) | 5.6 → 4.9 (-12 %) | 1.6 / 2.3 → 0.1 / 2.8 | 409 → 289 |
| R22 `typical` | 7 | 4.0 → 2.7 | 6.8 → 5.4 (-21 %) | 0.6 → 0.4 (-33 %) | 1.7 → 1.4 (-18 %) | 1.4 / 1.7 → 0.1 / 0.8 | 344 → 257 |
| Gozo coast | 7 | 72.4 → 66.7 | 106.9 → 101.3 (-5 %) | 14.1 → 10.5 (-26 %) | 19.7 → 15.8 (-20 %) | 0.6 / 0.7 → 0.1 / 0.3 | 2963 → 2717 |
| swiss-long | 24 threads | 62.4 → 51.5 | 173.7 → 147.7 (-15 %) | 69.0 → 48.7 (-29 %) | 99.5 → 80.1 (-19 %) | 2.8 / 2.8 → 0.2 / 2.9 | 1094 → 1219 |
| swiss-long | 7 | 55.6 → 52.3 | 106.5 → 93.3 (-12 %) | 37.1 → 25.5 (-31 %) | 51.8 → 39.6 (-24 %) | 2.3 / 2.3 → 0.2 / 0.9 | 1165 → 1192 |

- **Circles**: the profiles were most of R9's wall time and a third of R22's. R9 11.8 → 5.2 s (-56 %), R22
  4.4 → 2.7 s, R22 `typical` 4.0 → 2.7 s; their peak memory falls by a quarter to a half (R9 818 →
  408 MB, now in step 5, saving the map). On 24 threads the profiles take as much CPU as before,
  spread over the threads (R22 2.3 → 2.8 s); on 7 cores less (1.7 → 0.8 s).
- **The pair search** takes 24-33 % less CPU (R22's 10 %: its anchors find few pairs each, so its
  writing pass was small), the line search 12-24 %, the jobs up to 23 % (R22 on 24 threads the same).
- **Areas**: the Gozo coast and swiss-long take 5-15 % less CPU; their wall time is set by steps 1,
  4 and 5 on one core. The stages whose code did not change differ by up to 15 % between the runs
  (swiss-long's grouping 21.1 and 17.9 s, its saving 22.2 and 19.2 s), and so do these jobs' wall
  times; their peak RSS is within its noise too (swiss-long's, between the bars of step 3, where the
  lines are joined and sorted: 1090-1220 MB over nine runs of both versions; the Gozo coast's, step
  1: 2700-2960 MB).
- **Still open**: F8c; L (above); the middle of lines over 1024 px in an order kinder to the cache;
  `_evaluate` ("checking lines", now about a third of swiss-long's line search CPU). (Wave 4 of round
  3, 2026-11-03: F8c done; L not needed for its mask; the long lines' order and `_evaluate` measured
  and left: "Done, wave 4" of round 3.) Planned next:
  the memory of steps 3 and 4 (the pairs and lines copied where they are joined and sorted),
  `LINE_BYTES` measured again, and F7 (the evaluation stops as soon as the lines are over
  `lines_max` or the memory).

### Done, wave 4 (2026-11-01, branch `lines-memory`)

The memory of steps 3 and 4 (M), the memory model measured again, and F7, one commit each. They
were checked as before: `pytest`, the regression set, the self-check of `analyse`, and byte for
byte (R9, R22, the Gozo coast with `--tile-size 5000` and swiss-long, the last two on 24 threads and
on 7 cores). The `pytest` tests include `test_valid_lines_in_parts_as_before`: it keeps the old end
of step 3 as the reference, and every column and dtype must be equal with parts of 1 to 10 000
pairs and 1 to 200 chunks. `test_evaluation_parts` and `test_early_stop_of_the_evaluation` are new
too.

| # | In the code |
| --- | --- |
| step 3 | `find_valid_lines` evaluates the found pairs straight from the chunks' arrays (`evaluation_parts`: parts of at least `EVAL_PART`, 10 000 pairs, each chunk released once handed out) instead of joining all of them first, then joins the valid lines' parts column by column (`join_tables`) and sorts them in place (`LineTable.reorder`) |
| step 4 | `search.line_coordinates`: `mapping.coordify` writes into the final columns `COORDINATE_PART` (131 072) lines at a time, a tile's core is taken in place, and `covered_metres` gives an array, `COVERED_PART` lines at a time |
| model | `tools/perf_lines_memory.py --call`: the traced heap of steps 3, 4 and 5 per line, from a capture of `tools/perf_line_funnel.py` |
| F7 | `find_valid_lines(check=)` after each evaluated part: `search._early_check` refuses as soon as the lines so far (with those of the tiles done already) are over `lines_max`, or would not fit with the grids into `Plan.memory`; `Limits.lines_early_stop` (`FINDALINE_LIMIT_LINES_EARLY_STOP`, true by default), carried by `Plan.early_stop` also for a user without limits, whose compute slot's budget still applies |

The traced heap per valid line (tracemalloc; "→": before → after, single values unchanged):

| Capture | lines | step 3 peak | step 4: coordinates, core, water | step 4: grouping | step 4: profiles | held | step 5 peak |
| --- | ---: | --- | --- | ---: | ---: | ---: | ---: |
| swiss-long | 1 695 554 | 494 → 190 B | 350 → 234 B | 389 B | 306 B | 276 B | 327 B |
| Gozo coast, its large tile | 252 534 | 504 → 199 B | 553 → 287 B | 439 B | 311 B | 261 B | 459 B |
| R9 | 85 671 | 501 → 196 B | 306 → 305 B | 413 B | 389 B | 294 B | 834 B |

The peak RSS per step (MB, sampled, `tools/perf_profile.py` in one session, before and after in
turn):

| Job | step 3 | step 4 | job |
| --- | --- | --- | --- |
| R9 | 216 → 204 | 374 → 365 | 421 → 419 |
| R22 | 256 → 227 | 323 → 264 | 339 → 277 |
| Gozo coast | 827 → 826 | 867 → 813 | 2828 → 2911 (step 1) |
| Gozo coast, 7 cores | 756 → 742 | 858 → 797 | 2849 → 2804 (step 1) |
| swiss-long | 1087 → 697 | 1066 → 1073 | 1087 → 1073 |
| swiss-long, 7 cores | 1073 → 698 | 1071 → 1067 | 1073 → 1067 |

- **Step 3** holds about 195 B per line instead of 500: swiss-long's step 3 peaks at 697 MB instead
  of about 1080 (its heap 915 → 423 MB). Its job's peak, about 1.07 GB, is now set by step 4's
  grouping and by step 5, whose code did not change.
- **Step 4**'s coordinates keep one table: 234-305 B per line instead of 306-553 (the most on a
  tile, whose core's `take` copied the table). R9's fit into one part, so its number did not move.
  Step 4's peak is now `mapping.group_lines` (389-439 B per line: its cell index holds the cells of
  every line as Python lists of ints).
- **The model**: `LINE_BYTES` stays 500, 14 % over the largest peak (439 B, the Gozo tile's
  grouping); before wave 4, step 3 alone reached 500 B, so the old value had no margin. The found
  pairs need no term of their own: on all 15 captures there are as many as valid lines (at most
  1.0001 times), and a pair waiting for its check takes 16 B. `PROFILE_POINT_BYTES` (100 B, 30 % over
  the measured 77 B) and `CIRCLE_PROFILES_BYTES` are unchanged: the same circles keep every profile.
  R9's step 5 per line is mostly a fixed part of about 40 MiB (about 300 B per line on the larger
  captures).
- **Times** are unchanged within the noise: swiss-long's "checking lines" 1.1 → 1.2 s wall, its step
  4 19.1 s before and after. The jobs are within ±3 %, apart from two runs whose "before" was slow
  (R22: its "checking lines" took 3.7 CPU s).
- **F7**, on the swiss-long capture with `lines_max` 200 000:
  - The search is refused after 210 000 of its 1 695 554 lines were checked (12 %, 0.22 s instead
    of 1.17 s), without building the table of all of them (about 250 MB).
  - The pair search (8-16 s) still runs to its end.
  - The page says "More than 200000 lines found, the limit of this site: the search stopped there."
    Only the command line's text names the number checked so far: it depends on the size of the
    parts.
  - With the switch off, the search is refused once all its lines are checked ("1695554 lines
    found").
- **Still open**:
  - `group_lines`' cell index without Python lists: about 150 B per line less, after which
    `LINE_BYTES` could fall to about 400 B.
  - Step 5: about 300 B per line plus about 40 MiB.
  - F8c, the middle of lines over 1024 px in an order kinder to the cache, `_evaluate`.

### Done, wave 5 (2026-11-01, branches `group-memory` and `save-memory`)

The memory of step 4's grouping (G) and of step 5 and the join of a tiled search (S), one commit
each, checked as before: `pytest`, the regression set, and byte for byte (R9, R22, the Gozo coast
with `--tile-size 5000` and swiss-long, the last two on 24 threads and on 7 cores; 18 runs of the
two branches together, all the same). New tests keep the old code as the reference:
`test_grouping_as_before` (the dict version of `group_lines`, 64 cases: ranks with ties, lines
exactly `distance` apart, flipped lines, lines over obstacles, coordinates up to 5.4e6 m, parts of
7 lines), `test_row_order_in_parts_as_before` (the old lexsort, parts of 1 to 10 000 rows),
`test_join_of_tiles_as_concat` and `test_tiles_without_pixels`.

| # | In the code |
| --- | --- |
| grouping | `mapping.group_lines`: the cell index as arrays (`_cell_index`: one int64 key per line within the box of the first anchors' cells, a stable argsort, the lines of a row of cells found by `searchsorted`) instead of a dict of Python lists, and the greedy loop in numba (`grouping.greedy`, one thread; `GROUP_PART` lines between progress updates; `gather` writes the groups in their final order) |
| rows | `runs.row_order(groups, lo, hi, at)` gives the rows of one part only (`rep_positions`: where each representative stands, 8 B per group) instead of the order of every line (25 B per line held, about 60 B at its lexsort's peak) |
| chunks | `runs.LINES_CHUNK` and `mapping.LINES_CHUNK` 10 000 → 1 000 lines: a chunk's texts take about 4.5 KB per line (the features of lines.geojson alone 1.7 KB, joined and encoded once more) |
| join | `search_lines` joins the tiles with `LineTable.join`, one column at a time, each tile's column released (`concat` held every line twice, which the model did not know) |
| pixels | `search._lines` ends with `LineTable.without_pixels` ("a1"/"a2", 32 B per line, not read after the profiles); new tile files do not hold them, old ones lose them on loading (no migration) |
| model | `LINE_BYTES` 500 → 450 B |

The traced heap per line (tracemalloc, `tools/perf_lines_memory.py`, 746fa2f of the tag
`history/line-kernels` → both branches;
step 3, 181-199 B, and the coordinates, 225-305 B, did not change):

| Capture | lines | lines per group | step 4: grouping | step 4: profiles | held | step 5 peak |
| --- | ---: | ---: | --- | --- | --- | --- |
| swiss-long | 1 695 554 | 158 | 380 → 267 B | 297 → 306 B | 266 → 244 B | 318 → 246 B |
| Gozo coast, its large tile | 252 534 | 158 | 439 → 268 B | 311 B | 261 → 229 B | 459 → 246 B |
| R9 | 85 671 | 22 | 413 → 266 B | 389 B | 294 → 262 B | 834 → 315 B |
| the Gozo coast's 6 tiles (`--tiles`) | 689 150 | 167 | 426 → 266 B (step 4 peak) | | 234 → 202 B | 322 → 208 B |

The join of those 6 tiles peaks at 560 → 319 B per line (the tiles held 335 → 303 B).
swiss-long's values after are about 9 B higher in every mark, its unchanged step 3 too: what the
warm-up leaves behind.

Whole jobs (`tools/perf_profile.py` in one session, before and after in turn; R22's three more
pairs, since one run after had a slow "checking lines", 4.0 CPU s against 0.4-0.7, as runs before
had in wave 4: that stage did not change):

| Job | cores | wall s | CPU s | grouping wall / CPU s | step 4 wall / CPU s | step 5 wall / CPU s | peak RSS MB (step 4 / step 5 / job) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| R9 | 24 threads | 5.1 → 4.5 (-12 %) | 16.0 → 15.7 | 0.5 / 2.5 → 0.0 / 1.1 | 0.8 / 6.4 → 0.3 / 6.1 | 2.9 / 2.9 → 2.9 / 2.9 | 376 / 410 / 410 → 375 / 370 / 375 |
| R22 | 24 threads | 2.7-2.8 → 2.5-2.7 | 14.7-15.4 → 14.4-14.5 | | | | job 280-300 → 270-297 |
| Gozo coast | 24 threads | 64.4 → 58.9 (-9 %) | 156.7 → 149.1 (-5 %) | 7.2 / 13.3 → 0.4 / 5.2 | 10.3 / 40.5 → 3.5 / 31.3 | 7.2 / 7.2 → 7.0 / 7.0 | 815 / 593 / 2722 → 818 / 515 / 2780 |
| Gozo coast | 7 | 70.3 → 65.1 (-7 %) | 103.8 → 97.9 (-6 %) | 8.1 / 10.2 → 0.4 / 1.7 | 11.3 / 19.6 → 3.3 / 10.6 | 7.6 / 7.6 → 7.7 / 7.7 | 804 / 577 / 2753 → 757 / 514 / 2714 |
| swiss-long | 24 threads | 56.0 → 34.2 (-39 %) | 155.6 → 135.4 (-13 %) | 20.9 / 22.7 → 0.9 / 2.9 | 22.9 / 39.2 → 2.7 / 18.5 | 20.9 / 20.9 → 19.1 / 18.8 | 1069 / 1037 / 1069 → 906 / 908 / 908 |
| swiss-long | 7 | 52.6 → 34.7 (-34 %) | 93.4 → 76.4 (-18 %) | 17.8 / 18.2 → 0.8 / 1.4 | 19.8 / 24.2 → 2.7 / 7.3 | 18.8 / 18.6 → 18.0 / 17.8 | 1067 / 1010 / 1067 → 908 / 887 / 908 |

- **The grouping** is 20-25 times faster (`group_lines` alone, warm: swiss-long 17.7 → 0.75 s,
  the Gozo tile 1.4 → 0.06 s, R9 0.5 → 0.03 s) and its own peak is 33-43 B per line instead of
  155-214. Loading its kernels takes about 21 MiB once per process (numba itself is loaded by the
  line search). swiss-long's job takes a third less time, and the Gozo coast's 7-9 % less.
- **Step 5** adds about 5 MiB above the lines it saves (`save_results`; `save_map` about 3 MiB),
  whatever their number; before it was 44-83 MiB and 18-19 MiB. It is also a little faster.
- **The join** of a tiled search holds at most one column twice (16 B per line) instead of every
  line.
- **The peaks**: swiss-long's job 1067-1069 → 906-908 MB, now steps 4 and 5 alike; R9's 410 →
  375 MB; the Gozo coast's is step 1's grids (about 2.7-2.8 GB), unchanged.
- **The model**: `LINE_BYTES` 500 → 450 B, 16 % over the largest peak (R9's profiles, 389 B) and
  about 40 % over the larger searches' (311-319 B). R9's groups are small (22 lines each), so its
  representatives' profiles weigh more per line. They are counted within `LINE_BYTES`, so a search
  of much smaller groups would hold more than the model says. The largest public search now needs
  3.6 + 0.68 = 4.28 GB (4.35 GB with 500 B): three of the VPS's compute slots still fit it (5.6 GB
  each), four still do not (4.2 GB each; `test_memory_of_compute_slots`).
- `tools/perf_lines_memory.py --tiles` now warms the grouping up before measuring. Without the
  warm-up, numba's import added 58 B per line on the Gozo tiles. Tile files written since this
  wave have no pixel columns, so for them it measures only the join.
- **Still open**:
  - The representatives' profiles counted apart from `LINE_BYTES`: their points are known after
    the grouping, so they could be checked as a circle's every profile is (`profile_points`).
  - F8c, the middle of lines over 1024 px in an order kinder to the cache, and `_evaluate`.

### What the server collects

Per job, since migration 16 (docs/monitoring.md, F19): the CPU seconds of every step, the seconds
and CPU seconds of the line search's stages and its funnel (`job_steps`, `job_stages`,
`job_funnel`), read by `tools/job_stats.py` (also on the VPS host) by model, resolution, longest
line, circle or area and preset. It does not tune the order: the best variant follows from the
terrain and the parameters, not from who asks, and the results are the same in any order. It
answers which kinds of searches use the site's CPU (the presets of the form or long lines at 1 m),
so it says which of the changes above to make first, whether `max_length_max`, `anchors_max` and
`compute_seconds` fit the cost, and which classes the local measurements should cover.

## Round 3 (2026-11-02): from the click to the saved lines

The question: what does a user of the web app wait for, from "Search" to the saved lines, and where
are the computing time and the peak memory now, after the two rounds above? Measured from the code,
the public site's `jobs.sqlite` (read on 2026-11-02: 9 finished jobs since 2026-10-29) and the
baseline runs below. The plan with the decisions is the user's plan file of 2026-11-02; the order:
stage 1 the time outside the computing, stage 2 the memory of step 1 and the tile size, stage 3 the
single-core parts of steps 2 to 5, stage 4 the changes that may change results.

### What the server showed

`tools/job_stats.py --phases` on the VPS's `jobs.sqlite` (whole seconds; the worker ran with 7 cores,
18 GiB, 3 compute and 2 download slots since 2026-11-02 07:22, with 1 + 1 slots and 8 GB before):

| Job (2026) | res | km² | download s | wait for a compute slot s | compute s | of it orthophoto | steps 1 / 2 / 3 / 4 / 5 | tiles |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- | --- |
| 11-01 23:25, sag area ≤ 1000 m | 1 | 14.96 | 3 | 0 | 186 | 85 | 10 / 29 / 35 / 16 / 9 | 4 of 3702² px |
| 11-02 01:16, `long` area, 2.07 M lines | 1 | 9.0 | 2 | 1 | 222 | 7 | 6 / 31 / 29 / 35 / 112 | 2 of 3568 × 3703 px |
| 11-02 02:07, 30 m circle `typical`, 4 lines | 30 | 0.64 | 4 | 0 | 48 | – | 1 / 14 / 14 / 14 / 2 | 1 |
| 11-02 07:19, `typical` area, 970 lines | 1 | 0.21 | 18 | 173 | 196 | 134 | 6 / 14 / 19 / 15 / 5 | 1 |
| 11-02 07:23, circle ≤ 400 m, 896 lines | 1 | 3.14 | 6 | 0 | 150 | 133 | 3 / 3 / 3 / 0 / 4 | 1 |

- **The orthophoto** is downloaded inside step 5, before the map is saved and before the job is
  "done", in the compute phase's process, which holds a compute slot meanwhile (`search.save_run`,
  `jobs.ortho_confirm` with the public `ortho_minutes` 10): 85-134 s of jobs that computed for
  15-60 s (median 109 s, 56 % of the compute phase of these jobs). 934-1416 tiles took 2m13s each
  time (0.1 s a tile with 4 threads; `ORTHO_SECONDS_PER_TILE` 0.3 overstates it 3 times, so the 10
  minute limit admits about 2 000 tiles, about 3.3 real minutes). Locally the worker answers yes to
  every question, so a circle downloads the detail strips of all its groups before "done".
- **A cold numba cache** after every restart of the worker's container (`NUMBA_CACHE_DIR` is a
  tmpfs there, by design): the first job after the restart of 07:22, a 30 m circle with 149
  anchors and 4 lines, took 48 s, steps 2, 3 and 4 about 14 s each: the compilation of the kernels
  of the line search, the profiles and the grouping (about 40 s on the VPS's cores).
- **The waits for a slot** were 0-1 s but for the job of 07:19 (173 s: the worker was being restarted).
  The compute phase outside its steps (the process's start, the imports, planning) is 1.4-3 s.
- **Step 5** took 112 s for 2.07 million lines (half of that job's compute phase).

### The tiles of an area on the public site

`search.tile_core_size` sizes a tile's core from the memory a compute slot has:
`side_px = sqrt(budget × TILE_MEMORY_SHARE (0.25) / PIXEL_BYTES (100))`, the core is the side less
twice the overlap (`_overlap` = `--max-length` + `_margin` (300 m: the prominence span) + 2 px on
each side), in steps of 500 m, at least 500 m. The VPS's slot is (18 GiB − 3.6 GB of the quick
lane's largest grid − 2 × 512 MiB of the download slots) / 3 = 4.89 GB, so 3 495 px of side:

| Lines up to | overlap | core at 1 m | tile | pixels per pixel of the core |
| ---: | ---: | ---: | ---: | ---: |
| 150 m (`typical`) | 452 m | 2 500 m | 3 404² = 11.6 Mpx | 1.85 |
| 400 m (`long`) | 702 m | 2 000 m | 3 404² = 11.6 Mpx | 2.9 |
| 1 000 m (the default) | 1 302 m | **500 m** | 3 104² = 9.6 Mpx | **38.5** |
| 2 000 m (the public maximum then; 3 000 m since 2026-12-14) | 2 302 m | 500 m | 5 104² = 26 Mpx | **104** |

Steps 1 and 2 run on every pixel of a tile, so at the default 1 000 m a 1 m area costs about 38
times its own pixels there; the jobs above show it as "anchor prominence and drop" of 13-60 s. The
measurements of the rounds before (the Gozo coast with `--tile-size 5000`: 7 604² px for 5 000 m
cores, 2.3 pixels per core pixel) did not show this. `tools/perf_profile.py --memory 4886000000`
now sizes the tiles as the VPS does.

### The memory of step 1

Counted from the code (the agent's audit of 2026-11-02; N the tile's pixels, "M" a memory-mapped
grid of `work/`, "R" an array in RAM) the peak of a job is `sources.filling._fill` of the surface
pair of the gap filling: about 41 B per pixel on Linux (45 on Windows, where numpy elides no
temporaries): 16 M (`nmt`, `nmpt`, `gap_nmpt`, `wbm` as float32 for a category of 0-3), 5 R held
from outside without a later use at that moment (the area mask, `sea`, `sea_zone`, `filled`,
`gaps`), 20-24 R of `_fill`'s own (`gy`/`gx` alive to the end though used only for `flat`, `flat`,
`both`, the labels, the dilation, `near`, the partition copy of `np.median`). The 65-85 B of
section 4 were measured before the median of the ring pixels; a job's peak of 2.7-2.9 GB on a
58 Mpx tile is 47-50 B per pixel with the imports. `PIXEL_BYTES` 100 therefore has room: stage 2
cuts the temporaries and the held arrays (the same values), measures again and resizes the tiles.

### How it was measured

- `tools/perf_profile.py --memory BYTES`: the tiles sized from a compute slot's budget; and the
  new Compute bars of step 1 (the gap filling's slopes, rings and medians as parts of one bar, the
  sea mask, the shore zone, the area and surface coverage, the border gaps), listed per part, so
  "Step 1: (between bars)" is gone from its tables.
- `tools/job_stats.py --phases`: the waits for a slot, the phases, the seconds outside the steps,
  the orthophoto and the tiles, from `jobs.sqlite` (also on the VPS host).

### Baseline (before stage 1)

`tools/perf_profile.py` on this PC, cached data, `--ortho never`, `--exclusive`; "24" all threads,
"7" `--cores 7` (one thread per core, as the VPS's worker); wall seconds per step (step 1 with its new
bars summed), the peak RSS of the job. The numba cache was warm (two runs before).

| Job | lines / spots | wall 24 / 7 | start | step 1 | step 2 | step 3 | step 4 | step 5 | peak RSS |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| R9 Montserrat (5 m circle, every profile kept) | 85 671 / 3 972 | 4.6 / 4.8 | 0.8 | 0.2 | 0.2 | 0.1 | 0.4 | **2.7** | 372 MB |
| R40 Preikestolen (1 m circle) | 125 054 / 417 | 4.6 / 4.6 | 0.8 | 1.4 | 0.5 | 0.5 | 0.2 | 1.3 | 339 MB |
| R44 Adršpach (2 m circle) | 37 687 / 1 976 | 4.0 / 4.0 | 0.9 | 0.7 | 0.3 | 0.2 | 0.3 | 1.5 | 323 MB |
| R16 Gozo north coast (sag, 2 m, 11 tiles of 800 m) | 25 906 / 657 | 45.6 / 44.4 | 1.0 | 13.5 | 1.2 | **28.7** (the sag table: 11 × 2.4 s) | 0.8 | 0.2 | 334 MB |
| swiss-long (1 m circle of 2 km, lines of 150-2 500 m) | 1 695 554 / 10 701 | 36.6 / 33.9 | 1.0 | 7.0 | 2.1 | 6.5 / 5.3 | 2.8 | **17.7** | 967 MB |
| Gozo coast, `--tile-size 5000` (6 tiles, the largest 7 604 × 6 602 px) | 689 150 / 4 131 | 72.1 / 73.0 | 1.3 | **50.8** | 7.7 | 1.7 / 3.4 | 3.5 | 6.9 | 2 487 MB |
| Gozo coast, the VPS's tiles (`--memory 4886000000`: 138 tiles of 3 104 × 2 102 px) | 689 150 / 4 131 | – / **436** | 0.5 | **349** | 54 | 8.5 | 12.5 | 11.7 | 753 MB |

- **Step 1 is 70 % of an area's job** with 5 km tiles and 80 % with the VPS's: the mosaics (terrain,
  surface, water mask, the gap fill's) 20 s of the 51, the gap filling's slopes, rings and medians
  15 s, the sea and lakes 5.6 s (its lake levels 4.3), the sea mask 2.4, the rest between bars 5.0
  (the NaN fills, `isnan`, saving the masks). Every one of them runs on one core.
- **The VPS's tiles cost 6 times the 5 km tiles** on the same area (436 against 73 s): 138 tiles of
  6.5 Mpx (898 Mpx in all for an area of 9.65 km², 93 pixels per pixel of the area, against 6 tiles
  of 41.7 Mpx = 250 Mpx with 5 km cores), and per tile fixed costs: the sea mask reads the world water
  polygons for every tile (85 s: `geopandas.read_file(bbox)` 0.6 s a tile), the mosaics open the same
  files again (28 s "stitching terrain"), the area mask (6.6 s), the surface coverage (8.4 s).
  "Anchor prominence and drop" 26 s and "finding anchors" 13 s follow the pixels too.
- **The sag table** (`sag.EnvelopeTable`, 82 lengths) is built for every tile of a sag area: 28.7 s
  of R16's 45.6 (`_sag_table` with `lru_cache` exists for `profile_of_line` and is not used here).
- **Step 5** is 48 % of swiss-long (17.7 s for 1.7 million lines: `lines.csv` + `lines.geojson` 9.1 s,
  `data.js` + `lines.js` 8.6 s) and 58 % of R9 (2.7 s, the profile of every line in `data.js`).
- **The peak**: the Gozo coast's 2 487 MB at the surface pair's medians of the gap filling (the largest
  tile 50.2 Mpx: about 49 B per pixel with the imports, 46 without), as counted above; swiss-long's
  967 MB at step 4's profiles; R9's at step 5.
- "Profiles at tile edges" took no measurable time on either Gozo run (0.0 s): not a target.
- The start (imports and planning) is 0.8-1.3 s on this PC in every run; the worker adds it twice.

### Done, wave 1 (stage 1: the time outside the computing; every result byte for byte)

Branch `perf-round3`, the agents' branches `perf-r3-ortho` (A: 1a, 1h), `perf-r3-worker` (B: 1b, 1d, 1e),
`perf-r3-index` (C: 1c); 1f by hand.

- **1a, the orthophoto after "done"** (A): Until now the compute phase selected and downloaded the orthophoto
  tiles inside step 5, before the map was saved and the job set "done", in the process the scheduler
  counted as an occupied compute slot (on the VPS 85-134 s per job against 15-60 s of computing;
  locally a circle downloads the detail strips of all its groups). Now `search.save_run` saves the run
  and the map and returns; the orthophoto is a step of its own (`search.orthophoto_lines`,
  `search.download_orthophoto`: the same selection rules, question and download), which the CLI
  runs right after `save_run` and the worker after "done" (`jobs.run_phase`: `save_run` → `add_run`
  → statistics → "done" → the lines released → `_orthophoto_after`). The map names the cache folder
  as before and loads a tile online until it is there, so the result is shown while the tiles
  arrive. `Scheduler._occupied` no longer counts a compute process whose job is done, so the next
  job starts beside it; the phase's time limit still ends such a process (the download only: the
  job's status is guarded by `when`), `stop()` kills it like the others, and it holds its imports
  only (the lines are released first), so `slot_memory` reserves nothing for it. Errors of the step
  never touch the job or its run (a warning event, a line on stderr). The orthophoto's seconds still
  land in `job_steps` (its row written after "done"; `tools/job_stats.py --phases` leaves that row
  out of `outside_steps`). Measured on the dev PC with the worker's `Scheduler` (R15's circle at 1 m
  with `--ortho-detail 2`: 87 tiles of Malta's WMS; the base commit against 1a, a scratch cache for
  the tiles, the elevation data cached): time to "done" 18.7 → 6.5 s, the compute phase 17.0 → 4.0 s;
  the orthophoto itself (now after "done") 11.7 → 1.7 s for the same tiles, thanks to 1h's keep-alive
  sessions. With a cold numba cache the same "before" job took 42.7 s to "done" (about 8 s of
  compilation in each of steps 2-4): what 1b removes.
- **1h, the orthophoto's tiles** (A): `orthophoto.tiles_to_cache` tested every tile of the union's
  bounding box at zooms 17-21 against the union of the strips: on a long coast most of that box is
  empty (50 strips spread over 15 km: 0.6 M `prepared.intersects` tests, 72 s). Each strip is now
  tested within its own bounding box, vectorised with shapely 2 (`_tiles_in`: `shapely.box` and
  `shapely.intersects` on the prepared shape, the same float operations per tile), and the set joins
  the strips' tiles: the same tiles in every case (`tests/test_offline.py::test_orthophoto_tiles_per_strip`
  keeps the old code as the reference), 0.03 s for those 50 strips; 60 clustered strips 0.17 →
  0.05 s. Each download thread keeps one `requests.Session` (`net.session`, keep-alive): 87 tiles
  of Malta's WMS 11.7 → 1.7 s. `cache.record_many` still hashes the tiles it records (the sha256
  keeps `fetched_at` for an unchanged file in `cache update`; milliseconds for a run's tiles).
- **1b, the numba warm-up** (B). The public worker's numba cache is a tmpfs, so the first job after
  each start of the container compiled every kernel (about 40 s on the VPS). `warmup.py` now runs
  synthetic searches in a process of its own at the worker's start (`Scheduler(warm_up=True)`:
  `findaline.py worker` and `web`; `FINDALINE_WARM_UP=0` turns it off), while jobs are already
  claimed. The searches cover every combination that gives the kernels other argument types, found
  by comparing numba's cache index after the warm-up with the index after real searches: a surface
  model or none, the water and gap masks memory-mapped or none, a tile's core, `pair_chunk`'s second
  pass, parts of one and of several anchors, thinned profiles and the sag estimator's int default.
  On the dev PC: cold 37 s, from numba's cache 3-5 s; afterwards the Żabi Koń clip's search compiles
  nothing (`tests/test_public.py::test_numba_warm_up`). The VPS's first job after a deploy: to be
  read from `job_stats.py --phases`.
- **1d, the download phase** (B). `search.py` imports the kernels' modules inside steps 2-4, so the
  download phase and the quick lane never load numba and llvmlite: on Windows an R13 download-phase
  process takes 112 MiB instead of 133 MiB (RSS after the phase) and imports in 0.75 s instead of
  0.95 s. `DOWNLOAD_PROCESS_BYTES` stays at 512 MiB: the download itself peaks at 240-400 MiB, so the
  plan's 256 MiB would be too little. `cache.due_many` answers a layer's tiles on one SQLite
  connection: 2 000 tiles in 0.055 s instead of 3.98 s (`due()` of one file opens one connection
  instead of two). The coastline's theme tiles are fetched in a thread alongside the tiles' pool,
  and the layers' estimates are listed at once (`sources.layer.estimate_layers`, which
  `estimate_search` uses).
- **1e, the runs list** (B). `runs.write_index` (`runs.js`, `index.html`) is rewritten after each run
  of the command line and the local app only (`Plan.index_runs`); the public worker skips it:
  nothing on the site reads those files, and the work grew with the site's runs. A run installs the
  viewer once instead of twice.
- **1c, the geoportal sheet index in parallel** (C). A new Polish area asked geoportal's WFS sheet
  index one request at a time: a GetCapabilities per layer and process, then one GetFeature per year
  layer (9 for the NMT, 8 for the NMPT) per 0.25° tile, each on a new HTTPS connection, with the NMT
  and the NMPT one after the other in `estimate_search`. Now `WfsSheets` sends a tile's year layers
  4 at a time on a keep-alive session per thread (`net.session()`), each under a slot of the host
  (`HOST_SLOTS_OF["mapy.geoportal.gov.pl"] = 4`, a courtesy cap: GUGiK publishes no limits),
  `NewestPerSheet` asks the tiles of a grid 4 at a time, and the year layers are kept on disk for
  30 days (`<top>/sheet-index/<prefix>.capabilities.json`: a new year layer is seen within a month).
  The answers are read in the old order, so the index JSON is byte for byte the same; the requests
  and bytes are unchanged. Measured on an empty cache (only `osm/` copied), `estimate_search` against
  the live service, 2026-11-02:

  | Area | Before | After |
  | --- | ---: | ---: |
  | R13, Kasprowy Wierch, r 500 m (one 0.25° tile, 19 requests) | 6.8 s | 2.0 s |
  | 50.0° N 20.0° E, r 3 km (four tiles, 70 requests, 10 MB) | 24.2-24.9 s | 3.5-3.8 s |

  The summed request time fell from 23-24 s to 12-13 s for the four tiles: keep-alive saves the
  handshakes, the rest is the overlap. The sheet downloads themselves (section 2) are unchanged.
- **1f, the sag table once per process.** `_lines` takes the envelope table of a sag search from
  `_sag_table` (by rigging and the lengths; at most `SAG_TABLES_MAX` kept) instead of building a new
  `sag.EnvelopeTable` for every tile, and a tile just computed is not read back from its gzip file
  (`found.without_pixels()`, what loading gives). R16 (11 tiles): 45.6 s → 21.7 s, the same files.
- **1g, the place name in the download phase.** `download_data` asks Nominatim for a circle's or a
  drawn area's place (`_run_name`) in a thread alongside the tiles' pool: the answers land in
  `osm`'s cache, where step 5 (or the run folder of a tiled area) finds them without the 1-3 s in
  Nominatim's queue (more when it is busy). The CLI is unchanged; the worker's Nominatim quota
  counts the lookups as before, in the other phase.
- **Checks.** Full offline `pytest`, `tests/regression.py` (R1, R9, R13, R14, R15, R16, R18) on cached data: every checksum and
  the open and checked counts unchanged.

### Done, wave 2 (stage 2: the memory of step 1 and the size of the tiles; every result byte for byte)

Branch `perf-r3-step1` (agent D: 2b, 2a bis, 2a, 2d; 2c by hand). Measured on this PC with
`tools/perf_profile.py --cores 7` under the exclusive lock, cached data, the code of each commit
exported; the wall times vary by ±10 s between identical runs (medians given), the peaks were stable.

- **2b, `near()` in two passes.** The shore zone and the lakes' shores were n = ceil(metres / res)
  iterations of a 3 × 3 dilation; now a running maximum along the columns, then the rows
  (`scipy.ndimage.maximum_filter1d`, size 2n + 1, 0 beyond the grid): the same Chebyshev ball for
  any n (`tests/test_units.py::test_near_matches_the_dilation`: random, edge, empty and full masks,
  n 1-50). On a 7 600² grid: 0.26 s at 2 B per pixel, against 0.31-0.41 s for the dilation and
  0.33-0.45 s at 13 B per pixel for `distance_transform_cdt` (the contract's first idea, which
  also gives -1 everywhere for an empty mask).
- **2a bis, the world water polygons once per search.** `coast.sea_mask` read the world file
  (`read_file(bbox)`, `to_crs`) for every tile. Now `coast._world_water` reads it once for the
  whole search's grid (`Plan.search_grid`, the `extent` of a tile) and each tile rasterizes the
  polygons whose box reaches it: the same pixels (all 138 VPS tiles of the Gozo coast compared).
  Inside `sea_mask` 0.05 s a tile instead of 0.375; the stage on the VPS's tiles 83 → 31-33 s.
  The coastline mode of Overpass and the extracts (0.06 s a tile) was left as it was.
- **2a, the temporaries and held arrays of step 1.** `_fill` computes the slope in place in one
  gradient and releases both gradients after the flat mask; the median of the overall offset
  partitions its temporary; the ring of labels is multiplied in place. `fill_gaps` releases the
  terrain pair's grid before the surface pair's mosaic; `fill_from_neighbours` computes the border
  gaps again only after a neighbour's `fill_gaps` ran. The mosaics read each window once
  (`_read_band`, `_clean(copy=False)`) and put it in place (`np.copyto`). The water body mask is
  uint8 with `mosaic.NODATA` 255 (reprojected in float32 as before: GDAL's warper chunks a window
  by its bytes per pixel, so a uint8 warp might pick another nearest pixel at a chunk edge).
  `prepare_data` computes the area mask once per grid (`Data.mask`, also step 2's) and releases
  the sea mask and the water body mask after their last use. The code of before is kept in
  `test_gap_fill_as_before` and `test_mosaics_as_before`.
- **2d, the disk estimate.** `search.work_bytes` counts what `prepare_data` writes: float32 the
  terrain, the surface, the obstacles, a slope file and each fallback's terrain and surface; uint8
  the water body mask; boolean the water, filled and joined masks. About 23 B per pixel instead
  of 4 per layer (`tests/test_offline.py::test_work_estimate_counts_the_grids_written` compares
  it with the files of a search).

| Job | wall before → after | step 1 | step 1's peak RSS | B per pixel of step 1 (the largest tile, 7 604 × 6 602 = 50.2 Mpx, the start's 135 MB taken off) |
| --- | ---: | ---: | ---: | ---: |
| Gozo coast, `--tile-size 5000` (5 runs before, 2 after) | 62-85 (76) → 60-68 s | 41-63 (55) → 38-46 (42) s | 2 387-2 552 (2 530) → 1 704-1 805 MB | **47.7 → 32.3** |
| the same with `--tracemalloc` | 138 → 131 s | 41.0 → 37.5 s | 2 533 → 1 977 MB (traced heap 1 673 → 1 344 MB) | heap only: 33.3 → 26.8 |
| Gozo coast, the VPS's tiles (`--memory 4886000000`, 138 tiles) | 409 → 351 (2a bis) → 347 s | 332 → 275 → 275 s | 767 → 761 → 680 MB | – |
| R16 (3 runs before, 2 after) | 19.3-21.4 → 15.1-16.9 s | 13.4-15.2 → 9.7-10.4 s | 327-337 → 291-307 MB | – |
| R9 | 4.6 → 4.6 s | 0.2 → 0.2 s | 373 → 369 MB | – |

- The peak of step 1 is still at the surface pair's medians of the gap filling (1 805 MB); the
  rings part fell from 2 266 to 1 553 MB, "(between bars)" from 1 562 to 1 077 MB. The 25-30 B
  the plan hoped for was not reached: the rest is the memory-mapped grids read so far (16 B)
  and `_fill`'s labels and ring (int32).
- Byte for byte: `lines.csv`, `lines.geojson` (up to its "findaline" part), `data.js` and
  `lines.js` (from their "lines") of R9, R16 and the Gozo coast with 5 km tiles and with the
  VPS's tiles; every grid of step 1 per tile of R9, R16 and the Gozo coast 5 km by sha256 (nmt,
  nmpt, obstacles, wbm, water, filled, gap_nmt, gap_nmpt, the sea mask, every `near()` and the
  area mask); the world-file sea masks of all 138 VPS tiles read once against read per tile;
  `tests/regression.py` R1 R2 R4 R9 R13 R14 R15 R16 R18 on cached data, every checksum and the
  open and checked counts unchanged.

#### 2c: the memory model and the tiles (by hand, after the measurements)

- `PIXEL_BYTES` 100 → **50**: step 1 peaks at 32 B per pixel on Windows (above) and at 38 where
  a neighbour's data fills a border first (a Tatras circle at 1 m, 49.188° N 20.06° E, r 3 km:
  6 601² = 43.6 Mpx, 49 % from geoportal.gov.pl and 24 km² joined from Slovakia's DMR 5.0:
  1 785 MB at the surface medians of that border fill, the highest measured: the neighbour's
  windowed grids over half the grid); step 2 at 25 with dense anchors: swiss-long (21.2 Mpx,
  522 000 anchors, 2.5 % of the pixels: the prominence and drop at 670 MB over the start's 140)
  and the Tatras (2.65 million anchors, 6.1 %: 1 192 MB, 24.7 B per pixel); step 3 at 16 (the
  Tatras: 815 MB). The quick lane's reserve of a compute slot's budget (`slot_memory`: a grid of
  `MAX_MEASURED_PX`² at `PIXEL_BYTES`) falls from 3.6 to 1.8 GB, so the VPS's three slots get
  about 5.5 GB each instead of 4.89.
- `TILE_MEMORY_SHARE` 0.25 → **0.5**: the grids of a tile may take half the budget (the lines
  the rest; a search over it is refused by `_check_lines`, early with F7).
- `TILE_PX_MAX` (new): a tile has at most this many pixels with its overlap, whatever the
  memory; a PC with much memory would otherwise take one tile of hundreds of Mpx (this PC: 280
  Mpx, 9 GB of grids) to save little work: the overlap's share of a tile falls slowly once the
  core is a few overlaps wide. A site's `grid_mpx_max` below it applies as before, `--tile-size`
  too. Merged at 64 Mpx (about 2 GB of grids); the user chose **100 Mpx** (3.2 GB) on 2026-11-03,
  and raised the public `grid_mpx_max` from 36 to **64 Mpx** at once (3.2 GB of grids at
  `PIXEL_BYTES` and `LINES_MAX` × 450 B = 0.7 GB of lines in a slot of about 6 GB). A cap on the
  core's overlaps (the plan's "4 overlaps") was tried first and dropped: it cut the cores of
  short lines (`typical` 5 000 → 1 500 m) where the memory allows large ones. With these, at 1 m:

| Lines up to | overlap | VPS before: core, pixels per pixel of the core | VPS after (64 Mpx; 36 Mpx would give) | this PC after (100 Mpx; before: about 70 Mpx tiles) |
| ---: | ---: | ---: | ---: | ---: |
| 150 m (`typical`) | 452 m | 2 500 m, 1.85 | 6 500 m, 1.30 (5 000 m, 1.39) | 9 000 m, 1.21 |
| 400 m (`long`) | 702 m | 2 000 m, 2.9 | 6 000 m, 1.52 (4 500 m, 1.72) | 8 500 m, 1.36 |
| 1 000 m (the default) | 1 302 m | 500 m, **38.5** | **4 500 m, 2.5** (3 000 m, 3.5) | 7 000 m, 1.9 |
| 2 000 m (the public maximum then; 3 000 m since 2026-12-14) | 2 302 m | 500 m, **104** | 2 500 m, 8.1 (1 000 m, 31) | 5 000 m, 3.7 |

- The Gozo coast with 3 000 m cores (`--memory 3140000000`, what the VPS would get for the
  default lines with the site's 36 Mpx) against its 500 m cores (138 tiles, 347 s after 2a): 17 tiles of at most 5 104² px (26 Mpx) in 96.5 s (step 1 67.5 s, step 2 13.5 s), the peak 1 115 MB: 3.6 times faster than the 500 m cores (347 s: step 1 275 s, step 2 48.5 s; 680 MB) and 1.6 times slower than this PC's 5 km cores (60 s, 1 704 MB).
- A circle of the public maximum radius (3 500 m) at 1 m is 7 601² = 57.8 Mpx with the margin:
  allowed with 64 Mpx, refused before (a coarser resolution was needed).
- `tests/test_units.py::test_tile_at_most_tile_px_max` and the cgroup test (the tiles follow the
  container's memory up to the cap), `tests/test_public.py::test_memory_of_compute_slots` (the
  budget per slot, the warning when the largest public search does not fit).

### Done, wave 3 (stage 3: the one-core parts of steps 2-5; every result byte for byte)

Branch `perf-r3-wave3`: the merges of `perf-r3-step2` (agent F: 3a, 3e), `perf-r3-step5` (agent G:
3b) and `perf-r3-step34` (agent H: 3c, 3d), all from a432d15. Each agent measured on this PC with
`tools/perf_profile.py` under the exclusive lock, cached data, the code of a432d15 exported as the
base, base and new interleaved, numba warm. The wall of a whole run moves by ±10 s between
identical runs on this busy PC; the stages are what counts.

- **3a, step 2** (F). Step 2 of `_lines` is `_anchors(plan, data, quiet)` → `Anchors(anchors,
  prominence, drop, strong)`, the shape the branch `country-precompute` shares (None for a tile
  without anchors; the same `SearchError`s otherwise). The seams of filled gaps and a neighbour's
  data are tested at the anchors only (`search.at_seams`: nine gathers at the anchors instead of
  scipy's 3 × 3 dilation and erosion over the whole grid, with the outside of the grid as no gap;
  `test_seams_as_before` keeps the old expression on 30 shapes with edge, corner, empty and full
  masks). `helpers.find_significant_slopes` runs its blocks (256 rows now, 512 before) on a thread
  pool of `line_threads` (numpy releases the GIL; the slope in place, about 3 float32 copies of a
  block in flight per thread) and joins the anchors in the blocks' order, exactly the one pass's
  row-major order (`test_significant_slopes_as_before`: block sizes 1-2000, 1-8 threads, NaN, a
  slope raster; numpy 2.5.4's float32 `hypot`/`arctan`/`degrees` give the same values for any
  slice offset and in place). `terrain.prominence` skips its lexsort when the anchors come
  row-major (0.24 s at the Tatras' 2.65 million anchors). On the Gozo coast with 5 km tiles step 2
  fell 7.7-8.2 → 3.8-4.1 s (finding anchors 2.4 → 0.5 s, the seams 1.8 → 0 s) and the peak by
  50-130 MB (the two full-grid seam masks are gone).
- **The prominence's sort and union-find** were measured and left as they are. On the Gozo coast
  (6 tiles, 52 M window pixels): the window 0.3 s, the argsort 0.9 s, the union-find 2.0 s, the
  drop 0.35 s; under 0.2 s each on R40 and R41. The sort is 1.5 % of the job; the union of the
  windows is one 8-connected component per tile (two on two tiles, the largest holding 89-93 %),
  so a union-find per component would have nothing to run in parallel.
- **3e, the mosaics' decoding** (F). `build_mosaic` opens the cached files with `GDAL_NUM_THREADS`
  = `WARP_THREADS` (GDAL reads it when a file is opened), so their DEFLATE blocks decode on several
  threads: 60 of Malta's 2 000 px tiles 3.6-3.9 → 1.2 s on 7 threads, FABDEM's 36 tiles 6.8-7.1 →
  2.4 s (the arrays' hashes equal). The Gozo coast's mosaics 15.6-15.8 → 12.2-12.7 s on 7 cores
  (the terrain's stitching 3.3-4.6 → 1.6-2.3 s; the surface and gap-fill mosaics are mostly the
  reprojection, threaded already). Remote reads keep one thread (`net._gdal_http`).

| Job (F) | cores | wall before → after | step 1 | all mosaics | finding anchors | seams | prominence and drop | step 2 | peak RSS MB |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Gozo coast, `--tile-size 5000` | 7 | 68.7-71.4 → 61.8-63.3 | 47.5-48.6 → 43.3-45.8 | 15.6-15.8 → 12.2-12.7 | 2.4 → **0.5** | 1.7-1.8 → **0.0** | 3.6-4.0 → 3.5-3.6 | **7.7-8.2 → 4.0-4.1** | 1 784-1 850 → 1 705-1 720 |
| Gozo coast, `--tile-size 5000` | all (24) | 69.4-70.5 → 59.4-63.6 | 47.3-48.9 → 43.0-46.3 | 14.0-17.7 → 13.4-13.8 | 2.4-2.6 → 0.5-0.6 | 1.9 → 0.0 | 3.6 → 3.3-3.5 | 7.9-8.1 → 3.8-4.1 | 1 790-1 871 → 1 753-1 761 |
| R41 | 7 | 6.1-8.1 → 5.8-6.6 | 2.5-3.2 → 2.3-3.2 | 0.6-1.2 → 0.5-0.9 | 0.1 → 0.0 | 0.0-0.1 → 0.0 | 0.5-0.7 → 0.5 | 0.6-0.9 → 0.5 | 371-390 → 358-374 |
| R40 | 7 | 4.4-4.9 → 4.2-4.5 | 1.2-1.4 → 1.0 | 0.3-0.4 → 0.1 | 0.0 | 0.0 | 0.4 | 0.4 | 316-332 → 311-313 |

- **3b, step 5 in processes of its own** (G). The texts of `lines.csv`, `lines.geojson`,
  `data.js` and `lines.js` were built on one core (18-20 s of swiss-long's 37 on this PC, 112 s
  for 2.07 million lines on the VPS). A run of `saving.MIN_LINES` (100 000) lines or more hands
  its lines to children when the line search has 2 or more threads (`saving.processes`: 2 and 3
  threads two children, the results' files apart from the map's; 4 or more four, one per file).
  `saving.hand_over` writes the columns of the `LineTable`, the groups' arrays and the arrays of
  every `helpers.Profiles` batch the profiles come from as `.npy` in the search's work folder,
  plus run.json's values, the dict profiles of tile edges and the scripts' heads
  (`mapping.map_heads`) as JSON; each child (`python saving.py <folder> <run> <files>`, a plain
  subprocess: the worker's phase process is daemonic and may not start multiprocessing's) maps
  them and runs the same writing functions (`runs.save_results(files=)`,
  `mapping.write_map_scripts`), so every file is byte for byte the one process's. A child's
  progress reaches the bars through its stdout (the parent reads "<count>\t<file>" lines; "saving
  results" shows the slower of csv and geojson, the parent writes ATTRIBUTION.txt, run.json and
  the tiled run's "done" between the bars as before, then "saving the map"); its stderr fails the
  step as a `RuntimeError` (redacted on the public site as every error); the hand-over folder is
  removed afterwards, also on failure. Measured on 7 cores: swiss-long's step 5 19.8-20.3 →
  12.7-13.1 s (the slowest child, lines.geojson, sets it: each child makes the texts of its values
  itself, and a child takes about 1.2 s to start and import numpy, runs, mapping and rasterio
  through grid, never `search`); with the children forced R9's 3.0-3.1 → 3.4 s and R44's 1.8 → 2.3
  s, hence the threshold. With all 24 threads swiss-long gave 18.4-18.8 s, unexplained (five
  processes on SMT siblings?). The VPS's core is about 4 times slower per line (112 s / 2.07 M
  against 12 µs a line here), so its break-even lies lower, perhaps 50 000: to read from
  `tools/job_stats.py` after a deploy. Memory: the parent holds the table as before (`LINE_BYTES`
  counts it); each child about 75 MiB of imports plus the mapped pages, file-backed and shared
  (about 200 B per line of page cache in all, reclaimable in a cgroup): swiss-long's tree peaks at
  2 469 MB of RSS (4 × 340 MB for the children) over the parent's 906-938, physically about 350 MB
  plus the imports. `tests/test_units.py::test_saved_by_children_as_in_process` (50 000 synthetic
  lines with a profiles batch, dict profiles, lines without one, the hard floats; 4 and 2
  children; the bars; a failing child) and `tests/test_offline.py::test_run_saved_by_children_as_in_process`
  (the Żabi Koń clip through `save_run` with 1, 4 and 2 processes: every file equal).

| Search (G, lines) | threads | step 5 before → after | job peak RSS MB | tree peak after |
| --- | --- | ---: | ---: | ---: |
| swiss-long (1 695 554) | 7 cores | 19.8-20.3 → **12.7-13.1** | 906-938 | 2 469 (4 children of about 340) |
| swiss-long | all (24) | 20.9-21.3 → 18.4-18.8 | 901-922 | 2 479 |
| R9 (85 671, every profile; the children forced) | 7 cores | 3.0-3.1 → 3.4 | 360-365 | 790 |
| R44 (37 687; forced) | 7 cores | 1.8 → 2.3 | 327-332 | 686 |

- **3c, the exact fixes of steps 3-4** (H). `linesearch.covered_metres` rounds whole parts with
  `runs.round_floats` instead of Python's `round()` per line (the same float64 products and
  quotients, 0.0 where no pixel is set; `test_covered_metres_as_before` keeps the old code, with
  the halfway cases of lines along a row or a column at 0.25 and 1.25 m): 0.86 → 0.17 s per mask
  for swiss-long's 1.7 million lines. `mapping.coordify` transforms each part's different anchor
  pixels once (`np.unique` on a pixel key, the coordinates gathered back; a part of 2¹⁷ lines of
  swiss-long holds about 7 000 different pixels of its 262 144 anchors; `test_coordify_as_before`:
  five CRSs, the grid's corners, parts of 1, 777 and 2¹⁷ lines, compared by `tobytes`): 1.14 →
  0.18 s, swiss-long's step 4 2.7-2.9 → 1.6-1.7 s. `linesearch._evaluate` walks the sag table's
  index forward along a line (`_interp_forward`: the index of `searchsorted` and the arithmetic of
  `_interp`, `test_interp_forward_matches_interp`) instead of a binary search per pixel: a bench of
  237 625 sag pairs 0.18-0.22 → 0.16 s; the "checking lines" stage of R16 and R5 (0.0-0.1 s) is
  too short to show it. The `row` buffer per line stays (42 floats; a per-thread buffer needs
  numba's thread ids for no measurable gain).
- **3d, the profiles at tile edges** (H): measured and left. None on the Gozo coast's 5 km tiles;
  10 on its 9 tiles of a VPS slot (`--memory 4886000000` after wave 2's tiles), 5.0 s in all (0.5
  s each, about 6 % of an 81 s run). About one per tile, so no batch of extra profiles inside
  `_lines`. The baseline's 0.0 s for "profiles at tile edges" was a measuring artefact:
  `profile_of_line` runs `prepare_data`, whose `_step` moves the progress step to step 1, so
  `tools/perf_profile.py` lists those seconds under step 1's stitching and filling stages. With
  the 138 tiles the VPS had before wave 2 the count was likely larger.

| Run (H) | threads | wall before → after | step 4 | coordinates | over water and gaps | checking lines | peak RSS MB |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| swiss-long | 7 cores | 42.4 → 40.5 | **2.7 → 1.6** | 1.1 → 0.2 | 0.6 → 0.4 | 1.8 → 1.9 | 937 → 903 |
| swiss-long | all (24) | 36.4 → 36.3 | 2.9 → 1.7 | 1.1 → 0.2 | 0.7 → 0.3 | 1.2 → 1.2 | 928 → 904 |
| Gozo coast, `--tile-size 5000` | 7 | 58.4 → 61.0 | 2.8 → 2.5 | 0.2 → 0.1 | 0.3 → 0.1 | 0.3 → 0.3 | 1 826 → 1 697 |
| Gozo coast, the VPS's tiles (`--memory 4886000000`, 9 tiles) | 7 | 97.5 → 80.9 | 3.4 → 2.9 | 0.2 → 0.1 | 0.3 → 0.1 | 0.4 → 0.3 | 1 426 → 1 512 |
| R16 (sag) | 7 / 24 | 24.4 → 15.9 / 16.6 → 16.7 | 0.7 → 0.6 | 0.0 | 0.0 | 0.0 | about 300 |
| R5 (sag) | 7 / 24 | 6.3 → 6.3 / 6.3 → 6.1 | 0.0 | 0.0 | 0.0 | 0.1 | 270-300 |

- Byte for byte (each agent, base against new): `lines.csv` whole, `lines.geojson` up to its
  "findaline" part, `data.js` and `lines.js` from their "lines": F's 12 pairs of R40, R41 and the
  Gozo coast with 5 km tiles (7 cores and all threads, two rounds); G's 29 runs of swiss-long, R9
  and R44; H's swiss-long (7 and 24 threads), R5, R9, R13, R16 and the Gozo coast with 5 km tiles
  and with the VPS's tiles. `tests/regression.py` on cached data: F R1 R4 R9 R13 R14 R16 R22 R40
  R41, G R9 R13 R16 R40 R44, H R5 R9 R14 R16 R22, every checksum and the open and checked counts
  unchanged. The full offline `pytest` from PowerShell on each branch (784-785 passed).
- Not done: a measurement on Linux (the process start and the per-line cost of 3b differ there);
  `locales/en.json`'s help of `--threads` does not name the children (the CLI's text does).

### Done, wave 4 (stage 4: the pair search, byte for byte; step 1 once per area, which may change the results of tiled areas)

Two branches from 42adde3, each measured on this PC with `tools/perf_profile.py` under the exclusive
lock, cached data, the code of 42adde3 exported as the base, base and new interleaved (two rounds),
numba warm; "7" `--cores 7` (the VPS's worker), "all" 24 threads. The wall of a whole run moves by
±10 s between identical runs on this busy PC; the stages are what counts.

- **4c, F8c** (agent P, branch `perf-r4-pairs`, one commit in `linesearch.py`; every result byte for
  byte). `_pairs` skips, before a partner's data is read: the cells none of whose sectors from the
  anchor is open for the need of the cell's nearest pixel (`_cell_sectors`: the sectors of a cell's
  corners with one of margin for atan2's rounding, `_arc`; the rings as production holds them,
  capped at `largest_need`), the cells no anchor of which has a sector open for the shortest line's
  need (`smallest_need`) towards the anchor (`_cell_open`: a uint64 of open sectors per cell), and
  per partner those whose need exceeds the anchor's largest ring in the cell's sectors and those
  with no sector open towards the cell (`_open_masks`: a uint64 per useful anchor, 8 B each; the
  mask is read by `slot[j]`, which N1 reads already, so L's cell-order layout is not needed for it).
  All of them fail the rings test, so the written pairs, their order and the checked and found
  counts are the frozen references' (`analyse`'s self-check on six captures: R13, R9, R4, R22, the
  Gozo coast's tiles 1-2, swiss-long; `test_f8c_skips_only_rings_failures` on random grids with
  raised blocks, `test_cell_sectors_hold_every_pixel`), while the candidates counted fall to 20-49 %
  of before (F19's note in docs/monitoring.md). The per-partner mask went in after it was measured
  as a variant: never slower, 3-13 points more. `_pairs` gained two array arguments of a shape every
  search gives, so `warmup.SEARCHES` is unchanged (`test_numba_warm_up` passes).
- **Measured and left** (P): the middle of lines over 1024 px (`LINE_ORDER_MAX`): 94 % of
  swiss-long's checked lines over 500 px fail at their first three pixels and 1.6 % between 64 and
  1023 px from an end, so the best order for them (a full bit reversal, +8 % of time for its cache
  misses in wave 2) would save 17.7 % of swiss-long's pixel tests, about 7 % of its pair search's
  CPU and 3 % of the job's, 3.4 % of R4's tests and nothing elsewhere (no other search measured has
  such lines; "R22-long" is not cached beyond 400 m, R4 stood in): below the noise, the order stays.
  `_evaluate` ("checking lines"): 19-21 % of swiss-long's CPU on 7 cores but 6 % of its wall (1.7 M
  found pairs of up to 2 500 px, about 1.4 G pixel visits at 17 ns each with a surface model: two
  grid reads per pixel of a line that crosses a row per pixel, memory-bound), 2.5 % of the Gozo
  coast's CPU, under 0.1 s of wall elsewhere; not changed.

| Search (P, `analyse`) | visits | skipped by F2a + F2b + N1 (wave 2) | + F8c (cumulative) | F8c of the visits left after wave 2 | of it the anchor's own cell rule | candidates counted before → after |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| R13 | 5.5 M | 39.0 % | 83.3 % | 72.6 % | 50.0 % | 176 k → 49 k (28 %) |
| R9 | 399.8 M | 66.5 % | 90.9 % | 72.9 % | 71.6 % | 11.2 M → 2.2 M (20 %) |
| R4 | 8.6 M | 51.0 % | 77.8 % | 54.8 % | 52.5 % | 1.9 M → 0.42 M (21 %) |
| R22 | 752.2 M | 49.5 % | 83.3 % | 66.9 % | 59.4 % | 8.3 M → 1.6 M (20 %) |
| Gozo coast (tiles 1-2) | 436.5 M | 60.3 % | 83.9 % | 59.5 % | 60.8 % | 57.3 M → 16.4 M (29 %) |
| swiss-long | 9 801.9 M | 45.2 % | 78.0 % | 59.8 % | 47.9 % | 287.5 M → 141.0 M (49 %) |

The per-partner mask skips 5-8 % of all visits but 45-98 % of the candidates F8c removes (each sparing
two atan2 calls). The pair search alone (`pair_chunk` over a capture's chunks, each version in its own
process, medians of 3 runs in two rounds; 23 / 7 threads): swiss-long 2.04 / 4.62 → 1.69 / 3.64 s
(-17 / -21 %), the Gozo coast 0.25 / 0.58 → 0.18 / 0.28 (-30 / -52 %), R9 0.072 / 0.131 → 0.050 /
0.075, R22 0.070 / 0.118 → 0.047 / 0.074; R4 and R13 within noise. Whole jobs: the "anchor pairs"
bar's CPU -18 % on swiss-long (24.0 / 21.7 → 20.3 / 17.1 s on 7 cores, 45.9 → 38.7 / 36.6 on all),
-35 / -24 % on the Gozo coast with 5 km tiles (9.8 / 9.5 → 6.2 on 7 cores), -40 % on R22 and R9 on 7
cores; the jobs' CPU 0-9 % less, their wall within noise (steps 1, 4 and 5 on one core set it), the
peak RSS within noise. Byte for byte on all 26 base / new pairs (R13, R9, R4, R22, swiss-long, the
Gozo coast with 5 km tiles; 7 cores and all threads, both rounds and the warm-ups): `lines.csv`
whole, `lines.geojson` up to "findaline", `data.js` and `lines.js` from "lines". A pitfall for the
record: a module copy loaded with `importlib` under another name poisons numba's on-disk cache of
that file with a `<dynamic>` module name (every later import fails with "No module named
'<dynamic>'"): time each version in its own process with a normal import.

- **4a, step 1 once per area** (agent S, branch `perf-r4-step1`; the results of tiled areas may
  change). Step 1 of a tiled search (the mosaics, the sea mask, the shore zone, the gap and water
  filling, the obstacles, the terrain statistics) ran for every tile on the tile's grid with its
  overlap, so an area cost 2.5-8 pixels of step 1 per pixel of its area (38 with the VPS's tiles at
  the default length, "The tiles of an area on the public site" above) and every tile decoded the
  same cached files again. `search_lines` now runs step 1 once on the whole grid
  (`prepare_data(strips=True)`: the grid a search of one grid would use, so an area's gap offsets,
  lake levels and border gaps are the area's) in strips of rows of about 4 Mpx (`filling.STRIP_PX`)
  with a halo of each operation's reach, the grids memory-mapped in the work folder, one int32
  array of labels in memory at a time (the lakes, the border gaps, each gap pair in turn), the gap
  filling's overall offset an exact selection on the float32 bits of the matched differences
  (`_median_of`, `_select`: np.median's value, the mean of two middle values, without holding
  them), the ring medians from the ring pixels only, the rasterizations (the polygon area mask,
  the world water polygons, the coastline's faces, the border gaps' footprint) burned whole into
  memory-mapped masks (`rasterize_into`: GDAL's all_touched burn is not strip-invariant at a
  polygon's tangent row), the mosaics warped in destination strips (`_warp`: same-CRS rasters bit
  for bit; a cross-CRS warp, FABDEM, Copernicus, the water mask, within rasterio's approximate
  transformer (`tolerance=0.125`), as a tile's extent made it differ from one grid before). Each
  tile then copies its window into contiguous memmaps of `work/tile<k>/` (`_tile_data`, through a
  mapping opened for the copy, so the area's pages leave the working set) and runs steps 2-4 as
  before (the kernels' argument types unchanged, `warmup.py` untouched); the terrain histograms are
  counted per tile core on the unfilled terrain (`Data.tile_terrain`), so the tiles' files and
  resuming are as they were (the area's grids are made again on resume, removed after the last
  tile). `estimate_search` counts the area's grids, `AREA_TEMP_BYTES` (4) of temporaries and the
  largest tile's copies (`tile_bytes`, about 10 B/px): the Gozo coast at 1 m writes about 3.4 GB
  for 126 Mpx (1.15 GB for its largest tile before); the CLI's disk question applies. The data
  lines of a tiled search are the area's now ("Elevation data: X % of the search area", "Filled
  … km²", "N of M tiles without data": once, not per tile), and `profile_of_line`'s own step 1
  during "profiles at tile edges" leaves the step and the bars alone (`_silent_progress`: wave 3's
  measuring artefact, its seconds listed under step 1, is gone; they sit in step 4's bar now). The
  country layer keeps its step 1 per tile (`country.TileWork`). Tests: `test_near_rows_as_near`,
  `test_median_of_rows_is_np_median`, `test_fill_rows_as_before` (4 seeds × strip heights 1-500,
  with and without a neighbour's window), `test_fill_water_rows_as_before`,
  `test_border_gaps_rows_as_whole`, `test_rasterize_into_as_whole`, `test_mosaic_rows_as_whole`
  and `test_area_in_tiles_with_water_and_gaps` (the Żabi Koń clip with a sea, a lake, gaps on land
  and of the surface, an offline water mask and a fallback source: tiles against one grid,
  `lines.csv` byte for byte, the same terrain); the old `test_area_in_tiles` passes unchanged.

| Job (S) | cores | wall base → new | step 1 | step 2 | step 3 | step 4 | step 5 | peak RSS MB base → new |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Gozo coast, `--tile-size 5000` (126 Mpx, 6 tiles, the largest 50.2 Mpx) | 7 | 48.4 / 48.4 → 36.5 / 39.1 | 34.0 / 33.8 → 20.7 / 21.3 | 3.9 → 3.9 / 4.0 | 2.2 → 2.2 / 2.3 | 2.5 → 3.9 / 4.9 | 4.7 → 4.7 / 5.5 | 1 853 / 1 784 → 2 851 / 2 852 (step 1); step 2 1 028 → 1 287 |
| Gozo coast, `--tile-size 5000` | all | 50.6 → 42.6 | 35.9 → 25.2 | 4.0 → 4.8 | 1.6 → 1.8 | 2.7 → 4.5 | 5.2 → 5.2 | 1 801 → 2 851 |
| Gozo coast, the VPS's tiles (`--memory 4886000000`: 9 tiles, the largest 37.4 Mpx) | 7 | 59.4 / 60.2 → 47.8 / 48.0 | 44.5 / 44.9 → 24.3 / 23.8 | 4.7 / 5.0 → 6.0 / 5.7 | 2.2 → 2.5 / 2.4 | 2.7 → 9.8 / 10.9 | 4.8 → 4.7 | 1 492 / 1 477 → 2 869 / 2 855; step 2 884 / 835 → 1 369 |
| R16 (3 452 × 1 069 px, 11 tiles) | 7 | 13.2 / 13.5 → 9.0 / 9.0 | 8.0 / 8.3 → 1.7 / 1.6 | 0.7 → 0.7 | 2.7 → 2.7 | 0.7 / 0.5 → 2.8 / 2.9 | 0.3 → 0.3 | 319 / 317 → 321 / 299 |
| R14 (1 301 × 1 300 px, 15 tiles) | 7 | 9.9 → 4.1 | 7.1 → 0.8 | 1.1 → 1.1 | 0.1 → 0.1 | 0.6 → 1.2 | 0.0 | 319 → 299 |
| Tatras, a 3 km circle as a polygon at 1 m with `--tile-size 2500` (43.5 Mpx, 9 tiles, the largest 26 Mpx; the border filled from ÚGKK SR) | 7 | 102.9 / 101.9 → 73.9 / 75.7 | 58.3 / 57.5 → 21.9 / 23.3 | 16.5 / 16.6 → 17.4 | 16.9 / 16.7 → 17.0 / 17.2 | 3.7 → 10.2 / 10.6 | 6.1 / 6.0 → 6.0 / 5.8 | 1 801 / 1 742 → 2 288 / 2 019 (step 3) |
| swiss-long (one grid, the control) | 7 / all | 25.2 → 25.4 / 25.2 → 25.2 | 3.5 → 3.5 | 1.6 → 1.7 | 7.1 → 7.3 / 3.7 → 3.7 | 1.4 → 1.4 | 10.3 → 10.2 / 13.7 → 13.9 | 898 → 898 |

- Step 1 by stage on the Gozo coast with 5 km tiles (7 cores, base → new): the stitching of the
  terrain and surface 1.3 / 1.3 → 0.7 / 0.7 s, the water mask 1.1 → 0.7, the sea mask (world file)
  1.0 → 0.7, the shore zone 0.9 → 0.4, the gap fill's mosaic 3.3 → 2.1, the gap filling of both pairs
  12.6 → 8.5 (the strip medians cost about what the whole did; the slopes and rings less), the sea
  and lakes 4.0 → 2.1, the surface coverage 0.7 → 0.4, between bars 7.0 → 3.7; with the VPS's tiles
  the world-file sea mask 4.4 → 0.7 s and between bars 9.5 → 4.2; the Tatras' ÚGKK mosaic 16.6 → 9.9
  s, between bars 13.1 → 2.2. Step 4 grew where there are profiles at tile edges (R16 3, the VPS's
  tiles about 10, the Tatras): those seconds were listed under step 1 before; the total did not grow.
- **Memory.** Step 1 no longer peaks per tile but per area: about 23 B per pixel of the area of
  RSS on Windows (the Gozo coast's 126 Mpx: 2 850 MB at the surface pair's medians, against 1 850
  MB for its 50 Mpx tile before; the VPS's tiles 22.7 B/px of the area, base 11.2; the Tatras 24.2,
  base 23.3; R16 32.7, base 45.5), of which 4 B the int32 labels and the rest the resident pages of
  the memory-mapped grids written and read in strips (file-backed, reclaimable under a cgroup's
  pressure, counted as RSS on Windows; `--tracemalloc` was not run). Steps 2-3 of a tile stay at the
  tile's grids (the 50 Mpx tile 1 287 MB in step 2, about 23 B per pixel of the tile, within
  `PIXEL_BYTES` 50, since a tile's window is read through a mapping of its own). Disk: the area's
  grids (23 B/px plus 4 of temporaries at the peak) and one tile's copies (about 10 B/px) in the work
  folder. Whether the tiles may now grow (step 1 costs no more per tile, only steps 2-4's overlap
  does) is an open decision; `PIXEL_BYTES` and `TILE_MEMORY_SHARE` are unchanged.
- **The results.** The Gozo coast (both tile sizes) and R14 are byte for byte the base's, both rounds
  (the new code is deterministic: two Tatras runs equal). R16 keeps its 25 906 lines and 421 spots;
  12 lines near 36.0795° N 14.2497° E have `height_max` / `height_mean` moved by 1-3 cm (the FABDEM
  gap offsets are the area's). The Tatras area with the Slovak border fill changed on its Slovak
  side: the base filled the Slovak part per tile (nine fills of 4-14 km², each tile's piece of the
  border gap with its own ring median), the new code once (19.51 km²) with one ring median per
  connected border gap, the FABDEM fill likewise (6.62 km² once against 1.4-3.0 per tile): 898 658 →
  877 081 lines, 12 606 → 11 982 spots, 46 477 lines only in the base, 24 900 only new, 505 714 with
  other values (clearances, anchor heights by 0.01-1.2 m, wall angles, 7 232 `over_trees` flips),
  495 k of the 506 k changed and all of the lost at a lower anchor south of 49.185° (the Slovak
  side; north of 49.19° 97 k of 112 k lines unchanged). One offset per gap is consistent at tile
  borders (no steps between tiles any more) but ignores a trend of the height difference along a
  long border: open (a per-strip or distance-weighted offset would be a new design). Re-baselined
  (bf0cd6f): R14's `filled_km2` 0.24 → 0.74 (the whole area's FABDEM fill, the first tile's before),
  its lines still R1's (`same_as`); R16's checksum, coverage 51.53 → 49.48 %, filled 0.98 → 2.58 km²,
  sea 1.87 → 6.08 km² (counted once over the area), the counts unchanged; R18 is one grid on this PC.
- Checks: each agent's full offline `pytest` from PowerShell (1022 passed, 56 skipped) and
  `tests/regression.py` on cached data (P: R1 R4 R5 R9 R13 R14 R16 R22 R40, 9 ok; S: R1 R9 R14 R16
  R18 R40 R41, R14 = R1), repeated by the session on both branches (1022 passed each; P's set and R1
  R9 R14 R16 R18 R40 on S, all ok). Not done: a measurement on Linux, `--tracemalloc` of 4a's
  mapped pages, 4b (the tiles in parallel, next round), the `bytes` plan of the contract (the
  one-grid path is covered by the checksums and swiss-long's four files byte for byte).

#### Step 1's memory per area, as the search's rule had it (moved here 2026-12-06)
The words `.claude/rules/search-pipeline.md` gave after "about 23 B per pixel of the area of RSS on Windows", word
for word: "(the Gozo coast, 126 Mpx: 2 850 MB at the surface pair's medians of the gap filling), of which 4 B the
int32 labels in memory and the rest the resident pages of the memory-mapped grids (file-backed, reclaimable; a
tile's copies are read through mappings of their own, `_tile_data`, so steps 2-4 of a tile stay at the tile's own
grids)".

## Round 4 (2026-11-04): the country layer

The runs of Slovakia's pilot (`countries/slovakia`: 3435 tiles of the bands S, M, L and M2, counted
on 2026-11-02/03 on this PC, 12 cores / 24 threads and 61.6 GiB of which other programs held 35 GiB,
the code of 1f3ad11, before F8c), read from the manifest, the tiles' meta, the logs and the timeline
of the M2 run (the scripts: `local/country-perf-2026-11-04/scripts/`). Three dimensions as in round 3:
the wall of a run from its start to its end, the CPU of its tiles, the memory of a worker.

### What the runs showed

| Run | Bands | Workers | Wall | Tile seconds | Workers busy | Tail |
| --- | --- | ---: | ---: | ---: | ---: | --- |
| 2026-11-02 evening | S | 7 | 45.6 min | 5.17 h | 97 % | none: every tile light, rows from the north |
| 2026-11-03 morning | M, L | 6 | 60.5 min | 4.36 h | 72 % | L E-360000_N-1200000 (2101 s) started at +25 min and ended at +60: one tile running from +41 (no weights yet: they came with v2 of the manifest) |
| 2026-11-03 noon | M2 | 7 | 46.8 min | 4.14 h | 76 % | the heaviest tile (2804 s) claimed first, by weight, and the run's length; 1-2 tiles running from +33 |

- Per run besides the tiles: the prefetch 20-50 s (the first run at 1 m 5.5 min from the mirror),
  the numba warm-up 1 s, the cube 6-18 s. Together 2.55 h for 13.66 h of tile seconds; at 7 workers
  busy throughout, 1.95 h.
- The critical path is the heaviest tile of each band (the Tatras): M2 E-350000_N-1190000 took 46
  min (2.1 billion pairs, 474 M lines, 17 686 s of CPU: 6.3 cores on average, since `_Rethreading`
  gave it 12-24 threads only once the others were done), L E-360000_N-1200000 35 min, M 14.5 min.
  `_threads` gave every tile 24 // 7 = 3 threads while all seven workers were busy, and the machine
  stood at 62-70 % of its 24 threads through those 33 minutes (7-9 idle), at 88 % in the tail.

| Band | Tiles | Tile seconds | Median s | prepare (step 1) | count (steps 2-3) | Tiles with 0 lines | Pixels of a tile / its core |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| S 1 m, cores of 5 km | 2122 | 5.17 h | 8.6 | 51 % | 49 % | 1700 = 76 % of the seconds (3.9 h) | 1.54 |
| M 2 m, 10 km | 575 | 2.18 h | 9.4 | 56 % | 44 % (max 860 s) | 336 = 42 % | 1.59 |
| L 5 m, 20 km | 163 | 2.17 h | 25.9 | 43 % (22 s) | 57 % (max 2070 s) | 75 = 19 % | 2.34 |
| M2 2 m, 10 km | 575 | 4.14 h (11.85 h CPU) | 13.8 | 40 % | 60 % | 385 = 35 % | 2.13 |

- The stages of M2 (the one band counted with them): anchor pairs 44.7 % (4.8 cores), stitching
  terrain 16.1 % (1.5), other 8.6 %, prominence and drop 6.1 %, sea and lakes 3.9 %, anchors 3.4 %,
  gap filling 3.2 %, area coverage 2.8 %, water mask 2.2 %, border gaps 3 × 1.8 %, shore zone 1.7 %.
  Its 22 tiles of more than a million lines spend 93 % in the pairs (318 s each); the two Tatras
  tiles are 35 % of the band.
- A tile with no line (385 of M2's, 13.8 s each) is step 1: stitching 4.1 s, other 2.3, gap filling
  1.1, sea and lakes 1.0, anchors 0.9, coverage 0.7, prominence 0.6, water mask 0.6, border gaps 3 ×
  0.57 (inland too: a no-data patch touching the tile's edge is a "border gap", each neighbour whose
  rough box holds the tile is tried, finds nothing, and the gaps are labelled again for the next),
  shore zone 0.4. Such tiles have anchors (a median of 1126 in S, 2513 in M2), so they cannot be
  told apart before the pair search: they can only be made cheaper.
- Coarse grids read fine data: L stitches 5 m pixels from the 1 m tiles of the mirror (25 times the
  pixels needed), M at 2 m 4 times: step 1 took a median 22.2 s of L's 26 s per tile and 6.5 s of
  M's against S's 3.7 at the same pixels (corrected after stage 2: these are step 1's medians, not
  the stitching's, which was about half of L's step 1, 11 s for one tile alone, and 4.6 s of M2's
  8.9; B2 saved about 0.5 h of L, not the 1.0 h this line said).
- Memory: 2.2-2.3 GiB private per tile of 38-40 Mpx (about 60 B/px, the peak in step 1's gap
  filling), 2.9 GiB for M2's 53 Mpx; `worker_count` = min(12 physical cores, 26 GiB free / 3.7 GiB)
  = 7: the memory, not the cores, set the workers on this PC. Disk: 266 MB read and 107 MB written
  per tile, 200-236 MB/s of writes with 7 workers (an SSD; the Unraid array of docs/country-precompute.md
  would not keep up). The timeline's `workers_cores` and `workers_private_gib` were 0.0 through the
  run (the workers' process trees not found), so `country profile` knew no worker memory.
- F8c (bcefaf8, after these runs) makes the pair kernel 17-52 % faster: the heaviest tiles about
  30 % shorter on the next run, before any of the below.

### The plan: stages 1-3 (the user's choice, 2026-11-04)

| Stage | Item | Dimension | Effort | Expected |
| --- | --- | --- | --- | --- |
| 1 | A1 threads for the heavy tiles from the start (`_threads`: a heavy tile, `HEAVY_SHARE` of the run's largest weight, takes the cores left after `LIGHT_CORES` per light tile running; a light one at most `LIGHT_THREADS` while a heavy one runs) | wall | low | M2 47 → 33-35 min, M + L 60 → 45 |
| 1 | A2 all bands in one `country run` (no code: one manifest, the weights of every band, one tail) | wall | none | one tail instead of three |
| 1 | B1 the border gaps once per tile (again only after a neighbour wrote pixels), none for a tile inside the outline (`Plan.border`, `country._at_border`) | CPU | low | about 10 % of the tile seconds |
| 1 | C2 the timeline's worker samples | measurement | low | `country profile` with the workers' memory |
| 2 | C1 step 1 in strips per tile (`prepare_data(strips=True)` of round 3's wave 4 on the tile's own grid, the grids memory-mapped) | RAM | low-medium | about 60 → 25-30 B/px private, `COUNT_PIXEL_BYTES` 64 → about 32: twice the workers where the memory sets them (this PC 7 → 12) |
| 2 | B2 an averaged copy of the mirror at 2 m and 5 m (as `Download(average=)` of Bavaria's DOM20) | CPU | medium | L 22 → about 2 s per tile; about 2 h of 13.7 |
| 3 | A3 the weights of a first band from the relief of Copernicus 30 m (`perf_country.py relief`) | wall | low-medium | no tail in the first band of a new country |
| 3 | B4 measure "other" (2.3 s per tile between the bars) | CPU | low | to be seen |
| 3 | B3 step 1 once per group of tiles (round 3's wave 4 for the country layer: the overlaps repeat 1.5-2.3 times the pixels) | CPU, consistency | medium-high | 20-25 % of the tile seconds; one median per border gap |
| 3 | W1, added after stage 2: the worker count of this PC (M2 and L with C1 and B2 at 8, 10 and 12 workers; A1 gives the heaviest tile 2 threads beside 11 light tiles at 12 workers and 10 beside 7 at 8), then a cap if fewer are faster | wall | low | up to about 10 % of a band's wall with the memory free |

Not taken: skipping empty tiles by the relief at 30 m (it changes the counts: cliffs of 1 m are not
seen at 30 m), splitting the heaviest cores (A1 should do).

Stage 3's order (the user, 2026-11-04, after stage 2): W1 first, A3 beside it, then B4, and B3 last,
after the user's decision on counting every band again (B3 changes the counts: the gaps' offsets
and the lakes' levels of a group of tiles). After stages 1 and 2 step 1 is 27-39 % of a band's tile
seconds, so B3's gain is about 15-20 % of them, and only where the light tiles set the wall: a run
of the whole country, not one band, whose end is its heaviest tile.

### Step by step: Slovakia's M2 and L bands

Every step's numbers in one place; the details and the reasons are in the "Done" sections below, and
each step of stage 3 adds its column. Measured on this PC (12 cores / 24 threads, 61.6 GiB) under the
exclusive lock, on a scratch copy of `countries/slovakia` but for the base runs and the L band's
recount, which counted the user's folder; the counts compared tile by tile with the base
(`countcube.load_tile`). Memory: "private" is what a process has reserved (Windows' private bytes,
its commit charge, untouched pages included: OpenBLAS's 1.5 GiB per worker until 3ade88e, see
"Done, stage 2"), "working set" what it holds in RAM (the memory-mapped grids' pages included, which
Windows can drop and read again); "per tile" from the tiles' meta (`memory`), "all workers" from the
run's timeline (`logs/samples-*.csv`). An empty cell was not measured: the scratch tiles of stage 1
and of B2's runs were removed after their comparison, the base M2 run's timeline sampled no worker
and the base L run had no timeline.

| M2 band (2 m, cores of 10 km, 575 tiles) | Base (2026-11-03) | Stage 1 | Stage 1 + C1 | Stage 1 + B2 | C1 + B2, 8 workers | C1 + B2, 12 workers | + W1 (`LIGHT_CORES` 1), 12 workers | + B4, 12 workers | + B5, 12 workers |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Counts identical to the base | | 575/575 | 575/575 | 575/575 | 575/575 | 575/575 | 575/575 | 575/575 | 575/575 |
| Wall of the tiles | 46.8 min | 35.0 min | 37.9 min | 31.8 min | 33.5 min | 34.4 min | 32.5 min | 31.9 min | 30.4 min |
| Workers × budget of each (`worker_count`) | 7 × 3.7 GiB | 8 × 3.7 GiB | 11 × 2.5 GiB | 8 × 3.7 GiB | 8 × 2.1 GiB | 12 × 2.1 GiB | 12 × 2.1 GiB | 12 × 2.1 GiB | 12 × 2.1 GiB |
| Tile seconds | 4.14 h | 3.38 h | 4.12 h | 2.76 h | 3.02 h | 3.50 h | 3.73 h | 3.40 h | 3.12 h |
| CPU seconds of the tiles | 11.85 h | 11.25 h | 11.51 h | 10.01 h | 10.15 h | 10.44 h | 10.43 h | 10.24 h | 10.13 h |
| Step 1 / "stitching terrain" | 1.64 / 0.67 h | | 1.92 / 0.74 h | 1.07 / 0.21 h | 1.24 / 0.21 h | 1.41 / 0.24 h | 1.67 / 0.24 h | 1.33 / 0.23 h | 1.22 / 0.22 h |
| Median tile / an empty tile | 13.8 / 13.6 s | 11.9 / 11.5 s | 13.8 / 14.8 s | 8.9 / 8.3 s | 9.3 / 9.9 s | 10.5 / 11.4 s | 12.3 / 13.5 s | 10.5 / 11.3 s | 9.5 / 9.7 s |
| The heaviest tile, E-350000_N-1190000 | 2804 s | 2097 s | 2271 s | 1908 s | 2009 s | 2063 s | 1951 s | 1913 s | 1826 s |
| The light part done at | +33 min | +24 min | +20 min | +18 min | +21 min | +15 min | +17 min | +15 min | +13 min |
| Machine CPU, mean | 75 % | 92 % | 90 % | 92 % | 93 % | 92 % | 95 % | 95 % | 94 % |
| Free RAM: at the start / the least | 26.0 / 19.5 GiB | 32.6 / 24.7 GiB | 27.2 / 13.2 GiB | 30.6 / 23.3 GiB | 29.5 / 21.4 GiB | 31.7 / 17.5 GiB | 33.2 / 21.2 GiB | 33.5 / 18.7 GiB | 30.2 / 16.7 GiB |
| Private per tile: median / max | 2.24 / 3.75 GiB | | 1.89 / 2.46 GiB | | 0.45 / 1.03 GiB | 0.45 / 0.97 GiB | 0.45 / 1.02 GiB | 0.45 / 0.99 GiB | 0.45 / 1.15 GiB |
| Working set per tile: median / max | 1.21 / 2.80 GiB | | 0.89 / 1.36 GiB | | 0.88 / 1.36 GiB | 0.88 / 1.31 GiB | 0.91 / 1.36 GiB | 1.22 / 2.28 GiB | 1.21 / 2.41 GiB |
| All workers, private: peak / mean | | 19.5 / 11.6 GiB | 28.3 / 12.1 GiB | 20.0 / 10.5 GiB | 6.9 / 2.5 GiB | 13.5 / 2.7 GiB | 10.9 / 3.0 GiB | 12.2 / 2.8 GiB | 10.4 / 2.7 GiB |
| All workers, working set: peak / mean | | 8.7 / 4.5 GiB | 14.6 / 4.7 GiB | 9.7 / 4.1 GiB | 8.7 / 4.2 GiB | 15.4 / 4.5 GiB | 13.0 / 5.0 GiB | 20.6 / 7.8 GiB | 21.6 / 7.5 GiB |
| Written to the disks | 346 GB | 254 GB | 290 GB | 258 GB | 290 GB | 288 GB | 290 GB | 6 GB | 6 GB |

Stage 1 + C1 ran 105fff2, with OpenBLAS's reservations still in. C1 and B2 together, main of
2026-11-04 (`LIGHT_CORES` 2), measured by stage 3's W1: against B2 alone at the same 8 workers C1's
strips cost step 1 0.17 h (an empty tile 8.3 → 9.9 s, the band 31.8 → 33.5 min) on this PC with its
memory free; at 12 workers again 34.3 min, with W1's rule again 32.7.

| L band (5 m, cores of 20 km, 163 tiles) | Base (2026-11-03, the M + L run) | Stage 1 + B2 | C1 + B2 (the recount) | + W1 (`LIGHT_CORES` 1), 12 workers | + B4, 12 workers | + B5, 12 workers |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Counts identical to the base | | 162/163 | 162/163 | 162/163 | 162/163 | 162/163 |
| Wall of the L tiles | 38.2 min (M's tiles beside) | 18.6 min | 18.3 min | 17.8 min | 16.6 min | 17.6 min |
| Workers × budget of each (`worker_count`) | 6 × 4.7 GiB | 12 × 2.7 GiB | 12 × 1.6 GiB | 12 × 1.6 GiB | 12 × 1.6 GiB | 12 × 1.6 GiB |
| Tile seconds | 2.17 h | 1.51 h | 1.52 h | 1.74 h | 1.56 h | 1.61 h |
| CPU seconds of the tiles | | 5.41 h | 5.44 h | 5.40 h | 5.40 h | 5.34 h |
| Step 1 / "stitching terrain" | 0.94 h / not recorded | 0.38 / 0.08 h | 0.40 / 0.08 h | 0.50 / 0.09 h | 0.38 / 0.10 h | 0.38 / 0.11 h |
| Median tile / an empty tile | 25.9 / 20.1 s | 11.0 / 9.7 s | 12.5 / 10.9 s | 14.9 / 12.8 s | 12.1 / 10.2 s | 12.1 / 9.8 s |
| The heaviest tile, E-360000_N-1200000 | 2101 s | 1116 s | 1094 s | 1069 s | 996 s | 1055 s |
| The light part done at | +19 min | +6 min | +6 min | +8 min | +7 min | +7 min |
| Machine CPU, mean | | 86 % | 86 % | 88 % | 87 % | 88 % |
| Free RAM: at the start / the least | | 34.1 / 25.6 GiB | 33.0 / 23.2 GiB | 33.3 / 23.7 GiB | 34.2 / 24.9 GiB | 30.9 / 21.1 GiB |
| Private per tile: median / max | | | 0.40 / 0.91 GiB | 0.40 / 0.87 GiB | 0.40 / 0.87 GiB | 0.40 / 0.91 GiB |
| Working set per tile: median / max | | | 0.78 / 1.16 GiB | 0.76 / 1.12 GiB | 1.08 / 1.77 GiB | 1.14 / 1.81 GiB |
| A worker's working set, its peak over the run | 2.35 GiB | | 1.68 GiB |  |  |  |
| All workers, private: peak / mean | | 25.7 / 9.0 GiB | 8.5 / 2.0 GiB | 8.8 / 2.2 GiB | 6.6 / 2.1 GiB | 6.6 / 2.0 GiB |
| All workers, working set: peak / mean | | 10.0 / 3.1 GiB | 10.5 / 3.2 GiB | 10.9 / 3.4 GiB | 14.8 / 5.8 GiB | 14.7 / 5.6 GiB |
| Written to the disks | | 60 GB | 66 GB | 65 GB | 1 GB | 2 GB |

The L tile that differs, E-360000_N-1200000, has 6 of its 402 225 769 lines in other keys of the
cube, its lines, spots and spot records equal (B2's 5 m mosaic lies one float32 ULP from GDAL's in
7 ppm of the pixels); the recount on the code of C1 and B2 moved exactly those 6 lines, so C1's
strips moved no count of L. The recount's 12 workers held 8.5 GiB of private bytes at most against
25.7 with B2 alone: most of that is OpenBLAS's reservations, while the workers' working set, the RAM
they held, stayed at about 10 GiB. The L band's wall moved by a minute between runs of equal code (B4's
16.6 min and 17.4 the same afternoon: wave 3 of stage 3).

S, the band of light tiles, which the plan left out: its wall is their seconds over the workers, so
what ends M2 and L does not end it. The base is the user's run of 2026-11-03.

| S band (1 m, cores of 5 km, 2122 tiles) | Base (2026-11-03) | + W1 (`LIGHT_CORES` 1), 8 workers | + W1, 12 workers | + B4, 12 workers | + B5, 12 workers |
| --- | ---: | ---: | ---: | ---: | ---: |
| Counts identical to the base | | 2122/2122 | 2122/2122 | 2122/2122 | 2122/2122 |
| Wall of the tiles | 45.6 min | 32.6 min | 29.3 min | 24.5 min | 18.6 min |
| Workers × budget of each (`worker_count`) | 7 workers | 8 × 1.6 GiB | 12 × 1.6 GiB | 12 × 1.6 GiB | 12 × 1.6 GiB |
| Tile seconds | 5.17 h | 4.17 h | 5.63 h | 4.86 h | 3.66 h |
| CPU seconds of the tiles | | 5.27 h | 6.49 h | 6.13 h | 4.86 h |
| Step 1 / "stitching terrain" | 2.66 h / not recorded | 2.37 / 0.39 h | 3.02 / 0.48 h | 2.18 / 0.35 h | 2.31 / 0.41 h |
| Prominence and drop | | | 2.32 h | 2.37 h | 0.99 h |
| "other" | | | 0.56 h | 0.29 h | 0.37 h |
| Area coverage | | | 0.38 h | 0.38 h | 0.09 h |
| Median tile / an empty tile | 8.6 / 8.3 s | 6.7 / 6.7 s | 9.1 / 9.0 s | 7.8 / 7.7 s | 3.6 / 4.8 s |
| The light part done at | +45 min | +32 min | +29 min | +24 min | +18 min |
| Machine CPU, mean | | 62 % | 80 % | 83 % | 84 % |
| Free RAM: at the start / the least | | 34.0 / 23.3 GiB | 33.7 / 16.2 GiB | 33.2 / 16.2 GiB | 29.2 / 12.4 GiB |
| Private per tile: median / max | | 0.46 / 1.02 GiB | 0.46 / 0.98 GiB | 0.46 / 1.07 GiB | 0.28 / 1.23 GiB |
| Working set per tile: median / max | | 0.76 / 1.26 GiB | 0.76 / 1.23 GiB | 1.08 / 1.86 GiB | 0.79 / 2.09 GiB |
| All workers, private: peak / mean | | 11.7 / 4.4 GiB | 17.9 / 6.9 GiB | 17.1 / 7.7 GiB | 17.4 / 6.4 GiB |
| All workers, working set: peak / mean | | 11.2 / 5.7 GiB | 18.5 / 8.8 GiB | 22.1 / 12.5 GiB | 22.1 / 11.0 GiB |
| Written to the disks | | 679 GB | 685 GB | 4 GB | 5 GB |

"Written to the disks" is the machine's counters over the run (the timeline, `logs/samples-*.csv`):
in every step but B4 mostly the tiles' grids, deleted seconds later. What the runs read follows the
system's cache: 50 GB in S, 19-25 GB in M2, 0.4-5 GB in L, with W1 and with B4. With B4 the working
set counts pages twice (stage 3's part below): the workers' went 8.8 → 12.5 GiB on average in S, the
machine's memory in use 35.4 → 36.6 GiB, at the same peak of 45.4 GiB.

A first run of a new country, M + L together on the code of main 6cf9dd7 (C1, B2, `LIGHT_CORES` 1):
a scratch copy with every band pending and no weights, 12 workers, the exclusive lock, one run after
another. The order of the claims is all that differs: the rowid order of before, and the relief's
weights (A3) from slopes of 45° (main) and of 30°. Stage 3's part below says why.

| M + L, a first run (738 tiles) | Rowid order | Relief 45° (main) | Relief 30° |
| --- | ---: | ---: | ---: |
| Counts identical to the user's, M | 575/575 | 575/575 | 575/575 |
| Counts identical to the user's, L | 163/163 | 163/163 | 163/163 |
| Wall of the tiles | 31.9 min | 29.2 min | 29.2 min |
| The run from its start, relief and prefetch included | 32.7 min | 30.3 min | 30.3 min |
| Workers × budget of each (`worker_count`) | 12 × 1.7 GiB | 12 × 1.7 GiB | 12 × 1.7 GiB |
| Tile seconds | 3.86 h | 4.40 h | 4.34 h |
| CPU seconds of the tiles | 8.87 h | 8.71 h | 8.65 h |
| Step 1 / "stitching terrain" | 1.46 / 0.28 h | 1.70 / 0.33 h | 1.72 / 0.34 h |
| Median tile / an empty tile | 8.9 / 8.8 s | 10.3 / 10.5 s | 10.3 / 10.7 s |
| The heaviest tile, L's E-360000_N-1200000 | +10.9 → +31.9 min, 1259 s | +0.0 → +29.2 min, 1751 s | +0.0 → +29.2 min, 1753 s |
| M's heaviest tile, E-350000_N-1190000 | +1.7 → +21.7 min, 1197 s | +0.0 → +19.6 min, 1177 s | +1.0 → +20.3 min, 1156 s |
| The light part done at | +17.6 min | +21.7 min | +21.5 min |
| One tile alone at the end | 9.7 min | 7.4 min | 7.7 min |
| Tiles heavy by their weight | 0 | 8 | 60 |
| Machine CPU, mean | 90 % | 94 % | 94 % |
| Free RAM: at the start / the least | 32.0 / 22.9 GiB | 33.3 / 24.6 GiB | 33.7 / 21.7 GiB |
| Private per tile: median / max | 0.40 / 0.92 GiB | 0.41 / 0.90 GiB | 0.41 / 0.89 GiB |
| Working set per tile: median / max | 0.73 / 1.19 GiB | 0.74 / 1.17 GiB | 0.74 / 1.15 GiB |
| All workers, private: peak / mean | 9.7 / 2.9 GiB | 8.0 / 3.6 GiB | 11.8 / 3.6 GiB |
| All workers, working set: peak / mean | 11.6 / 4.6 GiB | 10.3 / 5.7 GiB | 13.1 / 5.6 GiB |

### Done, stage 1 (2026-11-04, branch `country-perf-1`: the counts byte for byte)

- **A1, the threads of the heavy tiles** (`country._threads`, `_heavy_weight`): a tile whose weight
  reaches `HEAVY_SHARE` (5 %) of the run's largest takes its share of the logical cores left after
  `LIGHT_CORES` (2) per light tile running; a light tile keeps at most `LIGHT_THREADS` (3) while a
  heavy one runs; without weights (the first band of a country) the rule of before, `cores // busy`.
  The heaviness goes with the claim and into `_Rethreading`'s looks.
- **B1, the border gaps once** (`sources.filling.fill_from_neighbours`): labelled again only after
  a neighbour wrote pixels into either grid (`fill_gaps` returns `(path, terrain pixels filled,
  pixels written)`) or failed midway, not after every attempt; and none for a tile whose grid lies
  inside the country's outline (`country._at_border` → `Plan.border` False: no neighbour has data
  there). The app's searches keep every value: a neighbour that filled nothing left the grids as
  they were, and `Plan.border` stays True outside the country layer.
- **A2**: nothing to code; `country run <id>` without `--bands` counts every band in one manifest,
  so the weights of every band order one queue and the run has one tail.
- **C2**: not reproduced. The M2 run of 2026-11-04 sampled the workers' cores (up to 22.7) and
  private bytes (up to 19.5 GiB) in 399 of its 402 rows with the code as it was; the zeros of
  2026-11-03 stay unexplained (the same sampler, `_RunSamples`, finds the interpreter under the
  venv's launcher in `tests/test_country.py` too).

Measured: Slovakia's M2 band counted again on a copy of `countries/slovakia` (its M2 tiles pending,
the weights from the other bands' tiles), the real cache and mirror, this PC, under the exclusive
lock; the base is the run of 2026-11-03 (7 workers; this run got 8, since other programs held less
memory: `worker_count`), and the new run has F8c (bcefaf8) as well. All 575 tiles' counts are
identical to the base's.

| | Base (2026-11-03) | Stage 1 (2026-11-04) |
| --- | ---: | ---: |
| Wall of the run | 46.8 min | 35.0 min (−25 %) |
| Workers | 7 | 8 |
| Tile seconds | 4.14 h | 3.38 h (−18 %) |
| CPU seconds of the tiles | 11.85 h | 11.25 h |
| Machine CPU, mean | 75 % | 92 % |
| Workers busy | 76 % | 73 % (fewer than 8 running from +24 min of 35) |
| The heaviest tile, E-350000_N-1190000 (474 M lines) | 2804 s at 3 threads (12-24 in the tail) | 2097 s at 24 threads from the claim (F8c as well) |
| E-340000_N-1190000 (318 M lines) | 2418 s | 1736 s |
| Anchor pairs, all tiles | 1.86 h | 1.41 h |
| "other" | 0.36 h | 0.20 h |
| Border gaps, the second and third neighbour | 0.08 + 0.08 h | 0.00 + 0.00 h (the first 0.07 → 0.07: the border tiles) |
| An empty tile | 13.6 s | 11.5 s |
| Median tile | 13.8 s | 11.9 s |

The run is its heaviest tile again: 2097 s = 35 min, while the other 574 tiles were done at +24
min (8 workers) — A1 moved that tile from 47 to 35 min together with F8c, and the rest of the band
no longer waits for it from +33 but from +24. What is left of the tail is the pair search of one
tile on the whole machine (its 2.1 billion pairs): splitting such a core (A4) or the count mode's
parts over two processes would be the next step for it, not taken in this round. The CPU of the
machine is at 92 % now, so stage 2's extra workers (C1) pay only where the memory, not the cores,
set `worker_count` (this PC with other programs open).

**Where the gain comes from** (the user's question: not the eighth worker?). The light part of the
band (3.38 h less the two heaviest tiles' 1.06 h = 2.32 h) took 23 min on 6 light workers and would
take about 28 on 5: under the heaviest tile's 35 min either way, so the eighth worker moved the end
of the light part, not the run's end; and the tile seconds are work per tile, which more workers
make slower, not faster (the machine at 92 %). To split the heavy tiles' gain between F8c and A1,
the tile E-360000_N-1190000 (61 M lines, 667 s in the base run at 3 threads beside 6 workers) was
counted alone with the stage 1 code (`local/country-perf-2026-11-04/stage1/one_tile.log`):

| Threads, alone | Wall | Anchor pairs | CPU seconds | Cores used |
| ---: | ---: | ---: | ---: | ---: |
| 3 | 356 s | 340 s | 1033 | 2.9 |
| 12 | 149 s | 134 s | 1585 | 10.6 |
| 24 | 129 s | 115 s | 2433 | 18.9 (12 physical) |

Alone, the pair search of a heavy tile scales 2.4 times from 3 to 12 threads and 2.8 to 24; the
same tile at 3 threads went 667 → 356 s between the base and stage 1 (F8c and no neighbours
competing), and in the stage 1 run it took 496 s at 12 threads beside 7 workers. So inside a run
on a full machine the threads of A1 bought the heaviest tiles little (2804 → 2097 s is mostly
F8c): 8 workers on 12 physical cores leave a heavy tile no idle cores to take; A1 pays where
cores are idle: the last third of a run, a machine with more cores than workers (the memory sets
`worker_count`), a run of one heavy band. The run's floor is max(the heaviest tile beside the
others, the light part on the light workers): 35 and 24 min here; the heavy tile alone would take
about a quarter of that, so a schedule that runs the heaviest tiles before or after the light ones
is no better (10-20 min of heavy tiles plus 23 of light ones). Lower means a shorter light part
(stage 2's B2, stage 3's B3) and then a split of the heaviest cores (A4).

### Done, stage 2 (2026-11-04, branches `country-perf-2-strips` and `country-perf-2-coarse`)

- **C1, step 1 of a tile in strips** (`country.TileWork.count`: `search.prepare_data(strips=True)`
  on the tile's own grid, round 3's wave 4): the grids memory-mapped in the tile's work folder, one
  int32 array of labels and a strip's temporaries in memory at a time. No copy of the tile's window
  (`search._tile_data`): the window is the grid, and both paths hand steps 2-3 read-only memmaps,
  the kernels' argument types of `warmup.SEARCHES`. `coast.sea_mask_rows(extent=)` reads the world
  file's polygons once per band for a coastal country. The strips' cross-CRS warps (the FABDEM gap
  filler, the Copernicus water mask) differ from a whole-grid warp within GDAL's approximate
  transformer (wave 4's caveat: up to 0.66 m, a median of 6 mm, in the filled pixels of a border
  tile), which the user accepted for the country layer: a tile counted again may differ by a few
  lines where FABDEM fills a gap inside the outline. Slovakia's M2 band counted again: all 575
  tiles identical. A tile whose gaps FABDEM fills, or whose water mask flips a pixel, may count a few lines
  differently from a count before the strips
  (Slovakia's M2 tiles measured: FABDEM-filled pixels off by up to 0.66 m, median 6 mm, outside the outline; 10 of 50 M water pixels; the counts of the three tiles equal).
- **OpenBLAS's reservations** (found while measuring C1): numpy and SciPy each load their own
  OpenBLAS, the library of their vector and matrix routines (`libscipy_openblas64_` with `import
  numpy`, `libscipy_openblas` with the first SciPy module), and each starts a thread per logical core
  and commits a buffer of about 32 MB for each: 758 MiB of private bytes after `import numpy` and
  1520 MiB after SciPy on this PC's 24 logical cores, 19 and 42 MiB with `OPENBLAS_NUM_THREADS=1`,
  the working set 30-60 MiB in every case (measured in a bare process, 2026-11-04). A count calls no
  BLAS routine on anything large (3-vectors and 3 × 3 systems), so the buffers are never touched:
  reserved memory, counted against Windows' commit limit (the RAM and the page file), never in RAM.
  They made every worker's private bytes about 1.5 GiB larger in the runs before 3ade88e: the
  analysis' 60 B/px, the whole private bytes over the tile's pixels, was mostly them (corrected:
  without them the median M2 tile held about 15 B/px before the strips, the largest 45), and the
  timelines' `workers_private_gib` overstate by them. `country._worker_env` gives the workers `OPENBLAS_NUM_THREADS=1` and
  `MKL_NUM_THREADS=1`: it frees reservations, not RAM. On Linux such untouched pages count neither
  in a process's RSS nor in a container's memory limit.
- **`COUNT_PIXEL_BYTES` 64 → 32**: in strips and without those buffers a worker stands at 0.17 GiB
  of private bytes before a tile and rose at most 0.87 GiB during one (the Tatras tile of 474 M
  lines at 24 threads: 16 B/px, in the pair search); 32 is twice that. A 53 Mpx tile needs 2.1 GiB
  per worker instead of 3.7. In the L band's recount a worker's working set peaked at 1.68 GiB
  against its budget of 1.6: the memory-mapped grids' pages, which Windows can drop, while its
  private bytes stayed under 0.91 GiB. The free-disk check takes `_disk_bytes(plan)`
  (`search.work_bytes` + `AREA_TEMP_BYTES` of the band's plan) instead of `DISK_PIXEL_BYTES`.
- **B2, the Slovak tiles averaged to 2 m and 5 m** (`tools/sk_tiles.py average`,
  `GridTiles(averaged=(2, 5))`): a grid of exactly 2 or 5 m reads the mirror's `dmr5/2m` and
  `dmr5/5m` (and `dmp1/...`), each pixel the mean of the valid 1 m pixels of its block (the rule of
  `Download(average=)`); any other grid, and a mirror without those folders, reads the 1 m tiles as
  before. At 2 m the mosaic is byte for byte the one GDAL averaged from the 1 m tiles; at 5 m 274 of
  an L tile's 37.5 M pixels lie one float32 ULP from it (GDAL's weights are not exactly 1.0; the
  averaged tile holds the correctly rounded mean). The averaged folders take 23.6 + 4.4 GB beside the
  DMR's 64.6 GB of 1 m tiles and 26.7 + 4.9 GB beside the DMP's 77.9 (6.3 and 6.5 min on all cores):
  1.6-1.8 times the estimate, since they are deflated float32 and the 1 m tiles LERC with 5 mm of
  error. The cache keeps a copy of what a run reads, as of the 1 m tiles (dmr5's 23.4 + 4.3 GB after
  the two runs). Since 2026-11-08 the averaged tiles are ZSTD (level 9) with the same floating point
  predictor instead of deflate: the same bits in 1-2 % fewer bytes (the four folders 59.6 → 58.7 GB),
  decoded at one thread in 9.1 instead of 14.6 ms/Mpx at 2 m and 9.5 instead of 14.7 at 5 m
  (`tools/sk_tiles.py recompress`: the mirror's 51 304 files in 14.3 min, the cache's 26 242 copies in
  6.5 min). On Slovakia's L band, measured before and after the cache's rewrite in one sitting with
  the same code (d466347), "stitching terrain" fell from 0.112 to 0.095 h (CPU 0.102 → 0.094 h, the
  decode the benchmark predicts for the band's 5 889 Mpx: 0.009 h), 1 % of its 1.70 tile hours; the
  band's wall and tile hours moved within the spread of equal runs, the counts identical (163 of 163).
- The user's decisions: the L band of `countries/slovakia` counted again with the averaged tiles
  (below), and R13 re-baselined (2 804 → 2 801 anchors, 2 407 → 2 405 open, its lines unchanged:
  docs/regression-tests.md).

Measured on this PC while nothing else used its cores (other programs still held 28-36 GiB of its
61.6), under the exclusive lock, the bands on a scratch copy of `countries/slovakia`, each branch on
its own (C1's runs without B2, B2's without C1; `local/country-perf-2026-11-04/stage2/`; the memory
of every run in "Step by step" above):

| M2 band | Base (2026-11-03) | Stage 1 | Stage 1 + C1 | Stage 1 + B2 |
| --- | ---: | ---: | ---: | ---: |
| Counts against the base | | 575/575 identical | 575/575 identical | 575/575 identical |
| Wall of the tiles | 46.8 min | 35.0 min | 37.9 min | 31.8 min |
| Workers (`worker_count`) | 7 | 8 | 11 | 8 |
| Tile seconds | 4.14 h | 3.38 h | 4.12 h | 2.76 h |
| CPU seconds of the tiles | 11.85 h | 11.25 h | 11.51 h | 10.01 h |
| Step 1 (`prepare`) | 1.64 h | | 1.92 h | 1.07 h |
| "stitching terrain" | 0.67 h (median 4.6 s) | | 0.74 h | 0.21 h (median 1.2 s) |
| Median tile / an empty tile | 13.8 / 13.6 s | 11.9 / 11.5 s | 13.8 / 14.8 s | 8.9 / 8.3 s |
| The heaviest tile, E-350000_N-1190000 | 2804 s | 2097 s | 2271 s | 1908 s |
| Machine CPU, mean | 75 % | 92 % | 90 % | 92 % |
| The light part done at | +33 min | +24 min | +20 min | +18 min |
| A worker's private peak per tile, median / max | 2.24 / 3.75 GiB | | 1.89 / 2.46 GiB (OpenBLAS's buffers still in) | |

With OpenBLAS on one thread too, the tile E-360000_N-1190000 (61 M lines) peaked at 714 MiB of
private bytes (2.81 GiB in the user's run), 173 MiB of them before its step 1.

| L band | Base (2026-11-03, the M + L run) | Stage 1 + B2 |
| --- | ---: | ---: |
| Counts against the base | | 162/163 identical (E-360000_N-1200000: 6 of its 402 225 769 lines in other keys, its lines, spots and spot records equal) |
| Wall of the L tiles | 38.2 min (M's tiles beside, 6 workers) | 18.6 min (12 workers) |
| Tile seconds | 2.17 h | 1.51 h |
| Step 1, median per tile / total | 22.2 s / 0.94 h | 8.3 s / 0.38 h |
| "stitching terrain" | not recorded (one tile alone: 11 s) | 0.08 h (median 1.9 s; one tile alone: 3 s) |
| Median tile / an empty tile | 25.9 / 20.1 s | 11.0 / 9.7 s |
| The heaviest tile, E-360000_N-1200000 | 2101 s at 4 threads | 1116 s at 24 threads (A1 and F8c too) |
| Tile files read, E-460000_N-1240000 | 1435 MB | 91 MB |

One tile alone (exclusive, 3 threads), before and after B2: L E-460000_N-1240000 24 → 12 s
(stitching 11 → 3 s), M2 E-300000_N-1230000 20 → 12 s (4 → under 2 s), the counts equal. The strips
of C1 cost step 1 0.7-1.0 s more on a tile whose gaps FABDEM fills (its gap filling and stitching
in strips) and nothing on a tile without gaps (two interleaved rounds per tile, exclusive).

What it shows:
- B2 did what it should: M2's tile seconds 3.38 → 2.76 h and its wall 35.0 → 31.8 min with the same
  8 workers, L's step 1 0.94 → 0.38 h (with stage 1's border gaps: the base L run had neither), an
  empty tile 11.5 → 8.3 s in M2 and 20.1 → 9.7 s in L.
- C1 did what it should for the memory: a tile's working set peak, the RAM it holds, 1.21 / 2.80 →
  0.89 / 1.36 GiB (median / max, M2); its private bytes 2.2-3.1 → 0.7-0.9 GiB with the OpenBLAS fix,
  most of that drop the reservations. But on this PC, with 27-34 GiB free, the cores, not the
  memory, bound the run: `worker_count` gave 11 workers on 12 physical cores, which slowed every
  tile (3.38 → 4.12 h, the strips' extra second on border tiles included) and the run (37.9 min
  against 35.0 with 8). It pays on a machine whose memory sets fewer workers than cores: this PC
  with its programs open (26 GiB free give 12 workers instead of 7). With 32 B/px, `worker_count`
  gives 12 workers here whenever 25 GiB are free; how many workers these 12 cores carry best is for
  stage 3 to measure (a cap below the physical cores would follow from it, not a guess).
- The floor of a band is still its heaviest tile (M2 1908 s, L 1116 s); with B2 the light part ends
  earlier (+18 min), so the heavy tile gets the idle cores sooner.

**The L band counted again** in the user's `countries/slovakia` with C1 and B2 together (the user's
decision; the old tiles, cube and manifest kept in `local/country-perf-2026-11-04/stage2/L-before-recount/`):
162 of 163 tiles identical to before and the same 6 lines of E-360000_N-1200000 in other keys as in
B2's run alone, so C1's strips moved no count; 18.3 min with 12 workers (`worker_count` at 32 B/px:
1.6 GiB each), 1.52 h of tile seconds, step 1 0.40 h (a median of 8.9 s; FABDEM's gap filling in
strips 0.05 → 0.09 h against B2 alone), the heaviest tile 1094 s; the cube built again with the
totals of before (1 183 773 337 lines, 3 679 609 spots).

Open: the worker count of this PC (above: stage 3's W1); the app's phase and quick-lane processes
reserve the same OpenBLAS buffers, which costs them no RAM (and on the VPS, Linux, no limit either);
the tiles' `io` counters, the process's file reads and writes, do not see memory-mapped files: with
step 1 in strips a tile writes 0 MB by them (the L band's recount: a median of 168 MB read, 0
written), and with B2 the reads barely moved in M2 (a median of 266 → 256 MB per tile) while the
tile files read fell to a third, so a tile's disk is to be measured another way (stage 3's B4); the
Hugging Face upload of the Slovak tiles carries the averaged folders (about 42 % more bytes).

### Done, stage 3 (2026-11-05, wave 1: branches `country-perf-3-relief` and `country-perf-3-workers`)

- **A3, the weights of a first band from the relief** (`country._set_weights`, `_relief_weights`; the
  module `relief.py`, moved from `tools/perf_country.py`, which calls it now): when a pending tile of
  a run's bands lies under no done tile (a new country's first run, or a first run stopped and run
  again), every pending tile of the run weighs `RELIEF_LINES` (7e6) × (the km² of slopes of
  `RELIEF_DEGREES` (45°) or more at 30 m in its core) ^ `RELIEF_EXPONENT` (1.65), from Copernicus
  GLO-30 (the catalogue's `europe` layer) in blocks of about 1 km whose centre lies inside the
  outline and the core; otherwise the line weights of before, a tile under done tiles of 0 lines
  keeping its real 0. Set after the run's question and before the prefetch, since the relief may
  download GLO-30 tiles: 9-13 s for Slovakia (15 cached tiles, 653 MB). A failure leaves the order
  of before, with a warning; no schema change (manifest v2's `weight`).

Choosing the proxy on the user's done tiles; each cell: Spearman of the proxy against the tiles'
lines, the 5 tiles of most lines among the proxy's first 5, the 10 among its first 10:

| Band (tiles) | Line weights of before | km² of 45° slopes (chosen) | relief × that km² | pairs at 40° | relief, max |
| --- | ---: | ---: | ---: | ---: | ---: |
| S (2122) | 0.511 | 0.546, 4/5, 6/10 | 0.545, 4/5, 6/10 | 0.539, 4/5, 6/10 | 0.487, 2/5, 5/10 |
| M (575) | 0.760 | 0.749, 4/5, 8/10 | 0.747, 4/5, 8/10 | 0.764, 4/5, 9/10 | 0.709, 4/5, 5/10 |
| L (163) | 0.899 | 0.896, 5/5, 8/10 | 0.897, 5/5, 9/10 | 0.889, 4/5, 9/10 | 0.875, 4/5, 7/10 |
| M2 (575) | 0.731 | 0.741, 4/5, 7/10 | 0.744, 4/5, 7/10 | 0.740, 4/5, 7/10 | 0.718, 4/5, 5/10 |

The relief ranks a band's tiles as well as the lines of the other three bands did, and better at
the top (M2's second heaviest tile, 318 M lines, is 5th by the line weights and 2nd by the relief);
60°, the anchors' angle of S, M and M2, hardly occurs at 30 m. The exponent is a fit of log lines on
log km² over M's, L's and M2's tiles with lines (1.64), the factor the median at that exponent over
their tiles of a million lines or more; the km² alone decides the claims' order and the exponent
alone which tiles are heavy (`HEAVY_SHARE` of the largest weight: a km² of at least 0.16 of the
largest). Heavy, each band as its own run: S 9 (8 of the 41 heavy by their own lines; by the line
weights 32, 8 of the 41), M 4 (4 of 5; 8, 3 of 5), L 4 (3 of 3; 2, 2 of 3), M2 4 (3 of 3; 9, 3 of 3).

Measured: the L band of a scratch copy with every band pending and no weights (a new country), 12
workers, the exclusive lock:

| L band, a first run | Rowid order (main b39841b) | Relief weights (A3) |
| --- | ---: | ---: |
| Counts identical to the user's | 163/163 | 163/163 |
| Weights at the start | none | 112 of 163 tiles above 0, in 13 s |
| Wall of the tiles | 19.6 min | 18.8 min |
| The heaviest tile, E-360000_N-1200000 | claimed 37th: +0.9 → +19.6 min, 1121 s | claimed first: +0.0 → +18.8 min, 1127 s |
| E-340000_N-1200000 | 38th: +1.1 → +10.1 min | first: +0.0 → +9.9 min |
| Tile seconds / CPU seconds | 1.56 / 5.42 h | 1.61 / 5.45 h |
| The light part done at | +6 min | +7 min |
| Free RAM: at the start / the least | 31.9 / 23.3 GiB | 31.2 / 21.4 GiB |
| All workers, private / working set: peak | 7.4 / 9.7 GiB | 9.4 / 11.2 GiB |

On L alone the rowid order reaches the heaviest tile early (37th of 163), so the gain is 0.8 min.
On M + L, where the rowid order claims every M tile first, it is 2.7 min: 31.9 → 29.2 min, L's
heaviest tile starting at once instead of at +10.9 min (the table in "Step by step").

That is the relief's whole gain, and a replay had promised far more. Replaying each claim order with
the user's tile seconds gave M + L at 12 workers 29.5 → 18.6 min and all four bands 92.7 → 65.1 min.
A replay keeps each tile's seconds, and they are not fixed: L's heaviest tile took 1094 s in L's own
run, 1259 s in the rowid M + L run, its last 9.7 min alone, and 1751 s with the relief, beside 10-11
other tiles for its first 22 min. The tiles' CPU stays 8.7-8.9 h in any order, so a better order only
fills the machine sooner (90 → 94 %, the median tile 8.9 → 10.3 s) and shortens the tail of one tile
(9.7 → 7.4 min). A first run of all four bands was not measured; the replay is no estimate of it.
A replay of the claims with fixed tile seconds overstates a change of order (37 % promised, 8 % measured).

45° or 30° (the user's request, 2026-11-05: on the done tiles, then by those M + L runs, with the
constants fitted again for 30°: `RELIEF_LINES` 1.2e4, `RELIEF_EXPONENT` 1.85). **45° stays.** The two
angles tie on the wall, and 30° is worse on everything else:

| | km² of 45° slopes | km² of 30° slopes |
| --- | ---: | ---: |
| Wall of the tiles, M + L | 29.2 min | 29.2 min |
| Spearman against the lines: S, M, L, M2 | 0.546, 0.749, 0.896, 0.741 | 0.503, 0.723, 0.869, 0.715 |
| The 5 tiles of most lines among the first 5: S, M, L, M2 | 4, 4, 5, 4 | 2, 2, 1, 2 |
| The 10 tiles of most lines among the first 10: S, M, L, M2 | 6, 8, 8, 7 | 3, 6, 6, 5 |
| The 20 tiles of most lines among M + L's first 12 claims | 12 | 6 |
| The exponent: pooled (M, L, M2 each) | 1.64 (1.47, 1.84, 1.78) | 1.83 (1.48, 2.58, 2.13) |
| The factor: pooled (M, L, M2 each) | 6.8e6 (6.7e6, 7.6e6, 6.5e6) | 1.2e4 (1.9e4, 5.9e3, 1.5e4) |
| The largest tile as predicted, M lines: L (402 counted), M (202) | 452, 298 | 34, 10 |
| Heavy tiles of M + L | 8 | 60 |
| Heavy tiles of all four bands in one run (9 by their own lines, all among them) | 16 | 86 |

Slopes of 30° at 30 m lie over every mountain range, so most of the hills reach a fifth of the
largest km², where the heavy line falls at exponent 1.85; the Tatras' walls stand out only at 45°.
The tie is L's heaviest tile: it ends the run at both angles, and both claim it in the first second,
30° as the 6th by chance, since the L tiles' four times the area put them first on M + L. In a run
of all four bands the replay's order puts M2's two heaviest tiles 19th and 80th at 30°, 3rd and 6th
at 45°.

Open: one factor for every band over-predicts S (in a run of all bands four S tiles of the Tatras are
heavy for their 25 s each: harmless); the fit is Slovakia's (the claims follow the km² anywhere, the
heavy set depends on the exponent); `_heavy_weight` takes the largest weight of the run's bands over
their done tiles too, so after a first run stopped midway a later run's line weights are compared
with the done tiles' relief weights (both about lines, within a factor of 2 at the top).

- **W1, the light tiles' cores** (`LIGHT_CORES` 2 → 1 in `_threads`; `worker_count` unchanged: no
  cap below the physical cores). 19 band runs on scratch copies (2026-11-04 20:17 to 11-05 06:37,
  the exclusive lock, repeats within 0.2 min), every tile's counts identical to the user's: M2
  575/575 in 9 runs (the first check of C1 and B2 together on M2), L 163/163 in 3, S 2122/2122 in 2
  (C1 on S). The machine stood at 91-99 % of its 24 logical cores in every M2 and L run, so the
  worker count moved the wall by 3 % at most (M2 33.5 / 33.7 / 34.4 min at 8 / 10 / 12 workers, L
  17.8 / 18.2 / 18.3): fewer workers only move cores from the light tiles to the heaviest ones, which
  end the band. A light tile's worker used 1.2-1.4 logical cores on average (about 2 in step 1's
  bursts), while A1 reserved 2 per light tile: at 12 workers M2's three heavy tiles got 2 threads
  each (the heaviest at 1.8 cores, 16 M pairs a minute) until the light part ended at +15 min. Their
  tail alone checks 6-7 M pairs per core and minute against 9-11 beside light tiles, so the wall
  follows the heavy tiles' pairs done when the light part ends; with one core per light tile they
  get 5-7 threads.

| Choice (this PC, scratch copies) | M2 | L | S |
| --- | ---: | ---: | ---: |
| Main of 2026-11-04: 12 workers, `LIGHT_CORES` 2 | 34.4 / 34.3 min | 18.3 min | |
| A cap at 8 workers, `LIGHT_CORES` 2 | 33.5 min | 17.8 min | |
| **`LIGHT_CORES` 1, no cap (taken)** | **32.5 / 32.7 min** | **17.8 min** | **29.3 min** |
| `LIGHT_CORES` 1 and a cap at 8 workers | 31.7 min | | 32.6 min |
| `LIGHT_CORES` 0 (the heavy tiles share every core), 12 workers | 32.8 min, the light tiles slower | | |

| M2's heaviest tile, per 10 min of its pair search: threads / cores used / M pairs a minute | Main, 12 workers | `LIGHT_CORES` 1, 12 workers |
| --- | ---: | ---: |
| 1st 10 min | 2.0 / 1.8 / 16 | 5.2 / 3.5 / 30 |
| 2nd 10 min | 8.1 / 6.7 / 66 | 9.2 / 6.6 / 69 |
| 3rd 10 min | 14.9 / 11.7 / 84 | 17.0 / 13.5 / 90 |
| The rest, alone | 24 / 19.2 / 119 | 24 / 19.4 / 117 |
| Its pairs checked when the light part ended (of 2101 M) | 446 M at +15 min | 725 M at +17 min |

A cap is not taken: on top of the new split it saves M2 another 0.8-1.0 min but costs the S band 3.3
min (a band of light tiles takes every worker it gets: 29.3 min at 12 workers, 32.6 at 8, the
machine at 80 and 62 %), and a run of the whole country is mostly light tiles (S is 2122 of its 3435).
Open: more workers than physical cores for a band of light tiles (S at 12 workers left the machine at
80 %); holding light claims back while heavy tiles run (by the measured rates at most about 3 min of
M2); the heaviest tile stays the floor (M2 1901-2063 s, L 1069-1094 s), so splitting it (A4) is the
next lever.

### The recommendation: one core per light tile and no cap, and how to fit it to a country and a computer

**The recommendation, the user's choice of 2026-11-05 among the options above: `LIGHT_CORES` 1 and the
workers `worker_count` gives, with no cap.** The reasons:

- A country is mostly light tiles (S is 2122 of Slovakia's 3435), and a band of light tiles takes
  every worker it gets: a cap at 8 wins 0.8-1.0 min of M2 and loses 3.3 min of S.
- The split costs a band without heavy tiles nothing (`_threads` reads it only for a heavy tile), and
  in a band with heavy tiles it moves their pairs out of the tail, where a core checks 6-7 M pairs a
  minute, into the light part, where it checks 9-11.
- Beyond it nothing is left to win: with `LIGHT_CORES` 0 the heavy tiles got more threads but no more
  cores, since the system shares a full machine thread by thread, and the light tiles ran slower.
- It is scheduling only: no count depends on it, so a wrong value costs minutes, never results.

These values come from one country and one computer: Slovakia, whose lines gather in the Tatras, on
12 physical and 24 logical cores with 25 GiB or more free. The tables say what is measured; the rest
is read from how `_threads` and `worker_count` work, to be checked with one band (below) before a
long run.

| A country's relief | What ends a band | What to expect | What to do |
| --- | --- | --- | --- |
| Lines gathered in a few massifs: a few heavy tiles among many light ones (Slovakia: measured) | The heaviest tile | The split pays a few %, the worker count hardly matters | The defaults |
| Gentle everywhere, no tile heavy (measured on a band like that, S) | The light tiles: their seconds over the workers | The split plays no part, every worker counts, the machine stays below full (S at 12 workers: 80 %) | Every worker the memory and the cores allow, no cap; more workers than physical cores are untested |
| High relief in most tiles: more heavy tiles than workers, the Alps or Norway (not measured) | The heavy tiles together: their CPU seconds over the cores | No light tile holds cores back, so the split plays little part; each tile runs on few threads, where a core checks the most pairs | No cap; check one band |

Which row a country is shows at the start of its first run: `manifest.sqlite` holds each tile's
`weight`, from the relief, and the tiles of at least `HEAVY_SHARE` of the largest are the heavy ones
(Slovakia: 4 of M2's 575). A handful is the first row, none the second, more than the workers the
third. The relief's constants are fitted on Slovakia: in another country the order of the claims
holds (it follows the km² of steep slopes), while which tiles are heavy depends on `RELIEF_EXPONENT`.
A tile without slopes of 45° at 30 m weighs 0, so in a gentle country most tiles keep the rowid order
among them. Later bands weigh by the lines counted, so a poor fit costs one band's order at most, and
the order is worth little in any case: 4-8 % of the wall in Slovakia, measured.

| A computer | What sets the workers | What to expect | What to do |
| --- | --- | --- | --- |
| Memory for a worker on every physical core (this PC with 25 GiB free for M2, 12 × 2.1 GiB: measured) | The physical cores | A full machine: the split matters, and 8 to 12 workers lie within 3 % | The defaults |
| Less memory: `worker_count` below the physical cores (7-8 workers before 32 B/px: measured) | The memory free when the run starts | The idle cores go to the heavy tiles under either split (6 threads instead of 5 at 7 workers of M2); a band of light tiles gains from every worker added | Close other programs before a run |
| Fewer cores, two logical per physical (the 5650G: 6 workers, 12 logical; not measured) | The physical cores | A heavy tile beside five light ones takes 7 threads instead of 2 | The defaults; check one band |
| One logical core per physical one (not measured) | The physical cores | Every tile gets 1 thread, a heavy one too: `LIGHT_CORES` 1 leaves it nothing, so here a cap below the cores may pay | Measure a cap on one band |
| A slow disk for `work/` (the Unraid array: `bench` on the 5650G) | The disk | Step 1 waits on I/O, the machine stays well below full, and more workers do not help | The data and `work/` on an SSD |

`COUNT_PIXEL_BYTES` is measured on bands without a surface model; a country with one holds about
twice the grids in its work folders (`_disk_bytes` counts them): compare the tiles' private bytes with
the budget after its first band, and the machine's free RAM in the timeline. A tile's working set may
pass the budget harmlessly since a worker keeps its grids' views (M2's largest: 2.28 against 2.1 GiB),
which count the same pages twice.

To check a country or a computer before a long run: count one band that holds a heavy tile, the
smallest that does (L in Slovakia: 18 min), on a scratch copy of the country's folder, at the default
workers and at about two thirds of them:

    python findaline.py country run <id> --bands L --processes <N> --yes --data-dir <scratch>

Compare the walls, not the tile seconds, which grow with the workers as the tiles slow each other
down. The timeline `logs/samples-*.csv` tells the rest. A machine at 90 % or more with both walls
within a few % is bound by its cores: leave the defaults. Well below that, look at the disks' MB/s and
the free RAM before adding workers. A band that ends on one tile long after the light part
(`running_tiles` at 1-3 for most of the run) gains from the split, not from more workers:
`LIGHT_CORES` is a constant of `country.py`, and each value is one more run of that band.

### Done, stage 3 (2026-11-05, wave 2: branch `country-perf-3-other`)

- **B4, what "other" holds and what a tile writes** (on `LIGHT_CORES` 1; the counts of S, M2 and L
  identical to the user's tiles; R13, R14 and R16 unchanged). S 29.3 → 24.5 min, M2 32.5 → 31.9, L
  17.8 → 16.6 min, and what a band writes to the disks 685 → 4 GB, 290 → 6, 65 → 1 GB. S
  gains most since its wall is its light tiles' seconds over the workers; M2's and L's end is their
  heaviest tile, which gains only the cores the light tiles free sooner.

"other" is the time of a tile between the progress bars: in W1's runs a median of 0.88 s in S, 1.61 in
M2 and 2.77 in L, about twice what a tile takes alone. Its parts, from cProfile while no bar runs, 12
processes at once on this PC, seconds per tile before → after:

| Part of "other" | S | M2 | L |
| --- | ---: | ---: | ---: |
| The cache index: SQLite, a connection per data tile in `cache.state` | 0.116 → 0.029 | 0.458 → 0.038 | 1.279 → 0.047 |
| The outline's test of each data tile, 0.7 ms each | 0.021 → 0.026 | 0.114 → 0.036 | 0.372 → 0.047 |
| `gc.collect` before the folder goes | 0.118 → 0.001 | 0.126 → 0.003 | 0.107 → 0.001 |
| The gaps' scan (`_gaps_rows`) | 0.124 → 0.088 | 0.163 → 0.134 | 0.103 → 0.087 |
| The flush of the filled mask | 0.051 → 0 | 0.107 → 0 | 0.061 → 0 |
| The mosaics' NaN or NODATA fill before the bar | 0.097 → 0.092 | 0.106 → 0.155 | 0.091 → 0.106 |
| Memmaps created, `np.load` | 0.051 → 0.049 | 0.073 → 0.052 | 0.077 → 0.050 |
| Paths, `exists` | 0.020 → 0.015 | 0.064 → 0.040 | 0.163 → 0.085 |
| Thread pools (`each_layer`) | 0.025 → 0.017 | 0.110 → 0.032 | 0.062 → 0.011 |
| The sea's check | 0.022 → 0.002 | 0.034 → 0.002 | 0.019 → 0.002 |
| The CRS, `transform_bounds` | 0.015 → 0.015 | 0.016 → 0.016 | 0.015 → 0.016 |
| The rest (after: closing the views kept and deleting, moved in from the cleanup) | 0.064 → 0.091 | 0.087 → 0.122 | 0.109 → 0.132 |
| Sum in cProfile | 0.72 → 0.43 | 1.46 → 0.63 | 2.46 → 0.58 |

Without cProfile, the same tiles under the same load: "other" a median of 0.78 → 0.39 s in S, 1.37 →
0.61 in M2, 2.80 → 0.52 in L, whole tiles 127 → 108 s, 99 → 84 and 98 → 84. Around the clock a tile
takes 0.002 s before it and 0.005 s after it, the cleanup 0.16 s → 0; a worker's first tile of a band
costs 1-3 s once more for its plan. What is left is inherent or small.

What changed: `cache.states` (the tiles' answers on one connection per top-level folder, for
`prepare_layer` and `water_body_mask`); `tilings._outline` (`shapely.prepare` on the copy `project`
makes); a new mask is all False, so strips with nothing to mark are not written (`_gaps_rows`,
`near_rows`, `_fill_water_rows`, `_border_gaps_rows`, `coast.sea_mask_rows` inland), and no lake to
fill labels nothing; `TileWork.loop(freeze=True)` (what a worker's first tile left alive is frozen,
so a collection walks that tile's objects only); and the disk:

| A tile alone (the machine's disk counters, the idle rate taken off, 30 s of settling included) | S | M2 | L |
| --- | ---: | ---: | ---: |
| The process's own writes (the meta's `io`) | 0.1 MB | 0.2 MB | 0.3 MB |
| Written, before | 270-282 MB | 376 MB | 509-570 MB |
| Written, with the flushes off and nothing else | 231-319 MB | 320-335 MB | 269-589 MB |
| Written, with the views held | 0-0.5 MB | 0.2-0.8 MB | 2-6 MB |
| Read: from the disks / by `io` | 50 / 62-73 MB | 71 / 195 MB | 37-42 / 63-128 MB |
| The work folder | 308 MB | 427 MB | 488 MB |

On Windows a mapped file's written pages go to the disk within seconds of the last view that wrote
them closing, also for a file deleted soon after: four grids of 150 MB wrote 600 MB with their views
closed 3 s before the delete, and 2 MB with the views open until just before it. So a worker keeps
each grid's view (`mosaic.flush_grid`, `HELD_GRIDS`, set by `country worker` only) until
`TileWork._remove_grids` closes them and deletes the folder at the end of `count`; the app and
`--processes 0` flush as before. `file.truncate` is no way out: extending a file with it zero-fills on
Windows and is slower. The meta's `io` stays as it is: it counts what GDAL reads through the system's
cache and never saw a mapped grid; `country profile` says so and gives the run's disks in GB. A Linux
worker was not measured.

The cost is in the working set: a tile's at most 1.36 → 2.28 GiB in M2, 1.23 → 1.86 in S, 1.12 → 1.77
in L, the workers' peak 13.0 → 20.6, 18.5 → 22.1 and 10.9 → 14.8 GiB. A process's working set counts a
page once per view: a grid of 400 MB written through a view kept open and read through a second took
the working set 0.40 → 0.78 GiB and the machine's memory in use 31.05 → 31.06 GiB. So the machine
moved far less: memory in use 35.4 → 36.6 GiB on average in S with the same peak of 45.4 GiB, the
least free RAM unchanged at 16.2 GiB; M2's fell to 18.7 from 19.8-21.2 GiB. A tile's working set now
passes its budget (S 1.86 against 1.6 GiB, M2 2.28 against 2.1) while its private bytes stay at half of
it, so `COUNT_PIXEL_BYTES` stays. Under memory pressure the system should write those pages out as it
did before; that case was not measured.

The surface model, which Slovakia's bands have not, went through real `country worker` processes on a
scratch copy of the band study's `sk-fatra` (surface model, water and gaps filled), with the views held
against main's flushed ones: the bands L1-5m55, S1m60 and M2m60, 39 tiles and 3 735 026 lines, every
tile's counts identical and no tile failed. Its largest tiles, 38.5 Mpx at 1 m with a budget of 1.65
GiB, held 0.82 GiB of private bytes and a working set of 2.16 GiB (1.05 with the views flushed).

Open, both outside B4's brief, and both done in wave 3 below:

| The time of a stage that a tile may not need | S | M2 | L |
| --- | ---: | ---: | ---: |
| Prominence and drop, of the band's tile seconds | 2.37 h, 49 % | 0.40 h, 12 % | 0.10 h, 6 % |
| Of it in tiles with no line (S 1700 of 2122, M2 385 of 575, L 75 of 163) | 1.55 h | 0.13 h | 0.02 h |
| Area coverage (a tile inside the outline has a mask all True) | 0.38 h | 0.15 h | 0.03 h |

`search._anchors` computes prominence and drop for every anchor before the pair search, and
Slovakia's bands set no limit on them, so a tile with no line never uses them.

### Done, stage 3 (2026-11-05, wave 3: branch `country-perf-3-lazy`)

- **B5, the two cheap changes of wave 2's open list**, both in the count only, the app's search on its
  old path. The anchors' values at a tile's first line: with no limit on them (`min_prominence`,
  `min_prominence_both`, `min_drop`) `search._anchors(deferred=True)` leaves prominence and drop out,
  and `find_valid_lines` takes a callable, asked once by the first evaluated part with a valid line
  (`_sink_lines` puts the bar of the pairs back after it). A full mask inside the country: a tile
  whose grid lies inside the outline (`Plan.border` False) skips the burn, and skips the count of its
  coverage, which only one line of its log read. Every tile's counts identical to the user's: S
  2122/2122, M2 575/575, L 163/163. No stored data changes.

| Hours of tile seconds | S, B4 | S, B5 | M2, B4 | M2, B5 | L, B4 | L, B5 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Prominence and drop | 2.37 | 0.99 | 0.40 | 0.28 | 0.10 | 0.08 |
| Area coverage | 0.38 | 0.09 | 0.15 | 0.05 | 0.03 | 0.02 |
| All the other stages | 2.14 | 2.62 | 2.87 | 2.81 | 1.43 | 1.51 |
| Sum | 4.89 | 3.70 | 3.42 | 3.14 | 1.56 | 1.61 |

What it shows:

- **S** takes 18.6 min against 24.5 (-24 %), its CPU 6.13 → 4.86 h (-21 %). The estimate was about 15
  min, for two reasons. The two stages lost 1.67 h of 4.89, 34 % against the estimate's 40 %. And the
  other stages rose 0.48 h, as tile seconds do when tiles compete, since a worker now spends most of
  its time in step 1 beside eleven others doing the same.
- **M2** takes 30.4 min against 31.9, its heaviest tile 1826 s against 1913: the light part ends two
  minutes sooner and leaves that tile the cores. Its CPU barely moves, 10.24 → 10.13 h.
- **L** does not move. Its first run took 17.6 min against B4's 16.6, so the code before was counted
  again that afternoon on the same copy: 17.4 min, then this code again, 17.1 min. All three have the
  same counts and 5.34-5.37 h of CPU. Equal code moved by a minute within the day, so B4's 16.6 min was
  a good run, and a band ended by one tile should be compared over more than one run. The last run
  shared the machine with another session's code and came out the fastest.
- **Memory**: the prominence's peak now stands beside the pair search's instead of before it. A tile's
  private bytes reach 1.23 GiB in S (1.07 before) and 1.15 in M2 (0.99), under the budgets of 1.6
  and 2.1 GiB; its working set 2.09 and 2.41 GiB (1.86, 2.28), the pages counted once per view.

Left of the stage: 0.99 h of S, 0.28 h of M2 and 0.08 h of L in tiles with lines, where only the
anchors of those lines need the values.

## Round 5 (2026-11-07/08): the country layer, continued

Slovakia's pilot again, on this PC (12 cores / 24 threads, 61.6 GiB), from main d466347 (round 4's end with the
no-fall zone and the A-frames, which change nothing at 0 / 0). Three stages: measurements without code (stage 1),
count-preserving code in five branches, each measured against its own base (stage 2), and the recount bundle
(stage 3: cube v2, step 1 per group of tiles, the surface model, the superset; docs/roadmap.md, "Country layer").
Every run under the exclusive lock on a scratch copy of `countries/slovakia` or `countries/sk-sulov`, the cache a
junction to the real one, a dead proxy in the runs' environment (the cache's index unchanged by every run), the
counts compared tile by tile with the user's tiles (`countcube.load_tile`, every array). The runs, their logs and
timelines are in `local/country-perf-2026-11-07/` (`stage1/<item>/`, `stage2/<item>/`).

### The user's decisions (2026-11-07)

- **The superset goes into Slovakia's cube** (the no-fall zone of 5 m and A-frames of 2 m): the count mode takes the
  ladder of zones in stage 2 (Z1 below), cube v2's word B keeps the two values per line (stage 3, wave A), and the
  recount counts with `options.end_zone` 5 and `options.anchor_lift` 2, so no tile is counted twice.
- **The band study is unblocked**: its areas counted in the PC's idle time between the measurements, so its profile
  is ready for the recount.
- **The order**: stage 1, then 2, then 3. The PC was free for 40 hours: every measurement under the exclusive lock,
  A/B on the same day and the same base commit.
- **The surface model (the DMP)**: in the recount bundle, with its cost measured first (D1 below).
- **A report page at the end of the round**, for the user and anyone outside the project.

### Stage 1: what was measured (main d466347, no code)

| Item | Measured | Result |
| --- | --- | --- |
| W1 | The first run of all four bands in one `country run` (3435 tiles pending, relief weights for all, 12 workers) | 64.7 min from its start, 64.0 of tiles, 11.93 tile hours, 22.27 CPU hours, the machine at 98 %; twelve tiles running until +60.1 min, then M2's Tatras tile E-350000_N-1190000 alone for 4.1 min (3840 s, 16 425 CPU s); counts identical (S 2122/2122, M 575/575, L 163/163, M2 575/575); 1 183 773 337 lines, 3 679 609 spots |
| D1 | sk-sulov's four layer bands with the surface model (`nmpt: mark`) and without, A/B/A/B | 1.30× the tile seconds (175.2 against 134.7 s), 1.18× the CPU seconds, 1.22-1.24× the wall; all of it in step 1 (2.0×: the obstacle surface in "other" +12.6 s, the surface's gap filling +8.0, its stitching +6.0); the same lines and spots, only the trees flag moves (89-98 % of the lines over trees per band); a tile's private peak the same, its working set +36 % in S |
| C4 | Where M2's and L's heaviest tiles spend their seconds, each alone on 24 threads, timers in a worktree | M2's 1012 s: `_pairs`' first pass 27 %, its second pass (the anchors over 1024 pairs, all again) 13 %, `_evaluate` 35 %, the numpy around it 10 %, `covered_pixels` 2 %, the counter 9 %; L's 729 s alike; a valid line's pixels walked about 3.75 times; numba's OpenMP threads spinning through the serial numpy: 19 % of the tile's CPU (21 % in L) |
| C5 | The counter's share of the tiles (W1's meta, no run) | 1.69 % of all tile seconds (S 0.01 %, M 1.69, L 2.89, M2 2.42 %); 4-5 % of the heaviest tiles, 6-7 % when M2 runs alone: 120-190 s of serial numpy on the critical path |
| I1 | The S band of a 30 × 30 km box near Opole (210 sheets) read from the network share Z: against the local disk | Not bound by the link at 12 workers (36-43 MB/s on average of the 150-170 MB/s 12 readers get); the stitching per tile 1.36 s on a first read, 0.85 s again, 0.71 s locally, tile seconds +10 % and +3 %; the counts equal; the one real cost the prefetch's `prune`: 1503 `os.path.exists` in 18.5 s with the share's metadata cold (I2). LERC_ZSTD decodes 3.3-4× faster than deflate on one thread, 1.2-1.8× on eight, `build_mosaic` 13-25 % faster |
| W2 | The S band at 16 workers against 12 (`--processes 16`) | 18.3 min both, the wall to the second; tile seconds 3.61 → 4.80 h, CPU +11 %, all workers' private peak 17.4 → 23.7 GiB: no rule for `worker_count` |
| W4 | W1 again with `OMP_WAIT_POLICY=PASSIVE`, and sk-sulov without and with it | below: the item "omp" |

What the stage told: an all-bands run is the work of 24 busy logical cores, its tail one tile of 4.1 minutes, so
the split of the heaviest core (W3) was not taken and the work itself became the target: the heavy tiles' second
pass and their single-threaded numpy (C4), the spinning threads (W4), prominence and drop of every anchor (round
4's leftover), and step 1 of the light tiles (S: 63 % of its tile seconds).

### Stage 2: the five branches (each count-preserving, the counts identical tile by tile)

- **omp** (tag `history/perf5-omp`): numba's OpenMP layer (vcomp140 on Windows) keeps its threads spinning after
  each parallel region: through 15 s of serial numpy between two kernels a tile's 7 other threads burnt 6.2 CPU
  seconds, none with `OMP_WAIT_POLICY=PASSIVE`. With PASSIVE (or `NUMBA_THREADING_LAYER=workqueue`, the same within
  one run) sk-sulov's four layer bands took 19 % fewer CPU seconds and 6 % fewer tile seconds with cores free, and
  the first all-bands run 5.4 % fewer CPU seconds (22.27 → 21.08 h, all in the heavy tiles' pair search) at a wall
  within the spread of equal runs (64.7 → 63.7 min). PASSIVE is set in the workers' environment
  (`country._worker_env`, the caller's own value wins). Until then a tile's CPU seconds held the spinning, so
  compare CPU seconds of runs at the same load only (the same S tiles: 4.86 CPU-h alone at 84 % against 3.93 inside
  the all-bands run at 98 %).
- **C1 and Z1** (tag `history/perf5-anchors`): prominence and drop of the lines' anchors only.
  `linesearch.LazyAnchorValues` computes, part by part, the anchors of the part's passing lines not known yet, each
  once; after `SUBSET_CALLS` (4) computations the next takes every useful anchor not known yet in the rows a line of
  the pairs still to be evaluated can reach. `terrain.prominence` and `terrain.drop` take `crop=True` (the part of
  the grid within reach of the given anchors), and a crop across the grid's width is a row slice of the grid, not a
  copy. A subset gets the values it has among all the anchors, bit for bit. Z1: the count mode passes the search's
  ladder of end zones, so each sink part carries `lift_needed` and `lift_no_zone` for cube v2 (nothing changes at
  0 / 0; on sk-sulov-ends at 5 m / 2 m no cost beyond the spread: 274-276 tile seconds with the ladder against
  268-295 without it). A third commit breaks a reference cycle that kept a count's memory-mapped grids alive until
  the cyclic collector ran (Windows then refuses to open the file for writing: tests/test_country.py's module
  fixture failed). In the squash, C9's blocks no longer filter the found pairs before the values are asked, so the
  merge asks the lazy values with the passing pairs only, as C1's branch did (`linesearch._evaluated`; without it
  `tests/test_count_mode.py::test_count_tile_without_a_line_computes_no_anchor_values` fails).
- **C2 and C7** (tag `history/perf5-step1`), step 1 of the light tiles (`sources/filling.py`). C2, a dry tile: the
  water body mask written without its reprojection when one tile of the mask holds one category all around the
  grid (858 of 2122 S tiles, 62 of 575 M, 42 of 575 M2, 1 of 163 L, each equal to the built mask), and the strips
  with no sea zone and no lake left out of `fill_water`. C7, a border tile's gap filling: the median's two middle
  values in the same passes, the rings' dilation only near the gaps, int32 keys, and no border gaps while no
  neighbour's rough boxes reach the grid (148 of S's 345 border tiles with gaps: the Hungarian and Ukrainian
  border).
- **C3** (tag `history/perf5-stitch`), the stitching (`sources/mosaic.py`): a float32 band with NaN as its nodata
  read without GDAL's mask, which decoded every block a second time with `GDAL_NUM_THREADS` above 1; no listing of
  a file's folder on its opening (`GDAL_DISABLE_READDIR_ON_OPEN=TRUE`); where no raster wrote before, such a raster
  on the grid read by GDAL straight into the mosaic's window. On the real cache 0 of 8 008 reads differ.
- **C8, C9 and I2** (tag `history/perf5-sink`). C8: the count mode's pair buffer holds 8192 pairs per anchor
  (`SINK_PAIR_BUFFER`, within `SINK_PAIR_BUFFER_BYTES` 128 MB a slice), so the heavy tiles' anchors need no
  writing pass; the search keeps 1024. C9: the numpy around `evaluate_lines`' kernel (wall angles, which lines
  pass, the table's columns) in blocks of `VALUE_BLOCK` pairs on a thread pool, the table the one of before bit
  for bit. I2: `NewestPerSheet.prune` answers from one listing per folder (`existing`, from `LISTING_FROM` paths
  in a folder) instead of a question per file.

### Step by step: Slovakia's S, M2 and L bands

Each column is one step's own A/B against its own base, measured on this PC under the exclusive lock with 12 workers
on a scratch copy of `countries/slovakia`. Both sides ran on Python 3.15.2, each base in a detached worktree with
its own venv; C3's first runs, which compared main's 3.13 venv with the branch's 3.15, are left out
(`stage2/C3/CONFOUNDED.md`).

- A cell reads "base → step". Several runs of a side are separated by commas; one value stands for all when every
  run gave it.
- The base is d466347 unless the column names another. Both sides ran one after the other unless the column says
  otherwise.
- The first column is round 4's end measured again in this round: every run of d466347 of the band, so its range is
  the spread of equal code.
- "W1 → W4" is PASSIVE inside the all-bands run, its only measurement per band, and so is the last column: the band's
  tiles ran beside the other bands', so their wall and the workers' peak are the run's.
- "The step's stages" are the stages the step works on: C1 prominence and drop, C2 the water mask with sea and lakes,
  C7 the terrain's gap filling with the border gaps, C3 the stitching of the terrain, C8 and C9 the pairs.
- Every run's manifest and tiles' meta are read the same way (`stage2/SQUASH/numbers.json`), and the counts are
  compared with the user's tiles.

| S | Round 4's end (d466347), 6 runs | W1 → W4 (in the all-bands run) | C1 + Z1 (743f8ef) | C2 (385c7b9) | C7 (4f54f28, base C2) | C3 (0b9e402; the runs over two days) | C8 (03d23fb) | C9 (54c1af6, base C8) | All five (318b9a2): W1 → ALL, in the all-bands run |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Counts identical to the user's | 2122/2122 | 2122/2122 → 2122/2122 | 2122/2122 → 2122/2122 | 2122/2122 → 2122/2122 | 2122/2122 → 2122/2122 | 2122/2122 → 2122/2122 | not measured | not measured | 2122/2122 → 2122/2122 |
| Wall of the band's tiles, min | 18.2-18.7 | 52.2 → 51.8 | 18.3 → 15.7 | 18.2 → 16.5, 16.6 | 17.0, 16.9 → 15.6, 15.5 | 18.5, 18.7 → 17.5, 16.9, 17.0 | not measured | not measured | 52.2 → 40.3 |
| Tile hours | 3.59-3.67 | 3.40 → 3.40 | 3.60 → 3.06 | 3.59 → 3.24, 3.25 | 3.34, 3.31 → 3.07, 3.05 | 3.65, 3.67 → 3.43, 3.32, 3.33 | not measured | not measured | 3.40 → 2.08 |
| CPU hours | 4.80-4.85 | 3.93 → 3.93 | 4.81 → 4.25 | 4.81, 4.80 → 4.36, 4.37 | 4.40, 4.39 → 4.11 | 4.81, 4.85 → 4.43, 4.32, 4.32 | not measured | not measured | 3.93 → 2.26 |
| The step's stages, h |  |  | 0.958 → 0.078 | 0.702, 0.706 → 0.385, 0.387 | 0.679, 0.681 → 0.420, 0.423 | 0.420, 0.425 → 0.227, 0.223, 0.223 | not measured | not measured |  |
| Private per tile: median / max, GiB | 0.28-0.29 / 1.23 | 0.31 / 1.23 → 0.31 / 1.23 | 0.29 / 1.23 → 0.28 / 1.09 | 0.28 / 1.23 → 0.28 / 1.23 | 0.28 / 1.23 → 0.28 / 1.23 | 0.29 / 1.23 → 0.28 / 1.23 | not measured | not measured | 0.31 / 1.23 → 0.30 / 0.99 |
| All workers, private peak, GiB | 17.1-19.7 | 11.9 → 11.3 | 19.7 → 5.7 | 17.9, 17.1 → 19.9, 17.6 | 20.2, 19.9 → 18.0, 18.8 | 17.4, 18.1 → 17.1, 19.9, 19.2 | not measured | not measured | 11.9 → 8.7 |

| M2 | Round 4's end (d466347), 3 runs | W1 → W4 (in the all-bands run) | C1 + Z1 (743f8ef) | C2 (385c7b9; base: round 4's B5, 2026-11-05) | C7 (4f54f28; base: C2's run, the day before) | C3 (0b9e402) | C8 (03d23fb) | C9 (54c1af6, base C8) | All five (318b9a2): W1 → ALL, in the all-bands run |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Counts identical to the user's | 575/575 | 575/575 → 575/575 | 575/575 → 575/575 | 575/575 → 575/575 | 575/575 → 575/575 | 575/575 → 575/575 | 575/575 → 575/575 | 575/575 → 575/575 | 575/575 → 575/575 |
| Wall of the band's tiles, min | 30.9-31.8 | 64.0 → 63.0 | 31.8 → 31.2 | 30.4 → 30.8 | 30.8 → 30.6 | 30.9 → 30.6 | 31.0 → 27.4 | 27.4 → 26.5 | 64.0 → 51.9 |
| Tile hours | 3.11-3.25 | 4.15 → 4.08 | 3.25 → 3.02 | 3.12 → 3.01 | 3.01 → 2.89 | 3.11 → 2.96 | 3.11 → 2.92 | 2.96 → 2.93 | 4.15 → 3.40 |
| CPU hours | 10.46-10.51 | 10.21 → 9.35 | 10.51 → 10.39 | 10.13 → 10.48 | 10.48 → 10.30 | 10.46 → 10.35 | 10.48 → 9.23 | 9.18 → 8.89 | 10.21 → 7.47 |
| The step's stages, h |  |  | 0.277 → 0.110 | 0.301 → 0.247 | 0.414 → 0.254 | 0.215 → 0.106 | 1.477 → 1.321 | 1.328 → 1.304 |  |
| Private per tile: median / max, GiB | 0.44-0.45 / 1.12 | 0.46 / 1.12 → 0.46 / 1.12 | 0.44 / 1.12 → 0.29 / 1.48 | 0.45 / 1.15 → 0.45 / 1.12 | 0.45 / 1.12 → 0.43 / 1.12 | 0.45 / 1.12 → 0.45 / 1.12 | 0.45 / 1.12 → 0.44 / 1.12 | 0.45 / 1.12 → 0.44 / 1.11 | 0.46 / 1.12 → 0.32 / 1.24 |
| All workers, private peak, GiB | 10.6-12.7 | 11.9 → 11.3 | 12.7 → 10.1 | 10.4 → 11.6 | 11.6 → 12.8 | 12.1 → 11.6 | 10.6 → 10.9 | 12.2 → 12.5 | 11.9 → 8.7 |

| L | Round 4's end (d466347), 3 runs | W1 → W4 (in the all-bands run) | C1 + Z1 (743f8ef) | C2 (385c7b9; base: round 4's B5, 2026-11-05) | C7 (4f54f28) | C3 (0b9e402) | C8 (03d23fb) | C9 (54c1af6, base C8) | All five (318b9a2): W1 → ALL, in the all-bands run |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Counts identical to the user's | 163/163 | 163/163 → 163/163 | 163/163 → 163/163 | 163/163 → 163/163 | not measured | 163/163 → 163/163 | 163/163 → 163/163 | 163/163 → 163/163 | 163/163 → 163/163 |
| Wall of the band's tiles, min | 17.5-18.2 | 57.0 → 56.8 | 17.5 → 17.6 | 17.4, 17.1 → 17.4 | not measured | 18.2 → 17.3 | 17.5 → 15.2 | 15.3 → 14.4 | 57.0 → 48.0 |
| Tile hours | 1.59-1.65 | 2.29 → 2.27 | 1.59 → 1.57 | 1.57 → 1.57 | not measured | 1.65 → 1.51 | 1.59 → 1.46 | 1.49 → 1.46 | 2.29 → 2.02 |
| CPU hours | 5.51-5.54 | 4.82 → 4.62 | 5.53 → 5.53 | 5.36, 5.37 → 5.55 | not measured | 5.51 → 5.51 | 5.54 → 4.78 | 4.77 → 4.51 | 4.82 → 3.80 |
| The step's stages, h |  |  | 0.079 → 0.046 | 0.067, 0.070 → 0.061 | not measured | 0.104 → 0.045 | 1.059 → 0.966 | 0.971 → 0.957 |  |
| Private per tile: median / max, GiB | 0.39-0.40 / 0.92 | 0.42 / 0.92 → 0.41 / 0.92 | 0.39 / 0.92 → 0.39 / 1.15 | 0.40 / 0.89, 0.40 / 0.91 → 0.40 / 0.92 | not measured | 0.39 / 0.92 → 0.39 / 0.92 | 0.40 / 0.92 → 0.39 / 0.92 | 0.39 / 0.91 → 0.39 / 0.88 | 0.42 / 0.92 → 0.40 / 0.94 |
| All workers, private peak, GiB | 6.1-7.7 | 11.9 → 11.3 | 6.1 → 6.5 | 7.5, 6.5 → 6.6 | not measured | 6.8 → 7.1 | 7.7 → 7.1 | 7.3 → 6.9 | 11.9 → 8.7 |

### The heavy tile alone, and the prefetch on Z:

M2's heaviest tile, E-350000_N-1190000 (474 M lines), counted alone on 24 threads (`--bands M2 --max-tiles 1`, only
that tile pending): each pair of columns one A/B of the same day (`stage2/C8/tile-M2-*`, `stage2/C9/tile-M2-*`,
`stage2/C1/slice/H-*`).

| M2 E-350000_N-1190000 alone | d466347 | C8 (03d23fb) | C8 again | C9 (54c1af6) | C1 (743f8ef) | C1 + the row slice (1db3ca5) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Tile seconds | 990.5 | 857.3 | 857.4 | 786.8 | 1004.2 | 1009.0 |
| CPU seconds | 19 510 | 16 582 | 16 491 | 15 006 | 19 621 | 19 583 |
| Private peak / working set, GiB | 1.120 / 2.371 | 1.118 / 2.369 | 1.117 / 2.368 | 1.106 / 2.357 | 1.484 / 2.744 | 1.298 / 2.559 |
| Counts | equal | equal | equal | equal | equal | equal |

C1 does not shorten this tile (its values took 4.1 s of it); its memory is the row slice's subject: the copy of a crop
spanning the grid's width came on top of the pair search's memory, 1.119 GiB before C1 (stage 1's and the sink's
runs of the tile), 1.484 with C1, 1.298 with the slice. The 0.18 GiB left over the base are the prominence's
temporaries over the whole tile beside the pending pairs, after `SUBSET_CALLS` parts instead of at the first line
(the anchors agent's reading, not measured further). Every tile's peak stays under its budget of `WORKER_BASE` + 32 B
per pixel (2.1 GiB for M2's 7304 × 7304 px).

I2, the prefetch of the study area pl-opole (210 sheets of the 30 km box of I1) on the network share Z:, reads only;
"cold" the first question to the share after it idled for hours, "warm" seconds after another run
(`stage2/I2/results.md`):

| Run | Code | Share | Prefetch s | `prune` s | File system questions |
| --- | --- | --- | ---: | ---: | --- |
| I1, 2026-11-07 | d466347 | cold | 21.87 | 17.88 | 1503 `os.path.exists`, 18.46 s |
| hold 2 | d466347 | cold | 22.01 | 17.75 | 1503 `os.path.exists`, 18.43 s |
| hold 3 | 31483e1 | cold | 3.95 | 1.97 | one `os.scandir`, 1.94 s |
| holds 2 and 3, three runs each | d466347 / 31483e1 | warm | 1.10-1.15 / 1.07-1.12 | 0.069-0.087 / 0.030-0.031 | |

One listing of the share's folder (13 606 sheets on Z: that day) costs about 1.9 s cold and 0.03 s warm and grows with
the folder; the questions of before grew with the grid (a country's prefetch asks about all its sheets).

### All five together: the first run of all bands again (2026-11-08)

The five squashed onto d466347 (318b9a2), Slovakia's four bands in one `country run` as W1:

- every tile pending and no weights, so the relief weights for all;
- 12 workers, the exclusive lock, a dead proxy;
- W1's driver on the squash's worktree, Python 3.15.2 as W1's (`stage2/ALL/results.md`).

The cache's index stayed unchanged, and no worker tried a neighbour's data, as in W1.

| | W1 (d466347) | W4 (d466347, PASSIVE) | ALL (318b9a2) |
| --- | ---: | ---: | ---: |
| Counts identical to the user's tiles | S 2122/2122, M 575/575, L 163/163, M2 575/575 | the same | the same |
| The run from its start | 64.7 min | 63.7 min | 52.5 min |
| Wall of the tiles | 64.0 min | 63.0 min | 51.9 min |
| Tile hours, all bands | 11.93 | 11.83 | 9.33 |
| CPU hours of the tiles, all bands | 22.27 | 21.08 | 16.20 |
| Twelve tiles running until | +60.1 min | +59.8 min | +47.0 min |
| One tile alone (M2 E-350000_N-1190000) | 4.1 min | 3.5 min | 3.9 min |
| Machine CPU, mean | 98 % | 96 % | 96 % |
| Free RAM: at the start / the least | 35.2 / 22.4 GiB | 33.4 / 20.3 GiB | 27.1 / 18.0 GiB |
| All workers, private: peak / mean | 11.9 / 5.4 GiB | 11.3 / 5.5 GiB | 8.7 / 4.7 GiB |
| All workers, working set: peak | 19.9 GiB | 20.7 GiB | 17.1 GiB |
| The machine's disks: read / written | 90.5 / 10.7 GB | 92.2 / 10.8 GB | 96.3 / 13.0 GB |
| The cube | 1 183 773 337 lines, 3 679 609 spots | the same | the same |

| | S: W1 → ALL | M: W1 → ALL | L: W1 → ALL | M2: W1 → ALL |
| --- | ---: | ---: | ---: | ---: |
| Wall of the band's tiles, min | 52.2 → 40.3 | 55.2 → 42.7 | 57.0 → 48.0 | 64.0 → 51.9 |
| Tile hours | 3.40 → 2.08 | 2.09 → 1.84 | 2.29 → 2.02 | 4.15 → 3.40 |
| CPU hours | 3.93 → 2.26 | 3.31 → 2.67 | 4.82 → 3.80 | 10.21 → 7.47 |
| Step 1, h | 2.15 → 1.63 | 0.80 → 0.67 | 0.36 → 0.31 | 1.15 → 0.91 |
| Anchor pairs, h | 0.01 → 0.01 | 0.97 → 0.95 | 1.79 → 1.59 | 2.56 → 2.22 |
| Prominence and drop, h | 0.89 → 0.06 | 0.20 → 0.08 | 0.07 → 0.04 | 0.26 → 0.09 |
| Stitching terrain, h | 0.40 → 0.24 | 0.15 → 0.10 | 0.11 → 0.09 | 0.18 → 0.13 |
| Gap filling: terrain, h | 0.43 → 0.29 | 0.21 → 0.15 | 0.09 → 0.06 | 0.34 → 0.21 |
| Median tile, s | 3.3 → 2.7 | 6.2 → 4.0 | 11.3 → 9.1 | 9.0 → 5.4 |
| Heaviest tile, s (CPU s) | 37 (43) → 32 (37) | 1432 (3172) → 1391 (2662) | 3414 (9685) → 2875 (7244) | 3840 (16 425) → 3109 (11 225) |
| Private per tile: median / max, GiB | 0.31 / 1.23 → 0.30 / 0.99 | 0.41 / 0.94 → 0.32 / 1.00 | 0.42 / 0.92 → 0.40 / 0.94 | 0.46 / 1.12 → 0.32 / 1.24 |

What it shows:

- **The run**: 64.7 → 52.5 min (−19 %), the tile hours 11.93 → 9.33 (−22 %), the CPU hours 22.27 → 16.20 (−27 %),
  every count the same. One run of each, so the spread is not known for this run; round 4 measured about a minute
  for a band ended by one tile.
- **The tail is still one tile**: M2's Tatras tile alone for 3.9 min, the machine at 61-66 % meanwhile. The light
  part ends 13 minutes sooner (+47.0 instead of +60.1), so the three heaviest tiles now run from the start nearly
  to the end: M2's E-340000_N-1190000 until +48.0 min, L's E-360000_N-1200000 until +48.2, M2's E-350000_N-1190000
  until +52.1. They are what the next step of the wall is about (the split of a core, W3, or more cores for the
  heavy tiles at the end).
- **Memory**: the M2 band's tiles reach 1.24 GiB of private bytes at most (1.12 in W1: C1's switch to every useful
  anchor, after the row slice), under their budget of 2.1 GiB; the workers' private peak falls 11.9 → 8.7 GiB.
  Other programs held 8 GiB more of the RAM that morning (27.1 GiB free at the start against 35.2).

### The averaged tiles as ZSTD (wave 7)

The user's decision of 2026-11-08, on C3's codec trial: the 2 m and 5 m tiles of DMR 5.0 and DMP 1.0
(`tools/sk_tiles.py average`), in the mirror and in the cache, as float32 ZSTD with the floating point predictor
instead of deflate with the same predictor, losslessly (`AVERAGED_PROFILE`: ZSTD level 9, predictor 3, 256 px tiles,
NaN). `tools/sk_tiles.py recompress <folder> ...` writes the folders made before: each file through a `.part` read
back and compared bit for bit, then replaced; a file already ZSTD skipped; a mirror's `index.json` and card, a cache's
rows' sha256 by `cache.reencoded`, their times kept (`stage2/ZSTD/`).

- **The level** (20 tiles of DMR 5.0 at 2 m, one thread, `levels.md`): deflate 2.06 MB a tile, decoded in
  14.2 ms/Mpx; ZSTD 3 / 9 / 15: 2.08 / 2.04 / 2.03 MB, 9.0 / 8.0 / 8.0 ms/Mpx, written in 0.013 / 0.036 / 0.155 s.
  Level 9, GDAL's default (the same bytes): as fast to decode as 15, 4 times faster to write. C3's codec trial
  listed "zstd p3" and "zstd p3 level 9" as two rows: they were one encoding, their 9.20 against 8.37 ms/Mpx its
  spread.
- **The rewrite** (exclusive lock with `--resource data`, none failed): the mirror's four folders, 4 × 12 826 files,
  59.58 → 58.65 GB in 857 s; the cache's `slovakia/dmr5/5.0/epsg8353-{2m,5m}-2km` and
  `dmp1/1.0/epsg8353-{2m,5m}-2km`, 26 242 files, 29.0 → 28.7 GB in 392 s: 20.8 min in all. The cache's rows changed
  in their sha256 only, which equal the mirror's new `index.json` (the bytes of a copy of the new mirror); a second
  `recompress` skipped all 77 546 files and corrected none; `cache migrate --dry-run slovakia` finds nothing.
- **Before and after, in one sitting, the same code (d466347)**: decoding the cache's tiles at one thread
  14.61 → 9.05 ms/Mpx at 2 m and 14.70 → 9.47 at 5 m (8 threads: 3.10 → 2.70 and 7.45 → 6.27). Slovakia's L band,
  12 workers: "stitching terrain" 0.112 → 0.095 h, CPU 0.102 → 0.094 h (the same code that morning: 0.104 / 0.100),
  1.0 % of the band's 1.70 tile hours and 0.15 % of its 5.54 CPU hours; the wall 18.1 → 17.9 min and the tile hours
  1.70 → 1.64, within the spread of equal runs; counts 163/163 both. The decode the benchmark predicts for the band's
  5 889 Mpx of grids is 0.009 h; measured 0.008 h of CPU. sk-sulov (22/22) is too small to show it.
- **M and M2** (*est.*, not measured): 0.035 and 0.047 h of decode CPU (their 22 587 and 30 301 Mpx of grids at
  5.56 ms/Mpx less), or 0.023 and 0.033 h of stitching with L's share of it: about 1-1.7 % of their tile hours (M's
  2.09, M2's 3.11 in W1). S reads the 1 m tiles (LERC), unchanged. Main reads the tiles without GDAL's mask since
  the five squashes, so its share is not measured.
- **Open**: the VPS still holds its mirror and cache copies in deflate (readable, slower to decode): it needs the new
  mirror copied over, or `recompress` run there.

### Memory

- **C8**: the buffer commits 128 MB instead of 16 MB while a slice's first pass runs. The private bytes sampled in
  the "anchor pairs" stage rose by it (median 0.257 → 0.365 GiB on M2, 0.263 → 0.367 on L); a tile's peak stays in
  step 1 (M2 at most 1.119 → 1.117 GiB, L 0.916 → 0.915). `country.WORKER_BASE` stays: a worker's budget for these
  bands is 512 MiB + 32 B per pixel, 2.1 GiB for M2's 53 Mpx tiles and 1.6 GiB for L's, against peaks of 1.12 and
  0.92 GiB. S was not measured with C8: its pairs stage gets the same 112 MB, its step-1 peak was at most 1.23 GiB.
- **C1**: with every useful anchor computed at once after `SUBSET_CALLS` parts, a crop spans the grid's width,
  and its float32 copy came on top of the pair search's memory: M2's heaviest tile 1.12 → 1.48 GiB private at its
  peak, L's 0.92 → 1.15 (C1's band runs). The row slice (1db3ca5) brought the heavy tile alone to 1.298 GiB (1.484
  with 743f8ef, 1.119 before C1); in the all-bands run on the five together the M2 band's tiles reached 1.24 GiB at
  most. Every peak stays under its budget, so `COUNT_PIXEL_BYTES` and `WORKER_BASE` stay.
- **The surface model** (D1): a tile's private peak the same (the extra grids are memory-mapped), its working set
  +36 % in S (median 0.85 → 1.16 GiB), all workers' private peak 4.1 → 5.4 GiB on sk-sulov.

### Measured and not taken

- **16 workers** (W2): the S band's wall the same to the second, 11 % more CPU seconds, 6.3 GiB more private bytes
  at the peak: the band is short of physical cores, not of workers. No rule in `worker_count`.
- **Splitting the heaviest core** (W3): W1's tail is one tile of 4.1 minutes beside a full machine for 60, and on the
  five together one of 3.9 minutes beside a full machine for 47; C8 and C9 took 20 % off that tile alone. Not built.
- **The fused walk** (C4): `_evaluate` and `covered_pixels` folded into `_pairs`' walk of a found pair, bit for bit
  possible (shown on 55.3 M lines), saves 10-12 % of the three walks on the same pairs (about 55 s of M2's
  heaviest tile, *est.*), high effort. Not built.
- **The counter** (C5): 1.69 % of all tile seconds, 4-5 % of the heaviest; measure again with cube v2's two int64.
- **The partners' data in cell order** (C4, "L"): 1.4-5.7 % of `_pairs`' first pass, about 1 % of a heavy tile
  (*est.*). Dynamic chunks for `_pairs`: no measurable change.
- **The surface model's ratio** (D1): 1.30× the tile seconds on sk-sulov, all in step 1; for Slovakia about 1.7×
  in S, 1.3× in M and M2, 1.2× in L (*est.*, sk-sulov's ratios on W1's shares of step 1). Decided: counted in the
  recount bundle; the DMP not copied into the cache before it.

### The workers' crashes (wave 10, 2026-11-08)

A `country worker` died now and then with exit code 3221226356 (0xC0000374, a heap corruption), was started again
and counted its tile again with the same bits: 32 times in 81 550 tiles of rounds 4 and 5 (0.39 per 1000; S 0.16,
M2 1.18, L 1.28, M 0), always inside a stitch of two or four degree tiles of another CRS (the water mask 23 times,
FABDEM 9), never at a stitch of one, about 1.4-2.1 per 1000 such stitches. The cause is GDAL's
(OSGeo/gdal#15452, fixed on GDAL's master by #15451 on 2026-11-03, in no release of 3.12 or 3.13): rasterio's
`reproject(num_threads > 1)` runs `ChunkAndWarpMulti`, which starts a joinable thread per chunk, and on Windows
a thread that ends before `CreateThread` has returned frees its own record, which `CPLJoinThread` frees again. A
strip its source covers only in part is split by the warper's fill-ratio heuristic into 40-55 chunks, many without
a source pixel: 212 such threads for a stitch of two tiles of an S tile against 20 for one tile. A stress of 12
processes stitching one crashed tile's water mask and FABDEM over and over crashed 41 times in 2686 rounds (15
minutes); with `num_threads=1` and the warp option `NUM_THREADS=8` (`mosaic.WARP_KWARGS`: rasterio's
`ChunkAndWarpImage`, GDAL's kernel still on 8 threads of its pool) 0 times in 2486. The mosaics are the same bit for
bit (12 of the crashed tiles' mosaics, every variant), the 31 crashed tiles and sk-sulov's 22 count as the user's
tiles. It costs nothing: the stitches of two or four tiles got faster without a thread per chunk (water mask 0.80
→ 0.52 s and FABDEM 1.16 → 0.72 s on S's E-395000_N-1205000, 0.69 → 0.51 and 0.98 → 0.82 s on L's
E-500000_N-1200000, medians of 5, shared lock), one tile's the same (0.32 / 0.33 s); sk-sulov's stitching stages
within the spread of two runs each (`local/country-perf-2026-11-07/stage2/CRASH/`).

### B3: step 1 per group of tiles (measured, not taken)

Stage 3's B3 (round 4's plan, docs/roadmap.md "Country layer"): a band's fixed tiles counted in groups of k × k on
a lattice of k · core_m, one step 1 (`prepare_data(strips=True)`) on the grid of the box of the group's cores with
one overlap, each tile counted on its window copied by `search._tile_data` (read-only C-contiguous memmaps: the
kernels' argument types), the manifest claiming a whole group, a heavy tile beside its group's heaviest handed over
to another worker with its window (so two heavy tiles never wait for each other in one worker), `--group` in the
config hash. Built on branch `cube-v2-b3` (tag `history/b3-step1-per-group`, not merged), measured on 2026-11-08 on
this PC: 12 workers, the exclusive lock, a scratch copy of Slovakia and `sk-sulov` offline behind a dead proxy,
Python 3.15.2, one code for both sides of each table (session 1's S k = 1 on the branch's first commit, which
counts the same: 2122/2122 tiles equal to the second run). The bar for taking it: more than 5 % of a band's tile
hours on S or M2, the counts moving only at seams, the disk and the working set within today's budgets. Not reached.
The runs, logs, timelines and scripts: `local/country-perf-2026-11-07/stage3/B3/`.

sk-sulov's four layer bands (a study area inside the country: no gaps, no lakes; two rounds per k):

| k | Wall of the tiles, min | Tile h | CPU h | Step 1 itself h (s per Mpx) | Copies h | Hand-overs | All workers: private / working set peak, GiB | Disk written, GB | Counts against k = 1 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| 1 | 0.38, 0.39 | 0.0367, 0.0362 | 0.0646, 0.0641 | 0.0163, 0.0160 (0.163, 0.159) | 0 | 0 | 3.0 / 6.2, 2.9 / 5.8 | 0.1, 0.1 | (equal to wave B's tiles: 22/22) |
| 2 | 0.39, 0.39 | 0.0337, 0.0328 | 0.0660, 0.0656 | 0.0148, 0.0145 (0.179, 0.176) | 0.0013 | 7 | 2.6 / 7.3, 2.2 / 7.0 | 0.7, 0.7 | 22/22 equal |
| 3 | 0.64, 0.63 | 0.0215, 0.0218 | 0.0622, 0.0615 | 0.0117, 0.0115 (0.169, 0.166) | 0.0014 | 13 | 1.0 / 5.6, 1.1 / 6.0 | 2.4, 2.3 | 22/22 equal |

At k = 3 the square has 5 groups for 12 workers: the wall grows by two thirds while each tile, on more threads,
takes less time.

Slovakia's S band (2122 tiles):

| | k = 1 (two runs) | k = 2 |
| --- | ---: | ---: |
| Wall of the tiles, min | 12.1, 11.7 | 13.8 |
| Tile hours | 2.321, 2.257 | 2.627 |
| CPU hours | 3.023, 3.029 | 3.411 |
| Step 1 itself, h (its pixels, Gpx) | 1.801, 1.756 (81.6) | 1.756 (67.5): the groups' own 1.692, 29 tiles alone 0.064 |
| Step 1 itself, s per Mpx | 0.0795, 0.0775 | 0.0937 |
| The windows' copies, h | 0 | 0.384 (0.65 s a tile) |
| Hand-overs | 0 | 4 (1.04 GiB written) |
| Machine CPU, mean | 96 %, 92 % | 91 % |
| All workers: private peak / working set peak, GiB | 7.2 / 14.0, 6.2 / 13.0 | 6.2 / 27.1 |
| Least free RAM, GiB | 19.9, 21.4 | 12.2 |
| Disks read / written, GB | 58.8 / 5.3, 53.1 / 5.0 | 53.7 / 18.9 |
| Private per tile: median / max, GiB | 0.28 / 1.00 | 0.31 / 1.04 |
| Counts against k = 1 | the second run 2122/2122 equal | 2120/2122 equal; 8 lines in other keys, net 0, spots the same |

| S: step 1's stages, h | k = 1 | k = 2 |
| --- | ---: | ---: |
| other (between the bars) | 0.484 | 0.281 + 0.081 in the tiles |
| gap filling (FABDEM + Copernicus DEM): terrain | 0.394 | 0.457 |
| stitching water mask | 0.338 | 0.353 |
| stitching terrain | 0.244 | 0.197 |
| filling sea and lakes | 0.094 | 0.087 |
| area coverage | 0.093 | 0.078 |
| stitching gap fill (FABDEM + Copernicus DEM) | 0.082 | 0.105 |
| partner zone | 0.072 | 0.111 |
| tile window (the copies) | 0 | 0.384 |

Slovakia's M2 band (575 tiles), **contaminated**: the windows around a border tile's gaps (rectangles) reach
beyond the strip the scratch cache had been given (the outline grown by `country.partner_reach`), so some border
tiles asked BEV and ČÚZK for tiles mid-count, which failed behind the dead proxy after their retries' sleeps, and
those tiles were filled without the neighbour's data (k = 1: 19 tiles asked BEV for 415 blocks, 24 asked ČÚZK for
195 tiles; k = 2: 11 groups for 834 and 13 for 267). The rows "net" take the stages of those downloads out:

| | k = 1 | k = 2 |
| --- | ---: | ---: |
| Wall of the tiles, min | 38.8 | 35.4 |
| Tile hours | 7.251 | 6.242 |
| ... of which the failed downloads (BEV, ČÚZK), h | 4.403, 0.438 | 3.618, 0.205 |
| Tile hours net of them | 2.410 | 2.419 |
| CPU hours | 7.084 | 6.925 |
| Step 1 itself net, h (its pixels, Gpx; s per Mpx) | 0.769 (30.4; 0.091) | 0.764 (22.3; 0.123) |
| The windows' copies, h | 0 | 0.085 (0.53 s a tile) |
| Hand-overs | 0 | 1 (0.45 GiB) |
| All workers: private peak / working set peak, GiB | 13.8 / 21.7 | 10.1 / 35.0 |
| Least free RAM, GiB | 14.0 | 8.8 |
| Disk written, GB | 3.2 | 5.2 |
| Counts against k = 1 | | 563/575 equal; 531,412 lines (0.057 %) in other keys, net −14 lines, spots +1 / −2 |

What moved in M2's keys: the water flag and the metres over water (the Tatras tarns, whose lake labelling and
filling are a group's: 57,615 lines of the inner tile E-340000_N-1190000 lost the flag), at the border the partner
and the water too (and there the missed fills); in S two tiles, one at the border with a group's gap area of 83 km²
against its own 4 km².

By kind of group, the same tiles' seconds (step 1 of the tiles at k = 1, the groups' own and the copies at k = 2;
M2's border rows hold the failed downloads):

| Band, kind | Groups | Tiles | Step 1's pixels, Gpx | Step 1 s: tiles → groups' own + copies | Tile s: k = 1 → k = 2 |
| --- | ---: | ---: | ---: | ---: | ---: |
| S, full, inside the outline | 400 | 1600 | 61.6 → 50.2 | 2930 → 2380 + 1045 | 4326 → 4726 |
| S, full, at the border | 91 | 364 | 14.0 → 11.4 | 2118 → 2608 + 249 | 2478 → 3194 |
| S, partial, at the border | 55 | 129 | 4.9 → 4.8 | 1185 → 1103 + 89 | 1280 → 1284 |
| S, one tile | 29 | 29 | 1.1 → 1.1 | 252 → 232 | 273 → 251 |
| M2, full, inside the outline | 79 | 316 | 16.9 → 12.0 | 642 → 445 + 173 | 3600 → 3433 |
| M2, full, at the border | 46 | 184 | 9.7 → 6.8 | 7260 → 8140 + 102 | 9932 → 10795 |
| M2, partial, at the border | 25 | 62 | 3.2 → 2.9 | 11347 → 6521 + 32 | 11620 → 6827 |
| M2, one tile | 13 | 13 | 0.7 → 0.7 | 945 → 1407 | 953 → 1416 |

Why it does not pay:

- **The partial border groups' gap area**: a group of two or three tiles at the border takes the box of its cores,
  and the missing tile's part of it lies beyond the outline, all gap, filled from the fallback and looked at by the
  neighbours: S's gap filling 0.394 → 0.457 h and its partner zone 0.072 → 0.111 h with 17 % fewer pixels.
- **The copies**: a tile's window copied into memory-mapped grids of its own, 0.65 s a tile on S and 0.53 on M2:
  on S's inner groups more than the 0.34 s a tile their shared step 1 saves.
- **C2's constant water mask lost**: a group's grid crosses a degree tile of the water mask more often than a
  tile's, so the mask is reprojected where a tile's one category was written at once (S 0.338 → 0.353 h).
- **Step 1 dearer per pixel on larger grids**: s per Mpx +18-21 % on S, +35 % on M2 (net), +10 % on sk-sulov; the
  overlaps it saves are cheaper than the cores it keeps.
- And the memory and disk: the working set's peak doubles (S 14.0 → 27.1 GiB, M2 21.7 → 35.0), S writes 18.9 GB
  instead of 5.3 (the groups' and the copies' mapped pages under the memory's pressure), beyond today's budgets.
  A group's step 1 adds at most 5.5 B of private memory per pixel of its grid (median 0.4; S and M2), so twice
  that, about 11 B, would have budgeted it (`GROUP_PIXEL_BYTES`, 16 on the branch).

The one gain: M2's full groups inside the outline, −5 % of their tile seconds (step 1 642 → 445 s, plus 173 s of
copies). To revisit it would take windows read as views instead of copies (non-contiguous arrays: new argument
types of the kernels, both warm-ups, the indexing measured again) and groups that stop at the outline (a group's
grid over its tiles' footprint, not over its cores' box, so no all-gap corner), and the water mask's constant
category decided per tile window again.

### The recount: two profiles of Slovakia (wave 17, 2026-11-10/11)

Slovakia counted whole on cube v2 with each of two band profiles, to choose the layer's profile (R7 of
docs/country-precompute/contract.md, section 6): the code of `cube-v2` (bdb1b78), the user profile's last part on
1c036e8 (the tilings fix below); Slovakia's recount options in both (the surface model marked, `nmpt: mark`, the
no-fall zone of 5 m and A-frames of 2 m, `fill_gaps: on`), every band in the layer. The user's state in the lock was
free (untamed) through both runs; the lead run had 8 workers (the lock's memory budget at the time), the user run 11.
The user run was stopped for the PC's restart after 723 tiles and resumed without `--redo`. The runs, logs and
scripts: `local/country-perf-2026-11-07/stage3/R2/`.

| Profile | Band | Lengths, m | Grid | Model, anchors | Tile core | Tiles |
| --- | --- | --- | --- | --- | --- | ---: |
| lead | S | 30-300 | 1 m | sag, 60° | 5 km | 2122 |
| lead | M | 300-1000 | 2 m | sag, 60° | 10 km | 575 |
| lead | L1 | 1000-2000 | 3 m | sag, 55° | 10 km | 575 |
| lead | L2 | 2000-5000 | 5 m | sag, 45° | 20 km | 163 |
| user | S | 30-1000 | 1 m | sag, 60° | 5 km | 2122 |
| user | M | 1000-3000 | 2 m | sag, 60° | 10 km | 575 |
| user | L | 3000-5000 | 3 m | sag, 55° | 10 km | 575 |

| | Tiles | Tile h | CPU h | Step 1 h (CPU h), measured | Step 1 h (CPU h) without the whole-country lists, *est.* | Steps 2-3 h (CPU h) | Counting wall | Workers | Private max a tile / all workers, GiB | Downloads |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- | ---: | ---: | --- |
| lead S 30-300, 1 m | 2122 | 26.06 | 28.86 | 23.89 (24.08) | 2.40 (2.89) | 2.23 (4.78) | | | 1.72 | |
| lead M 300-1000, 2 m | 575 | 7.79 | 10.92 | 5.93 (5.88) | 1.16 (1.42) | 1.88 (5.04) | | | 1.44 | |
| lead L1 1-2 km, 3 m | 575 | 7.66 | 11.90 | 5.97 (6.93) | 1.82 (2.74) | 1.70 (4.97) | | | 1.38 | |
| lead L2 2-5 km, 5 m | 163 | 3.19 | 5.56 | 1.76 (1.62) | 0.70 (0.81) | 1.43 (3.95) | | | 1.34 | |
| **lead** | **3435** | **44.70** | **57.24** | **37.55 (38.50)** | **6.07 (7.85)** | **7.24 (18.74)** | 5 h 37 min (6 h 04 min with prefetch and build), free (untamed) | 8 | 1.72 / 8.5 | 112.2 GB (its prefetch) |
| user S 30-1000, 1 m | 2122 | 90.40 | 196.67 | 13.54 (13.18) | 6.26 (6.86) | 77.00 (183.49) | | | 2.92 | |
| user M 1-3 km, 2 m | 575 | 24.18 | 42.56 | 6.34 (6.28) | 3.20 (3.58) | 17.89 (36.28) | | | 2.25 | |
| user L 3-5 km, 3 m | 575 | 12.37 | 17.75 | 7.52 (8.71) | 4.93 (6.48) | 4.88 (9.03) | | | 1.27 | |
| **user** | **3272** | **126.95** | **256.97** | **27.40 (28.18)** | **14.38 (16.91)** | **99.77 (228.80)** | 14 h 25 min (10 h 36 + 3 h 49), free (untamed) | 11 | 2.92 / 16.4 | 0 |
| v1 pilot, ALL (stage 2, 318b9a2, no DSM, no superset) | 3435 | 9.33 | 16.20 (8.7 without M2) | | | | 52 min | 12 | 1.24 / 8.7 | 0 |
| SPLIT estimate (*est.*) | lead / user | | 21 / 66.7 | | | | 68 min at 12 / 3.6 h | | | |

- **The cubes**: lead 4 600 979 326 lines and 9 767 110 spots, 4.88 GB of `.npy`, 69.9 M key rows at level 1; user
  30 542 672 693 lines and 11 570 300 spots, 8.57 GB, 127.6 M key rows (v1's cube: 0.013 GB). `totals.border`: lead
  lines owned 12 824 257 and partner 51 222 409, spots owned 58 193 and partner 308 717; user lines owned 40 271 700
  and partner 225 287 634, spots owned 62 129 and partner 238 836. No failed tile, no worker crash in either run.
- **Steps 2-3**, the fair measure of what a profile's pair searches cost: user 228.8 CPU h against lead 18.7,
  12.2×. Of the user's, S takes 183.5 CPU h, and its three heaviest Tatras tiles alone took 86.1 CPU h (their whole
  CPU), as much as 47 % of S's steps 2-3; the lead's heaviest S tile, the same E-340000_N-1185000 at 30-300 m,
  took 2431 CPU s.
- **Against the estimates**: SPLIT's 66.7 CPU h and 3.6 h for the user profile (*est.*) against 257 CPU h (3.9×) and
  14 h 25 min of counting measured; the lead's 21 CPU h (*est.*) against 57 (2.7×; 26.6 *est.* without the
  regression below: 1.27×). The user run's first attempt at its heaviest Tatras tile was lost to the restart, about
  27 CPU h (*est.*).

The yield per length range (the cubes' level 1 and the merged spots; spots per range are upper bounds where a spot
merges lines of several ranges):

| Range | lead lines | user lines | lead lines not over trees | user lines not over trees | lead spots | user spots | lead spots, a line not over trees | user spots, a line not over trees |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 30-300 | 1 649 621 067 | 1 649 621 067 | 832 815 915 | 832 815 915 | 1 582 303 | 1 582 303 | 455 330 | 455 364 |
| 300-1000 | 1 357 216 660 | 24 552 937 178 | 1 100 388 304 | 18 315 172 506 | 1 731 314 | 4 919 127 | 931 772 | 1 678 116 |
| 1000-2000 | 1 050 217 026 | 2 572 652 867 | 939 927 241 | 2 284 630 833 | 2 401 054 | 2 509 876 | 1 628 448 | 1 632 297 |
| 2000-3000 | 302 093 158 | 1 334 929 530 | 257 249 757 | 1 188 227 535 | 2 251 044 | 1 558 203 | 1 511 932 | 1 049 528 |
| 3000-5000 | 241 831 415 | 432 532 051 | 196 448 808 | 376 744 080 | 2 066 528 | 1 339 884 | 1 310 718 | 884 230 |
| all | 4 600 979 326 | 30 542 672 693 | 3 326 830 025 | 22 997 590 869 | 9 767 110 | 11 570 300 | 5 649 761 | 5 496 491 |

- **The spots matched** (`tools/band_study.py` `matched`, TOLERANCE (2, 1) clusters at both ends, the whole
  country): on 30-300 m all 1 582 303 spots of each profile have their match in the other; at 300-1000 m 1 174 556 of
  the user's 4 919 127 spots have none in the lead's; at 2000-3000 m 134 860 of the lead's 2 251 044 and at
  3000-5000 m 152 514 of its 2 066 528 have none in the user's. The cells where one profile has more spots lie in the
  Tatras, the Fatras and the Slovak Paradise.
- **Repeatability**: the 30-300 m range is one search in both profiles (the S band's 30-300 m). 2096 of its 2122 tiles
  hold exactly the same line keys and counts, all 2122 the same spot ids, and the totals are equal (1 649 621 067
  lines). Of the 26 others, 17 differ in the water flag and the metres-over-water bin and 7 in that bin only (the
  user's tile grids are larger, 7604 px against 6204, so the water filling at the grid's edge differs), one in two
  lines' cells, and one, E-565000_N-1205000 in Záhorie at the Czech border, in the partner of 234 lines across the
  border: Poland in the lead's tile, Czechia in the user's (the partner rule of the next section).
- **Against v1** (the cube of 2026-11-04: both anchors inside, no surface model, no superset, S formula), with
  `border=own`: lead 4 549 756 917 lines (3.84×) and 9 458 393 spots (2.57×), user 30 317 385 059 (25.6×) and
  11 331 464 (3.08×), against v1's 1 183 773 337 and 3 679 609. The superset, the sag model in S and the surface
  model's marks together multiply the 30-300 m lines by 934 and their spots by 46, the same search in both profiles;
  above 300 m the lead's multipliers are 1.5-3.0 for lines and 1.7-2.7 for spots, the user's 2.7-53 and 1.5-7.6.

How they compare: on 30-300 m the two profiles are one search and give the same 1.65 G lines and 1.58 M spots. At
300-1000 m the user's 1 m grid finds 2.8× the lead's spots (4.92 M against 1.73 M, nearly all of the lead's among
them) and 18× its lines. At 1-2 km the two find nearly the same spots (2.51 M against 2.40 M). At 2-5 km the lead's
5 m 45° band finds about 1.5× the user's spots (4.32 M against 2.90 M, nearly all of the user's among them) with
fewer lines. The user's profile cost 257 CPU h against 57 (*est.* 246 against 27 without the whole-country lists),
12× in steps 2-3, almost all of it in the 1 m band's Tatras tiles, and its cube is 8.6 GB against 4.9 GB.

**The user's choice of 2026-11-12: the `lead` profile** (S 30-300 m at 1 m, M 300-1000 m at 2 m, L1 1000-2000 m at
3 m, L2 2000-5000 m at 5 m), `country.PROFILE` since 5dcab11 (branch `cube-v2-partners`). Slovakia's config hash
stays ff82cd75… (`tests/test_country.py::test_profile_is_the_chosen_one`), so the lead run's tiles are the code's as
they are.

**The tilings regression this run found.** The lead run's step 1 took 37.55 of its 44.70 tile hours, 32.05 of them
stitching, about 48 times ALL's rate. The cause was main's 04e91b0 (in cube v2 too): `sources/indexes/tilings.py`
`MetricTiling._tiles` with an outline took the cells under each part of the outline's own bounds and never clipped
them to the grid's box, and a country tile's grid carries the whole country's outline, so every interior tile (the
lead's S: 1755 of 2122) listed all 12 715 files of the DMR folder and all 12 715 of the DMP; `build_mosaic` opened
each, about 1.6 ms a file on one core, about 20-30 s per product per tile (ALL, 318b9a2, before 04e91b0, listed 16
files for the same tile). Fixed by e06fd4d on main (1c036e8 on the branch, the same patch).

| Part | Band | Tiles (whole lists) | terrain s/Mpx | surface s/Mpx | whole-list tiles, both, s/Mpx | others, both, s/Mpx | Step 1 s/Mpx | RAM available mean / least GiB | Disks written GB (min) |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| ALL (318b9a2, no DSM) | S | 2122 (0) | 0.010 | | | 0.010 | 0.053 | 24.6 / 18.0 | 17 (52) |
| lead | S | 2122 (1755) | 0.494 | 0.494 | 1.052 | 0.008 | 1.119 | 26.4 / 7.9 | 808 (336) |
| lead | M | 575 (389) | 0.443 | 0.446 | 0.936 | 0.014 | 1.025 | 26.4 / 7.9 | 808 (336) |
| lead | L1 (3 m) | 575 (379) | 0.851 | 0.856 | 1.780 | 0.137 | 1.912 | 26.4 / 7.9 | 808 (336) |
| lead | L2 (5 m) | 163 (71) | 0.065 | 0.059 | 1.104 | 0.062 | 1.057 | 26.4 / 7.9 | 808 (336) |
| user part 1, until 06:30 UTC (pressure) | S | 79 (62) | 0.415 | 0.414 | 0.842 | 0.009 | 0.943 | 10.5 / 6.6 | 19 (527) |
| user part 2a (bdb1b78, free PC) | S | 166 (147) | 0.500 | 0.499 | 1.017 | 0.013 | 1.144 | 33.5 / 25.3 | 18 (36) |
| user part 2b (1c036e8) | S | 1615 (0) | 0.009 | 0.009 | | 0.019 | 0.109 | 30.4 / 21.2 | 45 (76) |

- **Not the memory**: on bdb1b78 the whole-list tiles stitched at the same rate with 6.6-10.5 GiB available (S 0.84
  s/Mpx for both products) as with 23.7-33.5 GiB (0.90, 1.02, the lead's 1.05), and the border tiles of the same runs,
  which listed 18-400 files, stitched 100 times faster under the same RAM. After the fix every tile stitches at
  ALL's rate: S 0.009 s/Mpx a product against ALL's 0.010.
- **The disk writes**: the lead run wrote 809 GB (518 GB read), while the user's parts wrote 18-45 GB each with the
  same regression. The lead's 3435 short tiles (46 s median) each wrote their memory-mapped grids, up to 1.2 GiB a
  tile; *est.*: the grids' pages were paged out under memory pressure before the folder was deleted. Not measured
  further; the next section's recount writes 0.021 GB a tile.
- **The lead run's interior tiles carry the regression in their times**: without the whole-country lists its step 1
  would have taken 6.07 h (7.85 CPU h) instead of 37.55 (38.50), the run 13.22 tile h and 26.59 CPU h against 44.70
  and 57.24 measured (*est.*: the measured step 1, less the whole-list tiles' stitching and other, plus their Mpx at
  the rates of the user's part 2b). The user run's ten light workers moved to 1c036e8 mid-run: an S interior tile's
  median 72.7 s → 7.4 s, its stitching 58.9 s → 1.1 s.

### The border recount: partners by territory (wave 19, 2026-11-12)

The rule as built on `cube-v2-partners` (0e082e4): a pixel that carries a partner at all (the owner's own data or a
neighbour's fill within the band's zone, unchanged) gets the declared neighbour (of `Source.neighbours`) of the
smallest territory holding its centre, of two equal territories the one declared first, 7 where no declared
territory holds it; which pixels carry a partner, and so the anchors and lines, stay as they were, only the key's
partner field moves. The territories are `countries/<id>/neighbours.geojson` (each declared neighbour's outline
within `reach_m` of the country's: 8071.07 m for Slovakia's profile; Slovakia's file 1.69 MB, fetched once through
three Nominatim requests), its sha256 in every border tile's meta and in cube.json; `run` sends a border tile counted
with another file, or with none, back to pending. On step 1 of eleven border tiles (Záhorie's and ten at the five
tripoints) the old rule had given Czech land Poland's or Austria's index, Hungarian land Austria's and Ukrainian
land Poland's, 1.3 to 2.7 M pixels a tile in every S tile checked, and 0.24-5.1 % of the pixels a neighbour filled in
the L2 tiles lie in another country than the filler's.

The count: on 52e6798, the lead folder's 841 border tiles (sent back to pending by that check) and an interior
sample of 124 (each band's 5 tiles of most lines and every 25th of the rest), 965 tiles; 9 workers,
`--heavy --memory 20.5`, **tamed** (below the normal priority, 16 threads) under the user's state `heavy-ok`, beside
the user's work. Counting 16:17:19 to 17:32:03 (74.7 min), the cube built at 17:34:12; 0 failed tiles, 0 respawns.
Nominatim was asked nothing: the outlines' file was copied in from wave 19's scratch folder. The runs, scripts and
logs: `local/country-perf-2026-11-07/stage3/P/` ("Stage B" at the end of `results.md`).

- **The border tiles**: in all 841 the line keys with the partner masked and their counts are equal, and the spots
  with the partner masked out of their identity; 840 are identical byte for byte. The one other, S
  E-565000_N-1205000 (Záhorie), moved its 234 lines and their 6 spots from partner 1 (Poland) to 3 (Czechia), nothing
  else. Nearly all lines across the border cross into Poland (the Tatras, the Pieniny); the pixels the old rule
  mislabelled at the Czech, Austrian, Hungarian and Ukrainian tripoints hold almost no line.
- **The interior sample**: keys, counts, spot ids and records identical byte for byte in all 124: the lead profile's
  interior tiles on the fixed tilings repeat the lead run exactly.
- **The cube**: before and after 4 600 979 326 lines and 9 767 110 spots, `totals.border` lines owned 12 824 257 and
  partner 51 222 409, spots owned 58 193 and partner 308 717, the key rows of every level equal; cube.json now holds
  `neighbours_sha256`.

| Band | Lines across the border, partner old → new: 1 → 1 | 1 → 3 | 2 → 2 | 3 → 3 | 7 → 7 | Spots across the border by partner, before → after |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| S | 7 888 729 | 234 | | | 59 | 1: 6 048 → 6 042; 3: 0 → 6; 7: 12 → 12 |
| M | 9 375 487 | | | | 744 | 1: 18 834; 7: 19 (unchanged) |
| L1 | 6 350 347 | | | | | 1: 35 028 (unchanged) |
| L2 | 40 429 544 | | 1 163 | 228 | 131 | 1: 313 069; 2: 28; 3: 15; 7: 28 (unchanged) |

The measurements (this run tamed, the lead run untamed: below):

| Band | Tiles | Tile h: this run / lead run | CPU h | Step 1 h | Steps 2-3 h (CPU h) | Stitching s/Mpx a product (median): this run / lead / round 5's ALL | "partner territories" s median / max | Private peak (tile) / budget, GiB |
| --- | ---: | --- | --- | --- | --- | --- | --- | --- |
| S border | 367 | 1.66 / 1.16 | 2.41 / 1.94 | 1.12 / 0.77 | 0.53 (0.93) / 0.38 (0.88) | 0.0059 / 0.0040 | 0.14 / 0.25 | 1.63 (E-345000_N-1185000) / 2.22 |
| S sample | 75 | 0.91 / 1.58 | 1.55 / 2.38 | 0.07 / 0.99 | 0.84 (1.46) / 0.58 (1.41) | **0.0107 / 0.512 / 0.010** | | 1.72 (E-340000_N-1185000) / 2.22 |
| M border | 186 | 2.20 / 1.71 | 4.09 / 3.76 | 0.95 / 0.70 | 1.24 (2.90) / 1.00 (2.83) | 0.0127 / 0.0070 | 0.13 / 0.25 | 1.50 (E-350000_N-1190000) / 2.28 |
| M sample | 21 | 0.86 / 1.09 | 1.79 / 2.02 | 0.02 / 0.43 | 0.84 (1.76) / 0.66 (1.73) | **0.0194 / 0.473 / 0.015-0.017** | | 1.07 / 2.28 |
| L1 border | 196 | 2.18 / 1.70 | 4.58 / 4.17 | 0.96 / 0.71 | 1.21 (3.19) / 0.99 (3.08) | 0.1005 / 0.0684 | 0.09 / 0.54 | 1.38 (E-350000_N-1190000) / 1.56 |
| L1 sample | 20 | 0.81 / 0.92 | 1.75 / 1.96 | 0.05 / 0.32 | 0.76 (1.66) / 0.60 (1.64) | **0.153 / 0.875 / 0.164 (R2's part 2b, 3 m)** | | 0.99 / 1.56 |
| L2 border | 92 | 2.20 / 1.72 | 4.28 / 4.02 | 0.72 / 0.55 | 1.48 (3.45) / 1.17 (3.36) | 0.0409 / 0.0308 | 0.12 / 0.22 | 1.27 (E-360000_N-1200000) / 2.18 |
| L2 sample | 8 | 0.29 / 0.42 | 0.47 / 0.56 | 0.02 / 0.23 | 0.28 (0.45) / 0.19 (0.44) | **0.065 / 0.673 / 0.054** | | 0.75 / 2.18 |
| all | 965 | 11.10 / 10.30 | 20.92 / 20.81 | | | | | |

- **The interior sample stitches at the all-bands rate again** (the fixed tilings): S 0.0107 s/Mpx a product against
  the lead run's 0.512 and ALL's 0.010; the sample's step 1 fell from 1.97 to 0.16 tile h. The disks: 20.4 GB written
  over the run, 0.021 GB a tile against the lead run's 0.24; 117 GB read.
- **The workers' budget with a surface model** (cda28ba): `country.COUNT_SURFACE_PIXEL_BYTES` 48 when the bands use a
  surface model, `COUNT_PIXEL_BYTES` 32 without one (a worker of the all-bands run 2.28 GiB instead of 1.68). From the
  meta of all 6707 tiles of both profiles, the steepest tile of each band needs at most 44.8 B/px over `WORKER_BASE`,
  so every measured tile fits at 48, against four over at 32. A tile's peak follows its anchors, not its pixels
  (Spearman 0.62-0.76 with the anchors among each band's tenth of most anchors, -0.12 to -0.05 with the pixels): the
  steep share of a country's steepest tile sets the figure, and a steeper country may need more. In this run the
  workers' private bytes reached 8.9 GiB at most in all, every tile under its budget, the closest L1's
  E-350000_N-1190000 at 1.38 GiB of 1.56 (88 %).
- **Slower than the lead run on the same work**: the border tiles took +31 % tile h and +11 % CPU h, their step 1
  +31-45 %, steps 2-3 +22-39 % in tile h at +2-6 % CPU h. The conditions differed: this run was tamed (below the
  normal priority, 16 threads for its numba kernels) beside the user's work (the machine at 84 % CPU on average,
  10.5 GiB of RAM available at the least), the lead run untamed. The new resolve step is not it: 0.09-0.14 s a tile
  in the median, 0.54 s at most, 0.01 h in all of S. Against wave 19's plan (*est.*): 20.9 CPU h against 19.3
  (+8 %), 11.1 tile h against 8.5 (+31 %), 74.7 min of counting against 45-75.
- **The whole profile's cost on the fixed code, re-derived** (*est.*: the border tiles as measured here; the interior
  ones the 5 of most lines as measured plus each band's every-25th times 25.0, 24.0, 24.9 and 22.0): 30.7 CPU h and
  17.9 tile h, against the recount's estimate of 26.6 CPU h (*est.*) and 13.2 tile h: 15 % more CPU and 35 % more
  tile hours. That estimate kept the lead run's steps 2-3 and replaced only the stitching, and this run's tamed
  conditions slowed the same tiles' steps 2-3 too, so part of the gap is the conditions, not the estimate.
  `country profile` over all 3435 tiles still holds the old interior tiles' whole-list stitching (S's stitching 19.5
  of 25.9 h).

### The explorer on the v2 cube (wave 20, 2026-11-12)

The Highline Explorer (`#layer`; `web.Countries`, `countcube.Cube`) on a copy of the lead cube (10 files, 4.877 GB of
`.npy`) and on the user cube (8.575 GB), the app as `findaline.py web --no-browser --no-worker` at 1c036e8; no code
changed. **Every timing is from the shared lock (below the normal priority) with the user at the PC (`heavy-ok`), so
all of them are provisional**: the exclusive pass was queued and never started. Memory is the process tree's
private bytes and working set (psutil every 50 ms) and the OS's peak private. The runs, scripts, data and pictures:
`local/country-perf-2026-11-07/stage3/E/`.

**It works on both cubes**: every whole-country total equals cube.json (lead: 4 600 979 326 lines and 9 767 110
spots with `border=all`, 4 549 756 917 and 9 458 393 with `border=own`; user: 30 542 672 693 and 11 570 300), every
histogram's total the rows of /cells for the same query, the length bins the bands' lines summed from the tile files
(lead S 1 649 621 067, M 1 357 216 660, L1 1 050 217 026, L2 543 924 573); of the lead's 439 requests 356 answered
200 and the 83 answered 400 were all expected; the page answered every step without a "too many cells". It is slow
and memory-hungry, not broken.

The lead cube, cold (each array's first request, a /cells of a box of one or two cells; process start to the first
answer 1.58 s, the tree at rest private 0.58 GB):

| First request touching | Seconds | Private after (GB) | Working set after (GB) | Peak private during (GB) |
| --- | ---: | ---: | ---: | ---: |
| spots_8 (also the outline's cuts of every level) | 0.97 | 0.68 | 0.24 | 0.71 |
| spots_4 | 0.04 | 0.74 | 0.31 | 0.75 |
| spots_2 | 0.04 | 0.83 | 0.39 | 0.83 |
| spots_1 | 0.05 | 0.92 | 0.49 | 0.92 |
| lines_8 (686 MB file) | 0.44 | 1.61 | 1.17 | 2.30 |
| lines_4 (942 MB) | 0.49 | 2.56 | 2.12 | 3.50 |
| lines_2 (1 259 MB) | 0.58 | 3.82 | 3.38 | 5.08 |
| lines_1 (1 676 MB) | 0.80 | 5.50 | 5.06 | 7.18 |

All eight arrays loaded: private +4.92 GB for 4.877 GB of files. Every load peaks at the level before plus twice the
file (lines_1: 3.82 + 3.35 = 7.18 GB): the array is held twice while it loads.

The lead cube, warm (min / median of 10 in seconds; country = no bbox, tatras = 19.75-20.35 E, 49.10-49.30 N,
degree = 19.6-20.6 E, 48.7-49.7 N; no filter and `border=all` but in "all 3": length 300-1000 m, not over trees,
clearance ≥ 20 m, the median of its lines histogram):

| View | Level | lines cells | lines histogram | spots cells | spots histogram | lines histogram, all 3 | lines /cells bytes | spots /cells bytes |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| country | 8 | 0.95 / 1.00 | 5.59 / 5.66 | 0.09 / 0.10 | 1.60 / 1.62 | 5.47 | 214 934 / 52 275 | 212 773 / 50 921 |
| country | 4 | 1.25 / 1.27 | 7.84 / 8.42 | 0.12 / 0.12 | 2.12 / 2.13 | 7.71 | 388 930 / 77 744 | 383 660 / 73 393 |
| tatras | 8 | 0.40 / 0.43 | 2.84 / 2.91 | 0.03 / 0.03 | 1.25 / 1.26 | 2.79 | 21 198 / 4 731 | 21 095 / 4 665 |
| tatras | 4 | 0.58 / 0.61 | 4.08 / 4.16 | 0.04 / 0.04 | 1.76 / 1.77 | 4.07 | 38 126 / 8 067 | 37 963 / 7 897 |
| tatras | 2 | 0.85 / 0.90 | 5.84 / 5.96 | 0.05 / 0.05 | 2.42 / 2.43 | 5.91 | 68 654 / 13 847 | 68 246 / 13 457 |
| tatras | 1 | 1.36 / 1.40 | 8.54 / 8.73 | 0.06 / 0.07 | 3.31 / 3.33 | 7.83 | 136 004 / 25 515 | 135 368 / 24 372 |
| degree | 2 | 1.18 / 1.24 | 8.04 / 8.26 | 0.08 / 0.08 | 3.41 / 3.58 | 7.34 | 192 416 / 35 849 | 189 990 / 33 981 |
| degree | 1 | 1.62 / 1.71 | 11.05 / 11.45 | 0.10 / 0.12 | 4.69 / 4.80 | 9.91 | 426 604 / 75 018 | 420 777 / 69 796 |

- **The user cube** (1.71-1.83 times the rows): all levels loaded, private +8.62 GB for 8.575 GB of files, the peak
  while lines_1 loads 12.27 GB; warm (levels 8 and 4 only, private 3.63 GB) the country view's lines histogram
  9.65 / 9.71 s at level 8 and 14.70 / 15.03 s at level 4. Time and memory follow the rows: the country histogram at
  level 8 9.71 / 5.66 s = 1.72 for 1.71 times the rows, at level 4 15.03 / 8.42 = 1.78 for 1.75 times.
- **The page** (Playwright, Chromium 1400 × 900 and Pixel 7): it waits visibly on every pan and zoom for the
  histograms, 4-9 s from the first view down to zoom 12 (the map is drawn from the page's cache of the padded box
  while the right panel says "Counting…"); on the first open for the cells, 1.8 s warm and 4.5 s on a fresh server;
  at each new level for the cells, 2.1-3.0 s; the selected cell's card about 1 s. The browser is never the cost: 0-2
  long tasks per step (at most 164 ms), a JS heap of 7-40 MB.
- **A quick zoom piles up work**: the page aborts its fetch on every move, but `run_in_threadpool`'s thread runs to
  its end. The histograms of four zoom steps at once took 11.2 / 11.3 s (min / median) and +6.03 GB of private bytes
  above the settled level, against 23.2 / 23.4 s and +2.09 GB one after the other.

Where the time and the memory go: a histogram makes about 80 passes over every row of the view's whole column strips
(19 `select` calls each re-deriving every active filter, 15 field extractions, 16 `bincount`s over gathered copies,
the length bins' 9 passes, two `_slice` copies and two `np.unique` sorts for `reaching`), and a level-8 cell holds
about 24 600 rows on the lead cube, so the country view's 28.6 M rows cost 7.3 s and 2.1 GB of temporaries; /cells
costs 1.1-1.6 s, half of it copying the slice and a stable argsort of every row for the border's sides; the memory is
the arrays as loaded (the whole cube 4.92 GB private, the page's first views only lines_8 and spots_8: 0.75 GB), each
held twice while it loads, plus 1.3-3.2 GB of temporaries per request that add up when requests overlap. The disk is
not the cost on this PC: 3.1 GB/s read without the OS cache.

The alternatives, each in a process of its own on the real arrays, the requests through `web.Countries` in a
session's order ("first" includes loading what the request is the first to touch; warm = median of 5). "lean" is
`Cube.histogram` and `Cube.cells` rewritten in plain numpy (no numba: the web process must not import it) with
exactly the same answers (10 requests of the lead cube and 35 more queries: 0 different): a cell index, `reaching` as
a range of cells, each filter's mask once per chunk of 2^20 rows. "mmap" is `np.load(mmap_mode="r")`. The lead cube,
seconds first / warm:

| Request | today | lean | lean x4 threads | mmap-today | mmap-lean | mmap-lean x8 threads |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| page open: cells lines L8 (padded box) | 1.55 / 0.91 | 1.29 / 0.53 | 1.07 / 0.56 | 1.39 / 1.00 | 0.96 / 0.55 | 0.95 / 0.55 |
| **page open: histogram lines L8 (country view)** | 6.38 / 6.90 | 4.03 / 3.83 | 1.79 / 1.77 | 6.93 / 6.77 | 4.15 / 4.01 | 1.70 / 1.70 |
| **page zoom 9: histogram lines L8 (Tatras view)** | 4.06 / 4.00 | 2.31 / 2.26 | 1.11 / 1.10 | 4.30 / 4.20 | 2.37 / 2.34 | 1.03 / 1.04 |
| **section 1: histogram lines L4, whole country** | 8.77 / 8.90 | 6.01 / 5.27 | 2.99 / 2.45 | 8.64 / 8.29 | 5.85 / 5.49 | 2.58 / 2.27 |
| page spots: histogram spots L8 (zoom 9) | 2.15 / 2.29 | 0.42 / 0.42 | 0.32 / 0.32 | 1.79 / 1.84 | 0.47 / 0.43 | 0.36 / 0.36 |
| page cell: histogram of the picked cell | 0.66 / 0.68 | 0.09 / 0.07 | 0.06 / 0.06 | 0.54 / 0.55 | 0.07 / 0.07 | 0.06 / 0.07 |
| section 1: cells lines L4, whole country | 1.89 / 1.46 | 0.79 / 0.71 | 0.72 / 0.66 | 1.29 / 1.39 | 0.78 / 0.74 | 0.77 / 0.71 |
| private at the end (GB; base 0.56) | 2.37 | 2.36 | (with the reference copy) | 0.60 | 0.60 | 0.60 |
| **OS peak private (GB)** | 5.55 | 3.22 | | 3.78 | **0.88** | 1.11 |

Memory-mapping alone takes the arrays out of the private bytes (0.60 GB at the end against 2.37) but not the
temporaries (peak 3.78 GB) and not the time; the lean code alone halves the country histograms and makes spots and
cell queries 5-12 times faster; both together: the lean code's time, private 0.60 GB at the end and 0.88-0.89 GB at
the peak on either cube (the user cube: 0.89 GB against 9.18 today). Threads (4 or 8) halve the lean histograms again
on this 12-core PC, not on the VPS's one core. A smaller row (a cell index, the record in one int64, the count in a
uint32: 12 bytes a row instead of 24) would hold the lead cube in 2.44 GB instead of 4.88 and the user cube in 4.29
instead of 8.58, with a new key layout and `countcube.VERSION`.

**What Windows does to a mapped file** (a child process maps a copy of spots_8.npy, this process does what
`countcube.build` does): `os.replace` of a new file over the mapped name (how `build` writes every array) fails with
PermissionError [WinError 5], `os.remove` and `os.rename` of the mapped file with [WinError 32]; versioned names work
(the new build writes `spots_8.b2.npy` beside the mapped `b1`, cube.json replaced last; the reader sees the new
cube.json's mtime, drops its map and maps `b2` in 0.18 s; `b1` is deleted once unmapped). Closing the maps on
cube.json's change with today's build order still fails: the reader has no new cube.json to react to before the
arrays are replaced. So memory-mapping needs versioned file names (or a folder per build) with cube.json written last;
today's `np.load` copies are why a build can replace the files while the app runs.

**Other countries and the VPS** (*est.*, from Slovakia's rows and the steep terrain of
`docs/country-precompute/relief.json` and the lines of `estimate.json`): Poland's cube 1.0-1.5 GB with the lead
profile and 1.7-2.6 GB with the user's, Czechia's 0.5-1.5 GB and 0.9-2.6 GB (a guess: no relief or line figure
exists for Czechia); three countries in memory with today's code and every level touched 6.4-7.9 GB of arrays plus
2-3 GB of temporaries per request in flight; Switzerland a cube of 25-220 GB, which no in-memory design holds. On
the public VPS (the `web` container's `mem_limit` 1g, one core) today's code would be killed for memory at 1 GB on
Slovakia's first view (0.75 GB of arrays plus the process plus 2.1-2.3 GB of temporaries), and the 6-8 GB Slovakia
needs would come from the worker's 20 GB; with memory-mapping and the lean code the private bytes are the process
plus chunks of about 2^20 rows (0.1-0.2 GB), and it fits 1 GB, a histogram on one core about the lean single-thread
3.8-4.0 s plus the reads of evicted pages. Not measured: disk-cold loads, the VPS (Linux, one core, 1 GB), the user
cube's levels 2 and 1 under requests, the page on the user cube, several tabs at once, WebKit.

**The recommendation, proposed, the user's decision pending on 2026-11-12**: first the lean histogram and cells with
a bound on the work in flight (a cancel check between chunks, or one request per cube at a time): the histograms
6.9 → 3.8 s on the country view and 4.0 → 2.3 s at zoom 9, spots and a selected cell 5-12 times faster, with answers
a test compares bit for bit with today's; then memory-mapping with versioned file names, before a second country,
the user profile's cube or the VPS (0.9 GB private at the peak on either cube instead of 5.5-12 GB); the smaller row
with the next cube version (key v3 of docs/country-precompute/contract.md, section 6), not a version of its own.
Pages on a real cube read badly too (billions as "4.6 G", log-scale bars all at 85-100 % of their height, a tooltip's
"353,414,803 lines · 39,231,482 per km²", most Tatras cells in the darkest class at zoom 10, the desktop map 380 px
wide between the panels): docs/roadmap.md, "Country layer".

### Lessons

- **Two interpreters**: the main checkout's venv is Python 3.13.7, every worktree's (`uv sync --frozen`) 3.15.2. C3's
  first runs compared main on 3.13 with the branch on 3.15, which mixed the interpreter with the code (a process's
  private bytes before any stitching: 111-112 MiB on 3.13, 121-122 on 3.15); they were run again with the base in a
  detached worktree of its own (`stage2/C3/CONFOUNDED.md`). An A/B runs both sides on one interpreter.
- **CPU seconds move with the load**: the same S tiles took 4.86 CPU-h alone at 84 % and 3.93 inside the all-bands
  run at 98 %, much of the difference numba's spinning threads (W1, W4). CPU seconds compare runs of the same load.
- **A bound is not a gain**: C4 measured 189 s of single-threaded numpy around M2's heaviest tile's kernel; C9's
  blocks took 70 s off it, the rest memory-bound gathers and copies.
- **What a stage measures alone and in a band**: the stitching of one tile alone fell 0.30 → 0.18 s in S (C3), and
  0.42 → 0.22 h over the band; a tile alone on 24 threads (C4, 1012 s) is not its seconds beside eleven others
  (1826 s in round 4, 3840 s in W1).
- **Reference cycles hold memory-mapped files**: a lambda closing over the object it was stored on kept a count's
  grids mapped until the cyclic collector ran, and Windows refused to open them for writing again (281a301).
- **The contract and the code**: `--processes 16` was not refused (W2: only `worker_count`'s default stops at the
  physical cores); no complete mountain box of Poland was on Z: (13 606 of 86 446 sheets when the download stopped),
  so I1 took the Opole box.
- **A tamed or shared run is no timing**: the border recount ran tamed beside the user's work and took +31 % tile
  hours on the same tiles as the untamed lead run, its steps 2-3 too (wave 19); every timing of the explorer is
  provisional for the same reason (wave 20). The counts and their equalities hold whatever the load.
- **An exclusive command may never start**: queued while the user's state was `heavy-ok`, the explorer's exclusive
  pass waited three hours and never ran, and the time held does not count toward `--wait`, so its wrapper did not
  give up by itself (wave 20).
- **A slow stage against its base before the memory is blamed**: the lead profile's stitching, about 48 times
  ALL's rate, looked like memory pressure and was the tilings regression (04e91b0): the same rate with 6.6-10.5
  and with 23.7-33.5 GiB available, a hundred times faster at the border tiles of the same runs (wave 17).

## The explorer's speed (2026-11-13, branch `explorer-speed`)

The user's decision of 2026-11-13 on wave 20's recommendation ("Round 5", "The explorer on the v2 cube"): the lean
code first, then memory-mapping. Stage 1, done: `countcube.Cube.histogram` and `Cube.cells` in plain numpy (no numba,
no new dependency, no change of `countcube.VERSION`, the files or any answer) and a bound on the work in flight
(`web.LayerSlots`). Measured on a copy of the real lead cube (4.877 GB of `.npy`), `main` b45b950 ("today") against
the branch, both on Python 3.15.2 and numpy 2.5.4 (a detached base worktree with its own venv). **Every timing is
provisional**: the shared lock (below the normal priority) with other sessions' runs beside; before and after
interleaved in the same hour, min / median of the runs of two rounds (5 each). The runs, scripts and data:
`local/explorer-speed-2026-11-13/`.

What changed:

- **2cf935b, the lean code**: the rows of a view by two binary searches on word A per column (the rows are sorted by
  cell), nothing between read; `reaching` as a range of columns and a range of rows (a cell's rounded corners span its
  rectangle), no `np.unique`; one pass in chunks of `CHUNK_ROWS` (65 536) rows: each condition's mask once, the masks
  of all conditions but one only for the active ones, the dimensions without a filter in runs of up to four adjacent
  3-bit fields counted by one `bincount` of their 4 096 combinations and summed out at the end; cells by runs of
  cells, the few partner rows apart, int64 sums. The answers: `tests/cube_oracle.py` (b45b950's code frozen) against
  the new code over a grid of queries (1 888 answers, every dimension on and off, both modes, every level, the border
  modes, views; chunks across cells) and the web's answers on the sample (400); on the real cube **0 of 454** HTTP
  answers (wave 20's 439 checks and the page's requests) and **0 of 45** in-process answers differ from today's, byte
  for byte.
- **8eb113b, the arrays held once**: the keys and counts views of the (n, 3) rows (copies of the columns held each
  array twice while it loaded), one array read at a time.
- **7851dc7, the bound**: at most `COUNTRY_SLOTS` (2) computations at once, the others waiting without a thread
  (`COUNTRY_WAIT_MAX` 30 s, then 503), each stopped between two chunks when its client goes away (a task awaiting
  `http.disconnect`: the page aborts its fetch on every move) or after `COUNTRY_SECONDS_MAX` (120 s, 504).
- **c702692, after the review**: the thread runs through anyio's `to_thread.run_sync(abandon_on_cancel=True)`, so a
  request cancelled while it computes also stops at its next chunk (Starlette's middleware cancels through an anyio
  scope, which `run_in_threadpool` held until the thread's end: all 200 chunks of a test ran). The table below is
  7851dc7's; the 454 answers were compared again on c702692, 0 different.

The chunk (in-process, the ten requests of wave 20's alternatives, n = 3): 65 536 rows was the fastest of 4 096 /
16 384 / 65 536 / 262 144 / 1 048 576 on every request (the country view's histogram 0.65 / 0.53 / 0.50 / 0.83 / 0.88
s): small enough for a chunk's temporaries to stay in the CPU's caches, large enough for numpy's cost per call.

### Step by step

The app of each worktree, wave 20's `probe.py` phases (cold, warm, replay of the page's requests, the pair, the
quick zoom), interleaved today, lean, bound, today, lean, bound between 10:28 and 11:36; seconds warm min / median of
the two rounds pooled (n = 10; the page's open requests 20, its desktop and Pixel 7 views); memory the process tree's
(psutil every 50 ms) and the OS's peak private. Provisional (shared lock).

| Measure | today (b45b950) | lean (8eb113b) | lean with the bound (7851dc7) | mapped, stage 2 (`explorer-mmap`; in brackets stage 1, 255410a, interleaved with it in the afternoon) |
| --- | ---: | ---: | ---: | ---: |
| the page's first view: /histogram L8 | 6.63 / 7.20 | 0.49 / 0.52 | 0.50 / 0.54 | 0.60 / 0.67 (0.56 / 0.62) |
| the page's first view: /cells L8 (the padded box) | 0.94 / 1.12 | 0.09 / 0.10 | 0.10 / 0.11 | 0.11 / 0.15 (0.12 / 0.16) |
| zoom 7 / zoom 9: /histogram L8 | 6.57 / 7.00, 3.96 / 4.31 | 0.49 / 0.51, 0.30 / 0.31 | 0.49 / 0.53, 0.30 / 0.33 | 0.61 / 0.66, 0.38 / 0.45 (0.56 / 0.60, 0.35 / 0.38) |
| spots: /histogram; the picked cell's /histogram | 1.77 / 2.05; 0.54 / 0.61 | 0.11 / 0.12; 0.02 / 0.02 | 0.11 / 0.12; 0.02 / 0.03 | 0.14 / 0.14; 0.03 / 0.03 (0.13 / 0.14; 0.03 / 0.03) |
| the whole country at level 4: /histogram; /cells | 8.63 / 8.90; 1.30 / 1.46 | 0.68 / 0.71; 0.14 / 0.16 | 0.67 / 0.72; 0.13 / 0.16 | 0.94 / 1.34; 0.22 / 0.79 (0.70 / 0.85; 0.16 / 0.21) |
| the degree square at level 1: /histogram (wave 20's slowest) | 11.03 / 11.29 | 0.80 / 0.83 | 0.81 / 0.90 | 0.97 / 1.77 (0.83 / 1.02) |
| the same requests in one process, mapped against read into memory, alternating (min, n = 7): the country L8, L4, the degree square L1 | | | | 0.695, 0.810, 1.070 against 0.661, 0.783, 1.068 s |
| cold: lines_1's first request (two rounds; stage 2 five starts) | 1.31; 0.77 | 0.32; 0.47 | 0.34; 0.42 | 0.01-0.02 (0.56-1.35) |
| private at rest; every level loaded (GB) | 0.54; 5.12 | 0.54; 5.13 | 0.54; 5.13 | 0.54; **0.58** (0.54; 5.13) |
| peak private while lines_1 loads (GB) | 6.69 | 5.13 | 5.13 | 0.58 (5.13) |
| **OS peak private over the pass (GB, two rounds)** | **11.41; 11.25** | **5.14; 5.14** | **5.13; 5.14** | **0.63; 0.63** (5.15; 5.14) |
| working set with every level read (GB; mapped pages are file-backed, not private) | | | | 3.71 (4.71) |
| the first view's /cells and /histogram at once: wall; private above the settled level | 6.97-7.66 s; +3.47 GB | 0.53-0.61 s; +0.01 GB | 0.56-0.61 s; +0.01 GB | 0.74 / 0.76 and 0.62 / 0.72 s; +0.01 GB (0.65 / 0.67 and 1.02 / 1.12 s; +0.01 GB) |
| quick zoom, four histograms at once (wave 20's measure): wall; private above | 11.12-11.65 s; +6.12 GB | 0.74-0.96 s; +0.02 GB | 1.08-1.47 s; +0.01 GB | 1.50 / 1.67 and 1.56 / 1.71 s; +0.01 GB (1.30 / 1.45 and 2.09 / 4.40 s) |
| quick zoom the page's way, steps 0.5 s apart (each abandoned at the next): wall to the last answer; private above; CPU | 9.03-9.47 s; +5.18 GB; 35-37 s | 1.81-1.84 s; +0.01 GB; 1.7-2.0 s | 1.81-1.85 s; +0.01 GB; 1.7-1.8 s | (not run) |
| the same, steps 0.15 s apart (abandoned while they compute) | 7.93-8.77 s; +6.06-6.70 GB; 35-37 s, busy 3.1 s after the last answer | 1.05-1.07 s; +0.01 GB; 2.5-2.7 s | **0.77-0.79 s; +0.01 GB; 0.8 s** | 0.84 / 0.88 and 0.90 / 0.96 s; +0.01-0.02 GB; 0.9 s (0.79 / 0.82 and 0.84 / 0.93 s; +0.02 GB; 0.8 s) |
| the page (Chromium 1400 × 900), a fresh server: open, cells / histograms shown (ms; stage 2 min / median of 5 rounds) | | | | 2 659 / 3 251; 1 547 / 1 954 (3 314 / 3 776; 2 409 / 2 709) |
| the page (Chromium 1400 × 900, warm): open, cells / histograms shown (ms) | 2 030-2 173 / 8 698-8 889 | (not run) | 864-874 / 1 280-1 292 | 1 104 / 1 851; 1 676 / 2 997 (844 / 1 000; 1 347 / 1 560) |
| the page: zoom 7, 8, 9, histograms shown (ms) | 8 383-8 583, 6 513-6 556, 5 028-5 283 | (not run) | 1 082-1 192, 912-944, 812-852 | medians 1 236, 1 047, 940 (1 104, 1 054, 898) |
| the page: Pixel 7 open, cells / histograms (ms) | 2 134-2 424 / 8 798-9 285 | (not run) | 803-839 / 1 274-1 376 | 848 / 1 506; 1 318 / 2 532 (872 / 1 470; 1 354 / 2 847) |
| the page's sessions: the server's OS peak private (GB) | | | | 0.63 (1.33) |

(The quick zoom and the page: medians of each round; the page's times include its 300 ms debounce.) Over wave 20's
whole warm table, median against median, the histograms are 7.7-25.8 times faster and /cells 3.0-11.5 times. A
request's temporaries are a chunk's: the pass's peak is the loaded arrays plus 0.01 GB, the pair and the bursts
+0.01-0.02 GB above the settled level; the load holds an array once. The lean code alone removed the memory of a quick
zoom and most of its time; with steps 0.5 s apart every request ends before the next step, so the bound has nothing to
cut; with steps 0.15 s apart (a slower server, the VPS's one core, a larger cube) it stops the abandoned requests
(CPU 2.5-2.7 → 0.8 s). Its cost: four requests at once that nobody abandons run two by two. The page's first open on a
fresh server still waits about 2 s for its cells (the outline's cuts of every level and lines_8's load).

**Stage 0, libraries** (the user's rule: a library looked at first; the brief bounded it): DuckDB 2.0.0 and Polars
2.1.0 on the three slow requests (the country view and the Tatras at level 8, the whole country at level 4), every
answer today's. Single-threaded, what the VPS's one core gives, the lean numpy code is the fastest: 0.52 s for the
country view against 2.5-3.2 s (Polars) and 4.4-4.8 s (DuckDB); with 24 threads Polars on the loaded arrays 0.29 s,
DuckDB on its own file 0.72 s (0.36 s on a file it had just written), Polars on mapped IPC files 0.43 s. DuckDB's file
holds the four arrays in 0.47 GB instead of 1.76 GB (3.7 s to convert), 0.46-0.64 GB private at the peak; Polars needs
a copy of the arrays (3.56 GB) or IPC files (1.07-1.33 GB). They add a 15-25 MB (DuckDB) or 55 MB (Polars) wheel and
0.1-0.4 s of import; numpy stays, DuckDB's compressed file is worth a second look only when cubes outgrow
memory-mapping. Threads (not built): the chunks are independent exact partial sums, so a pool per process could take
them, with the slots counting threads; no gain on the VPS's one core.

The bound needs the page to abort its fetches (it does: `LayerPage.tsx`); behind nginx a client's abort reaches the
app only if nginx closes the upstream connection (its default, `proxy_ignore_client_abort off`; not measured on the
VPS). Next (stage 2, on the lead's word): the arrays memory-mapped with each build in a folder of its own; the chunked
code needs nothing more from a mapped array (no whole-array copy, binary searches on the mapped column).

**Stage 2, the arrays mapped (2026-11-13, branch `explorer-mmap`).** `countcube.build` writes each build's arrays into a
folder of its own (`cube/build-<UTC start>-<random>/`, the names inside as before) and `cube.json` last, naming it;
`Cube` maps them read-only (`np.load(mmap_mode="r")`), a cube built before (the fixed names beside cube.json) where it
is; `remove_stale` (the builder at its end, `web.Countries` once it dropped an old build's maps) removes the earlier
builds, what another process maps on Windows staying for the next attempt. The answers: 0 of the 454 HTTP answers on
the real cube differ from b45b950's, mapped where it is. The writer at real size, once (`country build slovakia` of
the lead run's 3435 tiles into a scratch folder, `--heavy`): 131 s and an OS peak of 15.6 GB private, the eight arrays
byte for byte the lead cube's (0 of 8 sha256 differ), and on that build 453 of the 454 answers identical, the one
left, `/api/countries`, by cube.json's `built` time alone (it now leaves out the new `arrays`). Measured on the same copy of the lead cube against stage 1
(255410a), both on Python 3.15.2, interleaved 16:10-16:44 (probes in two rounds of 5, cold starts 5 each, the page 5
rounds each), the column above; **provisional**: the shared lock, other sessions' heavy runs beside, so the warm
requests moved with the load (the branch 5-80 % slower by the medians, 0-35 % by the mins), while in one process,
alternating, the mapped arrays are 0-6 % slower by the min (wave 20's 3-5 %). The memory is the gain: every level
touched 0.58 GB private instead of 5.13, the OS peak 0.63 GB instead of 5.15 (the mapped pages, 3.71 GB in the working
set once read, are file-backed: the OS cache's, shared and dropped first when memory is short), the page's sessions
0.63 GB instead of 1.33; an array's first request maps it (0.01-0.06 s) instead of copying it (0.18-1.35 s), so the
page's first open on a fresh server shows its cells and histograms 0.5-0.8 s sooner (medians). One step was slower
on the branch in four of the five rounds and faster in one: the page's warm open (its /cells in the browser's timing
1.15, 1.03, 0.50, 0.98, 0.61 s against 0.42, 0.47, 1.51, 0.32, 0.41 s). The phone session's open, the same requests on
the same server a minute later, shows no such difference (the branch faster in three of five), the probe's replay of
the request measured alike on both, and the server's working set stood still through every run (0.86-0.92 GB: no
mapped page left it); the server ran below the normal priority beside other sessions' heavy runs, and the request
took 0.3-1.5 s on either code. Not shown to be an effect of the mapping (the lead's reading of the rounds); an idle PC
or the VPS would tell. A disk-cold first request is not measured (emptying the OS cache needs administrator rights on
this PC). In a
container with the web service's limits (1 GB, no swap, one CPU), the local app on a read-only bind mount of the cube:
every one of the page's 17 requests answered 200 twice, the 21 one-degree boxes at level 1 too (every row of lines_1,
1.68 GB of file under the 1 GB limit), no OOM kill; the process's private 0.18 GB, its file-backed resident at most
0.89 GB (`docker stats` 0.10 → 0.34 GB); slow through the Windows bind mount (the first /cells 25 s, the Tatras box at
level 1 29-33 s), and the cgroup's own figures were not read (Docker Desktop's VM is cgroup v1 here; two attempts, the
brief's bound). The runs, scripts and data: `local/explorer-mmap-2026-11-13/`.

### The layer's requests per user (2026-11-29, tag `history/layer-public`)

Before the layer was opened to every user of the public site, the requests one person's page sends were counted
for its rate (`LAYER_RATE`): the page `#layer` on the sample cube of `tests/test_country_web.py`, driven in
Playwright's Edge on a desktop (1280 × 900) and a phone (390 × 844, touch), every request to `/api/countries/*`
counted in the browser, phases started from the opening view (zoom 9). After each settled move the page asks one
histogram per cube in view, and the cells when the view leaves the box it holds (one view's width and height on
every side) or a filter or the level changes; moves closer than `DEBOUNCE_MS` (300 ms) send nothing until the map
stands still. Requests, per step and per minute (desktop / phone):

| Phase | Steps | Requests | Per step | Per minute |
| --- | --- | --- | --- | --- |
| Opening the page | 1 | 3 / 3 | | |
| Browsing: a pan of 40 % every 1.5 s | 20 | 30 / 20 | 1.5 / 1.0 | 57 / 38 |
| Brisk: a pan of 40 % every 0.4 s | 20 | 30 / 20 | 1.5 / 1.0 | 182 / 122 |
| A drag: a pan of 5 % every 0.1 s | 40 | 1 / 1 | 0.03 | 10 / 10 |
| Zoom: 4 steps in, 4 out, every 0.8 s | 16 | 20 / 20 | 1.25 | 82 / 82 |
| A cell clicked every 1 s | 10 | 5 / 10 | 0.5 / 1.0 | 26 / 51 |
| A chart's bar clicked every 1 s | 10 | 12 / 12 | 1.2 | 61 / 62 |
| A chart's bar clicked every 0.4 s | 10 | 16 / 16 | 1.6 | 167 / 166 |

The user's choice (2026-11-29): `240/minute;3000/hour`, above every phase measured; an hour of non-stop brisk use
(about 180 a minute) would reach the hourly bound after 16 to 17 minutes. The two `COUNTRY_SLOTS` stay the bound on
the computing in flight. Measured with one cube in view: the page asks each cube in view its own histogram and cells,
so a view over two countries' cubes sends about twice as many (brisk panning about 360 a minute, over the bound);
with Slovakia alone on the site nothing changes, a second country's cube is the time to measure again. The script
and its output: `local/layer-public-2026-11-29/`.

## The terrain statistics of step 1 (2026-11-03, branch `elevation-filter`)

The viewer's percentile filters need the heights of each search area's land (docs/roadmap.md,
"Elevation filters"). `prepare_data` counts them right after the shore zone, in the Compute bar
"terrain statistics" (`hypsometry.land_histogram`): an exact histogram of 0.1 m bins over blocks
of about 1 Mpx of rows, within a tile's core only, summed over the tiles. The anchors' band of
`--min-elevation`/`--max-elevation` in `_lines` is a mask over the anchors (milliseconds).

Measured with `tools/perf_profile.py --cores 7` under the exclusive lock on cached data, with
main's code (6d9d2c2) against the branch's (26adeea), both exported:
- four pairs on the Gozo coast with `--tile-size 5000` (6 tiles, the largest 50.2 Mpx), one of
  them with `--tracemalloc`;
- one pair of R40 (a 1 m circle of 600 m).

| | main | the branch |
| --- | ---: | ---: |
| the bar "terrain statistics", Gozo coast (6 tiles) | – | 0.3 s in every run (about 0.05 s a tile) |
| the bar, R40 | – | 0.0 s |
| step 1's wall time, Gozo coast | 39.0-41.9 s | 40.0-41.6 s |
| step 1's peak RSS, Gozo coast (the surface pair's medians of the gap filling) | 1 710-1 925 MB (mean 1 815) | 1 704-1 904 MB (mean 1 806) |
| step 1's peak of the traced heap (`--tracemalloc`) | 1 344 MB | 1 347 MB (the bar's own: 296 MB) |

- The peak RSS of identical runs varies by about ±110 MB here. The traced heap shows no array
  held past the bar, so `PIXEL_BYTES` stays 50.
- The results are byte for byte in every pair: `lines.csv`, `lines.geojson` up to its
  "findaline" part, and `data.js` and `lines.js` from their "lines". The terrain goes into
  their heads, before "lines".
- `tests/regression.py`'s sets water and search, and R56, gave every checksum unchanged.
- The viewer ranks each line's anchors once when a run is loaded: a binary search in 101
  quantiles per anchor.

## Window reads (2026-11-04, branch `window-reads`)

The layers read by windows of big remote files (`sources/readers/windows.py`: FileBlocks, the USGS blocks,
Scotland's and British Columbia's) cached about a third of what they downloaded. The estimate of the data of every
current source (docs/country-precompute.md, section 2) put the difference at about 37 of its 49.5 TB.

### How it was measured

`tools/perf_window_reads.py` downloads a layer's blocks over a circle into an empty scratch cache, each mode in a
child process (GDAL's settings must be in the environment before it starts), and counts:
- the bytes and requests of GDAL's /vsicurl/ from GDAL's network statistics (`CPL_VSIL_NETWORK_STATS_ENABLED`,
  read through ctypes from the GDAL library that rasterio carries);
- the bytes and requests of our own range requests (`ranges.get_range`);
- the seconds and the process's peak memory;
- what the files' internal tiles predict (`BLOCK_SIZE_x_y` of their headers), summed per block and each tile once.

### Why a block costs 2.35 times its tiles

A block of 1000 px over a file's tiles of 512 px touches 2.95 x 2.95 tiles on average: 2.28 times its own pixels.
GDAL reads every touched tile whole, and the next block reads the tiles it shares with this one again. The
prediction from the headers matched the measured bytes to 0.2 % (Austria: 65.7 MB predicted, 65.8 MB downloaded for
12 blocks; Canada: 111.5 / 111.6 MB).

| 12 blocks of 1 km | Downloaded | Each tile once (the file's density) | Cached | Downloaded / cached |
| --- | ---: | ---: | ---: | ---: |
| Austria (Innsbruck) | 5.5 MB/km² | 2.3 MB/km² | 1.85 MB/km² | 3.0 |
| Canada (Squamish) | 9.3 MB/km² | 3.9 MB/km² | 2.4 MB/km² | 4.0 |

The rest of the difference is the files' compression (LZW without a predictor) against the cache's (DEFLATE with
the floating-point predictor).

### What GDAL does (measured)

- **GDAL's cache of ranges** (`CPL_VSIL_CURL_CACHE_SIZE`) never serves a block that the app reads with
  `GDAL_HTTP_MULTIRANGE=YES`: a multi-range request bypasses it, and so do `PARALLEL` and the default. With 256 MB
  and one thread, a block-by-block read still downloaded 88.0 of 88.0 MB. Only `SERIAL`, each range a request of its
  own, goes through it: then 50.0 MB, equal to "each tile once" (49.8 MB).
- **A big window through /vsicurl/** is fetched exactly, tiles only and in 1-2 requests, only with
  `GDAL_NUM_THREADS` > 1 (48.01 MB for tiles of 47.99 MB). With one thread GTiff reads it tile by tile with
  read-ahead: 1.2-1.45 times the bytes and many requests.
- **With `GDAL_NUM_THREADS` > 1 an answer cut short goes unseen.** A tile range cut short once or every time
  (`tests/http_server.py`, `truncate`) left wrong values and no error in `net.gdal_errors()`; with one thread GDAL
  asked again or raised. So the app keeps one thread, and the grouped reads fetch their bytes themselves (below).
- **Through rasterio's opener** (`rasterio.abc.MultiByteRangeResourceContainer`) GTiff asks a window's tiles in
  one `get_byte_ranges` call, a range per row of tiles, only up to some size. A window of 6000 x 4000 px of
  Luxembourg's float64 went tile by tile in plain reads: 831 requests whole, 36 in strips of 512 rows, the same
  bytes. Even in strips, Canada's and the USA's files went partly tile by tile (417 and 844 requests for 72
  blocks), so each strip's tiles are now fetched beforehand from the header's offsets (`RangeFile.prefetch`, a
  request per row of tiles) and GDAL's reads served from them. A COG's tiles in a row lie a few bytes apart (each
  tile's size before it, its last bytes after it), so the ranges are merged across gaps of up to 16 KB; GDAL asks a
  row 4 bytes beyond the last tile's trailer, so each tile is prefetched with 64 bytes on either side (without
  them every row was fetched twice: Canada 382 MB instead of 274).

### C: range by range through GDAL's cache, the blocks in squares

`Windows(serial=True)`: GDAL_HTTP_MULTIRANGE SERIAL and a cache of 256 MB (`sources.net.RANGE_CACHE_BYTES`, set in
the environment when `sources.net` is imported), and `download_layers` hands the layer's blocks to its pool in
squares of 4 x 4, each square's blocks read one after another by one thread. Squares as plain tasks of the pool did
not reuse much (8 threads read neighbours at the same time: Canada -32 %, Austria -40 % at 16 blocks).

| Blocks (one circle each) | Today: MB / GET / s | C: MB / GET / s |
| --- | --- | --- |
| Austria, 36 | 199 / 39 / 12.6 | 105 / 81 / 7.2 |
| Luxembourg, 12 | 136 / 85 / 8.1 | 124 / 239 / 4.2 |
| British Columbia at Fernie (1:20 000 sheets of one-row strips), 16 | 559 / 483 / 57.7 | 236 / 132 / 28.4 |
| British Columbia at McIntyre Bluff (1:2 500 tiles), 9 | 53 / 61 / 19.4 | 48 / 50 / 23.0 |
| Wales, 16 | 55 / 27 / 2.4 | 39 / 76 / 3.4 |
| New Zealand, 16 | 51 / 17 / 9.3 | 30 / 37 / 11.1 |
| Finland (2 km blocks), 12 | 50 / 18 / 6.1 | 42 / 58 / 7.7 |
| Tasmania (2 km blocks), 9 | 85 / 14 / 10.0 | 52 / 26 / 18.3 |
| Svalbard (ArcticDEM, 2 km blocks), 16 | 26 / 19 / 5.3 | 15 / 39 / 6.9 |
| Scotland (a file per block), 12 | 176 / 72 / 4.5 | 176 / 36 / 12.0 |
| Canada, 36 | 296 / 50 / 15.0 | 149 / 88 / 23.2 |
| USA (Zion), 30 | 169 / 32 / 8.7 | 118 / 128 / 26.0 |

C saves bytes nearly everywhere but asks more requests, one after another, and where each request waits long (S3
across the ocean) it is slower. **Decided (the user, 2026-11-04): C only where it was faster too**: Austria,
Luxembourg and British Columbia (its strip sheets gain far more than its tiles lose). With 64 MB of cache instead
of 256: Austria -43 % instead of -47 %, Canada -42 % instead of -50 %. `search.DOWNLOAD_PROCESS_BYTES` holds the
cache (768 MiB).

Japan's Forestry Agency files (2026-11-28; `mie`, 16 blocks of 500 m at Gozaisho, `--mode serial=1 --mode serial=0`,
the seconds taken in the lock's shared lane, not alone): one multi-range request per block 69.9 MB / 19 GET /
36.8 s, range by range 37.3 MB / 39 GET / 11.6 s (each of the 81 tiles once: 37.1 MB; a block of 500 m lies over
2-3 x 2-3 tiles of 256 m and shares most with the blocks beside it). Faster too, so C by the same rule: `RfBlocks`
is serial for every source of `japan_forest.py` (one bucket, one file layout; measured on Mie's only; `niigata` and
`toyama` since 2026-11-28).

### B: the country prefetch in groups

`download_layers(group_m=)` (`country._prefetch` with `PREFETCH_GROUP_M`): each square of group_m is one task of
the pool. `windows.read_group` opens each file once through `sources/readers/ranges.py` and reads one window over the
blocks that need it, in strips whose tiles are fetched beforehand. Every range is asked by requests and taken only whole: HTTP 206 with the
Content-Range asked and as many bytes, else asked again. The blocks are composed as `_read_block` composes each, so
the cache is the same byte for byte. Checked with `tools/cache_diff.py` against block-by-block caches of Austria,
Canada, Wales, New Zealand, Luxembourg, Scotland, British Columbia (strips; tiles with PixelIsPoint files),
Finland, Tasmania and Svalbard (the geoid), and offline in `tests/test_window_groups.py`.

#### The size of a group

A group of G px over a file's tiles of T px reads (1 + T/G)² times the file's own bytes (each tile once, the tiles at
its edges once more with the neighbouring group), against 2.28 for blocks of 1000 px over tiles of 512. The model
below takes the measured factor of today's blocks per source; its window held whole costs about 8 bytes a pixel
(the values and mask, the strip being read, the blocks' arrays), times the pool's 8 threads:

| | Today (blocks of 1 km) | 5 km | 10 km | 20 km | 50 km (a file) |
| --- | ---: | ---: | ---: | ---: | ---: |
| Canada's lidar, both models (TB) | 29.8 | 15.2 | 13.8 | 13.2 | 12.8 |
| USA, 3DEP 1 m (TB) | 21.4 | 16.4 | 15.6 | 15.2 | 15.0 |
| ArcticDEM (TB) | 4.4 | 3.6 | 3.0 | 2.8 | 2.6 |
| New Zealand, both models (TB) | 2.1 | 1.5 | 1.3 | 1.3 | 1.2 |
| Austria, both models (TB) | 0.9 | 0.5 | 0.4 | 0.4 | 0.4 |
| The other window sources (TB) | 0.9 | 0.8 | 0.7 | 0.7 | 0.7 |
| **Together (TB)** | **59.5** | **38.0** | **35.0** | **33.6** | **32.7** |
| Requests a km² and file (tiles of 512 px) | 1 | 0.43 | 0.21 | 0.10 | 0.04 |
| Memory, 8 threads, 1 m data (the model; measured below) | ~0.3 GiB | 1.5 GiB | 6 GiB | 24 GiB | 149 GiB |

**Decided (the user, 2026-11-04): 10 km.** Groups larger than that need the blocks composed row of blocks by row of
blocks as the strips come in, so that the memory grows with G and not G² (about 0.15 GiB a thread at 20 km): a
later step worth 4-7 % of the window sources' bytes.

#### Measured (the prefetch of each strip and its padding in place)

One thread, the same 72 blocks (a circle of 3.5 km; a group of 10 km is not full there), MB / GET / seconds / peak
memory of the process:

| | Blocks | Groups of 5 km | Groups of 10 km |
| --- | --- | --- | --- |
| Canada (Squamish) | 483 / 86 / 77.8 s / 180 MB | 289 / 62 / 58.6 s / 585 MB | 274 / 54 / 52.5 s / 751 MB |
| USA (Zion) | 385 / 88 / 112.1 s / 162 MB | 282 / 158 / 77.4 s / 553 MB | 266 / 112 / 89.9 s / 1187 MB |

A thread reads a km² 1.3-1.5 times as fast in groups: fewer bytes, and one request per row of tiles instead of
one per block. With 8 threads the groups are as fast only where there are enough of them for the threads: on the
circle of 3.5 km, 1-9 squares, groups of 10 km took longer than the blocks (Canada 32.5 s, USA 55.3 s against 17.7
and 21.9 s). On a circle of 7.5 km with groups of 5 km (9-16 squares; the blocks' rate from the circle of 3.5 km):

| 8 threads | Blocks | Groups of 5 km |
| --- | --- | --- |
| Canada | 9.6 MB/km², 244 blocks a minute | 5.1 MB/km², 380 blocks a minute, 2.1 GB peak |
| USA | 5.4 MB/km², 197 blocks a minute | 3.7 MB/km², 253 blocks a minute, 2.4 GB peak |
| Austria | 5.5 MB/km², 190 blocks a minute (C: 2.8 MB/km², 325) | 3.0 MB/km², 660 blocks a minute, 0.8 GB peak |

A country holds thousands of groups, so its threads stay busy and a group of 10 km reads as fast per thread as its
measurement on one thread. One full group of 10 km (Canada, a circle of 10 km on one thread, 484 blocks: 1311 MB,
4.85 MB/km², 192 GET, 233 s (193 s in a second run), 124-150 blocks a minute) peaked at 1.84 GB: 17 bytes a pixel,
not the model's 8. The window and its mask (5 B), the blocks being composed (4 B), every block's slice held until the
window was done (4 B) and GDAL's block cache holding the window's decoded tiles while its file is open (4 B; one
cache for the process, at most `GDAL_CACHEMAX`, 5 % of the memory: 3.1 GB on this PC). The slices are now applied one
by one (`_group_values` yields them): 1.50 GB, the same 1311 MB in 192 requests. Eight threads at 10 km: 8 times
about 0.9 GB and GDAL's cache, about 10.5 GB, well within the 45-50 GB of either machine (docs/country-precompute.md,
4.1); the prefetch runs before the country's workers start.

#### The group size follows the files' pixels (2026-11-08, branch `adf-downloader`)

`tools/area_download.py` downloaded Luxembourg and Scotland (0.5 m float64 COGs) at the app's minimum resolution of
1 m with groups of 10 km, and the passes were OOM-killed at 17-49 GB on a server of 62 GB without swap (Luxembourg
11 times, Scotland 7, New Zealand 6, Wales 2): a group's window is read on the files' own pixels, whatever the grid's
resolution, so a 10 km group of 0.5 m data holds four times the pixels of the measurement above. Measured on
Luxembourg's MNT (`perf_window_reads.py --radius 3600 --resolution 1`, the circle at the centre of a 10 km square, one
thread, 64 blocks; the macOS peak, bytes not KB, after the tool's fix):

| One thread, 64 blocks of 1 km | Downloaded MB | GET | Seconds | Peak memory |
| --- | ---: | ---: | ---: | ---: |
| Groups of 5 km (4 squares) | 639 | 306 | 76 | 1.78 GB |
| Groups of 10 km (1 square, its window 8 x 8 km) | 627 | 149 | 40 | 4.46 GB |

The 10 km group saves 2 % of the bytes and half the requests at 2.5 times the memory (a full square would hold
10 x 10 km: about 7 GB). `tools/area_download.py` now sizes the groups by the finest native resolution of the plan's
grouped layers (`_group_m`: `country.PREFETCH_GROUP_M` times it, 5 km for 0.5 m files, 20 km for ArcticDEM's 2 m),
sets `GDAL_CACHEMAX` 512 MB per pass (GDAL's default is 5 % of the memory for every pass at once) and starts a pass
again when it passes `--max-memory-gb` (a quarter of the machine's memory by default).

## Loading a run in the browser (2026-11-04, branch `run-loading-progress`)

A large run opened with no feedback: the result page said "Loading the run…" while data.js came in as a
`<script>` (no progress events), then froze while the model was built; the 3D view showed one spinner from the
request to the mesh. `tools/perf_run_load.py` measured where the time goes, before any change, on the five runs
below (the local app on a scratch data folder, headless Chromium 156, three rounds per run in fresh profiles,
medians; the downloads over loopback, so the gzipped size of each data.js, as nginx sends it at level 5, gives the
time on a real line). The page's phases are User Timing measures (`viewer/src/perf.ts`, "fal:run:*", "fal:3d:*").

| Run | Lines | data.js / gzip MB | gzip at 10 / 50 Mbit/s (s) | script: download and parse (s) | toLine | group | result shown | longest task | JS heap MB |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| gozo-brzeg-2 (2026-10-25) | 695 142 | 115 / 28.6 | 24.0 / 4.8 | 1.03 | 0.05 | 0.60 | 2.16 | 0.90 | 595 |
| coast-100-m within Gozo (2026-10-28) | 403 026 | 90.5 / 24.7 | 20.7 / 4.1 | 0.84 | 0.03 | 0.26 | 1.49 | 0.51 | 441 |
| Bełchatów | 338 694 | 51.8 / 11.2 | 9.4 / 1.9 | 0.46 | 0.02 | 0.19 | 1.00 | 0.34 | 242 |
| Schneewigi | 187 987 | 40.3 / 10.4 | 8.7 / 1.8 | 0.35 | 0.02 | 0.13 | 0.92 | 0.28 | 202 |
| Ta' Għammar | 3 241 | 5.6 / 0.5 | 0.5 / 0.1 | 0.09 | 0.00 | 0.00 | 0.32 | 0.06 | 30 |

- The download is the cost on a real line: 24 s for the largest run at 10 Mbit/s with nothing on the screen. The
  work after it is short on a desktop (0.7 s, most of it the grouping; the longest task 0.9 s): no Web Worker now.
- fetch + JSON.parse of data.js from the HTTP cache took 0.68 s where the script took 0.98 s (0.53 / 0.76 s,
  0.28 / 0.41 s for the next two runs), and JSON.parse read all five files (no NaN or Infinity in them).

The 3D view of each run's first line (seconds; the server's part is the patch's request until its first byte):

| Run | Level | Server | Patch MB | Mesh | Profile | Imagery (tiles) | Terrain and profile ready |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Bełchatów | full | 0.89 | 1.50 | 0.38 | 2.25 | 10.29 (260) | 3.78 |
| Schneewigi | full | 2.43 | 3.85 | 1.63 | 1.02 | 4.97 (310) | 5.38 |
| Ta' Għammar | full | 1.10 | 0.18 | 0.40 | 4.14 | 1.36 (111) | 5.86 |
| Gozo, two runs | full | 0.78-1.43 | 0.16 | 0.35 | 0.72-1.06 | 1.66-2.37 (129) | 2.3-2.7 |
| all five | phone | 0.77-1.54 | 0.06-1.24 | 0.09-0.26 | 0.34-0.90 | 0.6-4.3 (64-96) | 1.4-2.9 |

The imagery is the longest stage, then the server's patch (the profile waits for it: the quick lane takes one task
at a time); the mesh blocks the page up to 1.6 s. Not measured: phones.

The VPS, read from the monitoring on 2026-11-05 (VictoriaMetrics, nginx's metrics log; a 30 s window holds about one
request at this traffic, so the windows' medians are about the requests): 6 patches, all answered, all within the last
day, of 242 kB on average.

| `/api/patch` on the VPS (s) | Median | 90 % | Largest | Mean |
| --- | ---: | ---: | ---: | ---: |
| The app's answer (`upstream_time`: the quick lane's queue and step 1) | 1.69 | 7.71 | 11.45 | |
| The whole request (`request_time`) | 1.69 | 7.74 | 11.45 | 3.62 |

Nearly all of it is the server's: the stage "server" can last 11 s there, and sending the answer about 0.03 s. Six
requests say little, so the moving bar stays and no estimate of the time was added. data.js cannot be told apart: it
falls in the group "app" with the bundles, whose windows reached 21 s at their 99th percentile (of 392 requests); that
fits a large run's download but does not show it.

### What was done

- The result: data.js is downloaded over http(s) by XMLHttpRequest (`viewer/src/download.ts`: a fetch's streamed
  body left headless Edge's tests without the run) and its bytes counted against `X-Findaline-Bytes` (`web.SIZE_HEADER`,
  set by `web.RunFiles`: nginx's gzip drops Content-Length), then read by JSON.parse; a file JSON.parse refuses is
  loaded as a script from the HTTP cache (`viewer/src/result/load.ts`). The page names the phase with a bar
  (`result/view/RunLoading.tsx`: downloading x of y MB, reading the lines, grouping them), the model built after a
  paint (`model.ts buildModel`, `paint.ts nextPaint`). A run's map.html loads data.js through the viewer
  (`map/main.tsx`), so served maps and share links get the bar; from disk the script, with the phases only.
- The 3D view: the status names the stage with a bar (the server, the download x of y MB, unpacking, building the
  mesh: `view3d/main.ts`, the root's `data-stage`), and the imagery counts its tiles.
- Not done (the user's choice): storing the data in the browser; the HTTP cache keeps data.js (ETag, 304).

### After the change (the same five runs, `tools/perf_run_load.py`)

Measured from the request of data.js to the result shown (the medians of "shown" moved with the app's own start in
a fresh profile, up to 0.7 s from round to round), and the main thread's long tasks from that request on:

| Run | Request to result shown (s) | Main thread blocked (s) | Longest task (s) |
| --- | ---: | ---: | ---: |
| gozo-brzeg-2 | 2.02 -> 1.76 | 0.90 -> 1.25 | 0.90 -> 0.91 |
| coast-100-m within Gozo | 1.39 -> 1.23 | 0.51 -> 0.81 | 0.51 -> 0.52 |
| Bełchatów | 0.89 -> 0.89 | 0.34 -> 0.52 | 0.34 -> 0.38 |
| Schneewigi | 0.82 -> 0.65 | 0.28 -> 0.39 | 0.28 -> 0.24 |
| Ta' Għammar | 0.21 -> 0.17 | 0.06 -> 0.00 | 0.06 -> 0.00 |

The result shows as soon or up to 0.26 s sooner. The main thread is blocked up to 0.35 s longer in all: Chromium
parsed the script on a background thread, while JSON.parse runs on the main thread (0.35 s for 115 MB). That time is
a task of its own with "Reading the lines…" painted before it, and the longest task (the grouping) stayed as it was.
The 3D view's stages took the same time as before (the server 0.7-2.0 s, the mesh up to 1.3 s).

## Columns in the page (2026-11-15, tag `history/store-columns`)

Store wave 1 of the line-volume work (docs/line-volume/spec-store.md 1.2, 1.8). The result page now reads a run's
`data.js` rows into typed-array columns and drops the rows (`types.ts` `lineColumns`). It makes a `Line` object only
for a line it draws, lists, selects or saves (`ResultModel.lineAt`). Over http, a body cut to nothing by Chromium's
string limit now shows "This result is too large for this browser." instead of crashing the tab. This section holds
the spec's T5 and T6 measured before (`main` c8a079a) and after the change.

### How it was measured
- **Machine and lock:** this PC, under `tools/test_lock.py run --exclusive`.
- **Browser:** headless Chromium 156 through Playwright, desktop 1400 × 900, a fresh context each round, the local
  app on a scratch data folder.
- **Script:** C1's `t56.py`, kept in the task's private folder. It opens the result as `tools/perf_run_load.py` does
  and reads the page's `fal:run:*` marks.
  - *First picture:* the page time of the first frame with the model and the map's canvas, as in part E2.
  - *Heap:* `usedJSHeapSize` with `--enable-precise-memory-info`, two frames after that frame. It includes the
    typed arrays' backing stores.
  - *Changes:* a filter change (clearance at least 2 m, then back) and a grouping change (the distance × 1.5, then
    back). Each is timed from the call to two frames later, the map drawn again.
- **Rounds:** three for each run. `perf_run_load.py` (3 rounds, no 3D view) ran after it, in the same pass.
- **Retained heap:** measured once per run, in the shared lane: V8's heap profiler forced a full collection
  (`HeapProfiler.collectGarbage`) 2 s after the first picture, then `Runtime.getHeapUsage`.

**The runs.** They were searched again, so this table does not compare with part E2's BAH of 949 160 lines.
- **BAH-C4:** the target rig at Il-Bahrija, the same search as round 1's P1 (`lines.csv` sha256 equal). 2 010 351 lines,
  `data.js` 448.8 MB.
- **MGp-C4:** searched again too (3 525 979 lines; equal to P1). E2's `cut_run.py` made two copies of its first N rows:
  - 2 290 000 lines: `data.js` 530 387 386 characters, 1.2 % under Chromium's longest string of 536 870 888.
  - 2 500 000 lines: 579 253 755 characters, over the limit.

### T5 and T6, every round

The run's line count and `data.js` size are given above. "gc" is the heap after the page's `gc()` and 50 ms.

| run | code | round | first picture s | heap MB | heap after gc MB | filter change s | grouping change s | filter back s | grouping back s |
|---|---|---|---|---|---|---|---|---|---|
| BAH-C4 | main | 1 | 8.46 | 2079 | 1602 | 1.55 | 1.61 | 2.38 | 2.36 |
| BAH-C4 | main | 2 | 7.83 | 2079 | 1602 | 1.48 | 1.69 | 2.31 | 2.63 |
| BAH-C4 | main | 3 | 7.91 | 2076 | 1602 | 1.54 | 1.76 | 2.57 | 2.51 |
| BAH-C4 | columns | 1 | 6.82 | 1709 | 569 | 1.20 | 1.50 | 2.40 | 1.78 |
| BAH-C4 | columns | 2 | 5.64 | 1708 | 569 | 1.08 | 1.49 | 2.32 | 1.76 |
| BAH-C4 | columns | 3 | 5.74 | 1708 | 569 | 1.13 | 1.50 | 2.35 | 1.78 |
| 2.29 M cut | main | 1 | 10.13 | 2512 | 1948 | 2.42 | 2.23 | 3.23 | 3.16 |
| 2.29 M cut | main | 2 | 10.45 | 2511 | 1948 | 2.79 | 2.13 | 3.45 | 3.13 |
| 2.29 M cut | main | 3 | 11.23 | 2511 | 1948 | 2.43 | 2.05 | 3.02 | 3.22 |
| 2.29 M cut | columns | 1 | 6.89 | 2007 | 661 | 1.69 | 1.81 | 2.85 | 2.21 |
| 2.29 M cut | columns | 2 | 6.92 | 2026 | 661 | 1.74 | 1.80 | 2.85 | 2.29 |
| 2.29 M cut | columns | 3 | 6.78 | 2007 | 661 | 1.69 | 1.81 | 2.84 | 2.18 |
| 2.5 M cut | main | 1 | the renderer crashed | | | | | | |
| 2.5 M cut | columns | 1 | "This result is too large for this browser." | | | | | | |

**The load's phases** (medians of the three rounds, s):

| run | code | download | parse | lines | filter | group | ranges | rows |
|---|---|---|---|---|---|---|---|---|
| BAH-C4 | main | 1.62 | 1.82 | 0.34 | 0.04 | 2.23 | 0.42 | 0.15 |
| BAH-C4 | columns | 1.30 | 1.72 | 0.40 | 0.02 | 1.67 | 0.30 | 0.08 |
| 2.29 M cut | main | 1.70 | 2.32 | 0.47 | 0.05 | 3.11 | 0.63 | 0.18 |
| 2.29 M cut | columns | 1.53 | 2.12 | 0.48 | 0.02 | 2.08 | 0.35 | 0.08 |

The phases:
- *lines:* making the Line objects (main) or reading the columns (columns).
- *group:* the greedy grouping, the same algorithm in both. The columns hand it typed arrays.

**`perf_run_load.py` medians.** Same pass; *shown* is from the page's start to the result drawn, in s.

| run | main: shown | main: heap MB | columns: shown | columns: heap MB |
|---|---|---|---|---|
| BAH-C4 | 7.77 | 2089 | 6.00 | 1745 |
| 2.29 M cut | 9.46 | 2661 | 7.01 | 2089 |

**Retained heap after a full collection** (MB):

| run | code | heap | of it the typed arrays | what holds the rest |
|---|---|---|---|---|
| BAH-C4 | main | 1454 | 1 | the Line objects 703, the rows 694 |
| BAH-C4 | columns | 227 | 218 | 9 |
| 2.29 M cut | main | 1765 | 1 | the Line objects 879, the rows 826 |
| 2.29 M cut | columns | 258 | 250 | 8 |

How these were found: the heap profiler's sampling, by the function that allocated what is still live.

### What it means
- **T5, heap under 500 MB at BAH: not met by wave 1.** The reading that counts is the peak after loading: two frames
  after the first picture, the spec's method (the user, 2026-11-15). It is 1.7 GB, against 2.1 GB on main. It is
  measured again once the page reads the binary store (step 2b-C). The other two readings:
  - *After the page's own `gc()` and 50 ms:* 569 MB, against 1.6 GB on main.
  - *After the profiler's full collection, 2 s after the first picture* (one round, shared lane): 227 MB, against
    1454 MB on main. Of the 227 MB, 218 MB are the columns (about 113 B a line) and 9 MB objects.
  - What makes up the difference between the readings is not measured. The downloaded text and the parsed rows are
    the likely part, held until V8 collects them.
- **T5, first picture within 3 s: not met.** It was 5.6-6.8 s at 2 M lines (main: 7.8-8.5 s).
  - The download and JSON.parse of a 449 MB text take about 3 s alone.
  - The grouping takes about 1.7 s.
- **T6, a change within 0.3 s: not met.** A filter change takes 1.1-1.2 s at 2 M lines (main: 1.5 s), a grouping
  change 1.5 s (main: 1.6-1.8 s).
  - Almost all of it is the greedy grouping of every line shown. The filter pass over the columns takes 0.02 s.
  - The columns do not change the grouping's algorithm.
  - Part P5's 4-16 ms for a filter measured the filter pass alone, without the grouping.
  - The spec's later steps leave the grouping out of a filter change: the spots stored at saving, view B1.
- **Grouping off** ("Group similar lines" cleared) on BAH-C4: every line is a spot, so every line is drawn and gets a
  Line. One round in the shared lane, indicative.
  - The change took 24.7 s and made 2 010 351 Lines.
  - The heap two frames later was 4.2 GB, and 4.0 GB after a full collection, of which the columns are 225 MB.
  - By the heap profiler, the largest parts are Leaflet's 2 M polylines (about 1.4 GB in the sampled sites of their
    building and projection) and the Lines (717 MB).
  - Nothing was changed for it: making no Line would leave the polylines, which draw each shown line. The spec's
    result view draws at most 5 000 strokes (view B).
  - On main the same probe got no answer: its renderer was gone after the change, and the probe waited until the
    lock's timeout.
- **The 2.29 M cut opens in 6.9 s** with 258 MB kept (main: 10.5 s, about 1.8 GB kept).
- **The 2.5 M cut** crashed the renderer on main and now shows the text.
- **Which numbers are indicative:** the seconds, from one exclusive pass of three rounds on this PC, desktop
  Chromium only; no phone and no WebKit. The heap and the retained sizes are measured.

### From the store (2026-11-15, tag `history/store-reader`, step 2b-C)

The page now reads a run with a store from `lines.arrow` and `profiles.arrow` (apache-arrow 21.2.0) into the same
columns, without a copy. T5 and T6 were measured again, as the user asked: "before" is `main` 47c5fa7 (the page reads
`data.js`), "after" is 1275215 (it reads the store).
- **Runs:** C1's three runs above. Each got the store the search would write: `linestore.write` of the run's own
  `data.js` rows. Those rows are already round(value, decimals), and the store keeps them so. BAH-C4's store exported
  its `lines.csv` byte for byte (the cuts have no `lines.csv`). Each store has as many rows as its `data.js`.
- **Method:** C1's `t56.py` with three additions. It records the run's files the page asked for: `data.js` before,
  `lines.arrow` and `profiles.arrow` after, in every round. It forces a full collection after the changes
  (`HeapProfiler.collectGarbage`, then `Runtime.getHeapUsage`). It can open a run on the iPhone 13 profile (WebKit).
- **Heap readings:** `usedJSHeapSize` counts the ArrayBuffers' backing stores. After the full collection it equals
  the V8 heap plus the backing stores, in every round (the full collection's reading is alike in every round; the
  page's own `gc()` reading is not: BAH's first round from the store gave 228 MB, the next two 447 MB). So before and after are counted alike, although the store's
  columns are views of the downloaded bytes.
- **Pass:** one exclusive pass on this PC, three rounds each, headless Chromium 156; the 2.5 M cut's rounds 2 and 3
  from the store in a second short exclusive pass (from `data.js` it shows the text, so once).
  `perf_run_load.py` was not run: its scratch folder then held a run's `data.js`, `run.json` and `ATTRIBUTION.txt`
  and no `runs.js`, so the page found no store there and read `data.js` without a sign of it. Since the fix round it
  copies the store, writes `runs.js` and names the file read ("read").

| run | code | round | first picture s | heap MB | heap after gc MB | filter change s | grouping change s |
|---|---|---|---|---|---|---|---|
| BAH-C4 | data.js | 1 / 2 / 3 | 6.49 / 6.07 / 5.91 | 1732 / 1733 / 1733 | 584 / 584 / 584 | 1.20 / 1.22 / 1.13 | 1.60 / 1.52 / 1.52 |
| BAH-C4 | store | 1 / 2 / 3 | 3.37 / 3.06 / 3.11 | 447 / 473 / 474 | 228 / 447 / 447 | 1.19 / 1.17 / 1.16 | 1.54 / 1.54 / 1.54 |
| 2.29 M cut | data.js | 1 / 2 / 3 | 7.17 / 7.08 / 7.11 | 2007 / 2010 / 2009 | 661 / 661 / 661 | 1.77 / 1.73 / 1.65 | 1.91 / 1.83 / 1.80 |
| 2.29 M cut | store | 1 / 2 / 3 | 3.76 / 3.83 / 3.69 | 538 / 538 / 538 | 521 / 521 / 521 | 1.81 / 1.78 / 1.76 | 1.74 / 1.78 / 1.78 |
| 2.5 M cut | data.js | 1 | "This result is too large for this browser." | | | | |
| 2.5 M cut | store | 1 / 2 / 3 | 4.43 / 4.55 / 4.25 | 313 / 291 / 601 | 290 / 290 / 565 | 1.84 / 1.91 / 1.69 | 2.08 / 2.25 / 2.10 |

**The load's phases** (medians, s; *parse*: reading the files' tables, *lines*: the columns and percentile ranks):

| run | code | download | parse | lines | group | ranges | rows |
|---|---|---|---|---|---|---|---|
| BAH-C4 | data.js | 1.45 | 1.74 | 0.46 | 1.78 | 0.32 | 0.09 |
| BAH-C4 | store | 0.64 | 0.00 | 0.06 | 1.78 | 0.30 | 0.09 |
| 2.29 M cut | data.js | 1.60 | 2.13 | 0.55 | 2.17 | 0.36 | 0.09 |
| 2.29 M cut | store | 0.72 | 0.00 | 0.11 | 2.25 | 0.36 | 0.10 |

**After the full collection** (MB, every round alike): BAH-C4 235 before and 236 after, of them 225 and 226 backing
stores. The 2.29 M cut: 267 both, 259 backing stores. The 2.5 M cut, store: 290, of them 282 backing stores. The
store keeps its files (BAH: 207.8 MB) where `data.js`'s columns took about as much.

**Bytes** (MB; gzip level 5 is nginx's `gzip_comp_level`):

| run | `data.js` | gzipped | store (`lines.arrow` + `profiles.arrow`) | gzipped |
|---|---|---|---|---|
| BAH-C4 | 448.8 | 143.9 | 207.8 | 89.5 |
| 2.29 M cut | 530.4 | 183.3 | 237.5 | 108.2 |
| 2.5 M cut | 579.3 | 200.5 | 259.2 | 118.4 |

nginx gzips by `gzip_types` (`deploy/nginx/findaline.conf`). The measurement found `application/vnd.apache.arrow.file`
missing there, so the store went out as it is (207.8 MB at BAH against 143.9 MB of gzipped `data.js`). The fix round
of this step added the type (`docs/deployment.md`; `tests/nginx_check.sh` checks it): the public site now sends BAH's
store gzipped, 89.5 MB, until wave 6 sends brotli.

**What it means:**
- **T5, heap under 500 MB at BAH: met by the user's reading.** The peak two frames after the first picture is
  447-474 MB, against 1.7 GB from `data.js`. The 2.29 M cut is at 538 MB.
- **T5, first picture within 3 s: not met by a little.** It is 3.06-3.37 s at BAH, against 5.9-6.5 s. The download
  over loopback takes 0.6 s and reading the files almost nothing. The rest is the grouping, 1.8 s.
- **T6: not changed.** A filter change takes 1.2 s and a grouping change 1.5 s at BAH, as before: both are the greedy
  grouping, which view B1's stored spots take out of a filter change.
- **The 2.5 M cut now opens** in desktop Chromium (4.3-4.6 s, 291-601 MB: the garbage of the load is collected
  before that frame or not) and on the iPhone 13 profile (WebKit, desktop
  machine): the result showed after 10.6 s of wall time. C1 saw it neither open nor refuse there from `data.js`.
- **Indicative:** the seconds (one exclusive pass, loopback, this PC) and WebKit on Windows (not a phone). The heap
  readings are measured.

## The resampling of a neighbour's data (2026-11-05, tag `history/partner-resampling`)

Everything known about resampling heights onto a search's grid (the rule, the methods, the later
measurements on simulated surveys of 0.5 to 3 m, the decisions) is in [resampling.md](resampling.md);
this section is the study on real data at borders.

Step 0 of the cube v2 contract (docs/country-precompute/contract.md, section 6). At a border a grid
holds the neighbour's data reprojected onto it (`sources.filling.fill_from_neighbours`), and a line
across the border is tested on them. `sources.mosaic._place` reprojects by the **average** where the
data are finer than 0.75 of the grid's resolution and **bilinearly** otherwise. The question: which
method gives what the neighbour's own grid gives.

### How it was measured

`tools/border_study.py run <place> --primary <source> --resampling <method>` counts the layer's S band
(1 m) and M band (2 m) over a box across a border on one source's grid, the other side's data from the
neighbour fill reprojected by the method (`filling.NEIGHBOUR_RESAMPLING`, `mosaic.RESAMPLINGS`; "own"
is the run without a method, the code of `main` 5c8261e, before the decisions at the end of this
section). The reference of a run is the run on the other
source's grid. The measure is the class **side**: the lines with both anchors on the neighbour's
side, which the run finds on the reprojected data and the reference on the data themselves. A spot
(a pair of 50 m anchor clusters) is found when the other run has one within 1 cluster at both ends
after reprojection, both ends in the box less 100 m (`band_study.matched`); many spots may match
one, so the number of spots is given beside the shares. The places: the Tatras (Poland and
Slovakia, both 1 m, the grids turned by 4.4 degrees), the Wetterstein (Bavaria and Austria, both
1 m, hardly turned, shifted), the Elbe Sandstone (Saxony's 1 m data on Czechia's 2 m grid) and, for
a neighbour coarser than the grid, the Zillertal ridge (South Tyrol's 2.5 m data on Austria's grid).

What limits the reading:
- **A part of the neighbour's side lies on the run's own data**, which reach beyond the border: 14.4 %
  of the Polish side on Slovakia's grid, 3.9 % of the Slovak side on Poland's, 6.0 % of the Austrian
  side on Bavaria's, 1.9 % of the Bavarian side on Austria's, 3.1 % of the Saxon side on Czechia's
  (the tiles' `fill`). Those pixels are the same for every method and lie along the border, on a
  ridge the richest strip: the methods' differences are understated there, never reversed, and where
  the two sources differ the run may find more than the reference (Bavaria's data find 1.4 times the
  lines of Austria's across the Wetterstein's border in the S band).
- **The runs shared the PC** (the shared test lock: 8 threads, below the normal priority, other
  sessions' tests beside them), so the seconds are not comparable between the columns: two runs of
  about the same CPU seconds (6 766 and 6 311) took 1 096 s and 2 323 s. The CPU seconds measure the work (they too rise by some percent
  when the cores are shared). The first run of a place holds its downloads (the Elbe's "own").
- Memory as in "Round 4": "private" is what the process reserved (Windows' commit), "working set"
  what it holds in RAM with the pages of the memory-mapped grids; the peak over a band's tiles,
  counted one after another in one process.
- The Elbe the other way gave nothing: Czechia's rough boxes (`CZ_OFFLINE`) end south of Hřensko, so
  the neighbour fill never asked Czechia and the Saxon grid's Czech side is the 30 m fallback (93.7 %
  of its pixels). Its "across" rows have no reference for the same reason. (Since 2026-11-06 Czechia
  has border boxes, `Source.border_boxes`, and the Saxon grid gets its data there; these runs are of
  before.)

### Step by step: the same resolution (the S band, 1 m data on a 1 m grid)

The mosaic's own choice is bilinear here.

| Tatras, S band: Poland's 1 m data on Slovakia's 1 m grid | Reference (its own grid) | own (bilinear) | average | cubic | nearest |
| --- | ---: | ---: | ---: | ---: | ---: |
| Lines, both anchors on the neighbour's side | 128 660 | 90 798 (70.6 %) | 93 702 (72.8 %) | 111 030 (86.3 %) | 138 922 (108.0 %) |
| Their spots | 2 482 | 1 716 (69.1 %) | 1 775 (71.5 %) | 2 068 (83.3 %) | 2 690 (108.4 %) |
| Reference's spots the run has |  | 92.5 % | 93.7 % | 96.1 % | 98.8 % |
| Run's spots the reference has |  | 97.9 % | 98.0 % | 98.0 % | 97.3 % |
| Lines across the border | 599 | 637 | 637 | 637 | 637 |
| Their spots | 25 | 38 | 38 | 38 | 38 |
| Across: reference's the run has / run's the reference has |  | 92.0 % / 76.3 % | 92.0 % / 76.3 % | 92.0 % / 76.3 % | 92.0 % / 76.3 % |
| Seconds of the tiles (shared lock) / of them step 1 | 242 / 128 | 147 / 66 | 124 / 57 | 309 / 131 | 127 / 58 |
| CPU seconds / of them step 1 | 326 / 137 | 272 / 76 | 253 / 70 | 333 / 88 | 254 / 69 |
| Peak private / working set, GiB | 1.81 / 1.67 | 1.78 / 1.62 | 1.77 / 1.62 | 1.77 / 1.62 | 1.78 / 1.62 |

| Tatras, S band: Slovakia's 1 m data on Poland's 1 m grid | Reference (its own grid) | own (bilinear) | cubic | nearest |
| --- | ---: | ---: | ---: | ---: |
| Lines, both anchors on the neighbour's side | 530 215 | 306 397 (57.8 %) | 393 951 (74.3 %) | 530 468 (100.0 %) |
| Their spots | 8 759 | 4 966 (56.7 %) | 6 549 (74.8 %) | 9 803 (111.9 %) |
| Reference's spots the run has |  | 88.8 % | 94.1 % | 98.3 % |
| Run's spots the reference has |  | 99.6 % | 99.3 % | 97.9 % |
| Lines across the border | 637 | 599 | 599 | 599 |
| Their spots | 38 | 25 | 25 | 25 |
| Across: reference's the run has / run's the reference has |  | 76.3 % / 92.0 % | 76.3 % / 92.0 % | 76.3 % / 92.0 % |
| Seconds of the tiles (shared lock) / of them step 1 | 147 / 66 | 242 / 128 | 155 / 91 | 144 / 85 |
| CPU seconds / of them step 1 | 272 / 76 | 326 / 137 | 285 / 114 | 260 / 93 |
| Peak private / working set, GiB | 1.78 / 1.62 | 1.81 / 1.67 | 1.82 / 1.67 | 1.84 / 1.68 |

| Wetterstein, S band: Bavaria's 1 m data on Austria's 1 m grid | Reference (its own grid) | own (bilinear) | cubic | nearest |
| --- | ---: | ---: | ---: | ---: |
| Lines, both anchors on the neighbour's side | 1 603 003 | 1 194 327 (74.5 %) | 1 399 201 (87.3 %) | 1 543 037 (96.3 %) |
| Their spots | 12 962 | 8 700 (67.1 %) | 10 682 (82.4 %) | 12 772 (98.5 %) |
| Reference's spots the run has |  | 96.1 % | 98.2 % | 99.4 % |
| Run's spots the reference has |  | 100.0 % | 99.9 % | 99.8 % |
| Lines across the border | 9 682 | 6 993 | 7 351 | 7 776 |
| Their spots | 182 | 82 | 84 | 86 |
| Across: reference's the run has / run's the reference has |  | 69.2 % / 100.0 % | 69.2 % / 100.0 % | 69.2 % / 100.0 % |
| Seconds of the tiles (shared lock) / of them step 1 | 118 / 55 | 217 / 122 | 100 / 45 | 111 / 52 |
| CPU seconds / of them step 1 | 268 / 70 | 332 / 116 | 231 / 59 | 249 / 65 |
| Peak private / working set, GiB | 1.83 / 1.68 | 1.87 / 1.69 | 1.60 / 1.42 | 1.60 / 1.42 |

| Wetterstein, S band: Austria's 1 m data on Bavaria's 1 m grid | Reference (its own grid) | own (bilinear) | average | cubic | nearest |
| --- | ---: | ---: | ---: | ---: | ---: |
| Lines, both anchors on the neighbour's side | 158 838 | 177 160 (111.5 %) | 177 184 (111.6 %) | 189 237 (119.1 %) | 195 468 (123.1 %) |
| Their spots | 2 003 | 2 655 (132.6 %) | 2 656 (132.6 %) | 2 827 (141.1 %) | 3 016 (150.6 %) |
| Reference's spots the run has |  | 97.2 % | 97.2 % | 98.9 % | 99.5 % |
| Run's spots the reference has |  | 90.5 % | 90.5 % | 90.9 % | 90.6 % |
| Lines across the border | 6 993 | 9 682 | 9 682 | 9 683 | 9 682 |
| Their spots | 82 | 182 | 182 | 183 | 182 |
| Across: reference's the run has / run's the reference has |  | 100.0 % / 69.2 % | 100.0 % / 69.2 % | 100.0 % / 69.4 % | 100.0 % / 69.2 % |
| Seconds of the tiles (shared lock) / of them step 1 | 217 / 122 | 118 / 55 | 312 / 108 | 138 / 59 | 133 / 59 |
| CPU seconds / of them step 1 | 332 / 116 | 268 / 70 | 329 / 82 | 279 / 76 | 280 / 70 |
| Peak private / working set, GiB | 1.87 / 1.69 | 1.83 / 1.68 | 1.83 / 1.68 | 1.83 / 1.68 | 1.83 / 1.68 |

Where the run's own data do not hide it, bilinear loses 25-42 % of the neighbour's lines and 31-43 %
of its spots, and 4-11 % of the reference's spots have no match; cubic recovers about half;
**nearest finds 96-108 % of the lines and 98.3-99.5 % of the reference's spots**, with at most 1.7
points fewer of its own spots present in the reference than bilinear's. It is the half-pixel pitfall of `.claude/rules/sources.md` again: at the same resolution a bilinear
reprojection is a smoothing of every cliff edge. The lines across the border are the same for every
method, but for one line, in three of the four directions (the run's own data reach farther beyond the border than the
band's longest line, 300 m); on Austria's grid, whose data stop sooner, they rise from 6 993 to
7 776 with nearest, towards the 9 682 of Bavaria's grid.

### Step by step: finer data (the M band, 1 m data on a 2 m grid)

The mosaic's own choice is the average here.

| Tatras, M band: Poland's 1 m data on Slovakia's 2 m grid | Reference (its own grid) | own (average) | bilinear | cubic | nearest |
| --- | ---: | ---: | ---: | ---: | ---: |
| Lines, both anchors on the neighbour's side | 74 004 281 | 73 543 167 (99.4 %) | 74 185 082 (100.2 %) | 74 371 453 (100.5 %) | 71 023 975 (96.0 %) |
| Their spots | 63 480 | 62 520 (98.5 %) | 60 509 (95.3 %) | 64 686 (101.9 %) | 70 097 (110.4 %) |
| Reference's spots the run has |  | 99.7 % | 99.6 % | 99.8 % | 99.9 % |
| Run's spots the reference has |  | 99.9 % | 99.9 % | 99.8 % | 99.5 % |
| Lines across the border | 251 392 | 251 900 | 251 829 | 251 985 | 252 048 |
| Their spots | 1 309 | 1 561 | 1 554 | 1 572 | 1 586 |
| Across: reference's the run has / run's the reference has |  | 97.9 % / 89.3 % | 97.9 % / 89.4 % | 97.9 % / 89.2 % | 97.9 % / 88.9 % |
| Seconds of the tiles (shared lock) / of them step 1 | 1383 / 60 | 1096 / 25 | 2323 / 39 | 2178 / 40 | 1534 / 22 |
| CPU seconds / of them step 1 | 6280 / 60 | 6766 / 34 | 6311 / 37 | 6527 / 38 | 6774 / 30 |
| Peak private / working set, GiB | 1.46 / 1.21 | 1.62 / 1.40 | 1.61 / 1.39 | 1.62 / 1.40 | 1.58 / 1.36 |

| Wetterstein, M band: Austria's 1 m data on Bavaria's 2 m grid | Reference (its own grid) | own (average) | bilinear | cubic | nearest |
| --- | ---: | ---: | ---: | ---: | ---: |
| Lines, both anchors on the neighbour's side | 43 764 512 | 43 551 595 (99.5 %) | 44 074 390 (100.7 %) | 43 349 198 (99.1 %) | 42 401 207 (96.9 %) |
| Their spots | 24 809 | 24 986 (100.7 %) | 24 089 (97.1 %) | 25 817 (104.1 %) | 27 221 (109.7 %) |
| Reference's spots the run has |  | 99.6 % | 99.3 % | 99.7 % | 99.8 % |
| Run's spots the reference has |  | 99.8 % | 99.9 % | 99.6 % | 99.0 % |
| Lines across the border | 890 616 | 883 518 | 885 228 | 886 231 | 889 104 |
| Their spots | 2 114 | 2 240 | 2 233 | 2 248 | 2 272 |
| Across: reference's the run has / run's the reference has |  | 99.1 % / 97.0 % | 99.1 % / 97.0 % | 99.1 % / 97.0 % | 99.2 % / 97.1 % |
| Seconds of the tiles (shared lock) / of them step 1 | 945 / 48 | 871 / 29 | 1984 / 80 | 1836 / 57 | 1489 / 46 |
| CPU seconds / of them step 1 | 5448 / 62 | 5188 / 50 | 4802 / 56 | 5038 / 60 | 5247 / 50 |
| Peak private / working set, GiB | 1.73 / 1.48 | 1.62 / 1.41 | 1.61 / 1.39 | 1.63 / 1.40 | 1.64 / 1.41 |

| Elbe, M band: Saxony's 1 m data on Czechia's 2 m grid | Reference (its own grid) | own (average) | bilinear | cubic | nearest |
| --- | ---: | ---: | ---: | ---: | ---: |
| Lines, both anchors on the neighbour's side | 13 525 515 | 14 039 352 (103.8 %) | 14 537 229 (107.5 %) | 14 102 367 (104.3 %) | 12 608 663 (93.2 %) |
| Their spots | 29 315 | 27 495 (93.8 %) | 26 499 (90.4 %) | 28 716 (98.0 %) | 32 155 (109.7 %) |
| Reference's spots the run has |  | 99.2 % | 98.6 % | 99.3 % | 99.7 % |
| Run's spots the reference has |  | 99.7 % | 99.8 % | 99.5 % | 98.4 % |
| Lines across the border | 1 817 323 | 2 520 291 | 2 554 296 | 2 518 302 | 2 330 837 |
| Their spots | 5 293 | 5 567 | 5 481 | 5 653 | 5 842 |
| Across: reference's the run has / run's the reference has |  | 97.7 % / 87.0 % | 97.7 % / 86.8 % | 97.8 % / 86.8 % | 98.0 % / 86.6 % |
| Seconds of the tiles (shared lock) / of them step 1 | 81 / 17 | 290 / 133 | 196 / 57 | 191 / 46 | 145 / 46 |
| CPU seconds / of them step 1 | 321 / 19 | 616 / 95 | 588 / 55 | 583 / 55 | 556 / 49 |
| Peak private / working set, GiB | 1.02 / 0.75 | 1.33 / 1.15 | 1.33 / 1.13 | 1.16 / 0.96 | 1.15 / 0.94 |

Every method keeps 98.6-99.9 % of the reference's spots and 98.4-99.9 % the other way; the own
choice (the average) is within 0.5 points of the best in both columns at the three places. Nearest
gives 10 % more spots than the reference with the lowest share present in it (a point sample of
finer data aliases), bilinear the fewest spots. The lines across the border differ by under 1 %
between the methods in the Tatras and the Wetterstein (9 % on the Elbe, where they have no
reference), and their spots' shares by at most 0.5 points: the difference between the two grids
measured before (2-11 % of the spots across) does not come from the method. No method costs more:
the CPU seconds stay within about 10 % (they follow the number of lines), step 1 within the noise of the
shared PC, the memory within 0.2 GiB.

### Step by step: a neighbour coarser than the grid (the Zillertal ridge)

South Tyrol's 2.5 m data on Austria's grid (the user's order of 2026-11-05: "we have such cases in the
data"), the box 46.95-47.04 N, 11.70-11.92 E across the main ridge. The reference is South Tyrol's
own grid, which holds its 2.5 m data reprojected bilinearly onto the band's resolution: what a layer
of South Tyrol would count. 1.3 % of the South Tyrol side lies on Austria's own data. The mosaic's
own choice is bilinear in both bands (the data are not finer than 0.75 of the grid).

| Zillertal, M band: South Tyrol's 2.5 m data on Austria's 2 m grid | Reference (its own grid) | own (bilinear) | average | cubic | nearest |
| --- | ---: | ---: | ---: | ---: | ---: |
| Lines, both anchors on the neighbour's side | 37 708 860 | 37 369 244 (99.1 %) | 38 625 467 (102.4 %) | 39 045 005 (103.5 %) | 63 191 086 (167.6 %) |
| Their spots | 20 097 | 20 999 (104.5 %) | 25 472 (126.7 %) | 22 905 (114.0 %) | 49 898 (248.3 %) |
| Reference's spots the run has |  | 99.7 % | 99.7 % | 99.9 % | 99.9 % |
| Run's spots the reference has |  | 98.6 % | 96.4 % | 97.8 % | 86.6 % |
| Lines across the border | 33 437 | 97 790 | 98 699 | 99 616 | 117 877 |
| Their spots | 105 | 652 | 687 | 666 | 823 |
| Across: reference's the run has / run's the reference has |  | 100.0 % / 36.7 % | 100.0 % / 35.2 % | 100.0 % / 36.0 % | 100.0 % / 35.8 % |
| Seconds of the tiles (shared lock) / of them step 1 | 234 / 27 | 266 / 35 | 237 / 24 | 266 / 48 | 294 / 25 |
| CPU seconds / of them step 1 | 1378 / 35 | 1530 / 40 | 1421 / 30 | 1455 / 33 | 1808 / 35 |
| Peak private / working set, GiB | 1.77 / 1.57 | 1.66 / 1.51 | 1.65 / 1.50 | 1.65 / 1.50 | 1.69 / 1.53 |

| Zillertal, S band: South Tyrol's 2.5 m data on Austria's 1 m grid | Reference (its own grid) | own (bilinear) | average | cubic | nearest |
| --- | ---: | ---: | ---: | ---: | ---: |
| Lines, both anchors on the neighbour's side | 28 | 33 | 15 044 | 64 | 73 867 |
| Their spots | 2 | 4 | 314 | 4 | 846 |
| Lines across the border | 0 | 1 | 3 | 1 | 7 |
| Seconds of the tiles (shared lock) / of them step 1 | 172 / 116 | 116 / 70 | 99 / 54 | 99 / 56 | 105 / 57 |
| CPU seconds / of them step 1 | 188 / 92 | 170 / 75 | 160 / 62 | 156 / 65 | 173 / 60 |
| Peak private / working set, GiB | 1.89 / 1.75 | 1.57 / 1.42 | 1.57 / 1.42 | 1.57 / 1.42 | 1.57 / 1.42 |

For coarser data **nearest is wrong and bilinear right**. A coarse pixel copied onto several fine ones
is a staircase: every step between two coarse pixels becomes a wall one fine pixel wide. On the 1 m
grid, where 2.5 m data hold next to no line of 30-300 m (28 on their own grid), nearest makes 73 867
and the average 15 044 (for coarser data the average too copies the pixels it touches); on the 2 m
grid nearest gives 1.7 times the lines and 2.5 times the spots, 13 % of them without a match.
Bilinear follows the reference in both bands (99.1 % of the lines, 99.7 % of its spots found, 98.6 %
of the run's present in it), cubic a little less closely. The lines across the border are three
times those of South Tyrol's grid under every method (97 790 to 99 616 against 33 437; nearest
117 877): Austria's side of the ridge is 1 m data on Austria's grid, while 16 % of it is South
Tyrol's 2.5 m data on South Tyrol's grid, another case of the two grids' data, not of the method.
So nearest applies only at the grid's own resolution: `mosaic.SAME` is 1.1, between the measured
1.0 (nearest right) and 1.25 (nearest wrong).

### Slovakia's averaged tiles on a grid of another CRS

Slovakia's side on Poland's 2 m grid lost more than any other M case (87.7 % of the spots). The
reason is not the method: `GridResolutions.resolution` gives a grid of exactly 2 m (or 5 m) the tiles
averaged to that resolution whatever the grid's CRS, so Poland's grid got the 2 m tiles reprojected
bilinearly (the same resolution): averaged, then smoothed. With the 1 m tiles forced (a run of
`local/partner-resampling-2026-11-05/scripts/run_native_neighbour.py`, which patches that method)
the mosaic averages them onto the grid as it does every other 1 m source:

| Tatras, M band: Slovakia's data on Poland's 2 m grid | Reference (its own grid) | own (bilinear of the 2 m tiles) | average of the 1 m tiles |
| --- | ---: | ---: | ---: |
| Lines, both anchors on the neighbour's side | 343 179 313 | 308 265 987 (89.8 %) | 302 836 611 (88.2 %) |
| Their spots | 206 074 | 180 663 (87.7 %) | 197 183 (95.7 %) |
| Reference's spots the run has |  | 99.3 % | 99.7 % |
| Run's spots the reference has |  | 100.0 % | 99.9 % |
| Lines across the border | 251 900 | 251 392 | 250 946 |
| Their spots | 1 561 | 1 310 | 1 318 |
| Across: reference's the run has / run's the reference has |  | 89.2 % / 97.9 % | 89.2 % / 98.0 % |
| Seconds of the tiles (shared lock) / of them step 1 | 1096 / 25 | 1383 / 60 | 1559 / 49 |
| CPU seconds / of them step 1 | 6766 / 34 | 6280 / 60 | 5876 / 56 |
| Peak private / working set, GiB | 1.62 / 1.40 | 1.46 / 1.21 | 1.44 / 1.19 |

The spots return to 95.7 % of the reference's and the found share to 99.7 %; the lines stay at 88-90 %
(probably the two grids' pixels: the reference's 2 m pixels are the aligned block means, the run's the
average over a turned pixel; the number of lines of a band with 300 M of them over 200 k spots
follows the anchors per wall, not the spots). Done on the user's word (2026-11-05):
`GridResolutions.resolution` gives the averaged tiles only to a grid of the tiles' CRS (the country
layer's own bands); R13 of the regression set, a 5 m search in Poland with its Slovak side filled, is
back at its anchors of before the averaged tiles (2 804).

### What was decided and built (the user, 2026-11-05; contract, section 6, step 0)

- Finer data (the M and L bands against 1 m sources): the average stays.
- The grid's own resolution (the S band against a 1 m neighbour; `mosaic.FINER` 0.75 to `mosaic.SAME`
  1.1 of it): nearest instead of bilinear, `filling.NEIGHBOUR_SAME_RESOLUTION`, for a neighbour's
  rasters in every search. R34 of the regression set (Mięguszowieckie Szczyty at 1 m, its Slovak side
  from the neighbour) gained 162 anchors and 3 spots; no other test of the set changed.
- A neighbour coarser than the grid: bilinear stays (the Zillertal ridge above).
- Native anchors for the partner's side (the contract's next step) are not needed: with nearest at
  the grid's resolution, the average for finer data and bilinear for coarser data the reference's
  spots are found to 98.3-99.7 %.

## The no-fall zone and the A-frames (2026-11-06/07, branch `end-zone`)

The rule (docs/roadmap.md, "Done: the no-fall zone at the ends and the A-frames"): a pixel passes when its
strict margin `limit − terrain` exceeds `−lift − δ·[in the zone]`, the zone `min(end_zone, L/4)` from each
anchor, `δ` the fall allowance. The limit's arithmetic is untouched; the kernels get the comparison and the ring
screen per-ring offsets (`linesearch.ring_offsets`: a ring k relaxed by δ where `(k−1)·res < end_zone`, every
ring less the lift). At 0/0 the comparison subtracts exact zeros.

### What the options cost (wave 0, `tools/end_zone_study.py`, shared slot: indicative)

Captured calls of `find_valid_lines` (the Żabi Koń clip and the user's quarry lake, 49.80640, 19.57644,
r 300 m, 1 m, formula, lines 30-1000 m, `--nmpt mark`, 8 threads), every (zone, lift) of 0/5/10/20 m × 0/1/2 m
run through the production kernels (wave 1; the study's numbers equal wave 0's prototype):

| Place, anchors | Setting | Open anchors | Candidates | Checked | Lines (spots) | Step 3 wall / CPU s |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| Żabi Koń 45°, 39 050 | today | 1 493 (3.8 %) | 129 046 | 26 672 | 1 664 (66) | 0.02 / 0.12 |
| | lift 2 m | | | | 10 059 (199) | 0.04 |
| | zone 5 m | | | | 146 484 (340) | 0.39 / 3.0 |
| | zone 5 m, lift 2 m | | | | 664 391 (671) | 1.05 / 8.3 |
| | zone 10 m | | | | 434 346 (602) | 1.0 |
| | zone 20 m, lift 2 m | 39 045 (100 %) | 101 084 809 | 27 373 059 | 2 566 835 (1 275) | 2.5 / 19.8 |
| Żabi Koń 35°, 130 618 | today | 1 504 (1.2 %) | 129 871 | 26 795 | 1 680 (66) | 0.03 / 0.25 |
| | zone 20 m, lift 2 m | 130 599 (100 %) | 717 848 402 | 150 787 964 | 11 725 800 (2 267) | 12.5 / 99.5 |
| Quarry 45°, 5 039 | today | 9 (0.2 %) | 5 | 0 | 0 | 0.00 |
| | zone 5 m | | | | 992 (8); 206 of 250 m+ | |
| | zone 5 m, lift 2 m | | | | 11 849 (22); 3 321 of 250 m+ | |
| | zone 20 m, lift 2 m | 5 039 (100 %) | 1 477 114 | 583 547 | 62 991 (55) | 0.10 / 0.83 |

- The ring screen decides nothing once the zone reaches the first rings of a 1 m grid: every anchor becomes
  open (3.8 % → 100 %), the candidates grow ×780 and the checked pairs ×1 000 at Żabi Koń; the kernel's time
  ×15 at zone 5 m and ×125 at 20 m / 2 m, in a search whose step 3 takes a hundredth of its seconds today.
  The lines grow ×88 (zone 5 m) to ×1 540 (20 m / 2 m): the lines, not the kernel, are the cost of a large
  search with the options (the public site's `lines_max` and the memory budget refuse it sooner), and the
  reason the public limits are 5 m and 2 m.
- A-frames alone (2 m, no zone) give ×6 at Żabi Koń and nothing at the quarry: there every line needs the
  zone (the first strict failure lies 1 m from an anchor with a deficit of 4-5.6 m).
- The plan's estimate before the measurement (step 3 ×1.05 best, ×10-30 worst) was far too low for the
  kernel at 20 m and said nothing about the lines; the measured numbers replaced it before wave 1.
- Memory per line (`search.LINE_BYTES` 450 B, measured 389 B): with the options two float64 columns per line
  (`lift_needed`, `lift_no_zone`, +16 B) are held through steps 4-5, and the bucket minima (`zone_margins`,
  2 or 3 float64 columns, +16-24 B) through step 3's join until they are dropped right after
  `find_valid_lines`; within the margin, not measured again.

### At the defaults (exclusive, `tools/perf_profile.py --cores 7`, cached data)

main's code (41377c2) against the branch's (c9b4cae), both exported, each search once per code to warm numba's
cache and then three pairs in turn, main and the branch: the Gozo coast (`--area coast --buffer 100 --within
osm:Gozo --slope-threshold 60 --tile-size 5000`, 6 tiles), R22 (El Capitan, 1 m, 400 m) and R40 (Preikestolen,
1 m, 600 m). The results are byte for byte main's (the regression set: 63 ok, R17 skipped for Overpass).

| Search | Value | main | the branch |
| --- | --- | ---: | ---: |
| Gozo coast (6 tiles, 126 Mpx) | step 3 wall s (free directions / pairs / checking) | 2.0 (0.5 / 1.0 / 0.3) | 2.0-2.1 (0.5 / 1.0 / 0.3-0.4) |
| | step 3 CPU s | 13.5-14.2 | 14.0-14.6 |
| | the whole search, wall s | 42.6-43.8 | 42.7-42.9 |
| | the whole search, CPU s | 67.3-69.2 | 67.5-68.5 |
| | peak RSS, MB | 2 851-2 860 | 2 851-2 866 |
| R22 (18 990 lines) | step 3 wall s / CPU s | 0.2 / 1.8-1.9 | 0.2-0.3 / 1.9-2.1 |
| | the whole search, wall s / CPU s | 3.0-3.1 / 5.7-5.9 | 3.1 / 5.6-5.9 |
| | peak RSS, MB | 262-275 | 266-298 |
| R40 (125 032 lines) | step 3 wall s / CPU s | 0.4 / 3.3-3.4 | 0.4-0.5 / 3.2-3.4 |
| | the whole search, wall s / CPU s | 4.8-4.9 / 7.3-7.7 | 4.9-5.0 / 7.5-7.7 |
| | peak RSS, MB | 297-312 | 309-314 |

Nothing measurable: step 3 of the Gozo coast at 2.0 s on both, its CPU seconds 0.5 s apart (the three pairs of
each overlap), the whole searches within their own runs' spread; the `lines.csv` of the eight runs of each search
have one checksum. The kernels' new arguments (scalars and an offsets array of 64 floats) cost nothing seen.

### The country layer (exclusive, `findaline.py country run`, 12 workers)

sk-sulov (the band study's 12 km square of the Súľov rocks and the Manín gorge, 144 km², the surface model
marking lines over trees) counted on the layer's bands S1m60 (1 m, formula, 60°, cores of 5 km), M2m60 (2 m, sag,
60°), L1-5m45 and L2-5m45 (5 m, sag, 45°), as it is and as `sk-sulov-ends` with `end_zone` 5 and `anchor_lift` 2
in its `options` (`country.form_params` passes them to every band's search), the same code and day, one run after
the other:

| Band (tiles) | Lines: as is → with 5 m / 2 m | Spots | Tile seconds (median a tile) | CPU s (seconds × mean cores) | Private bytes of a tile, max |
| --- | ---: | ---: | ---: | ---: | ---: |
| S1m60 (10) | 44 215 → 7 330 820 (×166) | 759 → 6 845 (×9.0) | 83 → 113 (8.0 → 11.4) | 101 → 180 | 0.59 → 0.62 GiB |
| M2m60 (4) | 3 734 998 → 10 366 250 (×2.8) | 9 307 → 14 318 (×1.5) | 43 → 66 (7.8 → 11.5) | 120 → 212 | 0.38 → 0.51 |
| L1-5m45 (4) | 1 177 437 → 1 963 585 (×1.7) | 12 853 → 17 072 (×1.3) | 27 → 28 (3.6 → 3.6) | 39 → 44 | 0.27 → 0.27 |
| L2-5m45 (4) | 2 523 275 → 3 845 915 (×1.5) | 31 883 → 40 356 (×1.3) | 48 → 64 (10.5 → 13.8) | 92 → 120 | 0.34 → 0.37 |
| all | 7 479 925 → 23 506 570 (×3.1) | 54 127 → 77 201 (×1.4) | 201 → 271 (×1.35); the run's wall 29 → 41 s | 352 → 556 (×1.6) | |

- Far below the circle study's factors: the layer's anchors are 60° (S, M) and 45° (L) over whole tiles,
  most of them in forest and fields where an anchor has no partner whatever the zone, and the 5 m zone leaves
  the long bands' rings almost as they are (L: lines ×1.5-1.7, seconds ×1.0-1.3). The S band, nearly empty
  here as it is (44 k lines in 144 km²), is where the zone finds most: ×166 lines, ×9 spots, +36 % seconds.
- Memory per tile unchanged (the count keeps no lines); the cube's spots ×1.4.
- Carried to Slovakia (13.57 CPU-h, about 48 min on 12 workers; 1.18 G lines, 3.68 M spots at the last
  count): about ×1.6 of CPU and of wall (22 CPU-h, 65-75 min), spots ×1.4, lines ×3 if the Súľov square
  stands for the country, which one square of 144 km² cannot show (the plan's estimate was a line factor
  of 1.5-5, which it is here, with the time ×1.35-1.6 instead of ×F). A count of the superset also needs
  the count mode to keep the bucket minima (`zones`, docs/country-precompute/contract.md, section 6:
  not measured, a few per cent of step 3's work by the circle study's kernels). The decision is the
  user's (extra computing: the rule of 2026-11-05).

## The test suite (2026-11-13/14, tag `history/test-speed`)

The full `pytest` (about 1780 tests) ran in one process: 2194 s on 2026-11-12, 2872 s and 4031 s on 2026-11-13
(the second beside other sessions' runs), 0.85 cores busy on average, 3.7 GB at its peak. Under the test lock a
full run is now parallel (pytest-xdist, `--dist loadfile`: a file whole on one worker; `tools/test_lock.py`
`MODE_WORKERS`, docs/workflow.md). Every number in the table is of a run beside other sessions' commands, from
`tools/test_times.py` and the lock's history; the user chose the lock's numbers from them (shared mode 4 × 3 at
first, 6 × 3 since 2026-11-14: 3 of the 6 shared slots, so two suites side by side fill them). The exclusive pair is
the last bullet.

| Workers × threads | Runs | Wall s | CPU s | Peak GB |
| --- | ---: | ---: | ---: | ---: |
| 1 (serial) | 2 | 2872, 4031 | 2463, 3400 | 3.7 |
| 4 × 8 | 1 | 606 | 2582 | 7.6 |
| 4 × 3 | 2 | 486, 641 | 1711, 2101 | 7.4-8.3 |
| 4 × 3, two suites side by side (shared) | 2 | 655, 658 | 2016, 2022 | 8.4-8.6 each |
| 6 × 8 | 2 | 389, 415 | 2429, 2491 | 7.8-8.8 |
| 6 × 3 | 1 | 422 | 2068 | 9.1 |
| 8 × 8 | 2 | 342, 355 | 2657, 2713 | 8.9-9.5 |
| 8 × 3 | 3 | 304, 337, 368 | 1954-2368 | 9.4-9.8 |
| 12 × 8 | 1 | 316 | 2961 | 13.4 |

- From 8 workers on, `tests/test_web.py` alone sets the wall (254-309 s): 12 workers gain nothing.
- 8 threads a worker cost about 28 % more CPU than 3 for a slower wall (64 compute threads on 24 cores); 2 and 3
  were within the spread. The lock gives 3 (CI 2: its hosted runners have 4 cores).
- What the serial time went into, besides the tests' own work: a GDAL request made holding the GIL against the
  tests' in-process server (one test 496 s in 2 of 20 runs, once 2 h: fixed in 73708f8, 9439929); the same
  Żabi Koń search run 19 times for 4 distinct argument lists (fixture setups 204 → 70 s: `tests/clip_runs.py`);
  the test HTTP server's 0.5 s shutdown poll in 185 tests (teardowns 85 → 2 s); `net._sleep`'s backoff in the
  country tests' offline relief fetches (113 s → 0; the refused connects to the tests' dead proxy, about 99 s,
  remain: docs/roadmap.md, "Retries with backoff when nothing answers at all").
- Exclusive (nothing else running, 2026-11-14, the task's merged code, 1818 tests): serial (`-n 0`, 8 threads)
  **1778 s**, CPU 2026 s, 1.14 cores busy, 3.55 GB; 8 × 3 **276 s**, CPU 1962 s, 7.11 cores busy, 9.86 GB; the
  same ids and outcomes in both (1814 passed, 4 skipped). The slowest worker held `tests/test_web.py`, 270 s of it.

## Where the land's terrain came from (2026-11-14, tag `history/fallback-share`)

Task 1 of docs/tasks-usa.md adds one stage to step 1 of a run's search: `sources.filling.terrain_origins`
("terrain origins": the area's land counted by origin in strips, the fallbacks' regions outlined with rasterio's
`shapes`). Measured with `tools/perf_profile.py --cores 7` under the exclusive lock on cached data, the base
(8f4fee7, a detached worktree, the same Python 3.15.2) and the branch interleaved base, new, base, new; the first
pair also compiled numba, so the second pair counts:

| Search | Grid | Whole run, base → branch | The new stage | Peak RSS, base → branch |
| --- | --- | --- | --- | --- |
| The Gozo coast (`--area coast --buffer 100 --within osm:Gozo --slope-threshold 60 --tile-size 5000`; 99.8 % Malta 2018, 0.2 % FABDEM) | 126 Mpx at 1 m, in strips | 40.5 → 41.3 s | 1.0 s, peak 1.1 GB | 2 870 → 2 848 MB (step 1's gap filling) |
| The Oregon cove as `usa` (`--radius 2500 --resolution 1`; all the land from the 1/3" DEM) | 31 Mpx at 1 m | 6.8 → 6.9 s | 0.4 s | 976 → 903 MB |

The stage holds a strip's masks at a time, so it never sets the peak; `search.PIXEL_BYTES` stays. The Gozo
coast's lines.csv was byte for byte the same in all four runs; the cove finds no line at 1 m in any (as `usgs10m`
on its own 10 m grid: 529 lines in 119 spots at its default radius).

## The access grid's memory (2026-11-15, tag `history/access-search`)

The access mark (`--access`, `access.py`, docs/line-volume/spec-search.md 3) is one grid per search, a tiled search's
too: its answers depend on the whole grid (the whole-metre sample, the size of open regions and flat lakes). At once
(`access.access_grid`) its arrays are about 43 B per pixel of the whole grid on whole metres (Gozo), 28-36 on float
heights: the Gozo coast's 126 Mpx peaked at 5.3 GB, about a VPS compute slot. So since the user's choice ("Compute in
blocks", 2026-11-15) a grid that does not fit is made in blocks (`access.block_grid`): the grid-wide judgements once,
strip by strip, their masks and int32 labels memory-mapped in the work folder (until 2026-11-26: since then no label
array of the grid and the masks as bits in files, "Less memory for the grid in blocks" below); every block from its
window (the block and `access.margin_px`: `MARGIN_M` + 6 pixels) by the same code. The answers are the whole grid's
(0 pixels differed on the Gozo coast, the Tatras circle, R83 and a made-up grid with a path whose open ground only the
whole grid sees: `tests/test_access_search.py`).

Measured under the exclusive lock, cached data, the branch's code (92a2f7d), `facts\measure2.py` of the step's
session (step 1's grids, then the grid at once and in blocks from a budget, the working set sampled every 20 ms above
the stage's start; private bytes beside), and `tools/perf_profile.py --cores 7 --memory 4947666090` (a VPS slot's
budget) for the whole Gozo coast search; one run each.

| Grid | At once: s, peak B/px of the grid | Budget, blocks | Grid-wide pass: s, peak B per pixel of the grid (private) | Blocks: s, peak MB, B per pixel of the largest window (private) | Answers |
| --- | --- | --- | --- | --- | --- |
| Gozo coast, 126.05 Mpx at 1 m, whole metres | 30.9-36.3 s, 43.0-43.2 | 4.95 GB: 6 blocks of 6 578 m, windows of 58.6 Mpx | 12.7 s, 6.1 (2.8) | 41.1 s, 2 564 MB, 45.9 (40.1) | 0 pixels differ |
| Tatras circle, 43.57 Mpx at 1 m, float | 12.5-13.3 s, 28.4-29.0 | 1.5 GB: 9 blocks of 2 929 m, windows of 16.1 Mpx | 7.4 s, 6.6 (3.9) | 18.2 s, 576 MB, 37.6 (30.2) | 0 |

After the second code review (N1: the flat lakes' heights were all held until the end, about 12 B per pixel of the
grid on flat float ground) the flat regions' heights are gathered GATHER_PX (4 Mpx) at a time, a larger region alone,
each judged in place (`np.percentile(..., overwrite_input=True)`, twice with scalar q: one call with [5, 95] computes in
float64 and moves the spread's last bit) and released; measured again (exclusive, `facts\measure3.py`, the same way),
with a float case whose flat regions are large: the Gozo coast at 2 m (R16's and R83's source and resolution, the whole
island: Malta 2018 resampled to 2 m reads as float heights, the sea's 0 m fill joined by beaches to flat land):

| Grid | At once: s, peak B/px | Budget, blocks | Grid-wide pass: s, B per pixel of the grid (private); flat heights gathered | Blocks: s, B per pixel of the window (private) | Answers |
| --- | --- | --- | --- | --- | --- |
| Gozo coast at 2 m, 31.5 Mpx, float | 4.2 s, 28.8 | 1.0 GB: 6 blocks of 6 642 m | 3.6 s, 9.5 (6.9); 17.4 Mpx in 2 batches, the largest region 14.6 Mpx (46 % of the grid) | 4.5 s, 34.1 (29.2) | 0 pixels differ |
| Gozo coast at 1 m, 126.05 Mpx, whole metres | 30.3 s, 42.9 | 4.95 GB: 4 blocks of 7 798 m | 9.7 s, 6.1 (3.2); none (whole metres) | 32.5 s, 42.2 (39.0) | 0 |
| Tatras circle, 43.57 Mpx, float | 12.8 s, 28.4 | 1.5 GB: 4 blocks of 3 720 m | 2.5 s, 6.7 (3.9); 1.7 Mpx in 1 batch | 14.0 s, 27.3 (24.7) | 0 |

- `ACCESS_AREA_BYTES` 8 -> **12**: the largest grid-wide pass measured, 9.5 B per pixel (the Gozo coast at 2 m), with a
  margin for a flat region over most of a grid (its heights gathered alone: 4 B per pixel of it, beside the masks and
  labels). The strips' own temporaries (4 Mpx of rows at a time, with the gather's sorted keys and heights) peak
  near 170 MB, a constant inside these figures (the third review's flat lowland at the default strips).
- A known cost in time, not measured: `_spread_flat` reads the whole grid once per batch of flat regions, so flat
  float ground split into many unsure regions under `GATHER_PX` costs about (their pixels / `GATHER_PX`) passes over
  the labels and heights (about 100 on 600 Mpx of fragmented lowland), where the unbounded code made one (until
  2026-11-26: since then a batch reads only its regions' strips and boxes, below). `ACCESS_WINDOW_BYTES` stays 50
  (42.9 at once, 42.2 a window).

- The constants (`search.py`; until 2026-11-26, since then 4, a fixed 0.14 GB and 2: below): `ACCESS_WINDOW_BYTES`
  50 per pixel of the grid at once or of a block's window (43.2 and 45.9 measured; the window's figure holds the
  grid-wide masks' resident pages too), `ACCESS_AREA_BYTES` 12 per pixel of the whole grid for the grid-wide pass (8
  before the third measurement), `ACCESS_BLOCK_MIN_M` 500, `ACCESS_DISK_BYTES` 9 (the work folder's files at most:
  access.npy, three masks, a region mask and its labels).
- The rule (`_access_block_px`): the grid at once when 50 B a pixel of it fit the budget (`Plan.memory`, a compute
  slot's, else the memory free), else the largest square block whose window takes 50 B a pixel of what 8 B a pixel of
  the grid leave (12 since the third measurement); a search whose smallest blocks do not fit its budget (the
  grid-wide pass and a window of 500 m and its margins: `access_memory`) runs without the mark (`_check_access`, before
  step 1: the coded note `access_skipped`, run.json's and the heads' `"access_skipped": "memory"`; the user's choice of
  2026-11-16: no search is refused for a mark that filters nothing; until then the coded error `access_memory`).
  The same rule on the command line and in the local app, with the memory free when the search is
  planned: whether such a search is marked depends on that memory. A skipped search keeps
  the request's hash (`_search_hash`, with `access`), so its 2 % sample is the marked request's; only a tiled run's
  `progress.json` (`access_skipped`) keeps its tiles from a run of the other choice. A job notes the skip once, from
  its compute phase (the run's choice); the estimate notes its own. The measured Gozo run's
  blocks were sized with 16 B for the grid-wide pass (the figure before this measurement): its windows of 58.6 Mpx and
  the pass count 8 x 126 Mpx + 50 x 58.6 Mpx = 3.9 GB against 2.6 GB measured; with 8 B the same budget gives blocks
  of 7 798 m.
- Seconds: the Gozo coast's whole search (6 tiles of 5 km, a slot's budget) 44.0 s without the option, 91.7 s with
  it: the stage 46.8 s (10.0 s the grid-wide pass, 36.8 s the 6 blocks; the windows hold 2.8 pixels per grid pixel);
  its peak 3 636 MB against 2 869. Without a budget (this PC's free memory) the grid is made at once: 30.9-36.3 s,
  and the search took 74.0 s (2026-11-15, one grid, the run of 24ac397).
- The stage runs after the cheap refusals: one grid after the anchors' limit and the 2 % estimate (`_lines`), a tiled
  search after the tiles' estimate (`_estimate_tiles`), before the tiles.
- Earlier, before the blocks (24ac397, the grid at once on every search): the Gozo coast's stage 30.0 s at 44.0 B/px
  above the process's start (5 319 MB), the Tatras' 14.9 s at 35.5 B/px; the lines.csv of both without the access
  columns equal to the runs without the option byte for byte.

### Less memory for the grid in blocks (2026-11-23 to 26, tag `history/access-memory`)
The roadmap's entry "An access grid that needs less memory" (the user, 2026-11-16). Measured with
`tools/perf_access.py` (a sidecar process samples the search's process every 20 ms: the working set, the private bytes
and the file pages above the access stage's start, per part of the stage; on Linux the cgroup's files, v1 and v2) on
cached grids: the Gozo coast at 1 m (126 Mpx, whole metres), the same at 2 m (31.5 Mpx, float heights, flat ground
joined to the sea), the Tatras circle (43.6 Mpx, float) and the coasts of Malta and Gozo at 1 m (the wide box: 36.1 by
33.7 km, 1 217 Mpx, whole metres), each stage straight after step 1 in the same process, as a search runs it. B/px =
bytes per pixel of the whole grid. On every run 0 pixels differed from the grid at once (the wide box: from the base's
grid in blocks, and with every block computed), and on R83's grid and the six private cases.

What was built, in this order:
- **K, the whole-metre sample:** `_whole_metres_rows` copies each strip's picked heights; they were views that kept
  every strip's heights alive to the end (the Gozo coast's private peak from 3.12 to 0.92 B/px).
- **A, the regions in strips** (`access._Regions`): the open ground's and the flat lakes' regions found strip by strip,
  a strip's int32 labels joined across the seam with the classes carried from the strip above
  (`connected_components` over the pieces), a backward sweep over the pieces' tables (`access_regions.bin`) for the
  verdicts, with no label array of the whole grid (a 4 B/px file before).
- **B, exact percentiles without the gathered heights:** a flat region over `GATHER_PX` is judged by an exact selection
  over its strips, equal to `np.percentile` to the last bit; before, its heights were gathered (4 B per pixel of the
  region).
- **The pass's seconds** (the user's "Seconds first", wave 2a): float32 bounds, no flushes in the pass, the open ground
  written in the forward sweep, a strip's verdicts handed on one strip late (`_Regions._finish`: only the pieces of
  regions that go on below the next strip are recorded), the flat lakes' questions of one strip answered in the sweep,
  and a batch of the others reading only its regions' strips and boxes (their records), not the whole grid.
- **E, blocks only where the search area is:** `block_grid(needed=)` computes a block only when its core holds a pixel
  of the search area (`Data.mask`: every anchor comes from it); the other blocks hold `access.NOT_COMPUTED` (255),
  which `access.at` refuses; with partner anchors beyond the outline (the count mode across a border) every block.
  Finding the area's blocks: 0.26 to 0.28 s on the wide box.
- **C, the masks as bits** (the user's "As bits"): `access_water`, `access_og`, `access_og2` (`access_flat` on float
  heights) are .npy files of uint8 rows, one bit a pixel, each row packed to whole bytes, read and written by plain
  file calls through one handle (`access._Mask`), never mapped: none of their pages stays in the working set.
- **F, the open-ground passes cropped:** a strip's slope (on whole metres the smoothed slope too) is computed only over
  the columns that hold own-data land, grown by `HALO` (16 pixels; the code review's least by exact slopes: 9); the
  flat lakes' pass is not cropped.

#### Step by step
Exclusive lane only. The base is 1c8c839f (before the task), wave 1 3731fbfc (K, A, B), wave 2a 89d188ed, the final
code ad9c4031 (int32 labels). Gate 2's batch (2026-11-25, 18:17 to 20:13) ran the base, wave 2a and the final code
side by side, three runs a tree on the small cases; wave 1's figures are gate 1's (2026-11-24), whose seconds ran
slower: its own base runs stand beside them, and its file pages are gate 1's measure (the working set less the
private bytes; gate 2's measure, the working set less the private working set, reads the same or up to 0.28 higher
on the rows below, read from gate 2's tables). Every cell of a row is the range of the row's runs with the search
area passed (three a tree at gate 2, two on the wide box), nothing else mixed in; the wide box's run with every block
computed and its run in a slot have rows of their own. The pass = the grid-wide pass; the stage = the pass and the
blocks; the mark's files = the work folder's access files at their highest in the pass / in the blocks.

| Case and tree | The pass, s | The stage, s | The pass's working set, B/px | The pass's private, MiB | File pages at the last block, B/px | The mark's files, B/px |
| --- | --- | --- | --- | --- | --- | --- |
| Gozo coast 1 m, base | 9.66-9.82 | 43.72-44.26 | 8.14 | 361-368 | 6.00-6.07 | 8.00 / 4.00 |
| wave 1 (gate 1; its base 11.7, 11.8 / 50.7, 51.8 s) | 12.5, 12.9 | 51.5, 52.0 | 4.73, 4.86 | 110-112 | 5.96-5.98 | 4.00 at most |
| wave 2a | 9.09-9.13 | 43.25-43.60 | 4.72-4.87 | 111-113 | 6.01-6.05 | 3.00 / 4.00 |
| final (2 of 6 blocks left out by E) | 6.53-6.62 | 39.77-39.93 | 2.66-2.73 | 92-94 | 3.04-3.05 | 0.38 / 1.38 |
| Gozo coast 2 m, base | 3.53-3.60 | 7.73-7.78 | 11.51-12.75 | 204-206 | 5.11-5.27 | 7.00 / 3.00 |
| wave 1 (gate 1; its base 4.2, 4.6 / 9.0, 9.4 s) | 5.9, 6.0 | 10.7, 10.7 | 6.64, 6.69 | 82-91 | 4.8-5.0 | 3.00 at most |
| wave 2a | 2.57-2.58 | 6.71-6.77 | 6.66-7.54 | 86-114 | 5.01-5.16 | 2.14 / 3.00 |
| final | 2.49-2.59 | 6.60-6.71 | 4.67-5.12 | 87-100 | 3.01-3.21 | 0.39 / 1.25 |
| Tatras circle, base | 2.42-2.44 | 16.24-16.35 | 8.37-8.42 | 134-157 | 5.19-5.24 | 7.00 / 3.00 |
| wave 1 (gate 1; its base 3.1, 3.0 / 18.9, 18.6 s) | 3.4, 3.5 | 18.9, 19.4 | 5.89 | 80 | 4.6-4.9 | 3.00 at most |
| wave 2a | 2.13-2.27 | 16.02-16.26 | 5.84-5.98 | 80-84 | 5.00-5.25 | 2.04 / 3.00 |
| final | 2.14-2.17 | 15.95-16.19 | 3.54-3.67 | 69-78 | 3.04-3.28 | 0.29 / 1.25 |
| Wide box under 18.04 GB, base (two runs) | 100.1 | 383.1, 383.3 (30 blocks) | 8.02 | 4 018-4 043 | 6.01 | 8.00 / 4.00 |
| wave 1 (gate 1, one run; its base 124.2 / 447.6 s) | 139.0 | 458.6 | 4.09 | 133 | 5.94-5.98 | 4.00 at most |
| wave 2a (wave 2a's batch, one run; its base 126.08 / 457.9 s) | 132.73 | 459.5 | file pages 4.00 | 138 | | |
| final (two runs; 13 of 30 blocks left out by E) | 39.55-39.67 | 248.9-249.6 | 2.07 | 80, 85 | 3.00 | 0.38 / 1.38 |
| final, every block computed | 39.76 | 324.0 | 2.08 | 91 | 3.01 | 0.38 / 1.38 |
| final in a slot (4.95 GB, the blocks sized with 3.5 B/px, every block computed: 182 blocks) | 39.54 | 439.9 | 2.08 | 92 | 3.01 | 0.38 / 1.38 |

- Wave 1 removed the pass's own 8 to 12 B/px; what decided the rule then was the blocks' 6.0 at the last block, hidden
  under it (step 1's water and covered grids, the mark's three masks and its grid, 1 B each, mapped). Its pass was
  slower: each strip labelled twice, about 0.5 s a mask per 126 Mpx. Wave 2a brought the pass to the base's on the
  three small cases (the judged parts, its own batch: the Gozo coast at 1 m 11.48, 11.49 s against 12.32, 11.85).
- On the wide box after wave 2a the whole pass stayed 5 to 9 % above the base's: its two mask loops (the same code in
  both trees) took 45 million first-touch faults (about 150 B of fresh arrays per pixel of the grid a pass; counted on
  wave 2a's code, before F cropped the strips), and after
  the wide box's step 1 the machine had no free pages (0 to 2 GB free at the lowest), while the base handed itself
  some by its own waste (4 GB freed after the whole-metre sample, a labels file of 4.9 GB deleted before the second
  loop). With 4 GiB of the process's own memory written and freed before each loop the same loops took 101.6 s
  against the base's 97.8 and 101.1 (one pair). With C and F the two loops take 22.3 s against the base's 76.4 to
  76.7 (the final code's faults were not counted).
- E on the wide box: 13 of 30 blocks left out, the cheap ones over the sea (75 s of the blocks, not the 138 s computed
  beforehand); F saved 54 s of the mask loops (96 computed). The stage 249 s against 383 s (225 s computed).
- The base's own wide-box pass read 100 s in gate 2's evening batch against 126 to 127 s at noon, with about the same
  free memory in the pass (10 to 12 GB): not explained; both sides of each comparison are from one batch.
- The stage's seconds as docs/command-line.md gave them (moved here on 2026-11-28): about 0.25 to 0.35 s per million
  pixels at once (the coast of Gozo at 1 m: 31 s at once, or 38 s in a compute slot's blocks, three of its four blocks
  computed).

#### The rule's constants (the user's choices of 2026-11-26)
The grid at once when `ACCESS_WINDOW_BYTES` (50) per pixel of the grid fit the budget; else in blocks:
`ACCESS_AREA_BYTES` **4** per pixel of the grid (12 before) + `ACCESS_FIXED_BYTES` **0.14 GB** (new) +
`ACCESS_WINDOW_BYTES` per pixel of a window; `ACCESS_DISK_BYTES` **2** per pixel (9 before). Each counts the working
set the stage adds above its start in a search's own order: step 1 just run in the same process, which then holds
about 4 B/px of the files the stage reads (with the web's estimate between, the same: 3.0 and 6.0 B/px at gate 1).
From an emptied working set the same stage shows 7.0 B/px of file pages at the last block (step 1's heights, 4 B/px,
come back): the rule does not count them, as the 12 before did not.
- **`ACCESS_AREA_BYTES` 4: the blocks' file pages beyond their window.** At the last block the stage holds 3.00 to
  3.04 B/px of file pages: step 1's water and covered grids (1 B each) and the mark's own grid (1 B); the masks, bits
  read by file calls, are in no working set. The window's own memory stays inside its 50 B (on the wide box in a slot
  0.25 B/px of the grid at the last block and 0.43 at the stage's highest, against 0.57 allowed). The readings, every
  block computed, (the stage's highest working set less 50 B times the largest window) per pixel of the grid: 2.87 on
  the wide box in a slot (182 blocks, windows of 13.76 Mpx), 2.36 under 18.04 GB (30 blocks, 68.69 Mpx). As the windows
  shrink towards the rule's smallest their room goes and the need tends to the file pages: about 3.05 (read from the
  composition, not measured at the limit). 4 leaves 1.13 B/px over the largest reading and about 0.95 (24 %) over that
  floor (3.5 was the other candidate: 0.63 and about 0.45).
- **`ACCESS_FIXED_BYTES` 0.14 GB: the grid-wide pass's own memory.** The pass holds 2.0 to 2.1 B/px of file pages and
  memory of its own that does not grow with the grid; on a small grid at a budget near the least, a per-pixel constant
  alone does not cover it (the same thing made the 12 before fall short on the Gozo coast at 2 m at gate 0):

  | Case | The pass's working set above the start | Of it the pass's own memory | The per-pixel constant the pass needs at the rule's least budget, no fixed term |
  | --- | --- | --- | --- |
  | Wide box, 1 217 Mpx | 2.52 to 2.53 GB (2.07 to 2.08 B/px) | 84 to 97 MB | 1.97 to 1.98 |
  | Gozo coast 1 m, 126 Mpx | 336 to 347 MB (2.66 to 2.75 B/px) | 96 to 101 MB | 1.67 to 1.76 |
  | Tatras, 43.6 Mpx | 154 to 161 MB (3.54 to 3.70 B/px) | 73 to 81 MB | 0.68 to 0.85 |
  | Gozo coast 2 m, 31.5 Mpx | 139 to 161 MB (4.41 to 5.12 B/px) | 83 to 105 MB (117 MB from an emptied start) | 3.40 to 4.11 |

  ("At the rule's least budget": (the pass's working set less 50 B times the smallest window) per pixel; the smallest
  window is 124.5 MB at 1 m, 31.7 MB at 2 m, a few MB on coarser data, computed from the rule; the ranges are gate 2's
  report's, over the runs with the area and the one with every block.) With 0.14 GB beside the
  per-pixel term (the bound the pass's own memory was tested against; the highest reading 117 MB) the pass is covered
  on every case by a constant of 2.1 or more. Its price: 0.5 km of the limit (computed).
- **What the fixed term does to small grids** (computed from the rule): blocks cost less than the grid at once only
  from (0.14 GB and 50 B times the smallest window) / 46 B pixels, about 3.0 Mpx on coarse data, 3.7 Mpx at 2 m,
  5.7 Mpx at 1 m; a smaller grid is made at once or left without the mark. And for a grid in blocks under 17.5 Mpx the
  least need grew (4 B a pixel and 0.14 GB against 12 B; a grid of 10 Mpx at 1 m: 0.30 GB against 0.24 GB). Over the
  code review's 20 000 plans: grids in blocks up to 17.43 Mpx at budgets up to 0.69 GB are now left out where they
  were marked, and grids from 17.52 Mpx are marked where they were left out. In a compute slot nothing is newly left
  out (a grid in blocks there has over 99 Mpx), and grids of about 402 to 1 171 Mpx at 1 m are newly marked.
- **`ACCESS_DISK_BYTES` 2: the mark's files.** At their highest 0.29 to 0.39 B/px in the pass (the bits and the
  regions' tables) and 1.25 on float, 1.38 on whole metres in the blocks (the grid 1, the bits 0.25 or 0.375); made-up
  worst cases of the pass, not real grids: 1.83 as built by the code reviewer (its worst tables 1.33, the bits 0.375,
  a large lake's bits 0.125), 2.03 by reading (the tables' bound of 1.53 at strips of 64 rows).
- **Where the mark is left out in a compute slot of 4.95 GB** (computed from the rule; the side of a square grid):

  | | 12 (before) | 4 | 4 and 0.14 GB (built) | 3.5 | 3.5 and 0.14 GB |
  | --- | --- | --- | --- | --- | --- |
  | 1 m data | 20.0 km | 34.7 km | 34.2 km | 37.1 km | 36.6 km |
  | 2 m data | 40.5 km | 70.1 km | 69.1 km | 75.0 km | 73.9 km |
  | The wide box (1 217 Mpx) | left out | left out (4.99 GB) | left out (5.13 GB) | marked (4.38 GB) | marked (4.52 GB) |

  Step 1's own memory passes a slot at 31.0 to 34.4 km at 1 m when lakes or gaps are filled (gate 0; no check counts
  it): what 3.5 would add over 4 lies beyond that ceiling today.
- **Linux** (cgroup v1 in Docker Desktop on this PC; every block computed): on the Gozo coast at 1 m through the rule
  as built (the confirming run g1-f, below) the cgroup's peak above the stage's start is 3.26 GB against 4.43 GB
  counted; at gate 2 the cgroup's peaks of the three small cases stayed far under the count too (0.33 to 2.73 GB). The
  cache above the start on the Gozo coast at 1 m 1.38 B/px (the base: 8.00), the mark's files. Squeezed to the run's
  largest anonymous memory and 0.4 GB the stage finished, not killed: 39.20 s against 37.64 s at a limit of 3.98 GB
  (the close), 39.5 s against 37.5 s at 3.32 GB (gate 2). No wide grid ran on Linux: the per-pixel constant is
  Windows's, computed for Linux, where the mark's files in the cache add 1.38 B/px.

#### Measured and not taken: int64 labels
The labels of a strip as int64 (one expression of `_Regions._label`), on gate 2's batch: the pass 0.1 to 0.15 s
faster on the float cases and 3.3 s on the wide box (one run: 36.25 against 39.55 to 39.67 s), nothing readable on
the Gozo coast at 1 m, 0 to 2 % of the stage; the pass's private bytes 72 to 103 MiB against 69 to 100; the regions'
traced peak on a made-up worst strip of 4 Mpx 208 MB against 176 (a bound of 196 MB), a full strip with heights 118
against 70 MB. A tenth of the fuzz moved no answer. Not taken (the user, 2026-11-26: "go with int32"): the bound and
the full fuzz stay as they are.

#### Known and left
- `_Mask.window` reads its rows whole (ceil(width / 8) bytes a row) and unpacks its part: on a wide grid in small
  blocks about 2.8 times a mask's window bytes. At 36 000 pixels wide in blocks of 500 m at 1 m, 7.1 MB read a mask
  a call and about 100 GB from the file cache over all blocks (the code review, computed). The wide box's 182 blocks
  in a slot took 400 s against 284 s for 30 blocks: 21 % more window pixels in all, and this.
- The wide box's two mask loops took 45 million first-touch faults on wave 2a's code (above), so their seconds
  followed the machine's free pages; on the final code they take 22.3 s against the base's 76.4 to 76.7, their faults
  not counted.
- No wide grid of float heights was measured (the cache holds none of that size). By its composition its last block
  holds the same three grids; the two float cases read 3.01 to 3.25 B/px there, the excess a fixed 10 MB.
- E leaves nothing out when the search area reaches into every block (the Tatras circle: 4 of 4). Blocks without an
  anchor (E2) would skip at most 17 % of E's blocks, and only at the smallest blocks: the roadmap.

#### Confirming runs at the close (2026-11-26)
Through the rule as built (4 B a pixel of the grid, 0.14 GB, 50 B a pixel of a window; no option of the tool), on
dcdc6a70 (the constants' commit with the tool), the base 1c8c839f beside on the small cases, exclusive lane. Every
line fixed before the runs holds. Measured unless marked.
- **The pixels:** 0 differ wherever a block was computed, on every run; with every block computed the whole grid
  against the grid at once: 0 of 126 049 755 (the Gozo coast at 1 m), 31 518 242 (at 2 m) and 43 573 201 (the
  Tatras), and 0 on R83's grid and the six private cases. The box below left 946 539 950 pixels out, none of the area.
- **The rule covers what the stage holds** (the stage's highest working set above its start against 4 B times the
  grid's pixels, 0.14 GB and 50 B times the run's largest window):

  | Run | Held | Counted |
  | --- | --- | --- |
  | Gozo coast 1 m (two runs with the area, one with every block) | 3.43-3.44 GB | 4.43 GB |
  | Gozo coast 2 m (the same) | 0.50-0.51 GB | 0.95 GB |
  | Tatras circle (the same) | 0.66-0.67 GB | 1.25 GB |
  | The box just inside the limit: every block / with the area | 3.61 / 3.59 GB | 4.95 GB |
  | Linux, Gozo coast 1 m (the cgroup's peak above the start) | 3.26 GB | 4.43 GB |
  | Linux, the same squeezed | 0.39 GB | 4.43 GB |

- **The box just inside the limit:** the coasts of Malta and Gozo in a narrower box, 1 148.7 Mpx at 1 m (the rule's
  limit in a slot: 1 171 Mpx, computed), in a slot of 4.95 GB: 1 225 blocks of 985 px, the largest window 4.26 Mpx.
  With every block computed the stage held 3.61 GB against 4.95 GB counted; (its highest working set less 0.14 GB and
  50 B times the window) per pixel of the grid 2.84, beside the constant 4; file pages at the last block 3.00; the
  pass 38.3 s, the blocks 855.1 s, the stage 893.4 s. As a search runs it (the area passed): 210 blocks computed and
  1 015 left out, the stage 236.3 s (the pass 38.0 s, the blocks 197.9 s). Another session's test app ran beside the
  first of these runs from 09:03 to 09:20 (a build during its step 1, then idle).
- **The wide box (1 217 Mpx) in a slot:** the mark left out, 5.13 GB needed against 4.95 GB (the plan).
- **The small cases with the rule's own blocks**, two runs a tree (the base's blocks sized by its rule of 12 B):

  | Case, tree | Blocks: side, computed / left out | The pass, s | The blocks, s | The stage, s |
  | --- | --- | --- | --- | --- |
  | Gozo coast 1 m, base | 7 210 px, 6 / 0 | 10.02, 9.66 | 36.79, 34.26 | 46.81, 43.92 |
  | Gozo coast 1 m, final | 8 199 px, 3 / 1 | 6.54, 6.49 | 31.39, 31.40 | 37.96, 37.92 |
  | Gozo coast 2 m, base | 2 980 px, 6 / 0 | 3.51, 3.50 | 4.26, 4.22 | 7.77, 7.72 |
  | Gozo coast 2 m, final | 3 285 px, 6 / 0 | 2.52, 2.55 | 4.17, 4.40 | 6.70, 6.96 |
  | Tatras circle, base | 3 342 px, 4 / 0 | 2.55, 2.43 | 14.18, 13.75 | 16.73, 16.18 |
  | Tatras circle, final | 3 791 px, 4 / 0 | 2.13, 2.34 | 14.26, 14.87 | 16.40, 17.21 |

  On the Tatras the final code's stage is not below the base's: its two runs read 16.40 and 17.21 s against the
  base's 16.73 and 16.18 (the pass faster, the blocks not).
- The pass's private bytes 74 to 111 MiB (the highest the Gozo coast at 2 m with every block); the mark's files at
  most 1.38 B/px (the Gozo coast at 1 m and the box), 1.25 on the Gozo coast at 2 m and the Tatras. Linux squeezed
  to the run's largest anonymous memory (3.58 GB) and 0.4 GB: finished, not killed, 39.20 s against 37.64 s. The
  tool's test passed ten runs of ten.

### Blocks side by side (2026-12-03 to 06, the search-limits task's C6)
docs/search-limits/spec.md 5.5. The access grid's blocks are computed on several threads at once
(`access.access_grid(block_px=, workers=)` from memory, `access.block_grid(workers=)` in files): a pool of
`access.py`'s own (`BLOCK_THREAD`) whose threads call only the serial kernels `_walk` and `_stands_near_one`; a block's
answers come from its window and the judgements made before it, so the grid is the same at any number of threads. The
rule `search.access_way` decides the way, the block's side and the workers, before the stage, from the plan alone
(and, on whole metres, whether the heights are whole, asked once where it decides): blocks from memory only where
today's rule makes the grid at once, in files only where it makes it in blocks (2026-12-11: in files also where the
grid fits at once and no way from memory is taken, "Blocks in files where the grid fits at once" below); each way
within the search's budget and taken only when its predicted seconds are at most (1 - `ACCESS_GAIN_MARGIN`) times
today's. `_access_block_px` still gives today's way, on one thread. Development PC only (Windows, 7 workers), heavy
lane (indicative: other sessions' tests ran beside); every grid side by side compared with today's grid pixel for
pixel: 0 differ on every run below.

**The measurement** (`tools/perf_access.py ways`, the stage alone after step 1, one way a child process): six grids,
the 1 km and 2 km circles (2 601², 4 601² px, float), the Gozo 1 m square (3 601², whole metres), the steep square
(7 673 x 7 674, float), the Gozo coast at 1 m (8 665 x 14 547, whole metres, in blocks today) and at 2 m (4 390 x 8 010,
whole metres); 1, 2, 4 and 7 workers, three sides each. The four small grids' rows are of 2026-12-03 (r1), confirmed on
the rebased code on 2026-12-06 (r2: each re-run row's ratio within max(0.05, twice r1's spread of today's runs) of r1's,
the largest difference +0.037; the same grid sha256); the steep square's and the coast's rows of 2026-12-06 (r2).

**The model** (search.py's constants, each the safe side of the six grids), in units of a window pixel's walk on one
worker: today at once `ACCESS_ONCE_WORK` 1.009 a pixel of the grid; side by side `ACCESS_PASS_WORK` a pixel of the grid
for the grid-wide part (from memory 0.140 on float heights, 0.448 on whole metres; in files 0.228) plus the window
pixels' work on the busiest worker times `ACCESS_CONTENTION` at the workers (1.0, 1.11, 1.26, 1.48 at 1, 2, 4, 7;
linear between, on the last slope beyond). The busiest worker (`_access_makespan`): the windows taken in the grid's
order (in rows of blocks, each row from the west), each given to the worker least loaded so far, as the pool's
threads take the next block when they are free; the windows are not sorted. The count: blocks from memory hold the
grid-wide judgements in memory,
`ACCESS_MEMORY_AREA_BYTES` 24 a pixel of the grid (measured at most 22.2 on whole metres, 19.1 on float heights), in
files `ACCESS_AREA_BYTES` 4; plus `ACCESS_FIXED_BYTES` and 50 B a pixel of each of the n largest windows (n the
workers; every block counted, the search area not).

**The term per block, fitted and left out.** The first measurement (2026-12-03) fitted a block on one worker as
a + b x its window's pixels, per grid: a = -0.29 to +0.07 s (the coast at 1 m -0.287, the steep square -0.094, the
1 km circle -0.000, the 2 km circle +0.066, the Gozo 1 m square -0.106, the coast at 2 m -0.110), so a / b = -1.35 to
+0.33 Mpx. A cost per block that is about nothing or below nothing would only favour more blocks, so the model has
none: a block costs its window's pixels. A per-block term stays a choice of the user's (it would make smaller blocks
dearer than they measured).

**Predicted against measured** (the ratio = the way's seconds over today's way's in the same run; 75 rows):
measured / predicted 0.71 at least, 0.91 the median, 1.25 at most (the steep square's blocks of 3 837 px from memory at
4 workers: one block of four took 4.79 s on one worker against 2.70 to 3.86 s for the others, and with one block a
worker the busiest worker's seconds are the heaviest block's). Every row below compared the grid with today's pixel
for pixel inside the search area (0 differ) and left no pixel of the area out; the count and the peaks are above the
stage's start, MB = 10^6 B, the peaks the largest sampled. The rows of the four small grids were measured on
2026-12-03 and confirmed on 2026-12-06 (above); the others measured on 2026-12-06. The workers are those asked; the
pool takes no more than the blocks, so five rows ran on fewer (the records' `threads_used`): the 1 km circle's
1 301 px, the 2 km circle's 2 301 px and the Gozo 1 m square's 1 801 px at 7 on 4 (four blocks), the Gozo coast at
2 m's 2 670 px and 3 097 px at 7 on 6 (six blocks); their counts equal those of the rows at 4 and at 6.

| Case | Way: side, workers asked | Measured ratio | Predicted | Measured / predicted | Count, MB | Peak private / working set, MB | Measured |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Steep square | memory 3 837 px, 1 | 1.34 | 1.43 | 0.94 | 2 511 | 1 125 / 1 123 | 2026-12-06 |
| Steep square | memory 2 558 px, 1 | 1.62 | 1.76 | 0.92 | 2 214 | 1 125 / 1 124 | 2026-12-06 |
| Steep square | memory 1 919 px, 1 | 1.98 | 2.14 | 0.93 | 2 002 | 1 125 / 1 123 | 2026-12-06 |
| Steep square | memory 3 837 px, 2 | 0.87 | 0.85 | 1.02 | 3 468 | 1 314 / 1 194 | 2026-12-06 |
| Steep square | memory 2 558 px, 2 | 1.01 | 1.10 | 0.92 | 2 777 | 1 126 / 1 124 | 2026-12-06 |
| Steep square | memory 1 919 px, 2 | 1.20 | 1.25 | 0.96 | 2 451 | 1 127 / 1 124 | 2026-12-06 |
| Steep square | memory 3 436 px, 4 | 0.60 | 0.68 | 0.88 | 5 156 | 2 260 / 1 979 | 2026-12-06 |
| Steep square | memory 2 558 px, 4 | 0.65 | 0.78 | 0.83 | 3 903 | 1 543 / 1 357 | 2026-12-06 |
| Steep square | memory 1 919 px, 4 | 0.71 | 0.80 | 0.89 | 3 350 | 1 195 / 1 124 | 2026-12-06 |
| Steep square | memory 2 334 px, 7 | 0.54 | 0.67 | 0.80 | 5 352 | 2 184 / 1 900 | 2026-12-06 |
| Steep square | memory 1 919 px, 7 | 0.54 | 0.66 | 0.83 | 4 455 | 1 751 / 1 507 | 2026-12-06 |
| Steep square | memory 1 535 px, 7 | 0.62 | 0.71 | 0.86 | 3 943 | 1 473 / 1 290 | 2026-12-06 |
| Steep square | memory 3 837 px, 4 | 0.68 | 0.54 | 1.25 | 5 383 | 2 349 / 2 225 | 2026-12-06 |
| 1 km circle | memory 1 301 px, 1 | 2.04 | 2.12 | 0.96 | 472 | 131 / 123 | 2026-12-03 |
| 1 km circle | memory 867 px, 1 | 3.37 | 3.45 | 0.98 | 492 | 136 / 132 | 2026-12-03 |
| 1 km circle | memory 651 px, 1 | 5.01 | 5.13 | 0.98 | 452 | 129 / 130 | 2026-12-03 |
| 1 km circle | memory 1 301 px, 2 | 1.18 | 1.24 | 0.95 | 641 | 217 / 197 | 2026-12-03 |
| 1 km circle | memory 867 px, 2 | 1.96 | 2.04 | 0.96 | 628 | 211 / 189 | 2026-12-03 |
| 1 km circle | memory 651 px, 2 | 2.79 | 2.91 | 0.96 | 601 | 194 / 180 | 2026-12-03 |
| 1 km circle | memory 1 301 px, 4 | 0.77 | 0.76 | 1.01 | 979 | 407 / 384 | 2026-12-03 |
| 1 km circle | memory 867 px, 4 | 1.20 | 1.37 | 0.87 | 902 | 360 / 309 | 2026-12-03 |
| 1 km circle | memory 651 px, 4 | 1.64 | 1.83 | 0.90 | 900 | 333 / 293 | 2026-12-03 |
| 1 km circle | memory 1 301 px, 7 | 0.78 | 0.87 | 0.89 | 979 | 410 / 386 | 2026-12-03 |
| 1 km circle | memory 867 px, 7 | 0.91 | 1.16 | 0.78 | 1 236 | 530 / 465 | 2026-12-03 |
| 1 km circle | memory 651 px, 7 | 1.09 | 1.33 | 0.82 | 1 209 | 491 / 438 | 2026-12-03 |
| 2 km circle | memory 2 301 px, 1 | 1.55 | 1.65 | 0.94 | 1 051 | 405 / 404 | 2026-12-03 |
| 2 km circle | memory 1 534 px, 1 | 2.23 | 2.28 | 0.98 | 989 | 404 / 404 | 2026-12-03 |
| 2 km circle | memory 1 151 px, 1 | 3.04 | 3.01 | 1.01 | 896 | 405 / 404 | 2026-12-03 |
| 2 km circle | memory 2 301 px, 2 | 0.94 | 0.98 | 0.96 | 1 454 | 541 / 492 | 2026-12-03 |
| 2 km circle | memory 1 534 px, 2 | 1.35 | 1.39 | 0.97 | 1 260 | 432 / 404 | 2026-12-03 |
| 2 km circle | memory 1 151 px, 2 | 1.76 | 1.73 | 1.02 | 1 145 | 404 / 404 | 2026-12-03 |
| 2 km circle | memory 2 301 px, 4 | 0.71 | 0.61 | 1.15 | 2 261 | 985 / 879 | 2026-12-03 |
| 2 km circle | memory 1 534 px, 4 | 0.86 | 0.96 | 0.90 | 1 801 | 721 / 635 | 2026-12-03 |
| 2 km circle | memory 1 151 px, 4 | 1.02 | 1.10 | 0.93 | 1 642 | 603 / 524 | 2026-12-03 |
| 2 km circle | memory 2 301 px, 7 | 0.70 | 0.70 | 1.01 | 2 261 | 983 / 901 | 2026-12-03 |
| 2 km circle | memory 1 534 px, 7 | 0.63 | 0.81 | 0.77 | 2 501 | 1 086 / 1 004 | 2026-12-03 |
| 2 km circle | memory 1 151 px, 7 | 0.72 | 0.86 | 0.84 | 2 207 | 884 / 760 | 2026-12-03 |
| Gozo 1 m square | memory 1 801 px, 1 | 2.00 | 2.12 | 0.94 | 725 | 286 / 279 | 2026-12-03 |
| Gozo 1 m square | memory 1 201 px, 1 | 2.82 | 2.98 | 0.95 | 711 | 286 / 247 | 2026-12-03 |
| Gozo 1 m square | memory 901 px, 1 | 3.81 | 4.01 | 0.95 | 647 | 287 / 248 | 2026-12-03 |
| Gozo 1 m square | memory 1 801 px, 2 | 1.41 | 1.37 | 1.03 | 999 | 415 / 380 | 2026-12-03 |
| Gozo 1 m square | memory 1 201 px, 2 | 1.83 | 1.91 | 0.96 | 909 | 385 / 349 | 2026-12-03 |
| Gozo 1 m square | memory 901 px, 2 | 2.42 | 2.43 | 1.00 | 843 | 321 / 295 | 2026-12-03 |
| Gozo 1 m square | memory 1 801 px, 4 | 0.93 | 0.97 | 0.96 | 1 546 | 723 / 639 | 2026-12-03 |
| Gozo 1 m square | memory 1 201 px, 4 | 1.21 | 1.41 | 0.86 | 1 305 | 637 / 601 | 2026-12-03 |
| Gozo 1 m square | memory 901 px, 4 | 1.51 | 1.64 | 0.92 | 1 235 | 480 / 438 | 2026-12-03 |
| Gozo 1 m square | memory 1 801 px, 7 | 0.94 | 1.06 | 0.89 | 1 546 | 724 / 642 | 2026-12-03 |
| Gozo 1 m square | memory 1 201 px, 7 | 0.98 | 1.23 | 0.80 | 1 806 | 816 / 733 | 2026-12-03 |
| Gozo 1 m square | memory 901 px, 7 | 1.18 | 1.32 | 0.89 | 1 662 | 783 / 711 | 2026-12-03 |
| Gozo coast 1 m | blocks 3 914 px, 1 | 1.18 | 1.35 | 0.88 | 1 890 | 1 101 / 1 185 | 2026-12-06 |
| Gozo coast 1 m | blocks 2 696 px, 1 | 1.14 | 1.62 | 0.71 | 1 356 | 629 / 739 | 2026-12-06 |
| Gozo coast 1 m | blocks 5 983 px, 2 | 0.79 | 0.75 | 1.05 | 5 074 | 3 861 / 3 672 | 2026-12-06 |
| Gozo coast 1 m | blocks 3 914 px, 2 | 0.80 | 0.83 | 0.96 | 3 136 | 1 874 / 1 839 | 2026-12-06 |
| Gozo coast 1 m | blocks 2 696 px, 2 | 0.76 | 0.98 | 0.78 | 2 069 | 1 089 / 1 119 | 2026-12-06 |
| Gozo coast 1 m | blocks 3 914 px, 4 | 0.57 | 0.56 | 1.01 | 5 359 | 3 462 / 3 281 | 2026-12-06 |
| Gozo coast 1 m | blocks 2 696 px, 4 | 0.56 | 0.65 | 0.87 | 3 493 | 2 141 / 2 071 | 2026-12-06 |
| Gozo coast 1 m | blocks 2 022 px, 4 | 0.57 | 0.73 | 0.78 | 2 566 | 1 496 / 1 489 | 2026-12-06 |
| Gozo coast 1 m | blocks 2 696 px, 7 | 0.45 | 0.52 | 0.86 | 5 629 | 3 016 / 2 942 | 2026-12-06 |
| Gozo coast 1 m | blocks 2 022 px, 7 | 0.47 | 0.55 | 0.86 | 4 008 | 2 221 / 2 160 | 2026-12-06 |
| Gozo coast 1 m | blocks 1 348 px, 7 | 0.49 | 0.68 | 0.73 | 2 704 | 1 456 / 1 443 | 2026-12-06 |
| Gozo coast 1 m | blocks 4 849 px, 2 | 0.79 | 0.73 | 1.09 | 3 692 | 2 633 / 2 513 | 2026-12-06 |
| Gozo coast 1 m | blocks 3 637 px, 4 | 0.61 | 0.56 | 1.09 | 4 836 | 3 044 / 2 939 | 2026-12-06 |
| Gozo coast 1 m | blocks 2 425 px, 7 | 0.46 | 0.50 | 0.91 | 4 939 | 2 791 / 2 624 | 2026-12-06 |
| Gozo coast 2 m | memory 4 005 px, 1 | 1.48 | 1.63 | 0.90 | 1 899 | 875 / 847 | 2026-12-03 |
| Gozo coast 2 m | memory 2 670 px, 1 | 1.48 | 1.71 | 0.86 | 1 457 | 777 / 735 | 2026-12-03 |
| Gozo coast 2 m | memory 2 003 px, 1 | 1.58 | 1.93 | 0.81 | 1 309 | 775 / 766 | 2026-12-03 |
| Gozo coast 2 m | memory 4 005 px, 2 | 1.03 | 1.10 | 0.93 | 2 814 | 1 592 / 1 491 | 2026-12-03 |
| Gozo coast 2 m | memory 2 670 px, 2 | 1.05 | 1.17 | 0.89 | 1 890 | 859 / 790 | 2026-12-03 |
| Gozo coast 2 m | memory 2 003 px, 2 | 1.09 | 1.27 | 0.85 | 1 634 | 775 / 737 | 2026-12-03 |
| Gozo coast 2 m | memory 4 005 px, 4 | 0.98 | 1.09 | 0.90 | 3 096 | 1 573 / 1 499 | 2026-12-03 |
| Gozo coast 2 m | memory 2 670 px, 4 | 0.86 | 0.96 | 0.90 | 2 644 | 1 252 / 1 128 | 2026-12-03 |
| Gozo coast 2 m | memory 2 003 px, 4 | 0.83 | 0.93 | 0.89 | 2 214 | 950 / 882 | 2026-12-03 |
| Gozo coast 2 m | memory 3 097 px, 7 | 0.82 | 0.96 | 0.86 | 3 230 | 1 342 / 1 230 | 2026-12-03 |
| Gozo coast 2 m | memory 2 670 px, 7 | 0.74 | 0.84 | 0.88 | 3 230 | 1 423 / 1 272 | 2026-12-03 |
| Gozo coast 2 m | memory 2 003 px, 7 | 0.79 | 0.90 | 0.87 | 3 053 | 1 566 / 1 443 | 2026-12-03 |

By the margin:

| `ACCESS_GAIN_MARGIN` | 0.00 | 0.05 | 0.10 | 0.15 | 0.20 (the user's) | 0.25 |
| --- | --- | --- | --- | --- | --- | --- |
| Rows the rule would take | 34 | 28 | 26 | 23 | 20 | 16 |
| Of them measured slower than today | 0 | 0 | 0 | 0 | 0 | 0 |

The user picked 0.20 (2026-12-06, O8): a pick as wrong as the worst measured over predicted (1.25) is then still
not slower than today, 0.80 x 1.25 = 1.00. Its cost: the Gozo coast at 2 m at 7 workers (blocks of 2 670 px from
memory on 6, predicted 0.82, measured 0.737) keeps the grid at once; the four cases of the whole searches keep
their ways. At 0.10 the steep square at 2 workers would take blocks of 3 837 px from memory (predicted 0.85,
measured 0.87).

**Per case at 7 workers** (the budget 5.63 GB in every run; seconds of the stage alone; counts and peaks above the
stage's start, MB = 10^6 B; "the stage" = the largest sampled, "the process" = the OS's own peak of the process; the
records of `perf_access.py ways`, the chosen way's run with the highest peak):

| Case | Today's way: s; count | Today: the stage's peak private / working set; the process's | The rule's way: s; measured / predicted ratio; count | Chosen: the stage's peak private / working set; the process's |
| --- | --- | --- | --- | --- |
| 1 km circle | at once: 1.54-1.70 s; 338 MB | 212 / 185 MB; 213 / 185 MB | memory, 1 301 px, 4 workers: 1.19 s; 0.755-0.77 / 0.76; 979 MB | 408 / 387 MB; 408 / 398 MB |
| 2 km circle | at once: 4.44-4.82 s; 1 058 MB | 661 / 575 MB; 661 / 575 MB | memory, 2 301 px, 4 workers: 3.31 s; 0.695-0.71 / 0.61; 2 261 MB | 985 / 879 MB; 985 / 921 MB |
| Gozo 1 m square | at once: 2.87-3.01 s; 648 MB | 547 / 526 MB; 548 / 533 MB | at once (nothing predicted under 0.80) | |
| Steep square | at once: 11.86-12.81 s; 2 944 MB | 1 832 / 1 593 MB; 1 832 / 1 593 MB | memory, 3 837 px, 4 workers: 8.40 s; 0.68 / 0.54; 5 383 MB | 2 349 / 2 225 MB; 2 368 / 2 286 MB |
| Gozo coast 1 m | blocks of 8 907 px: 35.4-36.6 s; 4 737 MB | 3 612 / 3 515 MB; 3 612 / 3 524 MB | blocks, 2 425 px, 7 workers: 16.32 s; 0.46 / 0.50; 4 939 MB | 2 791 / 2 624 MB; 2 841 / 2 673 MB |
| Gozo coast 2 m | at once: 6.56-6.79 s; 1 758 MB | 1 481 / 1 438 MB; 1 481 / 1 443 MB | at once at 0.20 (memory, 2 670 px, 6 workers, predicted 0.82, was the way at 0.15: 4.98 s; 0.737 / 0.82; 3 230 MB) | (that way's) 1 407 / 1 265 MB; 1 436 / 1 286 MB |

- **The pixels of `access.npy` left out** (`access.NOT_COMPUTED`, blocks whose core holds no pixel of the search
  area), per case with the rule's way: the coast at 1 m in blocks of 2 425 px 24 371 930 of 126 049 755 (its today's
  blocks of 8 907 px: none), the others none (at once, or every block holds area); none of them in the search area.
  Where each number comes from: the way's record of `perf_access.py ways` (`left_out_px`, and `compare.left_out_in_area`
  0, `compare.differ` 0); the coast's whole search with the rule says the same blocks ("19 blocks of 2425 m on 7
  threads ...; 5 more blocks left out, outside the search area").

- No peak above its count on any of the 75 rows (the highest peak / count 0.76: the coast at 1 m, blocks of 5 983 px
  at 2 workers). At 2 workers the rule takes only the coast at 1 m's blocks (4 849 px: 0.79 measured, 0.73 predicted).
- The best measured way on the steep square at 7 workers was blocks of 2 334 or 1 919 px on 7 (0.54); the rule
  predicts them at 0.66 to 0.67 and takes 3 837 on 4 (0.54 predicted). A factor for a heavy block (H = 1.3 on the
  busiest worker) was weighed and not built: it moves the 1 km circle to the grid at once (losing its measured 0.76)
  and the steep square only to an unmeasured way.
- Also as built (the user accepted the eight choices, 2026-12-07): whether the heights are whole metres is asked
  only where the answer decides the way (`_whole_metres_rows`, one more pass over the grid; float
  heights assumed until then); every block is counted in the predicted seconds as in the memory count, also those
  then left out outside the search area; the candidate sides are the longer edge split in 2 to 8 parts (in files no
  larger than today's side, at least `ACCESS_BLOCK_MIN_M`; 2026-12-11: that bound where the grid is made in blocks
  today, "Blocks in files where the grid fits at once" below), a tie keeping the larger side and the fewer workers; a
  block's window from memory is always a float32 copy; the warm-up compiles `_stands_near_one` on its grid in
  blocks from memory at 2 workers. The rule weighs a plan beyond what was measured (more than 7 workers, grids
  outside 6.8 to 126 Mpx) by the same model, the contention on its last slope, and such a plan was not timed
  against today's way (the user: as built, no bound; R83 on this PC took blocks of 1 152 m from memory on 12
  threads).
- First whole searches (`profile_job.py`, 3666dd6b against the build, three pairs in both orders, heavy lane): the 1 km
  circle 9.99 -> 9.51 s, the 2 km circle 21.78 -> 20.34 s, the Gozo coast at 1 m 82.66 -> 64.15 s (step 2 39.8 ->
  21.4 s); the steep square's step 2 22.20 -> 19.02 s, its whole search 133.70 -> 141.52 s, by step 3, whose code
  is the same (two runs of the build 103.2 and 103.8 s, the third 94.8 s, the base's 93.2 to 96.0 s; every kernel
  of step 3 slower alike in the two: read as other sessions' tests beside, the exclusive lane to settle it); at 2
  threads (at once, as before) 286.89 -> 280.11 s. The CSV export of the build's run of each case (and the steep
  square's at 2 threads) has the base's sha256, and so has the build's at 1, 2 and 4 threads on the circles and the
  coast and at 1 and 4 on the steep square (2026-12-06; the rule's way at each: at once up to 2 threads on the
  circles and the steep square, blocks from memory on 4 workers from 4 threads; the coast in blocks of 8 907, 4 849,
  3 637 and 2 425 px on 1, 2, 4 and 7 threads).

#### Step by step (exclusive lane, 2026-12-06 and 07)
Whole searches with numba's cache warm, on the development PC: this build's search code (ac1ff3ee) against
`main`'s (3666dd6b; 33b98540 after it changes no search code), at 7 threads three pairs a case in both orders and a
second batch of three in the reversed orders, read six against six; the steep square at 2 threads three against
three. Medians without -> with, and the spread of the unchanged runs; the way each case took with the build, from
its runs' logs:

| Case (the build's way) | Whole search, s | Step 2, s | CPU, s | Peak working set, MB |
| --- | --- | --- | --- | --- |
| The 1 km circle (blocks of 1 301 m from memory on 4) | 9.59 -> 9.24 (0.13) | 2.22 -> 1.88 (0.08) | 15.44 -> 16.19 | 504 -> 647 |
| The 2 km circle (blocks of 2 301 m from memory on 4) | 20.94 -> 19.67 (0.45) | 6.19 -> 4.87 (0.16) | 62.04 -> 63.99 | 1 089 -> 1 291 |
| The steep 50 km² square, 7 threads (blocks of 3 837 m from memory on 4) | 126.82 -> 123.43 (2.86) | 20.34 -> 16.55 (0.48) | 653.6 -> 659.1 | 3 209 -> 3 210 |
| The coast (19 blocks of 2 425 m in files on 7) | 80.90 -> 60.35 (2.95) | 41.05 -> 21.48 (2.16) | 159.9 -> 182.2 | 4 485 -> 3 679 |
| The steep square, 2 threads (the grid at once, as today) | 293.65 -> 286.72 (3.85) | 23.03 -> 22.11 (0.39) | 548.6 -> 540.1 | 3 200 -> 3 200 |

The two steps of the build, each against its own base runs of its day (`main` 3666dd6b both days; the days'
seconds differ a little, so a cell holds one day only). The earlier step, 548456de (the margin 0.15, the rule asked
before the step's text), measured 2026-12-06: six pairs pooled on the circles and the steep square at 7 threads,
the first three pairs on the coast and the steep square at 2 threads. The final step, ac1ff3ee, measured 2026-12-07
as above. Each case took the same way in both steps:

| Case | 548456de: whole search, s | 548456de: step 2, s | ac1ff3ee: whole search, s | ac1ff3ee: step 2, s |
| --- | --- | --- | --- | --- |
| The 1 km circle | 9.82 -> 9.47 (0.69) | 2.32 -> 1.94 (0.33) | 9.59 -> 9.24 (0.13) | 2.22 -> 1.88 (0.08) |
| The 2 km circle | 21.75 -> 20.45 (1.72) | 6.64 -> 5.27 (0.84) | 20.94 -> 19.67 (0.45) | 6.19 -> 4.87 (0.16) |
| The steep square, 7 threads | 129.23 -> 125.39 (6.78) | 20.96 -> 16.88 (1.34) | 126.82 -> 123.43 (2.86) | 20.34 -> 16.55 (0.48) |
| The coast | 84.08 -> 64.76 (1.87) | 42.10 -> 22.03 (1.81) | 80.90 -> 60.35 (2.95) | 41.05 -> 21.48 (2.16) |
| The steep square, 2 threads | 289.75 -> 288.26 (5.25) | 22.81 -> 22.82 (0.30) | 293.65 -> 286.72 (3.85) | 23.03 -> 22.11 (0.39) |

- The CPU seconds are reported, not a gate (the user, 2026-12-06): more cores work at once, and every block walks
  its margin again (+4.9 %, +3.1 %, +0.8 % and +14.0 % at 7 threads).
- The time outside the steps no longer reads above the spread in any case: the rule's own passes over the grid
  are step 2's (`_access_grid` sets the step before it asks the rule).
- The steep square's reducer (the user accepted the row, 2026-12-06, as the price of the stage's gain): on the
  build's earlier code (548456de) its calls took 7.42 -> 7.64 s pooled; a run of three trees (`main`, the new code
  with the rule off, the new code with the rule on: 7.52, 7.50, 7.42 / 7.40, 7.49, 7.43 / 7.60, 7.78, 7.55 s)
  showed that it comes with the way from memory, not with the code of step 3. On the final code 7.43 -> 7.52 s
  pooled, inside the spread (0.16); step 3 as a whole 89.17 -> 89.34 s (2.92), no change.
- Rows of stages the build does not touch that read above the spread in one batch of three and not over six:
  in the first batch the 1 km circle's step 4 0.058 -> 0.063 s (six: 0.0575 -> 0.0575), the 2 km circle's anchor
  prominence and drop 1.50 -> 1.52 s (1.51 -> 1.52) and sag table 1.25 -> 1.26 s (1.26 -> 1.27), the steep square's
  hand-over to the writer (`behind.put`, all calls) 0.104 -> 0.365 s (0.285 -> 0.367, spread 0.268), the coast's
  step 3 10.26 -> 10.38 s (10.26 -> 10.34) and step 4 3.62 -> 3.67 s (3.62 -> 3.68); in the second batch the 1 km
  circle's anchor pairs 0.276 -> 0.280 s (0.2775 -> 0.2790), the steep square's step 1 10.86 -> 11.01 s (10.86 ->
  10.80), step 4 4.34 -> 4.41 s (4.35 -> 4.41) and `behind.put` 0.364 -> 0.374 s.
- Two rows still read above the spread over six pairs, measured and not explained; the user passed them
  (2026-12-07): the 2 km circle's `K_free_rings` single calls (the median call 0.1276 -> 0.1284 s, spread 0.0007;
  the largest call 0.1436 -> 0.1475 s, spread 0.0033; all its calls together 3.11 -> 3.13 s, no change) and the
  coast's `behind.put` (0.0014 -> 0.0018 s in the whole search, spread 0.0004).
- Two searches at once, in one Linux container on the development PC: the steep square beside the coast, both
  started together, four pairs in both orders; each search's whole seconds and steps 1 to 5 (the user's measure,
  2026-12-06). The steep square 162.78 -> 156.89 s (6.42), every step passes. The coast 102.74 -> 83.16 s (12.21),
  step 2 48.31 -> 26.10 s; its step 3 17.65 -> 21.70 s (1.04), slower beyond the spread with the same CPU seconds
  (51.74 -> 52.44): the user ruled on 2026-12-07 that it passes and is told here. The profiler's timelines give the
  reason: the coast's access stage ends about 20 s sooner, so its tiles' free directions and anchor pairs run 3 to
  11 s beside the steep square's free directions (the stage that keeps every core busy), where before they ran
  wholly beside its anchor pairs. The stages that meet differently: the steep square's free directions 24.96 ->
  27.22 s, prominence and drop 8.93 -> 11.34 s, anchor pairs 84.71 -> 79.68 s; the coast's free directions 4.10 ->
  4.95 s, anchor pairs 9.78 -> 11.31 s, the estimate's pass 8.98 -> 10.93 s. Each search's CSV export was equal in
  all its eight runs, without and with the build: the steep square's 64bd6a05 (also the CSV list's pin on
  Windows), the coast's d117b1ad (in that image; the Windows pin is dfe5bbfd).

### Blocks in files where the grid fits at once (2026-12-09 to 11, docs/search-limits/spec.md 5.7)
`search.access_way` weighs blocks in files also where the grid is made at once today, but only where no way from
memory is taken (none passes the margin inside the budget): a pick from memory stays as it is. On the grids
measured that means the whole-metre grids, where blocks from memory lose to the grid at once. No constant changed.
Development PC, the exclusive lane; "measured" are this PC's process seconds and bytes, "computed" are the rule's
own picks and counts.

**The first form, and why it was corrected.** The rule as first built weighed blocks in files beside blocks from
memory and took the faster predicted. On a steep float grid of 112 Mpx (10 603 x 10 604 at 1 m) at 4 workers it
replaced today's blocks from memory of 2 651 px (predicted 0.690 of the grid at once) with blocks in files of
5 302 px (predicted 0.605), and the stage was slower. `tools/perf_access.py ways` on that grid's data (the stage
alone), 2026-12-11, the two picks three times each alternating, medians:

| | The grid at once | From memory, 2 651 px on 4 | In files, 5 302 px on 4 | In files, 3 535 px on 4 |
| --- | --- | --- | --- | --- |
| Windows | 23.38 s | 14.39 s (14.58, 14.39, 14.39) | 17.92 s (21.27, 17.92, 17.83) | 16.09 s |
| The repository's Linux image | 26.14 s | 16.05 s (15.60, 16.17, 16.05) | 18.33 s (18.33, 18.79, 17.92) | 15.91 s |

Every way gave the same grid (sha256), and every stage's peak above its start stayed under the rule's count (2.15
GB against 5.62 GB from memory, 4.14 to 4.29 GB against 7.41 GB in files). A whole search of that grid was not
measured: the measuring job's public limits refuse it for its anchors (9 113 798 in a tile, `anchors_max`
6 000 000).

**The model's weakness found.** `perf_access.py ways` on eight grids of 6.8 to 167 Mpx (the 1 km circle, the
largest circle, the Gozo 1 m square, Gozo at 2 m, the steep 50 km² and 100 km² squares, the coast of Gozo, the
167 Mpx coast box), at 1, 2, 4, 5 and 7 workers, on Windows and in the Linux image, 2026-12-09 and 10, against
the prediction of today's constants (measured / predicted, the way's seconds over the grid at once's median):

| Split | Timings | Measured / predicted: least, median, most |
| --- | --- | --- |
| As many blocks as workers, or fewer (each worker one block) | 38 (32 in files, 6 from memory) | 0.92, 1.13, 1.28 (in files alone at most 1.25) |
| More blocks than workers | 100 | 0.71, 0.90, 1.19 |

The timings on one worker are left out of both rows; the most of the first row, 1.28, is a timing from memory.

With one block a worker the busiest worker's seconds are its block's, and blocks of equal pixels are not equal
work. Recorded, not corrected (the user, 2026-12-11: "Memory keeps its place" over "Also correct the
prediction"). Its trace on a pick the corrected rule makes: the Gozo 1 m square in files of 1 801 px on 4,
predicted 0.75 of the grid at once, measured 0.935 (Windows) and 0.914 (Linux) in the stage alone.

**The weight of the grid at once measured again** (the same records; each grid's at-once median over the
window-pixel walk of its own one-worker rows in files):

| System | At once's runs | Safe side (the least of the grids) | Median of the grids | A grid's runs: largest spread |
| --- | --- | --- | --- | --- |
| Windows | all three | 0.993 | 1.095 | 3.0 % |
| Windows | without the first | 0.994 | 1.093 | 1.5 % |
| Linux image | all three | 1.077 | 1.161 | 27.1 % |
| Linux image | without the first (a slow first run) | 1.064 | 1.152 | 4.1 % |

The other constants of the model, fitted on the same records (each grid's at-once median and its one-worker rows
in files as above; the contention from the rows in files on 2 or more workers, the busiest worker's windows by
`_access_makespan`), measured and not changed:

| Constant (today) | Windows: safe side (the most of the grids), median | Linux image: safe side, median |
| --- | --- | --- |
| `ACCESS_PASS_WORK` in files (0.228) | 0.292, 0.237 | 0.310, 0.217 |
| contention at 2 workers (1.11) | 1.314, 1.254 | 1.423, 1.306 |
| contention at 4 workers (1.26) | 1.984, 1.494 | 2.162, 1.627 |
| contention at 5 workers (1.333) | 1.964, 1.602 | 2.135, 1.747 |
| contention at 7 workers (1.48) | 1.813, 1.560 | 1.901, 1.640 |

The contention's safe side is set by the splits of one block a worker (above).

`ACCESS_ONCE_WORK` stays 1.009 (the user, 2026-12-11: "Keep 1.009"). Computed with the corrected rule on the gate's
grids at 2, 4, 5 and 7 workers: at the least of the two systems (0.993) no pick moves; at the image's safe side
(1.064) Gozo at 2 m at 7 workers would take blocks from memory (2 670 px on 6) instead of in files, and the 112 Mpx
float grid at 2 workers blocks from memory instead of the grid at once; at the medians more picks move: at 1.093
and 1.095 six of the gate's picks at the example share (three from files to memory, three from the grid at once to
memory at 2 workers), at 1.152 and 1.161 seventeen (ten from files to memory).

#### Step by step (exclusive lane, 2026-12-11; the docs' example share)
Whole searches as the public worker's compute phase plans them, at the share of one of two compute slots of
docs/deployment.md's example worker (`search.slot_memory`: 9 032 111 872 B), 7 threads: the search code before the
settings build of 2026-12-10 (ed2b8487) against the corrected rule (126a01f3, also before it; the branch merged with
`main` picks the same ways, computed: 0 of 6 300 sweep picks and 0 of 72 of the gate's picks at the example share
differ), three runs a
side alternating (the 167 Mpx box in the image six a
side), medians without -> with and the spread of the runs without; the coast of Gozo on the first form of the
rule (9a78b55f), whose pick there is the same (computed). The verdict rests on the access stage on both systems
and the whole search on Windows; the image's whole search is shown beside them:

| Case (the rule's way) | Windows: whole search, s | Windows: access stage, s (CPU, s) | Image: whole search, s | Image: access stage, s (CPU, s) | The stage's rise / the rule's count, GB (Windows; image) |
| --- | --- | --- | --- | --- | --- |
| The 167 Mpx box (in files, 3 802 px on 7) | 85.51 -> 68.41 (5.61): pass | 37.98 -> 20.63 (0.99): pass (48.7 -> 84.0) | 87.87 -> 69.00 (3.23, six a side): pass | 39.75 -> 19.41 (2.12, six a side): pass (47.1 -> 80.6) | 7.15-7.18 / 8.35 -> 5.27-5.50 / 8.38; 7.03-7.18 -> 5.12-5.42 |
| The coast of Gozo (in files, 4 849 px on 6; the first form) | 72.57 -> 56.63 (3.81): pass | 28.86 -> 16.35 (0.10): pass (37.3 -> 56.9) | 73.86 -> 58.75 (shown) | 29.51 -> 15.14 (0.76): pass (34.6 -> 54.9) | 5.33-5.40 / 6.30 -> 5.15-5.25 / 8.78; 5.14-5.31 -> 4.86-4.93 |
| Gozo at 2 m (in files, 2 670 px on 6) | 18.77 -> 16.42 (0.06): pass | 6.63 -> 4.32 (0.07): pass (10.0 -> 13.4) | 18.65 -> 16.02 (shown) | 6.33 -> 3.94 (0.13): pass (6.8 -> 11.6) | 1.47-1.50 / 1.76 -> 1.44-1.48 / 2.53; 1.38-1.49 -> 1.61-1.69 |
| The Gozo 1 m square (in files, 1 801 px on 4) | 15.66 -> 15.46 (0.10): pass | 2.96 -> 2.83 (0.02): pass (6.2 -> 8.0) | 12.37 -> 12.03 (shown) | 2.82 -> 2.63 (0.05): pass (3.2 -> 6.8) | 0.52-0.54 / 0.65 -> 0.70-0.75 / 1.29; 0.36-0.54 -> 0.91-1.02 |

- Measured, seconds of this PC's processes; the rises above the stage's start (Windows: the largest sampled private
  bytes or working set; the image: the process's unique set), the counts computed by the rule for its way.
- Every run without the rule made the grid at once; every run's CSV export, both arrow files' columns and the
  access grid inside the area are equal within a system (CSV sha256 on Windows: the box a519850b, the coast
  dfe5bbfd, Gozo at 2 m 8d6b09e0, the square aa5f4b9e; in the image 52c627af, e5b48831, 643f47d7, 17b88f1c).
- The image's whole searches of three runs a side are shown without a verdict: its data stages on the large coast
  grids moved by up to about 15 s between runs of the same code. One Windows run of the box without the rule is
  left out (two processes outside the test lock computed beside it) and was run once more.
- Every rise stayed under the rule's count; the largest share of its count, 0.86, is a run made at once.

**Two searches at once** in the repository's image: two search processes started together in one container of 7
CPUs, each with the example share, three turns a side alternating (the first batch, 2026-12-11; the second of the
box beside the steep square follows below):

| Pair (each search with the example share) | Measure | Without, s | With, s | Change (spread) |
| --- | --- | --- | --- | --- |
| The coast beside itself (the first form) | until both are done | 97.66 | 94.31 | -3.4 % (5.04): pass, no change |
| | each search | 93.81, 94.79 | 91.17, 91.19 | -2.8 %, -3.8 % (6.39, 4.86): pass, no change |
| | each search's access stage | 35.36, 34.75 | 28.54, 28.70 | -19.3 %, -17.4 %: pass |
| The 167 Mpx box beside the steep square | until both are done | 155.80 | 159.35 | +2.3 % (1.19): slower beyond the spread |
| | the steep square | 147.43 | 151.01 | +2.4 % (1.34): slower beyond the spread |
| | the steep square's access stage | 10.70 | 9.95 | -7.0 % (1.30): pass, no change |
| | the box | 110.24 | 88.34 | -19.9 % (13.11): pass |
| | the box's access stage | 47.37 | 26.38 | -44.3 % (5.82): pass |

The steep square takes blocks from memory with and without the rule. Its seconds go in its parallel stages that run
beside the box's access stage (with the rule from 37 to 45 s after the pair's start until 63 to 76 s; at once, on
one thread, from 38 to 44 s until 83 to 95 s). With the rule that stage's first 6.7 to 7.2 s are its grid-wide pass
on one thread; then its 7 workers live for 18.0 to 23.1 s: beside the square's tile's anchors in two turns (9.6 and
8.8 s of their 12.4 and 12.8 s; 7.8 to 8.6 s without the rule), beside its pair search in the third (all 23.1 s; the
pair search 98.5 s against 90.6 to 92.1 s); the two processes share the 7 CPUs (each search's hooks and samples,
timed from the pair's start). Accepted by the user on 2026-12-12 as built, with the second batch and the
cause below. The 167 Mpx box beside itself is not among the rows.

**The box beside the steep square, both batches** (the second: three more turns a side on 2026-12-12, the same
images, order and share; results equal in every turn), medians without -> with the rule's pick (3 802 px on 7), the
change and the spread of the runs without:

| Measure | First batch, s | Second batch, s | Six a side, s |
| --- | --- | --- | --- |
| The steep square | 147.43 -> 151.01 (+2.4 %; 1.34) | 149.85 -> 158.28 (+5.6 %; 6.37) | 147.81 -> 155.34 (+5.1 %; 7.60) |
| Until both are done | 155.80 -> 159.35 (+2.3 %; 1.19) | 158.17 -> 166.70 (+5.4 %; 6.27) | 156.19 -> 163.64 (+4.8 %; 7.60) |
| The box | 110.24 -> 88.34 (-19.9 %; 13.11) | 121.85 -> 100.14 (-17.8 %; 10.89) | 115.97 -> 98.31 (-15.2 %; 16.22) |
| The box's access stage | 47.37 -> 26.38 (-44.3 %; 5.82) | 46.68 -> 29.84 (-36.1 %; 3.43) | 47.02 -> 29.69 (-36.9 %; 5.82) |
| Both searches' seconds summed | 258.10 -> 239.00 (-7.4 %; 14.02) | 271.70 -> 258.42 (-4.9 %; 17.26) | 263.56 -> 253.65 (-3.8 %; 23.82) |

By the section's measure the six a side read "no change" for the steep square by 0.07 s (+7.53 s against a spread
of 7.60 s). That spread rests on one turn without, the base image's first run of the day (154.12 s), whose extra
seconds lie outside the stages that run beside the box (its anchors and pair search took 104.72 s); a seventh turn
without took 151.64 s. The row is slower: each batch alone is slower beyond its spread, and so are the steep
square's stages beside the box in every turn (`search._anchors` and `search._pair_search`, each turn's hooks):

| The steep square's anchors and pair search, s | First batch | Second batch |
| --- | --- | --- |
| Without | 104.59, 104.01, 104.94 | 104.72, 104.06, 103.63; a seventh turn 104.93 |
| With the rule's pick (3 802 px on 7) | 111.41, 107.17, 108.50 | 111.19, 111.98, 111.43 |

With the rule's pick +2.6 to +7.4 s over the median of the seven turns without (104.59 s), whose spread is 1.31 s.
The rest of the steep square's seconds (the whole less these two stages and its own access stage) is 31.8 to 39.3 s
without and 32.1 to 39.8 s with.

**The cause.** The box's access stage with the rule's pick begins with its grid-wide pass on one thread (6.7 to
7.9 s in the six turns); then its 7 block workers live for 18.0 to 23.1 s (read from the box's thread count in its
samples, as in the paragraph above), and they and the steep square's 7 threads share the 7 CPUs. In the three
turns of the second batch with the rule's pick (the container's own counters) the container used 6.90 to 6.99 of
its 7 CPUs then and was throttled in 216 to 221 of 218 to 230 periods; the box took 3.2 to 3.6 CPUs and the steep
square 3.2 to 3.6.
Beside the grid made at once (the box's whole access stage; the second batch's medians) the box takes 1.12 CPUs and
the steep square 5.22. The box's access stage costs 53.1 -> 86.2 CPU-s in the first batch (+33.1) and 52.0 -> 85.6
CPU-s in the second (+33.7). Where the workers fall beside the steep square's pair search the square waits: its pair
search took 96.2 to 99.1 s in the four turns where they fell wholly or mostly beside it, against 90.2 to 92.4 s in
the seven turns without, on the same CPU-seconds (475 to 488 CPU-s in every turn). Where they fall beside its
tile's anchors, which run mostly on one thread (in the turns whose threads were sampled the main thread took 7.0 to
10.1 CPU-s of them and the process's other threads 0.6 to 1.8), those are slower work: in two turns the workers lay
beside 9.6 and 8.8 s of the anchors, which took 12.4 and 12.8 s on 12.9 and 13.5 CPU-s, against about 8.0 s on 9.3
CPU-s in the first batch's turns without. The disk is not the cause: in that part the box reads 0 B from the disk,
what it reads of its files there (about 0.28 GB) comes from memory, and the container is bound by its CPUs (the
second batch's counters). The table below puts the files' way's own costs beside the rest: the grid-wide pass in
files (6.2 CPU-s) and the windows' margins with their reads and writes at one worker (+2.5); what running side by
side adds also holds the workers' reads of those files, which the profile does not separate.

Where the box's extra CPU-seconds go, the stage alone on the box's grid (the image, a container of 7 CPUs,
2026-12-12, each way in a fresh process; every way's grid equal):

| Way | CPU-s | Over the grid at once | Of that: the grid-wide pass in files | The windows' margins | Running side by side | CPU-s a window megapixel |
| --- | --- | --- | --- | --- | --- | --- |
| The grid at once | 44.5 | | | | | |
| 3 802 px on 1 | 53.2 | +8.7 | 6.2 | +2.5 | +0.0 | 0.209 |
| 5 070 px on 3 | 58.2 | +13.7 | 6.2 | +1.2 | +6.3 | 0.245 |
| 3 802 px on 3 | 58.7 | +14.2 | 6.2 | +2.5 | +5.5 | 0.233 |
| 3 802 px on 4 | 62.8 | +18.4 | 6.2 | +2.5 | +9.7 | 0.252 |
| 3 802 px on 7 (the rule's pick; the mean of two runs, 84.0 and 75.3 CPU-s) | 79.6 | +35.2 | 6.2 | +2.5 | +26.5 | 0.326 |

Nearly all of the blocks' own threads' CPU-seconds are in computing the answers (75.9 of 77.6 and 68.0 of 68.9 CPU-s
in the two runs at 7 workers).

**A split on 3 workers, tried and not built.** The box forced to blocks of 5 070 px on 3 workers (the rule's own pick
for a search of 3 workers, computed) in the measuring harness, the image unchanged; one pair, three turns, 2026-12-12,
results equal: the steep square 151.60 s (151.60, 147.28, 151.90), its anchors and pair search 106.33, 104.81 and
105.58 s, the box 94.45 s, its access stage 31.60 s, both searches summed 246.05 s, until both are done 159.95 s.
The reading depends on the reference:
- Against the turns of the same day (the second batch): the steep square 6.68 s faster than with the rule's pick
  (151.60 against 158.28 s, beyond both spreads, 4.62 and 5.09 s; every turn of the split faster than every turn
  with the pick that day), and 1.75 s over the turns without (149.85 s, inside their spread of 6.37 s); its anchors
  and pair search +1.52 s over the turns without (105.58 against 104.06 s, spread 1.09 s): slower beyond that spread.
- Against all the turns: its anchors and pair search +0.99 s over the seven without (104.59 s, spread 1.31 s): no
  change; the steep square -3.74 s against the six with the rule's pick (155.34 s), inside the spread of 4.62 s.

The box alone on that split (three runs, the example share): 76.30 s whole and 25.43 s its access stage, against
87.87 and 39.75 s at once and 69.00 and 19.41 s with the rule's pick. The first of the three turns in the pair ran
while a sub-second command of the measuring session ran beside it; its figure is in line with the third's.

**Looked at and not built:** a search that takes fewer workers only when another search computes. It would need to
know of the other job when its access stage starts (the compute phase is told nothing of other jobs today), it would
be blind to a job that starts later, and a search's seconds would follow the queue.

**Not measured** in the pair: real cores instead of a quota of 7 CPUs (the container is limited to 7 CPUs by a quota
on the development PC, which has more cores); whether the slower anchors beside 7 workers come from memory, the cache
or the clock frequency; other pairs; other splits in the pair.

**The user's word**, 2026-12-12: first "Find the cause first", then, with the cause and the second batch, "In as
built (Recommended)" (its option: "[This build] goes in with the rule's pick (7 workers here). [...] No change of
logic. [...]"). The options "At most 3 workers, always" and "Fewer only beside a search" were not chosen.

Since the budget's values of 2026-12-13 the job queue of docs/deployment.md's example worker starts these two pairs
together (computed with `search.compute_room`, `Limits.reservation` and the queue's condition): the slots' room is
18.06 GB and a computing search reserves 3.0 GB plus 45 B a pixel of its grid; the 167 Mpx box reserves 10.52 GB,
the coast of Gozo 8.67 GB, the steep square 5.65 GB; the box beside the steep square needs 16.17 GB and the coast
beside itself 17.34 GB, both within the room, so the second starts beside the first; the 167 Mpx box beside itself
needs 21.04 GB, and the second waits. So the rows of "Two searches at once" above describe pairs the queue now
allows. Until then (1.0 GB plus 125 B a pixel) it started neither pair together: the box reserved 21.88 GB, the
coast 16.76 GB, the steep square 8.36 GB; the box beside the steep square needed 30.24 GB and the coast beside
itself 33.51 GB.

**Computed at the example share** (the corrected rule against today's): of 900 picks (90 grids of 1 to 190 Mpx,
float and whole metres, at 1, 2, 4, 7 and 23 workers) 154 change, all on whole-metre grids made at once today: 68
of 90 at 4 workers, 55 at 7, 31 at 23, none at 1 or 2 on these 90 grids (none of them twice as long as wide, nor
56 km long or more: the long grids below); no float grid's pick changes and no pick from memory is replaced (the
first form replaced 72 there, 10 of them on float heights). The grid at once fits there up to 180.6 Mpx; at 7
workers every coast box of 158 to 180 Mpx that is made at once today takes blocks in files on 6 or 7 workers (the
largest count, 8.92 GB, a box of 174.2 Mpx in blocks of 3 960 px on 7); at 2 workers these coast boxes stay at once.

**Long grids at 2 workers, computed at the example share** (351 868 cases on grids made at once today: shorter edge
200 to 10 000 px, longer edge 5 to 200 km, at 0.5, 1, 2, 5, 10 and 20 m, at 1 to 8, 12, 16 and 23 workers, whole
metres and float). At a search of 2 workers the rule takes 2 blocks in files, one a worker (10 722 picks), only on
whole-metre grids that are twice as long as wide or more and whose longer edge is about 25 km or more (the first of
the cases' 1 km steps where it does: 25 km at 0.5 and 1 m, 26 km at 2 and 5 m, 28 km at 10 m, 31 km at 20 m), and on
those up to about 160 Mpx at that share (the largest such pick 161.7 Mpx); larger, the two blocks' windows, of
about half the grid each, count over the share, and the grid stays at once up to the edge of 180.6 Mpx or, on some
74 km long or more, takes 4 blocks on 2 workers. Besides the picks of 2 blocks: 175 picks of 4 blocks on 2 workers
(those just named among them), on grids whose longer edge is 56 km or more, some of them square. All predicted
0.779 to 0.800 of the grid at once. None of these on float heights; none at 1 worker.

**Picks of one block a worker, computed at the example share** (the code review's question: the prediction runs low
for that split): of the 154 picks of those 90 grids that replace the grid at once by blocks in files, 58 take as
many blocks as workers or fewer (17 at 4 workers, 35 at 7, 6 at 23) and 96 more blocks than workers. Of the first,
one grid's pick is predicted above 1/1.28 = 0.781 (the worst measured of that split, a timing from memory; in files
1.25) at each of 4, 7 and 23 workers (a whole-metre square of 10 Mpx in files of 1 581 px on 4, predicted 0.787: at
the worst measured bias about as fast as the grid at once), none above 1/1.13 = 0.885; of the others none above
1/1.19 = 0.840. Measured, the worst pick of that kind: the Gozo 1 m square in files of 1 801 px on 4, 0.935
(Windows) and 0.914 (the image) of the grid at once in the stage alone (at 5 and 7 workers 0.93 to 0.94 on both
systems); no pick of the rule was measured slower than the grid at once. On the long grids above, picks of one block
a worker predicted up to the margin (0.800) occur at 2 workers: at the worst measured bias of that split 0.800 x
1.28 = 1.024 of the grid at once in the stage, in files 0.800 x 1.25 = 1.00. Over all the cases they occur at higher
counts too: 36 317 of the 48 046 picks of blocks in files take as many blocks as workers or fewer, some predicted up
to 0.800 (6 blocks on 6 workers at 5 m on a grid of 650 by 1 200 px, predicted 0.7999). Only the two below, at 2
workers, were measured.

**Two long grids measured at 2 workers** (exclusive lane, 2026-12-12; the docs' example share): whole searches as the
public worker's compute phase plans them (the web form's Basic search with the goal "best") at 2 threads, alone, the
search code before the settings build (ed2b8487) against the corrected rule (126a01f3), three runs a side
alternating after one warm run a side, medians without -> with and the spread of the runs without:

| Case (the rule's way at 2 workers) | Windows: whole search, s | Windows: access stage, s | Image: whole search, s | Image: access stage, s |
| --- | --- | --- | --- | --- |
| The coast within 35.80, 14.32, 36.09, 14.43 at 2 m (`--area coast --buffer 100 --within 35.80,14.32,36.09,14.43 --resolution 2`: Malta's west coast, Comino, the east end of Gozo; its grid 12 858 by 5 258 px, 67.6 Mpx; blocks of 6 429 px in files on 2, predicted 0.799) | 36.17 -> 33.05 (-8.6 %; 0.52): pass | 12.98 -> 10.37 (-20.1 %; 0.15): pass | 36.47 -> 31.98 (-12.3 %; 1.99): pass | 13.03 -> 10.33 (-20.7 %; 0.73): pass |
| The strip: a rectangle of 0.6 by 27.7 km at 1 m drawn north to south inside the same box (14.340 to 14.3467 E, 35.82 to 36.07 N; the whole rectangle is the area, not the coast band; its grid 28 334 by 1 392 px, 39.4 Mpx; blocks of 14 167 px on 2, predicted 0.797) | 24.28 -> 21.95 (-9.6 %; 0.25): pass | 9.90 -> 7.81 (-21.2 %; 0.06): pass | not run | not run |

- Measured, seconds of this PC's processes; equal results in every run (CSV sha256, both arrow files' columns, the
  access grid inside the area); every run without the rule made the grid at once.
- In the stage the measured ratio is the predicted one (on Windows the coast 0.799 measured, 0.799 predicted, the
  strip 0.789 and 0.797; the coast in the image 0.793): the prediction did not run low on these two.

**Not measured:** a whole search of the 112 Mpx float grid (above); the picks at more than 7 workers; the corrected
rule's picks at the at-once weights not chosen (computed above); the other coast boxes of 158 to 180 Mpx at the
example share (computed; the one with the largest count, 174.2 Mpx, not run); two searches at once on the server;
the strip in the image; the other long grids; picks of one block a worker at the margin at 3 workers or more on the
computed cases; the box beside the steep square on real cores instead of a quota of 7 CPUs, in other pairs and on
other splits; whether the steep square's slower anchors beside 7 workers come from memory, the cache or the clock
frequency.

## The memory constant (2026-11-15, tag `history/memory-constant`)

The line-volume work's part 5.1 (docs/line-volume/spec-search.md). `search.LINE_BYTES` went from 450 to 900 B a line
(the user's choice "a", 2026-11-15). It is the per-line term of `memory_needed`: the memory check of a compute slot
(`_check_lines`, `_early_check`, `_estimate_check`), `memory_warning` at the worker's start, and the "fits" counts of
their texts. No result changes.

Measured again on 2026-12-09, after the text files and with the sectors' clustering in place: 361 to 383 B a line
without the square rule, 590 and 870 B a kept line with it on Windows (541 and 546 outside Ward's clustering), 835 B
in a Linux container of the worker's shape, and by the reading of 2026-12-06 up to 979 B there; the constant went
to 1 000 B, the user's choice of 2026-12-09 ("The public site's `lines_max`", where the public line limit went from
1.5 to 3 million). The tables below are of 2026-11-15, the constant then 900 B and the public limit 1.5 M.

### How it was measured
- **Machine and lock:** this PC (Windows, 24 logical cores), under `tools/test_lock.py run --exclusive`, one search
  at a time, the code of `main` 47c5fa7 (the Arrow store written) and, for the store's share, 47c5fa7~1.
- **Shape of a slot:** `tools/perf_profile.py --cores 7` (the VPS worker's CPUs, so saving takes 4 children) and
  `--memory 4947666090` (a compute slot of three in 17 GiB free: the areas' tiles of a slot). The square rule's runs
  marked "w" were planned as the web worker plans them (the public limits and that budget: the early check and the
  2 % sample run). Every run was one grid.
- **What was sampled:** the process tree every 0.2 s (the search's process and saving's children): the working sets
  (rss), the unique sets (USS: the pages no other process maps), and the folder `saving.hand_over` writes. Hooks in
  the search's process recorded the stages, `saving.save`, `linestore.write` and the square rule's
  `BestPerSquarePair.counts()` (`peak_rows`). The tool: `tools/perf_slot_memory.py` (one search a run;
  `uv run tools/perf_slot_memory.py --out <folder> --name <name> --cores 7 --memory 4947666090 --uss [--worker]
  --remove-run -- <findaline.py options, with --data-dir>`; its `uss_plus_handover_mb` is the measure below: the
  larger of its value at the working sets' peak and its largest over the run, which in the runs below differ by at
  most 4 MiB; the tool's own run of KOB C2 gave 668 MiB against the scripts' 665). The batches, the cases and the tables are in the task's private folder (`F7\p2`): 35 measured
  searches (and 6 dry runs before them, on the shared lane), 0.7-3.5 million lines; P4's nine case × configuration
  pairs (round 1) again, and four goals with the square rule (M1's cases).
- Windows' numbers: a container on Linux was not measured. MB, MiB and B a line below are of 2^20 bytes.
- Two pieces of `.claude/rules/search-pipeline.md`'s bullet on `search.LINE_BYTES`, moved here word for word on
  2026-12-04 (the rule keeps what a change must do, this section what was measured). After "(`tools/perf_slot_memory.py`'s
  `peak_tree_uss_mb`": "; until store wave 4
  saving's children shared hand-over files, added once: `uss_plus_handover_mb`, which records made before carry".
  After "docs/performance.md "The memory constant"": "(2026-11-15: 440 B a line without the square rule, 649-762 B a kept line
  with it, so 900 B, the peak then at step 5's children; without them it can only be lower: kept until measured again;
  measured with `tools/perf_slot_memory.py --cores 7 --memory <a slot's bytes> --uss`, full searches of 0.7-3.5
  million lines; Windows, a tiled join not measured again)".

### What the peak is
Every search of a million lines or more peaks in step 5, while saving's children write the text files. The children
memory-map the same hand-over files (every column of the lines, the groups, the profiles' arrays: about 220 B a line,
250-275 B a kept line with the square rule), so the working sets summed count those pages once per child: the
children's working sets grow 841 B a line while their private bytes stay flat (+2 B a line). A container on Linux
should charge such a shared page once (inferred, not measured). So the constant counts the unique sets plus the
hand-over files once. The machine's used memory rose more: on MGp C4 (the run with `typeperf`) by 4 509 MiB, of which
the modified page list (the text files written and not yet on disk) 2 518 MiB; the rest, 1 991 MiB, near the unique
sets plus the hand-over, 1 863 MiB.

| Measure (without the square rule, 47c5fa7) | Fit over 0.7-3.5 M lines |
|---|---|
| Working sets summed (part P4's measure; P4 before the store: 558 MiB + 1 082 B) | 595 MiB + 1 063 B a line (9 runs, residuals −45 to +59 MiB; repeats within 4 %) |
| Unique sets (USS) at their own peak | 314 MiB + 304 B a line (7 runs; MGp C4's peak is the store's write; without its two runs 360 + 263) |
| USS + the hand-over files once, at the working sets' peak | 399 MiB + 440 B a line (the same 7 runs) |

The slope between two runs (USS + hand-over), on one grid or across the range:

| From | To | Lines | B a line | Working sets' slope |
|---|---|---|---:|---:|
| KOB C2 | MGp C4 (no rule) | 0.70 → 3.53 M | 445 | 1 069 |
| BAH C2 | BAH C3 (no rule) | 1.68 → 2.84 M | 470 | 1 098 |
| STR C1 | MG0 C1 (no rule) | 0.73 → 1.53 M | 438 | 991 |
| STR 'Long lines' | STR 'Everything' (square rule 5) | 0.83 → 1.71 M kept | 649 | 1 216 |
| SCH 'Long lines' | SCH 'Everything' (square rule 5) | 0.83 → 1.24 M kept | 762 | 1 392 |

A kept line costs more than a plain one: its hand-over is larger and, the kept lines being spread out, more of them
are their spot's representative with a profile (an estimate of the cause, not measured apart; the two goals of a pair
differ in their settings too). So 900 B: the largest slope, 762 B, and 18 %.

### The store's share
The same searches before the store (47c5fa7~1) and with it:

| Case | Lines | Working sets' peak before | With the store |
|---|---:|---:|---:|
| KOB C2 | 696 319 | 1 273 MiB | 1 270-1 279 MiB |
| BAH C3 | 2 843 776 | 3 550 MiB | 3 518-3 537 MiB |
| MGp C4 | 3 525 979 | 4 205 MiB | 4 136-4 166 MiB |

`linestore.write` runs after the children, in the search's process alone, and is that process's own highest point now
(MGp C4: 1 518 MiB against step 4's 1 214, +90 B a line; USS 1 369 MiB against 1 129 before the store, +71 B a
line), below step 5's. When the text files end (store wave 4), the children and their hand-over go, and the store's
write becomes the peak: 324 B a line above step 2 there ((1 369 − 278) MiB over 3.53 M lines, MGp C4; an
estimate of that future peak).

### The square rule's step 3
The reducer's rows held in step 3: the step's peak above step 2's, over its `peak_rows`, on runs of 1.05-2.4 million
rows: 181-287 B a row (216 B counted from the dtypes in phase 4). The rows held were 1.105-1.275 times the kept
lines with the early check (the web worker's way) and 1.053-1.133 without it (the command line), so step 3 holds at
most about 370 B a kept line and never sets the peak.

### What it changes
The verdicts of M1's 110 searches with the square rule and P1's 15 reference cases in the target rig without it
(18 GiB worker, 3 compute slots, a slot's budget 4.61 GiB, the public limits; the memory threshold recomputed from
their stored pixels, equal to their stored one at 450 within 0.17 %):

| `LINE_BYTES` | With the public line limit (1.5 M) | Without limits (the memory check alone) | `memory_warning` (1.5 M lines, 64 Mpx, 4.61 GiB) |
|---|---|---|---|
| 450 | – | – | none (3.61 GiB) |
| 900 | no verdict changes (the tightest admitted search, V2 'Best lines', at 3.7 times its lines' threshold) | STR C4 (9.83 M lines) refused, admitted at 450 | none (4.24 GiB) |
| 1 200 | no verdict changes | also MG0 'Everything' (4.65 M kept) and V1 'Everything' | none; from 1 165 B a warning |

By the fit, STR C4 would need about 4.4 GiB (extrapolated beyond the 3.5 M lines measured). The "fits" counts the
refusals and the warning name are half of those at 450. `tools/perf_country.py`'s copy of the constant
(`lines_gb_today`) follows it.

### Not measured
- A container on Linux (whether it charges a shared mapped page once, as inferred above; its page cache, the
  writeback of the text files), the VPS's real slots (4.61 GiB is part E1's estimate).
- A tiled search's held lines and the join of its tiles, a grid near 64 Mpx, searches above 3.5 M lines.
- The fixed part (the process and its imports, about 0.4 GB in the fits) is not in `memory_needed` and
  `slot_memory` does not reserve it (left as it is, the user's choice).
- `tools/perf_lines_memory.py` was not used: it traces the heap of one process, without saving's children, the store
  or the square rule.

### The sectors' term (2026-11-17)
Since step 3a saving clusters a run's spots into sectors (`mapping.view_columns`: Ward's clustering of at most
`mapping.SECTOR_WARD_SPOTS` = 10 000 spots). `LINE_BYTES` does not cover it: about 800 MB at 10 000 spots, measured
on 2026-11-16 (below, "The result view's columns"). `memory_needed` now adds `search.WARD_SPOT_BYTES` (8 B) x
min(lines, `SECTOR_WARD_SPOTS`)², the spots being at most the lines (the user's choice of 2026-11-17). It costs a
search of 10 000 lines or more about 0.75 GiB of its slot. A worker with 18 GiB free at its start, 3 compute and 2
download slots, has slots of 4.94 GiB (all 18 GiB available; the 4.61 GiB of "What it changes" above is part E1's
estimate of a container of 18 GiB less what the worker itself holds at its start, as `search.cgroup_limits` reads
memory.max less memory.current): the largest public search (64 Mpx, 1.5 M lines) needs 4.98 GiB instead of 4.24,
so the worker now warns at its start, and the lines that fit a slot with grids of 64 Mpx fall from 2 339 533 to
1 450 644 (the number the warning names; more lines on such grids are refused for memory). Without lines nothing changes
(the quick lane's reserve, the tiles' side). `search.lines_fitting` is the one inversion of `memory_needed` (the
refusals' and the warning's "fits"); `tools/perf_country.py`'s `lines_gb_today` counts the term too. No new
measurement; no result changes.

**4 B since the clustering in place (2026-12-06, C8 of docs/search-limits/spec.md).** `grouping.ward_linkage` holds
the condensed distances once (below, "The sectors' memory in place"), so `WARD_SPOT_BYTES` is 4: 400 MB at the cap
instead of 800 (the user's choice of 2026-12-06, "4, excess named"). The measured peaks lie a little above 4 B times
the spots squared: 401.1 MB at 10 000 spots (1.1 MB above), 100.3 to 100.4 MB at 5 000 (0.3 to 0.4 MB above), 16.1
MB at 2 000 (0.09 MB above), measured 2026-12-06. The excess is there already with `pdist` alone (its peak at
10 000 spots the same within 0.05 MB as the linkage's and the whole clustering's); it is not placed further. The 8 B
before were exceeded likewise (802.2 MB at 10 000). In the example above (a slot of 4.94 GiB, grids of 64 Mpx) the
lines that fit go from 1 450 644 to 1 895 088 and the largest public search needs about 4.61 GiB: the worker no
longer warns (with 16 GiB free it warns and names 1 099 724). Room for about 0.44 million more lines at 900 B a
line (an estimate: 400 MB over 900 B). Only fewer searches are refused for memory; no limit changes (`lines_max`,
`SECTOR_WARD_SPOTS`); no result changes.

## The result view's columns (2026-11-16, tag `history/view-columns`, step 3a)

`mapping.view_columns` computes a new run's `spot`, `top`, `by_spot` and the head's `sectors`, `box`, `lengths` at
saving (docs/line-volume/spec-store.md 1.3); `linestore.write` stores them. No result changes.

### How it was measured
Indicative unless marked: the shared or heavy lane of `tools/test_lock.py`, one process per case, this PC (Windows).
A case's extra peak is the process's private bytes (and working set: the same within 2 MB) sampled every 5 ms during
the call, less their value just before it. Made-up tables: lines on a made-up coast 40 km long, spots spread along it
(the task's `view_scale.py`, in its private folder `V1\`, with `scale.jsonl`, `cap.jsonl`, `options_real.jsonl`,
`row_order.jsonl`). Real tables: P1's saved runs in the target rig without the square rule, read from their `lines.js`.

### The sectors' memory: Ward's clustering by the square of the spots
scipy's `linkage(method="ward")` holds the condensed distances of every pair of spots and a copy: about 16 B a pair.
At 1.5 M made-up lines, as specified (every spot clustered):

| Spots | Seconds | Extra peak |
|---:|---:|---:|
| 2 000 | 0.99 | 161 MB (the part without Ward's clustering) |
| 10 000 | 1.83 | 800 MB |
| 15 000 | 2.62 | 1 753 MB |
| 200 000 | not run | about 300 GB (8 B × n² × 2, extrapolated) |

The spots of the reference cases: P1's BAH (target rig, no rule) 661, KOB 812, MGp 812, GZp 470, BEL 1 480, DOL
3 067; the goal case (the Gozo coast, the square rule at 5) 8 269 (spec.md). Any `--group-distance` above 0 is
accepted, so spots may come near the lines.

### The options measured (1.5 M made-up lines in 200 000 spots) and the user's choice
| Option | Seconds | Extra peak | Agreement with Ward on real spots (KOB, BEL, DOL, forced below their spots) |
|---|---:|---:|---|
| sample: Ward of 8 000 spots taken evenly, every spot to the nearest cluster's mean | 1.45 | 533 MB | 85.2 %, 81.6 %, 98.8 % |
| cells: Ward of the means of coarse 4-D cells (400 m, 4 315 cells) | 1.73 | 194 MB | 65.5 %, 68.9 %, 89.1 % |
| k-means (scipy `kmeans2`, k-means++, seed 0), at any size | 1.08 | 175 MB | 76.1 %, 86.4 %, 82.1 % |

Agreement: the share of spots in the same sector under the best one-to-one matching (caps 300, 500, 500). fastcluster
(Ward in linear memory) has no wheel for Python 3.15 on Windows (1.3.0: up to 3.13). The user chose "Sample"
(2026-11-16): `SECTOR_WARD_SPOTS` spots go into Ward's clustering, every spot of a larger run to the nearest.

### The cap `SECTOR_WARD_SPOTS` (1.5 M made-up lines; the largest cap whose extra peak stays under 900 MB in both)
| Cap | Above it: 200 000 spots (sampled) | At it: the cap's spots (exact Ward) |
|---:|---|---|
| 8 500 | 1.47 s, 596 MB | 1.24 s, 588 MB |
| 9 000 | 1.59 s, 663 MB | 1.30 s, 655 MB |
| 10 000 | 1.66 s, 808 MB | 1.36 s, 800 MB |

So 10 000: the goal case's 8 269 spots stay as specified.

### The sectors' memory in place (2026-12-06, C8 of docs/search-limits/spec.md)
`grouping.ward_linkage` replaces SciPy's `linkage(points, method="ward")` in `_ward_sectors`: SciPy's `pdist`, then
a numba copy of SciPy 1.18.1's nearest-neighbour chain for Ward run in place on the condensed distances (SciPy's runs
on a copy), SciPy's stable sort and labelling; `fcluster` stays SciPy's. The linkage is SciPy's bit for bit
(`tests/test_view_columns.py`; 119 of 119 sets of the evaluation, on Windows and in the repository's Docker image),
and the store's `spot`, `top`, `by_spot` and the head's `sectors` are the same bytes. Whole `_ward_sectors` on made-up
ends (a coast of 40 km on whole metres), one process per row, three rows each, the extra peak as above (the OS's peak
private bytes after the call less the private bytes before it; memory does not follow the lane); seconds on the
shared lane, indicative:

| Spots | SciPy's linkage: extra peak | In place: extra peak | 4 B × spots² | SciPy's: seconds | In place: seconds |
|---:|---:|---:|---:|---|---|
| 2 000 | 32.1 MB | 16.1 MB | 16.0 MB | 0.031-0.035 | 0.022-0.024 |
| 5 000 | 200.5 MB | 100.3-100.4 MB | 100.0 MB | 0.24-0.25 | 0.19-0.20 |
| 10 000 | 802.2 MB | 401.1 MB | 400.0 MB | 1.19-1.25 | 0.96-0.99 |

The first call of a process with numba's cache empty compiles the kernels: 2.27 s against 1.41 s with the cache
warm (10 000 ends; indicative). The worker's warm-up compiles them (`warmup._sectors`). The seconds above leave out
a process's first call (a call on 200 ends before each row): with the cache warm it loads the kernels from it, 0.30
to 0.34 s against SciPy's 0.17 to 0.20 s at 71 spots and 0.32 to 0.37 s against 0.21 to 0.24 s at 2 000 (three
processes each, `grouping` imported first as a search has it; shared lane, indicative). The cap stays: in place,
60 000 spots would still take about 15 GB (an estimate).

#### Step by step (exclusive lane, 2026-12-06)
Whole searches with numba's cache warm, the base `main` 813d2b9b against the build, pairs in both orders: six pairs
for the circle and the coast, three for the steep square. Medians without -> with, and the spread of the unchanged
runs:

| Case | Whole search, s | Step 5, s | `view_columns`, s |
| --- | --- | --- | --- |
| The 1 km circle (71 spots) | 9.54 -> 9.55 (0.12) | 4.41 -> 4.43 (0.07) | 0.0353 -> 0.0511 (0.0057): **+0.016** |
| The coast | 83.98 -> 80.59 (18.73) | 0.4060 -> 0.3965 (0.0340) | 0.1977 -> 0.1900 (0.0194) |
| The steep 50 km² square | 127.54 -> 126.96 (0.90) | 1.90 -> 1.74 (0.02; -8.4 %) | 1.37 -> 1.21 (0.01; -11.8 %) |

A small search's clustering takes 0.016 s longer, above the spread; its whole search and step 5 stay inside it.
The cause as attributed: a process's first call loads the kernels from numba's cache (above); that cause was not
measured apart on the exclusive lane. The steep square's clustering is shorter (-11.8 %, above the spread); the
coast's changes inside its spread. The user accepted the 0.016 s. In the
first three pairs four rows of stages the build does not touch read above the spread (the circle's step 2 2.20 ->
2.22 s, finding anchors 0.0210 -> 0.0220 s, anchor prominence and drop 0.6010 -> 0.6150 s; the coast's time outside
the steps 0.565 -> 0.635 s); over six pairs none does (2.20 -> 2.21 s, 0.0210 -> 0.0215 s, 0.6010 -> 0.6020 s,
0.5675 -> 0.5815 s).

### The store's bytes and seconds (no profiles in these stores)
| Table | Lines | `view_columns` | `write` without / with | `lines.arrow` raw without → with | gzip level 5 without → with |
|---|---:|---:|---|---|---|
| KOB (target rig) | 605 729 | 0.34 s | 0.35 / 0.34 s | 62.4 → 67.8 MB | 29.2 → 31.9 MB |
| BAH (target rig) | 2 010 351 | 1.10 s | 1.23 / 1.25 s | 205.1 → 223.2 MB (+9.0 B a line) | 88.3 → 97.8 MB (+4.7 B a line) |

`top` on that BAH table: 1 418 889 of 2 010 351 lines (70.6 %). On BAH in the target rig with the square rule at 5
(43 127 kept lines, 607 spots): 37 162 (86.2 %), equal to `tools/prune_study.py`'s `higher_wins` on the run's own
table (0 lines differ).

### Saving and the process tree, before and after (exclusive)
`tools/perf_slot_memory.py --cores 7 --memory 4947666090 --uss`, one search at a time under `--exclusive`, `main`
ee67bd1 against the branch (its tool hooks `mapping.view_columns`), both in the target rig with `--same-line-square
5`. Saving: from step 5's first event to the search's end.

| Case (kept lines, spots) | Saving before → after | `view_columns` | `linestore.write` | Tree's peak RSS (where) | USS + hand-over, the `LINE_BYTES` measure (where) |
|---|---|---:|---:|---|---|
| BAH (43 127, 607) | 2.24 → 3.32 s | 0.42 s | 0.03 s | 489 → 457 MB (step 3) | 358 → 337 MB (steps 2-3) |
| the Gozo coast (503 651, 8 269) | 5.04 → 5.88 s | 0.95 s | 0.39 → 0.40 s | 2 928 → 2 932 MB (step 1) | 943 → 1 070 MB (step 2 → `view_columns`) |

On the Gozo coast `view_columns` is now the highest point of the unique sets: while it runs the search's process
holds 1 157 MB (working set) and the tree 1 070 MB of USS, against 663 and 583 MB during `linestore.write` (+494 and
+487 MB); Ward's clustering of its 8 269 spots alone needs about
8 B × 8 269² = 547 MB. The tree's peak (step 1's grids) does not move. `memory_needed` counts 900 B a line and no
term for it: a term of 8 B × min(lines, `SECTOR_WARD_SPOTS`)² (at most 0.8 GB) would cover it (proposed here; added
on 2026-11-17: "The memory constant", "The sectors' term").

Many spots on small grids (heavy lane, indicative): BAH with the rule and `--group-distance 3` (43 127 lines, 19 209
spots, 6.77 Mpx), main against the branch: the tree's peak 1 158 → 1 618 MiB RSS and 1 107 → 1 526 MiB USS, moved from
`linestore.write` to `view_columns`. `memory_needed` gives 360 MiB (769 with the 0.4 GiB left out); main already passes
it (the 19 209 representatives' profiles are not counted); with the proposed term 1 532 MiB, just above the USS.

### The input's row order (spec-store.md 1.10's open check)
On KOB and BAH (above), the same lines in a random order and in the order of `by_spot`: the same groups and
representatives, but `lines.csv` not byte for byte (KOB 2 and 4 rows, BAH 66 767 and 63 094; equal when sorted).
Inside a group, members tied in clearance and length keep the input's order. So the rows stay in the search's order
and `by_spot` is stored.

## The check of cached tiles (2026-11-18, tag `history/cached-check-speed`)

A pass of `tools/area_download.py` lists the tiles under its outline and asks the cache about every one before it
downloads anything, and at its end asks about them again to delete older surveys. On Utah's download (207 897 tiles
of the 3DEP 1 m DEM, 202 444 files in 2 200 folders on a network share, the index on a local disk) the time from a
pass's start to its first tile grew with the tiles already cached: 15 min with nothing cached, 25 min with 49 092
tiles, 73 min with 199 466 (2026-11-06 and 2026-11-10, two other downloads writing to the same share; from the log
and the history), and a pass pays it at every restart. The user: the whole USA as one download "takes very long
time - both in total download time as well as listing files to download".

### How it was measured
`tools/perf_cached_check.py utah --state-dir <state> --data-dir <data> --work <scratch>` on the finished download:
each step of a pass's questions apart, nothing downloaded, nothing deleted (the prune with `cache.forget` replaced
by a counter). The share idle, the PC otherwise as noted; the outputs in the session's private folder
(`local/area-split-2026-11-18/cached-check/`).

### Step by step
| Step, Utah's 207 897 tiles | Seconds | ms a tile | Lock |
| --- | --- | --- | --- |
| The plan of the search over the outline | 0.4-1.1 | | |
| `layer.tiles`: the blocks from the 430 cached index answers | 7.0-9.6 | 0.04 | |
| The tiles' paths | 0.3-0.4 | 0.002 | |
| The files, `os.path.exists` of each (as `cache._state` asked) | 463 | 2.2 | shared |
| The files, one `os.scandir` per folder: the same answers | 38 | 0.18 | shared |
| The index rows, one SELECT a tile (as `cache._state` asks) | 3.6 | 0.017 | shared |
| The index rows, one SELECT for the folder: the same answers | 1.5 | 0.007 | shared |
| **`layer.to_download` file by file** (every search; a pass until this change, twice) | **390** | 1.9 | exclusive |
| **`layer.to_download` by folder** (a pass since) | **51** | 0.25 | exclusive, run first: the share cold |
| **The prune before** (`os.path.exists` a block, a listing of its folder a cached block) | **317** | 1.5 | shared |
| The prune with one listing per folder for the others, a second for the files | 93 | 0.45 | shared, a full pytest beside it |
| **The prune with one listing per folder for both** | **55** | 0.26 | shared |

On a local SSD none of it matters: the 228 tiles of the District of Columbia took 0.014 ms a file one by one and 0.012 ms by folder (the scratch download of the real check).

### What it means
- Nearly all of the time is the question "is the file there" asked of the share once a tile: about 2 ms each on an
  idle share, 10 ms and more while downloads write to it (the 73 min of 2026-11-10 are two checks of about 36 min).
  The index rows, the listing of the tiles and the plan are seconds.
- A pass asked twice before its first tile (`run_pass` for its counts, then `download_layers`) and a third time at
  its end (the prune): on the idle share 2 x 390 + 317 s, 18 min a pass of Utah that had nothing to download.

### What was built (the user's choices of 2026-11-18)
- **For the downloads only**: a pass asks about the files by folder (`sources.layer.EXISTING` set to
  `versions.existing` by `area_download.run_pass`, `cache.due_many(exists=)`: one listing of a folder from
  `LISTING_FROM` 64 of its paths; a folder with fewer of the area's tiles is still asked file by file, which is
  the 51 s against the 38 s of listings alone) and the source's own layers once (`download_layers(listed=)` takes
  the answers `run_pass` got a moment before; a stand-in's layers, downloaded hours later, ask again). Utah's time
  to the first tile, with everything cached: 2 x 390 s → 51 s. A search, the web worker and the country prefetch ask
  as before: `EXISTING` is None there (the answers are the same either way,
  `tests/test_units.py::test_cache_due_many_answers_as_due`). Making it every search's is in the roadmap ("To
  check"), to be measured first.
- A whole area's folders are listed up to a minute before a file's turn in the index: a file listed and deleted
  meanwhile by another process, with no row, is to be downloaded (file by file that gap was microseconds; the
  code review of 2026-11-18, `test_cache_due_many_takes_the_callers_word_for_the_files`); one with a row counts
  as there until the next pass.
- **For every caller**: `ComposedBlocks.prune` lists each folder once for all its blocks and both of its questions
  (the files it finds and their order as before: `tests/test_parts.py::test_composed_prune_lists_a_folder_once`,
  against the code of before; R22-R24 and R1-R5 unchanged, R13 skipped on this PC that day: the Slovak mirror
  folder lacked its 1 m tiles). `NewestPerSheet.prune` was done the same way on 2026-11-07.
- Not changed: what a pass downloads, and how fast (the connections of a host decide); the tiles, the index and
  every result.

### A whole pass, timed (Utah, 2026-11-18, the code of `main` 5303d901)
Started from the window's worktree on the finished download (207 897 tiles of the 1 m DEM cached, on the share),
nothing else downloading there: 64 s from the pass's start to the end of its check (its first history row; the
1 m layer's 207 897 tiles found cached, the 10 m stand-in's 2 385 blocks listed), against the 73 min of the same
step on 2026-11-10; the whole pass 28 min 24 s, of which 25 min 27 s the stand-in.

### The groups of a layer on a grid of degrees (found in that pass)
The stand-in, 3DEP's 1/3 arc-second DEM, came as one task: 2 385 blocks of 0.1 degree, 3 550 MB in 25 min 27 s
(2.3 MB/s) on one connection, the pass holding 12.7 GB and writing nothing until all of it had arrived (the window
showed "99 %, 0.0 MB/s"). `area_download._group_m` gives that layer groups of 100 km (10 km of 1 m data in pixels),
and `sources.layer._tasks` laid the 100 000 on the layer's own grid, which is EPSG:4269: as degrees, so every block
of a state lay in one square. A state three times Utah's size would have passed the pass's memory budget and
restarted without end. Since tag `history/download-groups` the metres are converted to the grid's unit
(`sources.layer.crs_length`: degrees of latitude for a geographic CRS): groups of 0.9 degrees, 81 blocks at most.

| The 10 m DEM of a state, by a pass of `tools/area_download.py` | Blocks | MB | Time | MB/s | Memory, peak | Tasks |
| --- | --- | --- | --- | --- | --- | --- |
| Utah, before: one group | 2 385 | 3 550 | 25 min 27 s | 2.3 | 12.7 GB | 1 |
| Vermont, after (a scratch folder on the local disk; the pass of `usgs10m` alone) | 334 | 493 | 1 min 35 s | 5.2 | 3.2 GB (sampled every 5 s) | at most 12 (the squares of 0.9 degrees over the state's box) |

Vermont's blocks came in steps (12, 87, 97, 256, 334 of 334). The two rows are different states on different disks:
they show the mechanism, not a speed-up factor. The country prefetch's groups of 10 km are a block or two on that
grid, as before in effect (one block is 0.1 degree, about 11 km).

## The result view on a phone: a step through a spot's lines, and scrolling (2026-11-22, line volume round 6, gate 2)

The user's iPhone found stepping through and scrolling a big spot's lines laggy (Gozo's spot 1.409: "like 1-3 fps")
where today's page was fluid. Measured on a copy of the Gozo coast's run (717 044 lines; spot 1.409 with 79 lines, 67
passing), served by the local app on loopback; medians of 15 to 20 steps, timed in the page from the press of "Next
line" to the frame drawn ("painted") and two frames more ("settled"), in ms. The lock mode was not recorded, so the
numbers are indicative; headless WebKit on Windows draws in software and swings with the PC's load.

### Step by step

| Page | Browser | Painted | Settled | Map draws a step |
| --- | --- | --- | --- | --- |
| today's page, the same 79-line spot | Edge desktop | 181 | 209 | – |
| today's page | Edge at the iPhone's size | 198 | 270 | – |
| today's page | WebKit iPhone 13 | 181 | 246 | – |
| the view, before (d45d8ace, tag history/view-3c) | Edge desktop | 16.4 | 47.8 | 2.1 (1.3 ms) |
| the view, before | Edge at the iPhone's size | 28.4 | 48.0 | 2.1 |
| the view, before | WebKit iPhone 13 | 23.5 | 113 | 2.1 (2.6 ms) |
| the view, after (`SpotMap.hoverAt` draws nothing for the point already shown) | Edge desktop | 16.4 | 47.5 | 1.0 (0.9 ms) |
| the view, after | Edge at the iPhone's size | 22.9 | 47.9 | 1.0 |
| the view, after | WebKit iPhone 13 | 28.0 | 104 | 1.0 (1.9 ms) |
| the view, after | Edge at the iPhone's size, the CPU slowed 4 times | 163 | 262 | 1.0 (6.2 ms, 8.9 for two before) |

A step's script is 2-3 ms; the rest is the browser's own work at the phone's size (a trace at 1x: 27 ms of the main
thread a step, PrePaint 10 of it, walking 6 881 elements and 462 icons, mostly the list's rows; slowed 4 times,
PrePaint 115 of 260 ms). The fix halves the draws, not the frames. What a phone feels over a slow link is most likely
the profile's round trip a step (`/api/profile`; this run keeps profiles only for each spot's first line): the
roadmap's "Profiles asked ahead" (`tests/test_view_gate2.py::test_a_step_draws_the_map_once` counts, never a clock).

### Scrolling

The finding was the scrolling, not the stepping (the user). With 1.409 selected the phone's sheet holds a body of
22 606 px: the tree opens its pages down to the selected row, 420 rows (7 271 elements, 617 icons); today's page's
sheet holds 30 726 elements. In Chromium both scroll at 60 fps with under 1 ms of main-thread work a frame, and
nothing of ours runs a scroll event. The user's variants on the phone named the cause: rows positioned
(`position: relative`) holding absolute hidden names (`u-sr`, about four a row) made iOS WebKit scroll the sheet on
its main thread; a layer of the scroller's own (`will-change: transform`) puts it back on WebKit's scrolling thread
(fluid on the phone; `.claude/rules/viewer.md`, "Scrollers of many rows on iOS"). The rows stayed positioned: their
hidden names hanging off the resizing sheet body cost every frame of a sheet's move (headless WebKit with the
iPhone's profile, a frame with a new sheet height: 76-77 ms against 62-66 ms with the names on their rows or
hidden). The sheet's move with a long list stays jerky: docs/known-bugs.md.

## A stack's member masks in step 1 (2026-11-30 and 12-01, tag `history/usa-opr-stack`)

Since wave B-2 of the OPR task `usa`'s terrain is a stack of two members (sources/layers/stack.py), and step 1 of a
run's search writes one grid more per lower member that gave pixels: `nmt.member<k>.npy`, bool, 1 byte per pixel,
memory-mapped, written with the mosaic and read by `sources.filling.terrain_origins`. The disk's budget counts it
(`search.work_bytes`). What it costs in memory was measured after the squash (the user: "Measure it after main").

### How it was measured

`tools/perf_slot_memory.py --cores 7 --uss --remove-run`, one search at a time under the exclusive lock, on cached
data: the Oregon cove (`--lat 44.767488 --lon -124.070346 --radius 3000`, a single grid of 43.6 Mpx at 1 m, not in
strips), twice as `usa_opr` (the OPR layer alone: no stack, no mask) and twice as `usa` (the stack: the 1 m DEM has
no tile there, OPR gives 16.3 % of the land and the mask is written, the 1/3" DEM fills the rest). Three runs on
7ad0c694, the second `usa` run a day later on 94ccb1a4 (between them only the web app and its settings changed).
All four found 25 309 lines in 202 spots with the same terrain shares. The tool's MB is 2^20 bytes. Two samplers,
neither a true peak: the tool's, from outside, of the process tree every 0.2 s (working set, unique set, private
bytes: "outside"), and a thread of the search's own process every 0.1 s (its working set per stage, `<name>-stages.csv`:
"inside"), which gets no turn while a call holds the interpreter's lock (at step 2's peak it reads 810 to 813 MB
where the outside sampler sees 1 335 to 1 419 MB). The comparison is not pure: `usa` also looks for border gaps of
its four neighbours (354 to 488 MB inside, far from any peak).

### Step by step

| Stage | Measure | `usa_opr`, runs 1 and 2 | `usa`, runs 1 and 2 | What it says |
| --- | --- | --- | --- | --- |
| Terrain origins (the mask read whole) | working set, inside | 769, 769 MB | 812, 812 MB | **+43 MB: the mask's resident pages, 1.0 B per pixel**, the same to the MB in both runs and from outside (774, 774 against 816, 817 MB); file-backed (the unique set there: 457, 457 against 457, 458 MB) |
| Stitching terrain (the mask written) | working set, inside | 318, 321 MB | 360, 360 MB | +40 MB, the same pages |
| Area coverage (the stage after the mosaic) | working set, inside | 319, 197 MB | 501, 528 MB | higher as `usa`, not attributed (from outside none: 378, 202 against 363, 202 MB); under half of step 1's peak |
| Gap filling of the terrain (step 1's peak; 1.3 s) | working set, the higher of the two samplers | 1 312, 1 470 MB | 1 464, 1 384 MB | no surplus: `usa`'s two runs lie under `usa_opr`'s run 2. From outside alone `usa` reads higher in both runs (1 181, 1 260 against 1 464, 1 384 MB), from inside alone it does not (1 312, 1 470 against 1 339, 1 335 MB): a peak of 0.4 s that a sampler meets or misses |
| The same stage | private bytes, outside | 2 561, 2 394 MB | 2 562, 2 512 MB | no surplus |
| Anchor prominence and drop (the search's peak, step 2) | unique set, outside | 1 089, 1 051 MB | 1 093, 1 134 MB | the mask is closed by then; the variants differ by 44 MB in the mean, a variant's own two runs by 38 and 41 MB |
| The same stage | private bytes, outside | 2 658, 2 660 MB | 2 662, 2 661 MB | the stack adds no private memory |

### What it means

- A member mask costs what it is: 1 byte per pixel of resident file pages while it is mapped (a 43.6 Mpx grid: 43 MB),
  in two stages that stand at 360 and 812 MB when step 1's highest sample is 1 312 to 1 470 MB and the search peaks
  in its step 2. It never sets a peak, so `search.PIXEL_BYTES` (50) stays: the highest sampled working set of step 1
  less the start's is 32 B per pixel in both variants (1 470 MB inside less 139 MB as `usa_opr`, 1 464 MB outside
  less 142 MB as `usa`).
- The 44 MB between the variants' unique sets at step 2 is not the mask's cost (the mask is file-backed and closed
  there; `usa`'s own two readings of step 1's unique set differ by 147 MB): it is the size of the measurement's noise.

### Not measured

- Step 1 in strips (`prepare_data(strips=True)`: a tiled area, which the public site runs). Read from the code, not
  measured: the mask is written and read strip by strip there, as the other masks of step 1.
- A place where the 1 m DEM and OPR both give land, and a stack of three members (a mask per lower member).
- Seconds (the walls of these runs, 11.5 to 19.1 s, are not a timing), and Linux.

## The public site's `anchors_max`: 3 to 6 million (2026-11-29, the search limits task)

`anchors_max` (3 000 000 a grid or a tile since 2026-10-28, with no reason written) refused steep ground at 1 m at
any size, within seconds: a square of 50 km² in the Slovak High Tatras holds 4.32 million anchors, 4.27 million of
them in one tile of 47.6 Mpx (8.6 % of the area's pixels at the form's slope of 45°); one tile of a square of
100 km² there holds 9.0 million. The user raised the limit to 6 000 000 on 2026-11-29.

### What was measured with the limit lifted

The square of 50 km², the form's Basic search with the goal "best" (lines of 30 to 300 m, the sag model, the square
rule 5, the access mark), planned as the worker's compute phase with a compute slot's budget of 5.63 GB, 7 threads,
`anchors_max` and `lines_max` lifted to 100 million. This PC: an exclusive run on Windows. The server: one run in a
one-off container of the deployed image beside the idle site, with the worker's memory limit.

| | This PC | The public site's server |
| --- | ---: | ---: |
| The search, s | 160.5 | 856.7 |
| of it step 1, s | 9.3 | 21.8 |
| of it the estimate's pass over the tiles, s | 31.2 | 186.6 |
| of it the anchors of both passes, s | 13.4 | 81.5 |
| of it the access mark, s | 12.0 | 47.0 |
| of it the pairs (step 3), s | 94.4 | 537.7, on 3.9 of the 7 CPUs |
| The search's own memory at most | 3.2 GB (working set) | 3.31 GB (anonymous memory) |
| Kept lines (of 32.7 million found) | 799 408 | 799 408 |

`memory_needed` counts 3.9 GB for this search (its largest tile's pixels, its lines, the sectors' term), so the
server's measured peak (3.31 GB) is covered with 18 % to spare. Six million is the measured tile with a margin. A
formula fitted on runs in a Linux container on this PC (0.9 GB fixed, 17 B a pixel, 400 B an anchor, 600 B a
line, the sectors' term; not built), which counted 1.4 to 2.0 times what the steep runs held, puts the edge of
such a slot at 5.4 to 6.5 million anchors beside 1.5 to 0.8 million lines: a cautious bound, not a measured edge
(a tile of 9.03 million finished under a slot's budget on this PC with 2.03 million lines, over `lines_max`: the
next section).

### What it costs

The anchors' refusal came 12 to 42 s into a search (this PC). Without it, a request on steep ground that keeps too
many lines is refused only at the estimate: the goal "everything" on the same square after 136 to 184 s (14 to 15
million lines estimated), lines up to 2000 m after 376 to 523 s (31 to 33 million); the low ends under other slot
budgets, exclusive, the high ends under the public site's, beside other jobs. On the server the estimate's pass
took 6.0 times this PC's, so such a request holds a compute slot for up to about 14 to 52 minutes before it is
refused (computed; an upper estimate). The 2 % sample computes the free directions twice per anchor (`search._open_anchors` and its
own `find_valid_lines`); a cheaper estimate is the roadmap's open item.

### Not measured

A tile of 5 to 6 million anchors under the public limits on the server (on this PC under a slot's budget: 4.27
million under the public limits, 9.03 million with `anchors_max` and `lines_max` lifted).

## The public site's `area_km2_max`: 50 to 100, then 200 km² (2026-11-30 and 12-14, the search limits task)

`area_km2_max` (50 km² since 2026-10-28, with no reason written) bounds a drawn or named area. The user raised it to
100 on 2026-11-30 and to 200 on 2026-12-14 (below). A circle is one grid of at most `grid_mpx_max`, so `radius_max`
stays at 3500 m (38.5 km²).

### What was measured

Squares of 99.99 km² at 1 m in Slovakia, the form's Basic search with the goal "best", planned and run as the
worker's compute phase with a compute slot's budget of 5.63 GB and 7 threads, on this PC (Windows). The grid has
112.4 Mpx and four tiles, the largest of 47.6 Mpx.

| Ground | Limits | Outcome | Seconds | Anchors, the largest tile | Kept lines | Peak working set |
| --- | --- | --- | ---: | ---: | ---: | ---: |
| High Tatras | `anchors_max` and `lines_max` lifted to 100 million | done | 411.1 (exclusive) | 9.03 million | 2 028 746 | 3.96 GB |
| High Tatras | the public limits (6 million, 100 km²) | refused: too many anchors | 12.5 | 9.03 million | – | 1.8 GB |
| Low Tatras | the public limits | done | 169.8 (beside other jobs) | 2.03 million | 145 396 | 3.94 GB (5.06 GB private) |

The Low Tatras square needs no other limit lifted: before the raise the area alone refused it. On the public
site's server the 50 km² search of the section above ran 5.3 times slower than on this PC (its pairs 5.7, its
anchors 6.1 times), so the Low Tatras square is about 12 to 15 minutes there (its stages times their factors, or
the whole times 5.3; its seconds here were beside other jobs) and the High Tatras square, where its lines fit,
about 36 (411.1 s exclusive times 5.3). Both are computed: no 100 km² search has run on the server.

At the request's level, the worker's plan with the public limits: a drawn square of 99.99 km² is planned, one of
100.5 km² is refused (`area_too_large`), a circle of 3500 m is planned and one of 3600 m refused, as before (at the
limit of then, 100 km²; at 200 km² since 2026-12-14: below).

### What it gives and what it does not

On the steepest ground the other limits stop a search first. In the High Tatras the kept lines of "best" are
0.80 million at 50 km², 2.03 million at 100 and 2.98 million at 200, so `lines_max` (1.5 million until
2026-12-09; 3 million since, above what 100 km² keeps) was reached at about 75 to 80 km² (interpolated), and the densest tile there is over `anchors_max`. The gain is for moderately
steep ground, coasts and sources of 2 m and coarser.

### What it costs

- **Slow refusals grow with the area.** A request that keeps too many lines is refused only after the estimate's
  pass over every tile. The goal "everything" on the High Tatras square of 100 km², with the anchors' and lines'
  limits lifted, was refused after 361 s on this PC beside other jobs (26 million lines estimated), against 136 to
  184 s on the 50 km² square; on the server about 6 times that (computed). Lines up to 2000 m on 100 km² were not
  measured; on 50 km² the refusal came after 376 to 523 s.
- **The daily quota** does not bound it: `mpx_day_max` (2500 since 2026-11-30, 250 before) holds 25 searches
  of 100 km² at 1 m a day.
- **The download limit.** `download_mb_max` (3000 MB a search, its estimate) refuses a compact 100 km² of some
  sources while nothing of it is cached. Computed without any request from the catalogue's bytes per tile, for
  the terrain and the surface layer (typical and worst placement of the square on the tiles; "nominal": the
  tiles' size taken from the catalogue because the layer's index is a service):

  | Source | MB at 50 km² | MB at 100 km² |
  | --- | ---: | ---: |
  | bavaria (nominal) | 3334 to 4220 | 5210 to 6304 |
  | trento | 3360 to 3584 | 6174 |
  | shizuoka (nominal; Japan is off the public site) | under 3000 | 5015 to 5369 |
  | netherlands | under 3000 | 3872 |
  | swisstopo (nominal) | 2368 to 2997 | 3700 to 4477 |
  | scotland (nominal) | under 3000 | 3200 to 3872 |
  | slovenia | under 3000 | 3146 |
  | schleswig_holstein (nominal) | under 3000 | 2700 to 3267 |
  | hong_kong | under 3000 | 2923 to 3120 |

  Every other source stays under 3000 MB at 100 km² by that count, and none would take the download phase's hour
  at the code's 5 MB a second. Not settled without asking the services: Tuscany's sheet size, and whether
  Poland's index lists its 1:2500 sheets (its 100 km² is 2160 MB at 1:5000 sheets, up to four times that at
  1:2500).

### Not measured

A 100 km² search on the server; lines over 300 m on 100 km² (measured on 2026-12-14: "The public site's
`max_length_max`"); the goal "everything" on ground whose tiles stay under `anchors_max`.

### 200 km² (the user's choice of 2026-12-14)

The user raised the limit to 200 km² on 2026-12-14 ("200 km² (Recommended)"), with the measurements below.

**How it was measured.** This PC on 2026-12-13 and 14, the code of `main` 5f512b8d in a Linux container of 7 CPUs with
a memory limit (`NUMBA_NUM_THREADS=7`, `GLIBC_TUNABLES=glibc.malloc.hugetlb=1`, no network), each search given as its
budget the memory share of one of two compute slots of a worker with that limit, planned and run as the worker's
compute phase with the public limits of that code, only the limit a row is about lifted (here `area_km2_max` to 200
for the rows over 100 km²), the data from the cache. The heavy lane of the test lock: the seconds are indicative, and
each row says whether another command of the lock ran beside it ("alone", "not alone"). Squares at 1 m in Slovakia,
the form's Basic search with the goal "best" (lines of 30 to 300 m, the sag model, the square rule 5, the access
mark):

| Ground, km² | Grid | Tiles | Outcome | The search, s | Anchors, the largest tile | Kept lines (found) | The work folder at most |
| --- | --- | ---: | --- | ---: | ---: | ---: | ---: |
| Low Tatras, 99.99 (no limit lifted) | 112.42 Mpx | 4 | done | 98.3, alone | 2 265 798 | 145 396 (4 527 642) | 1.84 GB |
| Low Tatras, 149.99 | 165.15 Mpx | 4 | done | 135.1, alone | 2 644 873 | 230 031 (6 738 065) | 2.25 GB |
| Low Tatras, 199.99 | 217.42 Mpx | 9 | done | 194.8, alone | 3 351 874 | 285 342 (7 932 955) | 3.27 GB |
| gentle ground, 199.99 | 217.36 Mpx | 9 | done | 91.3, not alone | 348 000 | 1 632 (24 469) | 2.98 GB |
| High Tatras, 99.99 (no limit lifted) | 112.43 Mpx | 4 | refused: too many anchors (`too_many_anchors`) | 7.5, alone | 9 113 798 in the first tile | – | 1.58 GB |
| High Tatras, 149.99 | 165.16 Mpx | 4 | refused: too many anchors | 20.4, not alone | 12 472 445 in the first tile | – | 2.49 GB |
| High Tatras, 199.99 | 217.47 Mpx | 9 | refused: too many anchors | 40.4, not alone | 14 110 331 in the first tile | – | 3.70 GB |

The High Tatras rows are refused in the estimate's pass over the first tile, against `anchors_max` (6 million), as
at 100 km² before; the other tiles are not reached.

**What it gives.** Larger searches on moderately steep ground, on coasts and on coarser sources: the Low Tatras
square of 200 km² ended in 194.8 s, about twice the 100 km² square's 98.3 s, its densest tile at 3.35 million
anchors and its kept lines far under `lines_max`. The steepest ground stays bounded by `anchors_max` and `lines_max`
at any size: the High Tatras squares were refused within 7.5 to 40.4 s here.

**What it costs.**
- **The shared budget.** At docs/deployment.md's example worker (a room of 18.06 GB) the 200 km² square's grid of
  217.42 Mpx reserves 12.78 GB, so a second search computes beside it only while its grid stays under about 50.7 Mpx;
  the 100 km² square's grid reserves 8.06 GB (computed with `search.compute_room` and `Limits.reservation`: "The
  worker's shared memory budget").
- **Long lines on a larger area.** With lines of 30 to 2000 m, allowed before, the 100 km² Low Tatras square is cut
  into 16 tiles and took 436.9 s (not alone) with 676 200 kept lines (25 840 593 found); the 200 km² square with such
  lines was planned (25 tiles, 5.50 pixels computed per pixel of a core against the 100 km² square's 5.48) and not
  run. Lines to 3000 m: "The public site's `max_length_max`" below.
- **The daily quota** does not bound it: `mpx_day_max` (2500) holds 12 searches of 200 km² at 1 m a day.
- **The download limit** (`download_mb_max`, 3000 MB a search, not changed): a compact square is over it, while
  nothing of it is cached, for 10 sources at 150 km² (9 at the typical placement) and 16 at 200 km² (12), against 9
  at 100 km² (7); computed without a request by the method of the table above, whose 100 km² column it gives again
  row for row:

  | Source | MB at 150 km² | MB at 200 km² |
  | --- | ---: | ---: |
  | bavaria (nominal) | 8805 to 10212 | 11722 to 13338 |
  | trento | 9100 to 9464 | 12180 to 12600 |
  | shizuoka (nominal; Japan is off the public site) | 7499 to 7930 | 10195 to 10697 |
  | swisstopo (nominal) | 6253 to 7252 | 8325 to 9472 |
  | netherlands | 5824 to 6272 | 7680 to 8192 |
  | scotland (nominal) | 5408 to 6272 | 7200 to 8192 |
  | slovenia | 4732 to 5096 | 6240 to 6656 |
  | schleswig_holstein (nominal) | 4563 to 5292 | 6075 to 6912 |
  | hong_kong | 4153 to 4362 | 5417 to 5498 |
  | yamanashi (nominal; Japan is off the public site) | 2898 to 3064 | 3940 to 4134 |
  | ontario (nominal) | under 3000 | 3375 to 3840 |
  | luxembourg | under 3000 | 3120 to 3328 |
  | geoportal (Poland; nominal, at 1:5000 sheets) | under 3000 | 2940 to 3840 |
  | saba, sint_eustatius, bonaire (each) | under 3000 | 2880 to 3072 |

  For those sources the raise helps only once the data is cached. None would take the download phase's hour at the
  code's 5 MB a second. Not settled by this method, as before: Tuscany's sheet size, Poland's 1:2500 sheets (up to
  four times as many), and for the three Caribbean islands a 200 km² square larger than the island (the method
  counts the tiles under the square).

At the request's level, the worker's plan with the public limits (plan only, no request sent): a drawn square of
199.99 km² is planned, one of 200.5 km² is refused (`area_too_large`: "The area covers 200.5 km², at most 200 km²
on this site").

**Not measured.** An area over 200 km²; a source of 2 m or coarser at 200 km²; a 200 km² area with lines over 300
m; the download of a compact 150 or 200 km² (computed only); anything on a server.

## The public site's `max_length_max`: 2000 to 3000 m (2026-12-14, the search limits task)

`max_length_max` bounds the longest line a request may ask for (`--max-length`). The user raised it from 2000 to
3000 m on 2026-12-14, for circles and areas alike: "3000 m for everything", chosen over a limit for circles only and
over keeping 2000 m. Measured as the part "200 km²" of the section above describes (the same code, container,
share and lane), only `max_length_max` lifted (to 3000 or 5000 m) for the rows over 2000 m.

### In circles

The High Tatras circles of "Searches over 1.5 million lines" (the same centre and options: anchor height
difference 30 m, the sag model, the square rule 5, the access mark), with the lengths of each row; a circle is one
grid:

| Radius, lines | Outcome | The search, s | Kept lines (found) |
| --- | --- | ---: | ---: |
| 1500 m, 100 to 2000 m | done | 267.0, not alone | 885 851 (62 639 106) |
| 1500 m, 100 to 3000 m | done, the same lines | 223.1, not alone | 885 851 (62 639 106) |
| 1500 m, 1000 to 3000 m | done | 90.5, alone | 343 754 (17 266 824) |
| 1500 m, 1000 to 5000 m | done, the same lines | 93.0, not alone | 343 754 (17 266 824) |
| 1500 m, 2000 to 5000 m | no lines (`no_lines`) | 17.9, not alone | 0 |
| 2500 m, 100 to 2000, to 3000, to 5000 m | refused by the estimate (`too_many_lines_estimate_stopped`) | 40.2 not alone, 32.7 not alone, 42.5 alone | – |
| 2500 m, 1000 to 3000 m | done | 1169.3, not alone | 2 156 032 (139 149 249) |
| 2500 m, 1000 to 5000 m | done, the same lines | 981.9, not alone | 2 156 032 (139 149 249) |
| 2500 m, 2000 to 5000 m | done | 302.7, not alone | 160 337 (9 356 604) |
| 3500 m, 100 to 3000, 1000 to 3000, 1000 to 5000 m | refused by the estimate | 65.7, 69.9, 72.8, not alone | – |
| 3500 m, 2000 to 5000 m | done | 1427.8, not alone | 217 628 (12 467 773) |

In circles, of the radii measured (1500, 2500 and 3500 m), lines over 2000 m add lines only in the 2500 and 3500 m
circles: the 1500 m circle keeps the same 885 851 lines with lines to 2000 and to 3000 m, and with lines of 1000 to
3000 m the same 343 754 as to 5000 m; it has no line of 2000 m or more. The 2500 m circle keeps the same lines to
3000 as to 5000 m. The estimate refuses the 2500 m and 3500 m circles that keep too many lines within 32.7 to 72.8 s;
the accepted 2500 m and 3500 m circles ran for 5 to 24 minutes here, each beside other commands.

### In an area searched in tiles

A tile's overlap is the longest line and the margin around it (`search._overlap`), so the tiles' cores shrink and
their number grows with the length: more pixels are computed for each pixel of a core, in the estimate's pass, the
anchors and the pairs of every tile (step 1 runs once on the whole grid). The Low Tatras square of 100 km² of the
section above, the goal "best" with its longest line raised:

| Lines | Tiles | Pixels computed per pixel of a core (by the plan) | Outcome | The search, s | Kept lines (found) |
| --- | ---: | ---: | --- | ---: | ---: |
| 30 to 300 m | 4 | 1.39 | done | 98.3, alone | 145 396 (4 527 642) |
| 30 to 2000 m | 16 | 5.48 | done | 436.9, not alone | 676 200 (25 840 593) |
| 30 to 2500 m | 36 | 12.33 | planned, not run | – | – |
| 30 to 3000 m | 121 | 45.72 | done | 1958.1, alone | 678 229 (25 920 831) |

Lines to 3000 m kept 2 029 more lines (0.3 %) than lines to 2000 m, for 4.5 times the seconds; most of the rise is
in the estimate's pass (503.6 s against 63.0) and the anchors (634.6 s against 77.6). The steep 50 km² square with
lines of 1000 to 3000 m (the circles' options) is 64 tiles, 40.67 pixels computed per pixel of a core: refused by
the estimate (`too_many_lines_estimate_stopped`) after 153.0 s, not alone. The 200 km² square at 3000 m is 225
tiles by its plan (`tiles_max` is 300), 48.61 pixels per pixel of a core; it was not run. It computes about twice
the pixels of the 100 km² square at 3000 m (its tiles hold about 9 730 Mpx with their overlaps, against about 4 575;
computed).

### What the plan refuses with long lines

Computed by the worker's plan, nothing run: at 1 m, with the public limits, at the share of docs/deployment.md's
example worker (a tile's side is then bound by `grid_mpx_max`: 8000 pixels at 1 m), on a copy of the cache, no
request sent. Each refusal comes before any terrain data is downloaded and before any computing. A tile's core is
that side less twice the overlap (the longest line, the margin of the larger of `--prominence-span` and
`--drop-radius`, and 2 pixels), in steps of 500 m and at least 500 m (`search.tile_core_size`); `tiles_max` counts
the tiles over the area's whole box, and `grid_mpx_max` bounds a tile with its overlap (`search._check_tiles`).

- **Lines over 2948 m with the default `--prominence-span` (300 m):** the core is 1000 m (at least 1500 m with lines
  up to 2948 m), so an area whose box spans over 300 tiles of 1 km is refused (`too_many_tiles`) whatever its own
  size (each side counted in whole kilometres, rounded up: a square box over 17 km a side, a long thin one from about
  240 km²). A drawn diagonal band of 87.3 km² in a box of about 20 by 20 km is planned with lines to 2948 m (66 tiles
  made, 196 counted over its box) and refused at 2949 and at 3000 m ("The area spans 420 tiles of 1000 m, at most
  300 on this site"). Drawn compact squares of 99.99 and 199.99 km² at 3000 m are planned (118 and 225 tiles; the
  Low Tatras square above had 121).
- **A `--prominence-span` (or `--drop-radius`) over 498 m with lines to 3000 m:** the core is 500 m. A drawn
  square of 50 km² is planned (225 tiles); squares of 99.99 and 199.99 km² are refused (441 and 841 tiles). Over
  748 m a tile itself is over `grid_mpx_max` ("A tile would have 65 million pixels with its overlap, at most 64
  million on this site"): every area searched in tiles is refused (`grid_too_large`). With lines to 2000 m and a span
  of 1000 m both squares are planned (49 and 100 tiles), as before the raise: the search code is unchanged and no
  limit was lowered, so nothing allowed before is refused now.
- **A coast:** `--area coast --within osm:<name>` takes the coastline within the longest line's reach of the named
  area (`area.from_spec`: the parts a line could reach from it, islets off its coast included), so a coast's box
  grows with the longest line. The coast of the island of Malta by its name at 1 m is the same box of 531.94 Mpx
  with lines up to 1500 m (12 to 26 tiles) at the default `--prominence-span`; with lines of 1600 m it is over
  `box_mpx_max` ("551 million pixels with its margin"; 567 at 2000 m, 588 at 3000 m): refused
  (`box_grid_too_large`). Nothing between 1500 and 1600 m was planned.

### What it costs

Said plainly: a search of an area with lines to 3000 m holds a compute slot for a long time (the 100 km² square took
1958.1 s here against 436.9 s at 2000 m), and on a slower server such a search can reach `compute_seconds` (2
hours), where it is stopped. The user chose the value knowing it ("3000 m for everything"), over a limit for circles
only. Circles stay bounded by `grid_mpx_max` and `radius_max`, and every search by `lines_max` and the estimate.

At the request's level, with the public limits: lines to 3000 m pass the web's check of a request and the worker's
plan; 3001 m is refused by both (`at_most`: "max_length: at most 3000 on this site").

### Not measured

A 200 km² area with lines over 300 m; any long-line search on a server; lines to 3000 m on steep ground in tiles
that passes the line estimate; how many of the 3500 m circle's lines are over 3000 m.

## The public site's `box_mpx_max`: 190, 500, then 550 Mpx (2026-12-01, 12-09 and 12-14, the search limits task)

`box_mpx_max` counts the whole grid of an area's search: the area's bounding box at the search's resolution, with
its margin, empty parts included. Step 1 of a tiled search runs once on that grid, whatever its tiles, and writes
its arrays into the work folder (about 23 B a pixel, 4 more of temporaries at the peak: "Done, wave 4", *Step 1
once per area*); `bbox_km_max`, `region_km2_max` and `tiles_max` guard other costs. The user chose 190 Mpx on
2026-12-01 as a limit of the public tier (users without limits and administrators are not checked, nor is the
command line). The value was sized from the worker's memory measured on the public site's server on 2026-11-29
with one search computing.

What it refuses, at the request's level (`search.plan_search`, before the tiles and before any terrain data is
asked for: `box_grid_too_large`): at 1 m a grid of 190 Mpx is a square of about 13.8 km a side, or a band of 5 km
over 38 km; at 2 m four times that area (a square of 27.6 km). Since 2026-12-09 the limit is 500 Mpx (below): at
1 m a square of about 22.4 km a side, or a band of about 6.7 km over the 75 km `bbox_km_max` allows; at 2 m a square
of 44.7 km. Since 2026-12-14 it is 550 Mpx (below): at 1 m a square of about 23.5 km a side, or a band of about 7.3 km
over those 75 km; at 2 m a square of 46.9 km. The limit counts the rectangle, not the area: a thin
coast in a wide box is refused where a compact area of the same km² is planned (a square of 99.99 km² at 1 m is a
grid of 112 Mpx). A circle stays one grid of at most `grid_mpx_max` and is not checked.

Lifting it for such searches needs a step 1 whose cost follows the area instead of its box: among the candidates
the search-limits task evaluates (docs/roadmap.md, "The public site's search limits").

### 500 Mpx (the user's choice of 2026-12-09)

After the task's builds (step 1's own grids removed after their last reader, its strips side by side, the access
grid in blocks) the user raised the limit to 500 Mpx on 2026-12-09. The measurements below are this PC's.

**How it was measured.** This PC on 2026-12-09, the code of `main` a4f96b9a in a Linux container of the public
worker's shape (Docker Desktop: 7 CPUs, the worker's memory limit, `NUMBA_NUM_THREADS=7`,
`GLIBC_TUNABLES=glibc.malloc.hugetlb=1`, no network), each search alone, planned and run as the worker's compute
phase with a search's share of two compute slots (`search.slot_memory`), the coastline from OpenStreetMap's tiles
as on the server; the heavy lane of the test lock, so the seconds are indicative. The Malta coast (`--source malta
--area coast --buffer 100`, lines of 30 to 300 m, the sag model with a fall zone of 6 m, the no-fall zone of 5 m,
the square rule 5, the access mark) within three boxes, only `box_mpx_max` lifted for the two larger:

| `--within` | Grid | Tiles (the largest) | Kept lines (found) | The search, s | of it step 1, s | The work folder at most | a pixel of the box |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: |
| 35.990,14.15,36.10,14.345 | 15 208 × 10 985 = 167.06 Mpx | 6 (57.03 Mpx) | 162 465 (3 811 413) | 115.7 | 45.5 | 2.86 GB | 17.1 B |
| 35.95,14.15,36.10,14.39 | 19 230 × 15 457 = 297.24 Mpx | 7 (59.35 Mpx) | 178 710 (4 084 515) | 110.6 | 44.0 | 5.14 GB | 17.3 B |
| 35.90,14.15,36.10,14.44 | 23 728 × 20 960 = 497.34 Mpx | 12 (59.35 Mpx) | 185 961 (4 175 139) | 218.5 | 90.2 | 8.66 GB | 17.4 B |

- **No other limit binds first.** With only `box_mpx_max` lifted, no other limit of the public tier refused any of
  33 boxes planned on that coast, up to 725 Mpx.
- **The access mark.** Its stage took 41.8, 28.3 and 43.6 s on the three boxes. The way the access grid is made, at
  once on one thread or in blocks side by side, depends on the search's memory share (`search.access_way`).
- **Step 1 and the box.** Step 1 took 45.5, 44.0 and 90.2 s (single runs); the work folder grows with the box (17.1
  to 17.4 B a pixel of it at most). On the 497 Mpx box the search's process peaks in step 1's gap filling, most of
  it the box's grids in the work folder mapped into the process (file pages, not its heap).
- **The shared budget.** A search whose reservation (`memory_fixed_gb` plus `memory_pixel_bytes` a pixel of its
  whole grid: "The worker's shared memory budget") is at least the room the slots divide computes alone, and the
  searches behind it wait. The larger boxes this limit now admits were of that kind on a worker sized like
  docs/deployment.md's example at the budget's values of then, 1.0 GB and 125 B a pixel (a room of about 18.1 GB: a
  grid over about 136 Mpx reserves all of it, and over about 128 Mpx no other search, which reserves at least 1.0
  GB, fits beside it; computed); the budget's two values were not changed by this. Since the values of 2026-12-13
  (3.0 GB and 45 B a pixel) the same two marks there are about 335 and 268 Mpx (computed): a box over about 268 Mpx
  still computes alone.
- **The disk margin: 20 → 30 GB** (the user's choice of 2026-12-09, after the code review). The search's own upper
  bound of its work folder (`search.estimate_search`: `work_bytes`, `AREA_TEMP_BYTES` and `ACCESS_DISK_BYTES` a
  pixel of the whole grid, and the largest tile's copies, at most 64 Mpx times `tile_bytes`), taken with every option
  that writes (water and gaps filled, the surface model and its obstacles, the access mark), for each of the 103
  sources (computed): at 500 Mpx over 20 GB for nine of them, british_columbia 52 B a pixel (26.8 GB), ontario 50
  (25.8), france 46 (23.8), canada 44 (22.8), south_tyrol 43 (22.3), trento 41 (21.3), tuscany, sardinia and
  france_reunion 39 (20.3); the median source 24 B a pixel (12.5 GB); at 190 Mpx at most 10.7 GB. The Malta boxes
  above held at most 17.1 to 17.4 B a pixel in their work folder (measured), against malta's bound of 30 B (the
  bound counts every fallback's grids, made or not, and grids step 1 removes after their last reader). 30 GB
  holds every source's bound. What the guard still does not do: it
  compares the free space when a search is added and when a phase starts with the margin, never the folder that
  search will write, so two large searches at once may still need more than the margin between them.

### 550 Mpx (the user's choice of 2026-12-14)

The coast of the island of Malta by its name (`--source malta --area coast --buffer 100 --within "osm:Malta island"`,
the goal "best") at 1 m is a grid of 23 972 by 22 190 pixels, 531.94 Mpx, which 500 Mpx refused ("532 million pixels
with its margin"). The user raised the limit to 550 Mpx on 2026-12-14 ("550 Mpx (Recommended)"), just over the
island's box. Measured as the part "200 km²" of "The public site's `area_km2_max`" describes (the same code,
container, share and lane; each run alone):

| The island's coast | Grid | Tiles | Outcome | The search, s | of it step 1, s | Kept lines (found) | The work folder at most | a pixel of the box |
| --- | --- | ---: | --- | ---: | ---: | ---: | ---: | ---: |
| 1 m, the public limits (500 Mpx) | 531.94 Mpx | – | refused by the plan (`box_grid_too_large`) | 0.65 | – | – | – | – |
| 1 m, `box_mpx_max` lifted | 531.94 Mpx | 13 | done | 180.9 | 73.9 | 200 521 (5 491 056) | 9.40 GB | 17.7 B |
| 2 m, the public limits | 133.00 Mpx | 4 | done | 51.3 | 21.6 | 39 365 (630 389) | 2.44 GB | 18.3 B |

- **The whole island at 1 m is one search** at 550 Mpx with lines up to 1500 m and the default `--prominence-span`;
  with lines of 1600 m or more its box is over 550 Mpx ("What the plan refuses with long lines" in "The public
  site's `max_length_max`"). Nothing between 532 and 550 Mpx was run.
- **At the request's level**, the worker's plan with the public limits (plan only, no request sent): the island's
  coast at 1 m is planned (13 tiles); the coast `--within 35.888,14.15,36.10,14.45` is a grid of 549.01 Mpx and
  planned, `--within 35.887,14.15,36.10,14.45` one of 552 million and refused (`box_grid_too_large`).
- **The shared budget.** At docs/deployment.md's example worker the island's grid at 1 m reserves 26.94 GB, more
  than the room of 18.06 GB: it computes alone and the searches behind it wait, as every box over about 335 Mpx there
  (computed: "The worker's shared memory budget").
- **The disk margin stays 30 GB, with less to spare.** The search's own upper bound of its work folder, computed as
  for 500 Mpx above (every option that writes, each of the 103 sources): at 550 Mpx at most 29.4 GB
  (british_columbia, 52 B a pixel; 26.8 GB at 500 Mpx), under 30 GB for every source, over 20 GB for 24 of them; the
  margin would hold every source's bound up to a box of about 561 Mpx (560.9). The island held at most
  9.40 GB in its work folder (measured), against malta's bound of 16.7 GB at 532 Mpx.

**Not measured.** A box between 532 and 550 Mpx; the island on a server.

## The worker's shared memory budget (2026-12-01, the search limits task)

The compute slots are equal shares of the worker's memory (`search.slot_memory`): a search's tiles and lines are
sized to its share, whatever the size of the searches beside it. The user's choice of 2026-12-01 ("Two slots now,
budget next"): the slots also share one budget, in which each computing search reserves by the size of its whole
grid.

### What is reserved

A computing search reserves `memory_fixed_gb` plus `memory_pixel_bytes` per pixel of its whole grid: a circle's
grid, an area's bounding-box grid with its margin (`plan.grid`, stored as `jobs.box_mpx` by the download phase). It
starts computing only when that fits beside what the searches this worker computes reserve, within the room the
slots divide (`search.compute_room`: the memory free at the worker's start, or the container's limit, less the quick
lane's grid and the download slots' processes, taken once with the slots' shares). A search alone always starts
(the limits bound what one search of a limited user may be: `grid_mpx_max` a circle's grid, `box_mpx_max` an
area's box), a job stored before migration 20 reserves the whole room, and the head of the queue waits while it
does not fit, with nothing behind it started ("They wait too", the user's choice of 2026-12-01). A small search
can then wait behind a large one for up to that one's computing time. The head is
the claim's order of before, taken anew at every start (the user with the fewest searches downloading or computing,
then the one added earliest; the user's answer "As built" of 2026-12-01): a held search is passed only by one that
ranks ahead of it at that start, a search of a user with fewer active searches (so only while the held one's user
has another search downloading or computing) or one added earlier, which starts if it fits. So new searches of
users with as many active searches never pass a held search; while its own user keeps another search downloading or
computing, other users' searches that rank ahead keep starting (bounded by that user's own queue and daily quotas),
and searches added earlier by a user no busier than the held search's, which become ready later, pass it too.

The public values are 3.0 GB and 45 bytes a pixel since 2026-12-13 (the user's word: "3.0 GB + 45 B a pixel
(Recommended)"). They replace the first values of 2026-12-01, 1.0 GB and 125 bytes a pixel, which were sized from
the worker's memory measured on the public site's server and asked again after the storage question ("Set them
after direct I/O") and the access mark's build of docs/search-limits/spec.md 5.7. The new values were sized from the
worker's memory measured on the public site's server and in the worker's container shape on the development PC, on
the code of 2026-12-13 (the numbers stay with the task's notes). They are settings and nothing else depends on
them. At docs/deployment.md's example worker (a room of 18.06 GB by `search.compute_room`; computed) two searches
compute at once while their grids together stay within about 268 Mpx (128 Mpx at the first values), a grid over
that computes alone, and one of about 335 Mpx or more reserves the whole room (136 Mpx at the first values);
`tests/test_public.py::test_public_budget_at_the_example_worker` pins the pairs of "Blocks in files where the grid
fits at once" there by the claim's own statement.

### What it does not change

A search's own budget: `slot_memory`, `Plan.memory` and `tile_core.json` stay, so a search that waited computes
with the same `memory` argument, the same tiles and the same lines as one that did not
(`tests/test_web.py::test_held_job_computes_as_alone` compares a held clip search's CSV export with one computed
without a budget). With one compute slot or either value unset the claim's statement is the one of before, word for
word (`test_claim_without_budget_as_before`). No search code changes, so no regression entry can move.

### Not measured

The values against the server after the deploy (the held searches and the reserved bytes are metrics:
`findaline_jobs_held`, `findaline_compute_reserved_bytes` against `findaline_compute_room_bytes`).

## The public site's `lines_max`: 1.5 to 3 million (2026-12-09, the search limits task)

`lines_max` counts the lines of a search (with the square rule its kept lines) and refuses before their coordinates
and profiles. The user raised it from 1 500 000 to 3 000 000 on 2026-12-09, from three measurements: the memory a
kept line takes, searches over the old limit in the worker's shape, and the result page on a phone.
`search.LINE_BYTES` went from 900 to 1 000 B with it (the user's choice of 2026-12-09: "Raise to 1 000 B"; below).
With the public limits, the largest search they allow (a tile of 64 Mpx and 3 million lines, the sectors' term
included) needs about 6.6 GB (6.15 GiB) by `memory_needed` (computed; 6.3 GB at 900 B): within a slot of two in
docs/deployment.md's example worker (about 9.0 GB), over a slot of three there (about 6.0 GB), where the worker warns
at its start.

### The memory a kept line takes (2026-12-09)

`tools/perf_slot_memory.py --cores 7 --uss`, the code of `main` a4f96b9a, the cases of "The memory constant" (one
grid each): on this PC (Windows, the exclusive lane) and, for two pairs, in a Linux container of the public worker's
shape (as in "The public site's `box_mpx_max`"). The slope of the process tree's unique sets at their peak between
the two runs of a pair, in B a kept line:

| Pair | Kept lines | Windows | The Linux container |
| --- | --- | ---: | ---: |
| KOB C2 → MGp C4 (no rule) | 0.70 → 3.53 M | 361 (with the repeats 361 to 399) | – |
| BAH C2 → C3 (no rule) | 1.68 → 2.84 M | 383 (340 with the repeat) | 360 |
| STR C1 → MG0 C1 (no rule) | 0.73 → 1.53 M | 378 | – |
| STR 'Long lines' → 'Everything' (square rule 5) | 0.83 → 1.71 M | 590 (541 outside the clustering) | 835 (740 outside it) |
| SCH 'Long lines' → 'Everything' (square rule 5) | 0.83 → 1.24 M | 870 (546 outside the clustering) | – |

Fits, a fixed part plus B a kept line: Windows without the rule 191 MiB + 356 B (6 runs), with it 421 MiB + 573 B
(4 runs; 290 MiB + 528 B outside the clustering); the Linux container, two runs each (a line, not a fit), 551 MiB +
360 B without the rule and 786 MiB + 835 B with it. Every slope is under 900 B. A rule pair's slope holds Ward's
clustering of its spots too (`mapping.view_columns`): the spots grow with the lines (STR 7 792 → 14 809, SCH 7 899
→ 12 151; the term counts at most 10 000), about 150 MiB of the sectors' term, so the slope outside the clustering
is the part a line adds.

- **Where the peak is now.** Without the rule the store's write (`linestore.write`; in the Linux container the end
  of step 3), with it `mapping.view_columns`, in a tiled search tile 1's step 2 (set by its pixels); never step 5's
  children any more (gone with the text files).
- **Linux.** The search's process keeps its heap after step 3 (about 1.0 to 1.5 GiB of unique set at the search's
  end, against about 0.2 GiB on Windows; glibc with `glibc.malloc.hugetlb=1`: inferred, not measured apart), so
  the later stages start from step 3's level and the rule's slope is higher there. The two rule runs' whole unique
  sets lay 0.07 and 0.12 GiB above `memory_needed` at 900 B for their pixels and kept lines, less than the process's
  own start (212 to 249 MiB), which `memory_needed` leaves out by design; their rise above step 2's end stays under
  `memory_needed`. At 1 000 B 'Everything' lies under `memory_needed`, 'Long lines' still about 0.04 GiB above it (computed): the
  gap is the fixed part, not the lines.
- **The 2026-12-06 reading again.** The 1.5 km circle read 1 104 B a kept line on 2026-12-06 ("The pair search's
  own schedule and the reducer's thread"); by the same reading (the peak above step 2's peak, 885 851 kept lines) it
  is 640 B today: its peak fell from 1 531 to 1 150 MiB and the clustering's own rise from about 761 to 351 MiB, as
  the clustering in place would make it ("The sectors' memory in place"). The cause is inferred from that rise, not
  tested apart. On Windows the rule's runs read 469 to 640 B a kept line this way. The Linux container's two rule
  runs read 979 B ('Long lines') and 881 B ('Everything'): one above the 900 B of then. Read against the unique sets
  at step 2's END instead of step 2's peak, they give 992 and 973 B; on Windows that reading gives up to 1 057 B (the
  1.5 km circle, whose step 2 peaks well above its end). Single runs, one pair in the container. 1 000 B does not
  cover that third reading, and need not: read from step 2's end, it counts to the lines memory that the grids'
  term of `memory_needed` already holds. After step 2 a search holds far less than its pixels' 50 B: the 1.5 km
  circle's unique sets were 257 MiB at step 2's end against 618 MiB of grids in `memory_needed`, and its whole peak,
  1.12 GiB, lay under `memory_needed`'s 1.72 GiB (at 900 B; computed from the measured runs).
- **The constant: 900 → 1 000 B** (the user's choice of 2026-12-09, "Raise to 1 000 B": it covers the largest
  reading of the 2026-12-06 way). `search.LINE_BYTES` sizes only the memory check (`_check_lines`, `_early_check`,
  the estimate's `_estimate_check` and its stop, the "fits" of their texts) and `memory_warning`: a search near its
  memory share is refused a little earlier (about 10 % fewer lines fit beside the same grids), in the worker on the
  public site and in the local app; the command line and the regression set have no memory share and no limits, so
  nothing changes there. Nothing a search computes changes: the tiles are sized by `PIXEL_BYTES` alone
  (`tile_core_size`), and `slot_memory` and `compute_room` reserve grids, not lines.
- **The tool's `--worker`** plans at a slot of three compute slots in 17 GiB (`slot_memory`: 4 947 666 090 B),
  whatever `--memory` says; a run at another share needs a changed copy of the tool (not changed here).

### Searches over 1.5 million lines (2026-12-09)

The same container and share as the box's measurement above, each search alone, the heavy lane (seconds
indicative): the High Tatras circle with lines of 100 to 2000 m (`--source slovakia --lat 49.165 --lon 20.23
--min-length 100 --max-length 2000 --max-anchor-diff-m 30 --max-anchor-diff 5 --nmpt mark --high-above 20
--min-height 30 --min-high-share 50 --model sag --pretension 2.5 --stretch 5 --webbing-weight 70 --athlete-mass 80
--fall-zone 6 --end-zone 5 --anchor-lift 0 --same-line-square 5 --access`), `lines_max` lifted to 6 million in all
but the first row:

| Radius (`lines_max`) | Grid | Outcome | Kept lines (found) | The estimate | The search, s (of it the pairs) | The saved run |
| --- | --- | --- | ---: | --- | ---: | ---: |
| 1750 m (1.5 million) | 16.82 Mpx | refused by the early check at 1 585 696 | – (107 345 944 at the stop) | about 1 520 421 (1 210 154 to 1 830 687) | 381.2 (363.3) | – |
| 1500 m | 12.97 Mpx | done | 885 851 (62 639 106) | about 1 009 953 | 221.5 (203.6) | 165.9 MB |
| 1750 m | 16.82 Mpx | done | 1 652 779 (114 048 899) | about 1 520 421 | 405.8 (380.6) | 316.8 MB |
| 2000 m | 21.17 Mpx | done | 2 806 758 (194 366 859) | about 2 898 347 | 687.0 (647.5) | 530.6 MB |
| 2500 m | 31.37 Mpx | refused at 6 457 940 (the lifted 6 million) | – (528 732 409 at the stop) | about 5 885 114 | 1 902.9 (1 848.3) | – |

The saved run is its folder (`lines.arrow`, `profiles.arrow`, `map.html`, `run.json`, `ATTRIBUTION.txt`). The
estimate let the 1750 m circle go on at the old limit (its estimate under 1.25 times it), so its refusal came from
the early check after 381 s. Two 2000 m circles at once in one container both ended with the same lines, in 1 482
and 1 484 s (their pairs 1 419 and 1 421 s): 2.16 times one alone, the extra time in evaluating the pairs. The
found lines of the 1500 m circle differ between the Linux container and Windows (62 639 106 against 62 617 316);
the kept lines are equal.

### The page on a phone

The user's test of 2026-12-04, on a phone of the 8 GB class: the result page with 1.53 million lines usable after
3.5 s, with 2.98 million after 10 s, with 5.03 million after 41 s; every item of the checklist worked in all
three, the list's scroll and the sheet smooth, the first spot quick. No phone with less memory was tried.

### What it costs

- **Seconds.** A search near the new limit holds a compute slot for minutes (the 2000 m circle 687 s here), and a
  search refused by the early check holds it until the stop (381 s at the old limit, 1 903 s for one heading to 6
  million).
- **The quotas** (not changed): the 2000 m circle's run of 2.81 million kept lines is 0.53 GB, and `runs_gb_max`
  (5 GB, checked on the runs a user keeps before a new search) admits searches until the runs reach it: a tenth run
  of that size starts after nine (4.78 GB) and an eleventh is refused (computed). `mpx_day_max` (2500) charges a
  search's area at its resolution, not its box, so the box limit leaves it as it was: 25 searches of 100 km² at 1 m
  a day.

## The estimate's pass: its stop, its directions, its anchors' values (2026-12-03, the search limits task)

The first build of docs/search-limits/spec.md (section 5.1, "E1 with C1"). The web worker's estimate before the
pairs (docs/line-volume/spec-search.md 2) now asks for its free directions once (`search._open_directions`, handed
to `find_valid_lines(directions=)`), stops as soon as its refusal is certain and work is left (`_stop_limit`,
`sample_estimate(stop=)`, `_refuse_stopped`), and a tiled estimate's anchors leave prominence and drop out
(`_anchors(deferred=True)`). Nothing of the command line, the regression set or the country layer runs it.

### How it was measured

The development PC only. The reference cases of the task (a steep 50 km² square in 4 tiles, the coast of Gozo in 6
tiles, a 1 km circle; three refused requests: the square with the goal "everything", the square with lines up to
2000 m, a 2.5 km circle with lines up to 2000 m), each planned and run as the public worker's compute phase
(the public limits, a compute slot's budget of 5.63 GB, `grid_mpx_max` 64, 7 threads, the network blocked), on the
base commit cb0b820c and on the build, one after the other. The equality runs went on the test lock's heavy lane
(tamed, beside other agents' work). The seconds are the user's measure ("Medians; noise passes"): the exclusive
lane (2026-12-03, 23:04 to 23:52, the user's state free, no other command running beside any run), three pairs per
accepted case in both orders, the medians and the spread of the three unchanged runs.

### Step by step

| Step | What | Equal | What it removes |
|---|---|---|---|
| 1 | the sample's free directions asked once | CSV sha256, every tile's estimate and variance (`repr`), `_estimate_check`'s arguments, the funnel and the messages of the three cases; `lines.arrow` every column row by row (its bytes differ only by the run's id and start time in its head, as between any two runs), `profiles.arrow` and the run's terrain statistics of the steep square; the CSV sha256 of the steep square and the circle also in the repository's image (Linux), and of the circle at 1, 2 and 7 threads | one `free_directions` per sample |
| 2 | the stop | an accepted search does not reach it (the same proofs); a refused request: the same reason, its lower bound equal at 1, 2 and 7 threads | the rest of a refused request's pass |
| 3 | the tiled estimate without prominence and drop | as step 1 | the estimate's `terrain.prominence` and `terrain.drop` |

The accepted cases in the exclusive lane, three pairs each in both orders (base, build; build, base; base, build),
the medians:

| Case | Whole search | The estimate's pass | Step 2 of both passes | Free directions, all | Prominence and drop, all | The tile loop's pairs |
|---|---:|---:|---:|---:|---:|---:|
| the steep square | 158.5 → 142.7 s (−10.0 %) | 31.0 → 15.7 s | 13.4 → 7.2 s | 28.3 → 19.0 s | 12.3 → 6.1 s | 92.7 → 92.5 s |
| the coast | 83.0 → 79.2 s (−4.7 %) | 11.0 → 6.6 s | 6.5 → 3.7 s | 5.1 → 3.5 s | 5.6 → 2.8 s | 7.66 → 7.68 s |
| the circle | 9.97 → 9.65 s (−3.2 %) | 0.79 → 0.45 s | 0.63 → 0.62 s | 1.03 → 0.69 s | 0.59 → 0.59 s | 0.65 → 0.65 s |

The spread of the three unchanged runs of the whole search was 1.70, 3.47 and 0.04 s. Every case and stage is a
pass or "no change" by the measure, and the CSV exports equal the pins. The tile loop's pairs run `_pair_search` and
`find_valid_lines`, both changed by the build, but the tile loop calls them without `directions` and `no_values`, so
it takes the path of before: its free directions are computed inside `find_valid_lines` and its anchors' values are
handed over as before. The circle is one grid: its step 2 and its prominence and drop are the search's own, which
the estimate reads, so the build leaves them as they were. Indicative, the heavy lane's pairs of the same day:
158.2 → 142.9 s, 83.4 → 79.1 s and 9.96 → 9.63 s. Three of their stages came out a few hundredths slower in their
medians: the circle's step 2 0.62 → 0.65 s, its values 0.59 → 0.61 s, the coast's tile loop's pairs 7.60 → 7.65 s.
The exclusive pairs show none of that.

The refused requests, once each in the exclusive lane, the unchanged code against the build (indicative by the
specification):

| Request | Unchanged code | The build | The build's lower bound (the stopped `n`) and its words, rounded down | The whole pass's estimate |
|---|---:|---:|---|---:|
| the square, goal "everything" | 159.2 s | 35.4 s | 1 967 743, "More than 1.9 million" | 14.9 million |
| the square, lines up to 2000 m | 453.0 s | 57.4 s | 2 167 327, "2.1 million" | 31.2 million |
| the 2.5 km circle, lines up to 2000 m | 55.6 s | 29.1 s | 2 043 641, "2 million" | 6.1 million |

At 1 and 2 threads (heavy lane) the build gives the same `n`, in 76.5 and 54.2 s, 179.1 and 110.8 s, and 95.5 and
56.6 s.

The stop armed and not firing: an accepted estimate just under its limit, the steep square with a line limit of
671 000. 1.25 times that, 838 750, is above its estimate of 837 542.
- Two pairs in both orders, in the exclusive lane, gave the same estimate and the same later refusal by the early
  check at 689 306 lines.
- The whole search took 136.8 and 136.0 s on the base, 121.2 and 120.9 s with the build.
- Heavy lane: the sample took 22.2 and 21.9 s against 12.8 and 12.7 s.
- With the square rule, the stop compacts the keys whenever the rows held pass its limit. Timed by its caller, it
  compacted once in that sample (tile 0, 16 983 rows to 16 561 keys, 0.0006 s), and the same in a request of the
  local web app's form: the same tiles, no line limit, a memory that fits 671 000 lines with the last tile's pixels,
  and an estimate of 821 041 (16 825 rows to 16 420 keys). The rows held there repeat a key between parts for about
  2.5 % of them, so they pass a limit just above the estimate only in the sample's last parts. A sample whose parts
  repeat many keys would pass it earlier and compact again each time the rows held since the last compaction pass
  the limit (a compaction leaves the distinct keys held), on every part only once the distinct keys come within one
  part's rows of it: not met on these cases. A compaction comes only at a part's arrival, so a sample makes at most
  one per part; at 0.6 ms measured for about 16 800 keys, every part of the steep square's 4 tiles compacting
  (about 112 parts) would cost about 0.07 s, and about 0.15 s at the public line limit of 1.5 million then (about
  37 500 keys) [estimate, not measured].

The CSV export of the coast at 1 and 2 threads, and of the steep square at 1 and 2, equals the one at 7.

The truth check (docs/truth-check.md, section 4; `find_valid_lines` changed), a pass of its 1 024 clusters from
the cache before and after, the network blocked: the same status, lines and anchors in every cluster (412 with
lines, 607 without, 5 failed for a service key not set in both; 2 402 421 lines, 10 313 471 anchors), and
`analyse`'s matched known lines equal over the 623 clusters it reached before it stopped on the same cluster in
both passes (an error of `tools/end_zone_study.line_detail`, the code before the build too). The command line
never samples, so this is a control, as the regression entries R13, R1, R14, R16, R83 and R65.

## Step 1's own grids after their last reader (2026-12-04, the search limits task)

The second build of docs/search-limits/spec.md (section 5.2, C2's by-product; the user's choice "Each file after its
last reader"). In a tiled search's step 1 (`prepare_data(strips=True)` with tiles) the fallbacks' and the neighbours'
grids (`gap*_nmt.npy`, `gap*_nmpt.npy`, `border*_nmt.npy`, `border*_nmpt.npy`) leave the work folder after their last
reader (`fill_gaps(remove_mosaics=True)` and the two functions that call it), `wbm.npy` after the water filling or,
without it, after the zone and the statistics, and `nmpt.npy` once `obstacles.npy` stands in for it
(`search.OWN_GRIDS`; a fall-back at the end of step 1, `_remove_own_grids`, names in the log any that is still there
and whether it went).
A search of one grid and a country tile keep every file as before. Nothing a tile or the access mark reads leaves
before the last tile: `joined<n>.npy` and `filled<n>.npy` stayed (below; since C9's build they leave too, "Step 1's
strips side by side on threads").

### How it was measured

The development PC only. The reference cases of the task (a steep 50 km² square in 4 tiles, the coast of Gozo in 6
tiles, a 1 km circle), each run as the public worker's compute phase (the public limits, a compute slot's budget of
5.63 GB, `grid_mpx_max` 64, 7 threads, the network blocked), on the base commit f9c4f723 and on the build (a710a44f,
and again 324d8acb for the coast and the steep square: the same search code but for the fall-back's log line), one
after the other, on the test lock's heavy lane. A hook listed the work folder's top level before and after every removal of
a grid and every second (the arrays' bytes without the files' heads), and hashed every grid a tile reads, whole and
in each tile's window.

### Step by step: the coast (126 Mpx, 6 tiles)

| Point of step 1 | Base | Build |
|---|---:|---:|
| the fallback's terrain filled (`gap_nmt.npy` read for the last time) | 2 016.8 MB | 1 512.6 MB |
| the fallback's surface filled (the build's largest of step 1) | 2 773.1 MB | 2 268.9 MB |
| the water filled (`wbm.npy` read for the last time) | 3 025.2 MB | 2 016.8 MB |
| the obstacles' surface written, before `bare.npy` goes (the base's largest of step 1) | 3 277.3 MB | 2 142.8 MB |
| the end of step 1 | 3 151.2 MB, 10 grids | 1 512.6 MB, 6 grids |
| the tiles start (with `access.npy`) | 3 277.3 MB | 1 638.6 MB |
| largest of the whole search (the sampler) | 3 874.0 MB, in the tiles | 2 268.9 MB, in step 1 |

The steep square (59 Mpx, 4 tiles): 1 413.2 → 647.7 MB at the end of step 1, 1 472.1 → 706.6 MB when the tiles
start, the largest 1 996.1 → 1 230.6 MB (both in the tiles), the largest of step 1 1 472.1 → 1 059.9 MB. The circle is
one grid: nothing changes (its largest 101.5 MB both). The grids that leave are 13 bytes per pixel of the area
(`gap_nmt`, `gap_nmpt`, `nmpt` 4 B each, `wbm` 1 B): `work_bytes` stays an upper bound for the folder
(`tests/test_offline.py::test_work_estimate_counts_the_grids_written`).

Equal on the three cases (f9c4f723 against a710a44f): the CSV export (the pins), every grid a tile reads whole and in
each tile's window, each tile core's terrain statistics, the shore, the terrain sources, run.json but its `store`.
Equal on the coast and the steep square (f9c4f723 against 324d8acb): the same, and `lines.arrow` column by column row
by row (its bytes differ in its schema's metadata only, the head's `run`), `profiles.arrow` byte for byte (its NaN
in the same places). The coast in the repository's image (Linux), f9c4f723 against a710a44f: the same CSV export for
both (sha256 d117b1ad, not the Windows pin dfe5bbfd), every grid a tile reads equal, and the folder as above
(3 151.2 → 1 512.6 MB after step 1, the largest 3 874.0 → 2 268.9 MB).

The seconds: the exclusive lane (2026-12-04, 15:56 to 16:21, the user's state free, no other command running beside
any run), the base f9c4f723 against the search's code of 324d8acb, three pairs per case in the order base, build;
build, base; base, build. Step 1 is the call `search_lines/prepare_data`. The measure: the median with the build not
above the median without it, or the difference under the day's spread of the three unchanged runs.

| Case | Stage | Without (s) | With (s) | Median without | Median with | Spread of the unchanged | Verdict |
|---|---|---|---|---:|---:|---:|---|
| the circle | whole search | 9.62, 9.81, 9.76 | 9.80, 9.67, 9.64 | 9.76 | 9.67 | 0.18 | pass |
| the circle | step 1 | 0.58, 0.57, 0.57 | 0.58, 0.58, 0.58 | 0.57 | 0.58 | 0.01 | no change |
| the coast | whole search | 82.80, 80.96, 82.22 | 84.29, 82.30, 82.29 | 82.22 | 82.30 | 1.84 | no change |
| the coast | step 1 | 24.33, 22.27, 23.06 | 23.06, 23.11, 23.21 | 23.06 | 23.11 | 2.06 | no change |
| the steep square | whole search | 146.57, 146.91, 146.43 | 147.00, 146.56, 151.65 | 146.57 | 147.00 | 0.48 | no change |
| the steep square | step 1 | 9.32, 9.41, 9.22 | 9.55, 9.44, 9.38 | 9.32 | 9.44 | 0.19 | no change |

Step 1's medians with the build are 0.01, 0.05 and 0.12 s above those without it, each under the day's spread. The
steep square's whole search: its median with the build is 0.44 s above the one without it (146.57 → 147.00 s),
against a spread of 0.48 s. The circle's step 1 at four decimals: without 0.5832, 0.5724, 0.5750 s (median 0.5750,
spread 0.0108), with 0.5808, 0.5833, 0.5807 s (median 0.5808), +0.0058 s. The
steep square's third run with the build (151.65 s) has its extra 5 s in step 3's pair search (113.26 s against 107.9
to 108.5 s in the five other runs), a stage this build does not change. The CSV export equals the pin in all 18
runs. Indicative, the test lock's heavy lane beside other agents' commands (the base against a710a44f, the same
search code but for the fall-back's log line), medians of the whole search and of step 1: the steep square
151.5 → 163.4 s and 9.44 → 11.20 s, the coast 100.3 → 89.2 s and 29.5 → 25.3 s, the circle 9.68 → 10.10 s and
0.61 → 0.62 s.

### `joined<n>.npy` and `filled<n>.npy` (measured, not built here; removed since C9's build)

A neighbour's pixels (`joined0.npy` ...) and a second or later fallback's (`filled1.npy` ...), 1 B per pixel of the
area each. None of the three cases makes one, nor would a wide box of 1 217 Mpx with one fallback and no neighbour
(read from its plan, not run): they take nothing there. Where they are made, the last reader of `joined<n>.npy` is `fill_from_neighbours`
itself (`_mark_rows` and the union into `joined.npy`), of `filled<n>.npy` `_terrain_sources` at the end of the gap
filling; no tile reads either. Removing them would be a small change (effort low: two removals, both readers already
done) for about 126 MB per such grid on the coast's 126 Mpx [estimate, not measured]; left for the user to decide.

## Step 1's strips side by side on threads (2026-12-07 and 08, the search limits task)

The sixth build of docs/search-limits/spec.md (section 5.6, C9; the user's choice "Web and command line"). In a
tiled search's step 1 (`prepare_data(strips=True)` with tiles) the passes whose strips do not depend on one another
run on several threads of the standard library, and each pass takes its strips' results in the strips' order
(`sources.filling.imap_strips`): the gap filling's `_gaps_rows`, the count of `_fill_gaps_rows`, the slopes, the two
passes of `_select` (through `_StripChunks`), the rings and the fill of `_fill_rows`; the sea and the with-data
passes of `_fill_water_rows`; the candidates of `fill_shore_from_surface`; the strips of `shore_segments` and
`terrain_origins`; `near_rows`; `search._share_rows`; `obstacles.obstacle_surface`'s blocks. The mosaics, the labels
and `ndimage.median`, the lakes' levels, the shore's reach loop, rasterio's `shapes`, the border gaps and the flushes
stay serial (the specification gives each reason). The threads are `search.strip_threads`: the line search's
(`--threads`, or the CPUs of a container's quota, read from cgroup v2's `cpu.max` and, where that file is absent,
from cgroup v1's `cpu.cfs_quota_us` over `cpu.cfs_period_us`), at most `search.STRIP_THREADS_MAX` (8), also with a
larger `--threads` (the user, 2026-12-08: "Cap at 8, restate"). One grid, a country tile and every other caller of
`prepare_data` keep one thread; at one thread the same strips run as a plain loop, without a pool. Every file step 1
leaves and every result are byte for byte the same at any number of threads. On a cgroup v1 host with a quota the
pair search's threads follow the quota too: its seconds may change there, never its results.

The work folder: each neighbour's mask (`joined0.npy` ...) and each later fallback's (`filled1.npy` ...) now leave
after their last reader (`search._remove_steps`; `search.OWN_GRIDS` names them for the fall-back at the end of step
1), 1 B per pixel of the area each where they are made; the unions `joined.npy` and `filled.npy` stay. A resumed
search makes step 1's grids again, so nothing reads them later.

### How it was measured

The development PC only. The task's reference cases (the steep 50 km² square in 4 tiles, 15 strips; the Gozo coast
in 6 tiles, 31 strips; a 1 km circle, one grid, which the build leaves on one thread) and a border case on real
data (a box of 32.9 km² across the Morava, source `slovakia`, 49 Mpx in 12 strips, a neighbour filling in 10 of them
and a fallback in all 12; it finds no line on both sides, refused `no_lines`), each run as the public worker's
compute phase with 7 threads unless said and numba's cache warm. Three sides: `main`'s search code (3b6790a6), the
build's (18b54ef1), and the build with its strips forced to one thread by a wrapper outside the tree ("the strips at
one thread" below: no code changed; every such run recorded one thread for `prepare_data`). The measure of
docs/search-limits/spec.md, section 2: the medians, and the spread of the base's runs of the day. Every figure in
this section is measured unless it is marked indicative.

#### Step by step (exclusive lane, 2026-12-08)

The single searches, 12:38 to 13:56, nothing else in the lock and the user's state free: three pairs a case in
rotated orders. Medians without -> with, the spread of the unchanged runs in brackets:

| Case | Whole search, s | Step 1, s | CPU, s | Peak working set, MB |
| --- | --- | --- | --- | --- |
| The 1 km circle (one grid) | 9.51 -> 9.51 (0.25) | 0.597 -> 0.598 (0.012) | 16.97 -> 16.62 | 646 -> 648 |
| The coast | 62.91 -> 54.58 (3.65), −13.2 % | 25.61 -> 17.06 (1.17), −33.4 % | 185.39 -> 194.36 | 3 761 -> 3 614 |
| The steep square, 7 threads | 127.53 -> 124.35 (1.69), −2.5 % | 11.19 -> 8.32 (1.36), −25.7 % | 678.33 -> 678.84 | 3 210 -> 3 210 |
| The steep square, 2 threads | 298.72 -> 294.49 (15.21), no change | 12.72 -> 9.93 (1.02), −21.9 % | 554.94 -> 552.17 | 3 198 -> 3 199 |
| The border case | 39.28 -> 33.76 (2.60), −14.1 % | 24.76 -> 20.42 (1.25), −17.5 % | 83.41 -> 89.45 | 1 361 -> 1 563 |
| Step 1 alone at one thread, the coast | 28.76 -> 28.60 (0.99) | 28.20 -> 28.04 (1.00), no change | 26.39 -> 26.22 | 2 913 -> 2 913 |
| Step 1 alone at one thread, the steep square | 11.83 -> 11.84 (0.09) | 11.49 -> 11.48 (0.08), no change | 11.22 -> 11.25 | 1 506 -> 1 506 |

- No whole search and no step 1 is slower; at one thread the new path costs nothing.
- **The strips at one thread are the base**, in seconds and in CPU seconds: the coast 62.91 -> 62.75 s, step 1
  25.61 -> 25.42 s, CPU 185.39 -> 184.89; the steep square 127.53 -> 127.10 s, step 1 11.19 -> 11.16 s.
- **CPU seconds** (reported, the specification's second condition): the coast +4.8 % (+9.0 s), the border case
  +7.2 % (+6.0 s), the steep square and the circle no change. They follow the strips' threads (with the strips at
  one thread the coast's are −0.3 %). The specification's figure (5.6, "Its cost in CPU", indicative) was step 1
  32.0 → 39.0 CPU seconds on the coast and a whole coast search 193 → 200; measured here +9.0 s on the whole search,
  said to the user at the gate.
- **The first measurement** (2026-12-07, the build's earlier code abc7b6a9 against the same base, two batches of
  three pairs pooled; a GPU sampler of another task ran beside these batches, both sides alike): the coast 63.66 ->
  55.91 s (2.15), step 1 25.34 -> 18.58 s, CPU 186.22 -> 195.64; the steep square 123.65 -> 121.37 s (5.61), step 1
  10.73 -> 7.70 s; the circle 9.42 -> 9.38 s (0.17). Three rows of stages the build does not touch read slower
  there: the steep square's estimate's pass 15.24 -> 15.74 s (0.46), the circle's step 4 0.0570 -> 0.0605 s and its
  finding anchors 0.0215 -> 0.0225 s; with two searches at once the steep square's step 2 (below). The user
  (2026-12-08): "Find the cause first", so the final batches carry the third side. None of the three single-search
  rows came back: 15.70 -> 15.71 s (0.26), 0.0600 -> 0.0580 s and 0.0230 -> 0.0210 s (0.0010).
- **Eight rows of the final batch fail the spread by 2 to 80 ms**, in stages the build does not touch; no row
  fails twice in the same case, but two kinds of row recur: the free-rings kernel's call statistics (two cases, by
  different statistics) and finding anchors (the circle in the first measurement, the coast now). The user passed them (2026-12-08, "They pass"), with the two rows above that did not come back: the
  circle's "step other" 0.0610 -> 0.0630 s (0.0020), its `view_columns` 0.0521 -> 0.0540 s (0.0013) and its
  free-rings kernel's median call 0.1018 -> 0.1062 s (0.0002; its six calls together 0.5696 -> 0.5616 s); the
  coast's finding anchors 0.8450 -> 0.8570 s (0.0070); the steep square's free-rings kernel's largest call 0.1662 ->
  0.1715 s (0.0037); the border case's step 2 6.71 -> 6.79 s (0.07), step 3 0.1090 -> 0.1200 s (0.0050) and anchor
  pairs 0.0220 -> 0.0310 s (0.0000). The two of them measured with the strips at one thread fail the same way
  there (the coast's finding anchors 0.8580 s, the steep square's largest call 0.1771 s): they do not follow the
  strips' threads. The free-rings kernel's sums and the stage "free directions" do not fail in any case.

Step 1 per part, the base against the build at 1, 2, 4 and 7 threads (2026-12-08, `prepare_data`'s calls timed
in the process, medians of three rounds; **the heavy lane beside other agents' commands: indicative**). `--threads`
sets the search's threads; the base's step 1 has no strip threads, so only numba's and GDAL's follow it there:

| `prepare_data`, s | 1 thread | 2 threads | 4 threads | 7 threads |
| --- | ---: | ---: | ---: | ---: |
| the coast, base | 32.20 | 31.93 | 27.27 | 28.61 |
| the coast, build | 33.14 | 25.27 | 21.79 | 18.01 |
| the coast's CPU, base | 26.55 | 29.41 | 26.09 | 27.12 |
| the coast's CPU, build | 25.92 | 28.30 | 31.70 | 36.53 |
| the steep square, base | 12.05 | 12.44 | 9.89 | 10.02 |
| the steep square, build | 12.24 | 10.23 | 7.09 | 7.28 |
| the steep square's CPU, base | 11.02 | 13.12 | 11.78 | 12.50 |
| the steep square's CPU, build | 11.02 | 13.34 | 12.97 | 17.97 |

The coast's parts at 7 threads, base -> build, wall and CPU seconds: the gap filling (its chain of passes) 12.28 ->
6.55 and 14.12 -> 19.28; `shore_segments` 4.10 -> 2.54 and 4.08 -> 5.11; `obstacle_surface` 1.28 -> 0.43 and 1.27 ->
2.23; `fill_water` 1.59 -> 2.04 (its lakes' levels noisy; its sea part gains) and 0.88 -> 1.69; the terrain sources
1.07 -> 0.73 and 1.06 -> 1.41; `fill_shore_from_surface` 1.03 -> 0.81 and 0.66 -> 1.27; `_share_rows` 0.64 -> 0.21
and 0.64 -> 1.28; `near_rows` 0.41 -> 0.08 and 0.41 -> 0.52. The parts off the strips' threads (the mosaics, the
water body and sea masks, the terrain statistics) move alike on both sides, their CPU seconds within 0.2 s. So step
1's extra CPU seconds are in the threaded passes only, +9.4 s on the coast at 7 threads (of it the gap filling +5.2
s) and +5.5 s on the steep square (+3.5 s), rising with the threads (the coast's 25.9, 28.3, 31.7, 36.5 s at 1, 2,
4, 7): the threads' overhead and the halo rows each strip reads again. Whether `fill_from_neighbours`' pass gains is
not shown by these parts: on the coast it takes nothing, on the steep square 0.6 to 0.7 s with no gain.

### Two searches at once

The steep square beside the coast, started together in one Linux container of 7 CPUs, each with 7 threads, the
repository's image built from each commit, the exclusive lane. Three batches, all of them named here with their
numbers, as the user's answer "They pass" (2026-12-08) was offered:
- **The first measurement** (2026-12-07, abc7b6a9 against the base; four pairs, then four more; the other task's
  GPU sampler beside them, both sides alike). Over eight pairs the steep square 160.64 -> 159.69 s (22.74), the coast
  88.18 -> 86.23 s (27.13); CPU seconds 609.49 -> 614.31 and 157.69 -> 166.98. The steep square's step 2 24.61 ->
  26.00 s over the first four pairs (spread 0.87: it fails), 24.61 -> 25.78 s over eight (3.08).
- **The batch of 2026-12-08, 14:28 to 15:15** (18b54ef1, the base and the strips at one thread, four turns a side,
  rotated): in ten turns of twelve step 1 ran about twice as slow as in the first measurement, on every side, the
  base's too, from a cause not found. It is not read. Its medians as measured, base -> build (the strips at one
  thread): the steep square 173.20 -> 168.47 s (170.61), its step 2 24.00 -> 25.71 s (22.54); the coast 104.09 ->
  94.82 s (98.80), its CPU seconds 155.99 -> 165.88 (156.45).
- **The batch repeated, 2026-12-08, 16:20 to 17:05** (the user: "Repeat with snapshots"; the same twelve turns): by the
  rule written before it, the first turn of the base and of the strips at one thread ran slowed (the build's first
  turn was 0.05 s under its line). Read twice by a rule written before it: (a) all twelve turns, (b) the
  turns not slowed (the first turn of the base and of the strips at one thread left out). Medians base -> build, the
  base's spread in brackets; the strips at one thread after the semicolon:

| | (a) all twelve | (b) not slowed |
| --- | --- | --- |
| The steep square, whole search, s | 158.48 -> 157.64 (12.03), no change; 157.96 | 158.03 -> 157.64 (2.08), no change; 155.71 |
| its step 1 | 13.59 -> 11.70; 14.36 | 13.54 -> 11.70 (1.04), pass; 12.84 |
| its step 2 | 24.19 -> 25.14 (3.53), no change; 23.33 | 25.27 -> 25.14, no change; 23.04 |
| its anchor prominence and drop | 10.87 -> 11.48 (2.75), no change; 10.01 | 11.64 -> 11.48, no change; 10.73 |
| its finding anchors | 0.419 -> 0.663 (0.049), **fails**; 0.460 | 0.415 -> 0.663, **fails**; 0.505 (fails too) |
| its sag estimator table | 1.58 -> 1.65 (0.06), **fails**; 1.62 | 1.59 -> 1.65, **fails**; 1.61 |
| its estimate's pass | 20.69 -> 22.09 (3.25), no change; 21.14 | 20.48 -> 22.09 (1.23), **fails**; 20.83 |
| its CPU seconds | 613.40 -> 617.40 (10.63), no change | 613.13 -> 617.40 (2.73), **fails**, +0.7 % |
| The coast, whole search, s | 84.67 -> 81.37 (13.50), no change; 85.91 | 83.79 -> 81.37 (1.83), pass; 82.74 |
| its step 1 | 30.73 -> 25.94; 31.29 | 30.68 -> 25.94 (0.26), pass; 28.71 |
| its step 2 | 27.49 -> 26.86, no change | 26.93 -> 26.86, no change |
| its sag estimator table | 1.65 -> 1.75 (0.05), **fails**; 1.69 | 1.65 -> 1.75, **fails**; 1.76 (fails too) |
| its step 4 | 5.06 -> 6.22 (1.92), no change | 4.79 -> 6.22 (0.58), **fails** |
| its anchor prominence and drop | 4.54 -> 4.88 (0.65), no change | 4.53 -> 4.88 (0.17), **fails** |
| its pair kernel, all calls | 5.17 -> 6.12 (0.97), no change | 5.39 -> 6.12 (0.65), **fails** |
| its CPU seconds | 158.90 -> 166.06, **fails**, +4.5 % | 157.96 -> 166.06, **fails**, +5.1 % |

- **No whole search is slower with two at once** in the two batches that are read: the first measurement, and the
  repeated batch in either reading.
- The first measurement's row, the steep square's step 2, does not fail in the repeated batch (24.19 -> 25.14 s, (a);
  25.27 -> 25.14 s, (b)), nor does its prominence stage. With the strips at one thread that step is the lowest of the
  three sides in the repeated batch.
- Single stages of a few tenths of a second to 1.6 s fail the base's spread on one case or the other, most of them
  only in reading (b), whose spread comes from three turns; two of them fail with the strips at one thread too (the
  steep square's finding anchors and the coast's sag table, both in (b)). The user passed the rows of two searches
  at once (2026-12-08, "They pass").
- The CPU seconds at once follow the strips' threads as alone: the coast +4.5 % in (a) (+6.3 % in the batch that was
  not read, with the strips at one thread +0.3 % there).
- Each search's CSV export was equal on every side in every turn of the repeated batch: the steep square's 64bd6a05
  (also the Windows pin), the coast's d117b1ad (in that image; the Windows pin is dfe5bbfd).

### Memory

- **Each strip thread holds its own strip's arrays.** The largest step of one thread is the gap filling's slopes
  pass from 1 to 2 threads: +85 MB on a band of 7 strips, +84 MB on the coast (the traced heap's peak,
  tracemalloc, measured), about 21 B per pixel of a strip (`filling.STRIP_PX`, computed). At `STRIP_THREADS_MAX` (8)
  the coast's slopes pass holds +527 to +559 MB above one thread, about 0.55 GB (measured). The rule and the
  specification state step 1's memory as about 23 B per pixel of the area plus that share per strip thread beyond
  the first (the user, 2026-12-08: "Cap at 8, restate"); the plan does not count it.
- The process's peak working set (the table above): the border case 1 361 -> 1 563 MB at 7 strip threads, inside
  that share; the coast 3 761 -> 3 614 MB and the steep square equal.

### The real cases and equal results

- **The border case** (above; hashed on the build's earlier code abc7b6a9): every file step 1 leaves and every other
  part of `Data` at 1, 2, 4 and 7 threads equal to the base's, but for `joined1.npy`, which only the base leaves (the
  build removes the numbered masks); the whole search refused alike (`no_lines`, 185 419 anchors, the same funnel)
  at every thread count.
- **The Gozo coast** (one fallback filling in 26 of its 31 strips; abc7b6a9 too): step 1 equal at 1, 2, 4 and 7
  threads; the CSV export dfe5bbfd and the funnel equal.
- **A real chain of two fallbacks** (the user asked for one): Squamish, source `canada`, an area 5.4 km wide and
  2.2 km high in 5 strips (the fifth of 2 rows) and 18 tiles of 1 000 m; the second fallback, MRDEM-30, fills land in
  5 of 5 strips, the first, HRDEM at 2 m, 14 325 pixels; the neighbour fills none. Step 1 equal to the base's at 1, 2, 4 and 7
  threads (every file but the numbered masks the build removes, `filled1.npy` and `joined0.npy`); the whole
  search's CSV export equal in all five runs (b9075f2c, 22 039 lines kept, the same funnel). For it 13.4 MB of
  NRCan's HRDEM blocks were fetched on the user's word (Open Government Licence – Canada 2.0, no key, no cost).
- The final code (18b54ef1): the coast's and the steep square's step 1 files and parts equal to the base's at
  `--threads` 1, 2, 4, 7, 8 and 16 (16 takes 8 strip threads, and its step 1 equals 8's); the CSV export and the
  funnel of the three reference cases equal at 1, 2, 4, 7 and 16 (the circle 6e6cebd5, the coast dfe5bbfd, the steep
  square 64bd6a05). In the repository's image (Linux): step 1's files
  equal at 1 and 7 threads for the coast and the steep square.

## Huge pages for the worker's own memory (2026-12-05, the search limits task)

The user's choice of 2026-12-05: the worker's environment in compose.yaml holds
`GLIBC_TUNABLES: glibc.malloc.hugetlb=1` (docs/deployment.md, "Cores and memory"). With it glibc asks the kernel
for transparent huge pages (`madvise`) for the memory it hands out itself, where the host's
`/sys/kernel/mm/transparent_hugepage/enabled` is "madvise" (Ubuntu's default). Only there: glibc 2.41 reads that
setting itself and asks only under "madvise" (`do_set_hugetlb` in its `malloc/malloc.c`); with "always" the kernel
gives huge pages to every large enough block anyway and the line changes nothing, with "never" there are none. Not
search code: the results do not change, and the line holds for every process of the worker's container (a phase's
process is started by `multiprocessing`'s "spawn" and inherits the worker's environment).

Which memory gets huge pages under "madvise" (read in the image: Debian 13, glibc 2.41, Python 3.15.2, NumPy 2.5.4,
numba 0.68.0; measured with one 256 MB block of each kind, MB in huge pages and the page faults to fill it):

| Kind of memory | Asks today? | Without the line | With it |
|---|---|---|---|
| a NumPy array made in Python (`np.empty`, `np.zeros`, a copy) | yes: NumPy's own switch (`NUMPY_MADVISE_HUGEPAGE`, unset means on), large blocks only | 254 MB, 640 faults | 254 MB, 640 faults |
| an array made inside a numba kernel | no: numba's runtime takes plain `malloc` and has no setting for it | 0 MB, 65 537 faults | 254 MB, 640 faults |
| other `malloc` memory (a `bytearray`) | no | 0 MB, 65 537 faults | 254 MB, 640 faults |
| a plain anonymous `mmap` that asks for nothing | no | 0 MB | 0 MB |
| a memory map of a `.npy` file (the work folder's grids) | cannot: file-backed | 0 MB | 0 MB |

So the line changes what numba's kernels allocate for themselves, glibc's other large blocks and its heap (which
then grows in huge-page steps: a 3 MB array made in a kernel came from a heap with 30 MB in huge pages, against 0
without the line); NumPy's large arrays already have their pages. A NumPy array of 3 MB made in Python gets none
with or without the line (measured: 0 MB both ways).

### How it was measured

This section holds the development PC's measurements only. The two reference cases of the task (the steep 50 km²
square in 4 tiles, the coast of Gozo in 6 tiles), each run as the public worker's compute phase (the public limits,
a compute slot's budget of 5.63 GB, 7 threads, a warm-up first, no compilation in any run) in the repository's
image (main 07af31ad) in a Linux container shaped as the worker. The Docker machine (cgroup v1) had its `enabled`
set to "madvise" for the runs, as Ubuntu's default (its own value is "always"; `defrag` "madvise", unchanged), and back
afterwards. One exclusive command of the test lock (2026-12-05, 54 min, alone in the lock): three rounds, the
settings' order rotated in each, three runs per setting and case; medians, the range in brackets. The measure: the
median with the line under the median without it, and every run with it under every run without it for the
stage named as the gain.

| Stage (s) | Steep square: without | With the line | Coast: without | With the line |
|---|---:|---:|---:|---:|
| the search | 161.23 (160.68 to 162.80) | 159.17 (158.91 to 159.67) | 88.75 (86.83 to 90.50) | 83.00 (82.68 to 83.94) |
| step 1 | 7.68 (7.04 to 7.72) | 7.34 (6.99 to 8.09) | 22.78 (22.16 to 25.79) | 20.91 (20.59 to 21.69) |
| the estimate's pass | 18.04 (17.36 to 18.16) | 18.05 (17.90 to 18.08) | 7.66 (7.06 to 8.32) | 7.29 (6.91 to 7.94) |
| the access mark | 13.53 (13.16 to 13.56) | 13.37 (12.87 to 13.44) | 39.68 (38.77 to 40.06) | 36.38 (36.04 to 38.16) |
| tile loop: prominence and drop | 8.71 (8.57 to 8.75) | 7.75 (7.64 to 7.78) | 4.31 (4.04 to 4.36) | 3.86 (3.83 to 4.50) |
| tile loop: free directions | 11.75 (11.57 to 12.49) | 11.74 (11.51 to 11.85) | 1.86 | 1.85 |
| tile loop: anchor pairs | 91.27 (90.95 to 91.45) | 90.47 (89.95 to 91.07) | 6.41 | 6.43 |
| tile loop: the rest | 3.21 | 3.22 | 0.83 | 0.84 |
| saving | 1.64 | 1.63 | 0.33 | 0.32 |

The steep square 161.2 → 159.2 s (−2.1 s, −1.3 %), about half of it the tile loop's prominence and drop (every run
with the line at least 0.79 s under every run without it). The coast 88.8 → 83.0 s (−5.8 s, −6.5 %; every run with
the line at least 2.89 s under every run without it); by medians the access mark (39.7 → 36.4 s) and step 1
(22.8 → 20.9 s), but that split is not steady: the access mark's difference shows in two rounds of three only, and
step 1's extra seconds without the line sit in a different stage in each run. The steep square's 2 s are 1.3 % with
a spread of 1.3 % between its unchanged runs: the groups do not overlap, but three runs each is all there is.

| Memory (MB, this PC's container) | Steep square: without | With the line | Coast: without | With the line |
|---|---:|---:|---:|---:|
| anonymous memory, peak | 3 091 (3 083 to 3 126) | 3 113 (3 098 to 3 121) | 4 063 (3 856 to 4 082) | 4 052 (3 971 to 4 052) |
| of it in huge pages, peak | 1 596 | 2 692 | 3 320 | 3 634 |
| page faults of the largest prominence call | 564 623 | 10 294 | 184 753 | 8 691 |
| page faults of the access mark's largest call | 681 737 | 60 154 | 2 289 264 | 266 680 |

The anonymous memory stays within 1 % in both cases. Results equal: all nine runs of the steep square 799 408
lines and the same CSV export (sha256 64bd6a05…), all nine of the coast 150 986 lines (d117b1ad…, the Linux
image's), in every setting. The Docker machine's counters over all 18 runs: huge-page fallbacks
(`thp_fault_fallback`) 0, compaction stalls (`compact_stall`) 0.

### Compared and not taken

- **The host's "always"** (`enabled` set for the whole host, a step of `deploy/vps.sh` with a file in
  `/etc/tmpfiles.d/` to keep it over a reboot): measured in the same command, the steep square 160.00 s
  (159.58 to 160.05; its runs overlap the line's) and the coast 86.04 s (85.21 to 88.39; its runs overlap those
  without the line: the coast's access mark stays at 39.95 s, why is not shown). It wins less on the coast, holds for
  every process of the host (memory touched sparsely then grows in 2 MB steps) and is lost at a reboot without the
  file. Not taken.
- **A request of our own in the code** (the kernels' large arrays made with NumPy outside them and passed in, or a
  `madvise` call on them): not measured; effort medium to high (the kernels' signatures, every large allocation
  inside a kernel, results pinned by the regression set), at best the prominence stage's part of the line's gain.
  Not taken.

### Not covered by these measurements

- The public server: this section holds the development PC's numbers only. The direction is expected to hold there
  (the same image); the size need not, a rented virtual machine's cost of a page fault or a missed address
  translation is its own.
- Its behaviour when the host has little free memory beside a search: with `defrag` at "madvise" a block that asks
  may make the kernel compact memory before it answers (the kernel's documented rule, not observed here), which can
  cost seconds instead of winning them; docs/deployment.md, "Cores and memory", names the counters to watch.
- Other cases: a search near its memory budget, a country layer's count, a download.

### Two searches at once

The steep square and the coast started together in one container of 7 CPUs and two compute slots' memory
(11.26 GB), each search with 7 threads and a slot's budget, the image of main 07af31ad, the Docker machine at
"madvise" as above (2026-12-05, exclusive commands of the test lock). Seven pairs: three first (the orders without,
with; with, without; without, with), then four more starting with the line, because the first three alone showed
step 1 and the estimate's pass slower with the line in both searches, and the coast's steps 3 and 4 too (in two of
the line's three runs, side by side in time). Medians of all seven runs a side, the range in brackets; a difference
counts when it is larger than the range of the runs without the line.

| Stage (s) | Steep square: without | With the line | Coast: without | With the line |
|---|---:|---:|---:|---:|
| the search | 194.73 (194.15 to 197.26) | 194.11 (190.51 to 195.22) | 99.03 (96.40 to 100.33) | 97.39 (94.41 to 104.80) |
| step 1 | 10.98 (10.27 to 11.60) | 11.46 (10.46 to 12.95) | 26.45 (25.54 to 28.57) | 26.97 (24.30 to 31.34) |
| step 2 | 28.19 (27.43 to 28.92) | 26.31 (25.64 to 28.14) | 47.09 (46.07 to 50.08) | 45.32 (43.79 to 46.53) |
| step 3 | 147.72 (146.56 to 149.26) | 147.18 (146.33 to 148.60) | 19.00 (18.76 to 20.02) | 19.93 (18.66 to 22.41) |
| step 4 | 5.96 (5.84 to 6.96) | 5.95 (5.78 to 6.51) | 4.41 (3.94 to 6.03) | 4.81 (4.19 to 5.73) |
| the estimate's pass (its own call, inside the steps) | 23.76 (22.92 to 24.64) | 24.20 (23.57 to 26.70) | 9.08 (8.39 to 9.97) | 10.41 (8.78 to 12.40) |
| prominence and drop (inside step 2) | 9.47 (9.04 to 9.99) | 8.71 (8.60 to 9.05) | 4.70 (4.58 to 5.01) | 4.31 (4.13 to 4.69) |
| the search's CPU seconds | 588.2 | 584.1 | 137.5 | 135.4 |

- **The whole search does not change**: the steep square −0.6 s, the coast −1.6 s, both inside the range of the
  runs without the line. One search alone gains (above); beside another search no gain is shown.
- **No stage is slower by more than that range**, with all seven pairs. Six medians in four stages lie above
  without counting as a change, and are named: step 1 (+0.5 s in both searches), the coast's step 3 (+0.9 s) and
  step 4 (+0.4 s), and the estimate's pass (the steep square +0.4 s; the coast's 9.08 → 10.41 s is the clearest:
  five of its seven runs with the line lie above every run without it). On the coast about 1.1 s of that sits in
  the call that copies a tile's window of the area's grids into the work folder (`_estimate_tiles/_tile_data`: it
  reads the grids through memory maps, copies each strip into a new array and writes the tile's files; medians 3.4
  and 4.5 s, two runs with the line under every run without it); the steep square's +0.4 s is not in that call.
  Whether the reading, the copying or the writing waits is not shown by these runs. The computing calls are equal
  or lower with the line (step 2 −1.9 and −1.8 s, prominence and drop −8 % in both), and so are the CPU seconds.
- **Memory and the kernel's counters** (read in the last four pairs): `memory.failcnt` 0 in all eight runs; the
  container's major faults 8 580 without and 9 745 with the line by medians (the runs without: 6 510 to 11 924);
  its page faults 12.0 million without, 7.1 million with; on the Docker machine no direct reclaim, no allocation
  stall, no compaction stall and no huge-page fallback in any run. Each search's own peak (`ru_maxrss`, medians of
  seven): the coast 5 184 and 5 182 MB, the steep square 3 916 and 3 934 MB (+0.5 %).
- Results equal in all 28 searches (799 408 lines, 64bd6a05…; 150 986 lines, d117b1ad…).

## Two memory arenas for the web process (2026-12-16)

The user's choice of 2026-12-16: the web service's environment in compose.yaml holds `MALLOC_ARENA_MAX: "2"`
(docs/deployment.md, "Cores and memory"); the worker's is unchanged.

The web process's memory with glibc's default arenas and with two (`MALLOC_ARENA_MAX=2`, compose.yaml), measured
2026-12-16 in a container at 1 GB and 1 CPU under 15 minutes of requests answered in the pool's threads, the largest
answers the app makes, one run each: default, it climbed in steps to about 730 MB and levelled there (peak 819 MB);
with two arenas it stayed near 315 MB (peak 449 MB); with one, 3 minutes, near 250 MB. The answers were the same.
glibc gives each thread an arena of its own (up to 8 per core) and memory a thread freed stays with its arena. Only
the web service has the setting: the worker's kernels were not measured with it.

## The pair search's own schedule and the reducer's thread (2026-12-04 to 12-06, the search limits task)

The third build of docs/search-limits/spec.md (section 5.3, C5; the user's choice "Own schedule"). Two changes of
step 3, both without a change of any result:
- **The schedule.** The pair search's three parallel kernels (`linesearch._free_rings`, `_pairs`, `_evaluate`) no
  longer leave the split of their indices to numba's `prange`, which cuts them into one equal piece per thread before
  the work starts. Each kernel runs as many lanes as numba has threads (`_lanes`, read in Python and handed in as
  the kernel's last argument), and a lane takes the next grain of indices from one counter (`_fetch_add`; grains of
  `RING_GRAIN` 512 anchors, `PAIR_GRAIN` 16 anchors and `EVAL_GRAIN` 128 lines) until none is left: a lane whose
  anchors are cheap goes on with the anchors of a lane whose anchors are dear.
- **The reducer's thread.** With the square rule and no sink of a caller, the reducer and each part's end values
  work on a thread of their own (`samelines.Behind`, a queue of 2 parts) while the search's thread starts the next
  part's kernels. Nothing behind the queue starts a numba kernel.

### How it was measured

The development PC and its containers only. The reference cases of the task (a steep 50 km² square in 4 tiles,
799 408 lines kept of 32.7 million found; the coast of Gozo in 6 tiles, 150 986 lines; a 1 km circle, 1 889 lines)
and a 1.5 km circle with lines of 100 to 2000 m (885 851 lines kept of 62.6 million found; the same circle at 2 km
and at 1.75 km is refused on the base, at the estimate and by the early check at 1 585 696 lines), each run as
the public worker's compute phase (the public limits, a compute slot's budget of 5.63 GB, `grid_mpx_max` 64, 7
threads on 7 CPUs, the network blocked), on the base commit 07af31ad, on the schedule alone (9012561f) and on the
build (the search's code of bb01dbc2), one after the other. The image is the repository's Dockerfile built from
each commit, run on 7 CPUs with 5.63 GB, numba's workqueue layer, its numba cache filled with the three cases
before the first run that is read.

Everything but "The exclusive lane's pairs" below ran on the test lock's heavy lane, beside other agents'
commands: **those seconds are indicative.** The exclusive lane measured the build's final code afterwards; where
the two differ, its numbers hold.

### Step by step: the steep square

The calmest series (2026-12-04, 23:27 to 23:50; default layer: base, schedule, both, both, schedule, base):

| Step | Layer | Whole search | Step 3 | The stage "anchor pairs" | `_pairs`, all calls | `_evaluate`, all calls | `_free_rings` of the tile loop | The reducer's calls |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| the base | default | 145.8, 145.3 s | 107.8, 107.8 s | 84.8, 84.7 s | 54.2, 54.4 s | 14.7, 14.6 s | 9.31, 9.32 s | 7.46, 7.37 s |
| 1: the schedule | default | 126.8, 127.3 s | 89.3, 89.5 s | 66.9, 66.9 s | 39.1, 39.1 s | 12.2, 12.2 s | 9.01, 9.02 s | 7.42, 7.45 s |
| 2: and the reducer's thread | default | 126.8, 127.6 s | 89.2, 89.6 s | 66.7, 67.1 s | 44.9, 45.7 s | 12.2, 12.3 s | 9.03, 9.06 s | 7.42, 7.53 s, on their thread |
| the base | workqueue | 145.6 s | 108.1 s | 85.1 s | 54.8 s | 14.9 s | 9.33 s | 7.33 s |
| 1: the schedule | workqueue | 128.1, 128.7, 128.5 s | 89.9 s | 67.2 s | 39.5 s | 12.5 s | 9.25 s | 7.38 s |
| 2: and the reducer's thread | workqueue | 121.2, 126.5, 122.3 s | 83.7 s | 61.3 s | 40.7 s | 12.5 s | 9.04 s | 8.89 s, on their thread |

The schedule takes 18.5 s off the whole search on the default layer (−13 %) and 17.1 s under workqueue (−12 %, the
median of its three runs), all of it in step 3: `_pairs` 54 → 39 s,
`_evaluate` 14.6 → 12.2 s. Its CPU seconds on the default layer fall from 778 to 650 (step 3: 724 → 596); under
workqueue they stay (532 → 536).

**The reducer's thread gives nothing on the default layer in this series:** the reducer's 7.4 s leave the search's
thread, and `_pairs` takes 5.7 to 6.5 s longer beside it (39.1 → 44.9 and 45.7 s). Under workqueue `_pairs` takes
1.2 s longer and the whole search is 6.3 s shorter in the medians of three pairs (128.5 → 122.3 s, −4.9 %; step 3
89.9 → 84.1 s, the stage "anchor pairs" 67.4 → 61.3 s; the spread of the three runs without the thread 0.5 s, and
the second run with it, 126.5 s, has its excess outside step 3). The search's thread spent 0.35 to 0.42 s of a
search in the queue's `put` in the series of this section (0.15 to 0.51 s in the three pairs below, both layers), all but 0.03 s
of it in one wait of its 1 374 parts.

The cause of the default layer's `_pairs` seconds is not measured; a hint, two pairs on 2026-12-05 (02:17 to 02:26,
in the order schedule, both, both, schedule, no other command beside them): with `OMP_WAIT_POLICY=PASSIVE`, where
the default layer's threads sleep after a parallel region instead of spinning, the thread gives the default layer
what it gives workqueue (128.3 and 127.7 s without it, 121.6 and 121.8 s with it; `_pairs` 40.4 → 41.5 s). The
schedule alone takes there 534 and 537 CPU seconds in place of 650, for 128.3 and 127.7 s against the 126.8 and
127.3 s of three hours earlier with the spinning threads. A search sets no wait policy (the country layer's workers
set PASSIVE: Round 5 above); this build changes neither.

Medians with the thread above those without it by more than the spread of the runs without, in the three series of
the thread alone, all of them (two runs a side on the default layer, three under workqueue; none is explained):
- With the passive wait: step 4, 4.34 → 4.40 s (+0.06 s; spread 0.002), step 5, 1.92 → 1.97 s (+0.05 s; spread
  0.016), the stage "anchor prominence and drop", 6.30 → 6.32 s (+0.02 s; spread 0.012), and the sag table, 1.244 →
  1.249 s (spread 0.001).
- The calm series on the default layer: the stage "anchor prominence and drop", 6.34 → 6.40 s (+0.06 s; spread
  0.009).
- Under workqueue: no step and no stage; the calls named below.

The workqueue rows' whole search is three runs each: the first in the series above, the two others on 2026-12-05,
01:12 to 01:21, in the order both, schedule, schedule, both, with no other command beside them; their other columns
are the first run's. On its thread the reducer's median call takes 0.0040 → 0.0044 s and its largest 0.485 → 0.526 s;
the median call of `_pairs` beside it 0.0222 → 0.0225 s and its largest 0.049 → 0.054 s, each above the spread of
the three runs.

### Three pairs per case

2026-12-04, 21:17 to 22:10, in the order base, build; build, base; base, build. Other commands ran beside nearly
every run, so the spread is that of all three unchanged runs, whatever ran beside them.

| Case | Stage | Without (s) | With (s) | Median without | Median with | Spread of the unchanged | By the measure |
|---|---|---|---|---:|---:|---:|---|
| the circle | whole search | 12.23, 10.81, 10.84 | 10.46, 10.65, 10.54 | 10.84 | 10.54 | 1.42 | no change |
| the circle | step 3 | 2.68, 2.62, 2.62 | 2.30, 2.52, 2.38 | 2.62 | 2.38 | 0.06 | pass |
| the coast | whole search | 102.97, 101.62, 100.80 | 110.92, 99.68, 102.97 | 101.62 | 102.97 | 2.17 | no change |
| the coast | step 2 | 49.72, 49.79, 49.10 | 61.25, 50.18, 51.38 | 49.72 | 51.38 | 0.70 | above the spread (below) |
| the coast | step 3 | 14.78, 14.27, 14.08 | 11.96, 12.21, 11.73 | 14.27 | 11.96 | 0.69 | pass |
| the steep square | whole search | 174.94, 169.41, 178.59 | 149.04, 147.26, 154.63 | 174.94 | 149.04 | 9.18 | pass |
| the steep square | step 3 | 127.50, 121.02, 127.73 | 99.12, 98.94, 105.16 | 127.50 | 99.12 | 6.71 | pass |
| the steep square, workqueue | whole search | 175.05, 172.96, 169.49 | 141.56, 139.03, 142.17 | 172.96 | 141.56 | 5.56 | pass |
| the steep square, workqueue | step 3 | 125.75, 124.59, 120.48 | 92.80, 91.31, 92.26 | 124.59 | 92.26 | 5.27 | pass |

The stages the build touches, the medians without → with (the spread of the unchanged):

| Case | Free directions (step 2 and the estimate) | Anchor pairs | The estimate's pass | `_free_rings`, median call | `_pairs`, median call | `_evaluate`, median call |
|---|---:|---:|---:|---:|---:|---:|
| the circle | 0.775 → 0.621 s (0.018) | 0.375 → 0.303 s (0.035) | none: one grid | 0.136 → 0.108 s | 0.0041 → 0.0033 s | 0.0017 → 0.0016 s |
| the coast | 4.01 → 3.06 s (0.10) | 6.78 → 5.50 s (0.12) | 8.30 → 7.70 s (1.42) | 0.103 → 0.077 s | 0.0112 → 0.0099 s | 0.0128 → 0.0108 s |
| the steep square | 22.45 → 20.35 s (0.30) | 99.64 → 73.65 s (6.29) | 18.99 → 17.75 s (0.48) | 0.163 → 0.150 s | 0.0351 → 0.0272 s | 0.0095 → 0.0074 s |
| the steep square, workqueue | 22.58 → 20.43 s (2.24) | 96.65 → 66.35 s (5.08) | 19.53 → 17.98 s (1.21) | 0.167 → 0.151 s | 0.0341 → 0.0246 s | 0.0100 → 0.0075 s |

The 1.5 km circle with lines up to 2000 m, one pair (22:02 to 22:10): 259.6 → 206.4 s, its step 3 244.6 → 192.6 s
(`_pairs` 73.0 → 58.3 s, `_evaluate` 135.1 → 124.1 s, the reducer's calls 22.5 → 19.4 s).

Medians with the build above those without it by more than the spread, all of them:
- The coast's step 2, +1.66 s. It sits in the access mark (`access._answers`: 35.35, 35.33, 35.12 s without, 45.86,
  35.62, 36.69 s with), a module the build does not change; in the image the coast's step 2 went the other way
  (47.7 → 44.8 s), and the steep square's step 2 in the calm series is 20.2 to 20.7 s on all three codes.
- The coast's step 5, 0.542 → 0.561 s (spread 0.012), and the largest single call of its `_pairs`, 0.083 → 0.115 s
  (the median call above).
- The steep square's sag table, 1.29 → 1.32 s (spread 0.02), under workqueue 1.29 → 1.42 s (0.05), and under
  workqueue the time outside the steps, 0.59 → 0.70 s (0.03). In the calm series they are 1.23 to 1.27 s and 0.33 to
  0.35 s on all three codes.
- The reducer's own calls under workqueue, 8.05 → 8.29 s summed (spread 0.19): on their thread they take longer than
  on the search's (the calm series: 7.33 and 7.38 → 8.89 s; the image at 7 threads: 6.75 → 7.83 s). Not explained.

The peak working set is equal within 2 MB in every pair (the steep square 3 209 MB, the coast 4 485 MB, the circle
504 MB, the 1.5 km circle 1 298 MB). `search.LINE_BYTES` was read once afterwards (the exclusive lane's pairs,
below).

### What the queue can hold

`search.memory_needed` does not count it, and it was not measured by itself. A part is the valid lines of one
evaluation: at most `SINK_PART` (1 048 576) lines of 144 B (`a1`, `a2` and the 14 `LINE_VALUES`), 152 to 176 B with
an end zone or A-frames (the zone margins: 8 B a zone, as many again with a surface model). Called directly, the
reducer has one part at a time. Behind the queue up to `Behind.DEPTH` + 2 = 4 exist: one in the reducer's hands,
`DEPTH` = 2 in the queue and one in the search's hands (being built, or waiting for a free place). That is three
more than before, at most 3 × 1 048 576 × 176 B = 0.55 GB.

The records hold the parts of a search, so its mean part, and the seconds its thread waited for a free place: the
steep square 1 374 parts of 23 824 lines on average (the wait above: the queue was full once), the coast 97 of
37 558 and the circle 3 of 10 107 (no wait: 0.002 s and less in all their `put`s), the 1.5 km circle 105 of 596 355,
about 0.1 GB each (no wait: 0.001 s). They do not hold the largest part of a search, nor how many parts existed at
once. The peak working set of every pair above is equal within 2 MB, the 1.5 km circle's too.

A counter on `Behind` for one run of each case (2026-12-05, the final code; it sees a part from its hand-in,
waiting for a place included, to the end of the reducer's call; a part still being built is not seen, and none is
built while one waits):

| Case | Parts | Largest part, lines | Most parts at once | Most lines at once |
|---|---:|---:|---:|---:|
| the steep square | 1 374 | 162 783 | 4 | 162 783 |
| the coast | 97 | 186 934 | 2 | 199 648 |
| the 1 km circle | 3 | 10 642 | 1 | 10 642 |
| the 1.5 km circle | 105 | 1 048 576 | 2 | 1 143 030 |

So the bound of four parts is reached in a real search (the steep square, with small parts), and so is a part of
`SINK_PART` lines (the 1.5 km circle); the two did not meet in one search: the most lines waiting at once were
1 143 030, 0.16 to 0.20 GB at 144 to 176 B a line.

### The image: 7, 4 and 2 threads

One pair each (2026-12-04, 22:20 to 22:48), the steep square, without → with:

| Threads | Whole search | Step 3 | `_free_rings`, all calls | `_pairs`, all calls | `_evaluate`, all calls | The reducer's calls |
|---:|---:|---:|---:|---:|---:|---:|
| 7 | 177.8 → 149.5 s (−15.9 %) | 136.3 → 106.8 s | 26.3 → 21.3 s | 69.5 → 54.8 s | 21.2 → 15.7 s | 6.75 → 7.83 s |
| 4 | 218.0 → 189.5 s (−13.1 %) | 170.0 → 145.9 s | 36.9 → 34.4 s | 88.3 → 75.6 s | 25.0 → 22.9 s | 6.76 → 7.27 s |
| 2 | 317.1 → 307.3 s (−3.1 %) | 272.0 → 261.8 s | 64.6 → 62.9 s | 144.3 → 142.1 s | 43.6 → 43.5 s | 6.84 → 7.27 s |

The coast at 7 threads: 91.3 → 85.9 s (step 3 15.0 → 12.5 s); the circle 7.4 → 7.0 s, 7.7 → 7.6 s and 9.5 → 9.2 s
at 7, 4 and 2. Two searches at once in one container of 7 CPUs, each with 7 threads, one pass: the steep square
202.3 → 159.7 s beside the coast 108.2 → 97.0 s.

### The exclusive lane's pairs (2026-12-05 and 12-06)

The measure of docs/search-limits/spec.md, section 2, on the test lock's exclusive lane, no other command beside any
run: three pairs a case of the base (07af31ad) and the build's final code (cc37f1b4), the medians, and the spread of
the runs without the build. A median with the build above the one without it by more than that spread fails by the
measure; inside the spread it is "no change". Without → with (the whole search's change; its spread):

| Case | Layer, threads | Whole search | Step 3 | The stage "anchor pairs" | CPU seconds |
|---|---|---:|---:|---:|---:|
| the steep square | default, 7 | 149.72 → 130.35 s (−12.9 %; 1.18) | 109.09 → 89.89 s | 85.45 → 67.00 s | 787.67 → 655.69 |
| the steep square | workqueue, 7 | 149.51 → 123.94 s (−17.1 %; 1.24) | 109.99 → 84.37 s | 86.71 → 61.71 s | 536.41 → 538.59 |
| the steep square | default, 4 | 192.05 → 167.39 s (−12.8 %; 2.66) | 153.48 → 128.45 s | 117.68 → 93.55 s | 646.72 → 555.97 |
| the steep square | default, 2 | 291.46 → 275.45 s (−5.5 %; 3.10) | 251.09 → 235.51 s | 185.76 → 172.10 s | 538.59 → 517.97 |
| the steep square in the image, six pairs | workqueue, 7 | 176.34 → 142.15 s (−19.4 %; 4.18) | 135.67 → 101.34 s | 105.52 → 75.59 s | 575.40 → 594.11 |
| the coast | default, 7 | 83.21 → 81.19 s (−2.4 %; 1.91) | 12.01 → 10.40 s | 5.92 → 5.12 s | 171.80 → 160.67 |
| the 1 km circle | default, 7 | 9.91 → 9.88 s (no change; 0.04) | 2.46 → 2.28 s | 0.345 → 0.297 s | 17.06 → 15.95 |

The image's row is two batches of three pairs (2026-12-05 and 12-06, the second in the opposite order); the first
alone read 176.80 → 143.11 s.

Two searches at once in one container of 7 CPUs, each with 7 threads, eight pairs in two batches of four: the steep
square 200.98 → 161.79 s (spread 11.63; step 3 150.32 → 114.55 s) beside the coast 107.38 → 103.08 s ("no change":
spread 21.89; step 3 21.85 → 20.07 s). Two of the eight coast runs with the build took longer than every run
without it (173.83 and 141.11 s; their step 1, which the build does not change, 73.03 and 57.02 s against a median
of 31.32 s). The steep square's CPU seconds: 591.02 → 605.28 (+2.4 %, inside their spread of 15.63).

**The reducer's thread alone** (the schedule, 9012561f, against the build as it was then, bb01dbc2). Under workqueue
129.57 → 124.23 s (−4.1 %; step 3 91.62 → 85.35 s, −6.8 %). On the default layer a first batch of three pairs fails
by the measure, 127.92 → 132.47 s (+3.6 %; spread 2.30), with step 1, which the build does not change, at 11.78,
11.37 and 13.00 s in the three runs with the thread against 10.96, 10.77 and 10.75 s without it. A second batch of
four pairs, the rule for a disturbed run written before it: 129.36 → 129.37 s (step 3 89.95 → 90.16 s, the stage
"anchor pairs" 67.25 → 67.38 s, `_pairs` 40.3 → 47.1 s summed, CPU seconds 657.52 → 660.68, +0.5 %, above their
spread of 2.88). So the series above holds on the exclusive lane: on the default layer the thread gives nothing.
The user's choice (2026-12-06): "Leave as built".

Medians with the build above those without it by more than the spread, in the code the build changes, all of them
(the user, 2026-12-06: "Passes; rows named in the docs"):
- The reducer's calls on their thread, summed: under workqueue 7.67 → 8.39 s, in the image 6.76 → 7.44 s, at 4
  threads 7.34 → 7.75 s, at 2 threads 7.25 → 7.39 s, two at once 6.93 → 7.73 s (the steep square) and 0.868 →
  0.984 s (the coast; its largest call 0.0476 → 0.0682 s). On the default layer at 7 threads they are equal (7.46 →
  7.44 s).
- The coast's `_pairs`, all calls: 2.46 → 2.66 s (the largest call 0.0769 → 0.0832 s), while its stage fell by
  13.5 %. The circle's `_evaluate`, all calls: 0.0165 → 0.0181 s (the largest 0.0119 → 0.0141 s).
- The CPU seconds in the image: +3.3 % (step 3's 529.33 → 547.91). On Windows they fall by 16.8 % on the default
  layer and stay under workqueue (+0.4 %, inside the spread).

In stages the build does not change, all of them:
- The image's first batch alone: step 1, 9.66 → 10.38 s (17.03, 9.80 and 10.38 s with the build; spread 0.33),
  step 2, 22.70 → 23.97 s (spread 1.09), and the stage "anchor prominence and drop", 8.10 → 8.40 s (spread 0.04).
  The second batch was run for these three, the rule written before it (the six pairs pooled decide): step 1 9.53 →
  9.86 s (spread 0.45), step 2 22.68 → 22.60 s (1.60), prominence and drop 8.09 → 8.21 s (0.67), each "no change"
  by the measure; no other step or stage outside step 3 fails either.
- The coast: step 5, 0.396 → 0.412 s (spread 0.014), and the stage "finding anchors", 0.832 → 0.864 s (0.006). The
  circle: step 2, 2.31 → 2.37 s (0.04), and step 5, 4.41 → 4.46 s (0.01). Three pairs each, not measured again;
  none is explained.

The peak working set is equal within 2 MB in every pair on Windows (3 208, 4 485 and 504 MB).
`search.LINE_BYTES` read once, on the 1.5 km circle with 885 851 kept lines (the peak above step 2's): 1 104 B a
kept line without the build, 1 125 B with it, the peaks 1 531 and 1 530 MiB: the build does not change it; both
readings are above the constant's 900 B (docs/roadmap.md). Read again on 2026-12-09: 640 B ("The public site's
`lines_max`").

### Equal results

- Windows, the base against the build: the CSV export's sha256 and every column of `lines.arrow` and
  `profiles.arrow`, on the steep square, the coast and the circle at 7, 4 and 2 threads on the default layer and at
  7 under workqueue (12 runs), and on the 1.5 km circle at 7. The schedule alone (9012561f), the steep square on
  both layers: the same.
- The steep square with a line limit of 700 000, refused by the early check at 718 863 lines: the same reason,
  message and funnel on the base and the build, on both layers.
- The image, the base against the build: the same, every column of both files, on the steep square and the circle
  at 7, 4 and 2 threads and on the coast at 7; each search of the two at once equals its single run. Against
  Windows the steep square and the circle have the same CSV export and `profiles.arrow`; the coast's export in the
  image is not the Windows pin on the base either (the section above).
- `tools/perf_line_funnel.py analyse` on the captured calls of R9, R5 and R16 (`--sample-every 20`): no
  difference from the frozen references.
- Regression R13, R1, R2, R3, R5, R14, R16, R65 and R83 on the real cache: 9 ok.
- The truth check (docs/truth-check.md, section 4), a pass of its 1 024 clusters from the cache before and after,
  the network blocked: the same status, lines and anchors in every cluster, and every array of the lines and
  anchors captured (412 with lines, 607 without, 5 failed with the error `no_source` in both; 2 402 421 lines,
  10 313 471 anchors).

## The pair search's pixel walks on a graphics card (2026-12-06 to 12-08: a spike, nothing built)

The question (docs/roadmap.md, S-50), asked for the country layer's count: can the pixel walks of the pair search
run on a graphics card with the results unchanged, and what does a heavy tile gain? A spike answered it in four
gates and three extras, on branches that never merge (`gpu-spike`, `gpu-spike-e2`: local, not pushed). `main` holds
none of its code; this section is its record. The reports, scripts and logs:
`local/gpu-spike-2026-12-06/` (`gate1/` to `gate4/`, `e1/`, `e2-runs/`, `gap/`).

The development PC only (12 cores / 24 threads). Its graphics card is a mid-range NVIDIA consumer card with 16 GB,
which also drives the desktop; it reports its double-precision speed as 1/64 of its single-precision speed, and
that ratio decides most of what follows. The kernels were written with numba-cuda-mlir 0.6.1 (Apache-2.0; its CUDA
runtime wheels under NVIDIA's own licence, free of charge), installed into a scratch environment beside the
project's locked packages and never into `uv.lock`. numba-cuda 0.30.4, tried first, compiled no kernel with the
lock's NumPy 2.5.4.

### How it was measured

- Slovakia's two heaviest tiles, of opposite character, with the surface model and the ladder, at main's defaults
  (fall zone 6 m): L1 is ruled by the walks of valid lines, L2 by the screen that rejects pairs.

  | Tile | Grid | Pairs checked | Lines found | Found of checked | Tile s, CPU only (four runs) | CPU s |
  | --- | --- | ---: | ---: | ---: | ---: | ---: |
  | L1 E-350000_N-1190000 | 4872², 3 m | 1.26 bn | 387 M | 31 % | 434 to 456 (mean 446) | 6 943 |
  | L2 E-360000_N-1200000 | 6124², 5 m | 3.07 bn | 161 M | 5 % | 310 to 328 (mean 318) | 4 973 |

- One tile of a scratch copy of `countries/slovakia`, counted by the real path (`country.TileWork.count`), alone
  under the exclusive lock, the cache a junction to the real one, a dead proxy in the run's environment, numba's
  cache warm. One run per figure unless said; the four CPU-only runs of a tile spread by 5 %.
- A tile's result: every array of the tile (`countcube.load_tile`) against an untimed run of the same tile on the
  same commit. The country's stored tiles were counted at a fall zone of 3 m and are no reference at today's
  default.
- A kernel's result: a compare mode runs the CPU's kernel and the card on the same input into separate arrays and
  compares them call by call: `_evaluate`'s arrays by their 64 bits, `_line_ok`'s pass or fail pair by pair.
  Negative controls on a lighter tile (one multiply-add left as it was; a kernel made stricter or looser on
  purpose) showed that the comparison fails when it should. A separate reviewer read the comparison of each walk
  before its heavy runs.

### Where a heavy tile's time goes on the CPU (24 threads, wall seconds)

| Part | Could move to a card | L1 s | L1 % | L2 s | L2 % |
| --- | --- | ---: | ---: | ---: | ---: |
| Step 1 (the tile's data) | no | 8.8 | 2.0 | 11.8 | 3.7 |
| Free directions | no | 2.6 | 0.6 | 3.0 | 1.0 |
| The pair enumeration in `_pairs` | no | 20.9 | 4.7 | 64.6 | 20.5 |
| `_line_ok`'s walks (the screen; indicative) | yes | 102.8 | 23.0 | 76.3 | 24.3 |
| `_evaluate` (the walk of the passing pairs) | yes | 192.1 | 43.1 | 105.0 | 33.4 |
| `_covered_pixels` (the water walk) | yes | 10.4 | 2.3 | 5.7 | 1.8 |
| numpy around `_evaluate` | no | 30.5 | 6.8 | 13.1 | 4.1 |
| Anchors' values, end values, border sides | no | 24.3 | 5.4 | 12.7 | 4.1 |
| `countcube.TileCounter` (one thread) | no | 44.7 | 10.0 | 17.7 | 5.6 |
| The rest | no | 9.1 | 2.0 | 4.7 | 1.5 |
| **Could move** | | **305.3** | **68.4** | **186.9** | **59.4** |

- In CPU seconds the movable share is larger: 89 % (L1) and 71 % (L2).
- The ceiling for a tile alone on 24 threads, with a card that took no time at all: 3.2 times (L1) and 2.5 times
  (L2) shorter; with `_evaluate` and the water walk only, 1.8 and 1.5 times.
- What a card must beat: 24 threads walk about 0.85 bn pixels of `_evaluate` a second.
- The enumeration is by a second pass with the line test switched off; "`_line_ok`'s walks" is the difference and
  indicative (the enumeration alone has less memory traffic).

### Equal results on the card

- **Fused multiply-add is the one obstacle.** The card's compiler joins a multiply and an add into one rounded
  operation, the CPU's kernels do not, and numba-cuda-mlir 0.6.1 has no switch for it (upstream issue
  NVIDIA/numba-cuda-mlir#486, open on 2026-12-07). Two remedies gave the CPU's bits: compiling without optimisation
  (`opt_level=0`: a side effect, and slower), or writing every multiply-add with NVIDIA's rounded operations
  (`libdevice.dmul_rn`, `dadd_rn`: documented, the same speed). The spike took the rewrite (the user's choice).
- **`log` and `hypot` differ on the card** in the last bit. What uses them is per line, not per pixel: it stayed on
  the CPU (`_evaluate`'s per-line set-up), or went into one table per tile over the pairs' offsets (the screen).
- **`_evaluate` on the card gives the CPU's bits**: 0 differing values in 387 048 206 lines of L1 and 161 150 572
  lines of L2 (7.1 bn float64 values).
- **`_line_ok` on the card gives the CPU's decision**: 0 differing in 1 261 142 360 pairs of L1 and 3 066 793 498
  of L2, neither stricter nor looser. The margins behind the decision were compared bit for bit on one pair in 256
  only (16.9 M pairs, 0 differing).
- Every tile of every run equals its reference in every array.
- Both tiles take one branch (the sag model with its table, float32 grids, a surface, a ladder of two zones, end
  zone 5 m, lift 2 m). The formula limit, float64 grids and the other rules are equal only in synthetic tests.
- The order in which the pair search hands its parts to the counter does not change a tile (the parts reversed and
  shuffled give every array), so a card may return them in its own order.

### Seconds: one process

"Gate 3" has `_evaluate` on the card; "gate 4" also the screen: a copy of `_pairs` lists the checked pairs (the
enumeration stays on the CPU), the card answers pass or fail for each, and the passing pairs go on to gate 3's
kernel.

| Tile | numba threads | CPU only | Gate 3 | Gate 4 | CPU s: CPU only, gate 3, gate 4 |
| --- | ---: | ---: | ---: | ---: | --- |
| L1 | 24 | 446 | 343.4 (1.30 times shorter) | 326.9 (1.36 times) | 6 943, 2 582, 1 113 |
| L2 | 24 | 318 | 254.6 (1.25 times) | 251.9 (1.26 times) | 4 973, 2 616, 1 686 |
| L1 | 4 | not measured | 750.5 | 437.7 | not measured, 2 296, 893 |
| L2 | 4 | not measured | 547.7 | 357.7 | not measured, 1 778, 900 |

- **On 24 threads the screen on the card adds nothing that the runs can show**: L2's pair search did not move
  (135.1 s to 135.7 s), and L1's 16 s is one run against one run inside the CPU-only runs' spread. On float64 this
  card walks the screen about as fast as 24 threads do (78 s and 65 s of launches against about 103 s and 76 s).
- **On 4 threads it does**: the pair search falls from 454 s to 162 s (L1) and from 392 s to 229 s (L2). A run
  alone on 4 threads moves by about 20 % with where the system places its threads, so these are soft.
- With both walks on the card the CPU side of the pair search is at its floor: the listing costs what the
  enumeration alone costs (21.8 s and 64.0 s on 24 threads), and the transfers are small (4 bytes a pair up, 1
  down).
- One process keeps the card busy for 15 to 19 % of a run at gate 3 and for 40 to 46 % at gate 4.

### Seconds: four processes at once

The heavy L1 tile in each of four processes started together, 4 numba threads each, one card:

| Layout | Tile s a process | Against CPU only | CPU s a process | The card's mean load |
| --- | ---: | --- | ---: | ---: |
| CPU only | 1 641 to 1 652 | | 6 059 to 6 095 | |
| Gate 3: `_evaluate` on the card | 796 to 813 | 2.04 times shorter | 2 296 to 2 334 | 39 % |
| Gate 4: both walks on the card | 840 to 850 | 1.95 times shorter | 1 327 to 1 347 | 87 % |

- **Several processes can share the card**, and that is where it pays: four workers get four heavy tiles through in
  half the time.
- **With four workers the screen on the card gives no gain over gate 3**: the card is full (a process's launches
  take 3.3 to 3.4 times their seconds alone), while the four processes keep about 6 of their 16 CPU threads busy.
  That gate 4 is slower is not shown (one run each, a day apart).
- Four identical tiles started together do the same work at the same moments, so this is the pessimistic side; the
  heavy L2 tile and two or three workers were not run in this layout.

### The card beside the runs

- **Launches are kept short**, because the card also draws the desktop and Windows resets a display driver that
  does not answer for 2 s: a launch is sized for about 0.1 to 0.25 s. In gate 4's six single runs (33 419
  launches) none took over 0.5 s; under four-way sharing the longest wall was 0.83 s, which holds the wait for the
  other processes.
- **A rested card is slower.** Between launches the card drops to a low clock, and the next launch runs slower:
  up to 6 times for the same launch after a rest of 3 s. For the float64 kernels the effect on a run's seconds is
  small (the same kernel twice in a row: 38.3 s and 38.2 s); it ruled the float32 trial below.
- Card memory: about 1 GB a process beside the desktop's 5.5 to 5.9 GB.

### Float32 on the card (measured, not result-preserving)

`_evaluate`'s kernel in float32 has launches 2.4 times (L1) and 1.5 times (L2) shorter in a run of its own, yet a
whole tile hardly gains. It loses 0.002 to 0.004 % of the lines, puts 0.013 to 0.019 % into another bin, and about
2 % of a heavy tile's rows get another count. It would be a re-baseline of the cube, not an optimisation. Not taken.

### What it means

- **The results can stay as they are**: both walks give the CPU's results on the card, at the price of a rewrite
  of every multiply-add and of a second copy of the line test to keep in step.
- **The gain is bound by the card's double-precision speed.** A heavy tile alone: 1.25 to 1.36 times shorter. Four
  workers sharing the card: about 2 times on the heavy tile. A whole country run: about 1.25 to 1.4 times, *est.*
  (no country run was made: arithmetic that takes the pair search as about 55 % of a run's tile hours, itself an
  estimate).
- **`_evaluate` is the part worth moving.** The screen on the card helps only where a worker is short of CPU
  threads and the card has room; with several workers on this card it has none.
- Step 1, the enumeration, the numpy around the kernel and the counter stay on the CPU: with the walks gone they
  are what a heavy tile waits for.

### Not measured

A whole band or country; the heavy L2 tile, or two or three workers, in the shared layout; a CPU-only run on 4
threads alone; `_covered_pixels` on the card; a float32 screen; another card (one with full-speed double precision
would move the bound); Linux; the public server, which has no graphics card.

### What a build would have to keep up

- A twin of the line test for the card (`.claude/rules/line-test.md`: the kernels may pass too much, never too
  little; `helpers.evaluate_line` decides), compared with the CPU's by a test of its own.
- Tests that skip without a card: the CI has none.
- A second library for kernels, numba-cuda-mlir, young (0.6.1) and without a switch for fused multiply-add, and
  NVIDIA's runtime wheels under their own licence.
- The launch rule (the display's 2 s), the card's memory per worker, and a rule for which worker may use the card.

The user's decisions of 2026-12-08: the result is worth a build plan for a GPU worker; of the plan, a
specification only. It is [gpu-worker/spec.md](gpu-worker/spec.md): `_evaluate`'s walk on the card for
`country run`, built after the line-volume decisions, on the user's word. Nothing is built yet.
