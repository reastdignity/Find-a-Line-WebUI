# A GPU worker for the country count: the implementation specification

2026-12-08. The specification of what the GPU spike (docs/roadmap.md, S-50) led to and nobody built: a worker of
`country run` whose pair search walks the passing pairs (`linesearch._evaluate`) on a graphics card, with the
counts unchanged. The bar is docs/agent-workflow.md's: "complete enough that a later session's agents implement it
without new decisions"; what still needs the user's word is in section 12, never hidden.

**Nothing of this is built, and nothing is built from it without the user's word.** The build waits for the
line-volume task's decisions (docs/roadmap.md, "Decisions", "Country layer"), which may change `_evaluate` itself.

## 1. How to read it

- **Sources.** The spike's record: docs/performance.md, "The pair search's pixel walks on a graphics card". Its
  reports, scripts and code are not in the repository (the task's private folder; the branches `gpu-spike` and
  `gpu-spike-e2` are local and never merge). The spike's module `gpu_eval.py` is the build's starting material,
  not its code; section 14 says what it did, so that the kernel can be written from `_evaluate` without it.
- **The base.** `main` 3b6790a6 (2026-12-08). `linesearch.py` there is byte for byte the file the spike measured
  on. Function names are given, not line numbers.
- **Numbers.** "Measured" is the spike's, on the development PC (12 cores, 24 threads; a mid-range NVIDIA consumer
  card with 16 GB that also drives the desktop), under the test lock's exclusive lane. "Estimate" marks arithmetic
  on measured numbers. A measured number that docs/performance.md's section does not carry is from the spike's
  private reports and says so. Effort is Claude effort: low, medium or high.
- **Names** this file gives to things that do not exist yet (modules, functions, an option, a meta key, tests, a
  tool) are working names until the build's review.
- **The user's decisions** are quoted with their date.

## 2. The decision

- 2026-12-08, after the spike's four gates and its shared runs: "Worth a build plan". The option read: "A plan for
  a GPU worker gets written next (a plan only, nothing built). By these numbers it would carry gate 3's kernel; the
  pair test on the card adds nothing with several workers on this card." So: `_evaluate` on the card; the screen
  (`_line_ok`) stays on the CPU.
