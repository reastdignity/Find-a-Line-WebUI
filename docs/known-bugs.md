# Known bugs

Open defects that are not a task of their own yet, with what was measured. Remove an entry when it is fixed
(and name the fix's commit in docs/roadmap.md if it mattered).

## The phone's sheet moves in steps with a long list

**The symptom**, on an iPhone (Chrome, so WebKit):
- With a spot far down its sector selected, moving the result view's sheet between its stops is jerky, by a drag
  (it follows the finger in steps) and by a tap (it jumps). An example is Gozo's spot 1.409: the tree opens every page
  down to it, about 420 rows.
- Scrolling the list is fluid.
- A spot near the top of its sector (1.2, about 20 rows) and today's page on the same spot's group are fluid.

**What the user's variant checks showed** (2026-11-22, a switch of test variants on the phone, spot 1.409):
- Only fewer rows cured every move: the tree cut to 40 rows a sector, no list, an empty sheet.
- The rows' hidden names (`u-sr`, about four a row, 1 700 in all) taken out cured the drag and a tap down, not a tap
  up.
- The rows positioned again, so their hidden names hang off their rows and not off the sheet's body, was "a bit
  better". That is what shipped.
- Not causes:
  - the scroller's `will-change` layer;
  - the script run at each frame of the move;
  - the sticky column heads and `container-type`;
  - the map under the sheet;
  - the rows' position alone with the layer taken out (as before the scroll fix).
- In headless WebKit with the iPhone profile, a frame that sets a new sheet height took a median of 76-77 ms on 1.409,
  62 ms on 1.2, and 62-66 ms on 1.409 with the hidden names taken out or hanging off their rows. A forced layout alone
  was 1-2 ms for 50 height changes. These are headless numbers (software drawing); the phone is the judge.

**The proper fix, options:**
- **A**, medium, the recommended one: the tree opens only around the selected row, about 60 rows a sector at most,
  with a button to show the earlier spots. The button's words are the user's to choose.
- **B**, high: a virtual list that draws only the rows in sight. Compare the libraries first.
- **C**, medium, partial: one hidden name a row instead of four.

Found at gate 2 of line volume round 6. The shipped mitigation: the rows positioned (the user's variant 41).

## The probe's tiles strategy still asks `Range: bytes=0-0`

`probe._read` (the "tiles" strategy of `IndexedTiles` sources) sends `Range: bytes=0-0`, which the source rules forbid
for new requests (some servers answer it with the whole file or an error). Batch 5's new kinds avoid it (`sheet`:
bytes 0-7; `zipfile`: the first KB without a Range). Found 2026-11-15 by agents AU and IT; not changed.

## `tests/regression.py --update` cannot add a new entry without "expected", nor one without lines

A new entry in `tests/regression.json` without an `"expected"` object crashes `--update` with a `KeyError`
(`compare(test["expected"], found)` runs before the update), so a new entry needs `"expected": {}` by hand; and a
search that finds no lines stops with `SearchError` "no_lines" (no map, an exit code or problems), so `--update`
stores nothing for it and says nothing about it beyond the comparison's output. Found 2026-11-15 by agent CE (batch 5 wave 2, R78 and R79); not changed.
Seen again on 2026-12-01 (wave B-3): R24 on Alaska's lidar ends "No lines found"; the skip (`elif not
found.get("exit") and not found.get("problems")`, about line 1752) prints no "not stored" line, does not count the
entry as refused, and the run ends 0 with `--update`. The user removed R24 rather than change the tool.

## A cold Alaska entry that ends in the stop's sentence counts as DIFFERENT, not unverified

Since wave B-3 an Alaska `--source auto` search stops with "USGS's index did not answer, so it is not known whether
this place has lidar data. Try again later." when USGS's index does not answer (its 504s in the European evening).
`tests/regression.py` takes a search's end as "did not answer" (unverified) only after the prefixes "Download
failed: " or "Area: " (`FAILED_PREFIXES`, `unanswered`), so a cold R114 or R115 that meets it is DIFFERENT, and the
rule "run it once more after midnight" does not reach it. Found 2026-12-01; not changed.

## USGS's table of surveys that cannot be written ends an Alaska search in the stop's sentence

`oprsurveys.fetch_wesm` raises `IndexUnavailable` when the fetched table cannot be written (a full disk, no
permission), as for a table not fetched; `versions.has_data_near` turns it into None, so an Alaska `--source auto`
search at a place without the cached table stops with "USGS's index did not answer…", although the fault is this
machine's (every other local fault raises since wave B-3's fix round 1). Found 2026-12-02 by the scope review;
B-1's behaviour, not changed.

## A survey's record that cannot be written after a good measurement is measured again at every search

`oprsurveys.survey_record`: when the measurement succeeds and the record cannot be written (`_write_json` prints the
error and goes on), the search uses the record made in memory, but no record and no `.failed.json` stay, so every
following search that reads the survey's answer measures it again (its requests to USGS). Found 2026-12-02 by the
code review (round 2); B-1's behaviour, not changed.

## `tools/truth_study.py`'s sources step stops at an Alaskan cluster when USGS's index does not answer

`truth_study.py` calls `choose_source("auto")` per cluster (about line 490) and does not catch the new stop of wave
B-3 (`messages.UserError`, code `lidar_not_known`): a cold Alaskan cluster with USGS's index not answering, or the
tool's offline mode, ends the whole sources step; before the wave it kept `alaska`. Found 2026-12-01 by the code
review; not changed.

## The test lock fails with a relative path to the program

`tools/test_lock.py run -- .venv\Scripts\python.exe ...` (a relative executable path) fails, while the same command
with an absolute path runs. Seen 2026-11-15 by agents LT and TO (batch 5 wave 2), not reproduced or traced; give the program by its
absolute path.

## Clock-bound tests fail under a parallel full pytest

Two tests assert wall-clock times that a loaded PC misses; each passed when run alone (2026-11-15, batch 5 wave 2:
not caused by its changes; the tests are unchanged):
- `tests/test_web.py::test_quick_lane_idle_and_prompt` asserts each of five quick-lane answers within 0.5 s
  (`time.monotonic() - started < 0.5`): 0.85 s in the CE agent's full suite and again in the merged wave 2 suite.
- `tests/test_probe.py::test_timeout` runs the probe with `timeout=0.5` over a slow source (3 s) and a fast one and
  asserts "2 checked, 1 failed": under load the fast source misses the 0.5 s too. Failed in batch 5 runs (agent CE)
  and twice on CI's Windows runners (2026-11-14, 2026-11-17). Since 2026-11-23 its timeout is 2 s (the user's
  choice: the number is the test's setting; the slow source's 3 s still never fit). The quick lane's 0.5 s above
  stays: it says how promptly the app answers.

## CI's Windows tests part takes 55 to 59 minutes since 2026-12-08

The part `tests (windows-latest)` of `.github/workflows/ci.yml` (the offline suite without the 3D files, four
processes) took 37 to 45 minutes in the five runs before the build of step 1's strips (docs/performance.md, "Step
1's strips side by side on threads") and since then: cut at its limit of 60 minutes at 99.9 % with nothing failed
(CI 48163597976; one test of that build ran its serial part five times and was made shorter the same evening), then
57, 55, 58 and 59 minutes (CI 48177936761, 48243179915, the tag run of `history/view3d-checks`, 48251965028). The
run is slower evenly from its first minutes, tests that build does not touch included; the Linux part, with the
same four processes, is unchanged (28 to 42 minutes). The cause was not established then: the strips' threads
beside the suite's four processes on a runner of four CPUs seemed the likelier one, slower runners the other (the
probes below speak against both). The limit is 75 minutes since 2026-12-09 (the user's choice), so that a push is
not lost while the cause is looked for. A part cut at its limit shows as "cancelled", not as a failed test.

Probed on 2026-12-09 (three runs of the part side by side on GitHub's runners, single runs; the job's minutes, as
above): the commit before the strips' build 48 minutes (that commit's own run's job, CI 48060571940, took 46
minutes on 2026-12-08, and 46 again in a re-run on 2026-12-09: the runners are not slower), `main` 57, and `main`
with step 1's strips on one thread 65. The tests' listed durations (0.5 s and more), summed over the four
processes: 10 329, 11 958 and 12 566 s. Tests new since that commit add 490 s, most of those seconds the strips'
own tests in `tests/test_offline.py`. The two files that grew most: `tests/test_offline.py`, 405 → 958 s (590 s
with one strip thread: its small tiled test searches, a resumed one among them, took 1.9 to 3.3 times as long with
three strip threads as with one, beside the other three processes), and `tests/test_units.py`, 410 → 737 s (755 s
with one strip thread; its test `test_median_of_rows_is_np_median` 109 → 206 s). The largest rises elsewhere were
seven long tests, 36 to 109 s each: two of the estimate's stop tests in `tests/test_sample_estimate.py` (+109 and
+97 s), the border study's neighbour boxes (+90), the offline country code (+60) and three warm-ups that compile
kernels (+59, +57, +36); some files got faster, `tests/test_country.py` 815 → 376 s and `tests/test_access.py` 541
→ 360 s. With one strip thread the part took longer, not shorter (single runs), so the strips' default does not
explain the part's rise, though the small tiled test searches themselves are slower with three. Of the summed
durations' rise (1 629 s) the new tests are 490 s; the rest is not established further. Closed at the 75-minute
limit (the user, 2026-12-09); nothing else changes.

## The ring test saw no imagery once on CI (2026-12-13)

`tests/test_view3d_ring.py::test_ring_drawn_within_its_budget[full-None]` failed once on CI's windows-latest runner
(CI 49174830254, `main` fc198927, a commit of docs only): `assert imagery, "the ring's overlay"` on an empty list.
It is Windows' "no buffer space" (the WSAENOBUFS entry under "Line volume, round 6", below), not the stall the
dump-dom harness had: the failed test's report carries a socket snapshot, "Edge's ERR_NO_BUFFER_SPACE on a request
of a page, a script". The snapshot does not name the script. What the page showed fits `ortho.js`, which holds the
test's two stubs: the launch took 18 s, the ring was "loaded" with its 8 elevation tiles and 0 errors, no imagery
entry was written (the patch's own tiles neither), and the credits lacked the stub's "Test imagery". So the page
drew the patch without the orthophoto `ORTHO_STUB` gives it, and the test, which does not check that its stubs ran,
read that as a missing overlay. The snapshot's counts on the runner: 117 TCP sockets, 35 of them in TIME_WAIT, 76
dynamic ports in use on IPv4 and 8 on IPv6, a non-paged pool of 220 MB, no System log event: far fewer sockets than
at the failures on the dev PC. `[phone-None]` and `[full-edges]` passed in the same job, and a rerun of the job
passed all seven tests (`[full-None]` with the credit and 34 imagery entries). Rerun the job before calling such a
failure a regression, and read the report's "socket snapshot" section first.

## The socket snapshot's hang test lost its quick command on CI (mended 2026-12-09)

`tests/test_socket_snapshot.py::test_a_command_that_hangs_is_cut_at_the_deadline` failed once on CI's windows-latest
runner (2026-12-09, a tag's run of a tree equal to main 790aaec0; main's own run of the same tree passed): its quick
command (`print(5)`) came back as TimeoutExpired, not as its output. The log shows only the parts' types, so the cause
below fits the failure but was not read from it. `tools/socket_snapshot.py`'s `collect()` read the commands one after
another, and the test lists the hanging one first: the quick one was read only after the 5 s deadline, with 0.05 s
for the read, and a busy runner's reader thread took longer. Forced on this PC with Python's pipe reader held 0.1 s:
the hanging command first lost the quick one's part 5 of 5 runs, the quick one first 0 of 5, no hold 0 of 5.

The mend (the user's "Mend the tool"): each command's output is read by a thread of its own from its start
(`Command`), so no answer waits for another command's read, and the 0.05 s is gone. The real snapshot's large
wevtutil answer drains as it comes; its time is unchanged (0.08-0.09 s in 20 readings, taken alternately with 20 of
the old tool, 0.07-0.09 s, beside another session's search). The hang test has a third command, listed after the
hanging one, that writes 1 MiB (more than its pipe's buffer) and then waits 0.5 s, so it can end only if it was read
while it ran: with the old tool it failed 10 of 10 runs, and listed first 0 of 10; on the mend 0 of 10, and 0 of 10
beside a load of 8. The CI case on the mend, with its own reader (`Command`'s) held 0.1 s and the hanging command
first: 0 of 5 lost the quick one's part. The held-pipe test reads the waits after the kills from `Command.read_by` and
`wait`: a copy that waits per command failed it 5 of 5, a copy that does not wait for a killed command's end 5 of 5,
the mend 0 of 10. A failure after the mend would mean a command of the test itself took over 5 s to start and end
(the large one takes longest: a start, 1 MiB, 0.5 s).

## `test_the_keyboard_keeps_its_place_when_a_box_goes_off` failed on this PC more often than not (mended 2026-12-04)

`tests/test_compare_causes_page.py::test_the_keyboard_keeps_its_place_when_a_box_goes_off` failed at its assertion
`at_off == RUN_TOO` (the focus on the third run's box, not on the box that went off): 2 passed and 4 failed of 6 on
`main` 6af7af8e (2026-11-27), 6 failed of 10 on 181973d2 (2026-12-04), each run alone. The fault was the app's, and a
person at the keyboard could meet it. A box that opens under its button (`Popover` of
`viewer/src/result/view/common.tsx`, eight users: Compare, Share, Download, the rename box, the favourites' picker,
the favourites page's menu, the account's and the cards' menus) gives the focus to its first control in a `useEffect`,
which Preact runs after the next frame or 35 ms, or at once when the box is drawn again before that. Tab and Space
pressed in between were taken back: the focus jumped to the first control. The test's keys came within that frame
in some runs and after it in others. With the effect held late by a probe the old code failed 6 of 6.

`Popover` now notes where the focus is as the box is drawn open and leaves the focus alone when it has moved into
the box since; otherwise it goes to the first control as before (the code review went through the eight users:
each ends with the same focus as before outside that race). The old test is unchanged and passed 20 of 20. A second
test, `test_the_opening_focus_held_late_keeps_a_place_the_keyboard_took`, holds Preact's after-paint step so the
race happens in every run, and first asserts that the hold caught the effect: 0 failed of 10 runs, and of 10 runs
beside a load of 8 (`tools/flaky_repeat.py`); on the old bundle 6 failed of 6, and 5 of 5 beside the load. Both are
Playwright tests: they run on a PC with the `ui` group, not on CI.

The two left then were mended on 2026-12-06. The box's Esc and outside-press listeners were added in that same late
effect, so an Esc or a press outside within a frame of the opening did nothing. They are now added in a
`useLayoutEffect`, from the box's first draw. The opening focus still waits for the frame, and a box that closed
itself before that focus came (Esc, a press outside, the focus leaving, its button) gets none: Preact runs the waiting
effect first in the closing render, which focused a control of the box going away. Two tests in
`tests/test_compare_causes_page.py`, `test_esc_at_once_closes_compare` and
`test_a_press_outside_at_once_closes_compare`, hold Preact's after-paint step, check that the hold caught the box's
effects, then press Esc, or press the header's empty middle, which takes no focus: on the old bundle each failed 10
of 10 runs, on the fix 0 of 10. The tests' `close_compare` now presses Esc at once (the user's choice): with the old
bundle that failed 1 of 10 runs of its users, with the fix 0 of 10. The favourites' "Remove from favourites" now ends
a "New folder" naming, as the picker's other ways out do, and the name typed stays for the next naming, as after Esc
(the user's choice; `tests/test_view_details.py::test_remove_ends_the_naming_of_a_new_folder`, desktop and phone: 10
of 10 failed on the old bundle, 0 of 10 on the fix). Playwright tests: on a PC with the `ui` group, not on CI.

## The search panel's tests lost their click on the map now and then (mended 2026-12-08)

`tests/test_web.py`'s `test_search_panel`, `test_search_panel_estimate_rate` and `test_search_panel_on_a_phone`
failed now and then in loaded full runs on this PC (2026-11-15 and 16: `KeyError: 'phone'`, a "timeout") and on
GitHub's windows-latest runners (CI runs 47656850828 and 47764164185, 2026-12-06 and 07: `test_search_panel`'s
"timeout", its page still at "Select the centre of the search: click the map.", each time beside another of them on
the same worker, with a "timeout" or `KeyError: 'phone'`). Each fires a click on the place map as soon as the panel is
in the page. The panel took the map's clicks in an effect of `useSearch` (`place.onPoint`, `useEffect`), which Preact
runs after the panel's first frame or 35 ms of page time; until then a click went to the place map's no-op. Under the
dump-dom harness frames come in real time while the test polls every 100 ms of virtual time, so a poll due within
those 35 ms clicked before the handler and set no centre; a user's click in that moment was dropped the same way.
Three hooks of `useSearch` are now `useLayoutEffect` (the user's choices), in this order: the map's click handlers,
the map's mode and an edit's first view (its drawn area, its centre, a box limit's fit), so a click from the panel's
first frame meets the form's mode and view (`.claude/rules/browser-tests.md`, point 1); the handlers alone let a click
in an edit's first frame set a centre the map then left, or a marker over Area (the code review's finding).

`test_search_panel_first_click`, `_editing_a_point` and `_editing_an_area` pin it: a MutationObserver clicks the
moment the panel appears, with no wait or timer. On the old bundle each failed 10 of 10 cases (the area edit only by
its drawing tools missing at the click), on the handlers-only bundle the two edits 10 of 10, on the mend 0 of 30.
Forced by holding the panel's answers until 10 ms before a poll: the old bundle failed 32 of 45 cases, then 15 of 30,
each a click before the handler or in its ms; the mend 0 of 30 (40 ms after a poll: 0 of 30 on each). The same hold on
`tests/test_shell_c.py`'s new search failed 5 of 10 on the old bundle and 0 of 10 on the mend.
`test_search_panel_modes` clicks no map and never failed.

The second code review found that the mend made an older fault certain: an edit's first view (a drawn or uploaded
area, a cell, a box limit) is fitted in the commit that draws the form and its 72 px bar, while Leaflet still holds
the map's size from before the bar (790 × 702 held, 790 × 630 shown at 1280 × 900), so an area whose height fell
between the two opened one zoom too close, its top and bottom out of view: on the old bundle whenever Preact's 35 ms
timer came before the frame, after the layout-effect change every time. The effect now calls `invalidateSize()` before
a fit (the user's choice: mend before merge). `test_search_panel_editing_an_area_fits_the_shown_map[drawn|box]` pins
it: 10 of 10 failed on the bundle without that call, 0 of 20 on the mend; on the old bundle 9 of 10 and 5 of 10
failed. The nine search panel cases then passed 10 of 10 runs alone and beside a load of 8. The mend moves 19-23
pixels of c-new-area's desktop shot (corners of the form's boxes) by 1 of 255; no design review (the user's choice).
Read only: what moves the timing on CI (slow answers and late frames on loaded runners), and that the local failures
of 2026-11-15 and 16 had the same cause.

## The folder picker's ring test tabbed past its only row (mended 2026-12-05)

`tests/test_view_kit.py::test_folder_rows_ring_inside` opens the favourites' picker with Enter and presses Tab until
a folder row has the focus. It failed once ([forced]) in a full pytest of the flaky-tests task's final tree on
2026-12-05, then 3 of 20 runs beside a load of 8 (`tools/flaky_repeat.py`), and 1 of 30 in a probe that logged every
focus change. The fault was the test's. `Popover` gives the focus to the picker's first control, its one row, after
the next frame or 35 ms; when that came between the loop's check (the focus still on the star) and its Tab, the Tab
took the focus on to "New folder" and the next Tab out of the picker, which closed. Forced in that order on `main`'s
tree, the old loop failed in every run where its check saw the star (5 of 5; in a sixth the opening focus came first
and it passed). The test now waits for that opening focus before the loop: the row then has the focus from the box's
script after the keyboard's Enter, and `:focus-visible` matches it as before; a Popover that stopped giving that focus
would make the test time out at the wait. With the row's ring drawn outside, or the forced-colours outline 2 px
outside (each rule overridden in the page of a copy of the test), the mended steps fail. The mended test passed 30 of
30 runs beside a load of 8 on the tree where it had failed 3 of 20. Not explained: why the failures came only on the
tree with both the browsers' refusal of outside hosts (`tests/browser_hosts.py`) and the Popover change of 2026-12-04
(0 of 20 runs on each of three trees without one or both; 3 of 20 against 0 of 60 is unlikely to be chance, Fisher's
exact test p ≈ 0.014).

## A test server's port could be taken before the server bound it (mended 2026-12-05)

Fifteen test files started uvicorn in a thread on a port picked by binding port 0 and closing the socket; two tests
started a child process on such a port (`findaline.py view` in test_view_command, `tools/lan_app.py serve` in
test_lan_app), and so did the regression harness's check_browser (`tests/regression.py`, `findaline.py web`) and three
tools (`tools/ui_shots.py`, `tools/view_numbers.py`, `tools/perf_run_load.py`). Under a parallel full pytest (another
xdist worker's server) or beside another session's suite under the test lock, the number could be taken in that gap:
uvicorn logged WinError 10048 and ended its thread with `sys.exit(3)`. Four of the waits had no deadline and hung the
test (test_web's `_server`, test_public's `_public_server` and its signed-in test, one in test_shell_c), as did the
three tools; the others failed at their 30 s deadline or at their first request, never with uvicorn's reason. Seen in
tests/test_rename_home_page.py on 2026-12-05. With the port held by another socket (a scratch copy of the old pattern,
Windows 11, 20 runs each): the old `_server` hung in 20 of 20, an old wait with a deadline failed in 20 of 20 (a plain
hold and an SO_REUSEADDR hold); the new helper started and answered in 20 of 20 under both holds (the hold refused).
Now a test's server keeps the socket it bound (`tools/held_port.py`: `uvicorn.Server.run(sockets=[sock])`) and waits
for the start at most 30 s, failing with uvicorn's own reason; a child process binds port 0 itself and prints the port
after the bind (`findaline.py web --port 0`, `view --port 0`, `tools/lan_app.py serve --port 0`), its lines read by
`held_port.ChildLines`, which fails at once, with the child's exit code and last lines, when the child ends before the
line; the two closed-port tests keep their port bound and not listening (`test_gdal_connect.refusing_port`), and the
metrics test lets its server bind port 0. A source check (`tests/test_held_port.py`) fails a file of tests/ or tools/
that picks a port and gives it up again, or binds a number it did not bind as port 0 itself (the deliberate ones
listed with their reasons; what it does not read is listed in `port_picks`). An HTTPS test server's shutdown waits for
the open TLS connection of the test's own client (uvicorn's "Waiting for connections to close") until the test's
objects are freed: `tests/test_device_page.py` therefore only asks its server to end and its fixture joins it after
the test (joined inside the test, 10 s were spent on every run; the user's choice of 2026-12-05).

## Two result view tests failed once each in a full pytest (2026-12-03)

Each failed once in a parallel full pytest (six workers, under the test lock) of a branch that touches nothing of the
result view, and each passed alone five times of five on the same tree; the next full run of the same tree was
clean both times.
- `tests/test_view_parity_pages.py::test_share_page_in_the_view[phone]` (the slope default's branch at 18b167b8): its
  S7 assertion, `view["seen"] and set(view["seen"]) == {"none"} and view["served"]`, saw an empty `seen`. Mended
  2026-12-04: the next section.
- `tests/test_view_parity.py::test_details_and_profile` (the search form's warnings at 58296f90): "KB8: the focus
  handed to the line before: not reached in 30000 ms" (`Page.wait_for_function` timed out). The cause is not found:
  run it alone before calling a failure of it a regression. On 2026-12-08 it failed once in a one-process full suite
  at 2 numba threads and once in 20 runs alone, on a branch that changes nothing of the result view (step 1's strips
  side by side), and passed 15 times of 15 alone on `main`'s tree in the same hour.

## The disk notice's recorder saw nothing now and then (mended 2026-12-04)

`tests/test_view_parity_pages.py::test_disk_notice_with_the_view` (M2) and `::test_share_page_in_the_view` (S7,
desktop and phone) failed now and then with an empty `seen` (2026-11-29, 12-02, 12-03, and twice in one full run of
2026-12-04). The fault was the tests': their recorder, `NOTICE_SEEN`, was a MutationObserver only. The disk notice
is the map page's last element; when the parser inserted it and reached the page's end in one go, Chromium fired
DOMContentLoaded with the observer's records still waiting, the page's own listener (`viewer/src/map/main.tsx`
`start`) removed the notice, and the observer's one callback found no notice to read. Seen in a probe that read the
observer's own records (a browser of its own per load, a CPU load beside): 21 of 150 loads had that order, each with
`seen` empty. The recorder now reads the notice also from a capturing DOMContentLoaded listener on window, which
runs before the page's listener on document: 23 of 150 loads had the order, each recorded `["none", "none"]`, and
none ended empty. With the rule that hides the notice taken out of viewer.css, or the page marked served only at
DOMContentLoaded, both tests still fail (the code review's runs). Not explained: the rate rose with the bundle
rebuilt by the Popover change of the same day (0 of 36 runs with the bundle before, 8 of 33 with the rebuilt one),
though the two differ only in minified names. `tests/test_disk_notice.py`'s pages with the same observer have a
script after the notice, before which the callback runs (0 of 60 in the review's probe), and its failing-module
page never removes the notice: left as they are.

## Browser tests of the new-search page waited for OpenTopoMap's tiles (mended 2026-12-04)

The new-search page's default base map is OpenTopoMap (`viewer/src/baselayers.ts`), and the browser tests open the
page with Playwright's `page.goto(..., wait_until="load")`, which waits for the map's tile images. On 2026-12-03,
from about 08:30 to before 11:16, `a.tile.opentopomap.org` did not answer (no answer in 20 s; `tile.openstreetmap.org`
answered in 0.2 s): pages took about 22 s to load, and a full pytest ended with 69 failures, all
`Page.goto: Timeout 30000ms exceeded` on `...index.html?ui=c#new`, in `test_name_pickers.py`, `test_start_view.py`,
`test_keyboard_app.py`, `test_shell_c_search_page.py`, `test_access_page.py`, `test_view_kit.py`,
`test_controls_kit.py` and `test_layer_page_layout.py`. Two of them failed the same way on `main`'s own code
(140de884), and the next full run, with the host back, was clean.

Mended: the tests' browsers ask no outside host. `tests/browser_hosts.py`, a pytest plugin registered by
`tests/conftest.py`, refuses every host but this PC at every Playwright launch (Chromium by resolver rules, WebKit by
a proxy of its own that resets each connection), and every headless Edge command line of `tests/` carries the same
rules (`edge_offline()`): a tile now fails at once instead of holding the page, and no test reads a tile's picture.
`tests/test_start_view.py` passed 20 of 20 in about 16 s with every tile refused; the 77 browser files passed with
the outcomes they had before, test by test (one difference in a later pass: `test_view_link.py::test_sheet_moves`
on WebKit, listed below as flaky under load, passed 3 of 3 alone). A guard fails a test whose page asks a host off
`ALLOWED` (the three tile hosts of the maps), naming it. Not covered: a browser started by a child process,
Playwright's own HTTP client (`page.request`, not a browser), and on headless Edge the guard (refused there, but no
test names the host). `tools/ui_shots.py` and the other tools run by hand still use the real hosts.

