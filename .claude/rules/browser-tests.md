---
paths:
  - "tests/test_web.py"
  - "tests/test_viewer.py"
  - "tests/test_access_page.py"
  - "tests/test_view3d*.py"
  - "tests/test_shell_c*.py"
  - "tests/test_layout.py"
  - "tests/test_country_web.py"
  - "tests/test_coverage_page.py"
  - "tests/test_coverage_page_layout.py"
  - "tests/test_layer_page_layout.py"
  - "tests/test_test_lock_page.py"
  - "tests/test_thumb_store.py"
  - "tests/test_disk_notice.py"
  - "tests/test_view_*.py"
  - "tests/test_access_view.py"
  - "tests/test_rename_*_page.py"
  - "tests/test_failed_result_page.py"
  - "tests/test_compare_*_page.py"
  - "tests/test_home_size_page.py"
  - "tests/test_tiny_run_loading_page.py"
  - "tests/test_home_screen.py"
  - "tests/test_theme_bars.py"
  - "tests/test_start_view.py"
  - "tests/test_zone_places.py"
  - "tests/test_name_pickers.py"
  - "tests/browser_hosts.py"
  - "tests/test_browser_hosts.py"
  - "tools/held_port.py"
  - "tests/test_held_port.py"
  - "tools/socket_snapshot.py"
  - "tests/test_socket_snapshot.py"
  - "tests/browser_trace.py"
  - "tests/test_browser_trace.py"
  - "tests/test_node_gate.py"
  - "tests/test_store_share.py"
  - "tests/test_thumb_store.py"
  - "tests/edge_real.py"
  - "tests/test_edge_real.py"
---
# Tests that start a browser

Why browser tests were unstable and how they wait now. Headless Edge prints an empty page when started from Git Bash:
run them from PowerShell (CLAUDE.md, "This PC"). A new stub page derives from `tests/test_web.py` `CSP_STUB`, which
pins the place map's first view (place-map.md), or adds `tools/start_view.py` `SCRIPT` itself.

## Pitfalls