- 2026-12-08, when to build: "Specification only". The option read: "A specification in docs (decided, not built),
  built when the line-volume decisions land (the design agent's recommendation). Effort low. No code to keep in
  step meanwhile; the gain stays an estimate until then."
- 2026-12-08, the library: "numba-cuda-mlir (Recommended)"; the question added that the build's first step looks
  up the library's state on that day and stops with a report if it has changed.
- 2026-12-08, how the count reaches the card: "Count path only (Recommended)": one keyword handed down from the
  country count to the line evaluation; searches, the web worker and the tools cannot reach the card. (The
  plan the user approved the same day has one tool that does, by calling the card's module itself: the compare
  tool of section 6. This file reads the answer as about the tools that go through a search.)
- 2026-12-08, a card that fails mid-run. The question: "what happens when the card fails in the middle of a
  country run (a driver reset, the card's memory full, a launch over its time limit)? In every option a failed
  self-check is different: wrong results never fall back silently, the run refuses the card." The answer: "Fall
  back to the CPU (Recommended)": the part is counted on the CPU, that worker stays on the CPU for the rest of
  the run, said in the log, the tile's record and the run's last line.
- 2026-12-08, NVIDIA's licence: "pyproject and docs (Recommended)": a comment beside the dependency group and a
  sentence in the docs; not `NOTICE`, not the About page.
- 2026-12-08, an audit of the group in the CI: "No audit of the group (Recommended)".

## 3. What it buys, and the path to it

| Step | Seconds or gain | Status |
| --- | --- | --- |
| A heavy tile alone on 24 threads, `_evaluate` on the card | 446 → 343 s (L1), 318 → 255 s (L2): 1.30 and 1.25 times shorter | measured, on the spike's source |
| Four processes at once on the heavy L1 tile, 4 threads each, one card | 1 641-1 652 → 796-813 s a tile: 2.04 times shorter; the card 39 % busy | measured |
| A band at 8 workers; light tiles (S, M) on the card | not known | the build's gate A |
| A whole run of Slovakia (about 17.9 tile hours, about 1.7 to 2.5 h at 8 to 12 workers) | 1.25 to 1.4 times shorter: about 20 to 45 minutes of a run | estimate |

- The run's hours: 17.9 tile hours (itself an estimate: docs/performance.md, "The border recount") over 8 to 12
  workers that are busy 89 % of the run, as in the pilot's all-bands run (52.5 min for 9.33 tile hours at 12
  workers; a busier run is shorter, so 2.5 h is the cautious end). The gain: arithmetic that takes the pair
  search as about 55 % of a run's tile hours, an estimate too.
- The estimate rests on the two unmeasured rows. It can err either way: a heavy tile's CPU seconds fell 2.7 times
  with the card (6 943 → 2 582), and an all-bands run is the work of 24 busy cores, so freed cores may give more
  than the tile seconds show; or the card fills and gives less.
- The gain is bound by this card's double-precision speed (1/64 of its single precision). Another card means
  measuring again; a card of another maker cannot run this library.

**What it costs to keep:**

| What | Upkeep |
| --- | --- |
| A second copy of `_evaluate`'s walk | Every change of `_evaluate` is made twice, and the card's copy is proven again on a PC with the card (gate 1). The CI has no card: there only the walk's logic is checked |
| numba-cuda-mlir, pinned to one version | An upgrade means the proof again. It has no switch for fused multiply-add (upstream issue NVIDIA/numba-cuda-mlir#486), so every multiply-add is written by hand. NVIDIA's runtime wheels come under NVIDIA's own licence |
| The rule for which worker uses the card, the card's memory a worker, the launch length | Constants measured on one PC and one card |
| One more path in the count | A fallback and its tests; a key in a tile's record |

## 4. Behaviour

**What changes.** `country run <id> --evaluator card` counts with `_evaluate`'s walk on the card in the workers the
rule of section 12 (B4) names. Each such worker checks the card at its start (the package imports, a device is
found, its free memory is enough, the kernel compiles, a self-check of every branch of the walk against
`_evaluate` gives equal bits). During a tile, each call of the line evaluation goes to the card or is declined to
the CPU: a call too small to be worth a launch (the size from gate A), a grid or an option the card's kernel has
no proof for (a grid that is not two-dimensional float32 or float64, a surface of another type than the grid, a
sag row of over 64 fractions, a ladder of over 8 zones).

**A card that fails mid-run** (a driver reset, the card's memory full, a launch over its limit): the part is
counted on the CPU and the process stays on the CPU, said in the worker's log, in the tile's record and in the
run's last line. The caller's arrays are untouched until the card's result is complete (`_evaluate` relies on
fresh zeros for a line of fewer than two steps), so the CPU starts from what it would have had.

**A failed self-check** refuses the card (the question's words, which the user's answer stands under: "wrong
results never fall back silently, the run refuses the card"). This file's reading, not yet the user's: the run
stops before it counts a tile, with the difference named; a worker started again in the middle of a run whose
self-check fails stops the run the same way. The other reading is in section 12.

**Screens:** none. The texts are the option's help, the worker's log lines and the run's last line.

**What must not change.**
- Every tile's arrays: a card-counted tile equals a CPU-counted tile of the same commit, array by array. So
  `country.config_hash` and `countcube.VERSION` stay, and tiles counted either way share a cube.
- `_evaluate`, `helpers.evaluate_line` and every other kernel: untouched. The regression set's checksums and the
  truth check are not in play.
- A search, the web worker's estimate, `search._reach_mask` and the existing tools: they never reach the card.
  The one tool that does is the new compare tool, which calls `cardeval` itself, not through a search. The web
  process imports nothing new.
- Without `--evaluator card` (the default is `cpu`) nothing imports the library and no behaviour differs. Without
  the dependency group, `--evaluator card` ends with "needs numba-cuda-mlir: uv sync --group gpu" and exit code 2
  (the pattern of `tools/area_download.py`'s window).
- The launches stay short: the card also draws the desktop, and Windows resets a display driver that does not
  answer for 2 s. The spike's kernel sized a launch for 0.12 s and cut the size to a quarter after one over
  0.5 s (its code's constants; they are working values). That a launch over its limit is a failure of the card
  is in the question the user answered (section 2); the limit's value is not: 1.0 s is this file's working
  value, and under sharing a launch's wall holds the wait for the other workers (0.83 s at four). The three
  values are picked from gate A's launch walls (section 12).

## 5. Data

Stored data: **none**. A tile's meta gains one optional key `evaluator`: which path counted it, the library's
version, the lines counted on the card and on the CPU, a fallback's reason, the device's name and its driver. A
tile without the key was counted on the CPU. Nothing built from the tiles takes the key (the cube, `cube.json`,
`country.json`, the status texts, the web's answers), as with the tiles' `identity`
(`tests/test_country.py::test_no_record_leaves_the_tiles`). That test's country is counted on the CPU, so its
tiles have no such key: a test of its own counts a tile with a fake evaluator, finds the key in the tile and in
nothing built from it. The manifest does not change. The names are `evaluator`, not "engine":
`countcube.ENGINE` is the counter's own switch.

## 6. Interfaces

- **The hook.** A keyword `evaluator=None`, last in each signature, on `country.TileWork.count`,
  `search.count_tile`, `search._pair_search` (an evaluator without a sink raises `ValueError`: only the count
  mode may carry one), `linesearch.find_valid_lines`, `_sink_lines`, `evaluate_lines` and `_evaluated`. In
  `_evaluated` the existing `_evaluate(...)` call stays as it is written, under "the evaluator is None, or it
  declined": the evaluator gets the caller's grid objects,
  `_evaluate`'s arguments and the three output arrays, returns True when it filled them and False to decline, and
  never raises for a fault of the card.
- **The choice's way.** `country run --evaluator cpu|card` → `run` → `_run` → `_run_workers` → `_worker_process`,
  which gives a card worker `--evaluator card` among its arguments (the restart of a dead worker too) → `worker` →
  `TileWork`, which builds the evaluator once after the start check. The run's parent makes its own start check
  in a short child process, so it holds nothing on the card. With `--processes 0` the run counts in its own
  process: that process is then the card's one user and makes the start check itself. No environment variable
  carries the choice.
- **Two modules.**
  - `cardeval.py`: plain Python, importable on every machine, no import of the library at its top. It holds the
    walk's source once, as a factory that takes the multiply, the add and the rint to use; the grids on the card
    (one upload per grid object, by a weak reference, only for a grid that is not writeable); the buffers; the
    launches and their budget; the start check; the fallback; the tile's counters for its meta.
  - `cardkernels.py`: imports the library at its top and holds only the thin card kernel around the walk, a
    module-level function. `cardeval` imports the module (`import cardkernels`, never `from cardkernels import`:
    the guard test of section 8 refuses a kernel under a second name) and only when the card is asked for.
  - Not carried from the spike's `gpu_eval.py`: its timers and environment switches; its compare mode (the
    tool's now); a kernel made by a function at import; raising on an input it has no proof for (it declines);
    the sag table uploaded at every call (once per table); eight ladder columns moved where the ladder has two
    (the ladder's own width); buffers reused without a mark (section 8).
- **`linesearch._line_setup`**: one new CPU kernel beside `_evaluate`, parallel, written as the three parallel
  kernels are (`.claude/rules/line-test.md`: its indices from `_fetch_add`, its lanes as the last argument): a
  line's anchors, steps, length, the sag table's indices and weights, and the zone steps, with `_evaluate`'s own
  expressions and the existing `_interp` and `_zone_steps`. `log` and `hypot` differ in the last bit on the card,
  and they are per line, not per pixel. Its one caller is a plain function `linesearch.line_setup` beside it,
  which makes the arrays and calls the kernel with `_lanes()` last; `cardeval`, `country._warm_up` and the tests
  call that function. Its grain is a constant of its own (`SETUP_GRAIN`; `EVAL_GRAIN`'s value to start with).
- **`tools/card_compare.py`**: `tiles` compares two tile files array by array (`countcube.load_tile`); `lines`
  runs the CPU's kernel and the card on the same input into separate arrays and compares every value by its 64
  bits, with a negative control (the walk built with plain multiply and add must show differences).
- **The dependency.** A group `gpu` in `pyproject.toml`: `numba-cuda-mlir[cu13]` pinned exactly, with the comment
  the other groups carry (what uses it, the `uv sync --group gpu` line, "not installed by a plain `uv sync` nor in
  the image") and the licences: numba-cuda-mlir and the `cuda-*` packages Apache-2.0, the `nvidia-*` runtime
  wheels under NVIDIA's own licence, free of charge. The same sentence in docs/highline-layer.md. No change of the
  CI or the image.

## 7. Files and pairs

- **New:** `cardeval.py`, `cardkernels.py`, `tools/card_compare.py`, `tests/test_card_twin.py` (no card needed),
  `tests/test_card_device.py` (the card), the tool's test.
- **Changed:** `linesearch.py`, `search.py`, `country.py`, `pyproject.toml`, `uv.lock`,
  `tests/test_same_lines.py`, `tests/test_units.py`, `tests/test_count_mode.py`, `tests/test_country.py`,
  `docs/highline-layer.md` (the option), `country.py`'s docstring, docs/performance.md, docs/roadmap.md (S-50 and
  the libraries table), docs/code-map/, `.claude/rules/line-test.md` and `country-layer.md` (one bullet each).
- **Must stay in step afterwards** (the bullets the two rules get):
  - `linesearch._evaluate` and `cardeval`'s walk: the same operations in the same order; a change of one is a
    change of both, and gate 1 again.
  - `_evaluate`'s per-line set-up and `linesearch._line_setup`.
  - The pinned library version and gate 1's result: a new version is proven before it is pinned.
  - `country run`'s options, docs/highline-layer.md and `country.py`'s docstring.

## 8. Tests

What the existing tests do when they meet the new modules (read on 2026-12-08, not run):
- `tests/test_same_lines.py::test_every_kernel_of_a_search_is_guarded` finds kernels by their decorators (its
  pattern matches `cuda.jit`) and imports every kernel module it does not exempt. `cardkernels` joins
  `NOT_A_SEARCHS` beside `countkernels` (a count's kernel, never a search's), so it is never imported there;
  `linesearch._line_setup` joins `KERNELS`. A kernel defined inside a function fails this test: the card's kernel
  is a module-level function of `cardkernels`.
  The same test refuses a kernel taken by `from ... import`, in any module and inside a function too.
- `tests/test_public.py::test_numba_warm_up` needs no change: no search calls `_line_setup`. `country._warm_up`
  calls it once. The card's kernel compiles in each worker (0.5 to 0.6 s, and the library caches nothing: the
  spike's gate 3 report).
- `tests/test_units.py::test_the_parallel_kernels_deal_from_the_counter` holds for `_evaluate` (the call's text
  stays) and gains `_line_setup` among its kernels, with `found.shape[0]` and `SETUP_GRAIN`. The test reads the
  kernel's source, so `_line_setup` has the three kernels' exact shape: the decorator
  `njit(parallel=True, cache=True)`; the pairs in a parameter named `found`; the last parameter `threads`, used
  once, for `lanes`; `claimed` named twice; one `prange(lanes)` whose body is `while True:` of three statements
  (the ask of `_fetch_add`, the break, the walk of the grain). It looks for the kernel's calls in
  `linesearch.py`'s own source and wants at least one, each without keywords and ending with `_lanes()`: that is
  `linesearch.line_setup`'s call.
- `_line_setup` also joins `test_kernels_independent_of_threads` and `test_the_schedule_gives_every_index_once`
  of `tests/test_units.py`, as the rule asks of a parallel kernel.

New, without a card (they run in the CI):
- The walk's one source built with numba's `njit` inside the test (never as a module attribute) with plain
  multiply, add and `np.rint`, fed by `_line_setup`, compared with `_evaluate` bit for bit on synthetic grids of
  every branch: both models, with and without a surface, ladders of 0, 1, 2 and 8 zones, an end zone and a lift,
  float32 and float64, NaN in the grid, lines of fewer than two steps.
- A source check of the walk: no float product feeds an add or a subtract outside the rounded operations. Its
  list of exceptions starts empty (section 14 has none). This is the one mistake that compiles, runs and gives
  wrong last bits only on a card.
- `cardeval` imports with the package absent; a fake evaluator that calls `_evaluate` and one that declines both
  give today's parts; a fault injected in the middle of a call leaves the caller's arrays as they were and the
  part equal, and is said in the three places the user named: the worker's log, the tile's `evaluator` key, the
  run's last line; `--evaluator card` without the group prints the install line and returns 2.

New, with a card (one module, one skip elsewhere: docs/agent-workflow.md counts skips):
- The synthetic branches on the card against `_evaluate`, by bits; a marker left in a row the kernel should have
  written is found (the buffers on the card are reused: column 5 is marked before the launches and checked after).

## 9. Acceptance

- **Gate 1:** `tools/card_compare.py lines` on the final kernel: 0 differing bits on every line of Slovakia's two
  heaviest tiles (L1 E-350000_N-1190000, L2 E-360000_N-1200000) and on each branch the bands of the next count
  take; the negative control shows differences. `tools/card_compare.py tiles`: every array equal on
  `countries/sk-sulov`'s four bands and on both heavy tiles, against CPU runs of the same commit on the same day.
- **Gate A:** the measurement of section 10, reported; the user's bar asked on its numbers.
- **Gate 3:** a fault injected mid-run ends with equal tiles and the fallback said in the worker's log, the
  tile's record and the run's last line; the full pytest without the
  group (one more skip) and with it on the PC with the card; the full regression set, every checksum as it was (a
  dependency change); the new tests in a Linux container.
- **The lock:** no existing pin of `uv.lock` moved: every old `[[package]]` block equal, and
  `uv export --frozen --no-dev` byte for byte as before.

## 10. Waves

By docs/agent-workflow.md: a contract, a brief per worker, a scope reviewer and a code reviewer before the merge;
the session queues every timed run. Scratch data as the spike's: a scratch copy of the country, the cache by a
junction, the user's `countries/` read only.

| Stage | What | Who | Effort |
| --- | --- | --- | --- |
| 0. The start | What changed since this file, the library's state, the lock; a report and the user's word | session | low |
| 1. The kernel | The two modules, `_line_setup`, the hook's keyword, the tests of section 8, the tool | workers a, b, c | medium |
| Gate 1 | Section 9; a code reviewer reads the comparison before its verdict counts | session | low |
| Gate A | A real `country run` on the scratch copy, CPU against card on the same day | session | low |
| 2. The run | `--evaluator`, the worker rule the user picked, the start check, the fallback, the `evaluator` key | workers a, b | medium |
| 3. The record | Gate A's numbers, the two rules' bullets, S-50's line, the libraries table | one worker | low |
| Gate 3 | Section 9, the reviews, then `main` on the user's word: one squash commit, stored data "none" | session | medium |

- **All of it:** effort medium to high; stages 0 and 1 with gates 1 and A alone: medium.
- **Stage 0.** `_evaluate` and the count path against `main` 3b6790a6: a changed `_evaluate` is followed by the
  walk, statement by statement, as section 14 lists them. The library's newest release and its issue #486; the
  docs of the version that gets installed; `uv lock` with the group in a scratch copy (**stop rule:** a pin moved,
  or a platform of the lock does not resolve); the tests with deprecation warnings visible; the licences read
  again.
- **Stage 1.** Worker a: the two modules, their tests, `tests/test_same_lines.py`. Worker b: `linesearch.py`,
  `search.py`, `country.py` (the keyword from `TileWork.count` down), their tests. Worker c: the tool and its
  test. For the measurement only: a switch read once at a worker's start that makes the first N slots card users.
- **Gate 1** takes about 30 min of the heavy lane (estimate).
- **Gate A**, in the exclusive lane, about 1.5 to 3 h (estimate):
  - M1: bands L1 and L2, the 16 heaviest tiles at 8 workers (that `--max-tiles` starts the heaviest first is
    checked in stage 1), card users stepped 2, 4, 8. **Stop rule:** a launch over 1.0 s of wall, or the card's
    memory over 14 000 MiB.
  - M2: S and M, 200 tiles each; it also sets the smallest call worth a launch.
  - M3: a worker's memory with the card's context loaded (`country.WORKER_BASE`).
  - The whole run's gain from these samples is arithmetic (each band's gain weighted by its tile hours of the
    last count), marked as an estimate.
- **Stage 2.** Worker a: `country.py`, its tests, the option's docs; the measurement's switch removed. Worker b:
  docs/code-map/.
- **Stage 3.** Gate A's numbers into docs/performance.md, step by step; the libraries table is docs/roadmap.md's,
  "Stage 4".

## 11. Risks and rollout

- **The proof is of a source, not of an idea.** The spike's zeros hold for the spike's kernel. Writing the walk
  once for two compilers is new: if it does not compile for both, the worker stops and reports; the fallback is
  two sources, the card tests and the source check.
- **The line-volume rules may change `_evaluate`** before the next count. That is why this is a specification:
  stage 0 reads the difference first.
- **Branches the real tiles do not take.** Both heavy tiles take one branch (the sag model with its table,
  float32 grids, a surface, a ladder of two zones, end zone 5 m, lift 2 m). The other branches are equal in
  synthetic tests only; gate 1 lists the branches each band of the next count takes.
- **The card's memory.** About 1 GB a process beside the desktop's 5.5 to 5.9 GB (measured; that it was with
  four processes at once is from the spike's private reports): on 16 GB eight users would be at the bound and
  twelve over it (an estimate). The
  desktop's share moves during a run. `country.worker_count` knows nothing of the card today.
- **The desktop.** Four processes sharing gave a longest launch of 0.83 s of wall against the display's 2 s.
  Gate A records every launch's wall; whether the desktop stutters only the person at it can see.
- **A young library** (0.6.1), without a Windows section in its docs; the pin and stage 0 are the answer.
- **Not covered:** Linux (the worker path is tested there on synthetic data only), another card, the public
  server (it never counts countries and has no card).
- **Rollout:** nothing reaches the server. On the counting PC: `uv sync --group gpu`, then `country run <id>
  --evaluator card` when the user starts a count.

## 12. Needs the user's word

- **Whether and when the build starts** (the user's "Specification only", section 2): after the line-volume
  decisions, on the user's word.
- **B4. Which workers use the card**, asked at gate A with M1's numbers:

  | Option | Buys | Upkeep | Effort |
  | --- | --- | --- | --- |
  | a. The first N slots, N from the card's free memory at the start (the recommendation before the numbers) | Sharing as measured, within the card's memory | A heavy tile reaches a card worker only by chance; the desktop's share of the memory moves | low |
  | b. All workers | The least code | At 8 at the memory bound, at 12 over it | low |
  | c. Heavy tiles only | The card where a tile gains for certain (1.25 to 1.30 times alone) | Light tiles gain nothing; every worker that took a heavy tile keeps its 1 GB | low |
  | d. One dedicated worker that takes the heavy tiles | The simplest picture of the card's use | A claim rule in the manifest (stored data: automatic migration); the card idle most of the run | medium |

- **The bar**, asked at gate A: which measured gain of a band makes stages 2 and 3 worth their upkeep. Below it
  the build stops; the branch is kept or dropped on the user's word.
- **B8. Gate A's size**, asked when gate A is queued: the samples M1 to M3 (the recommendation; 1.5 to 3 h of the
  exclusive lane, estimate), or also a pair of whole all-bands runs, CPU and card (the run's gain measured, not
  estimated; about 3.5 to 5 h more, estimate).
- **The limits, picked from gate A's numbers** (measure before a rule): the smallest call worth a launch (from
  M2); the launch's aim, the wall that cuts its size and the wall that counts as a failure of the card (from the
  launch walls at each number of card users; working values 0.12 s, 0.5 s and 1.0 s); what M3 changes
  (`country.WORKER_BASE` for a card worker, and whether `country.worker_count` gets a term for the card's memory).
  M1's stop at 1.0 s is the measurement's own safety, half of the display's 2 s: the failure limit is picked at
  or under it, and a number of card users that reaches the stop is too many for this card.
- **A failed self-check**, asked before stage 2:

  | Option | Buys | Upkeep | Effort |
  | --- | --- | --- | --- |
  | a. The run stops, at its start or when a restarted worker fails the check (the recommendation; this file's reading) | Wrong bits get a person's look before any tile is counted with that card | A run can stop in its middle; the tiles done stay, the rest is pending for the next start | low |
  | b. The run goes on without the card, said in the log and the run's last line | The run finishes | A card that gives wrong bits is easy to overlook | low |

- **One copy fewer.** `_evaluate` could call `_line_setup` itself. Not specified: it changes the line test's
  source, which brings the truth check and every checksum in. Only on the user's word.

## 13. Evaluated and not specified

- **The screen (`_line_ok`) on the card:** equal decisions on 4.33 bn pairs, but with four workers sharing the
  card no gain over `_evaluate` alone (1.95 against 2.04 times); the user's decision of section 2 leaves it out.
- **Float32 on the card:** not result-preserving (about 2 % of a heavy tile's rows get another count).
- **`_covered_pixels` on the card:** 2 % of a heavy tile; not measured.
- **Other libraries** (the libraries-first rule; the user's pick is numba-cuda-mlir): CUDA C through NVIDIA's
  `cuda.core` with fused multiply-add switched off by a compiler option (not tried; a second language for the
  line test's copy); CuPy's `RawKernel` (no wheels for Python 3.15: the spike's gate 2, 2026-12-07); PyOpenCL
  (not tied to one maker; nothing measured); numba-cuda 0.30.4 (compiled no kernel with the lock's NumPy 2.5.4).

## 14. The walk on the card, statement by statement

What the spike's kernel did to `_evaluate`'s loop body (one thread of the card per line, the pixels in
`_evaluate`'s order), so that it gave the CPU's bits on 548 M lines. `mul` and `add` are the library's rounded
operations (`libdevice.dmul_rn`, `dadd_rn`).

| `_evaluate` | On the card |
| --- | --- |
| The line's length (`np.hypot(...) * res`), `math.log(length)`, the table's indices and weights (`_interp`), the zone steps (`_zone_steps`) | Computed on the CPU per line and uploaded (`_line_setup`) |
| The blend of the sag row: four products of two weights and a table value, summed | Every product by `mul`, the sums by `add`, in `_evaluate`'s order of the four terms; into a local array on the card, so no row is uploaded per line |
| The sag limit `e1 + (e2 - e1) * t - sagged - fall_zone` | `add(e1, mul(e2 - e1, t)) - sagged - fall_zone` |
| The formula limit `emin - SLOPE * m * length - LEASH_FALL` | `add(emin, -mul(SLOPE * m, length)) - LEASH_FALL` |
| `_interp_forward`'s two `slope * (x - xp) + fp` | `add(mul(slope, x - xp), fp)`, in a card copy of the function |
| `np.rint` of a pixel's offset | `libdevice.rint` |
| `min(e1, e2)` and `min(t, 1 - t)` of floats | Written out as numba's rule (`b if b < a else a`): the built-in differs on NaN and on signed zeros |
| The grid's values (float32 or float64) | Read on the card and widened to float64 (exact) |
| Every other add, subtract, multiply and divide | Left as written: no product feeds an add or a subtract there, so nothing can be fused |
| `out` starts as zeros; a line of fewer than two steps writes only its column 5 and the margins' infinity | The zeros written explicitly: the card's buffers are reused, never zeroed |

A subtract `x - y * z` is `add(x, -mul(y, z))`. A multiply-add left as written compiles, runs and differs in the
last bit of some lines: only the bit comparison and the source check of section 8 find it.
