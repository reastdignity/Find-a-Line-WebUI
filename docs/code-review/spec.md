# Code review of the existing code: the specification

2026-11-15. The specification of a programme that reviews the code as it stands: for faults (performance,
reliability, security), for what makes future work costly (areas that need a refactor or a split), and for unused
code. Since 2026-11-14 every build is reviewed as a diff ([agent-workflow.md](../agent-workflow.md), section 4);
no module was ever reviewed as a whole. The bar is that of a specification: complete enough that a later session
runs it without new decisions; where a decision is still missing, it is listed in section 12, never hidden.

**Status (2026-12-18): stages 0 and 1 have run to their gates, and so have stage 2's first two groups** (the
paragraphs below). **Stage 0 ran to gate 1** (2026-12-14, at `main` a435535c, on the user's word for stage 0 only): the
tool is built, the map drawn, the leads, the measures and the digest made, the pilot run (section 8.2). Gate 1
was held the same day: the user's decisions are items 30 to 40 of section 12 (41 to 47 followed by
2026-12-15), and what is still open stands at
that section's head. No later stage had started then: each starts on a word of its own. Until 2026-12-14
the programme waited (the
user, 2026-11-15: "There is a lot of new features developed right now. For now. lets wait in its branch. Do not
start even stage 0").

**Brought up to `main` 5f512b8d on 2026-12-13**, on the user's word ("update the plan for code that was intruduced
since it creation."): 169 commits after the first map. The code in the units grew from 100,088 to 153,568 lines;
the unit map, the sweeps' place counts, the flows and the cost were made again (section 2 lists what changed). This
was a new map and new counts only: still no stage has run. The same day the user answered twelve of the open
choices (section 12) and the specification entered `main`.

**Added on 2026-12-14**, on the user's question: one catch-up for code that merges after the start (section 3.13),
with the ten choices it needed answered the same day (section 12, items 16 to 25). No stage had run then.

**Started on 2026-12-14**, later that day: the user gave the word for stage 0 ("prepare and measure") and answered
the three choices still open (section 12, items 1, 2 and 11). The start commit is `main` a435535c. The map was
drawn again at that commit and the counts that had moved were made again (section 2 lists what changed).

**The start moved on 2026-12-15** to `main` 1a5412f3, on the user's word (section 12, item 44): another task's
code had entered `main` before any sweep of stage 1 and before any read of the unit it changed. The map, the
counts and stage 0's leads were made again for what changed (section 2 lists it). Where this text names the
start commit without a date, it is 1a5412f3 from here on; a435535c is the commit stage 0 and its pilot ran at.

**Stage 1 ran on 2026-12-15 and 2026-12-16**, in two groups, each on a word of its own and each to its gate (the
security and deploy group, then the other 21 sweeps). What was found is private (section 4.1), but for two
known bugs the user chose to publish ([known-bugs.md](../known-bugs.md)). What the user
decided there for the programme itself is items 48 to 50 of section 12; the groups of findings left for later
are named, without their places, in [roadmap.md](../roadmap.md) ("Code review, stage 1: what waits").

**Stage 2's first group ran on 2026-12-16**, on a word of its own, to its gate. The order's first three units
(W1 to W3) and S4 waited for live branches that were changing their files (section 3.12), so the group read nine
units of the sources' area, each twice: D10, D2, D3, D11, D4, D12 and D15 at the start commit; D1 with the
pilot's high read at a435535c as its first (its files equal the start's) and its second read at the start
commit; D9 at `main` 0ad01f20, after the branch that was changing it had merged (item 53). What was found is
private (section 4.1). S4 still waited on 2026-12-17. What the user decided there for the programme itself is
items 51 to 54 of section 12; the
findings left for later are counted, without their places, in [roadmap.md](../roadmap.md) ("Code review, stage
2, first group: what waits").

**Stage 2's second group ran on 2026-12-17**, on a word of its own, to its gate: the public surface, W1 to W3.
The units had waited for two live branches (section 3.12): one merged on 2026-12-16 (0ad01f20); the other was
changing three of their files at the group's first start and merged on 2026-12-17 (7ddcd9bf, item 55). They
were read that afternoon at `main` 788a698a. Each half of W1 and of W2 (section 3.5) and W3's code were read
three times, by readers who saw none of each other's work: a first read; a wide read with its neighbours, per
half for W1 and W2 (item 57); and the stock skill, one run a code file (items 54 and 58). W3's catalogue of
texts was checked by a script (item 59). What was found is private (section 4.1), and stays so until its fix
is on the public site (section 3.11). The gate's letters were answered on 2026-12-17, the readers' questions
on 2026-12-18. What the user decided at the group's start and at its gate for the programme itself is items
55 to 60 of section 12; the findings left for later are counted, without their places, in
[roadmap.md](../roadmap.md) ("Code review, stage 2, second group: what waits").

## 1. How to read it

| File | Covers |
|---|---|
| `spec.md` (this file) | the decisions, the programme's stages and rules, what is written where, the helper tool, the gates, the cost, the risks, the open choices |
| [sweeps.md](sweeps.md) | the catalogue of stage 1: each fault family and flow, its evidence, where its places come from, what counts as a fault |
| [units.json](units.json) | the unit map, drawn at the start commit: every tracked file in one unit or in one group outside the units, with the reading order |
| [instructions/common.md](instructions/common.md) | what every agent of the programme holds to: the rules, the finding and its grades, the read account, the final message |
| [instructions/sweep.md](instructions/sweep.md), [unit-read.md](instructions/unit-read.md), [verify.md](instructions/verify.md), [unused.md](instructions/unused.md), [proposal.md](instructions/proposal.md) | the instructions of each kind of agent |
| [instructions/prepare.md](instructions/prepare.md) | the jobs that are not reviews: the tools' leads and the digest of stage 0, the ranking of candidates of stage 4 |
| [instructions/templates.md](instructions/templates.md) | the contract of a wave, a brief, a gate's report, the ledger |

The headings follow [line-volume/spec.md](../line-volume/spec.md): 2 Decision, 3 Behaviour, 4 Data, 5 Interfaces,
6 Files and pairs, 7 Screens, 8 Tests, 9 Acceptance, 10 Waves, 11 Risks and rollout, 12 Needs the user's word.

**Sources and how they are named.** The planning session of 2026-11-15 measured the code at `main` 47c5fa7 with
one-off scripts and five research agents; their reports are in the private folder
`local/code-review-2026-11-15/research/`, not in the repository. On 2026-12-13 the same scripts counted again at
`main` 5f512b8d: every count of the code in this folder is of that commit unless it names another. Also made again
on 2026-12-13: the past reviews' families (appendix A: ten readers tabulated the 227 reports written since) and the
traps of appendix C (read again by the session). The other research reports are of 2026-11-15. A number is measured
unless marked: "(reported)" is a research agent's count that the session did not repeat, "(estimate)" is the
session's arithmetic. Effort is Claude effort: low, medium or high. The user's decisions are quoted verbatim with
their date.

**Words.** A *unit* is a set of files that work together and that one agent reads in full. A *sweep* looks for one
fault family, or follows one flow, across the whole code. A *place* is one spot a sweep judges. A *lead* is a hint
from a tool, not a finding. A *packet* is what an agent is given. A *finder* is a sweep agent or a unit reader; a
*verifier* confirms or refutes its findings. A *card* is a unit's page for the higher-level review. The *digest*
is the short list, per area, of what is already known or decided. The *ledger* is the table of the programme's
progress. A *gate* is where the user decides. A *wave* is a group of agents working at one commit. *Late code* is
what a commit the user picks changed on `main` after the programme judged it; the *catch-up* is its one review
(section 3.13).

## 2. Decision

**The request (the user, 2026-11-15):** "Writing new data sources found a lot issues during review after agent
delivered its code. Scope of this session is to create a specification and architecture to start reviewing older
code - before introducing review agent into development process. Addtionally heigher level review for areas, which
might need code refactor, split into smaller modules etc. Focus of reviews is on performace, reliability, future
ease of development and security. Mark unsused (abandoned) parts of code. Work should be devided into managable
steps for agents, to not blow out of context. Additionally it will allow me to supervise at least partially output
and decisions of that work. Work with me to find solution, possible issues etc."

**Decided by the user (2026-11-15):**
- The scope: "Make it everything before starting mass review." Everything on `main` at the commit where the
  review starts, read as it stands. Nothing is left out for being new or already reviewed as a diff.
- The timing: "For now. lets wait in its branch. Do not start even stage 0". The specification waited on branch
  `code-review` until 2026-12-13, when it entered `main` on the user's word ("start 2 and 3", of the session's
  list: 2 the specification into `main`, 3 the open choices answered); no stage runs before the user's word.
- Agents at once: "5 is fine".
- On 2026-12-13: "update the plan for code that was intruduced since it creation." Read as: this specification, its
  map and its numbers made again for today's code. It is not the word to start.
- On 2026-12-13, asked whether the newer review reports should be tabulated now, as research only: "yes, tabulate
  them now"; and "list the traps". Both done (appendices A and C). Still not the word to start.
- On 2026-12-14, of a task whose branch is not in `main` yet: "Spain session most likel will not merge into main
  before code review of this session. Is it possible to do limmited review with a new parts only later on?" And,
  to the offer of a subsection for it: "yes, add it on a branch". Read as: the scope stays the code at the start
  commit, and code that merges later can get one catch-up, limited to what changed (section 3.13). The ten
  choices it needed were answered the same day, in four dialogs (section 12, items 16 to 25). It is not the
  word to start, and not a decision on which branches the start waits for (item 11).
- On 2026-12-14, later, in a dialog before the start: the start commit "Main at the session's start" (it was
  a435535c; no branch is waited for, and what merges later is the catch-up's); the depth "Tier 3"; the pilot "No
  pilot"; the supervision of stage 0 "Through to gate 1" (stage 0 runs to gate 1 without a stop before each step;
  `main`, a push and every open decision are still asked). The word to start stage 0, and only stage 0, came the
  same day with the prompt of the coordinating session.
- On 2026-12-14, in the coordinating session: shown the list of what the pilot was to measure and what real runs
  could give instead, the user asked "if pilot is useful, maybe run it?" and then chose "Full pilot": the pilot of
  section 8.2 runs as stage 0's last step. One row of that list was answered before and is kept: "Ask again after
  5 reads" (the unit's bound is put to the user again after the first five unit reads; section 3.5). Shown the
  pilot's plan with its size and three departures from section 8.2, the user chose "As planned, 22 runs", and of
  whether the pilot's reads of today's code and its sweep count as the programme's own: "Decide at gate 1". On the
  agents at once, said for that session: "Run up to 10 agents at once", then "you can run up to 20 agents at
  once".
- On 2026-12-14, at gate 1, in five dialogs after the pilot's numbers: "Second reader on tier 2" and "Stock on
  web, wide elsewhere"; "High for every read"; "Keep 3,500, budget 300,000"; "SW2 and the high reads"; "A
  short list in packets"; "Keep, with three changes" and "Any finding keeps the area"; "Capped items, overflow
  to search"; "Agent waves throughout"; "Keep, with 150 places"; and, of four changes to the instructions and
  the tool, all four. What each means: section 12, items 30 to 40. In the same dialogs the tool and stage 0's
  docs entered `main` on the user's word ("Both"). None of it is the word for a push or for stage 1.
- On 2026-12-15, after a fetch area for Spain and a raster inventory tool had entered `main` from another
  task: "Spain session merged into main, update code review programme plan to include it." Shown what that
  commit changes, measured with the tool, and three ways to include it, the user chose "Move the start to
  today's main": the start commit is 1a5412f3. It is not the word for stage 1.
- On 2026-12-15 and 2026-12-16, at stage 1's two gates and beside them: "Approve the three" (the defaults of
  section 7); "in the future run 20 agents at once"; "High" for the runs of SW5 and "High for all" for the
  second group's sweeps that named no effort. What each means: section 12, items 48 to 50.
- On 2026-12-16 and 2026-12-17, at the start and the gate of stage 2's first group and after it: "One wave, to
  the gate"; "2,500 in all, call lists"; "wait for merge of public-rates branch", then "Read D9 now, at
  0ad01f20"; "3,500 lines, 350,000 tokens"; "Go on as now"; "Both". What each means: section 12, items 51 to
  54.
- On 2026-12-17, at the first start of stage 2's second group: "All three wait"; "Through to the gate"; "Read
  again today"; "Per part, with neighbours"; "Per file, high, asked to only read"; "Code read, catalogue
  checked"; then "ok start w1-w3"; at its gate: "Both again". What each means: section 12, items 55 to 60.

**Taken as proposed** (the plan's assumptions, shown to the user on 2026-11-15 and not corrected):
- A review only reads. Every fix is a separate task through [agent-workflow.md](../agent-workflow.md).
- Tests are judged through the code they protect, not file by file.
- Study tools are judged only for "still needed". Only tools that write the cache or stored data, or run in CI,
  are read for faults.
- The public surface is reviewed in full again, not only what changed since the security review of 2026-10-28
  ([roadmap.md](../roadmap.md), "Stage 4: public website").
- Agents never touch the live site or a data provider. Security findings stay private until fixed and deployed.
- Finders and verifiers are Opus 5.5; Fable only for the higher-level synthesis if it proves hard.
- The agents of a wave share one read-only snapshot worktree at the wave's commit. This departs from the
  project's rule of one worktree per agent; the reason is that these agents change nothing.
- The method's docs are public like the rest of the repository; findings and the unused-code register are not.

**Where this specification differs from the plan the user approved on 2026-11-15** (each for the user to see):
- Agent runs, by depth: about 115, 140 and 185 (the plan: 75, 95, 125). Three causes: the sweeps' places were
  counted after the plan (that alone gave 85, 105, 135), the code grew by half until 2026-12-13, and the user added
  a sweep and the check of the diagrams.
- Section 12 had 15 items, twelve of them answered on 2026-12-13 (the plan: 10 choices). Added: 11 the start, 12
  how a refactor's steps enter `main` (a new choice), 13 two offers at the close, 14 the bounds this specification
  set on its own, 15 whether the pages' layout and accessibility get a sweep (the question of when the newer
  reports are tabulated stood here and is answered). Ten more (16 to 25) came with section 3.13 on 2026-12-14
  and were answered that day. The last three open ones (1, 2 and 11) were answered at the start, with three
  more (26 to 28), and two in stage 0 itself (29 and 30). Gate 1 added ten (31 to 40); seven came after it
  (41 to 47).