- **Unstable browser tests** (2026-11-05, `history/flaky-tests`; the headless-Edge harness:
  `msedge --headless --dump-dom --virtual-time-budget=…` against a thread-hosted uvicorn): (1) the page is live from
  its synchronous first render, but Preact runs `useEffect` only after the next frame (or ~35 ms of page time): a
  subscription that must not miss an event (`hashchange` in `AppC`, once added after the paint, so a "New search"
  clicked at once changed the hash unseen and the page stayed on Home) goes in `useLayoutEffect`, and a test that
  reads state an effect sets waits for it (`ProfileDock`'s "Computing…" before its chart: `[aria-busy]`); the effects
  that set what such a subscription relies on go with it (`useSearch`: the map's mode, an edit's first view, whose fit
  calls `invalidateSize()` first, as Leaflet's size is still the one before the commit), and a test pins it by firing
  the event from a `MutationObserver` the moment the element appears (`test_web.py`'s `FIRST_CLICK`: no timing); the same
  hashchange-in-`useEffect` pattern is left in `map/main.tsx` (hit by `test_view_link.py`'s `test_map_page` and `test_share_page`),
  `FavouritesPage.tsx`, `LayerPage.tsx` and `KitResult.tsx`. (2) Virtual time moves on only while the page is idle, and
  `requestAnimationFrame` runs in real time: a page that animates all the time (the coverage globe's spin, on a busy
  machine) freezes it with every `setTimeout`-polled wait, so the test hangs until msedge's 180 s (await such a view
  with a `MutationObserver` and leave it); `test_view3d.UNTIL_JS`'s poll is one animation frame and then 100 ms, so
  a wait counts frames (a pause of t ms is t / 100 frames); `EDGE_SECONDS` (`FINDALINE_EDGE_SECONDS`) is a launch's
  ceiling; "settled": ten polls with no frame drawn and none pending. (3) A `--user-data-dir` under a long path
  (pytest's `--basetemp` in a deep scratchpad) makes Edge exit in 0.1 s with an empty DOM (the profile passes
  MAX_PATH): keep `--basetemp` short (`C:\fal\<name>`). (4) A
  test that measures a rate limiter takes the time each granted permit carries (`SQLiteBucket.put`,
  `tests/test_rates.py`), never a clock read after the call returned (a descheduled thread read 164 ms for 100 ms
  turns), and `net.rate_turn`/`osm._nominatim_turn` keep `timeout=0`; a limiter whose keys expire on the real clock
  gets a clock the test moves (`test_rate_limiters_forget`); a reader of an event stream stops at the line it needs
  (the worker's), not at the first keep-alive; a loop that claims jobs stops only after a claim begun with every job
  ready. (5) State a test's code leaves in the process (module globals, a module fixture running `country.run`
  in-process) shows only in the full suite's order: run a pair of files in that order before blaming the test
  (`pytest tests/test_band_study.py tests/test_count_mode.py`), and fix the code that leaves the state
  (`progress.bars()`), not the test that meets it. (6) Every 3D page script (`tests/test_view3d*.py`, tag
  `history/flaky-3d2`) waits through `test_view3d.UNTIL_JS` (`until`, `settledOn`; `_with_until`), never a copy of its
  own (one counting virtual ms let an asked frame come up to 6.7 virtual seconds late under the harness). A synthetic
  drag starts only after the page settled: the handles are placed when a frame is drawn and trail the line by one
  frame, and a drag from their earlier place lands elsewhere (`test_view3d_only_valid_lines` passed only while a frame
  lagged). `test_view3d_lines_from_a_point[phone]` missed once in 18 runs under load (the page's first script,
  `stubs.js`, apparently never ran): add access logging to the test server's static files if it recurs.
- **Full runs are parallel** (pytest-xdist under the test lock and in CI, 2026-11-14): a module's tests stay on one
  worker in their order, but which modules share a process and come first changes from run to run, and the machine is
  loaded: a test that waits a fixed time for a page, or reads a rate limiter's clock, fails now and then (waits for
  the event that ends what it measures; limiters on a held clock: `test_public._hold_rate_clock`). Each worker's
  basetemp is `<basetemp>/popen-gwN`: keep `--basetemp` short (point 3). A test that starts a nested pytest drops
  `PYTEST_XDIST_WORKER`/`_COUNT` from the child's environment.
- **The result view's tests** (line volume round 6): a test or tool that checks today's result page pins it with
  `tools/today_page.py` (`SCRIPT` in an init script or a page's stubs; `today(url)` for an address where no copied
  link is compared), never by leaving the view's flag out; a check of the default reads `today_page.view_default()`
  (`tests/test_view_default.py` builds both settings itself). A Playwright init script (`add_init_script`) runs before
  the document has its element: a MutationObserver there observes `document`, never `document.documentElement` (it
  throws, and a stub installed after it never runs). WebKit (Playwright's iPhone 13) reports "ResizeObserver loop
  completed with undelivered notifications." as a page error at every change of the view's sheet stop: a WebKit test
  of the view filters that message; Safari's one CSP refusal per `<select>` is WebKit's own (docs/known-bugs.md).
- **A run of the Żabi Koń clip** comes from the fixtures `clip_data`, `clip_run`, `big_clip` or
  `clip_runs.data_copy`, never from a module's own `findaline.py` call: each distinct search runs once per session
  (shared by the workers) and every module gets its own copy of the data folder (`tests/clip_runs.py`).
- **No outside host** (`tests/browser_hosts.py`, 2026-12-04, tag `history/flaky-tiles`): only this PC answers the
  tests' browsers (`THIS_PC`, one tuple; a name ending in a dot is not local); every Playwright launch refuses the rest
  through the plugin conftest registers, and a headless Edge command line is one list holding
  `*browser_hosts.edge_offline()`. A page that starts asking a host off `ALLOWED` fails its test naming the host: add
  the host with its page and reason, or change the page. `tests/test_browser_hosts.py` fails on an own proxy or
  resolver rule, on any use of browser_hosts but `edge_offline`, on the xfail marker in a browser test, and on a
  literal outside URL given to Playwright's HTTP client (`page.request`: not refused).
- **A test server's port** (2026-12-05, tag `history/flaky-ports`): a server in a thread gets its port from
  `tools/held_port.py` (`HeldPort`, or test_web's `_server`/`held`), a child process from `--port 0` and its printed
  line (read with `held_port.ChildLines`), a closed port from `test_gdal_connect.refusing_port`; never a port picked by
  binding 0 and closing the socket (`tests/test_held_port.py`'s source check fails it; a deliberate rebind goes into
  its `NUMBER_BINDS_KEPT` with the reason).
- **Traces of failed tests** (`tests/browser_trace.py`, 2026-12-06, tag `history/flaky-trace`): `FINDALINE_TEST_TRACE=1`
  (`tools/flaky_repeat.py --env`) traces every Playwright context browser_hosts reaches; a failed test keeps
  `<basetemp>/traces/<node id>-<n>.zip` (`python -m playwright show-trace`), a passed one nothing; "", "0", "off",
  "false" and "no" mean off. It stays off while a key the app puts into its pages is set (`KEYS`, kept in step with
  `settings.WebKeys` by a test) or `FINDALINE_3D_RING_URL` holds a query string: a trace keeps the pages' DOM and URLs.
  Its calls go through browser_hosts' wrappers and protocol hook, and it wraps only the three closes, only when on: a
  new way to make or close a context joins those wrappers, never a second set. A traced rate is not comparable with
  an untraced one, and Playwright's temporary folder grows while a traced browser lives.
- **Windows' "no buffer space"** (`tools/socket_snapshot.py`, 2026-12-07, docs/known-bugs.md): a test server's
  start, port bind or child server that meets WSAENOBUFS (10055) carries a snapshot of the PC's sockets as a note of
  its error (held_port), a page's request failing with `net::ERR_NO_BUFFER_SPACE` as a "socket snapshot" section of
  the failed report (browser_hosts' one `requestfailed` listener in `watch()`, fetched by `flush()` before a failed
  report; in the log, not in a JUnit file). Counts only (no address, connection port, process name, user or path:
  test output goes into CI logs), a part not read named by its error's type or exit code, Windows only, at most one
  per test, never raising, no retry. Its tests assert on types, exit codes, lengths and counts of what they read from
  the PC or a nested run: pytest prints a failed assert's operands, not only its message, so an assert shows only
  counts, and `-l` shows a frame's locals (a snapshot's text is checked before any other assert of it and dropped when
  it fails; a nested run's environment and output stay in a helper's frame, and the environment comes from
  test_held_port's `nested_env`, without any variable whose name holds KEY, TOKEN, SECRET or PASSW). The listener is
  part of the wrappers above: a new way to make or close a context joins those wrappers, never a second set. The
  snapshot's commands are each read by a thread of their own from their start (`Command`), never one after another
  with a timeout: a command taken after another's deadline can lose its part (once on CI, 2026-12-09).
- **A test that reaches Node** (`tests/test_node_gate.py`, 2026-12-06, the user's strict rule): a test that starts
  node, npm or npx, or calls `_run_node`, `_store_bundle` or a helper or fixture that does (followed through tests/
  and tools/), skips unless node is on PATH and `viewer/node_modules/esbuild` exists, reason "needs Node and `npm
  install` in viewer/": the module's `pytestmark`, a skipif decorator or marker, or a `pytest.skip` before the reach.
  A condition that asks only for the folder is no gate. A case the check cannot decide goes into `NODE_REACHES_KEPT`
  with its reason (a test of `lan_app.main` will). It does not see `os.system`, a shell, a program name built at run
  time, helpers passed as values, `usefixtures`, or a gate whose condition only mentions node: keep those plain.
- **`runs.js` counted in a page** (test_store_share, test_thumb_store): the `RUNS_JS_LOADS` stub, injected before the
  page's scripts, records script elements and fetch/XHR of runs.js and reports a list only when it ran to its end.
  Resource timing and the test server both miss a second load (memory cache). A page that loads runs.js another way
  (`import()`, a `src` set after insertion, preload) needs the stub to follow.
- **The 3D pages in real time** (task ring-stall; the ring's 2026-12-06): the ring's launches
  (`tests/test_view3d_ring.py`, directly) and the seven files' (through `test_view3d.real_dom`) open their pages
  through Playwright in the installed Edge (`tests/edge_real.py`), because their waits nearly stopped under the
  dump-dom harness on CI's runners; switches and SwiftShader did not help: do not move one back, do not try switches
  again. CI's two 3D parts install `ui`; the ring's runs tests/test_edge_real.py after it. The page is exactly the
  window asked; a launch gets Playwright's "no preference" for reduced motion unless the test passes one, while CI's
  runner reports "reduce" (a test of a reduced-motion look passes `reduced_motion="reduce"`). `page_html` returns the
  whole launch's CSP violations and writes a `screenshot` (`FAL_SHOT`, `FINDALINE_RING_SHOT`). Its watchdog knows the
  launch's processes by Playwright's per-launch `--user-data-dir`, never by the process tree (slow under load, missed
  late processes).