## `test_the_worker_tells_the_estimate` passed or failed by the checkout's path (mended 2026-12-04)

`tests/test_sample_estimate.py::test_the_worker_tells_the_estimate` failed on 2026-11-23 in the worktree of line
volume's round 7 server work, on that branch and on `main`'s code (b1434458) alike, at the same path: its job meant
to be refused by the 2 % sample's estimate ended "failed" with `too_many_lines_early` (the early check during the pair
search) instead of `too_many_lines_estimate`. At another path the same code passed, and so did each of the branch's
commits there. The sample is seeded by the search's hash, which holds the clip's file path, so the anchors the sample
counts change with the folder the repository is checked out in, and with them whether this case's estimate refuses.
The test's case sat near the refusal's edge for some paths.

The same file's `test_the_band_and_its_codes` failed the same way on 2026-12-03 in the worktree
`.claude/worktrees/ci-disk` (`assert (1394761 == 1394761 and 0.0 > 0)`, alone and in a full run). The sample is 12 of
the clip's 620 anchors with an open direction: with the clip named by that worktree's path they start no line
(estimate 0), by another worktree's 310, by the main checkout's 2 273, by the hosted runners' 620 (Windows) and 1 033
(Linux), where the test passes (the search finds 1 301; one process, the same code, only the name in the hash
changed). `test_a_pass_that_crosses_with_its_last_part_ends_as_today` (added 2026-12-04, f9c4f723) failed in that
worktree the same way (`estimate > 10` with an estimate of 0; with the tests' folders kept too) and passed in the
main checkout.

Mended in the tests (2026-12-04); the app is as it was and still seeds its sample by the hash. The three tests draw
their sample with a seed of their own (`_pin_seed`: `search.sample_estimate` gets seed 66 where its caller passes
none; estimate 1 395, the search finds 1 301), so every checkout counts the same anchors. The band test's "close"
search had two outcomes, accepted or refused by the full search's checks, and which one ran depended on the path
too: it now runs with two seeds, 66 (accepted) and 15 (estimate 1 137, refused), and asserts which outcome each
gives; every assertion it had is kept. On `main`'s code at the path `.claude/worktrees/ci-disk` the band test and
the last-part test failed in 2 of 2 runs; with the seeds the file passed at that path and two others and in a
Linux container (33 passed, 2 skipped: its two page tests need Node). With the close warning, the memory refusal
or the line refusal switched off in the app, both parameters fail; with both line checks off only the under-seed's
fails. Three things to know. A change of the clip's anchors or of numpy's permutation stream moves both
estimates: the outcome's assertion then fails and new seeds must be picked (the test file's comment says how
seeds 0 to 99 came out). The tests that show the app's own rule stay on the hash's seed
(`test_the_same_estimate_for_any_number_of_threads`, `test_the_estimate_and_its_variance_against_every_unit`), and
one of them can still fail by the path: its parameter `[5]` asserts `variance > 0` on a sample of 12 of 619
squares, which is 0 for 6 of 40 000 seeds tried (about one checkout path in 5 000 at the cut core; such a path
fails every time). And `tests/test_access_search.py::test_the_access_stage_after_the_estimate` (both parameters)
draws its sample with `ESTIMATE_SEED` (20) since 2026-12-06: on the hash's seed, which holds the scene's path under
pytest's temporary folder, it failed about one run in 3 100 (counted exactly: when every anchor drawn starts no line
the estimate is 0 and the early check refuses later; seeds 2597 and 1896 fail every time). A change of the scene, the
anchors or numpy's permutation stream can make the seed fail in every run: pick a new one as the file's comment
says.

## `test_quick_lane` fails at some times with "disk I/O error"

`tests/test_web.py::test_quick_lane` failed on 2026-11-17 in a full pytest of the ui-shots-waits branch with
`sqlite3.OperationalError: disk I/O error` at `jobs.py:447`, raised while the test client shuts the app down (the
scheduler and its worker still running beside it, a proxy set in the environment). Alone it failed 2 of 5 runs on a
clean checkout of `main` (bca2aa6) and 2 of 5 on that branch, which touches neither `jobs.py`, `web.py` nor the test;
it passed at f2f8015 and 2a04f84 in single runs, so no commit is known to have brought it in. The disk had 200 GB
free. The cause is not found: an SQLite file of the test's `tmp_path` held or removed by another process while the
app closes is the first thing to check. Before calling a failure of it a regression, run it alone a few times on a
clean checkout of `main`.

