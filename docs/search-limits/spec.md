# Search limits: the implementation specification

2026-12-03. The specification of what the search-limits task decided and had not built then: six builds that make a
search on the public site cheaper (a refused request costs seconds instead of minutes, work done twice is done
once, idle cores are put to work, files leave the work folder sooner, the result's sectors take half the
memory), so that the limits can be asked again with new numbers. The bar: "complete enough that a later
session's agents implement it without new decisions"; where a decision is still missing it is listed in section
8, never hidden. All six builds are in `main` since; what each measured is in docs/performance.md.

## 1. How to read it

| Section | Covers |
|---|---|
| 2 | where the task stands, the user's words, the reference cases, what "not slower" means |
| 3 | the four goal cases, each with its path step by step |
| 4 | every solution in one table |
| 5 | the six builds, each under the eleven headings below, and a seventh (5.7, 2026-12-11) |
| 6 | the order of building: waves, who owns which file |
| 7 | rollout: into `main`, the deploy, the measurement after it |
| 8 | what the user decided at gate 3, and what still needs their word |
| 9 | what was evaluated and is not specified, and what is parked |
| 10 | what was found on the way |

Every build has eleven headings, in this order: 1 Decision (the user's words); 2 Behaviour (what changes, what
must not); 3 Data (the stored-data decision, "automatic migration" or "none"); 4 Interfaces; 5 Files and pairs
(the "must stay in step" pairs of `.claude/rules/<area>.md`, by their words); 6 Texts a user reads; 7 Tests;
8 Acceptance; 9 Waves; 10 Risks and rollout; 11 Needs the user's word.

**Sources and how they are named.** The task's study (2026-11-28 to 2026-12-03) is not in the repository. Its
candidates keep their ids: E1 (a cheaper estimate), C1 (per-anchor work once), C2 (step 1 following the area), C5
(the pair search's idle cores), C8 (the sectors' clustering without its full distance table), C6 (the access
mark on more cores), C9 (step 1 on more cores). Each was evaluated with a prototype on a branch that is never
merged (C8 with scripts outside the repository); the prototypes are the builds' starting material, not their
code. Names this file gives to things that do not exist yet (error codes, a funnel step, a metric, a parameter,
tests) are working names until the build's review.

**Numbers.** Every number here was measured on the development PC (Windows, 7 threads on 7 cores unless said).
"Measured" means the test lock's exclusive lane on 2026-12-02; a run that the pass itself recorded as disturbed
(the PC in use beside it) is called so where it is used. "Indicative" means the shared or heavy lane beside
other work on 2026-11-30 or 2026-12-01: good for a factor of several, not for a few per cent. "Estimate" marks
arithmetic on measured numbers. No number of the public site's server is in this file: what a build gains there
is measured on the server after its deploy (section 7). Effort is Claude effort: low, medium or high.

