# The sweeps of stage 1

The catalogue of [spec.md](spec.md), section 3.4: eleven fault families (SW) and eleven flows (FL). A sweep is one
question asked of every place where it can go wrong. Its agent follows
[instructions/sweep.md](instructions/sweep.md).

**How to read an entry.** *Evidence*: what the past reviews and [known-bugs.md](../known-bugs.md) held of this
family on 2026-11-15 (appendix A of the specification; counts as reported then; the reports written since are
tabulated in stage 0 and may change the order). *Places*: where they come from, the signature the tool's `places`
implements. The counts were made on 2026-12-13 at `main` 5f512b8d by a one-off script over the Python files
outside `tests/` and `docs/` (38 root modules, 107 files of `sources/`, 76 tools), with the count of 2026-11-15
in brackets where it moved much; they size the sweep and are counted again at the start commit. *A fault* and *not
a fault* draw the line for the agent. *Runs*: an estimate of the agents needed, to be corrected by the pilot's
sweep, which reports how many places one run judged. The lists of places themselves are made at the start and kept
in the private folder. For SW3, FL1, FL5, FL6, FL9 and FL11 no search finds the places: their list is the chain of
functions, written by the coordinator from the code map and checked by the sweep's first agent, which adds what
the chain misses. A sweep run by several agents has the parts `<sweep>p1`, `<sweep>p2` and so on.

**Order.** First the security and deploy group, then a gate: SW5, FL2, FL3, FL7. Then the families with the most
evidence: SW1, SW2, SW3, SW4. Then the rest, and the second gate.

**What every sweep hands over:** its findings; for each place a verdict (fault, fine with a word why, unclear), so
that unit readers do not judge the place again; the guard it proposes against the family's return (a bullet in an
area's rule, a test, or a lint rule) and, where one fits, the shared helper that would replace the scattered code.

## Fault families

### SW1: a rule repeated in two places
- **Question:** is each "must stay in step" pair still in step?
- **Evidence:** 8 of the 67 past findings, the largest family.
- **Places:** the bullets under "Must stay in sync" of the rule files: 123 bullets in 14 of the 20 files (55 in
  11): place-map 22, run-files 16, viewer 13, country-layer 10, search-pipeline 10, line-test 9, web-app 8,
  metrics 7, osm 7, mirror 6, sources 6, view3d 6, coverage-map 2, job-queue 1. For each bullet, open every place
  it names and compare what they repeat: constants, formulas, lists of names, orders, texts.
- **A fault:** the places disagree on an input both handle; a list in one lacks an item of the other; the test the
  bullet names as its guard does not compare the two, or no longer exists.
- **Not a fault:** a difference the bullet itself states. A function or test the bullet names that is gone is
  docs drift, grade C.
- **Also report:** pairs met in the code that no bullet names.
- **Runs:** 6, by rule file (line-test with search-pipeline; run-files; viewer with view3d and coverage-map;
  place-map; web-app with job-queue, metrics and osm; sources with mirror and country-layer). Effort high.

### SW2: state files written in place
- **Question:** can a reader ever see a half-written file, or two writers meet?
- **Evidence:** 3 findings.
- **Places:** every write of a file that another process or a later run reads: 198 `open` in a write mode (root
  26, sources 22, tools 150) and 149 `json.dump`, `pickle.dump` or `np.save`, against 59 `os.replace`, `os.rename`
  or `shutil.move`; and the readers of the same files. Of the tools only those that write the cache, a mirror or
  stored data. A run's lines are the Arrow store alone now: its writer and its export belong here.
- **A fault:** a file written in place while a reader exists (another process, or a later run after a crash); a
  reader that fails for good on an empty or cut file; two writers of one path without a lock; a replace that fails
  on Windows while the target is open.
- **Not a fault:** a file written once before anything can read it and made again when missing; write, then
  replace, with a reader that tolerates the file's absence.
- **Runs:** 3. The pilot's sweep.

### SW3: a failure kept for months
- **Question:** is a transient failure or an empty answer ever recorded as "no data"?
- **Evidence:** 3 findings.
- **Places:** every place where an answer enters the cache or an index on a path where the request failed, was
  refused, came back empty or was cut: the cache's record calls, the readers' results, the indexes' cached
  listings, and the renewal of an area's index (`sources/renewal.py`, new since the first catalogue: it is the
  project's own guard against an answer that went stale, so check that it cannot renew a failure into an answer).
- **A fault:** the record has a long expiry or none, so later searches do not ask again; the failure of one
  request poisons a whole tile of an index.
- **Not a fault:** a provider's stated "nothing here", recorded with the index's normal expiry.
- **Runs:** 2 (indexes with the renewal; readers and layers).