- Every unit of tier 2 is read twice, by readers of two kinds, and every unit read runs at high effort: the
  user's choices at gate 1 (section 12, items 31 to 33). The plan had one read a unit, a second reader for one
  unit in ten, and medium effort outside the search, stored data and the public surface.
- A catch-up for code that merges after the start (section 3.13): the plan had none. Added on 2026-12-14 on the
  user's question. Its agent runs are not in the numbers above: they follow the user's pick (section 10).
- Four files are read by two agents, not five: `tools/obstacle_study.py` is a study tool, judged in stage 3.
- No fault that is not fixed is named by its place: this folder is public.

**What the update of 2026-12-13 changed** (`main` 0e711bb to 5f512b8d):
- **The map:** 62 units (before: 42); 1,263 tracked files, 551 of them in units (913 and 444). Seventeen units are
  read in tier 2 (12), 32 more in tier 3 (21). Units that passed 3,500 lines were divided: the sources' readers,
  indexes, layers and framework, the result's core and panels, the app's core, the source and UI tools. `saving.py`
  is gone (a run's text files are exported from the store).
- **New code with its own units:** the access mark (`access.py`, S5); the catalogue of Asia (D14); the data server
  ("the mirror": `deploy/mirror/`, its publishing tool, its client; X2); the test infrastructure (T12); the
  generators of committed tables (T13); the mirror's tools (T14, T15).
- **A new flow, FL11:** the data server, from publishing to the client that reads it. It is a second server on the
  internet beside the public site, so the deploy sweep (FL7) reads it too.
- **Flows widened:** share links and demo runs opened parts of the site to visitors without an account (FL2);
  countries held off the public site (FL1); the limits before the pairs and the worker's shared memory budget
  (FL1, FL5); the store as a run's only lines (FL4); the renewal of a cached index (SW3).
- **Places:** every count of [sweeps.md](sweeps.md) made again. The largest moves: "must stay in step" bullets 123
  (55), handlers that catch `Exception` 160 (80) or `ValueError` 246 (144), rounding calls 928 (666).
- **The past reviews' families, made again** the same day on the user's word: 227 reports, 1,033 findings (appendix
  A). The order of the sweeps follows them, SW6 became the sweep of error paths (the largest family in product
  code), and two sweeps are new: SW12 (a guard that exists and a path that skips it) and SW13 (Windows: held files,
  case, junctions, bracketed paths). The 39 design-review reports were not tabulated.
- **The traps of appendix C** were read again in today's code: all hold, four are new.
- **The standing process** gained a design reviewer for screens
  ([agent-workflow.md](../agent-workflow.md), section 4): a fix task of this programme that changes a screen gets
  one too.

**What the re-check of 2026-12-14 changed** (`main` 5f512b8d to the start commit a435535c: six commits):
- **The map** was drawn again: 1,276 tracked files, 551 of them in 62 units, 725 outside. No file changed its
  owner and no unit passed 3,500 lines (the largest read by one agent has 3,368; `search.py`, 3,916, is read as
  two halves).
- **Counts made again** by the same script: three of the sweeps' place counts moved by one or two
  ([sweeps.md](sweeps.md): SW5, SW6, SW10); the known bugs are 77 entries (76); `monkeypatch.setattr` 1,728
  (1,721).
- **The reviews since 2026-12-13** were tabulated (appendix A): four reports, 19 findings. The order of the
  sweeps stays.
- **The digest** was made by six agents, not the four planned: its sources measured 1.35 MB, and one reader
  takes about 320 KB.

**What the move of the start on 2026-12-15 changed** (`main` a435535c to 1a5412f3: five commits, four of them
the programme's own tool and docs; the fifth changed two tools, their tests, one rule file and docs):
- **The map** was drawn again: 1,292 tracked files, 557 of them in 65 units, 735 outside. `tools/cdd_fetch.py`
  grew from 1,532 to 3,901 lines and is now a unit of its own (T15), read as two halves like the four large
  files before it. Its former companions and the new `tools/raster_inventory.py` are the new unit T18 (2,834
  lines, tier 3). The programme's own helper, `tools/review_*.py` (5,406 lines), is in the map as T19 and T20:
  by the standing rule for tools (it writes no cache or stored data and does not run in CI) it is judged in
  stage 3 only. That placing is this specification's application of the rule, not a word of the user's; the
  helper was reviewed as a diff when it was built.
- **Counts made again** by the same script ([sweeps.md](sweeps.md)): the tools' counts moved in eight sweeps'
  places (the largest: handlers that catch `ValueError` 272, before 247; `raise` with an f-string 800, before
  770; rounding calls 949, before 928; the "must stay in sync" bullets 134 in 15 of 21 rule files, before
  123 in 14 of 20). With the tool and the new map, the commit that brought the fetch area holds 133 places
  over eleven sweeps; the list shown to the user, made with the old map, in which the new file had no unit,
  said 112 over nine.
- **Stage 0's leads** (ruff, vulture, jscpd) and the helper's unused-code scans were made again for the
  seven Python files that changed; the digest got the items of the new rule file and the new docs. The
  traced full pytest ran again at 1a5412f3 on the user's word (item 47), set up as stage 0's: 6,592 passed,
  7 skipped, and the same 14 tests failed as in stage 0's traced run (they fail under tracing only; the
  suite without tracing passes them). From its data the "never run" leads of the four units whose code
  changed were made; in the 61 other units the two runs give the same never-run functions. Not made
  again: the tools closed by item 38; the viewer's tools (no viewer file changed); the structural measures
  of section 3.9, whose table still holds the counts of the earlier commits (the tool computes them at the
  start commit when stage 4 is prepared).
- **The pilot's runs that count** (item 30): the two unit reads hold, no file of theirs changed. Of the rows
  the pilot's SW2 judged, eleven lie in `tools/cdd_fetch.py`, two of them in functions that changed: those
  two verdicts no longer hold (section 3.13's rule for earlier verdicts), the other rows' do. The tool lists
  ten places of SW2 in new or changed code at the new start (one of the two is among them; the other's
  write moved into new functions, which are): they form a small part of their own in stage 1. The option
  shown to the user had said that the new code touched none of the pilot's files: wrong for SW2.
- **Cost:** tier 3 has two more unit reads (T15's second half, T18) and about 3,400 lines more (estimate
  from the map's lines).

**Why (the evidence of 2026-11-15).** The 17 code reviews written since 2026-11-14 hold 67 findings in freshly
delivered code: 38 confirmed by a run, 7 "fix before merge", none withdrawn as false (reported). Eleven reach into
older code: 3 are faults of older code itself, 2 mixed, 6 say the same fault sits in the older code beside the new
one. The findings come in families (appendix A), which is why the programme sweeps before it reads. On 2026-11-15
about 86 % of the code had been written before the reviewers existed; everything added since was reviewed as a
diff, so on 2026-12-13 at most about 56 % of the code has never been reviewed at all (estimate), and none of it as
a whole module. What guards the code today: about 4,100 offline test functions in 256 test files, 114 pinned
regression searches, the truth check, CI (pytest on Linux and Windows, the viewer's strict type check, `pip-audit`,
`npm audit`, a Docker smoke test, the mirror's stack). Not present: a Python linter or type checker, a dead-code
tool, a coverage tool, any review of whole modules.

## 3. Behaviour

### 3.1 Principles
1. **Reading only.** A review changes nothing in the repository. Every fix, removal or refactor is a separate
   task, on the user's word.
2. **Tools count, agents judge.** Unused names, untested lines, long functions, duplicates and the lists of places
   come from tools and scripts, before any agent reads. Every scan runs on the tracked files of one named commit
   (`git ls-files`), never on the folder tree: `.claude/worktrees/` holds other checkouts that would give false
   hits.
3. **Sweeps before reads.** One agent looks for one family everywhere; units are read in full afterwards, for what
   has no signature.
4. **One agent, one bounded job.** A sweep over a prepared list of places, or one unit read in full with a
   prepared packet. An agent accounts for what it read and what it did not.
5. **A finding names a failure.** A concrete input or sequence and its consequence, the standard of the standing
   code reviewer ([agent-workflow.md](../agent-workflow.md), appendix B). A separate verifier confirms each serious
   finding by a run, or refutes it.
6. **Risk first, a gate after every stage.** Stopping at any gate leaves the most valuable part done. Each gate
   shows what the last stage found per agent run, so the user sees when the yield drops.

### 3.2 Stages and gates

| Stage | What happens | Gate: the user decides |
|---|---|---|
| 0 Prepare and measure | the re-check of this specification; the tool; the unit map at the start commit; leads and measures from tools; the digest; the pilot | gate 1: the unit size, the effort per area, which tools stay; a first look at the structural measures (the depth was chosen at the start: tier 3) |
| 1 Sweeps | the 25 sweeps of [sweeps.md](sweeps.md), then verification | two gates (security and deploy first, then the rest): per family one fix task, later, or not a fault |
| 2 Unit reads | one unit per agent in the order of [units.json](units.json), waves of up to 20 (section 5.1), then verification | one gate per area: each serious finding |
| 3 Unused code | candidates checked against dynamic use, into a register | per group: remove, keep or freeze |
| 4 Higher-level review | measures and cards give candidates; one proposal and one check of it per candidate | which proposals get a specification, and when |
| The catch-up (once, after stage 2 and before stage 5; section 3.13) | the code that merged after the start: the units that waited, the late code and late places of the commits the user picks, its new unused-code candidates, then verification | before it: which commits; after it: each serious finding, and the new unused-code groups |
| 5 Close | what flows back into the development process | what joins it |

### 3.3 Stage 0: prepare and measure
In this order; each step's output is in the private folder (section 4.1).
1. **Re-check.** `main` will have moved again (169 commits in the four weeks to 2026-12-13). Read again
   [known-bugs.md](../known-bugs.md), the roadmap's "Decisions" and "Deferred", and the families' evidence in
   [sweeps.md](sweeps.md); correct what no longer holds. Tabulate the code-review reports written since 2026-12-13
   by family, as appendix A was made (one reader takes about 23 reports in full; the 227 of the four weeks before
   took ten), and correct the order of the sweeps where the evidence moved. Name the start commit with the user.
   The start is best placed after the large feature branches have merged, so that findings do not move under their
   fixes. What merges after the start: section 3.13.
2. **The tool** `tools/review_units.py` (section 5.3), built as an ordinary task: a worker, a scope reviewer, a
   code reviewer. Its brief is written from section 5.3.
3. **The unit map** drawn again at the start commit: `check` names every tracked file without an owner; the
   coordinator places each, and splits a unit that passed 3,500 lines.
4. **Leads from tools** (appendix B), each run once at a pinned version through `uvx`, `npx` or a binary, with no
   keys in the environment (no `ESRI_API_KEY`, no provider keys): nothing is added to `pyproject.toml`,
   `package.json` or CI. One agent runs them and saves their output per file and per unit
   ([instructions/prepare.md](instructions/prepare.md)). The traced full pytest (coverage.py) runs in the test
   lock's heavy lane.
5. **The structural measures** of section 3.9, computed by the tool, as one table per area for gate 1.
6. **The digest**: about 60 lines for each agent's file (first written as at most 60 an area; on 2026-12-14
   the capped files came to 43 to 131 items an area, and 416 items that did not fit went into a second file an
   area; the user at gate 1, item 36: a reader's packet holds its area's capped items, and the overflow rides
   along as a second file to search), each item with an id (`K-` a known bug, `D-` a decision, `P-`
   measured and not taken, `X-` deferred or parked), made by four agents (six on 2026-12-14: the sources measured
   1.35 MB, and the search area got two files)
   ([instructions/prepare.md](instructions/prepare.md)) that each read named sections of
   [roadmap.md](../roadmap.md), [performance.md](../performance.md) and [known-bugs.md](../known-bugs.md) (77
   entries and about 205 KB at the start commit: read by its entries, not whole) and add no opinion. An item of the
   digest is never a finding; a finder marks a match instead of dropping it.
7. **The pilot** (section 8.2), then gate 1.

### 3.4 Stage 1: sweeps
[sweeps.md](sweeps.md) is the catalogue. A sweep is one question and a list of places made by the tool (a search
or the syntax tree), split over several agents when one run cannot judge them all (in the pilot a run judged
the about 150 rows of its part: section 8.2). Its findings are one family, so they become one fix task, often
one shared helper instead of many patches, and one guard that keeps the family from coming back: a bullet in the
area's rule, a test, or a lint rule. The agent's instructions: [instructions/sweep.md](instructions/sweep.md).

### 3.5 Stage 2: unit reads
- **Units.** [units.json](units.json) holds 65 units of about 1,350 to 3,400 lines (drawn at 1a5412f3).
  Seventeen are read in tier 2, 33 more in tier 3 (section 10); two are read by the deploy sweep, one is data
  checked by name, twelve are judged in stage 3 only: study, measuring and media tools and the programme's
  own helper. Five single files (`search.py` and `tools/cdd_fetch.py` with 3,900 lines each, `web.py`,
  `jobs.py`, `country.py`) are read by two agents each, as the halves
  `<unit>a` and `<unit>b`, cut at the name the map gives; `create_app` (one function of 1,525 lines) is cut
  between two groups of its routes, its opening part travelling with the second half. Every half gets the whole
  file's outline: each function's signature and first docstring line.
- **Outside the units** (the map's `outside`): tests and the viewer's test pages are judged through the code they
  protect; the 37 scripts
  under `docs/` (`docs-code`) are judged in stage 3 only; `config` (the lock and package files) is covered by the
  dependency leads of stage 0; generated files, prose docs and instruction files are not reviewed, and a
  difference between them and the code is reported where it is met.
- **The packet** (made by the tool): the files at the wave's commit; the code-map section and the rule file by
  path and line range; the area's digest (its capped items, and what did not fit them as a second file to
  search: item 36); the leads of the tools that stay in packets (item 38) and the sweeps' verdicts for the
  unit's files; the
  signatures of what the unit calls outside itself and the places that call it; the tests that run it; its
  partners in "must stay in step" pairs.
- **The budget:** a run under 350,000 tokens (the user at stage 2's first gate, item 51; 300,000 from gate 1,
  item 34, until then). The estimate had been 150,000
  (30,000 to 45,000 tokens of code, 15,000 of packet and rule, the rest for following calls); the pilot's reads
  of today's code with their packets reached 214,000 to 291,000 (section 8.2). The ledger records each run's
  tokens as the harness reports them: the largest context the run reached. A run far above the budget is
  suspect. At stage 2's first gate the unit's bound is put to the user again, with the tokens and
  the cut reads of the first five unit reads, for the units still to read (the user, 2026-12-14: "Ask again after
  5 reads"; asked on 2026-12-16: item 51).
- **The read account.** The agent lists per file the functions it read, one line "what could fail here" for each
  function over 40 lines, and a closing line with the counts ([instructions/common.md](instructions/common.md)).
  The tool compares the account with the map. A report without the closing line was cut. A unit not read in full
  is split and given to a new agent: it is never reported as reviewed, and an agent that ran out of context is
  never resumed (one stopped by a usage limit is). A unit is tried twice; then it goes to the user.
- **Claims across units.** What a unit assumes of code outside it ("the caller has checked the range") is written
  as a claim addressed to that code. The verifier of that code's area checks it like a finding.
- **A second reader.** One unit in ten is read again by an independent agent. The overlap of the two sets of
  findings estimates how many faults stay unfound.
- **A second reader of another kind for every unit of tier 2** (the user at gate 1, items 31 and 32, after no
  arm of the pilot found half of the known faults): the stock `/code-review` skill for the public surface (W1
  to W3), a *wide read* by the programme's own reader for the other fourteen: the unit together with its
  neighbours, as the pilot's wide arm read (about 2,500 lines there). The stock skill runs small scripts of its
  own accord, outside the test lock, where a finder of the programme may run one existing test: its runs are
  allowed on the snapshot only, and each of its transcripts, its forked runs' too, is scanned afterwards for
  what it opened and ran. The rules of these second reads (the user, 2026-12-15, item 45): a wide read's
  neighbours come from the packet's call lists (what the unit calls outside itself and what calls it) and
  are named in the wave's contract; a unit that is itself above 2,500 lines is read alone; a second read
  hands back findings, claims and the read account only, not the ten riskiest functions and not a card;
  second reads run at high effort; and the one unit in ten above is not read a third time in tier 2: that
  reader stays for tier 3. This specification's own: a second read's finding in a neighbour's file goes to
  that file's unit, and a second reader is given none of the first reader's findings and not its card. Since
  2026-12-17 W1 to W3 get a wide read too, beside the stock skill (the user, item 54): the wide reads of W1
  and W2 go per half, each with its own neighbours (item 57), W3's is its code with its neighbours, its
  catalogue of texts checked by a script (item 59), and the stock skill runs once a code file at its level
  high, asked to only read (item 58). The search's units get the stock skill beside their wide read (item 60;
  which units: left open there).
- The agent's instructions: [instructions/unit-read.md](instructions/unit-read.md).

### 3.6 Verification
- A verifier, a second agent with a fresh context, takes about ten grade A and B findings of one area as claims,
  without the finder's reasoning. It confirms each by a small script or test in its scratch folder, run through
  the test lock, or refutes it (the input is not reachable; a guard exists upstream; a test shows the behaviour is
  meant), or marks it known (a digest item covers it), or says "not checkable" and why. Grade C findings are not
  verified and are marked so.
- Web-side claims are checked on a local app with a scratch data folder, or a local compose stack: never on the
  live site.
- The coordinating session re-derives two or three findings per wave itself (the standing rule of
  [agent-workflow.md](../agent-workflow.md), "The session's review").
- A finder does not confirm its own findings: it would double its context, and an own confirmation is less
  independent. It may run one existing test to settle a doubt.
- The agent's instructions: [instructions/verify.md](instructions/verify.md).

### 3.7 The four lenses

| Lens | Judged where | Rule |
|---|---|---|
| Reliability | sweeps SW1 to SW13, FL1, FL4 to FL6, FL9, FL11; every unit read | the checklist is the families of the past findings (appendix A) |
| Security | sweeps SW5, FL2, FL3, FL7, FL8; units on a trust boundary | checked only on a local test stack; findings private until fixed and deployed (section 3.11) |
| Performance | sweep FL10; unit readers note hypotheses | a hypothesis names where the cost is, why, its scale and the measurement that would decide it. It becomes a finding only after a before and after with the tools of [performance.md](../performance.md) under the exclusive lock, with equal results, and only for those the user picks. Nothing from that document's "measured and not taken" lists is raised again |
| Ease of future development | the unit cards and the measures, then stage 4 | no style findings: only what makes a change costly or risky, with its measure |
| Layout and accessibility of the pages | sweep FL12 | outside the four lenses of the request; added on the user's word of 2026-12-13 ("One more sweep"); measured first, judged by the design reviewer's checks ([design-review.md](../design-review.md)) |

### 3.8 Stage 3: unused and abandoned code
- **Candidates** come in stage 0: from tools (vulture, ruff, the coverage data, knip, the compiler's unused flags,
  deptry) and from the tool's own scans: settings and `SearchParams` fields read nowhere, locale keys without a
  use, styles without a use, metrics without a panel, modules nothing imports, and for every file of `tools/` (76
  tools on 2026-12-13, 30 of them new since the first map) what refers to it (docs, rules, tests, CI, code). Unit
  readers get their unit's candidates and judge them while reading; five to seven agents take the rest by
  category.
- **A tool's answer is not enough here**: [instructions/unused.md](instructions/unused.md) holds the checklist of
  dynamic uses (routes as nested functions, subcommands chosen from `sys.argv`, source families reached through
  `FAMILIES`, locale keys built at run time, names used only from JSON or YAML, viewer exports used only by Python
  tests) and what an agent must record before it may say "unused".
- **Verdicts:** unused; used only by its own tests; used only by tools; kept for old stored data (which, since
  when); a record of a past measurement; public interface; used on a live branch; not unused (the dynamic use,
  with its place); cannot tell (and what would settle it).
- **Tools** fall into four kinds: operational (a rule or a doc names it for verifying), generator of committed
  data, record of a published number, dead. A record's number came from its commit's code, so running it on
  today's `main` would not reproduce it. Records are frozen (the user, 2026-12-13: "Freeze them"):
  removed from `main`, the code map names the commit that holds each, their tests leave every full run.
- **"Mark" means a register** the user decides on, group by group (remove; keep, with a one-line reason in the
  code; freeze; later; not unused), at most about 25 rows per gate: not comments in the code. The register is
  private; what reaches the repository is the removals and a short record of the decisions.
- **A removal** is one branch per group: the code, its tests, its texts and styles, and its mentions in docs, rules
  and code maps in one commit; an option or an endpoint in a commit of its own, as a behaviour change. Shown with
  it: the full pytest with only the removed test ids gone (`tools/test_times.py compare`), every regression
  checksum unchanged if search code was touched, the viewer's build, and `uv lock` and the Docker build if a
  dependency went. Code kept for old stored data is removed only on the user's explicit word.

### 3.9 Stage 4: higher-level review
**The diagrams first** (the user, 2026-12-13: "Check and merge first"): before any proposal an agent checks the
architecture diagrams of branch `flow-chart-docs` against the code of that day and corrects them; they enter `main`
as a task of their own, and the proposals start from them.

**Measures**, computed by the tool on the tracked files of the start commit, each printed with that commit:

| Family | Measure | Definition | Known noise |
|---|---|---|---|
| Size | code lines | per file and function, without docstrings and comments (the house style writes long ones); nested functions per function | numba kernels are long on purpose: their own column |
| Size | branching | ruff's complexity rules, one-off | kernels; validators |
| Change pressure | task churn | squash commits of `main` that touch the file or function (`git log -L`) | sweeping commits: those touching more than 30 files are left out (the bar is measured at 20, 30, 50) |
| Change pressure | co-change | pairs of files in one squash commit, without docs, `viewer/dist`, locales, `tests/regression.json` | tasks of mixed scope |
| Change pressure | branch overlap | per file: pairs of tasks whose `history/<branch>` lifetimes overlapped and that both touched it | only tasks with a tag have a span: the coverage is printed |
| Change pressure | append-only hot spots | files whose commits mostly add inside one list, by tasks that overlapped | real growth, such as new sources |
| Cost to agents | context of a change | per past task: the bytes, at its parent commit, of the files it touched, the rules whose `paths:` match them, and its code-map file; median and 90th percentile per area | bytes are not tokens; past tasks, not future ones |
| Cost to agents | pairs | bullets under "Must stay in sync" per rule, and per file the bullets that name it; pairs across languages apart | one bullet can hold several pairs |
| Cost to agents | rule pressure | a rule file's bytes of its 16,000, counted as `tests/test_instructions.py` counts (six of the 20 rule files are above 15,700; new scoped rules take the overflow) | none |
| Cost to agents | rule gaps | tracked files of an area that no rule's `paths:` matches (46 of the 76 tools) | deliberate for one-off tools |
| Cost to agents | structure pinned by tests | `monkeypatch.setattr` targets per module (1,728 in all at the start commit; 545 on 2026-11-15); tests that read source; tests that import test modules | many patches are healthy seams |
| Cost to agents | test cost of a change | per module the wall time of the test files that import it (`tools/test_times.py`) | fixtures that dominate |
| Other | duplicates | jscpd on non-test code, at three sizes | parametrised code |
| Other | docs drift | names in backticks in rules, code maps and the README that the code no longer has | prose words in backticks |
| Other | fault density | confirmed findings per 1,000 lines, from stages 1 and 2 | depends on what was read |

Left out on purpose: composite maintainability scores, class cohesion, comment density, churn per author.

**Candidates.** A file or an area is a candidate when it is in the top tenth of at least two of the three
families (size, change pressure, cost to agents; the measures under "Other" support a proposal, they do not
select), a unit card says "split" or "redesign", and the roadmap plans no rewrite of it. The cut-off is measured
first (the top 10 % against 20 % against a fixed bar such as a function over 150 lines), with the number of
candidates each gives; the user may add or veto. A synthesis agent ranks the candidates from the measures and the
cards ([instructions/prepare.md](instructions/prepare.md)); it reads no code. In tier 1 there are no cards:
candidates come from the measures and the sweeps.

**A proposal** per candidate ([instructions/proposal.md](instructions/proposal.md)): one agent reads the area's
measures, its cards, its rule and code-map entry and an outline, and in full only what it proposes to move (at
most about 6,000 lines); a second agent checks the proposal against appendix C and the live branches. One page:
the problem in numbers; the target modules, what crosses each seam, the import direction, which rule's `paths:`
gains which files; the steps, each a pure move or a pure rename with its own "behaviour change: none" and
stored-data line (the roadmap's rule: "A commit is either a refactoring or a behaviour change, never both"); the
verification of each step; the cost; the live branches that must land first; the gain and how it is measured after
the next tasks in the area.

**Tests as structure.** Measured for the suite: wall time per test file under `--dist loadfile` (a whole file runs
on one worker, so the largest file sets the floor of the parallel run), set-up against call time, tests per file,
modules imported per test file, helpers imported across test files, append-only lists in tests. Proposals this can
lead to: the largest test files split by concern, in step with any split of the module they test; shared app
builders in one helper module; each source family carrying its own expectations instead of shared lists.

The user picks which proposals become specifications, each a separate task.

### 3.10 Stage 5: close
What flows back, each on the user's word:
- the families that hit most, as checklist lines of the standing code reviewer
  ([agent-workflow.md](../agent-workflow.md), appendix B), with the lenses it lacks today (performance, security
  beyond access rules, deploy, unused code);
- for each family fixed, its guard (a rule bullet, a test or a lint rule);
- which of the tools join CI, from their measured noise (each is a new dependency: the comparison of appendix B is
  repeated at that day's versions, the user decides);
- the agent types of section 5.4;
- whether the digest stays as a maintained document;
- a summary of the results without security details, the roadmap's entries, the known bugs; it names what the
  catch-up left to the standing reviewers (the commits not picked, the branches not merged by then);
- a `SECURITY.md` and GitHub's private vulnerability reporting (the user, 2026-12-13: "Both, at the close"), after
  the programme's own security findings are fixed.

### 3.11 From a finding to a fix
- **Routing.** "Fix" findings of one family or one area become one fix task through
  [agent-workflow.md](../agent-workflow.md): branch, worker, scope reviewer, code reviewer, for a screen also the
  design reviewer, squash on the user's word. Other outcomes: the roadmap; [known-bugs.md](../known-bugs.md); a
  bullet in the area's rule; "decided, not a fault", which enters the digest so no later agent raises it again.
- **Again on today's `main`.** A finding names file, function and commit. Before its fix it is checked on the
  current `main` (the function's diff since the finding's commit; the verifier's script run again).
- **The test first.** The verifier's script becomes the fix's test: it fails before and passes after.
- **Results.** Fixes that keep results leave every checksum as it was. Fixes that change results are grouped per
  area on a branch of their own, so the regression set is re-baselined once per group, on the user's decision; a
  kernel fix also needs the truth check ([truth-check.md](../truth-check.md)).
- **Order within a module.** Fixes first, then removals of unused code, then a move-only split, each after the live
  branches of that module have merged. A finding's file and line move with a split; its function name stays. A
  refactor's steps enter `main` one by one, each its own small branch and squash commit (the user, 2026-12-13:
  "Each step its own commit").
- **Security.** The repository is public, and the server takes its code from GitHub (`deploy/vps.sh update` pulls
  after CI): a fix is public from its push until the server's update. So a security finding about the public site
  stays in the private folder; its fix's commit message and test names say what changes, not how to exploit it;
  push and update follow each other at once. A grade A security finding stops the programme: the user gets it the
  same day, with the options (a setting, an nginx rule, or the patch brought to the server before the push). The
  same holds for the data server, which is updated in its own way (docs/mirror-hosting/spec.md).

### 3.12 Order by risk
The sweeps in the order of [sweeps.md](sweeps.md): security and deploy first, then the families with the most
evidence, then the rest. Then the units in the `order` of [units.json](units.json): the public surface (W1 to W3);
stored data and the sources' shared layers (S4, D1 to D4, D9 to D12, D15); the search, its kernels and the access
mark (S1 to S3, S5); then, in tier 3, the rest. A unit that a live branch is changing waits until that branch has
merged; the ledger marks it. It is read at the catch-up at the latest (section 3.13).

### 3.13 Code that merges after the start
The scope is the code at the start commit (section 2). The programme runs for weeks and `main` moves meanwhile: a
branch that was not ready at the start merges later, and its code has then been seen by its own diff reviewers
only, unless a later wave happened to read it. One catch-up asks the programme's questions of such code, limited
to what changed.

**What is the user's here and what is not.** The user chose ten options on 2026-12-14 (section 12, items 16 to
25); below they are quoted by their names. Every other rule of this section is this specification's proposal,
written to make those choices workable, and the user corrects it like the rest: what counts as changed and what it
is compared with, how new and moved files are treated, what is left out, the ids, the tool's forms.

- **When.** Once, at a commit of `main` the user names (the *catch-up commit*), after the unit reads and before
  the close ("Once, before the close"). A branch that has not merged by then stays with the standing reviewers;
  the close's summary names it.
- **The list.** The tool's `changed` lists every commit of `main` after the start commit up to the catch-up
  commit (a task is one commit there): its changed code in the units, as lines, functions and units; its places
  per sweep; a rough cost by the rule of section 10. Files outside the units (tests, docs, generated files) do not
  count. The programme's own fix tasks are not listed ("Leave them out": each had its reviewers and a second
  round; section 11, risk 19); the ledger has a row for each with its commit on `main`. The programme's other own
  commits (the helper tool, removals of unused code, a refactor's steps) are listed, marked as its own. The user
  picks the commits to catch up ("You pick from a list"); `changed --picked` then prints the pick as a whole, and
  that cost is the one that holds: runs are counted per unit and per area, not per commit. A commit not picked
  stays with the diff review it had.
- **Changed, and late.** Code is *changed* when its text at the catch-up commit differs from its text when the
  programme judged it: for a unit's read, at the commit the unit was read at (a wave's commit can lie after the
  start); for a sweep's place, at the commit the sweep ran at. The ledger holds both. Code that did not exist then
  is changed too. It is *late* when a picked commit changed it. Both are counted by function, not by file or by
  branch: a function, a method or a nested function, each by its own lines (a changed nested function does not make
  the function around it late); the statements of a module or of a class outside any function are one block each.
  Code that moved, or was renamed, with its body as it was is not changed; code that moved and also changed is
  compared with what it was where it stood before. Where a file has no functions (a shell script, a workflow, a
  stylesheet, a catalogue's data) the changed lines count, with the block around them. Late code is read as it
  stands at the catch-up commit, never as a diff: what a diff shows, its reviewers saw.
- **A unit that waited** (`in flux`, section 3.12) and was not read since is read in full at the catch-up commit,
  as stage 2 reads it, if its tier is read: whether its branch has merged or not, and whether or not the user
  picked that commit ("Read it whole anyway"). It is the unit's first read, owed by the scope. Its card is kept
  with the others: stage 4 uses it if it has not run yet, and is not made again if it has. Its verdicts on the
  unit's unused-code candidates go into the register; where one speaks against a group's decision already taken,
  the catch-up's gate shows it.
- **A unit already read** that holds late code: one agent reads the late functions and blocks, with the file's
  outline, the unit's earlier card and findings, and the places that call the late code. This departs from
  principle 4's unit read in full; the earlier full read is what it stands on. Where more than about a third of the
  unit's lines are late, the whole unit is read again, as a unit read ("Whole unit above a share"). This
  specification counts the lines a picked commit added or changed, not the whole length of a function it touched,
  over the unit's lines at the catch-up commit. For a file read as two halves the share and the read are each
  half's. Only units that were read.
- **New, deleted and split files.** `check` at the catch-up commit names every file without an owner and every
  pattern that owns nothing; the coordinator places each in a copy of the map made for that commit, in the private
  folder. A file of a unit that the unit's read did not hold is changed code of that unit, except what moved into
  it with its body as it was. A new unit made by a picked commit is read in full if its kind is read in the chosen
  tier. Study tools and the other kinds that only stage 3 judges are not read for faults.
- **Units read by a sweep or checked by name** (the deploy units, the dashboards' data) get the catch-up as that
  sweep's late places, or as the same check by name over what a picked commit changed.
- **The sweeps.** A place is late when what it names is late: the function; for places that are not functions the
  catalogue's box or the script; for SW1 the rule's bullet, or any place the bullet names (the bullet goes to the
  run of the area whose code it names first). `places <sweep> --since` lists them, from the sweep's signature and
  from the places stage 1's agents added by hand. For the six sweeps whose places are a chain (SW3, FL1, FL5, FL6,
  FL9, FL11) the coordinator checks the chain against the late functions: a late function on it, or a new one that
  belongs on it, is a place. A sweep without a late place does not run. A sweep with many late places keeps a run
  of its own. The smaller lists are grouped by code ("Group small lists", "By code"): the late places of one area
  of [units.json](units.json) go to one agent, whatever their family, up to the places one run judges; the agent
  reads each late function once and asks the question of every family that names it. This departs from principle
  3's one family per agent, for lists too short to fill a run. No run of late places proposes a guard: the
  families' guards were proposed in stage 1 ([instructions/sweep.md](instructions/sweep.md)). FL12 is not part of
  the catch-up ("Leave FL12 out"): its places come from measuring the pages, and a screen changed after the start
  had its design reviewer in its own task.
- **Unused code** ("Faults and unused code"). Everything that gave stage 0's unused-code candidates runs again at
  the catch-up commit ([instructions/prepare.md](instructions/prepare.md)), except deptry (item 46): the tools,
  the traced full pytest among them in the test lock's heavy lane ("Run it again"), and the helper tool's own
  scans of section 3.8. Of their
  candidates the catch-up takes those that the start's list did not hold and that lie in late code, or that lost
  their last use in a picked commit; a file of `tools/` that a picked commit added is asked "still needed" like the
  others. A reader of late code gives its verdict on those in its code, as an input; one agent judges them all by
  [instructions/unused.md](instructions/unused.md), and its verdict is the register's. The user decides per group
  at the catch-up's gate.
- **Not made again:** the measures of stage 4 and its proposals hold for the start commit; no refactor proposal
  is drawn for late code. Nor are stage 0's other leads run again: those for likely bugs, for duplicates, for the
  shell scripts and the workflow, and for secrets.
- **Earlier verdicts.** A sweep's verdict on a place whose code changed since the sweep ran, through any commit,
  no longer holds: the packets leave it out. An earlier finding on changed code is checked again as section 3.11
  says.
- **Then as always:** a verifier on the grade A and B findings (section 3.6: by area, or one batch with the digests
  of its areas where the findings are few), one gate for the catch-up's findings, fix tasks by section 3.11. The
  ledger holds a row per run, with the catch-up commit: `late-<unit>` for a read of a unit's late code (also where
  it widens to the whole unit), `late-<area>` for a run of late places (`late-<area>-p<k>` where an area needs
  several), `late-<sweep>` for a sweep's own run; a unit that waited keeps its id.
- **One bound of its own.** "About a third" is the chosen option's. From how many late places a sweep keeps its own
  run was this specification's guess: half of what one run judges. At gate 1 the user joined it to the starting
  values of item 14, at 75 late places: half of the 150 rows a sweep's run judged in the pilot (item 35). A run
  of late places takes up to 150 (item 39).
- **The cut-off.** What merges after the catch-up commit is the standing reviewers' alone, with the checklist
  lines the close gives them (section 3.10). There is one catch-up, so that the programme ends.

## 4. Data

**Stored data: none.** The programme changes no cache layout, run or database of the app. Each fix task states
its own stored-data decision, as every task does.

### 4.1 Where things are written
- **Committed, so public:** this folder (`docs/code-review/`); later a summary of the results. CLAUDE.md's Docs
  list and [agent-workflow.md](../agent-workflow.md) each point here with one line.
- **Private:** `local/code-review-<start date>/` of the main checkout: the user's words (`user-inputs.md`), the
  contracts and briefs, the digest, the tools' leads, every finding, the cards, the unused-code register, the
  ledger, the gates' decisions (`gate<n>/decisions.json`), the pilot's known answers.
  `local/code-review-2026-11-15/` holds the planning session's research and its one-off scripts.
- **Scratch:** an agent writes to `C:\fal\cr-<id>\` and names the files in its final message; the session copies
  them into the private folder. Where an agent cannot write, its final message carries the whole content.
- **Never:** a security finding about the public site or the data server in a committed file, a commit message, a
  test's name or [known-bugs.md](../known-bugs.md) before its fix is deployed; coordinates of private places; keys.

### 4.2 The finding, its grade, the read account
Defined once, in [instructions/common.md](instructions/common.md): the finding's fields (a JSON file per sweep or
unit, checked by the tool's `validate`), the three grades with their examples, the read account and its closing
line, the form of the final message.

### 4.3 The card, the register, the ledger, the digest
- **The card** of a unit: twelve fields, at most 40 lines ([instructions/unit-read.md](instructions/unit-read.md)).
- **The register** of unused code: one row per item with its id, category, path and symbol, verdict, the evidence
  record, the proposal and its group ([instructions/unused.md](instructions/unused.md)).
- **The ledger**: one row per sweep part and unit: id, commit, state (planned, in flux, running, returned, read in
  full or cut, verified, at the gate, decided), counts by grade, tokens, the agent's id, the files
  ([instructions/templates.md](instructions/templates.md)); the catch-up's runs have rows of their own, and
  each fix task has a row with its commit on `main` (section 3.13).
- **The digest**: section 3.3, step 6.

## 5. Interfaces

### 5.1 Who runs what
- **Agents.** General-purpose agents started by the coordinating session; Opus 5.5 at the unit's `effort` of
  [units.json](units.json): high for every unit that is read (the user at gate 1, item 33; until then medium
  by default, and high for the search, stored data and the public surface, the standing rule). Up to 20 at once
  (the user on 2026-12-15, item 49: "in the future run 20 agents at once"; before that 5, "5 is fine", with up
  to 20 allowed for stage 0's session on 2026-12-14, said for that session).
  A wave of that size can run into the account's usage limit, so a stop is
  expected now and then: an agent stopped by a limit is resumed with `SendMessage` and keeps what it read.
- **The coordinating session** runs one area (10 to 12 agent runs), writes the ledger and a handoff, and ends. It
  reads final messages and the ledger, not code, except for its spot checks.
- **The snapshot.** A wave's agents read one worktree made by the session, detached at the wave's commit:
  `git worktree add --detach .claude/worktrees/code-review-w<N> <commit>` (its exit status checked, never piped;
  `npm ci` in its `viewer` when a viewer unit needs Node, never through a junction). After each agent
  `git status --porcelain` there must be empty. Removed at the wave's end. The built-in worktree isolation of
  agents is not used: it branches from the repository's default branch, which is not `main` here.
- **The engine.** Agent waves with a contract and briefs ([instructions/templates.md](instructions/templates.md)),
  as in [agent-workflow.md](../agent-workflow.md), for the whole programme (the user at gate 1, item 37: "Agent
  waves throughout"). A workflow script per wave (read, then verify, with findings checked against a schema)
  was the option for stage 2, and is not taken.

### 5.2 What an agent gets and gives
- **Gets:** the contract of its wave, its brief, its packet, the instruction file of its kind and
  [instructions/common.md](instructions/common.md). The area's rule loads by itself when the agent opens one of
  its files; the brief names it anyway. What loads is the main checkout's copy of the rule, not the snapshot's
  (seen in the pilot): where the snapshot is not at `main`'s commit, the brief names the snapshot's copy and
  says that it holds (item 40; [instructions/templates.md](instructions/templates.md)).
- **Gives:** its findings file, its read account, for a unit its card, and a final message of at most 20 lines.
- **The packet** is a folder, `packets/<id>/` of the private folder, written by the tool's `packet`: `job.md`
  (the unit's or the sweep part's id, the commit, the files with their line ranges, for a half its boundary,
  and per file the number of entries the read account counts);
  `outline.md`; for a sweep `places.md` (file, function, line); `digest.md` (the area's capped items; what did
  not fit them, the digest's `<area>-more.md`, rides along as `digest-more.md`, to search: item 36);
  `leads.json` (the leads, for these files, of the tools that stay in packets: item 38); `verdicts.md` (the
  sweeps' verdicts for places in these files); `calls.md` (the signatures called outside the unit, and the
  places that call it); `tests.md`; `pairs.md`; `candidates.json` (the unused-code candidates). For a read of
  late code (section 3.13) also `late.md`: the late functions and blocks with their
  line ranges, the unit's earlier card and findings, and the places that call the late code; `candidates.json`
  then holds only the new candidates in that code. For a run of late places, `places.md` names for each row the
  sweeps that ask of it. A sweep part's packet, and a run of late places like it, carries in `digest.md` only
  the digest lines that concern its own places, the areas' other items in `digest-more.md`, to search, and
  only the leads that concern its places (items 40, 42 and 43; the pilot's carried its areas' whole digests
  and leads to read, 249 KB a packet).

### 5.3 The helper tool: `tools/review_units.py`
Built in stage 0 (2026-12-14) by a worker (section 12, choice 3), with a scope review and four rounds of code
review: the command line and four modules beside it (`tools/review_*.py`, which enter `main` as a commit of
their own, on the user's word, beside this text), with tests on small made-up trees;
standard library only, so it adds no dependency. No library does this: it is glue over `git`, Python's `ast` and
the map. Its options beyond this table are in its `--help`.

| Command | Does |
|---|---|
| `check [--commit C]` | expands the map's patterns over the commit's tracked files; names every file with no owner or two, every pattern that owns nothing, every rule or code-map name that does not exist; exit status 1 on any |
| `sizes` | per unit: files, lines, bytes, an estimate of tokens; per file the functions with their line ranges (Python by `ast`; the viewer by the compiler already in `viewer/node_modules`) |
| `measures` | the table of section 3.9, per area, with the commit |
| `unused [--commit C]` | the tool's own scans of section 3.8 (fields read nowhere, locale keys, styles, metrics, modules nothing imports, what refers to each file of `tools/`), as candidates per unit; at the catch-up commit again (section 3.13) |
| `places <sweep>` | the places of a sweep by its signature in [sweeps.md](sweeps.md), as file, function and line, grouped into parts one run can judge; for a sweep without a signature, the chain the coordinator wrote, in the same form. With `--since C --picked <commits>` (C: the commit the sweep ran at): only the late places of section 3.13, from the signature and from the places stage 1's agents added by hand |
| `changed --since C [--commit D] [--without <commits>] [--picked <commits>]` | for the catch-up (section 3.13): every commit of `main` after C (the start commit) up to D, without those named, each with its changed code in the units (functions and blocks, their lines, by unit), its places per sweep and a rough cost. With `--picked`: the pick as a whole: per unit the late functions and blocks and the share of its lines that are late (the lines a picked commit added or changed), the late places per area and sweep, the cost by section 10's rule. Changed is judged against the commit the ledger holds for the unit's read or the sweep's run (text that differs or is new; a function by its own lines; a move or a rename with the body as it was is no change; Python by `ast`, the viewer by its compiler, other files by changed lines) |
| `packet <unit or sweep part>` | writes the packet of section 3.5; for the catch-up's ids that of section 3.13 |
| `validate <findings file>` | the fields and grades; the read account against the map, for a read of late code against the list of `changed --picked`; the closing line |
| `ledger` | adds or updates a row; prints the table |

**Changed after gate 1** (a second build task, in `main` on 2026-12-15, with a scope review and a code review;
the third bullet as a third, small build task changed it the same day, on the user's answers of items 42 and
43):
- `validate` reads an account in the form of [instructions/common.md](instructions/common.md), the form the
  pilot's readers wrote (item 40). So that a reader copies the numbers instead of counting, `packet` prints in
  `job.md` the files and, per file, the entries the account counts.
- `packet` writes the digest's overflow as the second file (item 36) and only the leads of the tools that stay
  (item 38; `--all-leads` gives all).
- A sweep part's packet is made by its places (item 40): the leads that lie in a place's function (for a
  place outside any function, within five lines of it; the whole file's leads where the place is a whole
  file, as in FL7, or the file has no outline of functions), and in `digest.md` the digest items that name a
  place's file, its module in a dotted name, or its function. Every other item of its areas rides along in
  `digest-more.md`, to search (item 42); `--digest-matched-only` leaves those out, for a check. Which items
  name a place, and that option, are the tool's own, not the user's words. A run of late places in the
  catch-up follows the same rule for its digest (item 43), and for its leads too: that half is this
  specification's reading of "Same as a sweep part", since the question put to the user spoke of the digest.
- The catch-up's places a run default to 150 (item 39), and the bound of section 3.13 follows that number.

The one-off script that drew [units.json](units.json) (`local/code-review-2026-11-15/scripts/unit_map.py`) is the
model of `check`: patterns with `**` (any path) and `*` (within one folder); an exact path beats a pattern, then
the pattern with more fixed characters wins.

### 5.4 Agent types, later
`.claude/agents/` can hold the finders' and the verifier's instructions as agent types (model, effort and a tool
list fixed in the repository for every session; a finder's list without Edit, Write and web access). Offered at
the close, once the instructions have proved themselves (section 12, choice 8): a type works only after it is on
`main`, and a session started before the folder existed does not see it.

## 6. Files and pairs
- **This folder:** `spec.md`, `sweeps.md`, `units.json`, `instructions/` (eight files).
- **Must stay in step:**
  - [units.json](units.json) and the tracked files of the commit the review runs at (`check`);
  - the finding's fields in [instructions/common.md](instructions/common.md) and the tool's `validate`;
  - the sweeps' ids and signatures in [sweeps.md](sweeps.md) and the tool's `places`;
  - the stages of section 3.2 and the ledger's states;
  - the late code `changed --picked` lists and the account of a catch-up read (`validate`); the catch-up's ids in
    section 3.13, [instructions/common.md](instructions/common.md) and the ledger;
  - the rules for agents in [instructions/common.md](instructions/common.md) and the contract's rules of
    [agent-workflow.md](../agent-workflow.md), section 2 (the same rules, less those of a build).
- **No rule file is added.** `.claude/rules/` is for areas of the code; four rule files have under 20 bytes left
  of their 16,000. A fixed family's guard is one short bullet in its area's rule, or in a scoped rule beside it
  where the area's rule is full (the project's way since 2026-11-24), or better a test.

## 7. Screens
- **A gate's report**: one page ([instructions/templates.md](instructions/templates.md)): what was read (units,
  commit), the counts by grade and lens, each grade A and B finding in one or two lines with the verifier's verdict
  and a proposed outcome, what was not covered, and at most about 15 lines that need the user's letter. Grade C
  findings appear as counts with the file to open. Estimates are marked; every number has its source.
- **Defaults the user approves once:** grade C goes to the register of findings; a confirmed grade B becomes part
  of its area's fix task; a grade A is shown the same day, not at the gate. Approved on 2026-12-15, at stage
  1's first gate, for the later gates (section 12, item 48).
- **The ledger's table**, printed by the tool.
- **A private interactive page** for the triage of the findings that are not about security (the user, 2026-12-13:
  "Page plus an interactive list"): each finding marked fix, later, known bug or not a fault. Security findings are
  shown in the terminal only.

## 8. Tests

### 8.1 Of the tool
Its own pytest on made-up trees: a file without an owner, with two; a pattern that owns nothing; a findings file
with a missing field, a wrong grade, a read account that names a function the map lacks; a closing line missing.
Since the second build (section 5.3): accounts in the shapes the pilot's readers wrote, as made-up copies, and
the two examples of [instructions/common.md](instructions/common.md) as they stand.

### 8.2 Of the method: the pilot
The method is tested before it is spread, against faults whose answers are known.
- **Known answers.** About four old trees whose faults are known: parents of review-fix commits kept under
  `history/*` tags, and parents of past fix commits that came with a test. Each is exported without history (`git
  archive`) into a scratch folder, without the docs that name the fault, and the comments naming it are taken out:
  about 12 to 15 known faults (estimate). Plus entries of [known-bugs.md](../known-bugs.md) that a reader can see,
  withheld from the digest: about 6 of its 13 entries on 2026-11-15; it has 77 at the start commit, so the pilot
  can pick more, and from the units it reads. Candidate commits are named in the planning session's private
  research; the coordinator picks them in stage 0. The key stays with the coordinator, in the private folder, and
  is in no committed file: an agent must not be able to read it.
- **Live.** Two units (one group of routes of `web.py`; `sources/net.py` with its neighbours) and one sweep
  (SW2), which also reports how many places one run judged.
- **Compared.** The stock `/code-review` skill on a path (first confirm that it takes a whole file and works on an
  exported tree); this specification's instructions at medium effort; the same at high; a unit of 1,000 lines
  against 2,500.
- **Numbers at gate 1.** Known faults found per arm; the share the verifier confirms; functions not read; tokens
  per run; the user's verdict on ten findings, which calibrates the grades. With about 20 known faults the arms
  can differ by chance: the numbers are indicative, and the user picks the arm and the unit size from them.
- About 16 agent runs (estimate).

**As it ran (2026-12-14).** The user first chose no pilot, then the full pilot (section 12, item 2). Before it
started the user chose its size ("As planned, 22 runs": 23 ran, and two more looked for the known answers; the
estimate was 16) from a plan that named three departures from the text above: the stock skill on two of the
old trees, not on all; the unit sizes compared at about 1,250 to 1,450 lines against 2,500, because the units
in which faults were known came out at 1,076 to 1,630 lines; and the two units of today's code holding one
known bug between them that a reader can see whole. Whether the pilot's reads of today's code and its sweep
count as the programme's own, the user decides at gate 1 ("Decide at gate 1"; decided there: section 12,
item 30).
- **The known answers:** four old trees (two parents of fix commits that came with tests, two commits that a
  code review had read before their fixes), exported without history; 20 known faults, of which their key
  calls 17 visible from the unit alone. The readers got an outline and no commit, repository path, digest or
  lead; each transcript was checked afterwards for paths outside its tree. One agent matched the findings to
  the key under shuffled names.
- **Known faults found:** this specification's instructions at medium effort 7 of 20, at high 9 of 20 (7 and 9
  of the 17); every hit of medium was a hit of high. A wide unit of about 2,500 lines at medium: 4 of 15, where
  the narrow units found 5. The stock skill at high: 5 of 13, where high found 5 and medium 3; it found two
  that no other arm found, and it runs code of its own accord, outside the test lock. All arms together: 13 of
  20. Section 9's bar (half of the known faults) was not met over the 20; over the 17 high alone met it.
- **Reads:** every one of 14 read accounts was complete, at 1,076 to 2,521 lines. A read's largest context
  (what the harness reports as its tokens) was 123,000 to 218,000 on the old trees and 214,000 to 291,000 on
  two units of today's code with their full packets; high cost about a fifth more than medium and took about
  twice as long.
- **The sweep SW2:** three runs judged every row of their parts (about 150 rows each; the tool's list, later
  made one place per file written, has about 350 places against the 449 rows judged). The session read 9 of
  the "fine" verdicts of one part in the code: 8 right, 1 arguable.
- **Today's code:** of the pilot's part on today's code this file holds the sizes above and nothing else:
  whatever a run of the programme says of the code as it stands is private (section 4.1) and goes to the user
  at a gate.
- **Not measured as planned:** the known bugs held back from the digest (one was visible whole in its unit;
  no reader found it); the user's verdict on ten findings was asked at gate 1, and the user left it to the
  coordinating session (section 12, item 41).

### 8.3 Of a fix
Each fix task follows [agent-workflow.md](../agent-workflow.md): the verifier's script as the failing test, the
full pytest on the final tree, the regression set where results could move.

## 9. Acceptance
- **This specification:** a later session can start stage 0 from this folder alone; the map names every tracked
  file of its commit exactly once (checked on 2026-12-13 at 5f512b8d: 1,263 files, 551 in 62 units, 712 outside;
  drawn again on 2026-12-14 at the start commit a435535c: 1,276 files, 551 in 62 units, 725 outside; and on
  2026-12-15 at the moved start 1a5412f3: 1,292 files, 557 in 65 units, 735 outside; every test,
  rule and code-map file a unit names exists).
- **Stage 0:** `check` passes at the start commit; the pilot's numbers replace every estimate of section 10.
- **The pilot's bars** (proposed; guesses until measured, so the user sets them at gate 1 from the numbers): the
  chosen arm finds at least half of the known faults, else the method changes before it is spread; the verifier
  confirms at least half of the grade A and B findings, else read-only findings are verified before the user sees
  any; every read account is complete; a run stays under 150,000 tokens. At gate 1: the first bar was not met
  over the 20 known faults (section 8.2), and the user's change of the method is the second reader of another
  kind on tier 2 (section 3.5); the run's bar is 300,000 tokens (350,000 since stage 2's first gate, item 51);
  the other two stand.
- **A unit counts as reviewed** only with a complete read account and its closing line.
- **A finding reaches a gate** as grade A or B only with the verifier's verdict.
- **The catch-up:** `check` passes at the catch-up commit; every unit that waited, of a tier that is read, has
  its complete read account; all late code in a unit that was read is in a read account; every late place has a
  verdict for each sweep that names it; every new unused-code candidate the catch-up takes has a verdict.
- **Each gate** shows the confirmed findings per agent run of its stage, beside the earlier stages', so the user
  can stop where the yield no longer pays. The rule of thumb (the user at gate 1, item 35: "Any finding keeps
  the area"): after two units in a row of one area with no finding at all (a grade C counts as raised, an A or
  B must be confirmed), the area's remaining units are offered for skipping. Before gate 1 the proposal was:
  two units in a row without a confirmed grade A or B finding.
- **Gain of a refactor:** the measures "branch overlap", "context of a change", "rule pressure" and "test cost of
  a change" computed again after the next ten tasks in the area (estimate of the number), against their values
  before.

## 10. Waves

| Stage | Agent runs (estimate) | Notes |
|---|---|---|
| 0 | 25 (9 without the pilot); 37 as it ran | the newest reviews tabulated 1; the tool's worker and two reviewers 3; the leads 1; the digest 4 (6 ran); the pilot 16 (23 ran, and two agents that looked for its known answers); one scope reviewer of the specification's update |
| 1 | 68 | 60 finder runs by the place counts of [sweeps.md](sweeps.md) and 8 verifier runs; the least certain number: the pilot's sweep measured the places one run judges (about 150 rows), and the 60 are not counted again from it (below) |
| 2 | 27 in tier 2, 70 in tier 3 | tier 2: 17 units in 20 runs, 5 verifiers, 2 second readers; tier 3 adds 32 units in 33 runs, 7 verifiers, 3 second readers. Gate 1 adds a second reader of another kind for each unit of tier 2: about 20 runs more (estimate; below) |
| 3 | 7 | by category |
| 4 | 13 | the diagrams checked against the code 2; one synthesis; five candidates with a proposal and its check each |
| 5 | 2 | docs |

| Tier | Covers | Agent runs (estimate) | Effort | Machine |
|---|---|---|---|---|
| 1 | stages 0, 1, 3, 4, 5: no unit reads beyond the pilot | 115 | medium | light; one traced full pytest in the heavy lane |
| 2 | tier 1 and the unit reads of the public surface, stored data, the sources' shared layers and the search (40,500 lines) | 140 | high | light |
| 3 | tier 2 and every remaining unit read once (viewer, country layer, catalogue, the tools that write data or run in CI; 80,500 lines more) | 185 | high | light |

Each tier is a prefix of the next; the user chose tier 3 at the start (section 12, item 1). The plan the user
approved on 2026-11-15 said 75, 95 and 125 for the tiers; the first specification said 85, 105 and 135 once the
sweeps' places were counted; the numbers here follow the code of 2026-12-13, which is half as large again. They
grow with the code:
the later the start, the larger the programme. A research agent of the planning session
took 66,000 to 414,000 tokens; a sweep or a unit read was expected at 100,000 to 200,000 (estimate; what the
pilot measured: section 8.2; the budget since gate 1: section 3.5). Verifiers use
the test lock's shared lane, one at a time; measurements of speed hypotheses use the exclusive lane, for the few
the user picks; no full pytest runs before the fix tasks, except the traced ones of stage 0 and of the catch-up
(item 24).

**After gate 1** (2026-12-14; the tables above are not made again, and both numbers here are the estimates of
the options shown to the user): the second readers of tier 2 add about 20 runs to tiers 2 and 3; the pilot's
runs that count (item 30) save about 5. Every unit read runs at high effort, which cost about a fifth more
tokens than medium in the pilot. Stage 1's 60 finder runs are not counted again from the about 150 rows a
run judged: the session that prepares stage 1 does that. The moved start (2026-12-15) adds two unit reads to
tier 3 and one small run to SW2 (estimate). Item 45 takes tier 2's two independent second readers of the
table above away.

**The catch-up** (section 3.13) is not in these tables: its size is the user's pick from the list, which shows the
cost first. The rule (estimate): one read run per unit that was read and holds late code and per new unit, a unit
read whole again counting as in stage 2; one run of late places per area that has them, more where they pass what
one run judges (the pilot's number), and one per sweep that keeps a run of its own; two runs for the unused code
(the tools, then the agent that judges the new candidates); one verifier per about ten grade A and B findings, at
least one. A unit that waited is counted in its tier already. For scale: a pick that changes about 3,500 lines in
two units of one area, both read before, comes to about 6 runs (2 reads, 1 of late places, 2 for unused code, 1
verifier). The machine: light, and one more traced full pytest in the heavy lane.

**Sessions.** One coordinating session per area: stage 0; the sweeps in two; then one per group of units of
[units.json](units.json)'s order; stage 3; stage 4; the catch-up (more than one session where the pick is
large); the close. Each starts from the ledger and the last handoff.

## 11. Risks and rollout
1. **`main` moves.** A finding names file, function and commit and is checked again before its fix; units in flux
   wait; what merges after the start gets one catch-up (section 3.13).
2. **Too many true but small findings.** Grades, defaults, one page per gate, families instead of lists.
3. **False findings.** A failing input is required; the verifier; the digest grows with each "not a fault".
4. **The same model family wrote the code.** Tools' leads, fresh-context verifiers, known answers as the measure
   of what the method misses. A blind spot shared by all of them stays possible.
5. **The repository is public.** Section 3.11, "Security".
6. **Pinned results.** Result-changing fixes grouped; refactors move-only.
7. **Fixes, removals and refactors of one module.** The order of section 3.11.
8. **Usage limits and lost context.** Waves of up to 20 (section 5.1), agents resumed after a limit, the ledger,
   one area per session.
9. **An agent skips part of its job silently.** The read account and its closing line, compared with the map.
10. **Agents touching live things.** The rules of [instructions/common.md](instructions/common.md).
11. **A false "unused".** The recorded checks of [instructions/unused.md](instructions/unused.md), the search on
    live branches, "cannot tell" as a valid verdict, the user's decision per group.
12. **Stale docs mislead.** Intent comes from code, tests and rules first; a difference between docs and code is
    a grade C finding.
13. **Coverage data are partial.** Numba kernels are invisible to it; tests that need Node, Edge or the `tui`
    group must run for the data to count.
14. **Grades drift from agent to agent.** The examples of [instructions/common.md](instructions/common.md); the
    ten verdicts of section 8.2 (item 41); regrading only with the verifier's evidence.
15. **Yield falls from area to area.** Section 9's rule of thumb; the user can stop at any gate.
16. **This specification ages while it waits.** It names files and functions rather than lines where it can; the
    map was a draft until the start; stage 0 began with the re-check. Measured once: in the four weeks to
    2026-12-13 the code grew by 53 %, 20 units had to be added, and the cost rose by a third.
17. **One-off tools from the network.** Pinned versions; no keys in their environment; their output is a lead,
    never run as code.
18. **A moved file loses its rule.** Each proposal says which rule's `paths:` gains which files and the rule's
    bytes after.
19. **A fix brings a new fault.** In the 227 reports of appendix A, 87 were later rounds on a build already
    reviewed, and they raised 340 new findings, 25 of them "fix before merge": faults the first review missed, and
    faults the fixes brought. So a fix task of this programme gets a second review round after its fixes, and its
    findings are not closed on the worker's word.
20. **Reviewers break rules too.** The same reports record a scratch folder of another agent deleted (twice), runs
    outside the test lock, and a key printed into a log from the environment. The agents' rules name each
    ([instructions/common.md](instructions/common.md), rules 2 and 3).
21. **Late code read in pieces.** A read of late code does not see what it breaks in code that did not change.
    Its packet lists the places that call it; a unit that changed by more than about a third is read whole; the
    diff's own reviewers saw the change in its context.
22. **The catch-up grows without end.** One catch-up and one cut-off; the list shows the cost before the user
    picks; commits not picked keep the diff review they had.

**Rollout.** In `main` since 2026-12-13 as one squash commit (its commits under the tag `history/code-review`). Stage
0 started on 2026-12-14 at `main` a435535c, on the user's word for that stage; every later stage starts on a word
of its own.

## 12. Needs the user's word

**Open:** the word for each later stage, and the two questions that item 60 leaves for the start of the
search's units. Every numbered item is answered (1, 2 and 11 at the
start, 30 to 40 at gate 1, 41 to 47 after it, 48 to 50 at stage 1's gates and beside them, 51 to 54 at stage
2's first gate and beside it, 55 to 60 at the start and the gate of its second group: the last five lists of
this section), item 60 but for those two questions.

**Answered on 2026-12-13** (in four dialogs; the user's choice is quoted by the option's name):

3. **The helper tool:** "A tool in tools/". `tools/review_units.py`, built by a worker with the two reviewers.
4. **Tools for leads:** "The ten proposed" of appendix B, run once.
5. **Unused code:** "Register, then removal". A private register; a removal per group after the user's decision.
6. **Study tools that are records of a past measurement:** "Freeze them". Removed from `main`; the code map names
   the commit that holds each.
7. **Engine:** "Agent waves, decide later". Agent waves as today; a workflow script for the unit reads is decided
   after the pilot. Decided at gate 1: item 37.
8. **Agent types in `.claude/agents/`:** "At the close".
9. **Triage:** "Page plus an interactive list". One page per gate answered by letters, and a private interactive
   page for the findings that are not about security.
10. **The architecture diagrams on branch `flow-chart-docs`:** "Check and merge first". Checked against the code
    of that day and merged before any refactor proposal, then an input to stage 4.
12. **A refactor's steps:** "Each step its own commit". Each step a small branch and one squash commit on `main`.
13. **At the close:** a `SECURITY.md` and GitHub's private vulnerability reporting: "Both, at the close"; whether
    the digest stays a maintained document: "Decide at the close".
14. **The bounds this specification set on its own:** "Keep, tune at gate 1". They are starting values, and the
    user changes any of them at gate 1 from the pilot's numbers: a unit above 3,500 lines is split; a unit is
    tried twice, then goes to the user; verifiers run one at a time; five to seven agents and at most about 25
    rows of the register per gate in stage 3; a proposal reads at most about 6,000 lines and is at most about 120
    lines; a sweep's guard proposal is at most 15 lines; task churn leaves out commits that touch more than 30
    files; the fixed bar of a function over 150 lines among the cut-offs; the test lock's `--timeout 900` for an
    agent's run; the rule of thumb for skipping the rest of an area and the pilot's bars (section 9); "the next
    ten tasks" for a refactor's gain. Tuned at gate 1: item 35.
15. **Layout and accessibility of the pages:** "One more sweep". FL12 of [sweeps.md](sweeps.md), by measurement
    first.

**Answered on 2026-12-14** (in four dialogs; section 3.13 holds the rules that follow from them, and says which
of its rules are not the user's):

16. **Which late code the catch-up covers:** "You pick from a list". The tool lists every commit since the start
    with the size of its late code; the user picks. Not chosen: everything since the start; only branches named
    at the start.
17. **When the catch-up runs:** "Once, before the close", at a commit the user names. Not chosen: after each
    awaited merge; at every gate.
18. **A unit already read whose functions changed:** "Whole unit above a share". Its late functions only; the
    whole unit again where more than about a third of its lines changed. Not chosen: late functions only at any
    share; the sweeps only, without a second read.
19. **The sweeps over late code:** "Group small lists". A sweep with many late places keeps its own run; small
    lists are grouped, several to one agent (how: item 23). Not chosen: one family per run; decided at the
    catch-up.
20. **The programme's own fix commits:** "Leave them out" of the catch-up's list. Not chosen: offered in the
    list like any other.
21. **A unit that waited for a branch:** "Read it whole anyway" at the catch-up, whether or not its branch's
    commit is picked. Not chosen: only if picked; no unit waits (each read at its turn, the branch's changes as
    late code).
22. **What the catch-up asks of late code:** "Faults and unused code". The sweeps' questions and the reads,
    and the unused-code tools again with one agent for the new candidates. Not chosen: faults only;
    everything again (the measures and the refactor candidates too).
23. **How small lists of late places are grouped:** "By code". The late places of one area to one agent,
    whatever their family. Not chosen: by kind of fault (fixed sets of related families); by the sweeps'
    running order.
24. **The traced full pytest at the catch-up** (one source of the unused-code candidates; about 45 minutes in
    the heavy lane): "Run it again". Not chosen: skip it; decided at the catch-up.
25. **FL12 (layout and accessibility) at the catch-up:** "Leave FL12 out". A page changed after the start keeps
    the design review it had. Not chosen: the changed pages measured again; decided at the catch-up.

Section 3.13's one bound of its own (from half of what one run judges, a sweep keeps its own run) was proposed to
join the starting values of item 14. At gate 1 the user joined it to them, at 75 late places (item 35).

**Answered on 2026-12-14, at the start and in stage 0** (one dialog of the planning session before the start,
three of the coordinating session; the user's choice is quoted by the option's name):

1. **Depth:** "Tier 3". Every unit is read once. Not chosen: the tier picked at gate 1 from the pilot's numbers;
   tier 1; tier 2.
2. **The pilot:** first "No pilot". The same day, shown what the pilot was to measure, the user asked "if pilot is
   useful, maybe run it?" and chose "Full pilot": section 8.2, with what it records under "As it ran". Not chosen
   then: "Live part only", "No pilot, as answered".
11. **The start:** "Main at the session's start": `main` a435535c. No branch is waited for; what merges later is
    the catch-up's (section 3.13). Not chosen: "Today's main, a435535c", "Wait for a branch first". Moved on
    2026-12-15 to 1a5412f3: item 44.
26. **The supervision of stage 0:** "Through to gate 1". Stage 0 runs to gate 1 without a stop before each step;
    `main`, a push and every open decision are still asked. Not chosen: a stop before each costly step; the cheap
    steps first.
27. **The unit's bound after gate 1:** "Ask again after 5 reads". At stage 2's first gate the bound is put to the
    user again, with the tokens and the cut reads of the first five unit reads, for the units still to read. Not
    chosen: the numbers recorded only; two units of different size read first. Answered before the pilot was
    chosen, and kept. Asked at that gate: item 51.
28. **Three code-review reports that the tabulation of 2026-12-13 had missed:** "One line in appendix A". Not
    chosen: the tables made again with them; the private folder only.
29. **The pilot's size:** "As planned, 22 runs" (section 8.2, "As it ran"). Not chosen: "Trimmed, about 17 runs";
    "Old trees only, about 12".
30. **Whether the pilot's reads of today's code and its sweep count as the programme's own:** "Decide at gate 1".
    Not chosen: "They count"; "Measurements only". At gate 1: "SW2 and the high reads". The pilot's three runs
    of SW2 are stage 1's SW2, and its two reads at high effort are the first reads of what they read (one of
    them read the second half of a file: the first half is still to read); their second readers come in stage
    2. Not chosen: "SW2 only"; "Measurements only".

**Answered on 2026-12-14, at gate 1** (five dialogs; the user's choice is quoted by the option's name):

31. **The bar of half the known faults, which no arm met over the 20** (section 8.2): "Second reader on tier
    2". The method stands, and each unit of tier 2 gets a second reader of another kind: about 20 runs more
    (estimate). Not chosen: "Stands, all reads at high"; "Change instructions, re-run"; "Sweeps only (tier
    1)".
32. **The kind of second reader:** "Stock on web, wide elsewhere". The stock `/code-review` skill for W1 to W3,
    its runs allowed on the snapshot only and each transcript scanned afterwards; a wide read by the
    programme's own reader for every other unit of tier 2 (section 3.5; its rules: item 45). Not chosen:
    "Stock skill everywhere"; "Wide read everywhere". W1 to W3 since 2026-12-17: item 54; how the skill is
    run: item 58; the search's units: item 60.
33. **The effort of the unit reads:** "High for every read", of tiers 2 and 3: the map's `effort` is high for
    all 49 units that are read (40 had medium; the option as shown said 38, the session's miscount). Not
    chosen: "The map's efforts"; "Medium for every read".
34. **The unit size:** "Keep 3,500, budget 300,000". A unit above 3,500 lines is split; a run's budget is
    300,000 tokens; the bound is put to the user again after the first five unit reads (item 27). Not chosen:
    "Keep 3,500 as written"; "Split at 2,500 lines". The budget since stage 2's first gate: item 51.
35. **The bounds of item 14:** "Keep, with three changes". All stay, except: the run's budget of item 34;
    section 3.13's bound joins them, at 75 late places (half of the 150 rows a sweep's run judged in the
    pilot); and the rule for skipping the rest of an area. The option's wording of that rule was the
    session's and could not hold (it counted confirmed findings of any grade, and grade C findings are not
    verified), so it was asked again on its own: "Any finding keeps the area" (section 9). The bounds without
    a number from the pilot are shown again at the gate of their own stage. Not chosen: "Keep all as
    written"; "I give my own values"; of the skip rule "As the specification has it"; "Drop the rule".
36. **The digest's cap:** "Capped items, overflow to search" (section 3.3, step 6). Not chosen: "60 an area, as
    written"; "Everything in the packet".
37. **The engine of the unit reads:** "Agent waves throughout". Not chosen: "Workflow script for stage 2";
    "Decide after stage 1".
38. **Which of the ten tools stay** (appendix B): "A short list in packets". In the readers' packets: the
    viewer's compiler with its unused flags, ruff's complexity numbers and its rules F402, B020, B018 and F811,
    jscpd. For stage 3 only, each with an allow-list: the traced suite, vulture, knip. Closed after their one
    run: deptry, zizmor, gitleaks, shellcheck. Not chosen: "All ten in packets"; "None in packets".
39. **The tool's own choices** (tokens as bytes / 3.5; churn per function for functions of 150 code lines or
    more, and for those of 40 or more in the top tenth of files by churn, at most 400; 0.33 for "about a
    third"; 40 places a run in the catch-up): "Keep, with 150 places". The catch-up takes a run to judge 150
    places, as the pilot measured. Not chosen: "Keep all four"; "I give my own values".
40. **Four changes after the pilot** (several could be chosen; all four were): "The account's form and
    validate" (the tool's `validate` refused every account of the pilot's runs on today's code for its form:
    [instructions/common.md](instructions/common.md) now gives the form, and `validate` reads it);
    "Reading through the shell" (reading the snapshot with the shell's text tools is reading; nothing else
    runs outside the test lock, a `python -c` on one's own file included: common.md, rule 3, where the two
    `git` commands are this specification's examples); "Smaller sweep packets" (section 5.2); "Rules from the
    snapshot" (section 5.2). The changes of the tool were one build task, made the same day (section 5.3).
    The form follows what the pilot's readers wrote; a claim's `grade` left out or `null` is theirs too (an
    earlier text of this item said they wrote an empty text: they did not). This specification's own, not
    the user's: the file names `<area>-more.md` and `digest-more.md` of item 36's second file; the rule for
    which digest items concern a sweep part's places (section 5.3); and, where a file is read as two halves,
    that a function crossing the boundary counts in the half where it begins (the pilot's two readers of one
    half counted it differently).
41. **The verdict on ten findings' grades** (section 8.2), asked at gate 1 and answered after it: the user
    left it to the coordinating session ("lets go with your verdict"). The session's verdicts are private;
    they changed no wording of the grades in [instructions/common.md](instructions/common.md).
42. **What a sweep part's packet carries of the digest** (2026-12-15, after the tool was built to item 40's
    "only": on the pilot's sweep a part then kept 136 of 669, 8 of 457 and 35 of 406 of its areas' items, and
    a reviewer found dropped items that a reader of those places needed, because they name a behaviour in
    words): "Carry the rest to search". The items that name a place stay in the packet's digest; the others
    ride along as a second file the reader searches before calling something a fault. Not chosen: "Only its
    places' items"; "Whole area digests again".
43. **What a run of late places carries** (the tool had given it its areas' digests whole): "Same as a sweep
    part". Not chosen: "Whole digests, as built"; "Decide at the catch-up". The question spoke of the
    digest; that such a run also gets only the leads that lie in its places' functions, as a sweep part
    does, is this specification's reading (section 5.3).
44. **How the programme includes code that entered `main` after the start and before stage 1** (2026-12-15: a
    fetch area for Spain and a raster inventory tool, 2,200 changed lines in one unit of tier 3, a new file
    of 998 lines, 112 places over nine sweeps as shown, 133 over eleven once the new file had its unit):
    "Move the start to today's main". The start commit is
    1a5412f3; section 2 lists what was made again. Not chosen: "Pick it for the catch-up"; "Decide when
    stage 1 is prepared".
45. **The rules of the second reads of tier 2** (2026-12-15; explained to the user with one recommendation,
    which the user took: "go with your recommendations"): a wide read's neighbours come from the packet's
    call lists and are named in the wave's contract; a second read hands back findings, claims and the
    account only; a unit above 2,500 lines is read alone; second reads run at high effort; the one-in-ten
    reader is dropped for tier 2 and kept for tier 3 (section 3.5). The wide reads of W1 to W3: items 57 and
    59.
46. **What item 38 means for deptry and for ruff's unused names** (the same answer): deptry is not run
    again, at the catch-up either, and its one output of stage 0 stays stage 3's input for dependencies;
    ruff's unused names feed stage 3 as candidates beside vulture and stay out of readers' packets.
47. **Two things the move of the start had left** (2026-12-15, answered by their numbers in the session's
    list): the place of the programme's own helper in the map, judged in stage 3 only: "ok"; and whether
    the traced full pytest runs again before the catch-up: "run it" (section 2 says what it gave).

**Answered at stage 1's gates and beside them** (2026-12-15, the first: SW5, FL2, FL3 and FL7; 2026-12-16,
the second: the other 21 sweeps; the user's choice is quoted by the option's name, a typed message whole):

48. **The three defaults of section 7** (put to the user at the first gate as never approved yet): "Approve
    the three". Grade C goes to the register of findings; a confirmed grade B becomes part of its area's fix
    task; a grade A is shown the same day. They hold for the later gates. This specification's own, not
    the user's: the defaults apply where a gate does not answer a group as a whole; a gate may answer a
    group "later", as both gates did ([roadmap.md](../roadmap.md), "Code review, stage 1: what waits").
49. **Agents at once** (2026-12-15, a message typed after the first gate, while a verifier ran): "in the future run
    20 agents at once". Read as a standing word for the programme's later sessions (section 5.1): it replaces
    "5 is fine" and the 10 and the 20 said for single sessions before.
50. **The effort of stage 1's sweeps.** Of SW5, whose entry named none (2026-12-15, at the first group's
    start): "High". Of the fifteen sweeps of the second group whose entries named none (2026-12-16, at its
    start): "High for all". Every finder run of the two groups ran at high effort, the sixteen sweeps included
    whose entries had named none ([sweeps.md](sweeps.md) names it for each now, with the runs as they ran). The
    pilot's three runs of SW2, stage 1's by item 30, had run at medium.

**Answered at stage 2's first gate and beside it** (2026-12-16, the gate of the nine units of the sources' area,
and 2026-12-17; the user's choice is quoted by the option's name, a typed message whole):

51. **The unit's bound, asked again** (item 27): "3,500 lines, 350,000 tokens". A unit above 3,500 lines is
    still split; a read's budget is 350,000 tokens for the reads to come. Shown with the question: ten first
    reads (the group's eight and the pilot's two high reads: nine units and one part of a unit, of 1,672 to
    2,753 lines) had taken 230,881 to 291,489 tokens, none was cut and none passed 300,000; one verifier's run
    had reached 357,603 without a cut. The group ran as one wave on the user's word at its start ("One wave, to
    the gate"), so the question came at the gate and not after five reads. Not chosen: "Keep 3,500 and
    300,000"; "Split above 2,800 lines".
52. **The wide reads after the first group** (items 32 and 45): "Go on as now". A second reader who saw none of
    the first reader's work reads the unit with its neighbours. How the neighbours were taken in that group,
    the user's answer at its start: "2,500 in all, call lists"; the form was the session's, shown with the
    question: single functions, by their place in the packet's call lists, until the unit and its neighbours
    hold 2,500 lines together. Not chosen at the gate: "Units alone"; "Ask again with the search's units".
53. **D9, read after its branch had merged** (2026-12-16). At the group's start a live branch was changing one
    of D9's files. Asked whether to read it now or let it wait ("Read it now"; "D9 waits"), the user typed:
    "wait for merge of public-rates branch". The branch merged that evening, and the user chose "Read D9 now,
    at 0ad01f20": both reads at `main`'s commit of that moment, on a snapshot of its own, and D9 came to the
    group's gate, the sweeps' verdicts on the functions changed since the start left out of its packet (shown
    with the option). Not chosen: "Gate first, D9 later"; "D9 after the gate, here" (in the same session). This
    specification's own, not the user's: for the catch-up D9 is a unit read at that commit (section 3.13).
54. **The second readers of W1 to W3** (2026-12-17, after the gate). Item 52's question had been put for "the
    tier-2 units still to read", which W1 to W3 are, without naming their stock skill (item 32); the overlap
    was put to the user: "Both". W1 to W3 get the stock skill of item 32 and a wide read by the programme's own
    reader. All three are above 2,500 lines whole: how their wide reads are cut is the second group's question
    to the user (items 57 and 59), and section 10's count of runs does not hold them. Not chosen: "Stock
    skill, as at gate 1"; "Wide reads, as in this group".

**Answered at the start and the gate of stage 2's second group** (2026-12-17, the three units of the public
surface; the user's choice is quoted by the option's name, a typed message whole):

55. **W1 to W3 while a live branch changed them.** At the group's first start a live branch was changing
    three of the units' files. Asked what happens with the three units, the user chose "All three wait"
    (section 3.12's rule), and nothing was read. The branch merged later that morning; on the user's word
    ("ok start w1-w3") the group was read at the commit `main` stood at when the run began. On the user's
    answer at the first start ("Through to the gate") it ran through to its gate: one trial run of the stock
    skill, at its level low, on a small file of another unit (not counted as that unit's read), then the
    readers as one wave, then the verifiers. This specification's own, not the user's: the sweeps' verdicts
    on the functions changed since the start were left out of the packets (section 3.13), and for the
    catch-up the three units are units read at that commit. Not chosen: "Read now, late lines later"; "Read
    now, no later read"; "W3 now, W1 and W2 wait"; and for the supervision "Stop before each wave"; "Stop
    after the readers".
56. **W1's second half, which the pilot had read** (a high read at a435535c; the half had changed since):
    "Read again today". A new first read with a new card at the group's commit. The pilot's read stays in the
    record; the new reader was given nothing of it, and the two reads were compared afterwards. Not chosen:
    "Pilot's read stays"; "Pilot stays, changed part read".
57. **The wide reads of W1 and W2** (item 54's open question): "Per part, with neighbours". Each half of W1
    and of W2 is read with its own neighbours, taken as in the first group (item 52) to 2,500 lines in all:
    single functions of the call lists that the half's own lines name. The file's other half is not a
    neighbour. Not chosen: "Per unit, alone"; "W1 per part, W2 alone".
58. **How the stock skill is run** (items 32 and 54): "Per file, high, asked to only read". One run a code
    file at the skill's level high, its arguments ending with a sentence that it reads only and runs no
    program; section 3.5's allowance for the skill's own small scripts is not used. Each transcript is
    scanned afterwards, and a program that a run started is told to the user. Not chosen: "Per file, high,
    scripts allowed"; "Per file, xhigh, asked to only read"; "Probe other forms first".
59. **W3's catalogue of the interface's texts:** "Code read, catalogue checked". The readers read the unit's
    code files. A script checks the catalogue's keys against the code, and the first reader judges its list;
    the catalogue is not read whole. W3's wide read is its code files, under 2,500 lines without the
    catalogue, with their neighbours (the option's text). Not chosen: "Whole, by the first reader"; "A reader
    of its own".
60. **The second readers of the search's units** (at the gate): "Both again". The search's units get the wide
    read of item 32 and the stock skill, as W1 to W3 did. Shown with the question: on W1 to W3 the stock
    skill's runs had taken 1,414,888 tokens and the wide reads 1,486,261; 4 of the stock skill's findings were
    at places another reader found too; and one run of the skill had called another tool of its own accord
    and passed item 51's budget (358,668 tokens). No run of the skill on W1 to W3 started a program (item 58:
    the transcripts' scan). Left open, for the start of the search's units: which units the answer holds for
    (section 3.12's S1 to S3 and S5, or S4 too), and how S1, above 3,500 lines whole and read as two halves,
    is cut for its wide read and its run of the stock skill. Section 10's count of runs does not hold the
    stock skill's runs on these units. Not chosen: "Wide reads only"; "Ask after the first".

## Appendix A: what the past reviews found
Two tabulations. First the 17 code reviews of 2026-11-14 and 2026-11-15, 67 findings (reported; one main family per
finding); then, below, the 227 reports written in the four weeks after.

| Family | Findings | Swept by |
|---|---|---|
| A rule repeated in two places that drifted, or a list that misses an item | 8 | SW1 |
| A wrong error path (a crash instead of a fallback, a retry that cannot succeed) | 6 | SW6, SW8 |
| Faults in the tests, raised as findings | 6 | unit reads |
| A region box too wide or too narrow | 5 | SW11 |
| A stale or wrong text, doc or tool output | 5 | unit reads (grade C) |
| State wrong after a switch, reload or move (viewer) | 4 | FL8 |
| A wrong identity or key | 4 | SW9 |
| A boundary or edge case | 4 | SW7, unit reads |
| A cap applied too late or not at all | 4 | SW4 |
| Page and server validation disagree | 3 | FL1 |
| A failure or an empty answer kept for months | 3 | SW3 |
| Races and writes in place | 3 | SW2, SW10 |
| A failure hidden from the user | 3 | FL1 |
| Resampling: units or invalid values | 2 | unit reads |
| Old stored data read differently | 2 | FL4 |
| Accessibility | 2 | unit reads of the viewer |
| A secret in an error text | 1 | SW5 |
| Others | 2 | |

Across the families: 8 findings changed existing behaviour (4 of the 7 "fix before merge"); 6 were failures that
last for months or for good; 3 were new code skipping a guard that exists. The reviews also name 35 hollow tests
(checked against itself 6; passes with the change reverted 6; restates declarations or tests data 5; a fake unlike
the real thing 5; an assertion true by construction 4; locks in the fault 3; others 6) and about 83 changed
functions or behaviours without a test. Access rules were checked in two reviews and found right. Performance,
unused code and deploy were never looked at: the standing reviewers' checklist does not reach them.

### The reports since (tabulated 2026-12-13)
227 code-review reports of 25 tasks (132 first reviews, 87 later rounds, 8 that are not reviews), read in full by
ten readers; one main family per finding (reported). 1,033 findings: 603 confirmed by a run, 95 "fix before merge"
(in 66 of the reports), 99 in older code (34 wholly, 65 partly). The reports also name 194 older places in
passing: that list is private, and it is the review's first set of leads. 576 of the findings are in tools, tests
and docs (137 of them faults in tests, 63 wrong numbers or methods of a study). The 457 in product code:

| Family | In product code | "Fix before merge" or medium | In older code | Swept by |
|---|---|---|---|---|
| A wrong error path (a crash instead of a fallback, the wrong kind caught, one bad item ending a run) | 52 | 6 | 3 | SW6 |
| State wrong after a second call, a reload, a resume, a switch | 45 | 6 | 3 | FL8 (26 are the viewer's), FL5 |
| Plain wrong logic | 43 | 6 | 4 | unit reads |
| A boundary or edge case | 37 | 6 | 6 | SW7, unit reads |
| A race, two writers, a write in place | 31 | 6 | 10 | SW2, SW10 |
| A layout fault of a page | 27 | 5 | 3 | FL12 |
| Accessibility | 26 | 2 | 9 | FL12 |
| A rule repeated in two places that drifted | 24 | 7 | 4 | SW1 |
| A stale or wrong text | 23 | 1 | 2 | unit reads (grade C) |
| A cost in time or memory | 19 | 1 | 3 | FL10 |
| A wrong identity or key | 18 | 3 | 1 | SW9 |
| Leftovers, missing cleanup | 15 | 2 | 5 | SW8 |
| A failure hidden from the user | 14 | 1 | 1 | FL1 |
| A wait without bound, a hopeless retry | 11 | 2 | 2 | SW8 |
| A failure kept as data | 11 | 3 | 2 | SW3 |
| A region box, the wrong source | 9 | 2 | 4 | SW11 |
| Two layers disagree on what is allowed | 9 | 3 | 0 | FL1 |
| A cap too late or missing | 8 | 4 | 2 | SW4, FL1 |
| An access rule, a quota or a rate | 7 | 3 | 3 | FL2 |
| Old stored data misread | 6 | 1 | 0 | FL4 |
| Others | 22 | 0 | 2 | |

Against the first 17 reports: the repeated rule, then the largest family, is now eighth in product code; error
paths lead; races are the family most often found in older code. Marks across the families (all 1,033): 81 change
or corrupt results or stored data; 75 last for days or for good; 54 changed behaviour that worked; 43 show only on
a phone; 40 only on Windows; 33 are new code skipping a guard that exists (9 of them "fix before merge"); 17
concern security. These marks gave the sweeps SW12 and SW13.

Of tests: the readers counted 223 tests that do not test (in the 114 reports that list them) and 121 changed
functions or behaviours without a test (in 48).

Of the method itself, from the readers' notes: a few findings were later found mistaken (two withdrawn by
their reviewers, two shown wrong by a later round); later rounds raised 340 of the findings, among them faults the
first review had missed and faults the fixes had brought; tests said to protect a change often passed with it
reverted, which the reviewers showed by building reverted copies; a confirmation waited up to an hour in the test
lock; and reviewers broke rules (section 11, risk 20).

### The reports since 2026-12-13 (tabulated 2026-12-14, at the start)
Four code-review reports of two tasks, read in full by one reader, in the same form (reported). 19 findings, none
"fix before merge": 9 in product code (a failure hidden from the user 3, a stale or wrong text 2, a cap, old
stored data, state after a switch, the validation of an input: one each), 4 faults in tests, 6 in docs. Too few to
move a family's place: the order of the sweeps stays.

Three reports of 2026-12-09 to 2026-12-12 were not among the 227: the index of 2026-12-13 looked for another file
name. Tabulated apart on 2026-12-14 (the user: "One line in appendix A"): 35 findings, 2 "fix before merge", 9 in
product code; 13 are texts and 10 concern a measurement's write-up. The tables above are as they were.

## Appendix B: tools compared
Versions as found on 2026-11-15; each is confirmed against its docs when run. "Runner-up" is why the second choice
was not taken. The ten chosen (section 12, item 4) ran on 2026-12-14 at: ruff 0.16.10, vulture 2.16, coverage.py
7.17.5 with pytest-cov 7.1.0, deptry 0.25.1, the viewer's own compiler 7.0.2, knip 6.56.0, jscpd 5.4.3,
shellcheck 0.11.0, zizmor 1.33.1, gitleaks 8.30.1. Which of them stay, the user chose at gate 1 (section 12,
item 38). The traced suite needs coverage's C tracer on Python 3.15
(the newer one drops the context of each test), and one test that replaces `sqlite3.connect` for the whole
process has to be left out of a traced run.

| Need | Proposed | Runner-up | Noise |
|---|---|---|---|
| Likely bugs, broad excepts, blocking calls in async code, complexity | ruff 0.16 | pylint: deeper, far slower and noisier | medium; the rule set is chosen in stage 0 |
| Unused Python names | vulture 2.16 | skylos: broader, slower; its accuracy numbers are its author's | high without an allow-list |
| Lines no test runs; which tests run a function | coverage.py 7.17 with pytest-cov | slipcover: faster, fewer features; Python 3.15 not confirmed | numba kernels invisible |
| Unused or missing Python dependencies | deptry | fawltydeps: the same job, slower | low |
| Unused viewer files, exports, dependencies | knip | the compiler's unused flags and esbuild's file list: no download, but no unused exports | medium |
| Unused locals and parameters in the viewer | `tsc` with `noUnusedLocals`, `noUnusedParameters` | none needed | low |
| Duplicated blocks | jscpd, on non-test code | pylint's duplicate check: Python only | medium |
| Shell scripts (`deploy/vps.sh` runs as root) | shellcheck | none comparable | low |
| The GitHub Actions workflow | zizmor | actionlint: syntax and types, little on security | low |
| Secrets in the whole history | gitleaks 8.30 | trufflehog: also tests whether a found key is live; heavier | low |
| Type errors as bug leads (optional) | pyright | mypy; ty is still beta (0.0.93) | unknown on code with few hints |
| Injection patterns (optional) | semgrep or its fork opengrep (rules are downloaded; their licence allows internal use) | CodeQL on GitHub: free for public repositories; who sees its alerts is to be confirmed first | medium |
| Known holes in the image's system packages (optional; "Deferred" in the roadmap) | docker scout | trivy | low |

Not proposed: bandit (ruff's rules cover it); import-linter (the project is not a package, and tests already hold
the import rule on the routes they drive).

## Appendix C: traps of moving code here
First read in the code at 47c5fa7 by a research agent (reported); read again by the session on 2026-12-13 at
5f512b8d, row by row: every row still holds, the places are today's, and the last four rows are new. A proposal's
checking agent still reads each row it relies on in the code of its day. "Loud" means a test fails; "silent"
means nothing fails.

| Trap | Where | Fails |
|---|---|---|
| Kernel names are module-qualified in numba's cache, and a test pins them | `tests/test_public.py` (the warm-up test's set of names) | loud |
| Jitted calls across modules: `lineprofiles._profiles` calls `linesearch._interp` and `_zone_steps`; whether numba's cache notices a change in the other file is to be confirmed against the installed numba's docs (48 kernels of the root modules are cached) | `lineprofiles.py` | silent if it does not: delete the cache before the regression set |
| The warm-up reaches `search.plan_search`, `prepare_data`, `find_lines`, `_lines` and `linesearch.PAIR_BUFFER` by name; a failure is only printed to stderr | `warmup.py` | silent in production (the first search compiles); loud only through the warm-up test |
| The web process must not import numba, and imports inside functions are the only fence; the tests that guard it drive some routes only | `tests/test_public.py`, `tests/test_country_web.py`, `tests/test_linestore.py`, `tests/test_export.py`, `tests/test_countcube.py` | silent for a path no test drives |
| `create_app`'s closures (117 nested functions): routers need the captured state passed in; metric labels come from route templates | `web.py` (`route_template`, `PUBLIC_ROUTES`; three mounts today: `/s`, `/app`, `/runs`) | `include_router` keeps the templates; `mount` changes them, and with them Grafana's labels, silently |
| A test's patch of `search.X` patches nothing once a caller imports X from elsewhere | 1,728 `monkeypatch.setattr` in the tests | silent |
| Guards with a fixed file scope: a new package beside `sources/` escapes them | `tests/test_units.py` (error codes: the root's files and `sources/`), `tests/test_catalogue.py` (names patched by tests, imported by name) | silent |
| The image precompiles the root's `.py` files and `sources/` only; the root is read-only at run time | `Dockerfile` | silent: a new package compiles at every phase's start |
| `.dockerignore` leaves out `tools/` | `.dockerignore` | loud only at run time in Docker |
| A new root module can hide a library of the same name (the root is first on `sys.path`) | for example a `limits.py` beside the `limits` library (`web.py` and `settings.py` import it inside functions) | loud or odd |
| A package and a module of one name cannot coexist (`web/` beside `web.py`) | | loud |
| Module and entry names as strings | compose's healthcheck (`import settings`), the Dockerfile's entry point, the start scripts, `country.py`'s worker processes, `tests/regression.py`, CI's test-file globs (`test_view3d*.py`) | the healthcheck: silent (the container is marked unhealthy) |
| `spawn` targets must be module-level functions | `jobs.py` (`warmup.warm_up`, `run_quick`, `run_phase`) | loud |
| Unfinished tiled searches resume from pickles of `helpers.LineTable`: moving or renaming it is a stored-data change | `search.py`, `helpers.py` | silent until a resume |
| Migrations are append-only lists whose entries call module functions; tests slice them; rules quote their numbers | `MIGRATIONS` of `jobs.py`, `accounts.py`, `audit.py`, `osm.py`, `country.py` | loud if reordered |
| Stored data names fields: renaming a `SearchParams` field or a column of the store is a stored-data change | `jobs.sqlite`, `run.json`, `progress.json`, `lines.arrow` | silent |
| A moved file falls outside every rule's `paths:` | `.claude/rules/` | silent: agents lose the rule |
| The viewer's bundle must equal a fresh build; Python tests bundle modules by path (104 calls); entry points are listed in the build | `tests/test_viewer.py`, `viewer/build.mjs` | loud |
| Names in docs, code maps and rules | | silent: docs go stale |
| `git log --follow` follows files, not functions | use `git blame -C -C` | |
| Tools are imported by tests: a moved or renamed tool breaks them, and a tool that tests lean on is library code in all but name | 111 test files import from `tools/` | loud |
| A workflow runs only on the paths it lists: a moved file drops out of its trigger | `.github/workflows/mirror.yml` (`paths:`) | silent: the workflow no longer runs on its change |
| CLAUDE.md's table must name every rule and code-map file; a rule's `paths:` must name tracked files; a rule stays under 16,000 bytes | `tests/test_instructions.py` | loud |
| A run's text files are exported from the store per download: code that still expects `lines.csv` in a run's folder finds it only in runs of before 2026-11-17 | `runs.py`, `linestore.py`, the readers of a run | silent for a reader no test drives |