**Found on 2026-11-23: it is the app's, on Windows, not the test's.** Alone on `main` b1434458 it failed 5 of 46
runs with "disk I/O error"; in the three of them whose errors were recorded by name (six errors) it was SQLite's
extended code `SQLITE_IOERR_TRUNCATE` at a new connection's `PRAGMA journal_mode=WAL` (in `quick_take`,
`quick_forget` and the scheduler's `interrupted`, the last right after `kill_tree` and `join`): at the moment the
scheduler kills the quick lane's process for a task over its time, not at the app's end as such. The likely
mechanism (read from the error's name and SQLite's code for Windows, not shown): a connection that finds itself the
only one resets the database's shared-memory file (`jobs.sqlite-shm`), and Windows refuses that while the process
going away still has the file mapped. Shown with sqlite3 alone, no code of the repository: after the kill of a
process holding 600 MB the error came in 16 of 60, 9 of 40 and 15 of 60 rounds, up to 149 ms after the kill; after
the kill of one holding nothing in 0 of 60 rounds once and 3 of 60 another time; processes of 3 000 and 8 000 MB gave
none in 16 and 8 rounds (so the size does not decide it simply); none in 240 rounds once the pragma was tried again.
`cache.wal` now tries a connection's opening again after that one error (six pauses, 1.6 s in all; any other error
is raised at once; the pauses run in the web's thread pool for most calls, on the event loop where the web calls the
queue directly: `web.quick`'s `quick_forget` on its error path, the app's end with `scheduler.stop()`, `osm_job`).
With `Jobs._db` under the same kill: jobs.py as it was (`main` b1434458) 2 of 80 rounds with the error, with the
retry 0 of 80; the test alone 0 of 40 runs. **Every database opened in WAL mode has it** (the user's "try it", 2026-11-24): jobs.sqlite,
accounts.sqlite, audit.sqlite and a country's manifest through `cache.wal`; the cache's index (`cache._connect`) and
the test lock's queue (`tools/test_lock.py`, the retry written out: it imports nothing of the checkout) in their own
loops; `tests/test_web.py::test_no_module_switches_a_database_to_wal_on_its_own` keeps it so. At those two openings
the kill gave the error in 2 of 400 rounds each with `main`'s code and in 0 of 400 with the change: the error is
there, but too rare in this experiment for these counts to show that the wait removes it; that rests on each
opening's test and on the 240 rounds above.

## Two jobs added in one second could draw the same id (mended 2026-11-23)

`tests/test_web.py::test_status_events_in_the_order_of_the_changes` failed once (a full run of the USA's 1 m task,
2026-11-23) with `sqlite3.IntegrityError: UNIQUE constraint failed: jobs.id` in `jobs.add`: a job's id is its second
and six hex digits, and the test adds 150 jobs at once (about 1 run in 1 500 by the count of pairs). `Jobs.add` now
draws again while the id is taken (`test_a_job_whose_id_is_taken_gets_another`). The cause is read from the id's
form; no run of the old code was made to fail on it.

## `test_rclone_stderr_never_printed` failed when run at 22:22 UTC (mended 2026-11-23)

`tests/test_mirror_publish.py::test_rclone_stderr_never_printed` looks for five words of rclone's stderr in the tool's
output, the port "2222" among them, and the tool prints the trash folder's name at unpublish, with its time stamp:
in CI 45277159653 (Windows, 2026-11-23 22:22:01 UTC) that was `madeira-20261123T222201Z`, and the test failed with
nothing of the stderr printed. Any stamp with "2222" in it does that, about 100 seconds of a day. The test now holds
the stamp (`mirror_publish._stamp`, as `test_a_move_never_lands_on_an_existing_target` does); with the tool's clock
at that moment the test as it was fails and the new one passes.

## The download window's interval and a row without its cells (mended 2026-11-23)

Tests of `tests/test_area_download_tui.py` failed now and then with `NoMatches: No nodes match '.state' on
AreaRow(...)`: two tests once each on CI's Windows runners (2026-11-18) and
`test_a_continent_without_rows_has_no_group` in a full run here (2026-11-23), each passing alone; two more had
failed on CI on 2026-11-14 with the same error for '#summary', mended since (`Downloads._static`). The stack is the
window's own: its 2 s interval (`refresh_states`) called `AreaRow.show` on a row whose cells were gone, as widgets are
while the window closes; `Downloads._static` and `refresh_summary` already allowed for that, `AreaRow.show` did not,
so a window closed at such a moment ended with a traceback too. `AreaRow.show` now keeps the state and shows nothing
when the row has no cells (`test_a_row_without_its_cells_takes_a_state_quietly`; on a row never mounted the tool as
it was raises NoMatches, the new one returns).

## Two searches saved at once on Windows: one could fail reading the other's run.json (mended 2026-11-24)

`tests/test_web.py::test_two_jobs_computing_at_once` failed once on CI's Windows runner (run 45285547602,
2026-11-23): one of its two jobs ended "failed" with `PermissionError: [Errno 13] Permission denied:
...\runs\<the other job's run>\run.json` at the `open` of `runs.list_runs`, called by `runs.write_index` at the end
of `search.save_run`. The trace shows no more than that refusal; the rest of the account is read from the code. The
listing runs under `cache.runs_lock`; the other slot's `runs.save_results` writes its run.json outside it
(`cache.replacing`: a temporary file moved to the name, the run's one write of it), so a listing can meet the file
at the moment it appears; the failed job's own run was saved by then (`write_index` comes after it in `save_run`).
If so, it is the app's, on Windows with two compute slots, not the test's. Shown on this PC (2026-11-24) with
`cache.replacing` in one process and `list_runs`' two steps (`os.path.isfile`, then `open`) in another that waits
for the file, two runs of 3 000 new files each: the open was refused 2 425 times in the first; in the second, which
also counted the files, 3 337 times at 1 816 of the files, each of them read on a later try, 7 ms after its first
refusal at the median and 29 ms at the longest; the writer was never refused. With one file replaced in place:
1 184 and 1 263 opens refused, and 1 697 and 1 621 of the writer's 3 000 moves. What holds the new file for those
milliseconds is not established (the move's own handle, opened for deleting, which Python's `open` does not share;
or a scanner opening a new file; the PC was loaded by other sessions' runs). `list_runs` is also what the web's
lists of runs call (`web.py`), without the lock.

**Mended for the listing** (the user's choice of 2026-11-24, the option worded "A short wait in runs.list_runs after
a refused read"): `runs.list_runs`
opens a refused run.json again after each of `runs.READ_PAUSES` (seven pauses, 1.58 s in all, over fifty times the
longest hold measured; then the error as before). On Windows only: on every other system there are no pauses and a
refusal is raised at once, as before. Shown through `list_runs` itself while another process saved 3 000 new runs
with `cache.replacing`: the code as it was (`main` b248ddb5) raised PermissionError in 1 774 of the 3 000 rounds;
the mended code in none, having waited in 1 711 of them, once each (10 ms).
`tests/test_units.py::test_a_listing_waits_for_a_run_json_windows_refuses` makes the refusal with a fake `open`.

**Mended for `cache status` too** (the user's choice of 2026-11-24, the option worded "Mend `cache status` as
well"). Until then this entry said of every other reader of a run.json that it reads runs saved earlier. That was
wrong for the two that go through the runs folder, as the listing does. `update.changed_runs` (its one caller
`update.status`, the command `findaline.py cache status`) opened each run.json it found, and a refusal ended the
command with the PermissionError. Shown through `changed_runs` itself while another process saved 3 000 new runs
with `cache.replacing`: the code as it was (`main` 47d46aa4) raised PermissionError in 1 091 of the 3 000 rounds;
the mended code in none in two runs, having waited in 755 and in 892 of them, once each (10 ms). It reads through
the listing's waiting read now (`runs.read_meta`: the same pauses, on Windows only);
`tests/test_units.py::test_cache_status_waits_for_a_run_json_windows_refuses` makes the refusal with a fake `open`.
Since the data record (the same day) a run.json still refused after the last pause no longer ends the command: that
run is named as not checked ("its run.json cannot be read") and the other runs are listed (the user's choice of
2026-11-24); and a run folder taken away between the listing and the read (a run being removed, `runs.park_run`),
which ended the command with a FileNotFoundError, is no run any more and is left out. Only that: a run.json missing
while its folder is there, or while the runs folder cannot be reached (Windows reports a lost network drive as "not
found" too), is named as not checked, so a drive that drops never reads as "nothing changed".
`runs.run_state` (the command `findaline.py runs remove-old`) needed no mending: it takes a run.json it cannot open
for a run to skip ("cannot read now"), never for an old one.

**Mended for the readers handed a run** (the user's choice "d" of 2026-11-24, the option worded "those readers wait
too: they read through the same waiting function"). They are the web's `has_store` and `take_export` (an export),
`web.profile_problem` (the public site's bounds check of a profile, a 3D view or a reach), the quick lane's tasks (a
profile, a 3D view's terrain or canopy, a reach, an export: `jobs.export_bytes`, `linestore.export`) and the commands
`findaline.py export` and `view` (`findaline.app_holds`). They opened run.json bare, safe only while a saved run's
run.json was written once (`runs.save_results`): whatever replaces it in place puts each of them where the listing
was. They read it through `runs.read_meta` now (the same pauses, on Windows only; after the last pause each answers
as before for a file it cannot open), the web's three in a worker thread (`run_in_threadpool`), never on the event
loop. Shown on the development PC (2026-11-24) with one run.json of 31 KB replaced in place 3 000 times by
`cache.replacing`, from another thread of the readers' process and from another process, while four of them
(`profile_problem`, `export_bytes`, an export's POST and its GET) went round without pause, twice each: the code as
it was (`main` c9add3ce) answered wrongly in 15 to 71 of 317 to 351 calls per reader, every wrong answer a refused
open; the mended code in none, having waited in 356 calls, after at most three pauses (84 ms). A bare open retried
every 0.5 ms read a refused replacement after 13 to 15 ms at the median and 204 ms at the longest (twelve runs of
3 000 moves): a replacement is held longer than a new file (29 ms above), so the 1.58 s of pauses are about 8 times
the longest replacement measured. `tests/test_run_readers_wait.py` makes the refusal with a fake `open`.
What it costs: a run.json that can never be opened (a permission denied, not a folder of that name, which `isfile`
turns away first) answers 1.58 s later than before with the same answer, on Windows only (`/api/reach` stops at its
first check, so 1.58 s too; in the quick lane, one task at a time, the next task waits as long).
Not covered:
- **A run.json absent for a moment** (the user's answer 9 of 2026-11-25: "Known limit", the option worded "Write it
  into the known bugs with the measurement. Nothing more is built."). In 2 of those twelve probe runs, one from a thread and one from a
  process, the name was not there at all about once per move (`FileNotFoundError` 2 910 and 2 375 times,
  `os.path.isfile` False as often); in the other ten, in four further cases and in every reader's run, never. Its
  cause, how long it lasts and its error code were not caught; the writer saw no error. `read_meta` does not wait for
  it, nor do the `isfile` checks of `list_runs` and of the web's `may_open` (behind `run_access`): a reader meeting it answers as for a missing file
  (`profile_problem` no profiles, an export's POST a 500 and its GET a file named by the run id, the quick lane's
  task a 500, `export` and `view` a traceback; a listing leaves the run out, an access check answers 404). Windows
  only; the public site runs on Linux.
- `runs.run_state` (`runs remove-old`) still opens it bare: a refusal is "cannot read now", the run skipped, never
  removed.
- `view`'s second read: `app_holds` asks the local app for the run's run.json, which the local app's static files
  (Starlette's `StaticFiles` at `/runs`) open bare; a refusal there makes `view` take the app for another program
  ("Port answers, but not with this run"), read from the code, not run.
**The rename of a run** (line volume's round 7: the public site's `POST /api/runs/<id>`, `runs.rename_run`) is such a
writer: it replaces a saved run's run.json in place (`cache.replacing`, under the runs lock, the last of its
three files), so on Windows the readers above meet it as they meet a saving. Its own read of the run.json goes
through `runs.read_meta` too (the user's answer 10 of 2026-11-25, "Yes, it waits too"): it waits up to 1.58 s under
the runs lock, then answers 409 ("the run is in use"); `tests/test_rename_read_waits.py`. Its own moves are refused
while a reader holds the file: the route answers 409 and the rename is left half done ("Line volume, round 7"
below). On the development PC (2026-11-24), with listings going round without pause in another thread of its
process, 1 039 of 3 000 renames were refused so (PermissionError; the listing of then, without its pauses).
A red `test_two_jobs_computing_at_once` on Windows with this error after 2026-11-24 is new: the hold then outlasted
the pauses, or it came at another reader.

## The 3D view's "Only valid lines" shows an empty scene in WebKit's screenshots

`tools/ui_shots.py`'s page `view3d-valid` (the 3D view at `?level=full`, the tool "Only valid lines" clicked, then a
wait for `data-reach="1"`) on the iPhone 13 profile (Playwright's WebKit on Windows) has no terrain and no line, only
the anchors' handles: in both themes and in both whole-set runs of 2026-11-16 (the clip's run, `main` 2f019d6). The
same page on the Pixel 7 and the desktop (Chromium) is drawn, and so are the iPhone's other twelve 3D pages
(`view3d-full`, `view3d-trees`, `view3d-point` among them). In one of the two runs the pill "Checking valid lines…"
was still shown although `data-reach` was already "1". Not looked into: either the reach overlay's pass leaves
WebKit's canvas empty (a fault a real iPhone would show too), or WebKit's screenshot misses the frame drawn after
it. The first check: the page on a real iPhone (`tools/device_page.py`).

## Five tests fail on macOS (arm64) on `main` itself

Seen 2026-11-08 on a MacBook (Apple silicon, macOS 26.6.1; Python 3.15.2 from uv, numpy 2.5.4, numba 0.68.0,
scipy 1.18.1, rasterio 1.5.2) at `main` d466347 and at 7aeadc4, so before any branch of that day; the Windows PC,
where the tests and the regression baselines were made, passes them. The full offline `pytest` ends with
`5 failed, 13xx passed, 163 skipped`:

| Test | What it compares | What fails on the Mac |
| --- | --- | --- |
| `tests/test_end_zone.py::test_search_equals_brute_force[sag-reject-False-False-150.0]` and `[sag-mark-True-True-None]` | `linesearch.find_valid_lines` against the brute force over `helpers.evaluate_line` with the sag model, every value of every line equal | the sorted lists differ at rule `(0.0, 0.0, 0.0)` (no zone, no lift): the kernel and the brute force disagree on at least one line's values |
| `tests/test_end_zone.py::test_evaluate_lines_matches_evaluate_line` | `linesearch.evaluate_lines` against `helpers.evaluate_line` with `==` (the sag model among the cases); passes alone, fails when the file runs | `fast.lines() == slow` is False for a sag case |
| `tests/test_end_zone.py::test_heights_include_the_lift[sag]` | the heights of `evaluate_lines` at a lift equal `evaluate_line`'s (`height_max`, `height_mean`, `high_pct`) | a line's values differ (the assertion names anchors `[56, 96]`, `[98, 36]`) |
| `tests/test_neighbours.py::test_neighbours_resampled_as_set[30]` | the neighbour fill at the grid's own resolution: `nearest` leaves every pixel on the synthetic ramp's values, `bilinear` almost none | `np.isin(results["nearest"], ramp).all()` or the bilinear share fails: GDAL's cross-CRS warp lands on other values |

What they have in common: float-exact comparisons of numba kernels (the sag model's `_evaluate`/`_interp` against
Python's `np.interp` and the catenary of `sag.py`) and of a GDAL warp between two CRSs. The formula model's cases
pass, so the difference lies in the sag table's arithmetic (libm on arm64 against x86-64, or numba's fast-math
choices) and in PROJ/GDAL's transformer on this platform, not in the search's logic. The regression set's checksums
are the Windows PC's: a run on the Mac (R16, 2026-11-08) gave another `lines.csv` checksum with the old code too,
while R9, R18, R26, R29-R32, R40, R50 and R55 were equal.

To do, as a task of its own: run the four sag cases with the difference printed (which line, which value, how many
ULP), decide whether the kernels or the tests should tolerate it, and check the warp's resampling flags on macOS.
Until then a full run on the Mac that fails exactly these five is not a regression of the branch under test.

## The test lock's timeout does not count the time the Mac sleeps

`tools/test_lock.py run --timeout S` kills the command after S seconds of `subprocess.Popen.wait`, which counts
monotonic time; macOS stops that clock in sleep. On 2026-11-08 a full `pytest` run under `--timeout 2400` sat
94 minutes while the Mac slept from 15:40 to 16:27 with maintenance wakes: a test's TCP connection to the test
server broke in sleep (`tests/test_windows.py`'s cut-short answers, waiting in GDAL with no socket timeout) and the
wrapper's 40 minutes never ran out. Run long suites under `caffeinate -i` on a Mac, or keep the lid open. A fix
would compare wall-clock time in the wrapper's poll and give the range reads a socket timeout.

## A search without lines cannot delete its work folder on Windows

Seen 2026-11-08 by the truth check (docs/truth-check.md), also on the Żabi Koń clip: `findaline.py` on Windows
prints "Could not delete the work folder" after a search that stops without lines (no anchors, no lines). The
memory-mapped grids of step 1 are still referenced by the exception in flight when the folder is removed, and
Windows refuses to delete a file with an open mapping. The search's result is right; `work/<id>/` stays on the disk
with its grids (tens to hundreds of MB a search) until someone removes it. `tools/truth_study.py run` removes the
folders its children leave; the command line and the web worker do not (the worker's housekeeping removes old work
folders later). A fix would release the grids (drop the references, close the views) before the removal, or remove
the folder after the exception has been handled.

## Near the antimeridian a point or area east of 180° is drawn off screen

Seen 2026-11-27 by map-start's code review of the place map (`app/PlaceMap.ts`). A longitude a place map hands on is
wrapped into ±180 (`startView.wrapLon`), so a request is valid, and `worldCopyJump` brings the view back to the main
copy after a pan across 180°. Two cases stay:
- at the zoom-6 start for Pacific/Fiji (its centre west of 180°), a click east of 180° without a drag draws the marker
  on the main copy, about 15 600 px off screen;
- after a far `setView` at the same zoom (e.g. "Go to a place"), a drag across 180° does not jump: Leaflet recomputes
  the jump's world offset only on `zoomend` and when the map is ready.
The request and the estimate are right; only the marker, its circle and the estimate's outline are drawn on the other
copy. A fix draws them on the copy nearest the view's centre.
- A polygon drawn across 180° with a pan between its corners (the view jumps back to the main copy between them)
  mixes the two copies: an edge of about 360°, which `area.check_geometry` accepts (before `worldCopyJump` such
  corners lay beyond 180° and were refused). The public site refuses the area by its size; the local app would
  estimate a band round the globe (the delta code review's D3).

## Four CLDR spellings of time zones give the account's country of a neighbour

Seen 2026-11-27 by map-start's code review: `accounts._zones` maps a browser's time zone to a country through
tzdata's links, and four spellings Chromium and Edge report link to a zone merged into another country's:
America/Coral_Harbour (Canada) → Panama, Africa/Asmera (Eritrea) → Kenya, Pacific/Truk and Pacific/Ponape
(Micronesia) → Papua New Guinea and the Solomon Islands. The account's country (`users.country`, the statistics of
where users come from) is then the neighbour's. The place map's zone table has the same links mended by its own
table (`tools/zone_places.py` `OWN_ZONE`); `accounts.py` could take that table.

## The end zone's 25 % cap is one step too long on some diagonal lines

Seen 2026-11-08 by the truth check: `helpers.zone_steps` takes the `ceil` of `min(end_zone, ZONE_CAP·L)·steps/L`.
On a slightly diagonal line under the cap the product is 15.000000000000002 for an exact 15, so the zone gets 16
steps, one more than 25 % of the line. Its twins repeat the arithmetic (`linesearch._zone_steps`, the viewer's
`endzone.ts` `zoneSteps`), so the three agree with each other and the tests comparing them pass. A fix changes all
three together and the results of searches with a no-fall zone (the relaxed test reaches one pixel less at each
end), so it needs the checks of `.claude/rules/line-test.md`, "Must stay in sync", for the end zone.

## A tiled area on a grid not exact in binary crashes

Seen 2026-11-14 by the line-volume task's review of the square rule, on a grid made for it, and older than the rule
(already on `line-volume` before it): a tiled area search on a grid whose resolution or origin is not exact in binary
(an own elevation file with 1.2 m pixels, corners on 0.6 + 1.2 k) always stops with "the tile … lies outside the
grid", raised by `search._tile_window`: the tile's clipped right edge is rounded up one pixel, so the tile reaches
past the area's grid. Grids whose resolution and origin are exact in binary (1, 2 or 2.5 m on whole or half metres)
are not concerned. A fix would place a tile's edges by the area grid's pixel indices (whole numbers) instead of by
coordinates.

## Tiled runs saved by a resume with no tile left: no data record, no credits (before the fix)

Found 2026-11-24 by the regression-failures task, and fixed: before the fix a tiled area search stopped
between its last tile and its saved run (killed while saving, or its save failed) and then resumed found no tile
left, skipped step 1 and saved a run without the record of the data used: run.json's `"data": []`, no
`attribution`, and ATTRIBUTION.txt says the data were not recorded. Its lines, terrain, shore and terrain origins
are right. A search of local files (`--elevation-file`) could not resume at all when a group needed its profile at
a tile edge. Since the fix the record is kept in the run's folder (`data_used.json`) and read back. The runs saved
so: a run folder with `progress.json` and `tiles/` whose run.json has `"data": []`. They are not repaired; search
again to get a run that names its data and credits.

## The data record: what it does not see (2026-11-24)

A run records what data it read (run.json's `identity` keys: docs/code-map/search.md), and the regression
harness, `cache status` and `tools/record_check.py` compare by it. Known and left:
- **Content replaced while a search reads it.** Closed since 2026-11-24 for a layer's files and the water mask's:
  each file is noted before the mosaic reads it and after (`mosaic.noted_before`, `cache.touch`), each note its
  stored checksum and its identity on disk (`os.stat`'s inode, time in ns, size), and a file whose two notes differ
  is not known (`mosaic.read_window`); a layer prepared twice in a run (a fallback's terrain for the terrain and the
  surface) never covers such a null (`search._merged_data`). A file written again with the same content while a
  layer reads it (a tile fetched again unchanged, or encoded again by another process) is not known too: files are
  never hashed for the record. Left (every writer moves the new file in first and writes its row after, hashing
  the file and waiting for the index's lock):
  - a file moved in before the note before the read whose row lands after the note after it (a writer's gap longer
    than the layer's whole read): the old checksum is recorded although the new bytes were read, `cache status`
    calls the file changed, the regression harness (its stored record holds the old one too) "same data";
  - a writer killed between its move and its row (a cancelled download, a stopped `cache update`): the new bytes
    stay under the old row for good, and every later run, `cache status` and the harness say "same".

  The OSM tiles of the coastline and of an area and the world file's edition are noted once, after their read: the
  coastline's tiles are read by `osm.theme` in `coast.sea_mask` and noted by `coast.identity` in step 1 after the
  sea mask, an area's by `osm.theme` in `area._near` or `from_spec` and noted by `area.Inputs.identity` once the
  area is built, the world file's edition asked again (`coast.world_file`) after the sea mask read it; a file
  replaced in between is recorded as read. A Nominatim answer is noted in the function that read it
  (`area.region`, right after `osm.search`).
- **A real change read as "re-encoded" by `cache status`**, in narrow cases: other content stamped in the same
  second as the entry's newest fetch, a writer's fetch time taken before it waited for the index's lock, a clock set
  back. The run is still listed; only the word is wrong.
- **A file replaced by hand** without the index being told reads "same": the index's stored checksum is compared,
  a file is never hashed again.
- **The order of overlapping files** of one layer is the code's (the first written wins), not recorded.
  `NewestPerSheet`'s order is total since this change (the name as the last key); no tied overlapping pair of
  sheets was in the real cache's stored answers then (8 indexes, 242 778 sheets), an area holding one could give
  other lines than before.
- **Checksums across machines.** A float tile is written again in the cache's encoding: its bytes may differ under
  another GDAL or rasterio for the same values, so a record made on one machine can read "data differs" on another
  (the record holds the versions, and the harness names a change of them). On one PC two caches that downloaded
  apart gave equal checksums (60 of 60 files, 2026-11-24).
- **What steers a search and is recorded only by its outcome**: Nominatim's answer for the country of a search's
  centre (the source's id is recorded) and, for two kinds of layer, an index answer (the files are recorded): the
  same record gives the same result, but a cache built from a record alone is not always enough to run the search
  again (docs/regression-tests.md, "The completeness check").
- **A filler or neighbour that read its files and filled no pixel** is left out of the record, as of the credits.
- **What `cache status` still touches or misses.** Since 2026-11-24 it changes no cached file, no index and no row
  and makes no folder, but SQLite's own side files beside an index are not left alone by SQLite's reader:
  - it writes into a `-shm` that is there (it notes its place there), which is the case beside an index a search
    has open, beside a `-wal` that still holds rows, and beside an empty `-wal` with its `-shm` left behind (by a
    writer that was killed, made by a test, or by the read-only read below; the next writer's close removes the
    two, which `status` used to do itself, opening every index for writing): on the real cache three `-shm` files
    beside an empty `-wal`, of unknown origin, got a new modification time and nothing else changed
    (`tests/test_status_readonly.py::test_a_wal_and_shm_left_by_a_killed_writer`);
  - it makes a `-shm`, or a `-shm` and a `-wal`, in the cases `update._read_only` names (a `-wal` without its
    `-shm`; `update._query`'s bound: a writer changed the index during three immutable reads in a row, then it is
    read read-only; none in the second code review's 40-s probes beside a busy writer, where reading read-only
    after one such read made 15 a run; an index dated in the future, a clock set back or files copied with a later
    time, is read read-only every time and left with a `-shm` and a `-wal` after each `status`).
  Not used: SQLite's `readonly_shm` (undocumented), and an empty `-wal` read as no WAL (a live connection that has
  only read, or has just checkpointed, shows one too). Beside a search an index's rows are read again when the
  stamp check of `update._query` sees a writer (the file's time or size, or a `-wal`). It rests on the file's
  modification time moving when a WAL is written into it, by at least a clock tick (NTFS up to 15.6 ms, ext4 and
  xfs a jiffy), so a file written less than `STAMP_MARGIN_NS` (0.1 s) ago is waited out first (at most 0.1 s a
  read, 0.3 s an index); measured on local NTFS. Not covered on FAT32 (2 s steps); not sound on a network share
  (the Windows client caches a file's details for seconds; a cache shared between machines is not supported). An
  index that cannot be read at the moment (a writer's lock over the timeout, a hot journal of a rollback-journal
  index) is named with the error's class, and the runs that read its files as not checked. A world file put there
  by hand gets its index rows only from `cache update` (`status` names it), so until then a search's
  `--update stale` does not check it after a year (`coast.world_polygons`: no row, never stale); until 2026-11-24
  the first `cache status` adopted it. Since 2026-11-25 every listing of the code that starts at the data, cache
  or runs folder takes that folder's name literally, `[` and `]` too, and the three places that compare a listed
  path with a built one as text (`ShaPerTile._cached_tiles`, `PackageVersions.cached`, `ZipSheetTiles._renewed`)
  compare them through `os.path.normcase`, as `glob` gives an escaped folder back with the system's separators and
  the disk's case (`tests/test_glob_folders.py` guards the listings). The few listings left unescaped are named
  there with their reasons: a pattern meant as one, a fixture's relative path, a research script.
- A run made before the record is counted by the rule of before (fetch times) and marked approximate; a relative
  `--slope-file` is not checked; a resumed run marked because earlier tiles exist keeps its mark even if the
  marking session stopped before its own first tile.

## The estimate's memory check of a tiled search reads the last tile's pixels

Found 2026-12-03 (the search limits task, by reading the code): `search._estimate_tiles` gives `_estimate_check` the
pixels of the last tile (`plan.tiles[-1]`), and the estimate's stop (`_stop_limit`) the same, so the lines that fit
into the memory are counted with the grids of that tile, not of the largest one. The tiles of an area may differ in size
at its edges (the last one may be smaller than the largest), so a tiled search without a line limit may be let through by the
estimate with more lines than fit beside its largest tile; the full search's checks (`_early_check`, `_check_lines`
with each tile's own pixels) still refuse it, later. Kept as it is by the user's choice of 2026-12-03 ("Not now, a
known bug"). A fix gives both the largest tile's pixels; a search the estimate let through might then be refused at
the estimate.

## The square rule: a tiled search's line limit counts a pair of squares twice

Seen 2026-11-14 (the line-volume task, confirmed by a run): with `--same-line-square`, a tiled search checks the
line limit against the lines each tile kept, before the tiles are joined; a pair of anchor squares with lines in two
tiles then counts once per tile until the join keeps one. R65 searched as an area in 400 m tiles counted 3 497
against 3 491 after the join (a limit of exactly 3 491 refused the tiled search and accepted the one-grid search);
the Gozo coast 503 718 against 503 651. So a search within about 0.2 % under the line limit can be refused when
tiled, and the refusal names the larger count. The memory check is right to count those lines (they are held until
the join). Kept as a known finding by the user's choice (2026-11-14). A fix counts distinct pairs of squares across
the tiles for the line limit (each tile's keys kept, also in the early check) and leaves the memory check as it is.

## The square rule: a tile's squares can differ from one grid's on grids not exact in binary (latent)

Found 2026-11-14 by computing, not by a search: the square of an anchor comes from `grid.pixel_to_xy` in a tile's
reducer and from `a1_xy` on the join. On grids of 1, 2, 2.5 and 3 m the two are bit-identical; on a 1.2 m grid with
origin 0.6, 12 804 pixel centres differ and 3 408 fall into another square, so a tiled search could keep other lines
than the same search on one grid. Not reachable today: such a tiled search crashes first (the entry above). A fix,
before that crash is fixed: the squares from coordinates rounded to the millimetre, or from whole-lattice pixel
indices.

## A line at the grid's edge gets another obstacle clearance when the prominence span and the drop radius are at most one pixel

Found 2026-12-16 by the code review's stage 1 (a rule compared with its second place), confirmed by a run on
made-up terrain. The obstacle surface of a pixel depends on the terrain within `obstacles.reach` pixels of it (2,
the envelope's radius), and `.claude/rules/line-test.md` holds that this reach stays within the grid's margin
around the lines. That margin is `search._margin`: `ceil(max(--prominence-span, --drop-radius) / resolution)`
pixels. With both options at most the resolution it is 1 pixel, and nothing ties it to the reach. For a line that
passes within 2 pixels of the grid's outer edge the terrain envelope is then cut at the edge (`obstacles.envelope`
takes -inf outside the grid), so the line's `clearance_nmpt`, and with `--nmpt reject` (by reading: that mode was
not run) whether it is kept, can differ from what a wider grid gives and from what the line's profile shows
(`search.profile_of_line` works on a grid of its own around the line). In the run (1 m; span and radius 1 m
against a span of 6 m, both with the same 45 780 lines): 9 lines with another `clearance_nmpt`, 3 of them over
trees in one of the two grids only; one of the nine saved -0.70 m where its profile and the wider grid gave -0.55
m. The defaults are not concerned (at 300 m and 50 m the margin is 300 m; with either option at its default it is
50 m or more); the two options only have to be above 0. Kept as a known bug by the user's choice of 2026-12-16
("Known bugs, fix later"). A fix gives the grid's margin a floor of the reach, or the two options a minimum; it
changes results at those settings; by the user's choice it waits for the next re-baseline of the regression set
made for another reason, together with the entry below and three above ("The end zone's 25 % cap is one step too
long on some diagonal lines", "A tiled area on a grid not exact in binary crashes", "The square rule: a tile's
squares can differ from one grid's on grids not exact in binary (latent)").

## A raster on the grid's rows but off its columns is copied up to half a pixel out of place

Found 2026-12-16 by the code review's stage 1 (two readers, each without the other's report), confirmed by a run
of the search's own steps (`search.plan_search`, `prepare_data`) with the command line's `--elevation-file` and
`--surface-file`. `sources.mosaic._place` copies a raster straight into the mosaic when it has the grid's CRS and
pixel size and lies on the grid, and it checks "lies on the grid" for the rows only (the row offset within a
hundredth of a pixel). The column offset is rounded and not checked. A raster whose top edge lies on the grid's
rows and whose left edge lies a fraction of a pixel off its columns is therefore copied with that fraction
dropped, up to half a pixel east or west of its place, without resampling and without a message; with the rows off
as well it goes to the warp. In the run (`--elevation-file` with pixel edges on whole metres, a `--surface-file`
of the same CRS at 1 m with its left edge at +0.3 m, heights rising 1 m a metre east): the surface heights on the
grid 0.30 m from the right ones along the row compared, the raster 0.3 pixel out of place; with the top edge at
+0.3 m too, by the verifier's report: 0.00 m. Anchors, clearances and obstacle marks are then computed on heights
that sit beside their place. No pair of a grid and a layer of the catalogue is known to meet it
(`tools/check_source.py` checks a source's own tiles against its grid origin, not one source's tiles on another's
grid); own files on the command line can. Kept as a known bug by the user's choice of 2026-12-16 ("Known bugs, fix
later"). A fix checks the column offset as the row offset is checked, and waits for the same re-baseline as the
entry above.

## Réunion's LiDAR HD holds wrong heights at the offshore edge of its data

Seen 2026-11-15 (batch 6): where IGN's LiDAR HD of La Réunion ends offshore, about 1 km out at Cap Méchant, its edge
holds heights of -40 to 975 m in the 0.5 m pixels (-235 to 644 m in the service's 1 m answers), 353 pixels above
100 m in tile 367_7635; a 1200 m search there finds 288 anchors on them, and no line used them. Left as they are by
the user's decision of 2026-11-15 (`france_reunion`'s note says so). A fix would mask the data's offshore edge.

## The sea floor rule: what it leaves behind

`Layer.nodata_below` (-1 m on IGN's overseas RGE ALTI 1 m layers, 2026-11-15; on Tokyo's island sheets through
`Layer.floor_of`, 2026-11-16) and `Layer.height_offset` (Hong Kong's -1.30 m, 2026-11-16) are applied where tiles are
read onto the grid, so:
- a run saved before a rule shows the terrain of after it in its 3D view and in a profile computed again: the
  heights there are no longer those its search used (Hong Kong's 1.30 m lower; no such run exists outside the
  batch's scratch folders);
- `tools/check_source.py`'s files, alignment and precision checks read the raw tiles, without the floor or the
  offset (its checks against Copernicus read the grid, with both);
- floored pixels outside the search's sea zone (OSM's sea plus 20 m) become gaps on land, filled from the fallback
  model, not 0 m: measured only at Fort-de-France (4 851 px, 1.8 % of the area, filled at about 1.5 m, steps of up to
  2.8 m);
- reef flats between -1 and -1.7 m off Mayotte are cut and filled at 0 m.

## Tokyo's island sheets hold seabed: floored at -1 m

Seen 2026-11-15 (batch 6): near the Izu islands' coasts the Tokyo Digital Twin's grids hold seabed heights below 0 m.
By the user's decision of 2026-11-16 heights below -1 m are no data on the island sheets only (those whose top edge
lies at or below y -90 000 in zone IX: 3 254 of the table's 18 891; the mainland's southernmost sheet ends at
-55 500, Oshima's northernmost starts at -132 900); the eastern wards' real land down to -4.42 m stays. At Mikurajima
(33.886, 139.585, radius 800 m, 2026-11-16) 47 of 310 lines had both anchors on the sea's 0 m fill across the seabed;
with the floor 263 lines in 20 spots are left, the same lines with the same clearances, none with an anchor on the
fill (R92). An earlier count there (341 lines, 49 false, 292 left; wave 1, its options not recorded) was not
reproduced. Left behind: seabed between -1 and 0 m stays in the data, and floored pixels outside the search's sea
zone are filled from the fallback model (the section above).

## Hong Kong's heights: HKPD lowered by 1.30 m

`hong_kong`'s data are heights above the Hong Kong Principal Datum; LandsD's explanatory notes (read 2026-11-16): "the
mean sea level is about 1.30m above HKPD". By the user's decision of 2026-11-16 every height of both models is lowered
by 1.30 m where the tiles are read onto the grid (`Layer.height_offset`; the cache keeps CEDD's values). R91's 8
lines are the same, each anchor 1.30 m lower. At Cape D'Aguilar (radius 400 m) the same 8 lines stay, with 1 988
anchors fewer (26 075 to 24 087). What changes at a shore: data in the search's sea zone at most 1.0 m high count as
water (`filling.SEA_LEVEL_TOLERANCE`), which is now 2.30 m above HKPD, the rule every source has at mean sea level:
in that circle the water with data went from 1 328 to 15 071 px (the data's own water fringe at +1.1 to +1.3 m above
HKPD is 877 of them), so low shore land within the 20 m shore buffer counts as water there, as it does elsewhere.
The 1.30 m is the Lands Department's round figure for 1997-2015, not a geoid. No floor: real land below -1 m exists in
Kowloon (down to about -6 m among heights of 5-6 m).

## Bremerhaven's surface model: shifted half a pixel, and constant planes

Read 2026-11-16 (batch 6): Bremerhaven's DOM1 lies on whole metres, half a pixel off its own terrain (x.5). By the
user's decision of 2026-11-16 it is shifted (+0.5, +0.5) m onto the terrain's grid and copied, not interpolated
(`TransformFix.shift`): heights stay as measured, objects lie up to 0.7 m off their place. The direction is a
convention, not a measurement: against the city's own DGM1 on seven tiles (four of them full) no shift led by more
than 1.7 % of the RMS on the full ones; the rows (y 0..999) settle +0.5 m north, the columns (x 0..1000) only by
reading a file's first point as its kilometre's south-west corner. Each tile keeps its own kilometre only (the files'
shared edge column differs between neighbours: a median of 0.29-1.81 m on three pairs), so a tile without an east
neighbour (18 of the 114, read from the directory) leaves the 1 m beyond its east edge without surface.
`tools/check_source.py`'s files check takes the shift from the layer's fix and names it in its line: a wrong shift
passes it. The 41 partial tiles hold 402 ha of exactly constant planes of 1 ha or more, 245 ha of them beyond the
Land; inside it 23.85 m over 13 ha (468_5937) and 88.14 m over 2.5 ha (469_5935) in the port and on the Weser: left as
they are, a known finding (the user's decision of 2026-11-16; the source's note says so).

## Regression entries not checked: R70 and R17 (2026-11-24)

On the real cache every other entry is `ok` (92 of 94 on 2026-11-24, R48 after its re-baseline that day). The entries that differed "on `main`" in
rounds 4 and 5 of the line-volume task differed on fresh caches only: R56 and R87 on the Copernicus coastline
fallback (now `unverified`, and `--update` refuses such a run: docs/regression-tests.md), R48 because its provider
had replaced the survey of 2022 (re-baselined on the survey of 2026).
- **R70 (Sint Eustatius) has not run since 2026-11-15, and never with a store.** basisdata.nl blocks a development
  network since then (after about 18 parallel window reads per island at 4 connections; confirmed a block, not an
  outage, on 2026-11-23), and the real cache holds none of its blocks (its one pass was on a scratch cache). It runs
  again when Het Waterschapshuis frees the address (a mail asks; the user's decision of 2026-11-23: wait for the
  answer) or its 12 blocks are fetched through another network. The islands' files are read through our own ranges
  since 2026-11-24 (one connection, 54 requests a minute): that path has not met the real host yet. Since
  2026-11-26 it runs by name only and is in no set (`"by_name": true`, `"sets": []` in `tests/regression.json`; its
  sets were `sources` and `nl`): "never ask that host from this network" was a rule for sessions only, and one
  `--all` run of that day asked it once (refused). When the block is lifted the flag goes and the sets come back.
- **R17 (the Malta extract against Overpass) has not completed since 2026-11-14.** Overpass answered 502 or 504 to
  nearly every try (55 skips of 68 runs seen in November). Its differences of 2026-10-27 and 2026-11-01 were OSM
  edits made after the extract; the three since the extract's update of 2026-11-07 were never traced to features.
  It now prints the ids that differ and writes `differences.json`. The extract was updated on 2026-11-24 (data of
  2026-11-23, 221 cliffs) and the run after it was skipped (502). It is out of `--all` since 2026-11-24
  (`"by_name": true`; the user's decision of that day, before the diagnosis: 12 Overpass queries and a standing skip
  in every full run), so it runs only by name or with `--set network`. Still owed: one run by name, at most once a
  day, until Overpass answers; then either its counts are stored again (OSM edits) or the two readers differ (a
  fault). Its stored counts (93 coastline features, 217 cliffs) are those of the extract before the update.

## Searches in Shizuoka and Hong Kong download a lot

Measured in batch 6 (2026-11-15/16): a 400 m search in Shizuoka's west reads 25 whole sheets, 453 MB, and an index
tile not cached yet lists for about 20 s; a 600 m search in Hong Kong reads 24 sheets, 137 MB, in over 6 minutes
(0.36 MB/s). The providers publish whole sheet ZIPs only; nothing is changed.

## A block's order can change while its name stays (two cases left open by the key rule)

A block's name holds what decides the order of its files only where a list file ties another on its year
(`versions.block_key`, wave A of the USA, part A-2, fix round 3). Two changes of order keep the name, so a cached
block stays composed in the order of before until its set of files or newest year changes:
- (1) A file of the list of unlisted files whose year changes, in any way that leaves it untied before and after:
  inside the list (a year taken from the project's listed siblings once they are listed), or when the index starts
  to list it with another year (a project whose folders name no year takes its publication year: 49 of the 1,410
  files of the shipped list of 2026-11-22 are of that kind, `counts.year_from_siblings`). The scene: files A of 2020,
  B of 2016 and U of 2018 from the list; the index lists U with 2015: the order changes (U after B) and the name
  does not (the third code review ran `block_key`: `d276e9a7` both ways; also when U's new year ties B, as no file
  is marked once U is listed). Two grids can see U from the list and from the index at the same time under one
  name; whichever composes first stays.
- (2) Older than wave A and on every layer: a listed file whose date the index changes while its name stays (a
  project published again): it can swap two files of one year, and where the year comes from the publication date
  (no year in the folders) it can move past files of other years.
Cost: the overlap pixels of the files in such blocks, until the block is read again. Not changed.

## Two views of one square name its block differently, and a reader can find its block pruned

Two processes whose views of one square differ (answers of different ages over a newly published file, or one
tile's answer lacking a file the other's holds while the list carries it, wave A part A-2) compose its block under
two names; each pass prunes the other's name. A reader between its download and its mosaic can then find its block
gone (`Layer.files` drops a path that no longer exists): the hole is filled from the fall-back for that run (the
third code review: a B-only reader's mosaic NaN in 1296 of 1296 pixels before the fall-back), and a country tile
counted then keeps it in the cube. It needs two processes in that window (two searches, or country workers whose
tiles share blocks). Without such a reader the two names only flip, one block read per flip. It ends once the
lacking tile is asked (a renewal over it, `cache update` after 28 days, or the settling of the carried files after
the next listing). Older than this branch in kind (answers of different ages); the carried files add a trigger.
Not changed (a possible remedy: `prune` sparing a block of another name younger than a few minutes).

## An IfSAR block's key can depend on the grid

`ComposedBlocks._blocks` clips each file to the grid's bounds before it finds the blocks a file covers, and Alaska's
IfSAR files are listed with the API's box projected (a little larger than the cell, not a whole number of blocks):
a narrow grid and a wide one can then give the same 1 km square different sets of files, so different keys (the
second code review of wave A part A-2, 2026-11-23, ran `_blocks` directly: narrow grid `6dcd4ce2 [A]`, wide grid
`02775184 [C, A]`). What it costs: the square's block cached twice under two names (one per grid width), each read
once. The 1 m DEM is not affected (its extents are the names' 10 km
squares, which the 1 km blocks divide). Older than wave A; not changed.

## Line volume, the store and the access mark: known and left (2026-11-16)

Found in the reviews of the line-volume task's round 3 (store waves 1-2 and the access mark), none fixed:
- **Compare says "· no lines" for a store it refuses or cannot read** (a store of a newer format, a body too large,
  a server error): the run has lines. The result page and `map.html` show the right text; Compare does not. Needs a
  store format that does not exist yet, or a server error. **Mended in line volume's round 7** (A7, 2026-11-24):
  Compare names the cause after the row's words ("too large for this browser", "made by a newer Find-a-Line",
  "could not be loaded": `RunActions.tsx` `CAUSE_TEXT`), its box off for the first two
  (`tests/test_compare_causes_page.py`).
- **Nothing cleans an orphan "running" tiled folder**: a tiled run interrupted and never resumed keeps its work
  folder, for example a run interrupted under one choice of the access mark (marked or left out) whose search then
  runs under the other. As for any interrupted tiled run whose hash never returns. Since 2026-12-17 (`main`
  7ddcd9bf) more runs end so, by the user's decisions: an unfinished run is taken up only when it was cut from what
  the search cuts today (docs/command-line.md, the `progress.json` row), so a run begun before that day, before an
  update with a new results version, or under an area whose outline changed since, stays as a folder.
  `runs remove-old` skips them (their state says "running"), and on the public site nothing counts their size but
  the free-disk safeguard.
- **Whether a wide search is marked depends on the memory free when it starts** (the command line and the local
  app): the same search may carry the access mark on one day and not on another. R83, the regression entry with
  `--access`, would fail its `access_ends` on a PC too short of memory for its grid (not seen).
- **Without a test:** the disk estimate of a search whose mark was left out; Compare of a run without the mark
  (left out) with a marked run (read as correct).

## Line volume, round 4: known and left (2026-11-17)

Found in the reviews and test runs of round 4 (the view's columns, the exports with the Download buttons, the store
read by share links, the result view then behind `?view=b`), none fixed:
- **A refused request counts against every rate of its list** (`web.within_rate`, every kind, older than round 4):
  the limiter takes a permit from each rate before it decides, so after many refusals inside one minute the hour's
  rate is used up too, while the refusal's text asks to wait a minute.
- **Three tests fail now and then under a loaded full pytest, each passing alone:**
  `tests/test_cdd_fetch.py::test_when_the_failing_step_comes_through_its_waits_restart` (waits [30, 60, 120, 240]
  instead of [30, 60, 30, 30]: the fake server's reset came as a ConnectionResetError before the headers) and
  `tests/test_cdd_fetch.py::test_a_login_page_broken_after_its_headers_is_a_failed_attempt` (the same fake server's
  reset racing under load); `tests/test_web.py::test_quick_lane` (found and mended on 2026-11-23: its entry above;
  `sqlite3.OperationalError: disk I/O error` at `PRAGMA journal_mode=WAL`, right after the quick lane's process
  was killed; also seen
  on `main` alone: "`test_quick_lane` fails at some times" above). Run them alone before calling a failure of one a
  regression. **The two cdd_fetch tests' cause was found on 2026-11-23** (Windows only): the fake reset the connection
  right after its headers and part of a body, and Windows drops what a socket received and nobody read yet when the
  reset arrives, so a client reading a moment late met the reset before the headers (on Linux the bytes are read
  first either way; shown with two sockets on both systems). The fake now waits 0.3 s before a reset (`Fake.reset`
  of `tests/test_cdd_fetch.py`): a pause, not a proof, so a much slower client can still lose. The action
  `slowreset` keeps its own reset without the pause: it sends its half body a piece every 10 ms, so the headers are
  long read.
- **Exports:** a real iPhone was not tried (only Playwright's WebKit profile); a worker that stops keeps a file made
  just before on disk until it starts again (the file is never sent after the hour); a failure that comes while
  another menu is open shows only at the menu's next opening; a signed-in user whose session ended while the page
  was open gets the general failure text on a press.
- **The store read by share links:** an old run without a store, opened by a share link or outside the page's list,
  makes two small 404 requests before `data.js` (in the logs' 4xx counts; until store wave 4 removes such runs). On
  a run's own `map.html` Compare's list of other runs stays as first loaded until a reload.
- **The result view** (then behind `?view=b`): its controls under 44 px on a phone and its text under 12 px against
  docs/DESIGN.md R1 and R2 (the level buttons 42 px high, Best's select 29, "Legend" 30, "Back to Auto" 18.8, the
  chips 36, the column heads' 10.5 px, the shapes' text 8.7 px), left to step 3c by the user ("2. a"); the design
  review's other findings are step 3c's list in docs/roadmap.md. Not run: a real phone, presses in WebKit or
  Firefox; the focus rules are tested in Chromium only. **Brought to R1 and R2 in round 6** (2026-11-22) in the
  states `tools/ui_shots.py` measures: no text under 12 px outside the credits, no control under the bound in the
  first view or with a line. The filter editor and More filters, which no state measures, are not; what is left is in
  "Line volume, round 6" below. **They have states since round 7** (`c-view-editor`, `c-view-more`,
  `c-view-more-end`, 2026-11-24): the first two measured on the clip's run in the light theme, on the phones no control under 44 px
  and no text under 12 px outside the map's credits, for the controls that run draws; the checkboxes, the water
  select, Rigging of richer runs and a set chip are not measured, and on a phone part of More filters' middle is in
  no picture (the iPhone's 20 of 33 controls, the Pixel's 12).

## Line volume, round 5 (store wave 4): known and left (2026-11-18)

Found in the reviews and checks of store wave 4's first deploy (`main` 1b1f2f15, a0c511ac, a86b86e8), none fixed:
- **Compare's list of other runs goes stale from Home on:** Home's mini maps load the list of runs (`runs.js`, once
  per page) for every run card, so a run finished in the same tab is not offered by Compare until a reload (it opens
  and draws through the store's probe); before, the same happened from the first opened result. **Mended in line
  volume's round 7** (A7, 2026-11-24): the app reads the list again when it knows the list changed (a search saved
  its run, a run renamed or deleted on the page: `result/load.ts` `forgetRunList`), and Compare makes its rows anew
  then (`tests/test_compare_causes_page.py`). On a run's own `map.html` the list still stays as first loaded (round
  4's entry above).
- **Two more cdd_fetch tests race on the CI's runners** (the same fake server as the two above):
  `test_fetch_resumes_and_records_every_file` on Linux in both runs since 74de19ae (CI 44170732371 and 44243858723:
  the fake's concurrent connections 2, not 1; read only: the fake counts a request as active until its handler
  returns, after the client may already have read the answer and sent the next) and, on 74de19ae,
  `test_a_file_whose_body_always_breaks_fails_and_the_rest_come` (waits [30, 30, 60, 60] on Windows). The Windows
  one is the reset race of round 4's entry above (the fake's pause, 2026-11-23). The Linux one failed in all four
  runs of `main` on 2026-11-17/18 and in none of the three jobs of 2026-11-23, with the test unchanged (another
  runner image, 20261116, and one more step in the job since). Since 2026-11-23 the fake counts a request out just
  before the bytes that complete its answer go out (`Fake.send`, `Fake.answered`), no longer when its handler
  returns: with a handler made 50 ms slow to return the test failed at `fake.most == 1` 3 times of 3 on the old
  count and passed 3 of 3 on the new one. What that costs: a second request is no longer counted when it arrives
  while those bytes are written (for a 200 its whole body), or after a 200's headers and before its body was read;
  two requests at once are seen only while the fake works on the first. And only the answers of `Fake.send` are
  counted out so: after a reset, a body sent in pieces or without its length, or a close without an answer, a
  request is counted out when its handler returns, as before, so a later test asserting `most` over such an answer
  would race as this one did.
- **The CI's view3d ring job timed out again** (`test_view3d_ring.py::test_ring_drawn_within_its_budget[full-None]`
  and `[full-edges]`, Edge stopped after 1 500 s, on 74de19ae and a86b86e8): the Windows 3D hang seen since
  CI 43618907225, nothing of store wave 4 in its path. Read on 2026-11-23 from the last 60 CI runs: the ring job
  was red in 7 of the 9 runs of `main` since 2026-11-14 (in 1 of 6 runs of `history/*` tags; no cause known for the
  difference). `main` b1434458 (57 min, red) and its tag's run (6.7 min, green) started two seconds apart on the
  same runner image (windows-2025-vs2026 20261116.315.1): the three Edge tests took 523, 1 355 and over 1 500 s
  against 75, 105 and 166 s, while the fixture's search (no browser) took 37 s in the red job and 49 s in the green
  one. So on some runners only Edge's WebGL in software is slow, not the machine as a whole (three jobs read; not
  even within a job: on 263b1268 `[full-edges]` took 327 s while `[full-None]` ran into 1 500 s). ci.yml's limits
  (1 500 s, 60 min) were set from the slow kind. Since 2026-11-23 the two 3D jobs print, before their tests, the
  runner's CPU and memory, Edge's version, and what Edge draws WebGL with and how fast (ci.yml's step "Runner and
  Edge", `.github/webgl-report.html`: on the dev PC the Microsoft Basic Render Driver through Direct3D 11, 10 frames
  in 130 ms): compare that line between a fast and a slow job before anything else. The step's failure does not
  fail the job, but its time counts against the job's limit: an Edge that has not ended after 15 s is stopped, so it
  costs a few seconds, about 40 s at most. **The lines of the first six jobs** (2026-11-23 and 24, CI runs
  45277159653, 45330246504, 45335814910; one runner image, the Microsoft Basic Render Driver, 2 cores, 4 threads and
  16 GB in all six): four jobs on AMD EPYC 7763 drew the 10 frames in 974 to 986 ms and passed (the ring in 18 and
  22 min, view3d in 10 and 16 min); one on AMD EPYC 9V45 in 664 and 666 ms (view3d in 7.5 min); and the one red job,
  the ring's of 45335814910 (`[phone-None]` 1 463 s, `[full-None]` over its 1 500 s, the job stopped at 60 min), on
  Intel Xeon Platinum 8573C in 1 076 and 1 122 ms. So the first slow job with the line ran on another CPU, where
  the ten frames were only a tenth slower while `[full-None]` ran over its 1 500 s against 114 and 187 s in the two
  green ring jobs, and `[phone-None]` 1 463 s against 220 and 904 s: the line's frame time does not show the
  slowness, the CPU's name may. But the two green ring jobs, both on the EPYC 7763, differ four times in a test
  themselves (`[phone-None]` 220 and 904 s, `[full-edges]` 702 and 186 s), so the CPU is a lead and no more. One
  red job: an observation, not a cause. The next red and green lines say whether every slow job is on that CPU
  (then: what the ring's page asks of Edge's software WebGL that the ten frames, a loop per pixel without a texture,
  do not). **The next four lines, of the same day** (CI 45352195288 on `main` 89c2f507, CI 45363081779): view3d
  passed on AMD EPYC 9V74 (834 and 837 ms, 8 min) and on the Xeon 8573C (1 136 and 1 199 ms, 13 min); the ring
  stalled on the AMD EPYC 7763 itself (977 and 980 ms; `[full-None]` over its 1 500 s, `[phone-None]` 530 s, stopped
  at 60 min) and once more on the Xeon 8573C (1 147 and 1 146 ms; `[full-None]` and `[full-edges]` over 1 500 s,
  `[phone-None]` 467 s). So of the five ring jobs with the line, both on the Xeon stalled and one of the three on
  the EPYC 7763 (with the ten-frame time of the two that passed): a stall comes on either CPU, so the name does not
  decide it, and five jobs are too few to say that it weighs. The frame time tells nothing. In all three slow jobs
  `[full-None]` ran into its 1 500 s.
  **Since 2026-12-02 the ring's job no longer decides the run's result** (until 2026-12-06, below; ci.yml:
  `continue-on-error` on that part, the user's choice, after the last three runs of `main` were stopped at its
  60 min: CI 46654237492, 46836416453, 46876560395; in the last one `[full-None]` and `[phone-None]` over their
  1 500 s). The job itself stays red in the run's list, so a red ring job is still to be read; the cause is as open
  as before. Its limit went from 60 to 85 min with it: three Edge runs at their 1 500 s and the steps before them,
  so a stalled job's pytest ends by itself and prints its failures and durations.
  **How it ended (task ring-stall, 2026-12-05 and 06).** A survey of all 89 ring jobs since 2026-11-14 (230 Edge
  launches with a duration) corrects the reading above: the stall is decided per Edge launch, not only per runner
  (one job held a launch of 69 s and one at the ceiling; the fixture's search and the ten-frame line were
  as fast in stalled jobs as in green ones). 41 % of the launches ran into the 1 500 s ceiling, 37 % ended under
  300 s; the CPU weighs and does not decide (at the ceiling: EPYC 9V45 17 %, EPYC 7763 51 %, EPYC 9V74 52 %), and
  `main` against the `history/*` tags was 45 % against 39 %, no real difference. Probe rounds on CI showed the ring
  loaded in seconds while the test's wait after it nearly stopped under the dump-dom harness; a smaller window, one
  held request for the fetch loop, one shared poll loop, Playwright's command-line switches, only its
  background-throttling switches and SwiftShader, each on the harness, did not hold. The fix goes around it: the
  ring's three launches open the page through Playwright in the installed Edge in real time (`tests/edge_real.py`,
  with a watchdog that ends only the launch's own processes): 48 of 48 launches on CI took 10 to 86 s (two probe
  rounds), while the unchanged test ended under 300 s in 28 of 66 launches of the four rounds' runs. The cause
  under the harness was not found. The `view3d` job showed the same stall (73 of 87 jobs green up to 2026-12-05).
  Two runs on CI measured the ring's cure for it. The first, CI 47838628342 (2026-12-07), held 16 jobs: in the 8
  with the seven files' launches through Playwright, 8 of 8 jobs were green, 240 of 240 launches passed, the
  slowest 50.5 s, none over 100 s, jobs 9.1 to 12.0 min; in the 8 with the unchanged tests under the harness, 6
  jobs were green, 1 failed and 1 was cancelled at its 45 min limit, 216 of the 222 launches that ran passed and 6
  were cut at the 300 s ceiling, 12 launches took over 100 s, in 4 of the 8 jobs, jobs 6.4 to 45.2 min. The
  second run, CI 48010347740 (2026-12-08), ran the `view3d` part as it is now in 8 copies: 8 of 8 jobs green, each
  `116 passed, 4 skipped`; the seven files' 240 of 240 launches passed, the slowest 52.5 s, none over 100 s; the
  Playwright tests of the part's other files (keyboard, layout, link, loading unit, press, profile sizes, touch: 32
  tests) ran on CI for the first time and passed in all 8 copies, their 4 WebKit cases skipped; jobs 12.6 to
  19.6 min. Both runs together: 480 of 480 launches passed, the slowest 52.5 s. The job's launches go through the
  ring's launch now (`test_view3d.real_dom`); the part installs the `ui` group and has a limit of 45 min. Two
  differences from the harness: a page is exactly the size asked; the launches that pass no motion preference run
  with "no preference" (under the harness they took the runner's "reduce"), and the narrow bar's fit under reduced
  motion is a test case of its own now. CI 48147573615 (2026-12-08) ran both 3D parts without the loop
  `test_view3d.UNTIL_JS` kept for the harness: 8 of 8 `view3d` jobs and 8 of 8 ring jobs green, 240 of 240 and 24 of
  24 launches passed, no difference in time measured against copies with it; the loop is removed (docs/roadmap.md).
  Since 2026-12-07 the ring's job decides the run again (and `vps.sh update` counts it), with a ceiling of 300 s per
  launch and a limit of 30 min, and runs `tests/test_edge_real.py` after it, in a step of its own.
- **Four tests failed once under round 5's loaded full runs on this PC and pass alone** (none in item 5's path; the
  first two passed 3 of 3 alone on the stack and on `main` a86b86e8): `test_web::test_basic_form_sea_cliffs_fills_the_limit`
  (twice; the limit's box and the map view's read before it differ by about 400 m north to south);
  `test_shell_c_download::test_ready_file_is_saved[iphone]` (the GeoJSON row's press waited 30 s for a stable button,
  WebKit); `test_tuscany::test_catalogue_source` (`src.SOURCES` with tuscany after tinitaly);
  `test_window_groups::test_a_layer_in_another_crs_fails[1000]` (it read a file in EPSG:32620, as
  `test_netherlands` serves at the same path `/files/other.tif`; read only: GDAL's `/vsicurl/` cache of a worker
  process keyed on the URL, when a later test's local server gets the same port). **The last two are found and
  mended (2026-11-23):** `test_tuscany`'s fails in every process that ran `tests/test_regions.py` before it: that
  file's fixture `without_regional` took the regional sources out with `monkeypatch.delitem`, whose undo puts each
  back at the end of the dict for the rest of the process; the fixture now puts the catalogue in its order again, and
  the file's last test checks it. `test_window_groups`'s was GDAL's cache as guessed: with every test server on one
  port, `tests/test_netherlands.py` and then the three `test_a_layer_in_another_crs_fails` in one process failed
  3 of 3 with "other is in EPSG:32620"; the test server now drops its files from GDAL's cache when it closes
  (`HttpServer.close` of tests/http_server.py, `rasterio.cache.invalidate`), the same run passes, and
  `test_a_later_server_on_the_same_port_serves_its_own_file` holds it.
- **`tools/perf_country.py` decodes all 29 columns of a store** (`linestore.read`) though it uses 10: about 350 B a
  line at its peak plus the Arrow table, so a machine smaller than the one that made a very large run may not read it
  back; a column selection in `linestore.read` would cut it. **Mended in line volume's round 7** (A4,
  `read(columns=)`): it decodes its `STORE_COLUMNS` alone; the file is still read whole (the Arrow table stays).
- **`runs remove-old`:** two removals finishing the same `runs/_removing-<id>` at once may report it "Left on disk"
  although it is gone (cosmetic); the first scan's folder sizes run under the runs lock; a search cancelled or killed
  while "saving results" leaves a folder without `run.json` that nothing removes (older than store wave 4), as does a
  tiled search stopped part-way (its `tiles/` and `progress.json` "running": the server kept 7 such folders, the
  user's "2. a").
- **A bundle that does not load at all over http** leaves the disk notice of a run's `map.html` shown, as the
  specification asks ("in the HTML, so it shows without the bundle"); a `map.html` written before store wave 4 has no
  notice of its own, so from disk without the bundle it stays blank.
- **Wave 4's second deploy:** a `runs/_viewer/index.css` installed before stays there (`install_viewer` adds files and
  never deletes; nothing loads it); a run's `map.html` whose store cannot be loaded shows one sentence and no way back
  to the app (as before wave 4). **Mended in line volume's round 7** (A6, 2026-11-24): a Back button
  ("Find-a-Line", to "/") while the run loads and when it failed, and "Try again" where a new try can help (not for a
  run too large or of a newer format; a share link's visitor gets "Try again" and a sentence, no Back:
  `tests/test_failed_result_page.py`).

## Line volume, round 6 (the result view as the default): known and left (2026-11-22)

Found in round 6's reviews, gates and the user's iPhone checks (the result view's step 3c, then step 3d and its flip
to the default); none fixed. The phone sheet's jerky move with a long list has its own entry at the top of this file.

**Safari and WebKit**
- **Safari's console shows one CSP line per dropdown**: "Refused to apply a stylesheet because its hash, its nonce,
  or 'unsafe-inline' does not appear in the style-src directive", once for every `<select>` a page makes (today's
  page one, the view two, Home too). It is WebKit's own bug 327212: an inline style on the button slot of the
  select's user-agent shadow tree, refused under `style-src 'self'` even on a bare page with one parsed `<select>`;
  the select is drawn the same, Edge reports nothing. No code of ours; the user, 2026-11-22: "Leave it, known bug".
  `tests/test_view_gate2.py::test_no_style_refused_in_webkit` allows exactly that message, one per `<select>`, while
  a bare `<select>` in the same WebKit is refused too, and nothing else.
- **WebKit reports "ResizeObserver loop completed with undelivered notifications."** as a page error at every change
  of the view's sheet stop (Playwright's iPhone 13; also without round 6's code, and on every run of the LAN test). A
  WebKit test of the view filters that one message.
- **WebKit lets a desktop list kept at 260 px overflow sideways by 2 px** (`scrollWidth` 261 against 259; Edge 259,
  and 372 px clean in both; C4's code review of gate 2's round: negligible).
- **`MediaQueryList.addEventListener` is missing in Safari before 14** and would throw in round 6's effect that uses
  it (read only, C4's code review); the other new rules of the round degrade gracefully in old browsers.
- **Safari on a Mac froze once while a run's line loaded** (the user, 2026-11-22; the Develop menu froze too). Not
  reproduced: on the Gozo run (717 044 lines) the view's main thread stalls about 0.8 s after the store arrives in
  desktop WebKit (about 80 ms of it redraws that could be saved) and about 0.2 s on the iPhone profile, against
  today's page's 1.6 s; the memory peak 1.07 GB against today's 1.50 GB. Look again if it recurs.

**What the design checks left** (the final design check and gate 2's, 2026-11-22; none breaks a user answer)
- **R2's leftovers**: a set filter chip's label button (19-20 px high) and its × (16 × 16 px) on every device: the kit's
  chip (the measured profile's number fields are 24 px high since step 3d G6).
- **The map's switch, Best and its "i" come after the nine credits links in the Tab order** (the switch stands at the
  map's top, the credits at its foot).
- **The sector's name scrolls away while its heads stick** (the design review's G2-F3): in a sector of 59 spots the
  rigger loses which sector the heads belong to.
- **Two word patterns and one icon for two steppers**: the spot's ‹ › in the head and the line's ‹ › share an icon
  (told apart by names and places); "Previous spot / Next spot" beside "The line before / The next line". With the
  tree smallest first, a sector's head still says "mean height up to …" while its first row is its smallest.
- **"Grouping the lines…"** shows while the view loads, whose model groups nothing (`model.ts buildModel`).
- **The screenshot gate's answers** (2026-11-21): (G-A a) on a 390 x 664 phone at half with a level held and both
  coast chips, the coarser chip wraps under the zoom row and hides the status line's count sentence and its "Back to
  Auto" (measured 2026-11-20: chip [8,172,219,216], status [8,200,281,248], "Back to Auto" from y 209; CSS px); Auto,
  the low stop, the Pixel's 412 x 839 and one chip alone are clear (`CHIPS_HALF_HELD` in `test_phone_chips` and
  `test_phone_controls_apart`). (G-D a) at 1024 x 768 with both coast boxes and a line selected the card opens (the
  map, 712 px, is above `LIMITS.low` as on today's page) and the shore box [328,187,617,303] covers the status line
  [328,221,529,249], the hint [328,257,627,289], "Legend" [328,297,419,329] and the "i" [427,297,459,329]; the
  coarser box [328,311,587,373] covers "Legend", the "i" and the scale [328,337,428,367]; folded by the person,
  nothing covers anything. Accepted, not a bug (G-C a): an opened coast box may cover the status line, "Legend", the
  "i" and "Back to Auto" until it is closed (on 390 x 664 at half the coarser box [8,172,248,252] and the shore box
  [8,172,248,259]). The phone held sideways (P c): the entry "A phone on its side at half" below.
- **A measured line on 390 x 664 at half**: never shorter than 120 px on the screen; a link's line at the run's centre
  is 126 px with its lower end under the "i"'s ring, 5 px right of the button (both chips shown), 124 px outside the
  run; on 412 x 839 both ends clear.

**The frame's moves** (the code reviews of B3 and C4; low risk, each read or probed)
- A selection the person did not press (a filter moving it to another line of the spot, the line stepper) can pull
  the map back over the person's pan; it ends with an end clear.
- A selected line given one end clear at the phone's low stop loses it when the person raises the sheet to half (the
  rest check acts only on a line with both anchors in sight); a press made in the same task as a sheet move gets no
  step; the measured line's next-frame step does not check again that the same line is still shown (read only, very
  unlikely); rare: the one-end step after the sheet's bring-back, or during a glide, can move the map in the middle
  of a gesture.
- An anchor's 18 px access icon can lie about half under a chip while its point, label and ring are clear (the rule
  counts the point; counting the icon would mean about 11 px more pan).
- A measured end lying wholly inside a number's box is not drawn (the numbers' clip); a first Measure point pressed on
  a number shows nothing until the second.
- A desktop list kept at 260 px on a touch screen cuts the Length values (280 px, or a mouse, are fine).
- P3's drop (a selection at full): a sheet held by its handle during the drop counts as resting; `footAbove` is stale
  after a rotation or a resize at full (only the drop's fit padding); a bring-back pan still animating when a drop
  starts counts as the person's move, so that drop's rest moves nothing; the first selection's "fit moved the map"
  flag carries to a later selection in the same drop (one extra end check).
- "Lines from A1" pressed with the phone's sheet at full zooms the hidden map out (16.75 to 15.5 on 390 px, 17.25 to
  15.5 on 412); the same before round 6's last fixes.
- At full the phone pill's own shadow is drawn faintly over the sheet's rounded top edge (cosmetic).
- **A selection's check can move an end off the map** (seen by step 3d G6, 2026-11-23; round 6's code, not G6's):
  `endsClear` (SpotColumns.tsx) counts an end that leaves the map as not under a control, and ranks "fewer under"
  before "fewer outside". At 1024 × 768 with the card open (the map 361 px wide, the coast boxes run), lines 5858 and
  6308 of `test_selection_check_moves_only_for_a_gain[1024-card]` start with both ends under the shore box and the
  hint. The check then pans so that one end is still under a control and the other lies off the map: x 441 on main
  (263b1268), x 409 on G6's tree. The test counts that as a gain (one end fewer under a control).
- The sideways notice's media query also matches a phone held upright whose page an on-screen keyboard shrinks in
  some Android browsers (not iOS Safari, not Chrome on Android).

**Loading a run** (gate 2's store retry, `result/load.ts`)
- Leaving a run right after the retry starts still downloads its whole store again.
- `navigator.onLine` can turn true before the phone's network link really carries traffic (a tunnel coming back), so
  the retry may still fail at once; then "Reload the page" as before.
- The 3D stage's `user-select: none` (the long press's fix) also makes the profile card's, the info box's and the
  credits' text unselectable on the desktop (one CSS line restores them if wanted).

**Tests and tools**
- **Flaky under a loaded parallel full run, each passing 3 of 3 alone:**
  `test_shell_c_view_map.py::test_landscape_phone_columns_fold_the_legend` (opening the page timed out once; another
  time the status against the zoom at 852 x 393), `test_view_link.py::test_sheet_moves` (the iPhone in WebKit),
  `test_lan_app.py::test_smoke_over_https` (also 1 failed of 20 runs of its file alone, serial, beside other
  sessions' lock jobs, 2026-12-06: one python.exe child ended just after its 30 s wait),
  `test_view_frame.py::test_measured_points_lie_under_the_numbers[412]`,
  `test_access_view.py::test_legend_lists_the_three_marks`, `test_shell_c_flows.py::test_shell_c_intros`,
  `test_keyboard_app.py::test_place_map_coverage_legend` (line volume's round 7: its 30 s wait for the search panel
  timed out once in a full run while another full run shared the PC, 2026-11-25; 3 of 3 alone on the branch and on
  its base), `test_view3d_touch.py::test_view3d_touch_targets` (line volume's round 7: its 120 s wait for the 3D
  page's first frame ran out once in a full run, 2026-11-25; 3 of 3 alone; the 3D page unchanged by the round),
  `test_keyboard_app.py::test_webkit_fields_whole_at_the_column_foot[more-1400]` (its page's load in WebKit ran into
  Playwright's 30 s once in a full run on 8 workers, 2026-12-06; 1 of 1 alone, not 3 of 3). Run them alone before
  calling a failure a regression. On 2026-12-05 (the flaky-tests task's item 6) each of them but that WebKit test, and
  `test_view3d.py::test_view3d_draws_the_line[phone]`, `test_view_parity.py::test_details_and_profile`, test_web.py's
  `test_search_panel_on_a_phone`, `test_search_panel_estimate_rate` (both mended 2026-12-08: the search panel's
  entry), `test_basic_form_sea_cliffs_fills_the_limit` and
  `test_basic_form_on_a_phone`, and `test_shell_c_download.py::test_ready_file_is_saved[iphone]`, passed 10 of 10 runs
  alone beside a CPU load of 8 (`tools/flaky_repeat.py --load 8`); their 12 files run together (`-n 6 --dist
  loadfile`, 10 runs, traced) failed none of them. Ten runs say little for a test seen failing about once in several
  full runs: the entries stay.
- **A line selected while the phone's sheet rose to full could rest at half with no end clear** (mended 2026-12-07,
  flaky-tests item 3; `test_view_gaps.py::test_press_during_the_rise_gets_its_check[390]` failed once in a full pytest
  on 2026-12-05). The sheet rises to full in 0.22 s. A row pressed in the rise makes P3's drop, and the press's fit
  (for half) ends while the sheet still stands where the press found it; `useSheetKeeps`' `note` measured the line
  against that sheet. On the 390 x 664 phone a press held at 427-429 px of 600 passed 2 of 2 and one at 471 px failed
  2 of 2 (the failed full run printed 471 px): there the room above the sheet had height and the line's lower end lay
  under the sheet, so the selection did not count as in sight and the rest at half brought no end clear; the 116 px
  line (under the 120 px floor) kept one end under the shore chip and the other outside the bar's room. Unloaded, the
  test pressed in the rise's first frame (348 px), so it failed only under load. `note` now measures nothing while the
  drop is pending except the end of a move of the person's (`drop.person`): a selection made in the rise counts as
  made at full. The test holds the rise's CSS transition at a fixed point for the press (`[390-early]` 348 px,
  `[390-late]` 471 px, `[412-early]`, `[412-late]`), checks that the late press lands where `useSheetKeeps` (a copy of
  its measure in the test) counts the line as out of sight above the rising sheet, that 390's late fit alone leaves no
  end clear at half (else the case would test nothing; that the drop's own check, `dropRests`' `endsClear`, leaves
  none either is not checked: it does nothing on 390 today), and the pressed line's rest (one end clear); it opens by
  its link a line other than the pressed one (its pick had found the pressed line, already selected, so the link step
  tested nothing). On 412 x 839 the press's fit already leaves one end clear at half, so 412 passes on any viewer: it
  is coverage. A first build of the change also left a person's pan during the drop unmeasured, so a drop sent to
  another stop before its rest panned one end of the line back into the room (the code review's F1);
  `test_line_panned_away_in_the_drop_stays_away` checks that a pan taking the line out of sight is kept at the drop's
  rest and at peek, full and half after it. The person's moves in the drop (that test's, `DROP_MOVES`' and
  `test_move_during_the_drop_is_kept`'s) come at a fixed point of the drop, 40 % of its own transition, so a stalled
  frame cannot move them past its rest. Before the change `[390-late]` failed 10 of 10 runs; on the final branch the
  file passed 10 of 10 runs alone and 1 of 1 beside a load of 6. Two narrow cases are left, as before the branch: a
  move that ends before the room above the sheet has height is not measured, and a drop that ends at another stop
  takes its count of the person's moves with it, so after a pan that kept the line in sight that stop may still bring
  the line back or pan one end clear.
- **A line selected while the phone's sheet rises from its low stop to half can rest partly under the sheet** (found
  2026-12-06 by the code review of flaky-tests item 3; recorded, not mended: the user's choice). With no drop (the
  sheet is not going to full), the selection's fit goes into the room above the sheet as drawn, which is still low.
  The check of the fit's ends (`selectedFit`) can then move the map once more after the half stop's check has
  started, and that check counts every move after its start that is not its own as the person's (`useSheetKeeps`'
  `moved`). So at the half rest neither the bring-back nor the one-end step runs. A scripted press on the first tree
  row, held at a fixed point of the rise, left an end under the half sheet 3 of 3 runs each at 144 px of 332 (390 x
  664) and at 150 and 282 px of 420 (412 x 839). At 236 px of 332 one end was clear and the other above the sheet in
  the foot's band, 3 of 3. No row of the sheet's lists is on the screen at these points or at 310 and 388 px, so a
  finger cannot press one there. A press on a line on the map in that rise was not run; by reading the code it is
  left too: it selects with no fit, the one-end step of a selection waits for a sheet at rest, and the half stop's
  check, begun before the press with no line selected, brings no end clear at the rest, so the line rests as pressed
  and may lie partly under the sheet. "Next spot", with a line selected before and in sight, is handled: the
  bring-back ran.
- **`test_shell_c_view_map.py::test_phone_controls_apart` read the opened layers list while the sheet dropped**
  (mended 2026-12-05, flaky-tests item 6). Since gate 2's answer 9 a (2026-11-23), a press that opens the layers menu
  at half drops the sheet to its low stop (`useLayersLowerTheSheet`), and the test, written before, read the list
  during that drop: before the drop is drawn the 190 px list crosses the status line, at rest at the low stop it ends
  14 px above it and reaches none of the foot's boxes. It failed 2 of 10 runs of its 12 browser files together (both
  while another full pytest shared the PC); a copy that waits for the drop to rest before the read failed 3 of 3. The
  test now waits for the drop, raises the sheet to half with the list open and reads it there, and each wait after a
  sheet move waits for the stop and its exact rest (the stops are whole pixels): 0 of 10 runs of the same 12 files
  after. Its one failure at the next step ("no square of the map is free for a tap", in a serial run of 16 tests)
  did not recur in 8 probes and its cause was not found; that step now runs at half at rest, where one square is free
  with 15 px to spare.
- **WSAENOBUFS (Windows' error 10055) on a loopback connection of a browser test**: 4 times in 40 runs of 12 or 13
  browser files together (`-n 6 --dist loadfile`, 2026-12-05 and 06), from two clients. In Edge it is
  `net::ERR_NO_BUFFER_SPACE` on one request to the test's own server while requests started in the same millisecond
  answer: test_view_parity.py `test_phone_frame` and test_view_frame.py
  `test_measure_at_the_room_edge_moves_nothing[phone]` (`app.js`: the view never drawn in 30 s), and
  `test_desktop_header_and_map` (`/api/schema`). In Python it comes at a test server's start (the `site` fixture: "the
  server on port N ended before it started: ... OSError(10055 ...)", in test_view_gaps.py
  `test_head_keeps_the_focus_when_it_reverses[desktop]`): asyncio's event loop makes its self-pipe with
  `socket.socketpair()`, which on Windows is a new loopback TCP connection, and that connect failed before uvicorn
  used the server's socket. At the two failures of 2026-12-06 about 900-950 sockets were in TIME_WAIT and about 1 000
  dynamic ports were in use, below peaks of the same runs that passed and far from the range's end. The non-paged pool
  was flat, no process held many TCP sockets, and the System log had no TCP/IP or AFD event. Cause not found; not our
  servers' code. Run them alone before calling a failure a regression. Since 2026-12-07 (the user's choice "Snapshot
  at next failure", no retry) such a failure carries a snapshot of the PC's sockets, in counts only
  (`tools/socket_snapshot.py`): a test server's start, its port's bind or a child server whose last lines name the
  error as a note under its error, taken at the failure (`tools/held_port.py`); a page's request as a "socket
  snapshot" section of the failed test's report, taken when Playwright hands the failure over (during the test's next
  Playwright call, at the latest just before the report: `tests/browser_hosts.py`). Read it before guessing at the
  cause. The first one came in the flaky-tests second merge's full pytest (2026-12-07,
  `test_name_pickers.py::test_waiting_move_dropped[refusal]`, a page's script): about 640 TCP sockets, about 300 of
  them in TIME_WAIT, about 540 dynamic ports in use (fewer than at the failures of 2026-12-06), the non-paged pool
  as at a quiet moment, no System log event.
- **`test_browser_hosts.py::test_the_guard_judges_a_real_page_by_when_it_asked[webkit]`** failed once (2026-12-06, a
  `CI=true` run of 150 tests on a busy PC, flaky-tests item 4's branch, which leaves the guard's path as it was): its
  nested `test_exit_without_close` got no error, so the guard had not received the page's request to the outside host
  when the `sync_playwright()` block ended. Alone, 0 of 80 runs on main and 0 of 80 on the branch (half of each beside
  a load of 16). A hypothesis, neither measured nor read in WebKit's code: `flush()` relies on `context.cookies()`'s
  answer coming after every event the page sent before it (40 of 40 in WebKit on a quiet PC), and in WebKit the page's
  events and that answer may come from different processes. If it recurs: measure a round trip through each open
  WebKit page after `cookies()` (`page.evaluate("0")` with a short timeout).
- **A child process's environment in the tests** (found 2026-12-07 by flaky-tests item 4's fourth review round; the
  nested pytest runs mended 2026-12-08 in wave 4): every nested pytest run of test_held_port.py,
  test_browser_hosts.py, test_browser_trace.py, test_test_lock_parallel.py and test_flaky_repeat.py gets its
  environment from test_held_port.py's `nested_env`, which leaves out every variable whose name holds KEY, TOKEN,
  SECRET or PASSW; a value a test plants on purpose (test_flaky_repeat's made-up ESRI_API_KEY, test_browser_trace's
  stand-in key) is added after it. Measured at `-l -vv` with a made-up value in a variable named like a key and each
  helper made to fail inside itself (a missing JUnit file, a timeout of 0.01 s, a failed assert in
  test_test_lock_parallel's wrapper test, whose environment is the test's own local): the value printed 1, 2, 2, 1
  and 1 times before, 0 after. Those failures still print the rest of the environment (paths that name the user, the
  PC's name). Left as they are (the user's choice, 2026-12-08): about 60 places in 37 files of tests/ start a child
  (findaline.py, a tool, a server) with the whole environment (`dict(os.environ, …)`, `os.environ.copy()`,
  `**os.environ`), so a failure raised in such a call, a timeout, prints it with `-l`;
  `test_test_lock_parallel.py::test_threads_of_the_workers` and test_test_lock.py (about :1074) hold
  `tools/test_lock.py`'s `_environment(...)`, the whole environment, as a local, so a failed assert prints it; and
  tools/flaky_repeat.py's `child_env` drops only its `DROPPED` names, so a failure inside `fr.main` in
  test_flaky_repeat.py's three tests that call it in the test's own process prints the rest at `-l`. Before any full
  pytest, and before any run at `-l` or `-vv`, remove every secret-named variable from the process (measured
  2026-12-10, below). The older tests of test_browser_hosts.py give a nested run's whole output as their assert
  message, so a failure prints its paths (the home folder among them).
  Measured 2026-12-10 on main ed2b8487: a full pytest with made-up values under `ESRI_API_KEY`,
  `DATAFORDELER_API_KEY`, `OPENTOPOGRAPHY_API_KEY`, `CDD_PASSWORD` and one token name failed 24 tests, all from
  `ESRI_API_KEY`. The failures show an `esri_key` in the app's settings, an extra "Satellite (Esri)" button or an
  extra "Esri World Imagery" layer row; they are in test_public, test_view_parity_pages, test_view_details,
  test_shell_c_search_page and four test_view3d files. Their assertion messages printed the made-up value 15 times,
  without `-l`, so a real key in the shell is written into the run's log. The other names changed nothing. A child
  call failing by its timeout prints its environment's first ~240 characters at `-l` and all of it at `-l -vv`
  (pytest 9.1.1). A removal for the whole session in tests/conftest.py was planned and left for later (the user's
  choice, 2026-12-10). It would keep `FINDALINE_GRAFANA_PASSWORD`, which CI's live monitoring step reads.
- `test_view3d.py::test_view3d_draws_the_line[phone]` failed once in a loaded full run (2026-11-27) and passed alone;
  `test_view3d_keyboard.py::test_view3d_slider_shows_the_focus[webkit]` waited out its 120 s for READY once beside a
  heavy full pytest (2026-12-06) and passed alone. Neither cause was looked for.
- **The ring test's "Edges" count** (`test_view3d_ring.py::test_ring_drawn_within_its_budget[full-edges]`, flaky-tests
  wave 3, 2026-12-07): once in a full pytest on 2026-12-06 (then on the dump-dom harness, heavy lane, 8 workers),
  before 31 and after 32; alone it passed. "after" then counted every imagery entry written after the click, and an
  entry is written when its answer has ended. Two forced cases gave the same symptom, neither of them that failure:
  on the dump-dom harness the code review's run-13 probe made a patch tile asked for in the click's virtual step come
  in after it (3666dd6b failed 6 of 10); on the real-time launch (`tests/edge_real.py`) a tile the test server held
  until the click failed the old count 5 of 5. The failure's own cause is not shown. The test now counts the page's
  asks of imagery in their order (`ASKS_STUB`, served with the page; the user's choice "Count by order of asks"):
  both forced cases pass it (30 of 30 with 4 such tiles on the harness, 5 of 5 in real time), an ask after the click
  fails it on both launches, a cache hit included, and a failure names the asks past the click (path, way). "an ask
  the stub did not see" means the page asked for imagery by a way the stub does not hook: add the way there
  (view3d.md). The check is blind to an unhooked ask that writes no entry (a cache hit, a worker) and to one of a
  file with spare asks (the Loader asks a patch tile 20 to 30 times for one entry): accepted as it is, the user's
  choice.
- **`test_view_frame.py::test_closing_a_measured_profile_clears_it[phone]`** read `window.FINDALINE_VIEW.measured`
  empty while the page had the link's measured line (`link` set, 2 points on the canvas): once in the flaky-tests
  second merge's full pytest, then 1 failed of 10 runs alone on that stack and 1 of 20 on `main` 33b98540
  (2026-12-07). Read in the code, not forced: `SpotColumns.tsx` writes `measured` onto `FINDALINE_VIEW` in a passive
  effect after each render, while `FINDALINE_VIEW` itself is made in the canvas's `onDrawn`; when that first draw
  comes after the last render's effect, the field stays unset until the next render, and the test reads it as soon
  as the profile's chart shows.
- **`test_view_gaps.py::test_no_page_zoom_outside_the_map`'s double-tap step makes a real double tap** (mended
  2026-12-07, flaky-tests N5a): Playwright's two taps reached the page as two taps (two clicks and a dblclick), so not
  even a page that allows the zoom zoomed. The step now sends DevTools' tap gesture of two taps with its touch
  emulation on (two experimental commands), and a control sends the same gesture to the same page with the frame's
  touch-action auto, which must zoom. Left: the taps come 65 to 84 ms apart, and a stall of about 170 ms or more
  between them gives two clicks and no dblclick, so the step's wait runs out after 30 s (a failure, never a pass). Its
  pinch step zooms no page in headless Edge, not even one that allows the zoom (10 of 10 tries, 2026-12-06): what
  guards the frame there is the last assertion, which reads its `touch-action`.
- **`test_store_share.py` and `test_thumb_store.py` count every load of `runs.js` a page starts** (2026-12-06): before,
  they read resource timing, which misses a second load of the same address in one page, and so does the test
  server (memory cache), while their `--dump-dom` pages give no request events. With a stub loading runs.js a second
  time, the share page's old check passed and the new one fails. How the count works: `.claude/rules/browser-tests.md`.
- **The test lock's 60-minute limit does not stop a Docker container**: it kills the process tree of the command
  (`docker run` among it), and the container runs on, unseen by the lock (2026-12-06: about 25 min on most of the
  PC's cores until stopped by hand). Stop it with `docker stop` after such a kill.
- **`tools/lan_app.py`** (the LAN test of gate 2): `make_clip` is tested by `test_lan_app.py::test_the_clips_run`
  since 2026-12-06 (offline, the clip fixture in place of its search). While it serves, the local app's other routes stay open on the network (an estimate, a place's lookup,
  deleting a search or a run of the scratch folder, the rigs and the admin routes).

## Line volume, round 7: known and left (2026-11-25)

Found in round 7's reviews and checks (renaming a run, the size on Home, the screenshot states of the filters,
`linestore.read` of chosen columns, the home-screen app); none fixed. The user's answers of 2026-11-25 are quoted.

**Renaming a run** (the public site only)
- **The result view's header at tablet widths** (the user's answer 6: "Known bug, design later"; a header layout for
  those widths is on the roadmap, a mock-up first). An owner's header measured on the development PC (2026-11-25, the
  clip's run and an owner's search, a window 800 px high; before = the stack without the rename's page half): the
  name was cut from 768 to 880 px before this round (0 px wide at 768, 31 at 800, 51 at 820, 111 at 880; whole from
  930), and with the Rename button it is cut up to 930 px (0, 0, 15 and 75 px; 125 at 930, whole from 1024). With a
  coarse pointer (a touch screen at a desktop's width) the header grows once the button comes: 10 px from 880 px up
  (61 to 71 px), 12 px below (113 to 125 px at 768 and 800, 95 to 107 at 820), and at 768 px the button lies over
  "Edit & run again" by 24 by 8 px. With a mouse the header keeps its height (`margin-block: -4px`, DESIGN.md row
  81).
- **Today's result page has no Rename button**: the page a run opens with `?view=today`, or when the view cannot show
  it (a store saved before the view's columns). It shows the new name; Home's menu renames (the planner's decision of
  2026-11-24).
- **Home's "Favourite lines" keeps a renamed run's old name** until Home is shown again (the user's answer 7: "Known
  bug"; `Trip.tsx` keeps the names it was drawn with; remounting it after a rename would also reset its sort).
- **An administrator who opens another user's renamed run** in the app sees the name it was saved under (the store's
  head): the administrator's list of runs does not name that run, and `load.ts` puts the listed name over the head's
  only for a run the list names. A share link and the run's `map.html` take the name from the page's title, which a
  rename rewrites. Older and close by: an administrator's result view of another user's run shows "Edit & run again"
  (`AppC.tsx` finds the search in the administrator's list of every job), which the server refuses (`own_job`: 404).
- **A rename left half done**: the three files are replaced one by one (ATTRIBUTION.txt, map.html, run.json last), so
  a failure (409 on Windows, a file held open) leaves every list with the old name while ATTRIBUTION.txt and map.html
  may hold the new one; a second rename to the same name repairs it, one to yet another name leaves ATTRIBUTION.txt's
  first line naming the first try (a rename rewrites that line only when it names run.json's name; the planner's
  decision of 2026-11-23).
- **Names that display as blank pass**: a name needs one character that is not a space, a mark or a format character,
  but a letter or symbol that draws nothing (U+3164, U+2800) is one, so a card can show an empty name (only the
  owner's own run); a name may also start or end with a joiner (U+200C, U+200D).
- **Home's Share and Delete panels show an empty line** for a failure without words (a gateway's error with no text);
  the rename's form shows "The run was not renamed. Try again in a moment." there (the user's answer 1).
- **A card's menu low on a phone** (the mock-up's point 25 a): the page scrolls so that the whole menu stands above the
  bottom bar, and the point the menu's button was pressed at then lies on a menu item: a second press there (a double
  tap, or a press meant to close the menu) presses that item ("Delete…" only opens its question; "Open the result"
  opens the run).
- **Compare's rows write the day as "2026-11-24"**, the view's head "24 Nov 2026" (`day()`, older than the round).
- **`tools/ui_metrics.py` skips every control with `aria-disabled`**: Compare's box kept off under the focus is counted
  by neither R2's count nor axe (its 20 by 20 px is asserted in `tests/test_compare_causes_page.py`).
- **`runs.list_runs` sorts runs of the same saving time** in the folder's order, which can differ from one process
  to another.

**The size on Home and the loading line** (`viewer/src/size.ts`)
- **A total under 5 000 bytes reads "0.00 of 0.00 MB"** while it loads (two decimals below 50 000 bytes: the user's
  answer 3, "Two decimals"). Left as built (the planner's decision of 2026-11-25): no run's store is that small (the
  smallest `linestore.write` makes, no lines and an empty head, is 9 092 bytes, measured again on 2026-11-25:
  lines.arrow 5 922, profiles.arrow 3 170; and a search without lines saves no run); only an answer that is no store could be (a portal's or a proxy's page of 200 under 5 000 bytes), until its
  read fails as "could not be loaded" (read from the code, not tried).
- **Home's card rounds exact halves both ways** (`toFixed` of a double, older than the round's two-decimal line):
  150 000 bytes read "0.1 MB", 250 000 "0.3 MB", 350 000 "0.3 MB", 850 000 "0.8 MB". From 999.95 GB a size reads
  "1000.0 GB" (no run is that large).
- **A `store.bytes` edited by hand** is passed on by `/api/runs` as it is: a negative one shows no size on the card
  (`sizeText` gives none), a huge one a huge size.
- **The 3D view's terrain line** counts in 10^6 bytes now, but with one decimal at every size and never in GB
  ("Downloading the terrain… 12.3 of 45.6 MB"), while the run's line takes the card's cut.
- **The loading bar has no accessible name** (axe's `aria-progressbar-name` on the loading page): the kit's
  `Progress`, older than the round.

**`linestore.read` of chosen columns** (A4; no caller meets either, the code review's two findings, confirmed by a
run)
- A selection that matches nothing (`columns=[]`, or only optional columns the store lacks) returns a table without
  columns, whose `len()` raises `StopIteration`.
- `columns="length"` (a string, not a list) raises a ValueError that names its letters as unknown columns.

**The result view's filters** (seen while A3 took its screenshot states; the user's answer 8: "Known bugs + roadmap",
each a roadmap line in docs/roadmap.md, "Line volume round 7: open")
- **The pressed main chip is not marked while its editor is open** (only `aria-expanded=true`), whereas More filters'
  chip turns `u-on`.
- **A range's empty track is invisible in the editor's grey box**: it has the box's own colour, so "Length from" at its
  low end shows a lone thumb with no track (light and dark).
- **At half height a phone's sheet opens the editor under the screen's edge**: the states raise the sheet to full
  first for that reason.
- `tools/ui_shots.py`: with all three main filters set, `c-view-editor`'s chip selector matches nothing and the state
  ends at its wait's 10 s deadline, a picture without the editor (the comment at `VIEW_EDIT_CHIP`; no pass reaches
  it: the storage starts empty and no page before the state sets a filter). `c-view-report` once showed a "Failed to
  fetch" banner over its picture in a whole pass and none when shot alone (2026-11-24; it runs before the new states).

**The home-screen app and the bars** (B8; the installed app on a real iPhone is the user's check: on the LAN on
2026-11-26, signing in and Rename after a deploy)
- **CI has no Playwright**: the browser tests of the home-screen app (`tests/test_home_screen.py`: the fresh drawing
  of the icons, the installability in Chromium, a `map.html` from disk) and of the bars (`tests/test_theme_bars.py`
  but its Node unit) skip there and run on a developer's PC only.
- **On an iPhone the installed app's status bar takes the chosen theme only at the app's start** (iOS 18, the user's
  check of 2026-11-26): it shows the ground of the theme chosen in the app when the app starts; a change in Account
  shows after the app is closed and opened again. Three other ways of colouring it were tried (a fresh theme-color
  line, the page's own background, both: tag `history/bars-variants`), all alike. Safari's tab and Android not tried.
  DESIGN.md row 137.
- **The coverage page differs by one pixel column** at the right edge when the system's theme is crossed with the
  chosen one (its `body`'s background follows the system, `coverage/page/page.css`, while `.ui.cov` follows the
  chosen theme). Older than the round.
- **Until the bundle runs, the bars show the system's ground**: on the coverage page one paint came before its script
  in 3 of 7 tries (only the body, in the system's colours; the worker's count, not re-run,
  `local/line-volume-7-2026-11-23/TH/report.md`); nothing can set the lines earlier without an inline script or a
  server change.

## The UI measuring tools: known and left (2026-11-17)

Found in the reviews of `tools/ui_metrics.py` and `tools/ui_walks.py`, none fixed; none changes a count on today's
pages (checked by the last reviewer against the baseline pass):
- **`--summarise` after a hard kill**: a run killed without a chance to finish leaves a cut last line and no
  `pages-run.json`; the summary then carries no mark of the unfinished pass and exits 0, and in an `--out` folder used
  before it reads the earlier run's `pages-run.json`. A run stopped by an exception or Ctrl+C is marked.
- **A cover is named by the element hit**, so one cover appears under several names in the "covers" list (the open
  coverage card under nine); a cover drawn by one of the control's own ancestors reads "not covered". The counts of
  controls are not affected (covered controls are counted).
- **"In a sentence" is wide for buttons**: a default (inline-block) button in a block beside any letter or digit
  counts as in a sentence (a stepper beside "12" or "m"). No such control exists in the viewer today.
- **`strip_comments` drops characters after a closing tag whose name uses only regular-expression flag letters**
  (`</div>`, `</i>`, `</s>`, `</g>`, `</svg>`, `</dd>` followed by a "/" on the line). No line of the tree is hit.
- **Dense strings per literal** miss JSX text with an apostrophe, the middle lines of a template that spans lines and
  strings with an escaped quote; a line with two literals is listed twice.
- **The walks' guard reads only the favourites**: a run stopped after R4 began but before it saved its favourite
  leaves a folder that passes.
- **One browser per device and theme**; a `browser.close` that raises after a complete pass marks that pass
  unfinished (exit 1).
- **`BASE_CLASSES` is a hand list**: a new base class that ends in a state word is merged into its tag until it is
  added. The containing-block rule does not look at `will-change`, `perspective`, `backdrop-filter`, `container-type`.
- **`c-basic-sea`** can end without its estimate: on the desktop it timed out once in the baseline pass of 2026-11-17
  (the state is then "not measured" and the pass exits 1), and `ui_shots.py` met it on 2026-12-08 in 10 of 18 passes
  and again in a later run, on the desktop and both phones, on the old bundle and the search panel's mend alike ("the estimate failed
  (unavailable or refused)", exit 1). Not looked at; its first "Sea cliffs" estimate fetches the coastline from
  Overpass (`SLOW_MARKS`' note).
- **`ui_metrics.py` has no `--run`** (`ui_shots.py` has): the result view's five coast states, which need a coastal
  run, are not measured (line volume's round 6).

## The Cancelled state on Home: known and left (2026-11-17)

Found in the reviews of the Cancelled state (migration 19, `jobs.removed_at`); none fixed:
- **An administrator's Home shows other users' searches without their mini maps** (a clock instead): a card's mini
  map reads `GET /api/jobs/<id>`, which is `own_job` (the owner only), so another user's job answers 404. Older than
  this change; only administrators see it.
- **A run gone by hand** (deleted on the server, moved away) takes its search off its owner's list with no "removed"
  mark and no time (`Jobs.all` tells it at listing: `run_gone`; the admin page says "run deleted"). The privacy page
  names Remove and Delete…, which mark it; the app removes runs no other way (no retention).
- **Delete… that fails part way** after `run.json` is gone leaves the job unmarked and the run's row, but no card to
  try again from (neither `/api/jobs` nor `/api/runs` lists it). Rare (a file held open, on Windows); older.
- **The Playwright tests of Home** (`test_shell_c_public_remove_and_delete`, `test_shell_c_remove_question_on_phones`)
  skip in CI: the parts that collect them install only `--group tui` (the ring's part alone has `ui`, for its own
  two files).
- `tests/test_web.py::test_basic_form_on_a_phone` failed once in a parallel run of the affected files and passed
  alone on the same tree; run it alone before calling a failure of it a regression.

## Step 3c, group A (the first-timer's screens): controls left under R2, and what the probes found (2026-11-19)

Group A brought the sign-in page, Home, the search forms, the account, Favourites and the OSM page to DESIGN.md's
rules. On a phone one control stays under R2's 44 px (the place map's zoom and "Data coverage", the receipt's
parts in the phone's unfolded bar and the drawing tools were more until the user's picks of 2026-11-19: DESIGN.md
"The pilot's look", choices 34 to 36); on a touch tablet, which keeps the desktop's arrangement, also the drawing
tools (30 px; the coverage's own button, 32 px as drawn, has an invisible 44 px target since step 3d: DESIGN.md
row 83):

- **The place's pin** (Leaflet's marker, 25 x 41 px): a mark of the map; it is moved by a tap on the map, the pin
  itself needs no press.

Outside group A, by the kit's sizes and accepted (that page is being replaced by the new result view): on today's
result page on a phone the filter chips are 44 px high and "More filters" stands on a row of its own, so the list
starts about 40 px lower.

With the place map's phone arrangement (choice 34): on a phone held sideways in the narrow frame (667 x 375, a
128 px map) the opened layers' box ends 4 px above the credits and shows 90 px of its 143 px of rows (two rows;
measured): it scrolls inside, and "Data coverage", its last row, is reached by that scroll; the list ends in the
middle of a row (66 px), so that more is seen to be there. The drawing tools (Advanced, "Area") stand in one row
beside the zoom on a phone, 44 px each (as Geoman's column under the zoom two lay over the scale and the credits
at 390 x 664 and three under the map held sideways; on main all five were above the map's top); at 844 x 390 the
row's last tool ends where the layers' button begins (0 px between them, no overlap), and on a map narrower than
338 px the row wraps under the zoom (measured at 360 x 640: the last three tools on a second row; there a drawing
tool's actions, which open under the first row, lie over the last of them by 36 x 40 px, and the polygon's three
actions reach 10 px past the map's right edge). The tools are links without a name for a screen reader
(Leaflet-Geoman's own markup: axe `link-name`, 5 nodes, in the new `ui_shots` state `c-new-area`; the same
markup on main). On a tablet in the columns with a finger the coverage's own box keeps its
32 px button (with a 44 px target since step 3d) and the tools Geoman's 30 px column (the desktop's arrangement: the
user picked on phone frames; the tools wait for line volume's round 6); a tap
on the coverage button while the layers' box is open closes the box and misses the button, which moves 56 px down
as the box (rows of 44 px now) closes: the second tap takes. An earlier note here, that the layers' box does not
open while the tools are shown, was the test harness's doing (the emulated mouse left over the Advanced tab makes
Leaflet close the box on a late mouseout; with taps only it opens, on main too: `3c-a/probes-r5`).

The layers' box and the keyboard (measured 2026-11-19): mended in step 3d G6 (DESIGN.md row 132): Escape closes the
box, Enter or Space opens it with the focus on its chosen row, a second tap where the button stood no longer switches
the base map. Kept by the user's decisions of 2026-11-23: on a desktop the Tab order in the map's corner is coverage,
layers, zoom, their order on the screen from the top ("a: screen order"; WCAG 2.4.3 asks for that order); the
tools' 30 px column on a touch tablet ("a: leave, in known-bugs": five buttons one under another leave no room for
invisible 44 px targets that do not overlap, so 44 px would be visible). The tools have names since G6 (axe
`link-name`: 0).
The coverage's 83 outlines are out of the Tab order since DESIGN.md row 81.

The about page's long address ("ARSO's terms of use of its lidar data: http://...", plain text in a credit's notice)
ran wider than its box on a phone: fixed by group D (DESIGN.md choice 53).

Found by the probes on short screens and left, as on main (not made by the branch; measured on both codes,
`local/ux-design-2026-11-16/3c-a/probes2/tables-compare.md`): on a phone the last rows of a page scroll under the
bottom bar before the page is scrolled (the account's "Sign out", Home's cards). Step 3d measured it again: at the
end of the page's scroll no row rests under the bar (the iPhone, the Pixel and 360 px; the page's bottom padding is
the bar's height), before it a row lies there as on any page longer than the screen, which padding cannot change;
a focused control or a card's panel scrolled into view stops above the bar (DESIGN.md row 81). "Stay in Advanced"
(cut at 390 px) and the rings cut at a scrolling column's edge or the map's credits were mended by step 3d
(DESIGN.md rows 81 and 83); the map's own ring, on its right edge, waits for line volume's round 6 (`PlaceMap.ts`).
In Playwright's WebKit (Safari's engine) a text or number field that Tab focuses at a scroll box's foot is scrolled in
only to about 12 px above its own foot (the kit's scroll-margin aside; why is not traced: perhaps the caret's line),
so the search form's fields at the column's foot kept 11.8 to 15.7 px and their ring below it, at every size (the
iPhone, an iPad's 1024 px, the desktop's 1400 px); 24 px of `scroll-padding-bottom` on the column while a field that
takes text has the focus mends it, and no other scroll there moves (step 3d's fix round, DESIGN.md row 81: `test_webkit_fields_whole_at_the_column_foot`). Another scroll box with fields at its foot
would need the same. In Advanced the goal cards' arrows move the focus only and Space or Enter chooses (the planner,
2026-11-21, DESIGN.md row 82): before, an arrow from "Custom" applied a goal's values over the user's own; a click on a
card still does, with no way back to the own values but to type them again (`useSearch.ts` `applyPreset`).
The search page's bottom bar is higher in a short mouse window, so the map is that much lower: its receipt's lines
are 24 px there (R2 on a desktop). Measured at 1024 x 480 with the longest receipt: 137 px where main has 115 (89
and 77.5 px with the usual one); on touch screens the bar is within 2 px of main's.

Characters that the rules count and that stay (R9): the browser's own triangle of the rig window's "More", the
stroke between a path's folders in Favourites ("Open map ›" on the sign-in page's example cards was one until group
D: DESIGN.md choice 55). "+ Add a rig", "+ 2 more settings" and the multipliers of the rig's window and the size
word's help are written out since step 3d G5 (DESIGN.md choice 92).

## Step 3c, group D (admin, privacy, about): known and left (2026-11-19)

- **axe's `skip-link` on the admin page** (3 nodes on `c-admin` in every device and theme, axe's example
  `.c-report-context > a`; measured 0 on `c-admin-end`, the same page scrolled to its end): a false
  finding. With the `ui_shots` data the page has three hash links, all routes of the app, not anchors: a run's
  "Open" and a problem report's run link (`#run=<id>`, `AdminC.tsx` `runHash`) and "OpenStreetMap extracts"
  (`#osm`); axe's best-practice rule reads such a link as a same-page link to an element that does not exist. The
  same on the base before group D.
- **"All searches" with content is not in `tools/ui_shots.py`**: the tool's site has no job (a job would show on
  the administrator's Home too and change that page's pictures). Group D pictured it with a probe in a folder of its
  own (`local/ux-design-2026-11-16/3c-d/probes/`, three finished searches; its rows hold only a status chip and
  kit buttons). The probe also gave the pending user a session: three buttons in one row on a phone, the checkbox on
  its own line under them (DESIGN.md choice 50).
- **The admin page's texts** moved into `locales/en.json` in step 3d (group G4, `ui.admin.*`; its plurals by the
  catalogue's forms). A problem report's context line reads "page: …; interface: …; window: …" since step 3d G5
  (labelled values, parts joined by "; " as the run's link holds a comma); it still wraps to 2 lines on a 390 px phone
  and 3 at 360 px.
- **Left on the admin page, inherited** (the design review's F6): a wrapped ghost "End sessions" set in by its
  padding. The solid-accent badges, "Open" with its arrow before the word and the page's title the size of its
  section titles were mended in step 3d G3 (DESIGN.md rows 98, 99).
- **The about page shows "<year of the run>" literally**: not a credit's own text. A credit names the year of the run
  as `sources.YEAR` ("{year}"); where no run exists, the about page fills it with `sources.credit.YEAR_TEXT` (web.py
  `about_page`, `src.dated(..., src.YEAR_TEXT)`): deliberate, left.

## Step 3c, group B (the 3D view): left, inherited, and what the probes found (2026-11-19)

Group B brought the 3D view of a line to DESIGN.md's rules with its layout kept (rows 40 to 49). Left as it is:

- **Inherited from the profile chart** (`Profile.tsx`, `profile.css`: shared with today's result page and line
  volume's round 6, not changed here): the card's facts joined by " · ", "→" and "Δh" (R9) were put in words by step 3d
  G6 (DESIGN.md row 136). Its text at 11 px and
  the controls of "Rigging and layers" under 44 px on a touch screen were mended by line volume's round 6 (the user's
  12 a: the chart's text 12 px, every control of the profile 44 px on touch, on both pages and the 3D card;
  DESIGN.md row 104).
- **The phone's three layout questions** were answered on a mock-up and built (DESIGN.md rows 37 to 39: the bar in
  one row held sideways, the card stepping aside, the notes behind "About this view" with the safety sentence kept
  in the bar). What they leave, measured after the fix round of 2026-11-20 (`local/ux-design-2026-11-16/3c-b/fixes/`: `tip/`,
  `probe-misc/`, `probe-pointcard/`):
  - Held sideways the open card covers most of the stage and scrolls inside (165 of 244 px shown at 844 x 390, 150
    of 244 px at 667 x 375; the mock-up's extra option A2 was not picked).
  - Held sideways at 844 x 390 the data credits start open, as everywhere from 768 px (the user, 2026-11-20: "Open
    as before", and after the design review's second look "Keep open, as you chose"): 560 x 139 px of the stage's
    844 x 233 px (60 % of its height) until they are folded, over the found line and its pin
    (`local/ux-design-2026-11-16/3c-b/fixes2/corner-1/S844-loaded.png`).
  - The list of "Lines from a point" (the full level on a phone: by its address only) keeps its least height of
    80 px. With the card open it lies over the credits' box by 34 px at 390 x 664 and is left with its head and
    21 px of its first row (`probe-pointcard/point-upright-list-card.png`); held sideways it lies over the card by
    72 px (`point-sideways-list-card.png`), where it lay before too.
  - On a touch screen 601 to under 620 px wide with the one row (held sideways, or a tablet's window at the phone
    level) the row wraps in the athlete's views (measured at 610 x 360: the bar 159.6 px there, 115.6 px in the
    orbit; at 601 and 610 x 900: 140.1 and 96.1 px; one row, 96.1 px, at 620 and 640 px).
  - A strip with its labels still lies over a card that reaches it (the card steps aside of a strip of icons only,
    row 38): a touch tablet at `?level=full` (1024 x 600: four tools over the card,
    `probe-misc/T1024full-card.png`) and a short desktop window (1280 x 500: four tools,
    `probe-misc/D1280short-card.png`; 844 x 390: the strip in two columns, three tools over the card,
    `probe-misc/D844short-card.png`).
  - The phone level's bar with words, since 2026-11-20 only the desktop's `?level=phone` (a mouse: a touch tablet
    has the one row of row 37, the user's "C: the one-row bar of a phone held sideways"), is longer than the window
    in the athlete's views in a narrower window, as on main. Measured 2026-11-20 (the tests' clip,
    `local/ux-design-2026-11-16/3c-b/fixes2/row-1/`): at 844 x 390 "Edges" stands outside with two kinds of
    imagery, three kinds with four and the speed under "Satellite (Esri)"; at 1024 x 600 "Edges" outside with four
    kinds.
  - At 360 px of width the title is cut to 97 of its 115 px ("3D view of a…") between the two buttons (its 20 px
    of row 46).
  - On the narrower card beside the strip (the chart 298 px against 350 px) the chart's own labels "min.
    clearance" and "highest … above terrain" stood on touching lines (`Profile.tsx`: inherited; since line volume's
    round 6 its labels are laid out 2 px apart at 12 px, `LABEL_BOXES`, so this is mended unless a picture shows it again;
    `local/ux-design-2026-11-16/3c-b-review/design/mock/sheets/390x664-s2A-five-tools-card-light__chromium-390x664-full-card-light.png`).
  - While "About this view" is open, the credits' box, its button with it, is hidden where the box would overlap it
    (the design review's P9) until the box is closed ("Close", Escape, a press beside it, Tab or, since step 3d,
    Shift+Tab out of it); where the credits stand clear above it (above an open card) they stay, with the pressed
    button.
  - A fan dot near the stage's edge keeps its whole 44 px target (`screen.ts` `targetInside`: on the Pixel of
    `ui_shots` the 312 m line's dot stood 19 px off the right edge, which cut its target to 41.4 px); the labels of
    other lines and the anchors' handles too since step 3d (DESIGN.md row 84). A mark whose own drawn box the edge
    cuts keeps a cut target (no target can cover it and stay inside).
- **An anchor's handle jumped at the first move of a drag on a phone**, mended by step 3d (DESIGN.md row 84): the
  first edit makes the bar 44 px higher ("Back to the found line" appears and the readout gains "Moved, not saved"),
  which made the stage 44 px lower under the finger and put the handle 24 px off it ((11.4, -21.1) px at anchor 1 on
  the Pixel, `local/ux-design-2026-11-16/3c-b/fixes/probe-drag-before/drag.json`; the cause measured by
  `3c-b-review/code-review-r2.md`). While handles are dragged (a count: two fingers hold it till the last release)
  the bar gets neither higher nor lower and its new row waits for the release; after it the bar gets no lower until
  the new profile is in (`edit.ts` `holdBar`, `releaseBar`, `settled`): the handle stays under the finger (0.1 px on
  the Pixel, 0.2 px in WebKit's iPhone at the first 1 px), nothing of the bar leaves the window, and a later release
  that leaves the readout as it was changes no size (`test_view3d_handle_stays_under_the_finger`,
  `test_view3d_two_fingers_hold_the_bar`). Left, as the planner chose: at the first release the bar's row appears, the
  stage gets 44 px lower (on the iPhone once more when the profile's line comes in) and the handles move with the
  scene. A turn of the window during a drag keeps the bar's old height until the new profile is in; Escape does not end a drag
  (as on main). A press on the rim of the handle's 44 px target adds no offset
  (`test_view3d_handle_drag_keeps_its_offset`).
- **The marks' targets** (row 43) take presses from the stage: in "Lines from a point" on a phone the targets cover
  3.3 to 5.1 % of the stage (6.5 % sideways), where a press reaches a dot or a handle instead of the terrain (orbit,
  pinch, a new point). Where a fan's dot stands on an anchor's handle (the found line's other end among the
  representatives) the dot, drawn later, takes the press, as before. Two labels closer than 44 px share part of
  their targets (31.9 px apart in `ui_shots`' "view3d-others" on an iPhone): a press on a label's own drawn box is
  that label's, and where only the targets overlap the nearer centre wins. The two
  handles' targets overlap only when the anchors stand under 44 px apart on the screen (the camera far out): there
  anchor 2's, drawn later, takes the press. Dots under the list or the open credits stay under them (as before).
- **Measured from states the tools do not have**: the imagery notice is made by a script in the probes (the clip's
  run has no orthophoto and the probes run without an Esri key), its words the catalogue's.

## A phone on its side at half: an uncertain shore's chip on the status line

On a phone held sideways in the phone's layout (667 x 375) the zoom and the layers stand in the level switch's row
(the user's Q2 a, 2026-11-18). With the sheet at half the map shows 135 px below the top bar, room for two rows of
controls. The shore's chip (195 px; only in a run with an uncertain shore) fits in neither: after the switch, Best,
the zoom and the layers 164 px are left in the first row, and the second holds "Legend", the key's "i" and the
status line, with the scale at its right end. With a level held, the status line's longer sentence ("Area. Held
by you. Back to Auto") reaches under the chip. Measured with the test's stand-in on the test site's run: the
status line at 159-387 x 137-165 px, the chip at 347-542 x 112-156. `test_phone_on_its_side` excepts this pair
by name. Under Auto nothing covers another. Found 2026-11-18 (the UX pilot's Q2 probes).

Measured again 2026-11-20: the status line at 159-387 x 141-169 px, its "Back to Auto" target 294-375 x 133-177, the
chip at 347-542 x 112-156. Since round 6's words (W1: "Kept while you zoom.", longer than "Held by you.") the pair
shows at the low stop too ("Back to Auto" wraps under the chip: back [340.6,133,422.2,177], chip [347,112,541.7,156]);
the user's P c of 2026-11-20 keeps it a known bug, and the test excepts the pair at both stops. The cause: MapBar's
`inline` is measured once per state and never checked again once the foot stands in a row; a fix tried in round 6
(end the row left of the control it still reaches, the status on two lines) was not taken. The coarser terrain's
chip (DESIGN.md row 105) ends at x 558 and the scale starts at 559 (the sheet low): no longer over the scale. Since
gate 2 (the user's 4 a) a touch phone held sideways sees the notice to turn it upright over this layout (DESIGN.md
row 127), so the pair lies behind the notice there.

## Step 3c, group C (the coverage page, the highline layer): what is left, and what the probes found (2026-11-20)

Group C brought the coverage page and the layer explorer to DESIGN.md's rules with the user's seven picks and, after
its reviews, five answers more ("The pilot's look", choices 60 to 77). Measured after (`tools/ui_metrics.py pages`):
no text under 12 px outside a map's credits and scale; no control under the bound on the desktop; on the phones the
layer's chart bars only (excepted by name in R2). Known and left:

- **The stars in the images and videos**: `coverage/draw/layout.ts` writes "★★★ Best" as text for the canvas, so the
  images and videos of `tools/coverage_*.py` keep the character while the page draws its stars (the user's pick,
  2026-11-19: the page first).
- **A star not reached and a filled one are close in lightness** (1.37:1 light, 1.33:1 dark): the price of the
  grey that holds 3:1 on every ground (the user's pick, 2026-11-20; DESIGN.md, choice 63). The hue and the mark's
  name ("2/3") tell them apart.
- **The legend's "≤ 1 m", the charts' ticks, "0.6 × 0.9 km"** and the texts over R10's limits (the coverage page's
  `page.lead`, the layer's notes): written out and shortened in step 3d G5 (DESIGN.md choices 92 and 93). The images
  and videos keep "≤ 1 m" with their stars (`coverage/draw/layout.ts`, left for now).
- **axe's `skip-link` on the layer's selected cell** (3 nodes): its "Search here" links are hash links
  (`#new&cell=…`), which the rule takes for skip links to a missing target. A false finding.
- **The chart rule's range**: `c.css` holds a rule per count of bars from 1 to 24 (32 px a bar); a chart of more
  bars would show no counts at any width. On a phone an enlarged chart is at most the screen's width less 32 px, so
  it shows its counts up to 10 bars at 360 px of width (328 px of chart) and up to 11 at 390 px (358 px); today's
  cubes have 6, 7 and 9 bars. The charts' text was built and checked on the test cube only, not on a real cube's
  numbers (docs/roadmap.md, "The page's readability on a real cube").
- **The coverage page's zoom buttons at 360 px of width** wrap onto two rows (96 px over the map), in English and
  Polish; at 390 px they hold one row.
- **A touch tablet and a phone held sideways at 768 px or more keep the desktop's arrangement** of the layer: a
  collapsed panel's rail is 36 px wide there (under 44 px in one direction), as in the result view; the panels'
  collapse tab, 24 x 44 px as drawn, has an invisible 44 px target since step 3d (DESIGN.md row 83; the result
  view's tab waits for line volume's round 6). On the layer page's map the coverage box's right edge stands under
  the right panel's splitter (24 px wide on a touch screen): a tap on the box's last 2 px reaches the splitter
  (measured at 1024 x 768 and 1180 x 820, before and after step 3d). On the coverage page at 844 x 390 a card opened
  from the map is taller than what is left of the screen and scrolls inside.
- **A collapsed panel's rail**: the tab at its middle lies over a long label ("Charts: 62 M lines in view" at
  390 px of height), as before.
- **On a phone's strip the small charts stand bottom-aligned beside the enlarged one**, which leaves a blank band
  above their names (the build's `align-items: flex-end`, as before).
- **Inherited and left** (the design review's F10): on the coverage map a selected country stays drawn above its
  regions after its card closes (`flat.ts`); the map's shapes take no keyboard focus (every card is reached from
  the list). The switches take the arrows since step 3d (DESIGN.md row 82).
- **The layer's map and the keyboard's ring** (the design review's F10, inherited): mended in step 3d G6 for the
  place map of all three pages and the result view's map (DESIGN.md row 136): an outline 2 px inside the box, only
  after a key (a press marks the box: `layersControl.ts` `pressMarks`).
- **`test_layer_page_in_edge`'s cut step** picks the cut cell whose two parts are deepest: with the panels' new widths
  the map in headless Edge's window is 425 x 649 px (360 before) and the first lattice points of the first cut cell
  lay 3 px apart at the shared edge. Its points lie 2 px inside their parts, so another change of the map's size may
  need new points.
- **The scrolls of a row's press on a wide screen** (to the map, and back on closing) are eased unless the system
  asks for reduced motion; the tests run with reduced motion, so the eased scroll itself is untested.

## Step 3d, group G1 (keyboard, focus and touch): known and left (2026-11-21)

Found by the reviews of G1 and left (DESIGN.md rows 81 to 84 hold what was mended):

- **The layer page on a phone**: with the column scrolled to 500 px a press on the sticky map scrolls it to 222 px
  (Leaflet focuses its container on a press, and the column's `scroll-padding-top` of the map's height brings the
  focused map's top under itself); as on main.
- **The 3D view on a desktop**: a Tab focus on another line's label that lies off the stage scrolls the marks' layer
  (`.v3-overlay`, `overflow: hidden`) by 787 to 904 px, which moves every mark off its point until the next frame; as
  on main.
- **Today's result page takes the kit's new rules** (the focus's `scroll-margin`, the credits' inside ring and its
  room, the forced-colours outline): keyboard only; none of its pictures changed (the whole `ui_shots` set compared).
- **A press on a coverage outline** now leaves the focus on the map in every engine (its default prevented: WebKit as
  on main). In Chromium it focused the outline on main (its tooltip then stayed after a tap, the arrows did not pan
  after a click); keeping that in Chromium alone would need the engine told apart. In WebKit's iPhone profile at its
  own 390 x 664 a tap on an outline now moves the search point and keeps the outline's tooltip open, where on main it
  did neither (at 1024 x 900 both builds behave alike): taken as an improvement, left.
- **The layer's strip on a phone**: a chart's name focused by Tab comes into view whole; on the Pixel 7 one of the 16
  names still has 4 px of its ring past the window's edge (none on the iPhone).
- **The arrows choose in every radio group but the goal cards** (WAI-ARIA's pattern, the planner's decision): each
  arrow on the 3D view's imagery starts that imagery's tiles (Esri's with the key), each on the layer's "Cells",
  "Count" or "Lines across the border" a recount (30 to 46 requests in 9 to 12 presses on the sample cubes), and one on
  the coverage page's "EN" switches the page to Polish.
- **The coverage page's brand link on a phone**: its ring's top 4 px lie above the window (the header at the top of
  the page); as before.
- **The map credits' ring and the credits' brackets**: the ring is clear of its link's own letters (no pixel under it
  at device scale 1 and 2, light and dark), and a "p"'s descender ends on the pixel row above its bottom side (the map's
  edge leaves no more room). Where a bracket adjoins the link with no space, "(report a map issue)" and "(CC-BY-SA)",
  the ring's side lies on that "(" or ")": a 2 px side between them needs room the line does not have without moving
  (judged acceptable by the design review; a 1 px side ring would be the cheapest remedy).
- Firefox was not run (by the code: a coverage outline was never focusable there, and a press keeps the map's focus).

## Step 3d, group G2 (tokens and scales): known and left (2026-11-21)

G2 put the free CSS's layers, shadows, type and radius steps, spacing and colours on the tokens and scales (DESIGN.md
rows 87 to 91; `tests/test_viewer.py::test_free_css_on_the_scales` and its `OFF_THE_SCALES`). Left:

- **The drawings drawn as shadows** (16 declarations: the accent's rings, inset edges, the 3D view's marks' rims and
  shadows, the sheet head's scroll cue) stay literal, named with their reasons: the planner's decision of three
  elevation tokens does not cover them; tokens for a ring, an inset edge and a mark's rim are the planner's to decide.
  The 3D marks' values differ a little (an edge of 55, 60 and 65 % black; the pin's shadow offset turned against its
  rotation, so that it falls straight down).
- **Today's result page's files** (`result.css`, `columns.css`, `ui/sidepanel.css`) stay outside the scale test (its
  page goes); the parts the result view borrows were put on the kit in G6 and `columns.css` on the layers' names.
  Round 6's own files and the shore block are checked since G6 (DESIGN.md rows 134, 135).
- **The kit's demo pages** (`?ui=kit`, `?ui=kit-search`: the gallery's rules, `.u-stub`, `.ui.s-kit`) keep their own
  type, corners and spacing (developers' pages); their layers are tokens.
- **The dialogs' scrim** has its value twice, the token and `::backdrop`'s fallback (a browser before Safari 17.4,
  Chrome 122 and Firefox 120 gives `::backdrop` no custom property); a test keeps them the same.
- **The page's 13 px on html** (`app/base.css`) stays written out: no token reaches html and body, and Leaflet's rem
  sizes (the map's credits before R1's rules) come from it.
- **One legend** (DESIGN.md row 90): the coverage page's legend keeps one item a line (the picture's); the kit
  alone would pair its items where two fit. Its swatches (16 x 12 px, an inset edge) and the list's (22 x 14 px, a
  `--line` border) are two sizes for one level: left by the user's "Leave for now (Recommended)", 2026-11-22 (the
  design review's F4). The access mark's help panel, 28 px higher (13 px type, R7's padding), is cut by 37 px at
  rest in the result view's key on the iPhone (round 6's `.v-over`, 277 px high; 9 px before); it scrolls and reads
  whole: room for it in `.v-over` was offered to G6 as T3 and left by the user (2026-11-23). The result view's and the
  profile's legends are on the kit's since G6 (DESIGN.md row 133).

## Step 3d, group G3 (one control family): known and left (2026-11-22)

G3 put the free screens' text actions, rows, closes, badges and checkboxes on the kit's (DESIGN.md rows 96 to 99;
`tests/test_controls_kit.py`). Left:

- **The kit's rules reach round 6's view and today's result page** where they use the kit's classes: the "More
  filters" count badge is neutral there too (Q8 a: the accent only for the bottom bar's count), "How to read the
  result" (`ui/Intro.tsx`, the kit's text action) takes a label's weight, today's page's tab the kit's look and its ring.
- **"The account" of C6**: stage 1's note named the account's title, but the h1 of `Account.tsx` is `MapPage`'s (the OSM
  page's and the layer explorer's titles); the account page's "Account" is a Panel's title. "24 px, every page" was built
  on every page's h1 (Admin, Home's searches, the OSM page, the layer explorer) and, after the reviews (the user,
  "Yes, every page 24 px"), on the account's and Favourites' Panel titles (`Panel`'s `page`) and New search's title.
- **"How to read the result" is 44 px high on a touch screen** wherever the kit's text action stands (the user,
  2026-11-22: "Keep the 44 px target"): on today's result page on the Pixel the list starts 25 to 28 px lower than
  before; round 6's view takes the same where it shows the intro's link.
- **The admin page on an iPhone at load**: the 24 px title puts the waiting user's "Approve" and "Block…" partly under
  the bottom bar in the first screen (ui_metrics' "covered" 1 -> 3 a theme); they scroll into view; the operator's page,
  accepted by the design review (F2).
- **The coverage page's table**: its countries' names are the kit's text action, 500 and not underlined at rest (they
  were the row header's 600 and underlined): Q7 a's look for a standalone action.
- **The close mark** still marks the search form's Clear and the cancelled status chip (no sheet or answer moved them).
- **Hooks kept for tests and ui_shots**: `n-intro-link`, `cov-link`, `cov-name-link`, `s-reset`, `c-menu-item`,
  `c-fav-star`, `c-fav-open`, `c-tree-name`, `s-more-head`, `s-rig-item`, `c-layer-hist-name`, `c-account-btn`, `cov-x`,
  `v3-activity-dismiss`, `v3-infobox-close`, `c-check`, `s-check`, `c-user-*`: each beside the kit's class, with no look
  of its own but its place or size. Two rows keep a difference from the kit's row under the mouse: a favourite's line
  (its words take the accent, no fill) and a chart's name (no fill), as before.

## Step 3d, group G5 (the words): what stays (2026-11-21)

G5 built the words the user approved on the wording review (DESIGN.md choices 92 to 95; `local/ux-design-2026-11-16/
3d/g5/`). Left, by the user's answers or as named:

- **Today's result page** keeps its intro (`intro.result.spots` 80 words, `filters` 48, `check` 38: over R10) and its
  "→" (`intro.result.easy_within`, `spots`), and its filter bar's ≥ and ≤ in code (`result/view/FilterBar.tsx`): the
  page goes with line volume's round 6 (the user, 2026-11-19). `tests/test_words.py` names them.
- **The profile's 1:1 scale** keeps "×1.6" (the user's answer to G6's w-04, 2026-11-23: as the 3D view's "×1").
- **The images and videos of the coverage map** keep "≤ 1 m" and the stars' character (`coverage/draw/layout.ts`):
  rendered by hand and rarely (the user, 2026-11-19).
- **The layer's small charts on a phone** show their title on two lines where the word the bare ticks need
  ("(at least)", "(under)", "(up to)") does not fit one (inside the title's 44 px target: `.ui.c-narrow
  .c-layer-hist-name`); the desktop's two-a-row charts keep one line.
- **A browser that put the search's intro away before** keeps its `findaline.intro.search` in localStorage, unused
  since the intro opens from its link only (no migration: nothing reads it).
- **The coverage legend at 360 px** shows "Very detailed" and its tag "up to 1 m" on two lines (one line on 390 px and
  wider; "≤ 1 m" fit beside the name): the legend one line taller, nothing cut.
- **`ui_metrics.py pages` counts three more covered controls** on the iPhone's "c-layer-chart" (67 -> 70 in the
  family), traced by the design review (`local/ux-design-2026-11-16/3d/g5-review/design-review.md`): the same three
  chart names lie under the bottom bar at both commits; at the tip a 0.17 px sliver of them shows above the column's
  edge (the shorter notes above move them 0.84 px up), so the tool counts them. Not a rise.

## Step 3d, group G4 (the texts into the catalogue): what stays in code, and why (2026-11-20)

G4 moved the English of the app's pages, the kit, the side panels and web.py's sign-in, examples, area total, about
page and footer into `locales/en.json`, word for word (DESIGN.md choice 85; `tests/test_texts_in_catalogue.py`).
What still shows English from the code:

- **Python texts outside web.py's moved pages**, not counted by step 3d's scope and not moved (each needs its own way
  into the catalogue, a code as the coded errors have): the job's progress line on Home's cards ("Tile 3/15 · Step
  3/5: evaluating anchor pairs", the search's progress through the worker's events, `useJobs.ts` `step`), a job's
  messages and an error without a code (its str()), the examples' settings line on the sign-in page
  (`runs.params_summary`), web.py's HTTP errors without a code ("no such sign-in", "too many sign-in attempts:
  try again later"), and the coverage page's shell (`web.COVERAGE_HTML`: its title "Data coverage · Find-a-Line", its
  description and its noscript line; the page's own words are `locales/coverage/`).
- **The privacy page** (`web.privacy_page`): its words are the user's to approve (the plan); its code is untouched and
  its HTML byte for byte as before (the footer it shares now comes from the catalogue with the same bytes).
- **The kit's demo pages** (`ui/Gallery.tsx`, `search/KitSearch.tsx`, `result/view/KitResult.tsx`): developer pages
  (the plan, Q13 a). **Line volume round 6's files and today's result page's** (`result/view/*`, `Profile.tsx`,
  `result/model.ts`, `list.ts`, …): after round 6, or out. The side panels' labels ("Collapse the …") take the panel's
  name from the caller: the layer page's from the catalogue (`ui.panel.filters`, `ui.panel.histograms`), round 6's
  `ResultColumns.tsx` and `SpotColumns.tsx` pass their side's identifier ("list", "details") as the word.
  `coarser.ts` ("under 0.001", the shares) is shown in round 6's coarser box.
- **Formats and values**: `time.ts`' month names and the numbers' `toLocaleString("en")` (a language would format them
  with `Intl`, not the catalogue); unit symbols.
- **Names and required wording**: Find-a-Line, OpenStreetMap, OpenTopoMap, SRTM, GeoJSON, CSV; Esri's attribution and
  "Powered by Esri" (its terms); the processed-data note (`layers.ts` `PROCESSED_NOTE`, word for word with
  `sources.credit.PROCESSED_NOTE`: `tests/test_catalogue.py`).
- **Developer diagnostics**: the store's reading errors (`result/load.ts`, `types.ts`: written to the console; the
  page shows `ui.result.store_failed`) and the vendored `view3d/martini.ts`.
- **The same words under several keys** ("Cancel" `rig.cancel` and `ui.common.cancel`, "Close" five times, "Remove",
  "Try again", "Auto", "All", "Done"; `local/ux-design-2026-11-16/3d/g4/same-words.md`): a key for each sense, the
  older ones named for their component (the planner's ruling, 2026-11-20). The one-form plurals, the two about
  wordings and "Report a problem…" in the two menus were G5's (closed: DESIGN.md choice 95, step 3d G5).
- **The coverage page's bundle carries the app's catalogue** (before G4 too: `ui/components.tsx` imports `ui/Hint.tsx`,
  which imports `i18n.ts`), so it grows with it: `coverage.js` 435 to 452 KB with G4's 337 keys (main's
  `ui.card.cancelled` went: the kit's key says the same).
- **Text nodes and pixels**: Chromium places a line's glyphs by its text nodes, so the same words in other nodes can
  differ by a shade (seen on the search's "Centre …" line, the mini maps' credit, Admin's user line, and in the
  reviews on Favourites' "Export this folder" and its 0-line delete question). `i18n.parts` keeps a text's values as
  nodes of their own where they were; the pictures of `tools/ui_shots.py`'s states and of the states it has no page for
  (Favourites with rows, menus, "Move to", the delete question with 0, 1 and 2 lines; Admin's "All searches" rows; the
  estimate paused and unavailable; the area file's six errors; the report dialog's kinds; the beta notice; a card's
  Share and Delete panels) are pixel-identical to main's on the desktop, the iPhone and the Pixel but for live map
  tiles and shades of 1/255 on a control's corners that main against main shows too
  (`local/ux-design-2026-11-16/3d/g4/fix/`). Two lines keep the same words with a space in another node than main's
  (the delete question's " and" " ", the trip list's empty line): the same pixels.
- **The map credits' catalogue words go into HTML unescaped** (`baselayers.ts` `osmCredit` and the OpenTopoMap
  credit, `layers.ts` `creditsHtml`: `ui.map.*`, `ui.credits.data`, `ui.credits.notices`), as Leaflet's attribution
  takes HTML; `web.page_text` escapes its texts' &, < and >. No word holds either today; a later word (G5, a language)
  with "&" or "<" needs escaping there.

## Step 3d, group G6 (the themes in round 6's files): known and left (2026-11-23)

G6 put the result view and the place map on the kit's controls, legend, layers, scales and words (DESIGN.md rows 131
to 136; `tests/test_view_kit.py`). Left:

- **Today's result page follows the shared parts** (the user's G6-Q1 a and G6-Q2 a): its closes, text actions,
  checkboxes, More filters' heads, the dock's buttons and the profile's words are the view's now; its own components
  (`FilterBar`'s bar, `LineDetails`, `LinesTable`, `ResultColumns`) keep their English and looks.
- **The drawing tools on a touch tablet** keep Geoman's 30 px column, and the place map's corner keeps the screen's
  Tab order: the user's decisions of 2026-11-23, not open items (group A's entry above).
- **"Data credits" on a phone** (T7): left as it is, the user's decision of 2026-11-23 ("a: leave, in known-bugs"),
  not an open item. A hit test over the folded
  pill's 44 px band (`elementFromPoint`, the fix round of 2026-11-23): at the sheet's low stop and at half a press
  reaches it on 27 px of the 44 on the iPhone (390 x 664) and at 360 px, 35 px on the Pixel: the credits' links of
  the line above take up to 8 px (round 6 put them over the target on purpose) and the sheet's handle under it 9 px.
  In `ui_metrics`' other 12 states a pass (`c-view-sector`, `-report`, `-picker` ...) the sheet stands over the pill:
  none of its band is pressable and none needs to be (hidden). The whole 44 px without moving anything drawn: the
  target moved above the pill (19 px over it, none under it) and laid over the links. Measured: 43 px of the band on
  the three phones (its last half pixel lies under the sheet's edge), but at 360 px the link "report a map issue" lies
  wholly inside it and no press reaches that link; with the target moved but the links kept over it, 43 px where no
  link lies above, 26 px under a link (and 5 px above it).
  Either costs a link's press or needs something drawn to move.
- **The desktop card with "Rigging and layers" open** (the design review's F1, mended by the user's F1 a of
  2026-11-23: the profile's key at 12 px with 12 px gaps, DESIGN.md row 133): the key and the 1:1 scale on one row
  again; the card is 358 px in the view and 361 px on today's page against main's 344 and 345 (the kit's 32 px button and the rigging rows' 24 px fields and 20 px
  boxes). The row fits with 3 px to spare on the card (1 px on today's page, 594 px wide) for a search with the default
  line model ("safety limit (formula)"; `tests/test_view_kit.py::test_card_key_and_scale_on_one_row`). It still takes
  two rows, as on main, with the sag model ("safety limit (sag model)": the legend 409 px, 607 of 596) and with the
  no-fall zone or A-frames (two more items: the legend alone 581 px).
- `LineDetails.tsx` `ordinal` writes the English ordinal ("76th" percentile) in code, and the view shows it (an
  anchor's percentile in a line's details): inherited English, unguarded (`LineDetails.tsx` is today's page's file,
  outside `MOVED`); a catalogue's ordinal needs plural rules per language (i18next's `ordinal`).
- `CoarserNote` joins the fallbacks' names with " and " in code. Today's page's own English the view never shows:
  `FilterBar`'s bar (its chips and "Close the filter") and `ResultNote`'s "Close" (`ResultSummary.tsx`); the guard
  (`tests/test_texts_in_catalogue.py` `MOVED`) covers the parts the view borrows (`MainEditor`, `MoreFilters`,
  `CoarserNote`, `WhyBox`, `AccessLegend`, `ResultSummary`).
- **More filters' heads** differ from their labels by weight and grey only (13 px, 600, `--ink-2` over 13 px, 400,
  `--ink`; the design review's P1): left. No one token mends it: a larger size token (`--fs-3`) would undo T5's
  "the text's 13 px", and `--ink` would take the grey away as well.
- **The access help cut in a phone's `.v-over`** (37 px at rest) and the map's switch after the credits in the Tab
  order: left by the user (T3, T2).

## Share links' 3D view and profiles: known and left (2026-11-26)

The task "share links get the 3D view and every line's profile" (the roadmap's decision of 2026-11-26) left these,
by the user's answers or as named:
- **A link's waiting tasks have no cap** (the user's D5, asked again after the code review): each waiting request
  polls `jobs.sqlite` ten times a second for up to `QUICK_WAIT_MAX`. Several links or addresses at their rates while
  the lane is busy could keep hundreds of waits, about 5 000 reads a second (the reviewer's estimate, read from the
  code, not run). The F5 alert (the oldest quick task over 30 s) can fire for a link's task held behind users'.
- **The wait after a 429 lives in the page's memory** (`sharelink.ts` `Backoff`): a reload, or a move between the 2D
  and 3D pages, sends one request before `Retry-After`, and its refusal counts toward fail2ban's 100 in 10 minutes.
  The text's `{{wait}}` is the server's at the 429 and does not count down.
- **Not tried**:
  - Esri's imagery and the ring on a link's 3D page (the tests have no key);
  - a real iPhone (after the VPS update);
  - the quick lane's seconds on the VPS (measured on the dev PC only);
  - a scripted visit's requests (estimated from the code).
- **Screenshots**: on the iPhone profile (Playwright's WebKit), the link's 3D pictures "Anchors moved" and the reach
  limit show a blank stage with their texts in sight, as the 3D view's "Only valid lines" entry above.
- **Unsettled**: whether a spot's first-shown line is always its representative, with a saved profile. The
  measurement read so, the plan said often not. A profile on demand covers either case.

## Texts found stale while the docs were rewritten: known and left (2026-11-28)

- **The grouping "can be changed later in the result"**: `field.group_distance.help` (locales/en.json) ends "You can
  change it later in the result.", and `params.py`'s help of `group_distance` says the same. The result view has no
  grouping to set (the spots are made when the run is saved; `ViewFilters.tsx` passes `grouping={false}`). A text of
  the app: its new wording needs the user's yes (docs/wording.md).
- **The square rule's share of lines kept**: the comment in `messages.py` says "1.5 to 4.2 %", the Decisions row of
  docs/roadmap.md "1.2-4.2 %". Not checked which is right; the docs carry the number in docs/public-site.md's
  `LINES_MAX` row (1.5 to 4.2 %).
- **"the run panel"** in docs/data.md's sentence on where a run lists its data's licences: the result page has no
  part of that name (the credits are under *Data credits* at the bottom of the map). Left, because the sentence is
  a licence statement kept word for word.

## The search form's bar: what its warnings left (2026-12-03)

The bar of a new search writes its warnings out (docs/roadmap.md, "Priorities (open)", 8). Known and left:
- **A phone's unfolded bar at rest.** A phone writes one sentence and the link (the user's answer of 2026-12-03);
  where more lies under the box's lower edge, the edge fades. Measured in Edge on 412 x 839, 390 x 664 and 360 x 640,
  with the pictures' survey name and a 40-character one, with and without the daily limit's line, with one, two and
  four warnings (`tests/test_form_warnings.py::test_phone_rest_state`, `REST_HIDDEN`): all of it in sight but the
  daily limit's line under the 40-character name with the link (two or four warnings): 3 px of it on 390 x 664 (the
  iPhone 13), 19 px on 360 x 640. The box scrolls there and its edge fades.
- **A phone held sideways at rest** (667 x 375, the bar unfolded): the box gets 50 px, one sentence or less fits. With
  two warnings the link, the summary and the facts lie under its edge (94 px; 113 px with the daily limit's line);
  the edge fades.
- **The form's column above a phone's unfolded bar.** The bar takes the room the screen leaves under the map (row
  140), and the form's column gets what is left. Since fix round 3 (the user's answer of 2026-12-03, "Hide a strip too
  thin for the tabs") the column is hidden while less than its first row, the tabs (68 px from its top), would show:
  the iPhone 13 with two or four warnings (32 px) and after a refused start (37 px), 360 x 640 with one warning (64 px)
  or more, and a phone held sideways show a plain band of the ground, or nothing, between the map and the bar, and
  none of the column's controls is reachable then. A taller strip stays as the user chose it, cut by the bar's edge:
  on 412 x 839 with two or four warnings (148 px) the heading "What are you looking for?" under the tabs is cut through
  (`c-form-four-open-pixel-*`), as cards are cut when the bar is folded. Measured in Edge, 2026-12-03
  (`tests/test_form_warnings.py::test_form_strip_hidden_when_thinner_than_tabs`; fix round 2's probe in
  `local/form-warnings-2026-12-02/worker2/`).
- **A phone held sideways after a refused start** (667 x 375, the bar unfolded): the start's error takes a row of
  the bar, the box above it is at its least height (40 px, about two lines) and "Start search" ends at the screen's
  very edge (0.3 px under it with four warnings opened). The summary alone leaves it the same.
- **A screen reader in browse mode meets each shown sentence twice on a desktop**: in the list, and in the polite
  copy that announces the warnings (`p.u-sr`, `.s-said`). The announcement itself comes once.
- **The download fact adds a row to the bar on a narrow desktop window**: the facts and the summary no longer share
  one row with "Start search". The bar's height in Edge, before (312d191e) and now, Basic and Advanced alike, a
  circle's estimate with a source named "USGS 3DEP (Alaska IfSAR 5 m)":

  | Window | No download | A download | A download and the disk (the local app; before: a line "1 warning") |
  | --- | --- | --- | --- |
  | 1024 px | 113 → 113 | 113 → 169 | 140 → 122 |
  | 1280 px | 72 → 72 | 72 → 89 | 93 → 145 |
  | 1400 px | 72 → 72 | 72 → 72 | 93 → 89 |

  With a short source name ("test"): 1024 px 89 → 89, 89 → 145, 116 → 169; 1280 px 72 → 72, 72 → 72, 93 → 89; 1400 px
  72 → 72, 72 → 72, 93 → 72. While the next estimate is asked for the facts keep their room (empty boxes of their
  sizes, since fix round 3, 2026-12-03; `test_bar_keeps_its_height_while_asking`), so neither the map's edge nor
  "Start search" moves then. The bar moves when an answer brings a fact the last one did not have, or takes one away.
- **The keyboard's focus is dropped when the form's column hides under it** (a phone, the bar unfolded; the code
  review's fourth look, 2026-12-03): with a control of the column focused (the Advanced tab) and the screen made
  lower (as an on-screen keyboard does) until less than the tabs' row shows, the column is hidden and Chromium puts
  the focus on the page; the next Tab goes to the bar's link. Nothing hidden keeps the focus; the place in the Tab
  order is lost. A tap on the count's row, the usual way to unfold, already puts the focus in the bar.

## On the iPhone the scale lies over the "Coarser terrain" chip

With the result view's credits unfolded on the iPhone profile, the map's scale is drawn over the "Coarser terrain"
chip ("Coa|rser terrain" in c-result-credits-iphone-light and -dark). Found 2026-11-29 by the design review of wave
B-2 (its M2); of `main`; no fix here.

## A value breaks from its unit at a line's end

On a phone a value and its unit can fall on two lines: "(10 / m)" in the shares line, "(1 / m DEM)" in the coarser
terrain's note (c-result-more-iphone-*, c-result-iphone-*). The reviewer's hint: a no-break space between value and
unit in `layerName` (`viewer/src/coarser.ts`) and in the names' "1 m", as `size.ts` does. Found 2026-11-29 by
the design review of wave B-2 (its M3); of `main`; no fix here.

## A search whose download fails leaves its name lookup running

`search.download_data` asks Nominatim for the run's name (`_run_name`) in a daemon thread of its own
(`_Background`) while the tiles download, and waits for it only after the download: when `_download_layers` raises,
the lookup is never awaited and goes on asking (with its retries) after the call has failed. In the tests,
`tests/test_mirror_client.py::test_what_the_public_site_shows` (two failing downloads) left two such threads, and one
of them asked Nominatim under another test's outside-host guard (`tests/http_server.py` `only_local_hosts`) in a full
pytest; that test now stands in for the lookup (`search.rn.place_name`). Found 2026-11-29 (wave B-2 of the USA's OPR
task, the second code review's D2); no fix here: on a worker the thread asks one place name more, in a process that
ends with the phase.

It came again in CI's Ubuntu jobs of 2026-12-04 (47285385377, 47322488667), as an error of
`tests/test_stack.py::test_counts_at_both_record_paths_never_stale` under that file's guard: the lookup's second
request waits a second for its turn (`osm._nominatim_turn`), so it comes after the test that started it has ended.
Since then no test reaches the real Nominatim, a left thread's lookup neither: `tests/conftest.py`'s
`no_real_nominatim` sets `osm.NOMINATIM_URL` and `osm.SEARCH_URL` for the whole session to an address requests
refuses at once, without a socket (`tests/test_no_real_nominatim.py`). The app is as it was.

## A `usa` job's download progress starts again between its two phases

The download of a source whose terrain is a stack (`usa`: the 1 m DEM, then USGS's OPR DEMs in its holes) runs in
two phases (`sources.layer.download_layers`), and each reports its own count: a job's card shows the download reach
100 %, then 8 %, 42 %, 58 % and so on again (seen at the Oregon cove of the regression entry R112, where the 1 m DEM
has no tile, so its phase ends at once). The job and its result are right. Found 2026-11-30 on a running site (wave
B-2's closing check); the user's word that day: noted here, fixed later. A fix would give both phases one bar and add
the second phase's blocks to its total when they become known.

## A search refused by the daily download limit still counts its area for the day

On the public site a job that is refused when its download starts (`jobs.use`: the megabytes of the last 24 hours)
has already been charged its area: after a refused search of 4.52 km² the form showed that area as used of the day's
250 km². Found 2026-11-30 on a running site with a low limit (wave B-2's closing check); of `main`, not of that wave;
no fix here. The search limits task found one of the same kind (a refused plan still counts as one of the day's
searches).

## A search whose reach crosses 180° asks an index tile beyond -180°

USGS's index (TNM) is asked by 0.25° tiles of the search's box or shape, grown by the reach of OPR's blocks (and,
without a shape, by 2 km). Near 180° that box crosses it: a circle 300 m from 180° (51.8, -179.997) asks the tile
`N51.75_W180.25`, whose box lies beyond -180°. What USGS's index answers for such a box is not checked (no request was
made for it); if it answers with an error, `auto` at such an Alaskan place always ends in the stop "USGS's index did not answer". Older
than wave B-3 for OPR's 2 km rule; since B-3 the 1 m member asks it too. `ALASKA_BOX` (-180 to -129.9) keeps the
Aleutians beyond 180° (east longitudes) out of `alaska`. Found by wave B-3's code review 4 (2026-12-02), by reading; not fixed.

## Under cgroup v1 the worker reads no memory limit

The worker sizes its searches' tiles and budgets from cgroup v2's `memory.max`; on a cgroup v1 host it reads
only the CPU quota (since 2026-12-08) and plans for the machine's free memory, and `jobs.warn_without_cgroup` says
so at its start. Not a regression: the public worker needs cgroup v2 (docs/deployment.md).

## The search limits task: found on the way, none fixed (2026-12-03)

Found while the public site's limits were measured and the six builds of
[search-limits/spec.md](search-limits/spec.md) were specified (its section 10). None is fixed; where a build of
that specification closes one, it says so there.
- **The estimate's memory check reads the last tile's pixels, not the largest's** (`search._estimate_check`, called
  for a tiled search with the pixels of the tile the pass ended on). A search whose last tile is smaller than its
  largest can pass the estimate's memory check and be refused later, or the other way round with a larger last
  tile. The user's choice of 2026-12-03: "Not now, a known bug"; fixing it changes which searches the estimate
  refuses for memory, and nobody has listed who changes sides.
- **`lines.arrow` of the same search differs between Windows and Linux** on `main`'s own code: 25 of 33 columns on
  a steep 50 km² square, 3 on a 1 km circle; the CSV export and `profiles.arrow` are equal. Seen by a reviewer
  comparing a run of the development PC with one in the repository's Docker image; the cause is not examined. Until
  it is, a row-by-row comparison of the store proves equality only within one platform. On the coast of Gozo (6
  tiles) the CSV export differs too: 29 890 892 bytes on Windows (the regression pin, sha256 dfe5bbfd) against
  29 890 894 bytes in the repository's image (d117b1ad), with 150 986 lines and an equal funnel on both, the same on
  f9c4f723 and on the commit after it that removes step 1's own grids (2026-12-04); which values differ is not
  examined.
- **An internal error behind a refusal of the square rule's check is printed nowhere** (`linesearch._sink_lines`,
  since the reducer works on a thread of its own: docs/performance.md, "The pair search's own schedule and the
  reducer's thread"). After the check refuses, the search's thread works through at most
  `samelines.Behind.DEPTH` + 2 more parts before it hears of it; an error raised there in that window (a bug, or
  memory running out) is kept only as the refusal's `__cause__`. The search ends as refused, which is right, and
  `jobs.py` prints a traceback only for an error that is not a coded refusal. Found by the build's code review;
  the user's choice of 2026-12-06: "Leave it; known-bugs entry": the hidden error is printed by the next build
  that changes the pair search and measures its pairs anyway.
- **A numba kernel with a new name that is not cached is invisible to `tests/test_public.py::test_numba_warm_up`**:
  the test looks for cache files written after the warm-up, and a kernel without `cache=True` writes none, so a
  first search compiles it unseen. The specification's C5 build closes it for its own kernels.
- **Subscriptions added in `useEffect` that an event fired at once can miss** (the pattern of the access help's Esc
  listener, mended on 2026-12-03 with `useLayoutEffect`; `.claude/rules/browser-tests.md`). Read in `viewer/src` by
  the agent of that fix, not exercised: the Esc that closes the coverage page's selected area
  (`coverage/page/CoveragePage.tsx`), `Popover`'s opening focus (`result/view/common.tsx`; on purpose: its Esc and
  outside press are in a layout effect since 2026-12-06), the Esc and the map press that close the legend's panel
  (`result/view/MapBar.tsx`), and, in a view's first frame only, `useEscape` and `useLayersLowerTheSheet`
  (`result/view/SpotColumns.tsx`) and `watchUserMoves` (`search/useSearch.ts`). `useSearch`'s map handlers, the map's
  mode and an edit's first view were three more, found by the search panel's CI failures and mended with
  `useLayoutEffect` on 2026-12-08. The four `hashchange` subscriptions
  are named in the rule already.
- **An Esc in the frame after a box opens also reaches the page's own Esc** (seen in the review of the `Popover`
  change of 2026-12-06; left as it is, the user's choice): `useEscape` (`result/view/SpotColumns.tsx`) and `onKey`
  (`result/view/ResultMap.ts`) listen on the document from before the box and decide by the focus, which is still on
  the box's button in that frame. With a line selected, such an Esc after opening Compare, Share, Download, the rename
  box or a star's favourites picker closes the box and ends the selection (or "Lines from here"); before that change
  it ended the selection only. After the first frame the focus is in the box and Esc closes the box alone.
- **One Esc closes both the map's legend or help and an open box**: MapBar's capturing Esc handlers call
  `preventDefault`, and `Popover`'s listener does not look at it (read in the same review, older than the change).
- **"Remove from favourites" while a "New folder" save waits**: the line is unmarked, then the save's continuation
  (`pick`) marks it again in the new folder (`result/view/FavouritePicker.tsx`; read in the same review, older than
  the change, not run).
- **`tools/ui_shots.py`'s `c-view-shared` on the iPhone places the map one of two ways** in the first pass of a fresh
  WebKit: the share link's selected line at half with both ends higher on the map, or as in a later pass. Of 16 such
  shots on 2026-12-06 the bundle before the `Popover` change gave the first 2 of 8 times and the bundle after it 3 of
  8; every second pass gave the later one. A before/after comparison of that page can differ by the whole map for
  this reason alone. Not looked into.
- **`deploy/vps.sh check` can print "FAIL: SSH takes passwords" while SSH takes none.** The line pipes `sshd -T` into
  `grep -qx` under `set -o pipefail`: `grep -q` leaves at its match, and when `sshd -T` prints more than the pipe
  takes at once, its next write ends it with SIGPIPE and the pipe's status is sshd's. Measured on a host where
  `sshd -T` prints more than 4 096 bytes: the line said "takes passwords" in 98 of 200 runs with pipefail and in 0 of 200
  without, with `passwordauthentication no` in effect throughout. `setup`'s warning after writing the key-only file
  has the same pipe. Other lines of `check` pipe a command into `grep -q` too (`ufw status`, the `curl` answers):
  not measured.
- **The busy bar of a waiting search's card has no accessible name, and "Running (n)" on Home counts a search that
  is ready and waits to compute** (the design reviews of the memory budget's card, 2026-12-02): of `main`, on every
  waiting card.
- **Two tests seen failing once each under load, passing alone:**
  `tests/test_view_parity_pages.py::test_share_page_in_the_view[desktop]` (`('S7', [])`: the disk notice's observer
  had recorded nothing; 2026-11-29 and 2026-12-02, each beside another full run) and, on CI's Ubuntu runner,
  `tests/test_osm.py::test_overpass_no_fallback` (`len(served) == 0` after the expected `HTTPError`: the fake
  server recorded no request; 2026-12-02). Both are mended (2026-12-04). The first: "The disk notice's recorder saw
  nothing now and then". The second's fault was the test's: the fake server's handler recorded a request
  after it had written the whole answer, in its own thread, so the client could hold the answer and count before
  the record existed. Made to happen with a hold between the answer and the record, in a scratch copy:
  `test_overpass_no_fallback` 5 failed of 5 (hold 0.7 s; with 0.2 s 0 of 5, because the test counts after
  `server.shutdown()`, which waits out a poll of 0.5 s), `test_overpass_daily_cap` and
  `test_overpass_pause_after_refusal` 5 failed of 5 each (hold 0.2 s). The handler now records before the
  answer's last byte: with the same hold after that byte the six tests of the fake server passed 5 of 5. Every
  assertion is as it was. Two other fakes that may record the same way were read again on 2026-12-06:
  `tests/test_gdal_connect.py`'s `Slow` now records each GET before its answer's last byte (the user's choice), so
  its test no longer depends on GDAL reading with two GETs on one connection (a read after one GET found no record 5
  of 5 before the change and found it 5 of 5 after; GDAL's own test passed either way). `tests/test_rates.py`'s
  `Counting` is left as it is: everything a test reads is recorded before its answer, and only `open`'s decrement
  comes late, which could raise `most` only if a connection were replaced mid-test.
- **A full pytest's temporary folder took about 47 GB at its largest on the development PC** (measured twice,
  2026-12-01 and 02, under the test lock's flags: 6 workers, the 3D page tests with them), and CI's hosted Windows
  runner ran out of disk in two runs of 2026-12-03 (47034800441 and 47090216466: "No space left on device" near
  the suite's end, none failed on an assertion). Since 2026-12-03 a passed test's `tmp_path` is removed as the
  test ends (pyproject's `tmp_path_retention_policy = "failed"`; a failed test's folder stays), and the folder
  took 6.3 and 6.1 GB at its largest in two runs with CI's Windows flags (4 workers, without the 3D page tests;
  sampled once a minute: the clip runs' store 0.24 GB, the folders of `tmp_path_factory.mktemp` 5.7 and 5.6 GB,
  the tests' own folders 0.4 and 0.3 GB). The two figures are not one pair (other flags), and the 47 GB were
  never split: that the tests' own folders held most of them is a subtraction, not a reading. The hosted Windows
  runners of two runs had 27 and 30 GB free on C:, where pytest's folder was (since 2026-12-09 the Windows tests
  part's folder is on D:, `--basetemp=D:\t`), and 219 and 146 GB on D: (ci.yml
  prints both before and after the tests: the same figures after as before); with the setting the tests part
  passed in both (CI 47285385377 and 47298781702, 41 and 43 min). What the setting asks of a test:
  tests/conftest.py's `pytest_runtest_teardown`. What it brought out on Linux, where a file in use is removed
  too: a later test counting a Nominatim request into an earlier test's `jobs.sqlite`
  (`tests/test_public.py::test_lines_limit_counts_earlier_tiles`, "no such table: usage"; ended by conftest's
  `no_nominatim_quota`), and `tests/test_stack.py::test_counts_at_both_record_paths_never_stale` in error at its
  teardown ("the test asked outside hosts: ['nominatim.openstreetmap.org']": CI 47285385377 and, on `main`
  181973d2, 47322488667, both on Ubuntu; not in 47298781702 between them, nor in 24 failed runs read before the
  setting, so it came with it, how is not shown). The test's own path asks no Nominatim: the guard's printout of
  the second case names the asking thread, `search._Background`'s (a run's name lookup that a failed download
  left running: "A search whose download fails leaves its name lookup running" above). Which earlier test left
  it is not known (the printed stack, 14 frames, ends inside requests). Ended in the tests on 2026-12-04:
  Nominatim's two addresses are off for the whole session (tests/conftest.py's `no_real_nominatim`).

## A refused request for a run's favourite lines shows as a map without stars

Since 2026-12-16 (`main` 0ad01f20) the requests for favourite lines have a rate (`FAVOURITES_RATE`) and the lists
are built a few at a time (docs/public-site.md, "Limits of the web app" and "Other rules of the public site"). When
the request of a run's map is refused (429 `rate_favourites`, 503 `favourites_busy`), the page shows nothing of it:
- `viewer/src/favourites.ts` `loadRunFavourites` throws the status text only and every caller drops it. The result
  view then has no stars, no favourite picker and no legend line, and "favourites only" does nothing (`model.ts`);
  *Compare* does the same for the added run; the 3D view removes its save button (`save.ts`).
- The token the map's changes need comes with that answer, so a favourite cannot be marked there until the page is
  loaded again.
- The *Favourites* page and Home's *Favourite lines* panel show the refusal's text in place of the list, but have
  no control to load the list again: the page is opened again or reloaded.

The drop is older than the rate (any failed request of the list ended so). A person meets it only past the rate
(a page asks once when it opens or adds a run; the rate is 60 a minute) or while the site is busy. Not built: the
user's choice of 2026-12-16 was to leave the pages unchanged in that task.

## The rate refusals say "Wait a minute" when the wait is longer

All twelve texts `error.rate_*` of `locales/en.json` end "Wait a minute and try again." The answer's `Retry-After`
(`web.within_rate`, `retry_after`) is at most 60 s while the minute's part of a rate is spent, but up to an hour
when the hour's part is (a day for problem reports and time zones): a refused request counts against every part
of its rate, so a page that keeps asking spends the hour's part too. The share links' texts carry the wait ("Try
again in {{wait}}."); the same could be done for the twelve, with the tests that pin them. Found by the design
review of the new texts of 2026-12-16; not built.

## The OpenStreetMap extracts page lists no downloaded extracts while the regions' list is not fetched

Since 2026-12-16 the web process only reads Geofabrik's index (`cache/osm/geofabrik-index.json`). While the file is
missing, `GET /api/osm` queues the worker's job that fetches it and answers 503 `osm_index_missing`: the page shows
its note and neither the regions nor the *Downloaded* list with its *Update* buttons, until the job is done and
*Look again here* is pressed. With the queue full or the disk short the page shows that refusal instead. It
matters on a fresh data folder only: the file is fetched once.

## `test_boxes_help_size[view-phone]` timed out once in a full pytest (2026-12-16)

`tests/test_view_frame.py::test_boxes_help_size[view-phone]` failed once with `Page.wait_for_function: Timeout
30000ms exceeded` in a parallel full pytest (six workers, under the test lock) of a tree that touches nothing of
the result view (92e86370, tag `history/public-rates`), while a Linux container's pytest, a search in a Docker image
and another session's tests ran on the PC. The file alone right after: 84 passed; the next full run of the same
tree: clean (6670 passed). Run it alone before calling a failure of it a regression.

## Tiled area searches: what a resume could take up before 2026-12-17 (fixed), and what stays

Found by stage 1 of the code review (docs/code-review/spec.md) and fixed on 2026-12-17 (`main` 7ddcd9bf, tag
`history/tiled-resume`; the public site runs it since that day). Written here after the fix reached the server
(the specification, section 3.11). It concerns only a search of an area computed in tiles.

**Before the fix:**
- **Two equal searches at once shared one run folder.** The second took up the first's unfinished run while the
  first still computed it: two jobs of one request in the public site's two compute slots, or the same command in
  two terminals. Both computed every tile. Where their saves overlapped, the save that failed removed the store
  the other had just saved: a finished run with `run.json` and no lines (shown with the two saves forced to that
  instant; whether it ever happened on the site was not looked for).
- **A changed area resumed the old tiles.** An unfinished run was found by a key that holds `--area` as its text.
  After the area file was edited, the finished tiles of the old outline were loaded by their position in the new
  one. Measured on the tests' clip: an area enlarged from a corner saved 364 lines where a fresh search gives 650;
  an area with a hole cut into it, its box unchanged, 32 of 650. An OpenStreetMap area whose outline moved
  between two sessions had the same path.
- **A resume after an update of the program mixed two versions.** Tiles computed before and after a change of the
  results were saved as one run, with no mark.
- A kept tile size was not checked against the site's limits of the day of the resume, and a resumed session
  with tiles left replaced the record of the data its earlier tiles had read (their datasets missing from the
  credits).

**Since the fix:** a run is held by the process that computes it and no other search takes it up; a saved run is
never taken up; an unfinished run is taken up only when it was cut from the same grid, tiles and outline under the
same obstacle rule and results version (docs/command-line.md, the `progress.json` row); the record names every
session's data; the queue refuses a search equal to one of the same user's that still waits or runs
(docs/public-site.md, "A search started twice"). `tests/test_run_hold.py`, `tests/test_resume_cut.py`,
`tests/test_same_search.py`.

**Runs saved before the fix are not repaired and carry no mark of it.** A tiled run whose area file was edited
between an interruption and its resume, or that was resumed across an update, may hold lines of both. Search
again to be sure.

**What stays, known and not built** (the user's decisions of 2026-12-16 and 2026-12-17):
- An unfinished run begun before the fix is never taken up: its search starts from the beginning, and the folder
  stays ("Nothing cleans an orphan "running" tiled folder", above). The text of an interrupted search still says
  that a tiled area resumes where it stopped.
- A run saved whose "done" mark was not written (its process killed in that instant) is not used again: the next
  equal search writes the mark and computes a run of its own. On the public site such a saved run has no owner
  until the web service's next start gives it to the first administrator.
- "Equal" for the queue is every validated setting but the name, with the area as it was sent. Two requests that
  are one search written two ways (an OpenStreetMap area by name and by id, a default written out and left out)
  both start, and so does one that differs in a setting that changes no line (the grouping, the orthophoto): it
  computes the whole search in a run of its own while the first runs.
- With one compute slot (the default, and the local app) a kept tile size is checked against the site's limits
  only, not against memory.
- The refusal's line on the search form has no way to the search it names.

## Sheet indexes: what the change of 2026-12-17 leaves

The sheet indexes that keep the newest survey per sheet (`NewestPerSheet`: geoportal.gov.pl, Sardinia's lidar,
swisstopo, Lower Saxony) changed on 2026-12-17 (`main` cb651207; docs/roadmap.md, "Sheet indexes: one cached file,
several listings"). Known and left:

- **A search across midnight UTC.** Of two differing listings of one cached file the one in the index answer asked
  on the later day is used, and answers of one day count as asked together (the user's decision). A search that asks
  its index tiles across 00:00 UTC and gets differing listings of one file takes the one asked after midnight.
  Two tests use the real clock (`tests/test_parts.py::test_index_tiles_at_once`,
  `tests/test_sheet_versions.py::test_tiles_asked_together_take_the_first_url`) and fail when 00:00 UTC falls
  between the records of two of their tiles, a window of a few tenths of a second a day: a failure of one of them
  at that minute is this.
- **`test_index_tiles_at_once`'s last assertion holds under the rule of before too** (for its grid the URL that
  sorts first is the first tile's). The rule is tested by `test_tiles_asked_together_take_the_first_url`.
- **macOS: names that differ in case only.** Cached paths are compared with `os.path.normcase`, which changes
  nothing on macOS while its file system ignores case. A sheet listed under two names that differ in case only is
  one file there and still counts as two, so the pruning can delete the file in use, as it did everywhere before
  the change. No such listing is known. CI has no macOS job; the tests of such names run only where `normcase`
  folds case (Windows).
- **Names Windows cannot write.** A listed name that holds `<`, `>`, `"`, `|`, `?` or `*` is not among those left
  out: on Windows its download fails with the system's error, as before.
- **Without the index, cached files are used whatever their names.** When the index cannot be reached, the cached
  files over the area are read by their file names (`NewestPerSheet.cached`): a file cached before the change under
  a name that is now left out is still read then, and is never pruned. None is known: on 2026-12-17 every listed
  name in the project's cache and in the public site's held only letters, digits, dots, underscores and hyphens.