### SW4: a cap checked after the read
- **Question:** is every remote size bounded before the bytes are in memory?
- **Evidence:** 3 places named by the reviews.
- **Places:** the 18 call sites of `net._get`, the range readers, every read of a response's body, every archive
  member unpacked, every image decoded.
- **A fault:** the size is compared after the whole body or member was read; the size is trusted from a header
  the server controls; a remote size has no cap at all; a docstring that promises a cap the code does not keep.
- **Not a fault:** a cap enforced while streaming.
- **Runs:** 1.

### SW5: keys, signed URLs or personal data in texts
- **Question:** can a secret or a personal datum reach an error message, a job's event, a log, a run's file or a
  metric's label?
- **Evidence:** 1 finding, "fix before merge".
- **Places:** every text built from a URL, a request's error or a setting: of 768 `raise` with an f-string, the
  123 that name a URL or an inner error (68 in `sources/`; 75 before); the writers of events and logs; the 156
  uses of `cache.clean_error` and `cache.clean_url`, and what each masks, against every source's key and signing
  parameters; share links' tokens wherever a URL is logged or shown; the data server's request log, the one place
  allowed to hold addresses (CLAUDE.md, "Always": at most 14 days): its retention, and that nothing copies them on.
- **A fault:** a key, token, signed parameter, session value or personal datum can appear unmasked; the mask
  misses a parameter in use; the log outlives its days.
- **Not a fault:** a masked text.
- **Runs:** 3. Findings about the public site or the data server are private ([spec.md](spec.md), section 3.11).

### SW6: exception handling that hides a fault
- **Question:** does a handler catch more than it was written for?
- **Evidence:** the quota error is a `ValueError`; two reviews traced a silent fallback to a handler meant for bad
  input.
- **Places:** 160 `except Exception` or bare (root 55, sources 22, tools 83; 80 before) and 246 handlers that
  catch `ValueError` alone or in a tuple (root 80, sources 60, tools 106; 144 before). Of the tools only those
  that write the cache, a mirror or stored data, or run in CI.
- **A fault:** the handler swallows an error of another kind and the caller goes on with a wrong value; a server's
  or a provider's failure is reported as the user's bad parameter; an error leaves no trace anywhere.
- **Not a fault:** a handler at a process or request boundary that reports and records.
- **Runs:** 4.

### SW7: float arithmetic at an exact boundary
- **Question:** can an exact value land one step off?
- **Evidence:** 3 entries of [known-bugs.md](../known-bugs.md).
- **Places:** of the 928 calls of `ceil`, `floor`, `round`, `rint` and `trunc` (root 221, sources 281, tools
  426; 666 before), those over a product or quotient of coordinates, resolutions, lengths or steps, and `int()` of
  such; each one's twin in the viewer.
- **A fault:** a product a hair above or below a whole number changes a count of pixels or steps; a tile and the
  whole grid compute a different value for one pixel; twins that round differently.
- **Not a fault:** rounding for display.
- **Runs:** 3. Effort high: a fix here changes results.

### SW8: timeouts, retries and leftovers
- **Question:** can a call block without bound, retry without hope, or leave a partial file that is later taken
  for whole?