**The user's decisions** are quoted verbatim with their date. The gates: gate 1 (2026-11-29 and 30: which limits
rise by a setting, which candidates are evaluated), gate 2 (2026-12-02 and 03: which candidates are specified),
gate 3 (2026-12-03: this specification's open questions, answered; section 8).

## 2. Where the task stands

### In `main` already (2026-12-02)
`anchors_max` 6 million and `area_km2_max` 100 km², the limit `box_mpx_max` (190 Mpx), the worker's shared memory
budget, and the direct I/O unit of the deploy scripts: docs/performance.md, "The public site's `anchors_max`",
"The public site's `area_km2_max`", "The public site's `box_mpx_max`" and "The worker's shared memory budget";
docs/roadmap.md, "The public site's search limits".
2026-12-11: a seventh build, the access mark weighing its blocks in files where its grid is made at once (5.7),
built after the six (the user, 2026-12-09: "Build it"); its deploy and the server's measurement come before the
budget's two values (8.2, O6; answered 2026-12-13).

### The user's words every build is held to
- 2026-11-28, on what the plan may trade: "Uneven compute slots, Longer searches, search can be longer, but not
  slower - do not slow down algorithm." "Changed results" was offered and not picked: every result stays byte for
  byte.
- 2026-11-28, the goal cases: "A larger area at 1 m, Longer lines, More lines kept, A long coast in a wide box".
- 2026-11-28, the longest search: "Up to 2 hours, as now".
- 2026-12-03 (gate 2), which candidates are specified: "E1: estimate stops early, C1: defer, C2's by-product"
  and "C5: pair search, C6: access mark, C9: step 1"; runs of the prototypes on the server: "After the builds
  (Recommended)" (its option: "No prototype goes to the server. Each change is measured there once its real code
  is deployed, with a search before and after.").
- 2026-12-03 (gate 2): C5 "Own schedule (Recommended)"; E1's sentence "More than N: stopped there"; the scope
  "One spec, less work first (Recommended)" (its option: "One specification now. Order of merging: E1 with C1
  (one build), C2's by-product, then C5, C6, C9; agents build in parallel where the files allow. After C2's
  by-product is deployed, the box limit's and the budget's values are asked again. You can stop after any
  build.").
- 2026-12-03 (gate 3), a sixth build and its place: "Aim higher, specify C8", "Own in-place kernel", "After C5
  (Recommended)" (its option: "C5's build measures the memory a line takes again; C8 follows, and then
  `lines_max` is asked with both numbers and your phone test. C6 and C9 come after."). So the order of merging
  is: E1 with C1, C2's by-product, C5, C8, C6, C9.
- 2026-12-03 (gate 3), how "not slower" is proved: "Medians; noise passes (Recommended)" (below); the deploys:
  "One at a time (Recommended)"; a build slower on the server: "Ask me each time"; two searches at once:
  "Measure here; it gates"; the rules' new sentences: "Cut older text". Each is quoted in full where it applies.

### The reference cases
All three are the web form's Basic search with the goal "best" (lines of 30 to 300 m, the sag model, the square
rule at 5 m, the access mark), planned and run as the public worker's compute phase plans and runs it (the
public limits, a compute slot's budget, the 2 % sample, 7 threads). Their case files and the runner are the
task's, outside the repository; a build gets them from the planner.

| Case | What it is | Grid | Kept lines | Unchanged code, s (measured) | CSV sha256 starts |
|---|---|---|---:|---:|---|
| the steep square | a steep 50 km² square, 4 tiles | 59 Mpx | 799 408 | 159.7 to 162.5 (one more run with the PC in use: 167.1) | `64bd6a05` |
| the coast | the coast of Gozo, a thin area in a wide box, 6 tiles | 126 Mpx | 150 986 | 84.3 to 90.3 | `dfe5bbfd` |
| the circle | a 1 km circle, one grid | 6.8 Mpx | 1 889 | 10.0 to 10.2 | `6e6cebd5` |

Two refused requests were measured too (indicative): the steep square with the goal "everything", and with lines
up to 2000 m.

### What "not slower" means here
The user's rule is that no change may make the same search slower. Equal runs of unchanged code differed on the
measuring day by 6.0 s on the coast (84.3 to 90.3 s, 7 %) and by 2.8 s on the steep square (159.7 to 162.5 s,
1.7 %; 7.4 s with the one run beside which the PC was in use). The measure is the user's (2026-12-03): "Medians;
noise passes (Recommended)": "Each case runs at least two pairs (three where a gain under 10 % is claimed) in
the exclusive lane, both orders, one day. The build passes when the median with the change is not above the
median without it, or the difference is smaller than that day's spread between unchanged runs, which is then
reported as "no change", never as a gain." Applied by every build, in these words:
1. the three cases, each as at least two pairs (without the change, with it; three pairs where a gain under 10 %
   is claimed), in the exclusive lane, in both orders, on one day, with a warm numba cache;
2. the comparison is made for the whole search and for every stage the change touches (the user, 2026-12-03:
   "Whole search and stages": "A build must also show that no stage it touches got slower by the same
   measure.");
3. **pass:** the median with the change is not above the median without it;
4. **pass, reported as "no change":** the medians differ, either way, by less than that day's spread between the
   unchanged runs of the case (a gain inside the spread is not claimed, a loss inside it does not fail);
5. **fail:** the median with the change is above the median without it by the spread or more.
The spread of a day is the largest less the smallest of that case's unchanged runs of the day. The user
(2026-12-03): "Three runs, disturbed out (Recommended)": "At least three unchanged runs of a case on the
measuring day; a run known to be disturbed is left out of the spread and named in the report." (The pairs' own
unchanged runs count. On the measuring day that makes the steep square's spread 2.8 s, the run beside which the
PC was in use left out; it would be 7.4 s with it.)

What the exclusive pass of 2026-12-02 was, against this measure. No candidate had the pairs the measure asks on
all three cases; every build runs its own:

| Candidate | What the pass ran | Against the measure |
|---|---|---|
| E1 | nothing | no measured pair at all (its numbers are indicative) |
| C1 | the steep square: three pairs, the unchanged run first each time, all three disturbed in part; the coast and the circle: one pair each | the stage it removes is gone in every run; no whole-search verdict |
| C2's by-product | the coast: three pairs, alternating; nothing else | medians 88.7 and 87.6 s: "no change" |
| C5 | the steep square: two pairs, one order, the second disturbed; the coast and the circle: two pairs each, one order; under workqueue each variant once | a gain on the steep square beyond the spread in both pairs; "no change" on the coast; the orders and a third pair are owed |
| C6 | per case two or three unchanged runs and each variant once | no pairs: one run a variant |
| C9 | step 1 alone: two sets in both orders on two cases, and its one-thread path in both orders; the coast: two pairs in both orders; the circle: two each; the steep square: one pair | the coast as the measure asks; the rest owed |

### Two searches at once
Every number above is of a search computing alone. The public worker may compute several at once, each with the
worker's full thread count, and the builds that put idle cores to work (C5, C6, C9) could then take cores from a
neighbour. Nobody measured that. The user (2026-12-03): "Measure here; it gates" (its option: "Two searches at
once in a 7-core Linux container on this PC, before and after, in the exclusive lane: after C5 is built, and
again for C6 and for C9. A build that makes the neighbour's search slower beyond the spread does not go into
`main` without your word. Costs exclusive time on this PC per build."). So each of those three builds has this
acceptance point:
- in the repository's Docker image, one container limited to 7 CPUs, two searches started together, each with 7
  threads, once on the code before the build and once with it, in the exclusive lane;
- each of the two searches is read with the measure above (pairs, both orders, one day, the medians, that day's
  spread between the unchanged two-at-once runs);
- "slower beyond the spread" is that measure's fail for either of the two searches; such a build does not go
  into `main` without the user's word, and its report says so in its first lines.
Which two searches: the steep square beside the coast (the user, 2026-12-03: "Steep beside coast
(Recommended)"): the pairs of one beside the access stage and step 1 of the other.

## 3. The four goal cases

The user's goal cases (2026-11-28): "A larger area at 1 m, Longer lines, More lines kept, A long coast in a wide
box". No build raises a limit by itself: a limit is a setting, and each raise is the user's word with a
measurement on the server after the builds. What the builds change is what a raise costs. "M" = measured, "I" =
indicative, "E" = estimate; all on the development PC. Where a path says when a limit is asked again and the
user has not said so, it is marked "proposal".

### 3.1 A larger area at 1 m (`area_km2_max`, 100 km² since 2026-11-30; 200 km² since 2026-12-14)
Answered on 2026-12-14: the user raised `area_km2_max` to 200 km² ("200 km² (Recommended)") after areas of 100 to
200 km² were measured on the development PC (docs/performance.md, "The public site's `area_km2_max`"). The text
below is the specification of 2026-12-03.

What holds it: the time of a search on steep ground, and the cost of a request that is refused only at the
estimate, after minutes (docs/performance.md, "The public site's `area_km2_max`", "What it costs"). The path, on
the steep 50 km² square:

| Step | The accepted search | The same request when it is refused | Kind |
|---|---|---|---|
| 0. Before | 159.7 to 162.5 s | 174 s (the goal "everything") and 435 s (lines up to 2000 m), both already with the sample's directions asked once; unchanged code is slower than that (199 s and 463 s in runs of a slower chain) | M; I |
| 1. E1 with C1 | the estimate's anchors stage 7.30 → 0.57 s, about 7 s (C1); the estimate's pass 32.1 → 22.3 s (E1) | 39 s and 60 s | M; I; I |
| 2. C2's by-product | no seconds | – | M |
| 3. C5 | −12.1 % (160.6 → 141.2 s); −15.9 % under workqueue (161.2 → 135.5 s) | not measured | M |
| 4. C8 | no seconds of the search (the saving's clustering about a fifth shorter) | – | I |
| 5. C6 | one run with blocks from memory at 7 workers: 154.4 s against 159.7 to 160.5 s unchanged (−3.8 %); nothing at 2 threads | – | M, one run: owed as pairs |
| 6. C9 | −1.3 % (step 1 itself 11.5 → 8.4 s) | – | M, one pair: inside the spread |
| All of 3, 5 and 6, as gate 2 summed them | 21 s of about 161 without C6's part, 27 s with it (−13 to −17 %); step 1's gains on top | | E: the gains sit in different stages; the three were never run together. Of the sum only C5's 19 s is a gain shown beyond the spread; C9's 2 s is inside it, C6's 6 s is one run |

A steep square of 100 km² took 411.1 s with the anchors' and lines' limits lifted (M, docs/performance.md); with
steps 3, 5 and 6 about 340 to 360 s (E, from the same sum; with C5's share alone about 360 s). On the steepest ground `anchors_max` and `lines_max` stop a search
before the area does (the same section). "Up to 2 hours, as now" binds nothing at these sizes. Proposal: the
next value of `area_km2_max` is asked of the user after step 1 is deployed and a refused request is measured on
the server.

### 3.2 Longer lines (`max_length_max`, 2000 m; 3000 m since 2026-12-14)
Answered on 2026-12-14: the user raised `max_length_max` to 3000 m ("3000 m for everything") after accepted
long-line searches were measured on the development PC, in circles and in a tiled area of 100 km² (docs/performance.md,
"The public site's `max_length_max`"); none was measured on the server. The text below is the specification of
2026-12-03.

What holds it: a tile's overlap grows with the longest line (more pixels are computed per pixel of a core), the
pairs' reach grows, and a request with too many lines is refused only at the estimate.

| Step | What changes | Kind |
|---|---|---|
| 0. Before | lines up to 2000 m on the steep square: refused after 435 s (with the sample's directions already asked once; unchanged code about 463 s in a slower chain); on a 2.5 km circle after 59 s (unchanged code) | I |
| 1. E1 with C1 | the same refusals after 60 s and 23.5 s | I, one run each |
| 3. C5 | step 3 (the pairs) is shorter: on the steep square at lines up to 300 m it falls from 117 to 92 s under workqueue; its share of a long-line search was not measured here | M |
| Not measured | an accepted search with lines over 300 m, before or after any build | – |

So the path to a higher `max_length_max` is: step 1 makes its refusals cheap; step 3 shortens the accepted
searches. Proposal: one accepted long-line search is measured before the user is asked. No number is predicted
for it here.

### 3.3 More lines kept (`lines_max`, 1.5 million; 3 million since 2026-12-09)
Answered on 2026-12-09: the user raised `lines_max` to 3 million with steps 1 to 3 below measured (docs/performance.md,
"The public site's `lines_max`"); `LINE_BYTES` went from 900 to 1 000 B with it (the user's choice of 2026-12-09:
a reading in the worker's Linux shape was 979 B). The text below is the specification of 2026-12-03.

The user (2026-12-03): "Aim higher, specify C8" (its option: "The clustering change C8 ... is added to the
specification, so that a raise well beyond that point becomes possible. The phone test is still needed for the
page."). The path, in the order the user set ("C5's build measures the memory a line takes again; C8 follows,
and then `lines_max` is asked with both numbers and your phone test"):

| Step | What it gives | Kind |
|---|---|---|
| 0. Today | `search.LINE_BYTES` 900 B a line, measured when saving still wrote text files (docs/performance.md, "The memory constant"); the sectors' clustering holds 802 MB at its cap of 10 000 spots | M (2026-11-15); M |
| 1. C5's build | `LINE_BYTES` measured again with `tools/perf_slot_memory.py` (5.3, heading 8); a value above 900 B stops that build and goes to the user | – |
| 2. C8 | the clustering's table 802 → 401 MB at the cap; in the memory formula that is room for about 0.45 million more lines at 900 B a line | M; E (400 MB over 900 B) |
| 3. The user's phone test | the result page with 3 million lines on a phone | the user's |
| 4. The user's word | the next value of `lines_max`, with steps 1 and 2 measured | – |

For scale: the goal "best" on the steepest ground keeps 0.80 million lines at 50 km², 2.03 million at 100 and
2.98 million at 200 (M, docs/performance.md). The cap of 10 000 spots stays (5.4): above it the sectors come from
a sample, as today.

### 3.4 A long coast in a wide box (`box_mpx_max`, 190 Mpx; 500 Mpx since 2026-12-09; 550 Mpx since 2026-12-14)
Answered on 2026-12-09: the user raised `box_mpx_max` to 500 Mpx after the builds' measurements (docs/performance.md,
"The public site's `box_mpx_max`"); the budget's two values stayed open then (answered 2026-12-13: O6). On
2026-12-14 the user raised it to 550 Mpx ("550 Mpx (Recommended)"): the coast of the island of Malta at 1 m is a box
of 532 Mpx (the same section). The text below is the specification of 2026-12-03.

What holds it: step 1 of a tiled search computes and writes the whole box, whatever the area in it. The path, on
the coast case (126 Mpx):

| Step | Seconds | The work folder | Kind |
|---|---|---|---|
| 0. Before | 84.3 to 90.3 s | 3 151 MB after step 1 (25.0 B a pixel of the box); 3.87 GB at its largest | M |
| 1. E1 with C1 | 84.3 → 83.3 s (C1); the estimate's pass 11.2 → 10.0 s (E1) | – | M, one pair: "no change"; I |
| 2. C2's by-product | none | 1 513 MB after step 1 (12.0 B a pixel); 3.28 GB at its largest with one call at step 1's end, about 2.4 GB with each file removed after its last reader (the design the user chose) | M; M; E |
| 3. C5 | −6.0 % and −4.5 % | – | M: "no change" |
| 5. C6 | blocks at 7 workers: 102.8 → 78.4 s (−24 %); two near variants in the exclusive lane, once each: 85.5 → 64.7 s and 89.2 → 65.3 s; the process's peak 4 488 → 3 738 to 3 970 MB | – | I for the variant built; M for its neighbours |
| 6. C9 | −5.4 % and −8.9 % (step 1 itself 25 → 16.7 s) | – | M |
| All of 3, 5 and 6, as gate 2 summed them | 31 to 37 s of about 87 (−36 to −42 %) | | E: never run together. C5's 3.8 and 5.4 s of it are "no change" by section 2's measure; C6's part rests on one run a variant |

At the limit of 190 Mpx the work folder holds about 2.5 GB less from the end of step 1 (E: 13 B times 190 Mpx).
After step 2 is deployed and measured on the server, the user is asked again for `box_mpx_max` and for the
budget's values (the user's words of 2026-12-03). What stays in the way of a much wider box: step 1 still follows
the box (section 9, C2 as first briefed), and its label array is held in memory at 4 B a pixel of the box
(docs/roadmap.md, "Step 1's label array of the whole grid").

## 4. All solutions

| Build | What | Buys (development PC) | Results | Stored data | Effort | Order |
|---|---|---|---|---|---|---|
| E1 with C1 (5.1) | the estimate's pass stops at a certain refusal, asks for its free directions once, leaves prominence and drop out; searches refused for their lines become a metric with a panel | a refused request 2.5 to 7 times sooner (I); about 4 % of a steep tiled search (M); the estimate's pass 10 to 30 % shorter (I) | equal; a stopped refusal shows a lower bound | none | medium | 1 |
| C2's by-product (5.2) | step 1's own files leave the work folder when their last reader is done | no seconds; 13 of 25 B a pixel of the box less in the work folder from the end of step 1 (M, with one call) | equal | none | low to medium | 2 |
| C5 (5.3) | a dynamic schedule in the pair search's three kernels; the square rule's reducer on its own thread | −12 to −16 % of a steep search (M); less CPU | equal, any threads, both layers | none | medium | 3 |
| C8 (5.4) | the sectors' clustering in place, without the copy of its distance table | 802 → 401 MB at 10 000 spots (M); the clustering about a fifth faster (I) | equal: the store's sector columns byte for byte | none | low to medium | 4 |
| C6 (5.5) | the access mark's blocks side by side | about −24 % of a coast search (I for the variant built; −24 and −27 % measured once each on two near variants); a steep search: one run −3.8 % | equal; the stored grid differs only outside the area | none | medium | 5 |
| C9 (5.6) | step 1's independent strips side by side | −5 to −9 % of a coast search (M); a steep one inside the spread; more CPU | equal | none | medium | 6 |

## 5. The builds

### 5.1 E1 with C1: the estimate's pass stops early, asks for its directions once, leaves prominence and drop out

**1. Decision.** Gate 2, the user (2026-12-03): "E1: estimate stops early, C1: defer, C2's by-product"; "Order of
merging: E1 with C1 (one build)". The sentence of a stopped refusal: "More than N: stopped there". Gate 3
(2026-12-03, the questions as asked are in the task's record of the user's words):
- the rounding of N: "Down, two digits (Recommended)" ("1 967 743 reads "More than 1.9 million lines". Always
  true, and as coarse as today's estimate texts.");
- when a refusal counts as stopped: "Only if work was left (Recommended)" ("The new sentence only when the
  estimate really stopped before its end. An estimate that crosses the limit with its last part ends as today:
  "About N lines (low to high) ...", the existing funnel step. At most one more part is computed before a stop.
  Existing tests stay unchanged.");
- the code: "New codes (Recommended)" ("Two new error codes for stopped refusals (line limit, memory). Low
  effort. The monitoring's count of failed searches by error then shows stopped and complete refusals as
  separate values; tests that compare the code follow.");
- the monitoring, asked again because the first option's premise was wrong (refused estimates are stored rows
  that no panel shows): "A step and a panel" ("As above, and the refused steps (complete and stopped) become a
  metric with a panel on the Searches dashboard, so you can see how many requests are refused at the estimate
  and how. Medium effort: a new metric, its tests and a dashboard panel to keep.");
- the memory variant's sentence: "Yes, as written";
- the estimate's memory check reading the last tile's pixels: "Not now, a known bug (Recommended)";
- which refusals the metric and the panel show: "All four refusal steps" ("Also the two steps of searches the
  estimate let through and the line checks refused later, after computing. The panel then shows every search
  refused for too many lines, and how late; two more series to keep.");
- the command line's sentence of a stopped refusal: "Yes, as proposed".
One build because both change the same functions (`search._estimate_tiles`, `search.sample_estimate`,
`search._pair_search`).

**2. Behaviour.** The web worker estimates a search's lines from a 2 % sample before its pairs
(`search.sample_estimate`; a tiled search tile by tile in `_estimate_tiles`, one grid in `_lines`) and refuses
when the estimate is over `REFUSE_FACTOR` (1.25) times a limit (`_estimate_check`). Three things change.
- **The sample asks for its free directions once (E1).** Today `sample_estimate` computes
  `linesearch.free_directions` of every anchor in `_open_anchors` and its own pair search computes them again
  inside `find_valid_lines`. The build computes them once and hands the three arrays (`useful`, `rings`, `slot`)
  to the sample's pair search. This holds for a tile's sample and for one grid's.
- **The pass stops as soon as the refusal is certain (E1).** The estimate is a sum over the tiles of
  count times n / k, every count only grows while a tile's sample is counted, and non-negative floats added in the
  tiles' order only grow. So once the sum of the finished tiles plus the running count of the tile in work is over
  the refusal's limit, the whole pass would be over it too. The limit it compares: `REFUSE_FACTOR` times
  `lines_max` when the plan has a line limit (that check comes first in `_estimate_check`, so its refusal wins
  whenever it passes); without a line limit, `REFUSE_FACTOR` times `lines_fitting(plan.memory, pixels)` with the
  same pixels `_estimate_check` is given; with neither, no stop. So with a line limit set, a request that only
  the memory would refuse runs its whole pass, as today: the stop decides only what the whole pass would, with
  the same reason (this bounds the gain; it is said to the user with the build's report). Without the square
  rule the running count is the lines counted. With it, the rows held in `_KeySet` count a key once per part
  (too many), so they only trigger a compaction, and only the distinct keys after it may stop the pass. The
  comparison is strict (`>`), as `_estimate_check`'s. The tiles stay in their index order (largest first and by
  density were simulated: no better).
- **When a refusal counts as stopped** (the user's "Only if work was left"). Only when the pass left work
  undone: the running estimate crossed the limit and at least one more part or tile was still to come. A pass
  that crosses the limit only with its very last part has counted everything: it ends as today, with the whole
  estimate, its interval, today's code, sentence and funnel step. So the crossing is noted when a part is
  counted and acted on when the next part of the tile arrives, or before the next tile's anchors are found; at
  most one more part is evaluated before a stop. (The prototype raised at the crossing itself, the last part
  included: that is the one place where its counting is not the design.)
- **The estimate's pass leaves prominence and drop out (C1 "defer").** `_estimate_tiles` finds each tile's
  anchors with `_anchors(..., deferred=True)`, the switch the country layer's count mode uses: with no limit on
  prominence or drop (`min_prominence`, `min_prominence_both`, `min_drop` all unset) the values are not computed;
  with one, they are computed as today. The sample counts lines and never reads the values, so its pair search
  runs without them (`find_valid_lines`' `anchor_values=None`). The tile loop computes them as today. Tiled
  searches only (one grid: section 9, parked).

What must not change:
- an accepted search, byte for byte: its lines and their order, the CSV export, `lines.arrow` row by row,
  `profiles.arrow`, the run's terrain statistics, every tile's estimate and variance (compared as `repr`), the
  arguments `_estimate_check` gets, the funnel's keys, counts and order, and every message in order;
- which requests are refused: none changes sides;
- a refusal after a whole pass keeps today's code, parameters, sentence and step;
- the place of a stop and its number never depend on the number of threads (the parts reach the counter in a
  fixed order);
- the command line, the regression set and the country layer run no estimate (`_samples`): nothing of them
  changes, by a byte or by a call.

What changes for a user: a request that is refused for its lines is refused sooner; when the pass stopped, the
refusal shows a lower bound and the sentence of heading 6. The number of a stopped refusal depends on the sizes
of the evaluated parts (`linesearch.SINK_CHUNK`, `EVAL_PART`, `SINK_PART`): a change of those changes the number
shown, never the decision. For the operator: the searches refused for too many lines are a metric with a panel,
by the step at which they were refused.

**3. Data.** Stored data: none. No table, cache layout or run file changes. `job_funnel` gets rows with one new
value of `step` for a search whose estimate stopped (heading 4); rows written before keep their meaning, nothing
is migrated. A new error code is a new value in `jobs.error_info` (and one new key among its parameters, the
words of the lower bound); rows of before are untouched. The work folder holds nothing new.

**4. Interfaces.**
- `linesearch.find_valid_lines(..., directions: Optional[tuple] = None)`: the caller's `(useful, rings, slot)`
  of `free_directions` for these anchors with this call's set-up; used in place of computing them. A `slot` whose
  length is not the anchors' raises `ValueError`. `None`: today's path, its "free directions" bar included.
- `search._open_directions(plan, data, found, sag_table)`: the three arrays, with `find_valid_lines`' set-up of
  `free_directions` (`gain`, `cap`, `offset`, the end zone's `delta`), under the Compute bar "free directions"
  (a name of `jobs.STAGE_KEYS`). `search._open_anchors` stays and returns the first of them.
- `search._pair_search(..., directions=None, no_values=False)`: `directions` passed on to `find_valid_lines`;
  `no_values` gives it `anchor_values=None` when `found.prominence is None` (a sample only).
- `search.sample_estimate(..., directions=None, stop=None)`: `stop` is `(before, limit)`, the sum of the tiles
  done and the running estimate over which the pass stops; it raises a private exception that carries the lower
  bound and closes the open progress bar first. It is raised when a part arrives after the crossing, never by
  the last part of a sample; `_estimate_tiles` tests the sum once more before each next tile.
- `search._estimate_tiles` and `search._lines` catch it, clean up as after a finished tile (the tile's
  `sample<k>` folder removed, the grids' views closed first), and raise the stopped refusal: a `SearchError`
  with one of two new codes (working names `too_many_lines_estimate_stopped` and
  `too_many_lines_memory_estimate_stopped`), whose parameters are `n` (the lower bound as a whole number),
  `more` (its words, heading 6; a working name), `max`, `limit` (the limit's words, as today) and `advice`
  (`messages.line_advice`).
- The words of the lower bound: rounded DOWN to two significant digits, in the form of `search._lines_text`
  (1 967 743 gives "1.9 million", 2 167 328 "2.1 million", 1 875 001 "1.8 million", 42 999 "42 000"), by a
  helper beside it or an argument of it; `_lines_text` itself keeps rounding to the nearest for the other texts.
- `jobs.REFUSED_STEPS` gains `refused_estimate_at_least` (a working name): `jobs._write_refusal` writes it, with
  the lower bound, for a stopped refusal, and `refused_estimate` only for a refusal after the whole pass.
  `jobs.ESTIMATE_REFUSALS` gains the two stopped codes.
- **The metric and its panel** (the user's "A step and a panel", with "All four refusal steps"). `metrics.py`
  exports the searches refused for too many lines as a counter by step (a working name:
  `findaline_line_refusals_total{step}`), with the four values of `jobs.REFUSED_STEPS` after this build:
  `refused_estimate` (the estimate refused, the whole pass), `refused_estimate_at_least` (the estimate stopped),
  and `refused_after_estimate` and `refused_lines` (the estimate let the search go on and the line checks
  refused it later, after computing). It counts the rows of `job_funnel` (searches, not the sums of their
  estimates or lines), with fixed label values and no user in them. The last two steps are written together for
  one search (`jobs._write_refusal`), so their two series count the same searches: said here for the build's
  review, the four values are the user's choice. The dashboard *Searches*
  (`deploy/monitoring/grafana/dashboards/searches.json`) gets one panel of it per day. Telegraf's input of the
  application's metrics passes every field named `findaline_*` (`deploy/monitoring/telegraf.conf`): with that
  prefix the file needs no change.

**5. Files and pairs.** `search.py`, `linesearch.py` (`find_valid_lines` only), `jobs.py`, `metrics.py`,
`locales/en.json`, `viewer/dist` (the catalogue is bundled into it: rebuilt and committed apart),
`deploy/monitoring/grafana/dashboards/searches.json`, the tests of heading 7 (`tests/test_sample_estimate.py`,
`tests/test_metrics.py`, `tests/test_monitoring.py`), docs/monitoring.md (row F19, and the Searches dashboard's
row), docs/performance.md (a section with the measurements), docs/code-map/search.md and web.md,
docs/known-bugs.md (the last tile's pixels: the user's "a known bug"), docs/line-volume/spec-search.md section 2
(one pointer to this file). The pairs, by the rules' words:
- search-pipeline.md, "The estimate before the pairs": it "refuses on a prediction, not a lower bound" and "its
  result never depends on the number of threads". The build adds: the stop decides only what the whole pass would.
  "`_open_anchors` repeats `find_valid_lines`' set-up of `free_directions`: change both together": now
  `_open_directions` holds the repeated set-up.
- line-test.md: "`search._open_anchors` ... repeats `find_valid_lines`' set-up of `free_directions` (`gain`,
  `cap`, `offset`, the rule's `delta`): the fourth place of the per-anchor limit above, changed with the three;
  `tests/test_sample_estimate.py::test_open_anchors_are_the_line_searchs` fails on a drift". The test is widened
  from the open anchors to the three arrays.
- line-test.md, "Verifying changes": "A change of the anchors (step 2), the line test (`linesearch`, ...) ... is
  also measured with the truth check". The build changes `linesearch.find_valid_lines` and when the anchors'
  values are computed: the truth check runs before and after (heading 7).
- country-layer.md: "`search._lines` and `search.count_tile` share step 2 (`_anchors`) and step 3's arguments
  (`_pair_search`), so a change of the anchors, the limits or `find_valid_lines`' arguments reaches both".
  `_anchors(deferred=)` gets a second caller; `count_tile` and its tests (`tests/test_count_mode.py`,
  `tests/test_units.py::test_prominence_and_drop_of_a_subset`) must pass unchanged. `tools/truth_study.py` wraps
  `search._anchors` with its four arguments: the signature stays.
- search-pipeline.md, the square rule's bullet: "a refused job writes only REFUSED_STEPS to `job_funnel`".
- web-app.md: "Every code of a coded error or note in the Python modules has its `error.<code>` text"
  (`tests/test_units.py::test_error_codes_in_catalogue`); "The advice of a refusal for too many lines
  (`too_many_lines*`): `messages.line_advice` ... and `advice_text` render it as `viewer/src/i18n.ts`
  `adviceText` does" (`tests/test_viewer.py::test_error_texts_match_python`).
- metrics.md: "The application's metrics (`metrics.py`: names, labels and their values, as
  `tests/test_metrics.py::CONTRACT` lists them) and their users: the dashboards *Searches*, *Use* and *Data and
  computing* ...; a metric renamed, a label changed ... changes them too"; "Label values come from small fixed
  sets" (a new code is also a new value of the failed searches' error label); "The metric names of the
  dashboards and rules follow `metrics.py` (`APP_METRICS` in `tests/test_monitoring.py`)"; "`jobs.STAGE_KEYS` are
  the names of the Compute bars of steps 2 and 3" (`tests/test_metrics.py::test_stage_keys_are_compute_bars`).
  `tools/job_stats.py` copies `FUNNEL_STEPS` only: no change there.
- line-test.md, numba: "A new kernel, or new argument types of one ... `test_numba_warm_up` fails". The values
  never enter a kernel (`_evaluated` fills the missing ones in numpy), so no argument type changes; the test must
  pass unchanged.
Where the rules' new sentences go: the user's "Cut older text" (section 7, point 6).

**6. Texts a user reads.**
- A stopped refusal, the user's choice of 2026-12-03, as its preview showed it: "More than 2 million lines with
  these settings, at most 1.5 million on this site: the estimate stopped there. To find fewer lines, set one of
  these, the strongest first: ...". In the catalogue: `"More than {{more}} lines with these settings, at most
  {{limit}} on this site: the estimate stopped there. {{advice_text}}"`. `{{more}}` is the lower bound rounded
  down to two digits (heading 4): a stop at 1 967 743 lines reads "More than 1.9 million lines"; `n` stays the
  whole number, as in the other refusals.
- Its memory variant, approved by the user on 2026-12-03 ("Yes, as written"): `"More than {{more}} lines with
  these settings, at most {{limit}} fit into the memory of this site: the estimate stopped there.
  {{advice_text}}"`. It can show only for a search without a line limit.
- The command line's text of a stopped refusal (the `SearchError`'s own text, read by a command-line user and in
  logs; the web page shows the catalogue's sentence) is new, and approved by the user on 2026-12-03 ("Yes, as
  proposed"): "more than N lines with these settings, at most M on this site: the estimate stopped there; "
  followed by the advice as today's texts give it; its memory variant says "at most M fit into the memory of
  this site" in the same place.
- No other text changes. Today's `error.too_many_lines_estimate` and `error.too_many_lines_memory_estimate` stay
  for a refusal after the whole pass. No new advice. A change of a text a user reads: the design reviewer reads
  the build (docs/agent-workflow.md, section 4). R10's 30 words for an error hold (19 and 23 words before the
  advice).

**7. Tests.**
Existing tests that pin the behaviour and must pass unchanged: `tests/test_sample_estimate.py`
(`test_a_fraction_of_one_counts_every_line`, `test_the_estimate_and_its_variance_against_every_unit`,
`test_the_same_estimate_for_any_number_of_threads`, `test_the_band_and_its_codes`,
`test_no_sample_without_limits_or_the_early_stop`, `test_the_worker_tells_the_estimate`,
`test_the_estimates_texts`, `test_the_estimates_texts_in_the_page`,
`test_the_page_shows_the_estimate_as_its_own_phase`), `tests/test_search_findings.py`, `tests/test_same_lines.py`,
`tests/test_count_mode.py`, `tests/test_country.py::test_tile_in_strips_as_plain`,
`tests/test_offline.py::test_area_in_tiles` and `test_area_in_tiles_with_water_and_gaps`,
`tests/test_public.py::test_numba_warm_up`. One test changed:
`tests/test_access_search.py::test_the_access_stage_after_the_estimate` (the access grid never computed after the
estimate's refusal) was listed here as unchanged. Its tiled case passes the line limit with tiles still left, so by
heading 2 it now ends with the stopped code. Its tiled case expects exactly `too_many_lines_estimate_stopped`, its
one-grid case still `too_many_lines_estimate`, and both still assert that the access grid is never computed (the
user, 2026-12-04: "Test expects stopped code").

New tests (in `tests/test_sample_estimate.py` unless said), each with what it proves:
- `test_the_sample_asks_for_its_directions_once`: one call of `linesearch.free_directions` per sample;
  `test_open_anchors_are_the_line_searchs` widened: the three arrays of `_open_directions` equal those
  `find_valid_lines` computes itself.
- `test_directions_of_other_anchors_are_refused`: a `slot` of another length raises.
- `test_the_stop_fires_inside_a_tile`: with small parts (the part sizes patched so one tile's sample has many
  parts) the pass stops in the middle of a tile; the refusal is the stopped one; its `n` is over the limit
  compared and not over the whole pass's estimate. (The clip's sample is one part today: no existing test
  reaches a stop.)
- `test_a_pass_that_crosses_with_its_last_part_ends_as_today`: a sample of one part (the clip's) and a sample of
  many parts whose last part crosses the limit: today's code, parameters (`about`, `low`, `high`), sentence and
  the step `refused_estimate`. This is why the existing tests above pass unchanged.
- `test_the_stop_refuses_only_what_the_whole_pass_refuses`: over a ladder of line limits around the whole pass's
  estimate (from well under to just over 1 / 1.25 of it), the outcome with the stop equals the outcome of the
  whole pass: accepted with equal estimate, variance and messages, or refused for the same reason. One rung just
  under the limit: the stop is armed and does not fire.
- `test_the_stop_is_the_same_for_any_number_of_threads`: the stopped `n` equal at 1, 2 and 7 threads, with and
  without the square rule.
- `test_the_stop_with_the_square_rule_counts_distinct_keys`: a sample whose parts repeat keys stops only on the
  distinct count (the rows held alone would have stopped it earlier).
- `test_the_stop_without_a_line_limit_compares_the_memory`: no line limit, a memory budget: the memory variant.
  And the converse: with a line limit set and a memory that fits fewer lines, the pass runs whole and refuses
  with today's memory code.
- `test_a_stopped_tiled_estimate_computes_no_later_tile`: the tiles after the stop are never given to
  `_anchors`; the work folder holds no `sample<k>` folder afterwards.
- `test_the_estimates_pass_leaves_prominence_and_drop_out`: in a tiled clip search with the estimate,
  `terrain.prominence` runs once per tile (the tile loop's); the CSV export, the funnel and the messages equal
  those of the same search with the estimate's pass made to compute the values. Parametrised with
  `--min-prominence` and with `--min-drop`: there the estimate's pass computes them as today.
- `test_the_lower_bound_is_rounded_down`: the words of 1 967 743, 2 167 328, 1 875 001, 1 999 999, 42 999 and
  999 are never above the number; `_lines_text` of the same numbers is unchanged.
- `test_the_worker_tells_a_stopped_estimate` (beside `test_the_worker_tells_the_estimate`): a job whose estimate
  stopped has the one row `refused_estimate_at_least` in `job_funnel` and none of `FUNNEL_STEPS`; its
  `error_info` holds the stopped code and the parameters.
- `test_the_estimates_texts` and `test_the_estimates_texts_in_the_page` widened: both stopped sentences, in
  Python and in the page, character for character, with the lower bound rounded down.
- `tests/test_metrics.py`: `CONTRACT` gains the metric with its label and values;
  `test_refused_searches_are_counted_by_step`: a database with one whole refusal at the estimate, two stopped
  ones and three searches the line checks refused later gives 1, 2, 3 and 3 for the four steps; a database
  without them gives the four series at 0; the failed searches' error label shows the stopped codes. `tests/test_monitoring.py`: `APP_METRICS` gains the metric, and the dashboards' check passes with the
  new panel.

The equality proofs of the build (before against after, the same tile size, one platform):

| Proof | On | Threads and layer |
|---|---|---|
| CSV sha256 of the export | the steep square, the coast, the circle | 7, the default layer on Windows; once at 1 and 2 |
| `lines.arrow` row by row, `profiles.arrow` | the steep square | 7, Windows |
| every tile's estimate and variance as `repr`, `_estimate_check`'s arguments, the funnel, the messages | the steep square, the coast, the circle | 7 |
| a refused request: the same reason; the stopped `n` equal between runs | the steep square with "everything", and with lines up to 2000 m; a circle with lines up to 2000 m | 1, 2 and 7 |
| CSV sha256 in the repository's Docker image | the steep square, the circle | 7, workqueue |
| regression entries R13, R1, R14, R16, R83, R65 on the real cache | the command line: a control only (it never samples) | the default |
| the truth check (docs/truth-check.md, section 4), a pass from the cache before and after: the same counts | command-line searches: a control, as the regression set (they never sample), asked for by the rule because `find_valid_lines` changes | the heavy lane |

**8. Acceptance.** Equal results in every proof above. The seconds expected:

| | Without | With | Kind |
|---|---:|---:|---|
| the estimate's anchors stage, the steep square | 7.30 s | 0.57 s | measured (the run was disturbed in other stages; 0.56 and 0.63 s in two more runs) |
| the same, the coast | 3.39 s | 0.48 s | measured |
| step 2 of the steep square, two more pairs | 30.2 and 29.2 s | 21.2 and 22.8 s | measured, the PC not quiet in that window (the stage's own seconds repeat) |
| the coast, the whole search (C1 alone) | 84.3 s | 83.3 s | measured, one pair: "no change" |
| the circle (C1 alone) | 10.1 s | 10.1 s | measured, one pair |
| the estimate's pass, the steep square (E1 alone) | 32.1 s | 22.3 s | indicative |
| the same, the coast (E1 alone) | 11.2 s | 10.0 s | indicative |
| refused: the steep square, lines up to 2000 m | 434.9 s with the directions asked once already (unchanged code: 463 s in a slower chain) | 59.8 s | indicative, one run each |
| refused: the steep square, "everything" | 174.0 s with the directions asked once already (unchanged code: 199 s in a slower chain) | 38.6 s | indicative, one run each |
| refused: a 2.5 km circle, lines up to 2000 m | 59.0 s (unchanged code) | 23.5 s | indicative, one run each |

C1's gain on the steep square is the stage it removes: about 7 s of the estimate's pass in four of four runs,
about 4 % of that search; the whole searches of those pairs were not clean, so no whole-search number is
claimed. E1 was never measured in the exclusive lane: the build runs its pairs there (the three cases by section
2's measure, the three refused requests once each, against unchanged code) and its report holds them. A refusal
that takes more seconds with the stop than without fails the build.

**9. Waves.** The first build (section 6).

**10. Risks and rollout.**
- Directions handed to the wrong anchors: guarded by the length check and by the widened pair test.
- A later reader of prominence or drop inside the estimate's pass (a new limit on them) must be added to the
  condition in `_anchors`, the one place that decides.
- With the stop, C1's gain on a refused request shrinks to the first tile's values.
- The monitoring: the stage "free directions" and "anchor prominence and drop" take fewer seconds per search
  from the deploy on (dashboard *Data and computing*); failed searches show the stopped codes; the new panel on
  *Searches*. The panel is checked once in the monitoring's test stack before `main`. After the deploy, on the
  server: one request that is refused at the estimate, before and after (section 7).
- Effort: medium (it was low to medium before the metric and its panel: the user's option says "Medium effort: a
  new metric, its tests and a dashboard panel to keep").
- Into `main` on the user's word, one squash commit; deployed by the user.

**11. Needs the user's word:** nothing before the build starts. The names of the codes, the step, the metric and
the parameter are working names until the build's review.

### 5.2 C2's by-product: step 1's own files leave the work folder when their last reader is done

**1. Decision.** Gate 2, the user (2026-12-03): "E1: estimate stops early, C1: defer, C2's by-product"; the
second build of the order of merging, and "After C2's by-product is deployed, the box limit's and the budget's
values are asked again." Gate 3 (2026-12-03), which design: "Each file after its last reader" (its option:
"Every file goes as soon as nothing reads it any more, also inside step 1. This lowers step 1's own peak in the
work folder too (coast case about 3.3 to 2.4 GB, computed, never run). The build must prove equal results and
falls back to the simple way for a file that Windows still holds open. Low to medium effort."). Not chosen: "One
removal after step 1". The candidate as first briefed (step 1 computed only where the area is) is not specified:
section 9.

**2. Behaviour.** A tiled search runs step 1 once on the whole grid of its box (`search.prepare_data` with
`strips=True`) and keeps that step's files in the work folder until the last tile is done
(`search._remove_grids`). Six kinds of them are read by step 1 alone:
- the fallbacks' mosaics that the gap filling reads (`gap_nmt.npy`, `gap_nmpt.npy`, and the numbered
  `gap1_...` of a second fallback);
- a neighbour's mosaics for the gaps at a border (`border0_nmt.npy`, `border0_nmpt.npy`, ...);
- the water body mask (`wbm.npy`: the sea zone, the terrain statistics, the water filling);
- the surface model (`nmpt.npy`), when the obstacles' surface (`obstacles.npy`) stands in for it in
  `Data.surface`. Without an obstacle rule `Data.surface` is `nmpt.npy` and it stays;
- each neighbour's mask of the pixels it filled (`joined0.npy`, ...: read by their union `joined.npy` and the
  partner mark), added by C9's build;
- each later fallback's mask of the pixels it filled (`filled1.npy`, ...: read by their union `filled.npy` and the
  terrain sources), added by C9's build. The unions stay (`Data.joined`, `Data.filled`).
On the coast case the first four are 13.0 of the 25.0 bytes a pixel of the box that step 1 leaves behind
(measured; the coast has no neighbour and one fallback, so the last two are not made there). The
build removes each of them as soon as its last reader is done (the gap mosaics inside the gap filling, the water
body mask after the water filling, the surface model after the obstacles), for the area of a tiled search only:
`prepare_data` in strips for a plan with tiles.

What must not change: every result byte for byte (the CSV export, `lines.arrow`, `profiles.arrow`); the whole
grid and every tile's window of the seven arrays a tile or the access mark reads (`nmt`, `obstacles`, `water`,
`filled`, `covered`, `mask`, `access`), compared by hash; `run.json` but its `store` key (the checksum of
`lines.arrow`, whose head holds the run's id and time: it differs between any two runs); the shore entry, the
terrain statistics, the terrain sources and every message. A search of one grid, a tile of the country layer (a
plan without tiles) and every call without strips keep all their files, as today: a profile at a tile's edge
(`search.profile_of_line`) reads its own `nmpt.npy` and `wbm.npy`. The bytes written do not change; they leave
earlier. Nothing is added to a search's seconds beyond the removals themselves.

Two tools run a tiled step 1 and get the removal too (`tools/estimate_study.py`, `tools/perf_access.py`); both
read only `Data` and a tile's copies afterwards.

**3. Data.** Stored data: none. Only files of a search's own work folder, which is removed with the search.

**4. Interfaces.** Three public functions of the gap filling gain one keyword, off by default (`remove_mosaics` of
`fill_gaps`, `fill_gaps_chain` and `fill_from_neighbours`); no other signature changes. Each file goes after its last
reader (the user's choice): in `sources/filling.py` the gap filling (`_fill_gaps_rows`, `fill_gaps_chain`,
`fill_from_neighbours`)
removes a fallback's or neighbour's mosaics when it has filled from them, on the caller's word (a flag set only
by `prepare_data` for the area of a tiled search); `prepare_data` removes `wbm.npy` after `fill_water` and
`nmpt.npy` after `obstacles.obstacle_surface`, each after every view of the file is closed (`del` of each array
that looks into it, as the Windows pitfall of the search-pipeline rule asks). The removal is
`filling.remove_grid`, which swallows a failure: the test of heading 7 is what notices a file left behind. The
fall-back the user's option names: a file that Windows still holds open at its last reader is removed by one
call at the end of `prepare_data` instead (the prototype's `_remove_own_grids`), and the build's report names
each such file. Every measured number of heading 8 is of the prototype's form, one call at the end.

`search.work_bytes` keeps its value (what step 1 writes at most); its docstring says that six kinds leave before
the tiles start (the four of heading 2, and since C9's build each neighbour's and each later fallback's mask), and
`estimate_search`'s disk figure stays an upper bound.

**5. Files and pairs.** `search.py` (`prepare_data`, `work_bytes`' docstring), `sources/filling.py`,
`tests/test_offline.py`, a new test (heading 7), docs/performance.md (a section), docs/code-map/search.md
(`work_bytes`' check). The pairs:
- search-pipeline.md, "Running it": "a tiled search's work folder holds the area's grids of step 1 (`nmt.npy`,
  `nmt.member<k>.npy`, `nmpt.npy`, `obstacles.npy`, `wbm.npy`, `water.npy`, `filled.npy`, `joined.npy`,
  `gap_*.npy`, `mask.npy`, `access.npy` with `--access`; its temporaries ... while they are used), removed after
  the last tile". The list is rewritten: which files stay until the last tile, which leave during step 1.
- search-pipeline.md, the pitfall "Memory-mapped files on Windows": "a temporary grid is deleted right after its
  view closes (`del` every array that still looks into it, or `remove_grid` fails and the file waits for the
  folder)".
- docs/code-map/search.md names `tests/test_offline.py::test_work_estimate_counts_the_grids_written` as the check
  of `work_bytes`: that test lists a tiled step 1's folder after `prepare_data(strips=True)` and expects the four
  kinds there. **It fails on the prototype** and is changed by the build: the tiled half then asserts what the
  folder holds after step 1 and that `work_bytes` still bounds what step 1 wrote at its largest; the one-grid
  half stays.
- sources.md guards `sources/filling.py`: read before the gap filling is touched. `tests/test_country.py`
  expects a country tile's `nmpt` held.

**6. Texts a user reads.** None.

**7. Tests.** Existing, unchanged: `tests/test_offline.py::test_area_in_tiles`,
`test_area_in_tiles_with_water_and_gaps`, `tests/test_filling.py`, `tests/test_units.py::test_fill_rows_as_before`,
`test_border_gaps_rows_as_whole`, `test_fill_water_rows_as_before`,
`tests/test_country.py::test_tile_in_strips_as_plain`. Changed: `test_work_estimate_counts_the_grids_written`
(above). New, in `tests/test_offline.py`:
- `test_a_tiled_step_1_leaves_only_what_later_steps_read`: after `prepare_data(strips=True)` of a tiled plan
  with a sea, a lake, gaps a fallback fills and an obstacle rule, the work folder holds none of the six kinds,
  and every array of `Data` reads to its last row (a file removed too early fails here; a file whose view was
  left open on Windows is still listed and fails here too).
- the same test, parametrised: without an obstacle rule `nmpt.npy` stays; with a second fallback no numbered
  `gap1_*` is left; with a neighbour no `border*` file is left (no run of the evaluation made such files).
- `test_one_grid_and_a_country_tile_keep_their_files`: `prepare_data` without strips, and with strips for a plan
  without tiles, leave the folder as today.
- `test_a_resumed_tiled_search_builds_step_1_again`: a tiled search stopped after its first tile and started
  again finishes with the lines of an unbroken one (step 1 is made anew; nothing reads a removed file).

Equality proofs: the CSV sha256 on the coast and the steep square (7 threads, Windows), with the whole grid's and
every tile's window hashes of the seven arrays and `run.json` key by key on both (the prototype compared the
arrays on the coast only); the circle's CSV as a control of the untouched path; `lines.arrow` row by row on the
steep square; regression R14, R16, R83, R18 and R1 on the real cache; one coast run in the repository's Docker
image with the folder listed after step 1 (the removal of an open file behaves differently on Linux).

**8. Acceptance.** Measured on the coast case (126 Mpx), with the prototype's single call:

| The work folder | Today | With the removal | Kind |
|---|---:|---:|---|
| after step 1 | 3 151 MB | 1 513 MB | measured |
| when the tile loop starts | 3.28 GB | 1.64 GB | measured |
| its largest in the run | 3.87 GB, at a tile | 3.28 GB, at the end of step 1 | measured |
| the search, three runs each | 89.1, 88.7, 87.4 s | 87.6, 87.0, 90.6 s | measured: "no change" |
| the process's memory peak | 4 488 MB | 4 488 MB | measured |

On the steep square the removal takes 766 MB (13 B a pixel) away (indicative). With each file removed after its
last reader the folder's largest size falls further, to about 2.4 GB on the coast case (estimate, never run):
the build measures it and reports the folder's size after every removal. At the box limit of 190 Mpx the folder
holds about 2.5 GB less from the end of step 1 (estimate: 13 B times 190 Mpx). Seconds: "not slower" by section
2's measure on the coast; the circle and the steep square as controls.

**9. Waves.** The second build (section 6); its part in `sources/filling.py` may start early.

**10. Risks and rollout.**
- A later change that reads one of the four files after step 1 works on one grid and fails only in a tiled
  search: the new test and the rule's list guard it.
- A view left open on Windows loses the gain silently: the same test.
- The build has no gain in seconds. What it changes for the worker's memory is measured on the server after the
  deploy (section 7); then the user is asked again for the values of `box_mpx_max` and of the budget's two
  settings (their words of 2026-12-03).
- Into `main` on the user's word, one squash commit; deployed by the user.

**11. Needs the user's word** (section 8): after the deploy and its measurement, the values of `box_mpx_max`
and of the budget's two settings (O6). The rule's list of the work folder's files is rewritten in place; if it
grows, room is made as section 7, point 6 says.

### 5.3 C5: the pair search deals its anchors as they are taken, and the square rule's reducer gets its own thread

**1. Decision.** Gate 2, the user (2026-12-03): "C5: pair search, C6: access mark, C9: step 1". The schedule's
way, dialog L: "Own schedule (Recommended)" (its option: "About forty lines of kernel code to keep (a 12-line
helper on numba's extension API and a loop header in three kernels). Works on every platform and threading
layer, no new dependency. The reducer's extra thread needs one rule and a test, because numba's simplest layer
ends the process if two threads start parallel kernels at once."). Not chosen: "TBB library". Gate 3
(2026-12-03): two searches at once, "Measure here; it gates" (section 2).

**2. Behaviour.** Step 3's cores are idle not through a serial part but through numba's schedule: a `prange` is
dealt as one run of neighbouring indices per thread, the anchors of a slice differ much in their work, and the
kernel waits for its heaviest thread. Two changes, both without any change of a result.
- **A dynamic schedule in the three parallel kernels of `linesearch.py`** (`_free_rings`, `_pairs`,
  `_evaluate`). One lane per thread; each lane takes the next few indices from a counter all lanes share, until
  none is left. The counter is one atomic add (`_fetch_add`: a small `@intrinsic` of LLVM's `atomicrmw add` on a
  one-element int64 array). The grains the prototype measured as a set: 512 indices in `_free_rings`, 16 in
  `_pairs`, 128 in `_evaluate`. The number of lanes is the kernel's last argument, read in Python
  (`numba.get_num_threads()`): a kernel that asks for it itself is not written to numba's cache, and every
  process would compile it again (the prototype's small circle went from 10 to 15 s that way).
- **The square rule's reducer on a thread of its own.** With the square rule and no caller's sink, each
  evaluated part goes through a queue of two parts to one thread that computes the part's end values
  (`helpers.lift_values`) and reduces it (`samelines.BestPerSquarePair`), in the order the parts were handed in.
  The kernels release the GIL in their parallel regions, so the reducer's numpy runs while the next pairs are
  searched. When the reducer's check refuses, the search notices at a later part, at most `Behind.DEPTH` + 2
  parts on, or at the end (corrected 2026-12-06, as built; it said "at the next part"), and the funnel gets the
  counts as they stood at the refused part.

The invariant of the schedule: every iteration writes at its own index only (`rings[a, s]`; `counts[q]`,
`buf[q, ...]`; `out[offsets[q] + ...]`; `out[k]`, `margins[k]`, `margins_s[k]`, `zone_kz[k]`). The one value
the lanes share and write is the counter, which deals indices, never values. So no result depends on the number
of threads or on which thread ran which index, and the order of the found pairs (a part of the output) stays.

The invariant of the reducer's thread, in the words the reviews settled: **nothing behind the queue may start a
numba kernel, parallel or not; the thread wraps the square rule's reducer and its end values only, never a sink
handed in by a caller.** No other thread starts a kernel, except the access mark's block workers, and only their
two serial kernels (5.5). numba's workqueue layer, the one in the repository's Docker image (recorded in an image
built from the Dockerfile on the development PC: no libgomp, no TBB), ends the process when two threads start
parallel regions at once (exit 134 there, 3 on Windows; shown by a run). The count mode's sink calls a parallel
kernel (`linesearch.covered_pixels`) and its lazy anchor values run terrain's: it stays on the search's thread.

What must not change: every result byte for byte, at every thread count and on both layers (the CSV export,
`lines.arrow` and `profiles.arrow` column by column in stored order, on one platform); the funnel's counts of a
finished search and of a search the reducer's check stopped; the frozen references' rings, counts and pairs
(`tools/line_funnel_kernels.py`); the count mode (`search.count_tile`: no reducer thread, the same kernels); the
memory a search holds per line beyond the queue's parts (measured again, heading 8).

**3. Data.** Stored data: none.

**4. Interfaces.**
- `linesearch._free_rings(..., threads)`, `_pairs(..., threads)`, `_evaluate(..., threads)`: one more last
  argument, the lanes; their callers `free_directions`, `pair_chunk` and `_evaluated` pass it. The kernels keep
  their names (the frozen references, the warm-up test and the tools name them); the prototype's twins
  (`*_strided`, `*_claimed`) and its switches are not taken over.
- `linesearch._fetch_add(counter, amount)`: the intrinsic.
- `samelines.Behind(sink)` (the prototype's name): `__call__(part)` hands a part in (and raises the sink's error
  if it failed before), `close()` waits for the thread and raises its error, `stop()` only waits (in a
  `finally`); `DEPTH = 2`; `failed`, the number of the part the sink refused. In the build the failure flag is a
  `threading.Event`, and `error` and `failed` are read only after the thread is joined.
- `search._pair_search`: with `plan.square and sink is None` the reducer and the end values go behind
  `samelines.Behind`; in every other case nothing changes.
- `linesearch._sink_lines`: keeps the funnel's counts as they stood at each of the last parts handed in (the
  prototype: 32), so a stop adds those of the part the sink refused; closes a sink that has `close`.

**5. Files and pairs.** `linesearch.py`, `samelines.py`, `search.py` (`_pair_search`),
`tools/perf_line_funnel.py` (it calls `ls._free_rings` directly), `tests/test_perf_line_funnel.py` (it swaps
it), `tests/test_public.py` (`test_numba_warm_up`), `warmup.py` if a search of `warmup.SEARCHES` must be added,
the tests of heading 7, docs/performance.md, docs/code-map/search.md. The pairs:
- line-test.md, numba: "Results must not depend on the number of threads ...: in a `prange` loop no float sum
  across iterations ... each iteration writes at its own index (count first, then offsets, as `_pairs`).
  `tests/test_units.py::test_kernels_independent_of_threads` keeps that. A new kernel, or new argument types of
  one ...: a search of `warmup.SEARCHES` that gives them, or the public worker's first job after a start
  compiles it (`test_numba_warm_up` fails)."
- line-test.md, the frozen references: "`ref_line_ok`, `ref_free_rings` and `ref_pairs` are frozen copies ...
  the tool reaches production only through `free_directions`, `pair_arguments` and `pair_chunk` ...: change them
  together. A faster kernel must keep all of that: the order of the found pairs is part of the output".
  (`tools/perf_line_funnel.py`'s `production_rings` is the one direct caller of a kernel.)
- search-pipeline.md, the square rule: "the order of a pair's lines must stay total and the same for every part,
  tile and thread"; "`linesearch.find_valid_lines` takes a sink or a check, not both: when the reducer's check
  stops a search, the sink path adds that grid's funnel counts up to the stop before the error goes on
  (`tests/test_search_findings.py`)".
- search-pipeline.md, `LINE_BYTES`: "A change of what steps 3-5 hold per line (`find_valid_lines`' parts ...) is
  measured again that way" (`tools/perf_slot_memory.py`).
- country-layer.md: "`find_valid_lines` with and without a sink gives the same lines and stats"
  (`tests/test_count_mode.py`).
- samelines.py's docstring ("the reducer runs between the kernels' parts, on one thread") follows the change.
- line-test.md, "Verifying changes": "A change of ... the line test (`linesearch`, ...) ... is also measured
  with the truth check (docs/truth-check.md)". Required, not an option: a pass from the cache before and after.
- Across builds: the list of kernels that `test_no_kernel_runs_behind_the_queue` wraps (heading 7) is one tuple
  in `tests/test_same_lines.py`. A later build that adds a kernel a search can call adds it there, in its own
  wave (C8's clustering kernel; C6's `_stands_near_one`), and its brief says so. `warmup.py` is this build's in
  its wave only if a warm-up search must be added; C8 and C6 take it after (section 6).

**6. Texts a user reads.** None.

**7. Tests.** Existing, unchanged: `tests/test_units.py::test_kernels_independent_of_threads`,
`test_free_rings_match_reference`, `test_pairs_match_reference`, `test_line_ok_matches_reference`,
`test_pair_buffer_overflow_matches_reference`, `test_sink_pair_buffer_as_the_search_path`,
`test_evaluate_lines_matches_evaluate_line`; `tests/test_end_zone.py`; `tests/test_same_lines.py`;
`tests/test_search_findings.py`; `tests/test_count_mode.py`; `tests/test_sample_estimate.py`;
`tests/test_perf_line_funnel.py` (follows the argument). New:
- **The warm-up test must see the kernels as they are** (the gate's condition). `test_numba_warm_up` compares a
  set of cached kernel names with the files of numba's cache; a kernel that cannot be cached and whose name is
  not in the set is invisible to it (the prototype's twins were). The build keeps the three names, so the set
  catches them, and the test gains two checks: no warning "Cannot cache compiled function" while the warm-up
  runs, and a second process after the warm-up writes no new cache file for a square-rule search. (Corrected
  2026-12-06, as built: a kernel that cannot be cached writes no file, so that check alone proves nothing for
  it; the test also reads numba's own count of cache misses of every kernel in that process, none, and that
  the three parallel kernels are loaded from the cache.)
- `test_the_schedule_gives_every_index_once` (`tests/test_units.py`): the three kernels at 1, 2, 3 and 7
  threads, with fewer indices than lanes, exactly a grain, and none: the outputs equal the frozen references'.
  (Corrected 2026-12-06, as built: `_evaluate` has no frozen reference; the test compares it with
  `helpers.evaluate_line`.)
- **The reducer thread's first test** (`tests/test_same_lines.py`): `test_no_kernel_runs_behind_the_queue`,
  deterministic. Every numba kernel a search can call (the kernels of `linesearch`, `lineprofiles`, `terrain` and
  `grouping` that `test_numba_warm_up`'s set names, and `access.py`'s) is wrapped so that a call on a thread
  other than the search's raises, with one exception: the access mark's block workers (5.5), threads named
  `access.BLOCK_THREAD` of a pool that `access.py` opened on the search's thread, may call `access._walk` and
  `access._stands_near_one`, and no other kernel; a square-rule search of the clip in small parts ends normally with the pinned
  lines. It fails at the first kernel call behind the queue, on any layer.
- **The reducer thread's second test**: `test_a_square_rule_search_under_workqueue`, a subprocess with
  `NUMBA_THREADING_LAYER=workqueue`, the same search in small parts: exit code 0 and the pinned lines. On Windows
  and Linux, CI too (the default layer hides a breach).
- `test_the_reducers_modules_never_import_numba`: `samelines`, `helpers.LineTable`'s module and `grid` imported in
  a subprocess leave `numba` out of `sys.modules`.
- `test_a_stop_behind_the_queue_counts_the_refused_part`: with a delay forced into the reducer's thread, a search
  the check refuses gives the refusal and the funnel counts of the same search with the reducer called directly.
- `test_a_failing_sink_surfaces_and_leaves_no_thread`: an error other than the check's is raised on the search's
  thread and no thread named for the reducer is alive afterwards.
- `test_the_count_mode_has_no_reducer_thread`: `count_tile` with the square option set in the plan starts none.

Equality proofs:

| Proof | On | Threads and layer |
|---|---|---|
| CSV sha256; `lines.arrow` and `profiles.arrow` column by column | the steep square, the coast, the circle | 7, 4 and 2 on the default layer; 7 on workqueue; Windows |
| the same in the repository's Docker image, without and with the change | the steep square, the circle | 7, 4, 2; workqueue |
| a refused search: the same refusal, the same funnel | the steep square with a line limit under its lines | 7, both layers |
| the area's test files (`test_units`, `test_end_zone`, `test_same_lines`, `test_search_findings`, `test_count_mode`, `test_sample_estimate`) | | 7, 2 and 1 on the default layer; 7 on workqueue |
| `tools/perf_line_funnel.py analyse` of captured calls (docs/regression-tests.md, "The kernels against the frozen references") | R9, R5 and a tiled entry (R14 or R16) | the default |
| regression R13, R1, R2, R3, R5, R14, R16, R65 (the one entry with the square rule), R83 on the real cache | | the default |

Across platforms only the CSV and `profiles.arrow` are compared: `lines.arrow` of the same search differs between
Windows and Linux on `main`'s own code (section 10).

**8. Acceptance.** Equal results in every proof above. Seconds, both changes against none:

| Case | Without | With | Change | Kind |
|---|---:|---:|---:|---|
| the steep square, the default layer | 160.6 s | 141.2 s | −12.1 % | measured (a second pair: 167.1 → 144.0 s) |
| the steep square, workqueue | 161.2 and 161.0 s | 135.5 s | −15.9 % | measured |
| its step 3, workqueue | 116.6 and 117.0 s | 91.7 s | | measured |
| the schedule alone, workqueue | | 142.3 s | −11.7 % | measured |
| the reducer's thread alone, workqueue | | 155.8 s | −3.3 % | measured |
| the reducer's thread alone, the default layer (row added 2026-12-06: the build's own pairs, against the schedule alone) | 127.92 s; 129.36 s | 132.47 s; 129.37 s | +3.6 %; +0.0 % | measured in the build, two batches: three pairs whose runs with the thread had slow untouched steps too, then four pairs with the rule for a disturbed run written first (under workqueue the build's pairs: 129.57 → 124.23 s, −4.1 %) |
| the coast | 89.5, 86.3 s | 84.1, 82.5 s | −6.0 %, −4.5 % | measured: inside the spread |
| the circle | 10.21, 10.08 s | 9.76, 9.82 s | −4.4 %, −2.6 % | measured |
| the steep square in a Linux container, 7 / 4 / 2 threads | 187.9 / 233.2 / 354.2 s | 157.9 / 208.1 / 343.7 s | −16 % / −11 % / −3 % | indicative (a disturbed evening; one pair each at 4 and 2) |

CPU seconds fall (the coast 196 → 175). Peak memory of the steep square unchanged (3 213 MB working set,
indicative). The second pair of the first row had the PC in use beside it. The build repeats the first three
rows and the coast and the circle by section 2's measure; with fewer threads the gain shrinks (the last row).
Three more acceptance points:
- **Two searches at once** (section 2): before and after, in a container of 7 CPUs. C5 is the first build
  measured so; its "before" runs are also the first numbers anyone has of two searches at once.
- **`LINE_BYTES` measured again** with `tools/perf_slot_memory.py` (the queue holds up to four more parts), in
  the exclusive lane when the user says the PC is free. A per-line peak at or under today's 900 B: the constant
  stays, and the number goes to the user for `lines_max` (3.3). A peak above 900 B stops the build: the number
  goes to the user, who decides (a higher constant refuses searches that are accepted today).
- **The truth check** before and after from the cache (docs/truth-check.md, section 4): the same counts.

**9. Waves.** The third build (section 6); its `samelines.py` half may start early.

**10. Risks and rollout.**
- A kernel that stops being cached costs every search about 6 s: the warm-up test's new checks.
- A later change that puts a kernel call behind the queue ends the worker's process under workqueue: the two
  tests, and the rule's sentence.
- The intrinsic rests on numba's extension API: a numba upgrade runs the kernel tests at 1, 2, 3 and 7 threads.
- After the deploy, on the server: one steep search before and after; in the monitoring the stage "anchor pairs"
  (seconds and CPU seconds over seconds: the cores it keeps busy) on *Data and computing*.
- Into `main` on the user's word, one squash commit; deployed by the user.

**11. Needs the user's word** (section 8): the word that the PC is free for the exclusive measurements; a
`LINE_BYTES` above 900 B, if it is measured (O5); a neighbour slower beyond the spread, if it is measured.

### 5.4 C8: the sectors' clustering in place, without the copy of its distance table

**1. Decision.** Gate 3, the user (2026-12-03), on `lines_max` and the goal case "More lines kept": "Aim higher,
specify C8" (its option: "The clustering change C8 (not specified so far, low to medium effort, needs a library
comparison) is added to the specification, so that a raise well beyond that point becomes possible. The phone
test is still needed for the page."). Which way, after the library comparison (the user's rule: a library first,
a comparison, the user decides): "Own in-place kernel" (its option: "A numba copy of SciPy's routine that works
in place: the table halves (802 to 401 MB, measured), clustering about 25 % faster (indicative), room for
roughly 0.45 million more lines in a search's memory (computed at today's 900 bytes a line). Sectors stayed
identical in 119 of 119 test sets. Cost: about a hundred lines of kernel code to keep in step with SciPy's
tie-breaking; equality on Linux still to be shown. No new dependency."). Not chosen: "fastcluster library",
"Drop C8 after all". Its place: "After C5 (Recommended)".

**2. Behaviour.** When a run is saved, its spots are sorted into at most ten sectors for the result view
(`mapping.view_columns`, `mapping._ward_sectors`): Ward's clustering of the ends of the spots' shown lines (four
numbers a spot: west end x, y, east end x, y), by SciPy's `linkage(points, method="ward")` cut by `fcluster`
into at most `SECTORS_MAX` clusters. `linkage` computes the distances of every pair (8 B a pair) and runs its
nearest-neighbour chain on a copy of them: 802 MB at the cap of 10 000 spots (`SECTOR_WARD_SPOTS`; measured).
Above the cap the clustering takes 10 000 spots evenly and every other spot joins the nearest cluster, as today.

The build keeps SciPy's `pdist` and `fcluster` and replaces only `linkage` with a numba kernel that runs the same
nearest-neighbour chain in place on the distances, without the copy: 401 MB at the cap (measured). The kernel
copies SciPy's routine for Ward exactly (`nn_chain` and `label` of the SciPy version `uv.lock` names, 1.18.1
today): the order of the float operations of the update formula, a tie going to the first index, then the
stable sort of the merges by height and the labelling. The memory formula follows: `search.WARD_SPOT_BYTES`
goes from 8 to 4 (`memory_needed`, `lines_fitting`, and the copy in `tools/perf_country.py`), which is room for
about 0.45 million more lines at 900 B a line (estimate: 400 MB over 900 B).

What must not change:
- **the sectors, byte for byte:** the store's columns `spot`, `top` and `by_spot` and the head's `sectors`, which
  the result view reads. **The CSV export holds no sectors, so the regression set's sha256 cannot see a change
  here**: the proof is the store's columns and head themselves (heading 7);
- the linkage itself, bit for bit SciPy's, on sets with many ties (the ends sit on the pixel grid, so merges at
  exactly the same height are normal on real data: one such tie is what made a library's low-memory routine
  give other sectors on 1 of 119 sets);
- the cap of 10 000 spots and the sampled path above it (every exact route needs memory by the square of the
  spots; a route that does not changes results above the cap);
- on Windows and on Linux alike: the evaluation ran on Windows only and argued Linux (the same IEEE operations
  in the same order; numba does not fuse a multiply and an add without `fastmath`). The build shows it by runs;
- the web process imports no numba: the kernel lives where `mapping.py`'s import by the web process cannot reach
  it (heading 4).

What changes: memory at saving; a little time (heading 8); and, through the constant, which searches the memory
check refuses: only fewer (a search the memory refuses today may be accepted, never the other way). The build
lists which reference cases and edge cases change sides, by `lines_fitting` before and after.

**3. Data.** Stored data: none. The columns and the head are byte-equal; no run, cache or table changes.

**4. Interfaces.**
- `mapping._ward_sectors(ends)`: unchanged signature and result; inside, `linkage` replaced by the kernel.
- The kernel (the evaluation's names: `_nn_chain_inplace(D, n)` on the condensed distances, `_label(Z, n)`, and
  the index helper `_ci`), `@njit(cache=True)`, not parallel. Where it lives is open (section 8, O4):
  `mapping.py` imports no numba today and must not at import time; `grouping.py` holds numba kernels already
  (`grouping.greedy`, `grouping.gather`) and is imported only where a search computes. Either way the import
  happens inside `_ward_sectors`, as SciPy's does today.
- `search.WARD_SPOT_BYTES = 4`, with its comment (today: "condensed distances of every pair ... and a copy");
  `mapping.py`'s comment at `SECTOR_WARD_SPOTS` ("about 16 B per pair, its distances and a copy");
  `tools/perf_country.py`'s `WARD_SPOT_BYTES`.
- `warmup.py`: one small call that compiles the kernel (the warm-up's searches save no run, so nothing of them
  reaches `view_columns`).
- The kernel is a copy of BSD-licensed code of SciPy: the build carries SciPy's notice. Where (the `NOTICE`
  file names only the viewer's bundled code today): section 8, O4.

**5. Files and pairs.** `mapping.py` (and `grouping.py` if the kernel goes there), `search.py` (the constant and
its comment), `tools/perf_country.py`, `warmup.py`, `NOTICE` or the place O4 settles,
`tests/test_view_columns.py`, `tests/test_memory_sectors.py`, `tests/test_perf_slot_memory.py`,
`tests/test_public.py` (the two places that compute with `WARD_SPOT_BYTES`, one with the comment "800 MB";
`test_numba_warm_up`'s set), `tests/test_same_lines.py` (the kernels' tuple of 5.3), docs/performance.md ("The
result view's columns", "The sectors' term"), docs/code-map/search.md. The pairs:
- search-pipeline.md: "`memory_needed`'s sectors' term (`WARD_SPOT_BYTES` x min(lines,
  `mapping.SECTOR_WARD_SPOTS`)²) follows `mapping._ward_sectors` and its cap (`tools/perf_country.py` copies
  both); `lines_fitting` is the only inversion of `memory_needed`: a new term goes into both
  (`tests/test_memory_sectors.py`)."
- run-files.md, the result view's columns: "`spot` uint32, `top` uint8, `by_spot` uint32 (`linestore.VIEW`:
  another type or a missing value and the page reads no view), the store head's `sectors` ([{"word", "spots"}]
  in sector order) ...: change both sides together (`tests/test_view_columns.py`, `tests/test_view_units.py`)".
  Nothing of them changes; both test files pass unchanged.
- line-test.md, numba: "A new kernel ...: a search of `warmup.SEARCHES` that gives them, or the public worker's
  first job after a start compiles it (`test_numba_warm_up` fails)."
- web-app.md: "it never imports `search` or `numba` (`test_public.py` checks it)".
- A SciPy upgrade (`uv lock`): the linkage test of heading 7 compares with the installed SciPy, so it is the
  guard; CLAUDE.md's "After changing dependencies: `uv lock` and the full regression set" gains nothing new, but
  the build's docs say that this test failing after an upgrade means SciPy's routine changed.

**6. Texts a user reads.** None.

**7. Tests.** Existing, unchanged: `tests/test_view_columns.py` whole (among them `test_sectors_above_the_cap`,
`test_the_same_columns_on_1_and_8_threads`, `test_store_with_the_view_columns`,
`test_every_new_run_has_the_view_columns`), `tests/test_view_units.py`. Changed with the constant:
`tests/test_memory_sectors.py` (`test_memory_needed_counts_the_sectors` asserts the constant's value;
`test_acceptance_numbers`), `tests/test_perf_slot_memory.py` (the tool's copies), `tests/test_public.py`. New,
in `tests/test_view_columns.py`:
- `test_the_linkage_is_scipys_bit_for_bit`: `np.array_equal` of the kernel's linkage with
  `scipy.cluster.hierarchy.linkage(points, method="ward")` on sets with many ties: made-up ends on whole metres,
  repeated spots, ends on a pixel lattice; sizes from 11 spots to the cap. It runs on Windows and on Linux (the
  suite's CI runs both): this is the Linux proof that was missing.
- `test_the_sectors_are_scipys_at_the_cap_and_above`: `_ward_sectors` against a twin that calls SciPy's
  `linkage`, below the cap, at it and above it (the sampled path).
- `test_the_kernel_never_changes_its_callers_points`: the ends handed in are unchanged after the call (the
  kernel works in place on the distances, not on the points).
- the existing check of `tests/test_public.py` that the web process never imports numba passes;
  `test_numba_warm_up` gains the kernel in its set and still finds no file compiled after the warm-up.

The equality proofs of the build (CSV-based proofs prove nothing here):

| Proof | On | Where |
|---|---|---|
| the store's `spot`, `top`, `by_spot` columns and the head's `sectors`, byte for byte, before against after | the three reference cases' runs (the steep square has 15 552 spots: the sampled path) and the evaluation's three kept runs, with the cap at 2 000, 5 000 and 10 000 | Windows |
| the linkage bit for bit, and the ten-sector split, on the evaluation's 119 sets (real spots in slices and random draws of 500 to 10 000, each run's sample at the cap, 20 made-up sets) | | Windows, and **in the repository's Docker image** |
| the store's columns and head of one saved run | the steep square | the image against Windows: the same bytes |
| regression R13, R65 and the store checks the regression set always makes | a control that nothing else moved | the real cache |

**8. Acceptance.** Equal in every proof. Numbers (the development PC; the evaluation ran in the shared lane,
one process per row for the memory):

| | SciPy's `linkage` | The kernel | Kind |
|---|---:|---:|---|
| the table at 10 000 spots, peak private bytes above the start | 802 MB | 401 MB | measured (memory does not follow the lane) |
| the clustering at 10 000 spots, three runs each, warm | 0.99, 1.09, 1.03 s | 0.81, 0.89, 0.88 s | indicative |
| linkage bit-equal / sectors equal, of 119 sets | – | 119 / 119 | measured, Windows only |
| the first call of a process without numba's cache | – | about 1.5 s of compile more | indicative |

The build measures the memory again on the whole of `_ward_sectors` (`pdist`, the kernel, `fcluster`) and sets
`WARD_SPOT_BYTES` by it: 4 if the peak is at or under 4 B times the square of the spots. A measured peak above
that stops the build and goes to the user with the number, as `LINE_BYTES` does in 5.3 (the chosen option
promised "room for roughly 0.45 million more lines"; a larger constant gives less). "Not slower" by section 2's measure on the saving step of the three cases
and on the whole search, with a warm cache; and one run with numba's cache empty, which must not happen on the
public worker (the warm-up).

**9. Waves.** The fourth build (section 6), after C5. Its files but `search.py`, `warmup.py`,
`tests/test_public.py` and `tests/test_same_lines.py` are no other build's: it may start early.

**10. Risks and rollout.**
- Upkeep is the real cost: the kernel follows SciPy's internals. A SciPy upgrade that changes `nn_chain`'s
  order of operations or its tie rule fails the linkage test; then the kernel follows SciPy, and the sectors of
  new runs change with SciPy as they would today.
- The cap cannot go with this build (about 15 GB at 60 000 spots in place, an estimate).
- A kernel that is not warmed costs each saving process its compile: the warm-up test.
- After the deploy, on the server: the saving step's seconds of one search with more than 10 000 spots, before
  and after. Then `lines_max` is asked of the user with C5's measurement of `LINE_BYTES`, this build's table
  and their phone test (3.3).
- Into `main` on the user's word, one squash commit; deployed by the user.

**11. Needs the user's word** (section 8): O4 (where the kernel lives and where SciPy's notice goes; `NOTICE`'s
words need their yes); a table measured above 4 B a pair, if it happens (O5); then, after the build, the value
of `lines_max` (O7).

### 5.5 C6: the access mark computes its blocks side by side

**1. Decision.** Gate 2, the user (2026-12-03): "C5: pair search, C6: access mark, C9: step 1", with the gate's
three conditions: the planning rule is made again from measured ratios; it never plans more memory than today's
way; a whole search runs under workqueue in the repository's Docker image before the gain is believed. Gate 3
(2026-12-03):
- the second condition, measured against what: first "Within the plan's count" (its option: "The new way may
  use more than today as long as it stays inside what the search's plan already reserves for the stage. Then a
  small circle gains about 4 to 6 % with a peak about 150 MB higher, and the steep square about 4 % (at 7
  threads)."); then, asked again because the count that question had named is only the least the stage needs
  and today's way is over it already: **"The search's whole budget"** (its option: "The new way may plan up to
  the whole memory budget of the search (its slot). Allows the most threads and the largest gain; the access
  stage of a single search may then take much more memory than today, inside its own slot."). Not chosen: "What
  today's way would plan", "Strict after all". So the gate's condition "never plans more memory than today's
  way" is replaced by the user's word: the rule never plans beyond the search's budget;
- the two open-ground passes side by side: "Leave it out (Recommended)";
- two searches at once: "Measure here; it gates" (section 2).

**2. Behaviour.** The access mark (`--access`, `access.py`) makes one grid per search, at once when it fits the
budget, else in square blocks with a margin (`access.block_grid`); its walk (a multi-source Dijkstra bounded at
500 m) runs on one core and can be split only in space, which the blocks do. Today the blocks are computed one
after the other, and the plan picks the largest block that fits, so a grid often has only a few (the coast case:
two blocks of 8 907 pixels a side). The build computes several blocks at the same time in threads of the
standard library (`concurrent.futures.ThreadPoolExecutor`; a process pool is not possible in the worker's
daemonic process), each block from its own window, each writing only its own core. What is built:
- **blocks side by side** where the grid is made in blocks today: the side of a block is chosen for n windows
  held at once;
- **blocks from memory** where the grid is made at once today (the grid-wide judgements computed once and held,
  then the blocks from them), wherever the rule's count of it stays inside the search's budget (below).
  (2026-12-11: there blocks in files too, where no way from memory is taken: 5.7.)
Not built: the walks of one grid side by side (about 25 bytes a pixel more per walk; kept out at gate 2, and
the "6 %" of the option's circle was that variant); the two open-ground passes side by side (the user's "Leave
it out").

**The bound: the search's whole budget (the second condition, as the user settled it).** The rule may plan the
access stage up to the search's memory budget, `search._access_budget(plan)` (`Plan.memory`, else the memory
free): what `search._access_block_px` already sizes today's blocks by. What the rule counts for a way, every
constant measured with `tools/perf_access.py` before the rule uses it:
- blocks side by side: `ACCESS_AREA_BYTES` (4 B) a pixel of the grid, `ACCESS_FIXED_BYTES`, and
  `ACCESS_WINDOW_BYTES` (50 B) a pixel of the n windows held at once;
- blocks from memory: the judgements held in memory a pixel of the grid (the prototype's
  `ACCESS_MEMORY_AREA_BYTES`, which was not measured apart), `ACCESS_FIXED_BYTES`, and `ACCESS_WINDOW_BYTES` a
  pixel of the n windows.
The rule takes a way only if that count is at most the budget. This lets the build use more workers than a
count held to today's way would, and blocks from memory on a grid that is computed in one piece today; the
access stage of one search may then take much more memory than today, inside its own budget (the user's
words). A grid made in blocks today is planned up to the budget already, so for it the bound is today's.
`search.access_memory` and `search._check_access` (the least the stage needs, by which a search too wide for
the mark runs without it) do not change: no search loses or gains the mark through the threads. The measured
peaks are reported beside the counts; a measured peak above the planned count is a finding (a constant is too
low), said in the report's first lines.

**The planning rule (the first condition).** The prototype's rule predicted the stage's seconds from the pixels
of the busiest worker's windows and took a way only at 0.8 of today's or less. Measured over predicted was 1.40
to 1.73 in all eight pairs, and an even split of the grid was slower than the memory's blocks (22.3 against
15.9 s, indicative): a block costs fixed work besides its window's pixels, and smaller blocks alone cost about a
fifth more (blocks of 3 915 and 2 697 pixels, one at a time: 42.6 and 41.1 s against 35.1 s, indicative). The
build makes the rule again:
1. it measures, with `tools/perf_access.py` on the coast, the steep square and two circles (1 km and 2 km), the
   stage's seconds and memory for 1, 2, 4 and 7 workers over at least three block sides each;
2. it fits the prediction to those and shows predicted against measured for every row; the table goes into
   docs/performance.md. A term per block beside the term per window pixel was fitted, -0.29 to +0.07 s a block,
   around zero with no stable sign, and left out (the user, 2026-12-06): a block costs its window's pixels, with
   the contention and the grid-wide pass; without the term measured over predicted is 0.71 to 1.25 (median 0.91)
   on the 75 ways measured;
3. by how much a prediction must beat today's way before the rule takes the new one: the build showed the table
   with the errors it found, and the user picked the margin at this build's gate (O8): 0.20
   (`search.ACCESS_GAIN_MARGIN`; a pick as wrong as the worst measured, 1.25 times its prediction, is then not
   slower than today). Measured were 1, 2, 4 and 7 workers on grids of 6.8 to 126 Mpx. A plan beyond that (more
   workers, another grid size) is weighed by the same model, the contention beyond 7 workers on its last slope,
   and was not timed against today's way (the user, 2026-12-06: as built, no bound);
4. `tests/test_access_search.py` holds a table test of the rule (cases, threads, the way chosen), a test that no
   plan is slower by the rule's own prediction than today's way, and a test that no plan counts more than the
   search's budget.
Also as built (the user accepted them, 2026-12-07): the work in units of one window pixel's walk on one worker,
the contention the median over the blocks of all grids together (1.48 at 7 workers), linear between the measured
counts; no factor for one heavy block; whether the heights are whole metres asked only where it decides the way
(one more pass over the grid); every block counted in the prediction and the memory count, also those left out
outside the search area; blocks from memory counted at 24 B a pixel of the grid; the candidate sides the longer
edge split in 2 to 8 parts, a tie keeping the larger side and the fewer workers; a block's window from memory
always a float32 copy; the warm-up's grid in blocks from memory at 2 workers.
The rule changes seconds and memory only, never an answer.

What must not change: every result byte for byte (the CSV export in all 61 runs of the evaluation; the columns
`access1`, `access2`); every pixel of the access grid inside the search area, compared with the grid made at
once: 0 pixels differ and no pixel of the area is left out. **The stored grid `access.npy` is not byte-equal**
when the blocks are smaller: blocks whose core holds no pixel of the area are left out as today
(`access.NOT_COMPUTED`), and smaller blocks leave more of them out (5.6 to 31.5 million pixels on the coast
case). Its readers are the lines' anchor pixels through `access.at` (`search._access_columns`) and each tile's
window copy (`_tile_data`), and anchors lie in the area: nothing a run stores or a page shows comes from such a
pixel. The set of blocks left out follows the block side (which the rule chooses with the workers); the answers
do not.

The invariants for every later change of `access.py`: blocks write disjoint cores; a block's answers depend on
its window and on the grid-wide judgements made before the blocks start, never on the blocks or the threads; a
worker thread is a thread of `access.py`'s own pool (named `access.BLOCK_THREAD`, opened on the search's thread)
and starts no numba parallel region: it calls only `_walk` and the one-thread twin `_stands_near_one`, never
`_stands_near`. The guard of `tests/test_same_lines.py` lets those two through on such a thread and nothing else; a
file handle shared by workers (`_Mask`) seeks and reads under a lock; a new step
per window must release the GIL or it does not scale.

**3. Data.** Stored data: none. `access.npy` is a file of the work folder; no run file holds the grid.

**4. Interfaces.** From the prototype (names may stay):
- `access._walk`, `access._sift_up`: `nogil=True`. `access._stands_near_one`: `_stands_near` on one thread,
  `nogil`, chosen in `_reaches` for a worker thread (a thread-local flag set by the pool's initialiser).
- `access.block_grid(..., workers=1)`: the blocks side by side (`_side_by_side`, `_grid_blocks`); `workers=1` is
  today's loop.
- `access.access_grid(..., block_px=None, workers=1, needed=None)`: at once's judgements in memory, then blocks
  from memory.
- `access._Mask`: a lock around its handle's seek and read or write.
- `search._access_block_px(plan)`: unchanged, today's way on one thread. The rule is
  `search.access_way(plan, workers=None, whole_metres=...)`, which returns the way, the block side, the workers,
  the bytes it counts and the predicted ratio to today's way (the prototype's `_access_way`, `_access_plan`,
  `_blocks_of`, `_windows`, `_makespan`: remade as above); the workers come from
  `search.line_threads(plan.params)`, else numba's threads less one. `search._access_grid` reads only it.
  `access_memory` and `_check_access`: unchanged.
- `warmup.py`: the warm-up makes its access grid on one thread and at once today, so it never compiles
  `_stands_near_one`: it gains a grid in blocks at two workers.
- Not taken over: the environment switches (`FINDALINE_ACCESS_THREADS`, `FINDALINE_ACCESS_ONCE`, `C6_PASSES`),
  the `walks` arguments and `ACCESS_WALK_BYTES`, the passes side by side, `ACCESS_GAIN_MIN` as a guessed number.

**5. Files and pairs.** `access.py`, `search.py` (the access functions), `warmup.py`,
`tests/test_access_search.py`, `tests/test_same_lines.py` (`access._stands_near_one` in the kernels' tuple of
5.3; the guard's exception for the access pool, `ACCESS_POOL_KERNELS`; its tests
`test_the_kernel_guard_lets_the_access_pool_through_only`, `test_no_kernel_runs_off_the_search_thread_but_the_access_pool`
on a tiled search and `test_an_untiled_search_runs_the_access_pool_only_on_its_place` on one grid),
`tools/perf_access.py`, docs/performance.md ("The access grid's memory" gains the rule's table, and the budget and the
count per case), docs/code-map/search.md. The pairs:
- search-pipeline.md, "The access mark": "one grid per search, at once or in blocks (`access.block_grid`: the
  same answers; blocks only with the area, the rest `access.NOT_COMPUTED`, refused by `access.at`), each tile its
  window; `_check_access` counts `ACCESS_AREA_BYTES`, `ACCESS_FIXED_BYTES`, `ACCESS_WINDOW_BYTES` before step 1
  and leaves the mark out of a search they cannot fit ...; a change of `access.py`'s arrays or files is measured
  again with `tools/perf_access.py` (docs/performance.md, "The access grid's memory")."
- `search._access_block_px`'s docstring says the block side never follows the threads: it becomes "never the
  answers".
- run-files.md, the access mark: `access1`, `access2` of a run (unchanged values).
- line-test.md, numba: a new kernel (`_stands_near_one`) needs the warm-up:
  `tests/test_access_search.py::test_warm_up_compiles_the_access_kernels`, and C5's test that no kernel runs
  behind the reducer's queue wraps it too.

**6. Texts a user reads.** Two (the user, 2026-12-06: both kept). Blocks from memory print a new info line,
"Access to anchors in blocks of 3837 m from memory on 4 threads" (" on N threads" only with more than one); the
info line of a grid in blocks in files gains the threads: "Access to anchors in 19 blocks of 2425 m on 7 threads
(the memory: 12.3 Mpx a window; 5 more blocks left out, outside the search area)". The grid made at once still
prints nothing.

**7. Tests.** Existing, unchanged: `tests/test_access_search.py` whole (among them
`test_blocks_give_one_grids_answers`, `test_block_grid_equals_one_grid_where_the_whole_grid_decides`,
`test_block_grid_leaves_no_scratch_file`, `test_blocks_only_where_the_area_is`, `test_a_tiled_search_in_blocks`,
`test_blocks_sized_from_the_budget`, `test_too_wide_for_the_mark_runs_without_it`,
`test_tiles_give_one_grids_answers`, `test_warm_up_compiles_the_access_kernels`, which now also finds
`_stands_near_one` in numba's cache). Four of them gained `threads=1`, so that they keep testing today's way, which
the rule would replace at more threads (the user, 2026-12-06): `test_a_tiled_search_over_blocks_left_out`,
`test_a_polygon_in_a_wide_box`, `test_blocks_from_the_free_memory`, `test_a_tiled_search_in_blocks`. New:
- `test_side_by_side_gives_one_grids_answers` (the prototype's, without its switches): on every grid case where
  a grid-wide judgement decides, blocks at 2 and 3 workers, in files and from memory, give `access_grid`'s
  pixels, and the work folder holds the grid only.
- `test_the_grid_is_the_same_for_any_number_of_workers`: 1, 2, 4 and 7 workers at one block side: equal files.
- `test_a_tiled_search_marks_the_same_ends_at_any_threads`: a tiled clip search with `--access` at 1 and 4
  threads: equal CSV exports.
- `test_blocks_side_by_side_leave_no_area_pixel_out`: an area in a wide box (a polygon): every pixel of the area
  is computed, at every worker count, in files and from memory.
- `test_the_rule_of_the_blocks` (a table) and `test_the_rule_never_plans_beyond_the_searchs_budget`: for every
  case of the table, every thread count and a ladder of budgets, the bytes the rule counts for the way it chose
  (the grid's part, the fixed part, the n windows, with the measured constants) are at most
  `search._access_budget` of the plan; a way that would count more is never chosen.
- `test_no_parallel_kernel_from_a_worker_thread`: with `_stands_near` wrapped to raise off the main thread, blocks
  at 3 workers pass.
- `test_access_blocks_under_workqueue`: a subprocess with `NUMBA_THREADING_LAYER=workqueue`: the grid's blocks at
  3 workers, in files and from memory, end with exit code 0 and the grid at once's pixels; and
  `test_a_search_with_access_blocks_under_workqueue`: a whole tiled search with the mark in blocks side by side at
  3 threads under that layer ends with exit code 0, and its CSV export equals that of the same search at one
  thread with the grid made at once, computed in the test (no stored checksum).
- `test_a_failed_block_surfaces_and_lets_its_masks_go` (beside `test_a_failed_grid_lets_its_masks_go`).

Equality proofs:

| Proof | On | Threads and layer |
|---|---|---|
| CSV sha256, each equal to the base's (run 2026-12-06 at every thread count) | the coast, the steep square, the circle, a 2 km circle | 1, 2, 4, 7; the default layer |
| the access grid pixel by pixel against the grid at once, inside the area | the coast, the steep square, the circle | 2, 4, 7 workers |
| **a whole search in the repository's Docker image (the third condition)**: CSV sha256 and seconds, without and with | the coast, the steep square | 7 and 2; workqueue |
| regression R16 and R83 (the one entry with `--access`), R14, R13 on the real cache; the way R83 took recorded in the report | | the default |

**8. Acceptance.** Equal results in every proof; the three conditions shown, each by its test and its table.
For the second: per reference case the search's budget, the bytes the rule counts for the way it chose (never
over the budget), and, reported beside them, the stage's measured peak above its start with today's way and
with the chosen way (`tools/perf_access.py`) and the process's peak before and after. A measured peak above the
planned count is a finding, said in the report's first lines. Seconds measured so far, each row by the
variant that was run:

| Case and variant | Without | With | Change | Peak memory | Kind |
|---|---:|---:|---:|---|---|
| the coast: blocks at 7 workers (a variant built) | 102.8 s | 78.4 s | −24 % | | indicative (three runs each, a busy PC) |
| the coast: the prototype's own choice at 7 threads | 89.2 s | 65.3 s | −27 % | 4 488 → 3 738 MB | measured, one run |
| the coast: blocks at 7 workers with the two open-ground passes side by side (not built) | 85.5 s | 64.7 s | −24 % | 4 488 → 3 970 MB | measured, one run |
| the steep square: blocks from memory at 7 (a variant built) | 160.5, 159.7, 160.5 s | 154.4 s | −3.8 % | 3 269 → 3 269 MB | measured, one run with the change: 6.0 s under the unchanged median, where the unchanged runs of the day spread by 2.8 s; owed as pairs |
| the steep square: the prototype's own choice at 2 threads | | 158.8, 160.9 s | −0.6 %, +0.5 % | | measured: "no change" |
| the circle: the prototype's own choice at 7 threads (blocks from memory) | 10.02 s | 9.63 s | −4 % | 503 → 640 MB | measured, one run |
| the circle: the walks side by side at 4 (not built) | 10.03 s | 9.39 s | −6 % | 503 → 681 MB | measured, one run |
| the coast's access stage at 2 / 4 / 7 workers | 35.7 s | 28.3 / 22.8 / 16.9 s | | | indicative |

No row is the build's own rule on the build's own code: the build's pairs are the acceptance. It runs them by
section 2's measure with the remade rule's choices, adds the steep square at 2 threads in both orders (its one
indicative pair had the prototype 11 s slower, in a stage the change does not touch), and **two searches at
once** (section 2), before and after. CPU seconds rise where idle cores are put to work (the coast 189 → 207 to
215).

**9. Waves.** The fifth build (section 6), after C8; its `access.py` half may start early.

**10. Risks and rollout.**
- The gain needs free cores: with other searches computing the threads come from a neighbour; the measurement
  of two searches at once gates the build.
- A grid whose blocks the rule sizes wrongly is slower, not wrong: the rule's table test and the margin the
  user picks.
- Memory: the access stage of one search may take much more than today, inside its own budget (the user's
  choice); the budget's test, `tools/perf_access.py` again for every constant, and the peaks reported.
- After the deploy, on the server: one coast search before and after; in the monitoring the step "2" of
  *Data and computing* (the access stage is booked to step 2) and the worker's memory.
- Into `main` on the user's word, one squash commit; deployed by the user.

**11. Needs the user's word** (section 8): O8 (the rule's margin, from the build's table); a neighbour slower
beyond the spread, if it is measured.

### 5.6 C9: step 1's independent strips run side by side

**1. Decision.** Gate 2, the user (2026-12-03): "C5: pair search, C6: access mark, C9: step 1"; the last of the
user's order of merging ("then C5, C6, C9"; with C8 after C5 since gate 3). The gate's conditions: the thread
safety of the fillings' seams is shown, and its cost in CPU is said. Gate 3 (2026-12-03): which searches get it,
"Web and command line (Recommended)" (its option: "One code path to test. The regression set's recorded seconds
are stored again once (the checksums stay); a command-line search without --threads uses the CPU count less
one, at most 8, in step 1."); two searches at once, "Measure here; it gates" (section 2).

**2. Behaviour.** Step 1 of a tiled search runs on the whole grid in strips of rows
(`prepare_data(strips=True)`, `sources.filling.strips`). The passes whose strips do not depend on one another
run on several threads of the standard library, and each pass takes its strips' results in the strips' order:
- in `sources/filling.py`: the gap filling's slopes, the two passes of `_select` (histogram and collect), the
  rings and the fill of `_fill_rows`; `_gaps_rows`; the count of `_fill_gaps_rows`; the sea and lake pass and the
  with-data pass of `_fill_water_rows`; the candidates of `fill_shore_from_surface`; the per-strip kinds, bands,
  counts and masks of `shore_segments` and `terrain_origins`; `near_rows`;
- `search._share_rows`;
- `obstacles.obstacle_surface`'s blocks of `BLOCK_ROWS` rows.
Serial on purpose, each for a reason that is a part of this specification: `ndimage.label` and
`ndimage.median` work on the whole grid; a lake's level reads the lakes filled before it; the shore faces' reach
loop; rasterio's `shapes` holds the GIL (it runs in the main thread, in the strips' order); the mosaics (a raster
placed before wins, and GDAL has threads of its own); the border gaps, the sea mask's rasterising, the flushes.

The invariant of a threaded pass (the first condition): a strip reads only rows within its halo, of grids that
are not written in that pass; it writes only its own rows; what the strips return is merged in the strips'
order, or is free of order (whole-number sums, minimum, maximum). No GDAL call and no call that holds the GIL
goes into a worker. `filling.STRIP_PX` and `strips()` stay as they are: a mosaic's values depend on the rows.
No float is summed across strips in another order than today.

The threads: the line search's (`search.line_threads`: `--threads`, or the CPUs of a container's quota, read from
cgroup v2's `cpu.max` and, where that file is absent, from cgroup v1's `cpu.cfs_quota_us` over `cpu.cfs_period_us`),
for the area of a tiled search only, and never more than `search.STRIP_THREADS_MAX` (8), also with a larger
`--threads` or quota (the user, 2026-12-08: "Strips never take more than 8 threads, also with a larger --threads";
these threads feed every pool of `prepare_data`: the strip passes, `_share_rows` and the obstacle blocks;
each strip thread holds its own strip's arrays: about 85 MB a thread, measured from 1 to 2 threads, and about
0.55 GB at 8, measured on the coast, so the extra memory has a known ceiling). The
pair search's own threads are not capped; on a cgroup v1 host with a quota they now follow the quota too (its
seconds may change there, never its results). One grid, the
country layer's tiles (many worker processes already) and every other caller of `prepare_data` keep one thread.
One thread is a plain loop over the same strips in the same order, without a pool (`imap_strips` at 1,
`obstacle_surface`'s loop at 1), not today's statements: each threaded pass's body is a strip's function whose
result the loop then takes (`shore_segments` computes every kind's count and band of a strip before outlining
them; `terrain_origins`, `fill_shore_from_surface` and `_fill_rows` return per strip what they summed or wrote in
the loop before; `_select` reads its chunks through `_StripChunks`). The reads, the writes and the order of every
float sum are today's, so every file step 1 leaves and every result is byte for byte today's at one thread
(`tests/test_offline.py::test_a_tiled_search_of_several_strips_at_any_threads`, the whole-grid tests of each pass
at 1 thread, and the build's hashes against main at 1 thread). The command line's tiled searches are
threaded too (the user's "Web and command line"): without `--threads` step 1 uses the CPU count less one, and
with any `--threads` or quota at most 8. The regression set's recorded seconds are stored again once, for its tiled entries only (`--update` rewrites
the seconds of every entry it is given, so it is given those entries; every checksum stays, and a checksum that
moves stops the build).

**Its cost in CPU (the second condition).** Step 1 uses more CPU seconds for fewer seconds: 32.0 → 39.0 on the
coast case and 13.0 → 16.6 on the steep square at 7 threads (indicative); a whole coast search 193 → 200
(measured). A search computing alone has the cores; with others computing they come from a neighbour.

What must not change: every file step 1 leaves in the work folder and every part of `Data` that is not an array
(the terrain statistics, the shore's segments, the terrain's origins, the data used), byte for byte at 1, 2, 4
and 7 threads; every result (the CSV export); the memory of step 1 per pixel of the area (22.7 B both ways,
indicative; the rule's 23 B and `PIXEL_BYTES` stand), plus the measured share of each strip thread beyond the
first (about 85 MB a thread, measured from 1 to 2 threads; at most 7 of them, about 0.55 GB, measured on the coast
at 8 threads: fix round 1, out/strip-thread-memory-tables.md), restated in the rule and
the docs by the user's word (2026-12-08), not counted in the plan.

**3. Data.** Stored data: none.

**4. Interfaces.** From the prototype:
- `sources.filling.imap_strips(fn, parts, threads)`: `fn(part)` of each part, yielded in the parts' order, on a
  pool of `threads` with at most `threads` + 1 strips in flight; at 1 the plain loop.
- a `threads` argument through the functions above (the prototype used a module value set by a context manager,
  `strip_threads`, and an environment switch for its tests: neither is taken over), and
  `obstacles.obstacle_surface(..., threads=1)`.
- `search.prepare_data(..., threads=1)`; `search.search_lines` passes the tiled search's threads.
- `filling._StripChunks` (the prototype's): the chunks `_select` reads again per pass, on the strips' threads,
  their counts summed in the strips' order.

**5. Files and pairs.** `sources/filling.py`, `obstacles.py`, `search.py` (`prepare_data`, `_share_rows`,
`search_lines`), `tests/test_units.py`, `tests/test_filling.py`, `tests/test_obstacles.py`,
`tests/test_offline.py`, docs/performance.md, docs/code-map/sources.md. The pairs:
- search-pipeline.md, tiled areas: "Step 1 runs once on the whole grid (`prepare_data(strips=True)` ...) and
  each tile takes its window (`_tile_data`), so R14, `tests/test_offline.py::test_area_in_tiles` and
  `test_area_in_tiles_with_water_and_gaps` check that tiles give exactly the lines of one grid ...; only a
  cross-CRS mosaic warped in strips may differ from one grid's".
- search-pipeline.md, `PIXEL_BYTES`: "a change of what the strips hold (`filling.STRIP_PX`) or of the full-grid
  arrays of step 1 is measured again with `tools/perf_profile.py`".
- search-pipeline.md, "Verifying changes": "The web worker runs each phase in a daemonic process, which may not
  start a process pool: speed a step up inside its process (numpy, numba `prange`, GDAL's threads)."
- sources.md, the pitfall of GDAL's warper on Windows: "Never pass `num_threads > 1` to `reproject`" (no GDAL
  call moves into a worker), and the order of the water and gap filling.
- line-test.md, the obstacle test: "`obstacles.obstacle_surface`, computed once in `search.prepare_data` after the
  water and gap filling". The obstacle rule itself does not change, so the truth check is not asked for.
- country-layer.md: the country's tiles keep `prepare_data(strips=True)` at one thread
  (`tests/test_country.py::test_tile_in_strips_as_plain`).

**6. Texts a user reads.** None.

**7. Tests.** The repository's tests do not run the threaded filling today: the area tests, R14 and R16 are
grids of one strip, so they are controls. New and changed:
- every `*_rows` test of `tests/test_units.py` whose pass takes threads, parametrised over threads 1, 2, 3, 4 and
  7 on grids of several strips (`test_near_rows_as_near`, `test_median_of_rows_is_np_median`,
  `test_fill_rows_as_before`, `test_fill_water_rows_as_before`, `test_fill_water_rows_dry_strips`): the same arrays
  as today's whole-grid functions; `test_border_gaps_rows_as_whole` stays as it is (the border gaps are serial,
  heading 2);
- `test_obstacle_surface_the_same_on_threads` (`tests/test_obstacles.py`): 1 against 3 and 7 threads, with a
  wall, bare pixels and a block boundary inside a halo;
- `test_shore_and_origins_the_same_on_threads` (`tests/test_filling.py`): `shore_segments`, `terrain_origins`,
  `fill_shore_from_surface` at 1 and 3 threads on several strips: equal segments, counts and masks;
- `test_strips_come_back_in_order` (`imap_strips`): the results in the parts' order whatever finishes first; an
  error in a worker is raised in the caller; at 1 thread no pool is made;
- `test_a_tiled_search_of_several_strips_at_any_threads` (`tests/test_offline.py`): a tiled search whose grid
  has at least three strips, with a sea, a lake and gaps filled, at 1, 2 and 7 threads: every file of the work
  folder after step 1 and the CSV export equal;
- `test_a_country_tile_and_one_grid_stay_on_one_thread`: no pool is made for them.

Equality proofs:

| Proof | On | Threads |
|---|---|---|
| sha256 of every file step 1 leaves and of `Data`'s other parts, against the base | the coast, the steep square | 1, 2, 4, 7, three rounds |
| CSV sha256 | the coast, the steep square, a circle (the untouched path) | 7; the coast also 2 and 4 |
| the same two proofs in the repository's Docker image | the coast | 7 |
| regression R1, R14, R16, R18, R83, R6, R7, R8, R10, R13 (the water, coastline and gap filling set) on the real cache | | the default |

**8. Acceptance.** Equal results in every proof. Seconds:

| | Without | With, 7 threads | Kind |
|---|---:|---:|---|
| step 1 alone, the coast | 22.45, 22.84 s | 14.18, 15.21 s (−37 %, −33 %) | measured |
| step 1 alone, the steep square | 9.37, 9.60 s | 5.83, 6.12 s (−38 %, −36 %) | measured |
| step 1 alone, the coast, the new path at 1 thread | 22.79, 21.93 s | 22.36, 22.09 s (−2 %, +1 %) | measured: no cost of the new path |
| the coast, the whole search | 90.27, 85.05 s | 85.36, 77.44 s (−5.4 %, −8.9 %) | measured |
| the steep square, the whole search | 161.95 s | 159.82 s (−1.3 %) | measured: inside the spread |
| a circle (one grid), two each | 18.10, 16.95 s | 17.22, 16.94 s | measured: none, as expected |
| step 1 alone, the coast at 2 / 4 threads | 27.8 s | 22.1 / 18.6 s | indicative |

The build repeats the rows by section 2's measure, with the one-thread path and the circle in both orders, and
`tools/perf_profile.py --cores 7` for step 1's bytes per pixel. **Two searches at once** (section 2), before
and after: this build adds CPU seconds, so it is the one a neighbour is likeliest to feel.
As built (measured 2026-12-08 on the exclusive lane, the build's search code against `main`'s, three pairs a case;
docs/performance.md, "Step 1's strips side by side on threads"): the coast 62.91 → 54.58 s (step 1 25.61 → 17.06 s),
the steep square 127.53 → 124.35 s (11.19 → 8.32 s), the circle 9.51 → 9.51 s, step 1 alone at one thread no
change; the CPU seconds +4.8 % on the coast, following the strips' threads; equal results in every proof. Two
searches at once: no whole search slower in the two batches that are read (a third ran slowed from a cause not
found and is not read); single stages slower beyond the spread, and the
rows of the single searches in stages the build does not touch, were passed by the user (2026-12-08, "They pass").

**9. Waves.** The sixth and last build (section 6); its `obstacles.py` part may start in the first wave, its
`sources/filling.py` part once C2's by-product is in `main`.

**10. Risks and rollout.**
- The smallest gain in seconds of the builds that have one, for a medium effort, bought with CPU; with C2's
  by-product built nothing of it is lost (that build removes files, not seconds).
- Every later strip pass must decide "threaded or not" and merge in order: the rule's sentence and the
  parametrised tests.
- A worker's error surfaces through the pool; numpy's error state is per thread (a pass that sets it sets it
  inside the strip's function).
- After the deploy, on the server: one coast search before and after; step "1" of *Data and computing*, its
  seconds and its CPU seconds.
- Into `main` on the user's word, one squash commit; deployed by the user. The user "can stop after any build";
  C9 is the last of their order.

**11. Needs the user's word** (section 8): a neighbour slower beyond the spread, if it is measured. Its CPU cost
is said above. The rules' new sentences: section 7, point 6 (search-pipeline.md and
sources.md are both full).
Given (2026-12-08): the strips' threads capped at `STRIP_THREADS_MAX` with step 1's memory restated ("Cap at 8,
restate"), cgroup v1's CPU quota read ("Read the v1 quota too"), heading 2's one-thread sentence corrected to the
build ("Correct the specification"), the rows of one search and of two at once ("They pass"), the rules' and the
docs' sentences ("As written"; the search rule's sentence on the threads in "The shorter form"); the start-up warning's clause on a
host missing one of the two limits is a later change of its own (docs/roadmap.md).

### 5.7 The access mark also weighs blocks in files where its grid is made at once (2026-12-09 to 11)

**1. Decision.** After the six builds, an evaluation on a branch that is never merged asked why the rule of 5.5
takes blocks in files only where the grid is made in blocks: no decision, measurement or limit was found (the
first prototype had it so, and at the share the builds were measured with the one large grid on whole-metre
heights was made in blocks already). The user, 2026-12-09: "Build it (Recommended)" (its option: "A build of its
own by the task's workflow: a short specification text for your read, a worker, a scope and a code reviewer, the
gate on the exclusive lane here (pairs alone and two at once, Windows and container, the rule's constants measured
for the new use), then main, the deploy and a server measurement at the real share; after it I ask the budget's
two values with the new peaks."). The rule as first built weighed blocks in files beside blocks from memory and
took the faster predicted; on one grid it replaced a pick from memory and was slower (heading 2). The user,
2026-12-11: **"Memory keeps its place (Recommended)"** (its option: "Blocks in files are weighed only where today's
rule ends "at once"; a pick that is blocks from memory today stays exactly as today."); the weight of the grid at
once: "Keep 1.009 (Recommended)". The steep square slower beside the 167 Mpx box (heading 8), the user, 2026-12-12:
**"Find the cause first"**, then, with the cause and three more turns a side measured, **"In as built
(Recommended)"** (its option: "[This build] goes in with the rule's pick (7 workers here). [...] No change of
logic. [...]").

**2. Behaviour.** The rule (`search.access_way`) as built: where the grid is made at once today, blocks from
memory are weighed as in 5.5, and **blocks in files only where no way from memory is taken** (none passes the
margin inside the budget), on the same splits (the longer edge in 2 to 8 parts), with the counts and predictions
5.5 has for that way; a pick from memory stays as it is. Where the grid is made in blocks today, nothing changes.
A way is still taken only when its count fits the search's budget and its prediction is at most 0.80 of today's
(`ACCESS_GAIN_MARGIN`); no constant changes, nor `access.py`'s code, nor the message lines. It holds wherever the
rule holds: the web worker's searches and the command line's (there `Plan.memory` is None, and `_access_budget`
reads the memory free when the access stage asks, after step 1). On the grids measured and in the sweep at the
example share (computed: 154 changed picks, all on whole metres; heading 8) the grids that change are on
whole-metre heights, where blocks from memory lose to the grid at once (their grid-wide part is longer); a float
grid can change where a way from memory passes the margin but counts over the budget.

Why the first form was corrected: a steep float grid of 112 Mpx (10 603 x 10 604 at 1 m) at 4 workers, where
today's rule takes blocks from memory of 2 651 px, was predicted faster in files (blocks of 5 302 px; 0.605 of the
grid at once against 0.690 from memory), and was slower there. The stage alone (`tools/perf_access.py ways` on
the grid's data, the exclusive lane, 2026-12-11; the two picks three times each, alternating; medians):

| | The grid at once | From memory, 2 651 px on 4 (today's) | In files, 5 302 px on 4 (the first form's) | In files, 3 535 px on 4 |
|---|---:|---:|---:|---:|
| Windows | 23.38 s | 14.39 s (14.58, 14.39, 14.39) | 17.92 s (21.27, 17.92, 17.83) | 16.09 s |
| Linux (the repository's image) | 26.14 s | 16.05 s (15.60, 16.17, 16.05) | 18.33 s (18.33, 18.79, 17.92) | 15.91 s |

So the first form made that stage 24.5 % (Windows) and 14.2 % (Linux) slower than today's pick. A whole search of
that grid was not measured: the measuring job's public limits refuse it for its anchors (9 113 798 in a tile,
`anchors_max` 6 000 000). The cause is the model, not the code: for a split into as many blocks as workers (each
worker one block) the measured seconds of blocks side by side were 1.13 times the predicted at the median and up to
1.28 times (38 timings, 6 of them from memory; in files alone up to 1.25), against 0.90 for more blocks than workers
(100 timings; the timings on one worker are left out of both); docs/performance.md, "Blocks in files where
the grid fits at once". The model is recorded, not corrected (the user's choice of 2026-12-11, "Memory keeps its
place" over "Also correct the prediction").

What must not change: every result byte for byte (the CSV export, every column of `lines.arrow` and
`profiles.arrow`), the access grid on every pixel of the search area; the rule never plans beyond the search's
budget.

**3. Data.** Stored data: none.

**4. Interfaces.** None new: `search.access_way` keeps its signature and its result (`AccessWay`).

**5. Files and pairs.** `search.py` (`access_way`, its docstring, the constants' comment and the margin's, the
comment in `search_lines`), `access.py` (`block_grid`'s docstring),
`tests/test_access_search.py`, docs/performance.md, docs/code-map/search.md. The pair of
`.claude/rules/search-pipeline.md` ("Blocks side by side (`access_way`): disjoint cores; ...; the rule's constants
from `perf_access.py ways`") does not say where which way is taken, and holds as it is.

**6. Texts a user reads.** None new: a grid in blocks in files prints 5.5's line (the coast of Gozo at the example
share: "Access to anchors in 6 blocks of 4849 m on 6 threads (the memory: 31.9 Mpx a window)"), also where it
would be made at once today, which printed nothing.

**7. Tests.** In `tests/test_access_search.py`: `RULE_CASES` with the ways the rule now takes (the Gozo 1 m square
and Gozo at 2 m in files at 4 and 7 workers; the coast at a share of 9.0 GB, the docs' example share computed with
`search.slot_memory`, at once up to 2 workers and in files from 4); `MEASURED_PEAKS` with those ways' measured
peaks; `test_blocks_in_files_where_the_grid_fits_at_once` (a whole-metre search, tiled and in one grid, at 1 and
4 threads: the grid at once against blocks in files, equal tables and CSV exports);
`test_a_pick_from_memory_keeps_its_place` (`MEMORY_PICKS`: every pick from memory of `RULE_CASES` at 1, 2, 3, 4,
5, 7, 8 and 16 workers, and the 112 Mpx float grid at 4 workers at the example share, stays: the same side and
workers); the rule test's assert allows blocks in files on a grid made at once only where no pick from memory
exists. The two last fail on the first form of the rule (shown).
`test_two_blocks_in_files_at_two_workers_on_a_long_grid` (`LONG_GRIDS`: three long whole-metre grids made at once
today, 600 by 30 000 px at 1 m and the coast and the strip measured at 2 workers, heading 8: 2 blocks in files, one
a worker, at a search of 2 workers; blocks from memory on float heights; the grid at once at 1 worker) fails when
blocks in files on a grid made at once start from 3 workers (shown).
`test_the_rule_never_plans_beyond_the_searchs_budget` gains a narrow grid (10 km by 1 km at 0.5 m, 2 000 by 20 000 px)
and the check that where the grid is made in blocks today the rule's blocks are no larger than today's side.

**8. Acceptance.** As built, measured at the docs' example share (`search.slot_memory` of docs/deployment.md's
example worker with two compute slots: 9 032 111 872 B a search), the search code before the settings build of
2026-12-10 (`ed2b8487`) against the rule as corrected (`126a01f3`, also before it), on the exclusive lane of the
development PC, 2026-12-11; the coast of Gozo on the first form of the rule, whose pick there is the same
(computed). The branch merged with `main` picks the same ways (computed: 0 of 6 300 sweep picks and 0 of 72 of the
gate's picks at the example share differ). Equal results in every run (CSV sha256, both arrow files' columns, the access
grid inside the area). Alone, 7 workers, three runs a side alternating (the 167 Mpx box in the image six a side),
medians without -> with, the spread of the runs without:

| Case (the rule's way) | Windows: whole search, s | Windows: access stage, s | Image: whole search, s | Image: access stage, s |
| --- | --- | --- | --- | --- |
| the 167 Mpx box (blocks of 3 802 px in files on 7) | 85.51 -> 68.41 (-20.0 %; 5.61): pass | 37.98 -> 20.63 (-45.7 %; 0.99): pass | 87.87 -> 69.00 (-21.5 %; 3.23; six a side): pass | 39.75 -> 19.41 (-51.2 %; 2.12; six a side): pass |
| the coast of Gozo (4 849 px on 6; the first form) | 72.57 -> 56.63 (-22.0 %; 3.81): pass | 28.86 -> 16.35 (-43.4 %; 0.10): pass | 73.86 -> 58.75 (shown) | 29.51 -> 15.14 (-48.7 %; 0.76): pass |
| Gozo at 2 m (2 670 px on 6) | 18.77 -> 16.42 (-12.5 %; 0.06): pass | 6.63 -> 4.32 (-34.8 %; 0.07): pass | 18.65 -> 16.02 (shown) | 6.33 -> 3.94 (-37.8 %; 0.13): pass |
| the Gozo 1 m square (1 801 px on 4) | 15.66 -> 15.46 (-1.3 %; 0.10): pass | 2.96 -> 2.83 (-4.4 %; 0.02): pass | 12.37 -> 12.03 (shown) | 2.82 -> 2.63 (-6.7 %; 0.05): pass |

Every run without the rule made the grid at once. The image's whole searches of three runs a side are shown
without a verdict (its data stages on the large coast grids moved by up to about 15 s between runs of the same
code); the box's six a side carry one. One Windows run of the box without the rule is left out (two processes
outside the test lock computed beside it) and was run once more.

Computed at that share, the corrected rule against today's (900 picks: 90 grids of 1 to 190 Mpx, float and
whole metres, at 1, 2, 4, 7 and 23 workers): 154 picks change, all on whole-metre grids made at once today (68 of
90 at 4 workers, 55 at 7, 31 at 23; none at 1 or 2 on these 90 grids, none of them twice as long as wide, nor
56 km long or more: the long grids below); no float grid's pick changes and no pick from memory is replaced (the
first form replaced 72 there, 10 of them on float heights). The edge of the grid at once lies at 180.6 Mpx there
(50 B a pixel): at 7 workers every coast box of 158 to 180 Mpx that is made at once today takes blocks in files on
6 or 7 workers (the largest count, 8.92 GB, a box of 174.2 Mpx in blocks of 3 960 px on 7); at 2 workers these
coast boxes all stay at once (computed; the heaviest of them was not run).

**Long grids at 2 workers.** Computed at that share on 351 868 cases on grids made at once today (shorter edge 200
to 10 000 px, longer edge 5 to 200 km, at 0.5, 1, 2, 5, 10 and 20 m, at 1 to 8, 12, 16 and 23 workers, whole metres
and float). At a search of 2 workers the rule takes 2 blocks in files, one a worker (10 722 picks), only on
whole-metre grids that are twice as long as wide or more and whose longer edge is about 25 km or more (the first of
the cases' 1 km steps where it does: 25 km at 0.5 and 1 m, 26 km at 2 and 5 m, 28 km at 10 m, 31 km at 20 m), and on
those up to about 160 Mpx at that share (the largest such pick 161.7 Mpx); larger, the two blocks' windows, of
about half the grid each, count over the share, and the grid stays at once up to the edge of 180.6 Mpx or, on some
74 km long or more, takes 4 blocks on 2 workers. Besides the picks of 2 blocks: 175 picks of 4 blocks on 2 workers
(those just named among them), on grids whose longer edge is 56 km or more, some of them square. All predicted
0.779 to 0.800 of the grid at once. None of these on float heights; none at 1 worker. Measured on two of them at
that share, whole searches as the public worker's compute phase plans them (the web form's Basic search with the
goal "best"), 2 threads, alone, the same two codes (`ed2b8487` against `126a01f3`), on the exclusive lane of the
development PC, 2026-12-12, three runs a side alternating after one warm run a side, medians without -> with, the
spread of the runs without:

| Case (the rule's way at 2 workers) | Windows: whole search, s | Windows: access stage, s | Image: whole search, s | Image: access stage, s |
| --- | --- | --- | --- | --- |
| the coast within 35.80, 14.32, 36.09, 14.43 at 2 m (`--area coast --buffer 100 --within 35.80,14.32,36.09,14.43 --resolution 2`: Malta's west coast, Comino, the east end of Gozo; its grid 12 858 by 5 258 px, 67.6 Mpx; blocks of 6 429 px in files on 2, predicted 0.799) | 36.17 -> 33.05 (-8.6 %; 0.52): pass | 12.98 -> 10.37 (-20.1 %; 0.15): pass | 36.47 -> 31.98 (-12.3 %; 1.99): pass | 13.03 -> 10.33 (-20.7 %; 0.73): pass |
| the strip: a rectangle of 0.6 by 27.7 km at 1 m drawn north to south inside the same box (14.340 to 14.3467 E, 35.82 to 36.07 N; the whole rectangle is the area, not the coast band; its grid 28 334 by 1 392 px, 39.4 Mpx; blocks of 14 167 px on 2, predicted 0.797) | 24.28 -> 21.95 (-9.6 %; 0.25): pass | 9.90 -> 7.81 (-21.2 %; 0.06): pass | not run | not run |

Equal results in every run (CSV sha256, both arrow files' columns, the access grid inside the area); every run
without the rule made the grid at once. In the stage the measured ratio is the predicted one (on Windows the coast
0.799 measured, 0.799 predicted, the strip 0.789 and 0.797; the coast in the image 0.793): the prediction did not
run low on these two. Not measured: the strip in the image; the other long grids.

Not published: the gate's rows at 4 and 2 workers and on the three cases whose way does not change (the steep
square, the largest circle, the 1 km circle); they were measured on the first form of the rule and stay with the
task's notes.

**Two searches at once** (section 2's point, measured as "Measure here; it gates"): in the repository's image, two
search processes started together in one container of 7 CPUs, each with the example share, three turns a side
alternating (the first batch, 2026-12-11; three more turns of the box beside the steep square on 2026-12-12: the
cost sentence below and docs/performance.md):

| Pair (each search with the example share) | Measure | Without | With | Change (spread) |
| --- | --- | --- | --- | --- |
| the coast beside itself (the first form) | until both are done | 97.66 | 94.31 | -3.4 % (5.04): pass, no change |
| | each search's access stage | 35.36, 34.75 | 28.54, 28.70 | -19.3 %, -17.4 %: pass |
| the 167 Mpx box beside the steep square | until both are done | 155.80 | 159.35 | +2.3 % (1.19): slower beyond the spread |
| | the steep square | 147.43 | 151.01 | +2.4 % (1.34): slower beyond the spread |
| | the box | 110.24 | 88.34 | -19.9 % (13.11): pass |
| | the box's access stage | 47.37 | 26.38 | -44.3 % (5.82): pass |

The steep square takes blocks from memory with and without the rule (its own access stage 10.70 -> 9.95 s); its
seconds go in its parallel stages that run beside the box's access stage (with the rule from 37 to 45 s after the
pair's start until 63 to 76 s; at once, on one thread, from 38 to 44 s until 83 to 95 s). With the rule that
stage's first 6.7 to 7.2 s are its grid-wide pass on one thread; then its 7 workers live for 18.0 to 23.1 s: beside
the square's tile's anchors in two turns (9.6 and 8.8 s of their 12.4 and 12.8 s; 7.8 to 8.6 s without the rule),
beside its pair search in the third (all 23.1 s; the pair search 98.5 s against about 91 s). Two processes share
the 7 CPUs.

Since the budget's values of 2026-12-13 the job queue of docs/deployment.md's example worker starts these two pairs
together (computed with `search.compute_room`, `Limits.reservation` and the queue's rule): the slots' room is
18.06 GB, and a search reserves 3.0 GB plus 45 B a pixel of its grid; the 167 Mpx box reserves 10.52 GB, the coast
of Gozo 8.67 GB, the steep square 5.65 GB; the box beside the steep square needs 16.17 GB, the coast beside itself
17.34 GB, both within the room, so the second starts beside the first. The pairs measure what two such processes do
to each other, a case the queue now allows. Until then (1.0 GB plus 125 B a pixel) it started neither pair
together: the box reserved 21.88 GB (beyond the room: it started only alone), the coast 16.76 GB, the steep square
8.36 GB; the box beside the steep square needed 30.24 GB, the coast beside itself 33.51 GB. The 167 Mpx box beside
itself is not among the rows; it needs 21.04 GB, and the second waits.

What it costs: where the grid fits at once and the rule takes blocks in files, the access files are written into
the work folder, where the grid at once wrote none (about 2 B a pixel of the grid, `ACCESS_DISK_BYTES`, which the
work folder's estimate counts whenever the mark is on); the stage's CPU seconds rise where more threads work for
fewer seconds (medians on Windows: the
box 48.7 -> 84.0, the coast 37.3 -> 56.9, Gozo at 2 m 10.0 -> 13.4, the Gozo 1 m square 6.2 -> 8.0; in the image
47.1 -> 80.6, 34.6 -> 54.9, 6.8 -> 11.6, 3.2 -> 6.8); a search beside another can be some seconds longer while the
neighbour's access stage works on all cores, and the neighbour finishes sooner (the steep square beside the box:
147.43 -> 151.01 s, +2.4 %, in the three turns a side of the table above and 149.85 -> 158.28 s, +5.6 %, in three
more on 2026-12-12; its anchors and pair search +2.6 to +7.4 s in every turn with the rule's pick; the box -19.9 %
and -17.8 %): for 18 to 23 s the box's 7 block workers and the steep square's 7 threads share the 7 CPUs
(docs/performance.md, "Blocks in files where the grid fits at once", "Two searches at once"); accepted by the user on
2026-12-12 as built. The memory count holds: the stage's rise above its
start stayed under the rule's count in every run (with the rule, on Windows: the box 5.27 to 5.50 GB of 8.38, the
coast 5.15 to 5.25 of 8.78, Gozo at 2 m 1.44 to 1.48 of 2.53, the Gozo 1 m square 0.70 to 0.75 of 1.29; in the
image the process's unique set alike, at most 5.42 GB of 8.38). The weight of the grid at once
was measured again on eight grids (heading 2's records): on Windows 0.993 at the safe side (the least of the
grids; median 1.095; a grid's runs spread at most 3.0 %; without each grid's first run 0.994, 1.093 and 1.5 %), in
the Linux image 1.064 (median 1.152; spread at most 4.1 %; each grid's slow first run left out, 1.077, 1.161 and
27.1 % with it); it stays 1.009, decided by the user 2026-12-11 ("Keep 1.009"). The other constants were fitted on
the same records and not changed (measured; docs/performance.md): `ACCESS_PASS_WORK` in files 0.292 at the safe
side and 0.237 the median on Windows, 0.310 and 0.217 in the image (0.228 today); the contention at 4 workers 1.98
and 1.49 on Windows, 2.16 and 1.63 in the image (1.26 today), its safe side set by splits of one block a worker.
The regression set's `--all` on the real cache, on the branch merged with `main` (2026-12-12, before the last
commits of words): its 109 entries ok, each checksum as before, R16 and R83 (the entry with `--access`) among them;
the entries run by name, R38, R112 and R113, ok too; R17 and R70 were not run. R83 takes blocks from memory with
and without the build, the same side and threads ("Access to anchors in blocks of 1726 m from memory on 6
threads"; 2026-12-12, one run each, on the development PC under the test lock's shared lane).
What was not measured: docs/performance.md, "Blocks in files where the grid fits at once", "Not measured".

**9. Waves.** A seventh build after the six, on its own branch; it changes `search.py`, `access.py` (`block_grid`'s
docstring) and `tests/test_access_search.py` only.

**10. Risks and rollout.**
- The prediction runs low for one block a worker (heading 2): a pick of that shape may gain less than its
  prediction (the Gozo 1 m square in files of 1 801 px on 4: predicted 0.75 of the grid at once, measured 0.91 to
  0.94 in the stage alone); none was measured slower than the grid at once.
- Two searches at once share the CPUs (heading 8).
- After the deploy, on the server: the coast of Gozo and the 167 Mpx box before and after; in the monitoring the
  step "2" of *Data and computing* and the worker's memory.
- Into `main` on the user's word, one squash commit; deployed by the user.

**11. Needs the user's word.** The deploy and the server's measurement; the budget's two values after it (8.2,
O6; answered 2026-12-13).

## 6. The order of building

### The merge and deploy order (the user, 2026-12-03)
Gate 2: "Order of merging: E1 with C1 (one build), C2's by-product, then C5, C6, C9; agents build in parallel
where the files allow. ... You can stop after any build." Gate 3 put C8 "After C5 (Recommended)": the order is
E1 with C1, C2's by-product, C5, C8, C6, C9. The deploys: "One at a time (Recommended)" (its option: "Each build
is deployed and measured on the server alone, so every gain or loss is known per build. Building goes on
meanwhile; only the deploys wait for your measurement."). Each build goes into `main` as one squash commit on
the user's word (section 7). 2026-12-11: a seventh build after the six, 5.7 (the user, 2026-12-09: "Build it");
it changes `search.py` (`access_way`), `access.py` (`block_grid`'s docstring) and `tests/test_access_search.py`
only.

### Who changes which file (from the prototypes' diffs and the builds' new parts)

| File | E1 with C1 | C2's by-product | C5 | C8 | C6 | C9 |
|---|---|---|---|---|---|---|
| `search.py` | `_lines`, `_pair_search`, `_open_anchors`, `sample_estimate`, `_estimate_check`, `_estimate_tiles`, the words of a lower bound | `prepare_data`, `work_bytes` | `_pair_search` | `WARD_SPOT_BYTES` | `_access_block_px`, `_access_grid`, the rule | `prepare_data`, `_share_rows`, `search_lines` |
| `linesearch.py` | `find_valid_lines` | | the three kernels, `free_directions`, `pair_chunk`, `_evaluated`, `_sink_lines` | | | |
| `sources/filling.py` | | the gap filling's removals | | | | the strips' passes |
| `samelines.py` | | | `Behind` | | | |
| `mapping.py` (and `grouping.py`) | | | | `_ward_sectors`, the kernel | | |
| `access.py` | | | | | all of it | |
| `obstacles.py` | | | | | | `obstacle_surface` |
| `warmup.py` | | | only if a search must be added | the kernel's call | a grid in blocks at two workers | |
| `jobs.py`, `metrics.py`, `locales/en.json`, `viewer/dist`, the Searches dashboard | the step, the codes, the texts, the metric, the panel | | | | | |
| `tools/` | | | `perf_line_funnel.py` | `perf_country.py` | `perf_access.py` | |
| `tests/test_sample_estimate.py`, `tests/test_metrics.py`, `tests/test_monitoring.py` | yes | | | | | |
| `tests/test_offline.py` | | yes | | | | yes |
| `tests/test_units.py` | | | yes | | | yes |
| `tests/test_same_lines.py` | | | yes | one name in the kernels' tuple | one name in the kernels' tuple | |
| `tests/test_public.py` | | | `test_numba_warm_up` | the same test's set; two sums with the constant | | |
| `tests/test_perf_line_funnel.py` | | | yes | | | |
| `tests/test_view_columns.py`, `tests/test_memory_sectors.py`, `tests/test_perf_slot_memory.py` | | | | yes | | |
| `tests/test_access_search.py` | | | | | yes | |
| `tests/test_filling.py`, `tests/test_obstacles.py` | | | | | | yes |
| docs/performance.md, docs/code-map/, the rule files | a section each, written when the build is merged | | | | | |

Where two builds meet in one file:
- **`search.py`: all six.** E1 with C1 and C5 both change `_pair_search` (new arguments; the reducer's thread);
  C2's by-product and C9 both change `prepare_data`; C8 changes one constant.
- **`linesearch.py`:** E1 with C1 (`find_valid_lines`' new argument) and C5 (the kernels and their callers).
- **`sources/filling.py`:** C2's by-product (removals inside the gap filling) and C9 (the same functions on
  threads).
- **`warmup.py`:** C5 (if at all), C8, C6. **`tests/test_public.py`:** C5 and C8. **`tests/test_same_lines.py`:**
  C5 writes the kernels' tuple; C8 and C6 each add a name. **`tests/test_units.py`** (C5, C9) and
  **`tests/test_offline.py`** (C2's by-product, C9).
By the workflow's rule (docs/agent-workflow.md: "Two agents never own the same file in one wave") no two whole
builds fit into one wave. The user's "agents build in parallel where the files allow" is met this way: a later
build's agent starts early on the files that no other build changes before its turn, with every new path
switched off by its default, and takes the shared files when the build before it is in `main`. How the early
starts are staged is the planner's.

### The waves

| Wave | Built and merged | May start or go on early, on its own files only |
|---|---|---|
| 1 | E1 with C1 (all its files) | C2's by-product: `sources/filling.py`, `tests/test_offline.py`. C5: `samelines.py`, `tests/test_same_lines.py`. C8: `mapping.py`, `grouping.py`, `tests/test_view_columns.py`. C6: `access.py`, `tests/test_access_search.py`, `tools/perf_access.py`. C9: `obstacles.py`, `tests/test_obstacles.py` |
| 2 | C2's by-product: takes `search.py` | C5, C8, C6, C9 go on |
| 3 | C5: takes `linesearch.py`, `search.py`, `tests/test_units.py`, `tests/test_public.py`, the tool and its test, `warmup.py` if needed | C9: also `sources/filling.py`, `tests/test_filling.py` (free since wave 2). C8, C6 go on |
| 4 | C8: takes `search.py` (the constant), `warmup.py`, `tests/test_public.py`, `tests/test_same_lines.py` (its name), `tests/test_memory_sectors.py`, `tests/test_perf_slot_memory.py`, `tools/perf_country.py` | C6, C9 go on |
| 5 | C6: takes `search.py`, `warmup.py`, `tests/test_same_lines.py` (its name) | C9 goes on |
| 6 | C9: takes `search.py`, `tests/test_units.py`, `tests/test_offline.py` | |

- A wave ends at the merge: the reviews clean and the user's word for `main`. **The next wave's building starts
  at that merge.** The user's deploy of the merged build alone and its measurement on the server hold back only
  the next deploy, never the building (the user: "Building goes on meanwhile; only the deploys wait for your
  measurement."). After the deploy of wave 2's build the user is asked for `box_mpx_max` and the budget's
  values; after wave 4 for `lines_max` (with the user's phone test).
- An agent that started early rebases onto `main` when its wave begins and runs every check again on that tip.
- Early work is at risk: the user can stop after any build, and a build stopped before its wave is not merged.
- E1 with C1 changes no test file of another build: `tests/test_access_search.py::test_the_access_stage_after_
  the_estimate` passes unchanged, because a pass that crosses the limit with its last part ends as today (5.1).
- Every build: its own worktree and branch from `main`, the prototype's branch as reading material only; a scope
  reviewer and a code reviewer at high effort before the merge (every build touches the search); for E1 with C1
  also the design reviewer (a text a user reads); for C5 and C8 an independent reference check on a real search
  (docs/agent-workflow.md, section 4: "a kernel"). The full pytest runs on the squash tree, alone on the disk.
- Measurements that read seconds or memory wait for the user's word that the PC is free.

## 7. Rollout

1. **Into `main`** only on the user's word, build by build: one squash commit with the stored-data line ("Stored
   data: none." for all six), the branch's commits under `history/<branch>`. Nothing is pushed or deployed
   unless the user asks.
2. **Deployed by the user.** No prototype goes to the server (the user, 2026-12-03: "After the builds").
3. **One at a time** (the user, 2026-12-03: "Each build is deployed and measured on the server alone, so every
   gain or loss is known per build. Building goes on meanwhile; only the deploys wait for your measurement.").
   The measurement: the same request once on the code before the deploy and once after it, when no other search
   computes. What to run and what to read per build is in the task's private notes; in the monitoring it is the
   dashboards *Data and computing* (seconds and CPU seconds per step and per stage of the line search, the
   funnel) and *Searches*, and the worker's memory. This file holds no number of the server, before or after.
4. **After C2's by-product is deployed** the user is asked again for `box_mpx_max` and for the budget's
   `memory_fixed_gb` and `memory_pixel_bytes`, with what was measured (the user's words of 2026-12-03). **After
   C8** the user is asked for `lines_max`, with C5's measurement of `LINE_BYTES`, C8's table and their phone
   test.
5. **A build that was not slower on the development PC and turns out slower on the server:** the user,
   2026-12-03: "Ask me each time" (its option: "I report the server's numbers and you decide then: revert,
   keep, or look for the cause first. Nothing is fixed in the specification.").
6. **The rules' new sentences.** Every build has something a later change must keep in step, and
   `.claude/rules/search-pipeline.md`, `sources.md` and `web-app.md` are at their size limit
   (`tests/test_instructions.py`). The user, 2026-12-03: "Cut older text" (its option: "Room is made in the full
   rule files by moving older bullets into docs/. No new file; each moved bullet is then no longer loaded
   automatically when its files are opened."). So no new rule file. The planner's reading of how: each build's
   close proposes which older bullets move and where in docs/ they go, and the user sees that proposal before
   `main` (a text that stops being loaded is a change of the instructions).
7. The docs each build writes: its section of docs/performance.md (the measurements, step by step), the
   module's docstrings, docs/code-map/, the area's rule (point 6), for E1 with C1 docs/monitoring.md and the
   known bug of the last tile's pixels.

## 8. What the user decided at gate 3, and what still needs their word

### 8.1 Decided on 2026-12-03 (gate 3; the user's words, each on the question named)

| The question | The user's words | Applied in |
|---|---|---|
| The rounding of "More than N" (two digits to the nearest would show 1 967 743 as "2 million") | "Down, two digits (Recommended)" | 5.1, headings 4, 6, 7 |
| When a refusal counts as "stopped" | "Only if work was left (Recommended)" | 5.1, heading 2 |
| A stopped refusal's code | "New codes (Recommended)" | 5.1, heading 4 |
| Refused estimates in the monitoring (asked again: the first option's premise was wrong) | "A step and a panel" | 5.1, headings 4, 5, 7, 10 |
| Which refusals the metric and the panel show | "All four refusal steps" | 5.1, headings 4 and 7 |
| The command line's sentence of a stopped refusal | "Yes, as proposed" | 5.1, heading 6 |
| How a build proves "not slower" | "Medians; noise passes (Recommended)" | section 2 |
| Whether the measure also holds for every stage a change touches | "Whole search and stages" | section 2 |
| How many unchanged runs make a day's spread, and a disturbed run | "Three runs, disturbed out (Recommended)" | section 2 |
| A build slower on the server | "Ask me each time" | section 7, point 5 |
| The order of the deploys | "One at a time (Recommended)" | sections 6 and 7 |
| The memory variant's sentence | "Yes, as written" | 5.1, heading 6 |
| The estimate's memory check reads the last tile's pixels | "Not now, a known bug (Recommended)" | 5.1; section 10 |
| C2's by-product: which design | "Each file after its last reader" | 5.2 |
| C6's "never more memory than today's way": against what | "Within the plan's count" | 5.5, heading 1 |
| C6: which count that is (the count first named is only the least the stage needs) | "The search's whole budget" | 5.5, headings 2, 7, 8 |
| C6: the two open-ground passes side by side | "Leave it out (Recommended)" | 5.5; section 9 |
| Two searches at once | "Measure here; it gates" | section 2; 5.3, 5.5, 5.6 |
| Two searches at once: which two | "Steep beside coast (Recommended)" | section 2 |
| Where the rules' new sentences go | "Cut older text" | section 7, point 6 |
| S2 (a search hands back the memory of its written files as it goes) | "Keep for later (Recommended)" | section 9 |
| `lines_max` and "More lines kept" | "Aim higher, specify C8" | 3.3; 5.4 |
| C8: which way | "Own in-place kernel" | 5.4 |
| C8: its place | "After C5 (Recommended)" | section 6 |
| C9: which searches get it | "Web and command line (Recommended)" | 5.6 |

Not the recommended option in seven of them: the panel, all four refusal steps, the plan's count and then the
whole budget, the gate of two searches at once, the older text cut, and C8.

### 8.2 Still open

Each of these is asked at its time; none holds the first build.

| Id | The question | Options | Recommendation | When |
|---|---|---|---|---|
| O4 | C8: where the kernel lives, and where SciPy's notice for the copied routine goes. `NOTICE` is a legal text: its words need the user's yes | the kernel in `grouping.py`, in a module of its own, or in `mapping.py` behind an import inside the function; the notice in `NOTICE`, or beside the kernel with a line in `NOTICE` | `grouping.py`; beside the kernel with a line in `NOTICE` | before C8 starts |
| O5 | A memory constant measured above today's: `LINE_BYTES` above 900 B in C5's build, or the sectors' table above 4 B a pair in C8's | the build stops; the user decides with the number | – | at that build's gate, only if it happens. 2026-12-09: it happened in the settings build (979 B in the Linux container by the 2026-12-06 reading); the user raised `LINE_BYTES` to 1 000 B |
| O6 | `box_mpx_max` and the budget's two values | by the server's measurement | – | after C2's by-product is deployed. 2026-12-09: `box_mpx_max` answered, 500 Mpx; the budget's two values asked after the build in which the access mark also weighs its blocks in files where its grid is made at once, built, deployed and measured (the user's "Evaluate the access rule first", then "Build it"). 2026-12-11: that build is built (5.7); its deploy and measurement come first. 2026-12-13: the budget's two values answered: 3.0 GB and 45 B a pixel, the user's word "3.0 GB + 45 B a pixel (Recommended)"; docs/performance.md, "The worker's shared memory budget". 2026-12-14: `box_mpx_max` raised again, 550 Mpx ("550 Mpx (Recommended)") |
| O7 | `lines_max` | by `LINE_BYTES`, C8's table and the user's phone test | – | after C8. 2026-12-09: answered, 3 million (`LINE_BYTES` 900 → 1 000 B, the user's choice of 2026-12-09) |
| O8 | C6: by how much a predicted gain must beat today's way before the rule takes the new one | from the build's table of predicted against measured | – | at C6's gate |
| O9 | Which older bullets leave the full rule files, and where they go | each build's proposal | – | at each build's close, before `main` |
| O10 | Section 3's two proposals: `area_km2_max` asked again after the first build is deployed and measured; one accepted long-line search measured before `max_length_max` is asked | yes; another order | as proposed | any time. 2026-12-09: the order answered, "Lines first, then both": `lines_max` first (answered the same day), then `area_km2_max` and `max_length_max` together, measured on the development PC at the share of two compute slots. 2026-12-14: both answered, 200 km² ("200 km² (Recommended)") and 3000 m ("3000 m for everything"); docs/performance.md, "The public site's `area_km2_max`" and "The public site's `max_length_max`" |

The ids O1, O2, O3, O11 and O12 were answered on 2026-12-03 and are rows of 8.1. The names of things that do
not exist yet (the two codes, the step, the metric, the parameter `more`, the new tests) are working names;
each is settled in its build's review.

### 8.3 Said to the user with a build's report (no question)
- With a line limit set, the stop compares the line limit alone: a request that only the memory would refuse
  still runs its whole pass (5.1). It bounds the gain.
- C9 buys its seconds with CPU seconds (5.6, heading 2).
- A whole search of E1 was never measured in the exclusive lane before its build (5.1, heading 8).
- Row-by-row proofs of `lines.arrow` hold within one platform (section 10).

### 8.4 Taken as read by this file (the planner's to correct)
`work_bytes` keeps its value (5.2); the neighbours' and the numbered fallbacks' files are removed and tested
(5.2); the prototype's grains, queue depth and kept parts are C5's starting values, and its kernels get the
lanes as an argument (5.3); the access stage's workers are the line search's threads (5.5); the threads of C9
travel as an argument (5.6); the agents' models.

## 9. Evaluated and not specified; parked

- **C2 as first briefed** (step 1 computed only where a tile reads it, or only near the area): the tiles' windows
  cover the whole box of the coast case (measured), so the first removes nothing there; following the area
  itself changes results, because three rules of step 1 work on the whole box (the gap filling's overall offset:
  34 of 50 filled gaps of the coast case take it; the uncertain shore; the access mark's whole-metre test).
- **C1 as first named** (per-anchor work once per area): at most 1.5 % of an accepted search beyond "defer", and
  it would move the funnel's counts (a tile's own step 2 is not one grid's at the tile's outer band).
- **F1** (another memory formula): frees nothing on coasts and refuses dense searches that fit. No change.
- **TBB as numba's threading layer** for C5: the same seconds as the own schedule (154.4 against 157.3 s on the
  development PC, 157.9 against 156.1 s in a Linux container; indicative), but a binary dependency under Intel's
  Simplified Software License, without a macOS or an ARM wheel, not found by numba until a library path is set,
  and another layer for every kernel. The user chose the own schedule.
- **Libraries for C8.** fastcluster's low-memory routine gave other sectors on 1 of 119 sets (a tie of merge
  heights broken another way) and has no wheel for the image's Python; its matrix form saves no memory.
  scikit-learn without a neighbour graph calls SciPy's routine (the same memory); with one it is another
  clustering. The user chose the own in-place kernel. **The cap of 10 000 spots** stays: no route drops it
  without changing results.
- **Inside C6:** the walks side by side (gate 2), and the two open-ground passes side by side (the user's "Leave
  it out"). **Inside C5:** a strided schedule (weaker: −12.9 % against −15.9 %).
- **The label array of step 1** (4 B a pixel of the box in memory): docs/roadmap.md, "Step 1's label array of
  the whole grid"; counted, not prototyped; the next ceiling of a wide box after C2's by-product.
- **Refusing before the sample:** no bound exists (the lines per anchor differ 19 times within one goal).

Parked, for the roadmap at the task's close. The first three were never offered at a gate; "left out" here
means "do not widen", not a decision against them:
- **One grid keeping the sample's free directions for its own pairs** (E1's "grid" mode): 0.4 to 3 s a circle
  (indicative), about 175 MB more on the largest circle (an estimate, never measured).
- **"Defer" for one grid:** the work is moved, not removed, and the progress bars' order would change.
- **The tile loop's free directions kept from the estimate's pass:** an estimate of 1.7 s on the coast and 9.4 s
  on the steep square; a file per tile in the work folder.
- **S2** (a search hands back the memory of its written files as it goes): the user's "Keep for later": a
  roadmap entry, looked at only after C2's by-product is deployed and measured on the server.

## 10. Found on the way

For docs/known-bugs.md and docs/roadmap.md at the task's close; none is fixed by these builds unless said.
- `_estimate_check` reads the last tile's pixels, not the largest's: the user's "Not now, a known bug"; its
  entry is written with the first build.
- An uncached numba kernel with a new name is invisible to `test_numba_warm_up` (closed by C5's build).
- `lines.arrow` of the same search differs between Windows and Linux on `main`'s own code (25 of 33 columns on
  the steep square, 3 on the circle; the CSV export and `profiles.arrow` are equal). The cause is not examined.
- `memory_needed` adds the sectors' term to the tile's grids, which may already be freed when the saving runs:
  a margin, not checked (found with C8).
- The estimate's pass copies every grid of a tile (`_tile_data`), water and coverage too, which its sample never
  reads; `helpers.downslope` is computed in both passes.
- `linesearch.evaluate_lines`' numpy part runs on the main thread (about 5 s of the steep square's step 3,
  indicative): the next serial part after the reducer.
- The flushes of step 1's memory-mapped grids take about 3.3 s of the coast case's step 1 on the development PC.
- The busy bar of a waiting search's card has no accessible name; "Running (n)" counts a ready search.
- A full pytest's temporary folder takes about 47 GB while it runs on the development PC.