- **Evidence:** 2 known bugs, 1 finding.
- **Places:** 79 HTTP call sites (30 without `timeout=` at the call: check the session's default), GDAL's remote
  reads, 46 subprocess calls (20 without a timeout, all in tools), every retry loop, every `.part` and temporary
  file; the bulk fetches and the publishing of the mirror, which run for hours.
- **A fault:** no bound on a wait; a retry that cannot succeed or never ends; a leftover that a later run reads
  as data, or that fills the disk.
- **Not a fault:** a wait bounded by a tested outer limit.
- **Runs:** 3.

### SW9: identity and keys
- **Question:** can two different things get the same id, key or file name?
- **Evidence:** 4 findings.
- **Places:** the 33 `CREATE TABLE` (primary keys, reuse of ids, uniqueness); ids given to clients; share tokens
  and view links; cache keys and file names built from parameters; the viewer's keys of lines, spots and runs.
- **A fault:** an id reused for another thing after a delete; a position used as identity; a key or name that
  lacks a parameter which changes the content.
- **Runs:** 1.

### SW10: threads and processes sharing state
- **Question:** is any state changed from two threads or processes without a lock, and can a result depend on the
  thread count?
- **Evidence:** 3 races.
- **Places:** 21 module-level containers with lower-case names and 293 named as constants (are they ever
  changed), 18 module-level locks and what each guards, 8 `global` statements, caches made by
  decorators, files shared by the worker's slots, the memory budget the slots share.
- **A fault:** an unguarded change from two threads or processes; a result that depends on the order or number of
  threads (CLAUDE.md, "Always").
- **Not a fault:** state set once at a process's start.
- **Runs:** 2.

### SW11: region boxes of the catalogue
- **Question:** does each box choose the right source at its edges?
- **Evidence:** 5 findings, the largest family in the sources.
- **Places:** every source's boxes (93 sources in the catalogue; 69 before), the offline boxes and their order.
- **Method:** by data, not by reading: each box's edges against border data and against its neighbours' boxes;
  points just inside and just outside. No request to a provider. The border data are first those the project
  already holds: the coverage map's outlines, from which `tools/offline_boxes.py` now makes a region's offline
  boxes, and what `tools/border_study.py boxes` uses. A finer public set is a choice for the user, with its
  licence and costs stated first.
- **A fault:** a box that takes a neighbour's land from a better source, or leaves its own land to a worse one;
  an order of boxes that changes the choice; a source held off the public site that a box still offers there.
- **Not a fault:** an overlap the catalogue states.
- **Runs:** 2.

## Flows

### FL1: a request becomes a job, a run, a page
- **Questions:** is every limit checked before the costly work (the estimate before the pairs, the size limits,
  the shared memory budget); do the page's checks and the server's agree (limits, allowed values, the form's
  warnings, the texts of refusals); is every refusal and failure shown, on a desktop and on a phone; does a stored
  request keep its meaning when a default moves; is a country held off the public site refused on every path
  (search, the highline layer, the coverage map, a stored request run again)?
- **Evidence:** 6 findings.
- **Places:** the request's schema and checks, the forms, the queue's admission, the job's events, the page's
  states.
- **Runs:** 2.

### FL2: sign-in, sessions, access
- **Questions:** for every route: who may call it (anonymous, a visitor by a share link, a visitor of a demo run,
  pending, signed-in, owner, admin); the ownership check of the thing it names; the CSRF check on a change of
  state; its rate limit and quota; what it lets a caller make the worker do. Since 2026-11 visitors without an
  account reach profiles and the 3D view of shared and demo runs: what else does such a visitor reach, and at
  whose cost? Also sessions and cookies, the audit log, personal data in answers and logs, the security headers,
  and the origins the local app accepts on the LAN (never on the public site).
- **Evidence:** the security review of 2026-10-28 and the threat model ([roadmap.md](../roadmap.md), "Stage 4:
  public website" and "Security"); the two past reviews that checked access rules found them right.
- **Places:** the route table: 68 decorated handlers in `create_app` (63 before); and the two tools that serve
  the app to the local network while they run (`tools/lan_app.py`, `tools/device_page.py`): what they bind,
  what they serve, and to whom.
- **Runs:** 3. Effort high. Findings private.

### FL3: paths, URLs and remote data
- **Questions:** can a path built from user input or remote data leave its folder; can a URL lead to a host or a
  scheme the source does not name; is every unpacked member, image or XML document bounded and parsed safely; is
  what the client reads from the project's own data server checked (its list of datasets, each tile against its
  index) as a stranger's data would be?
- **Evidence:** the allowlist of hosts for URLs from upstream indexes is "Deferred" in the roadmap: a digest item,
  to be marked, not raised again.
- **Places:** every path and URL built from a run's id, a share token, a region's name, a file name, a `next`
  target, an index entry, an archive member's name, a redirect or a link in XML or HTML; the readers that parse
  remote content; the bulk fetches of the mirror's tools.
- **Runs:** 3. Effort high. Findings about the public site or the data server private.

### FL4: stored data
- **Questions:** does every migration keep old rows whole; does today's code read an old run, job or cache tile
  as it was meant (a run of before the store, a run without its text files); is any statement built from a value
  a user controls; can web and worker write one database safely at once; is anything unpickled from a place a user
  can write?
- **Evidence:** 2 findings.
- **Places:** the SQLite files and their owners (18 `sqlite3.connect`), the migrations' lists, the 51 `execute`
  calls with a built string (of 323), the readers of run files and of the cache's older encodings, the store and
  its exports, the pickled tile files.
- **Runs:** 2. Effort high.

### FL5: a job's life
- **Questions:** after a crash of a phase, a cancel, a time limit, a restart of the worker or the server, or a
  full disk: is any job stuck for good, any work, disk or share of the memory budget never released, any failure
  recorded as the user's fault; does a resumed tiled search equal an uninterrupted one?
- **Evidence:** 2 findings.
- **Places:** `jobs.py` (claims, phases, the budget, housekeeping, the scheduler), the search's resume.
- **Runs:** 2. Effort high.

### FL6: the search's invariants
- **Questions:** from the parameters to the saved lines: NaN and nodata through every step; units (metres against
  degrees, pixels against metres); "kernels may pass too much, never too little" at each prefilter; the estimate
  before the pairs against the full count; results independent of the thread count and of tiling; the access mark
  the same for a line whichever tile found it; does every kernel still have a Python reference that a test compares
  in full?
- **Evidence:** results are pinned by the regression set, which proves they did not change, not that they are
  right.
- **Places:** the chain from `params` through the grid, the anchors, the 64 kernels and the access grid to
  `evaluate_line` and the saved lines.
- **Runs:** 2 (the pipeline; the kernels with their references). Effort high. A confirmed fault here is grade A.

### FL7: deploy
- **Questions:** quoting and error handling in scripts run as root; what runs with which rights; what is
  reachable from outside; the secrets' files and modes; downloads checked by hash; backups that can be restored;
  the image's user and read-only root; pinned actions and images. For the data server, the second machine on the
  internet: what its proxy and its nginx serve and refuse, what the publishing door's key may run, what the
  container can reach of the home server.
- **Evidence:** not reviewed as a whole since the site opened; the data server only as the diffs that built it.
- **Places:** `deploy/vps.sh` (1,520 lines), the backup and push scripts, nginx, fail2ban, the firewall rules,
  `compose.yaml`, the Dockerfile, the three CI workflows; `deploy/mirror/` and `tools/mirror_publish.py`; with
  shellcheck's and zizmor's leads. This sweep is the read of units X1 and X2.
- **Runs:** 3. Effort high. Never a live server: the scripts are read, and run only in a container, as the
  project's deploy tests do. No exact fact of the user's own machines goes into a committed file.

### FL8: the viewer
- **Questions:** is any HTML built from a run's data, a place's name or a server's text without escaping; does a
  failed request leave the page silent or stuck; does a listener or timer outlive its component; is state right
  after a reload, a second run or a move; does a view's link open the same view?
- **Evidence:** 4 findings on state.
- **Places:** 20 lines with an HTML sink (`innerHTML` and its kin; 11 before), 9 `fetch` calls and the API layer,
  128 `addEventListener` (80) and 36 timers (25), 53 uses of the browser's storage (44), the state kept in the
  URL. The result view with its spots is new since the first catalogue and the largest part.
- **Runs:** 3.

### FL9: the country layer
- **Questions:** can a cube be served against another configuration than it was counted with; can a build mix
  tiles of two runs; can a cell's answer differ from the cube?
- **Evidence:** none from reviews; the digest holds the known case of a default that moved after a count.
- **Places:** the precompute (bands, the manifest, workers), the cube's key and build, the served layer.
- **Runs:** 1. Effort high.

### FL10: speed where nothing was measured
- **Questions:** which request handlers block the event loop or repeat work per request; what makes the pages'
  bundles and first render heavy; where are downloads serial although the provider's limits allow more?
- **Evidence:** [performance.md](../performance.md) covers the search, the country layer and parts of the web
  app under load; these parts it does not.
- **Places:** the handlers (with ruff's leads on blocking calls in async code), the bundles' modules by size
  (from the build's file list), the download loops.
- **Output:** hypotheses only, each with where the cost is, why, its scale and the measurement that would decide
  it, checked against the digest's `P-` items ([spec.md](spec.md), section 3.7).
- **Runs:** 1.

### FL11: the data server, from publishing to the client
New on 2026-12-13: the project's own server of elevation tiles (docs/mirror-hosting/spec.md).
- **Questions:** can a reader ever get a dataset half published, or a tile that does not match its index; does a
  failed or stopped publish leave the server serving the old state whole; does the client fall back as the
  catalogue says when the server is down, slow or wrong, and does it record that failure as "no data" (SW3); do
  the watch of the providers and the published list agree with what the catalogue's sources expect?
- **Evidence:** none from the first tabulation; the area has its own rule (`mirror`) with six pairs.
- **Places:** the chain `tools/mirror_tiles.py` (a dataset cut into tiles), `tools/mirror_publish.py`, the
  server's layout and lists, `sources/readers/tilebases.py`, `tools/mirror_watch.py`.
- **Runs:** 1. Its security side is FL7's.

## Sum
53 finder runs (estimate): SW 30 (6, 3, 2, 1, 3, 4, 3, 3, 1, 2, 2), FL 23 (2, 3, 3, 2, 2, 2, 3, 3, 1, 1, 1). On
2026-11-15 the same catalogue without FL11 came to 37.
