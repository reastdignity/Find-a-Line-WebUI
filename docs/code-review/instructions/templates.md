# Templates: a wave's contract, a brief, a gate's report, the ledger, a handoff

For the coordinating session of the programme of [../spec.md](../spec.md). Filled copies live in the private
folder `local/code-review-<start date>/`, never in the repository. The mechanics of agents, limits and reviews
are those of [../../agent-workflow.md](../../agent-workflow.md); here is only what differs for a review.

## The contract of a wave (`wave<N>/contract.md`)

```
# Code review, wave <N>: <the stage and area>

The wave's commit: <sha> (the snapshot: <main>\.claude\worktrees\code-review-w<N>, detached; made by the session).
The user's words that bind this wave (verbatim, with dates): <from user-inputs.md>

| Agent | Kind | Job | Scratch | Model, effort | Expected |
|---|---|---|---|---|---|
| <id> | sweep / unit read / second read (stock skill or wide) / verifier / unused / proposal / late read / late places | <SW2p1> / <W1a> / <the findings of area web> / <late-W2a> / <late-web> | C:\fal\cr-<id>\ | Opus 5.5, <medium or high> | <minutes>; milestones: <...> |

Rules for all: docs/code-review/instructions/common.md, in full. For this wave also:
- The digest: <path>. The packets: <path>\<id>\. A local app, where a check needs one: port <p>, data folder
  <scratch>.
- Units in flux (a live branch changes them; not reviewed in this wave): <ids and branches>.
- Wide reads (the second read of a tier-2 unit): per unit the neighbours' files, taken from its packet's
  `calls.md`: <unit: files>. A unit above 2,500 lines is read alone.
- The rule files: an agent is given the main checkout's copy of a rule when it opens a file the rule names,
  not the snapshot's. The snapshot is at `main`'s commit: <yes / no: then every brief names the snapshot's
  copies, <snapshot>\.claude\rules\<name>.md, and says that they hold>.
- In the catch-up (spec.md, section 3.13): the start commit and the commits the user picked.
- Stuck (agent-workflow.md, section 3): you cannot meet a point of your brief; twice your expected time without
  a new milestone; a failing step repeated three times. Then stop and say so. Waiting in the test lock is not
  stuck.

After each agent the session checks: `git status --porcelain` of the snapshot is empty; the closing line is
there; `tools/review_units.py validate` passes; the tokens used go into the ledger; after a run of the stock
skill its transcript, and those of its forked runs, are scanned for what they opened and ran (it runs on the
snapshot only). Order: finders first, then
the verifier of each area on their grade A and B findings. The gate: <which, and what the user decides>.
```

## A brief (`wave<N>/briefs/<id>.md`)

```
# <id>: <kind>, <the job in a line>

You are one agent of a review of this project's code as it stands. You change nothing.
Read first: docs/code-review/instructions/common.md and docs/code-review/instructions/<kind>.md (in the snapshot;
for a late read unit-read.md, for late places sweep.md, each with its part on the catch-up).
The contract of your wave: <path>.

Your job: <the unit, with its files and line ranges> / <the sweep, its part, the entry of sweeps.md> / <the
findings to verify, by id> / <the category of unused code> / <the candidate>.
Your packet: <path>. The snapshot: <path>, at <sha>. Your scratch folder: C:\fal\cr-<id>\.
The rule of your area: .claude\rules\<name>.md (it loads when you open one of its files; read it anyway).
On a trust boundary: <yes: also the questions of unit-read.md, point 3 / no>.
Not yours: <what the sweeps already judged in these files; the other half of the file>.

Expected: about <minutes>; milestones: <outline read; files read; findings written; account written>.
Your final message: as common.md says, at most 20 lines, ending with the closing line.
```

## A gate's report (`gate<n>/report.md`), one page

```
# Gate <n>: <the stage and area>, <date>

Read: <units or sweeps>, at <sha>. Agent runs: <k> (<tokens>). Not covered: <what, and why>.

| | A | B | C |
|---|---|---|---|
| Reliability | <confirmed / refuted / not checkable> | ... | <count> |
| Security | ... | ... | ... |
| Performance (hypotheses) | <count> | | |
Confirmed A and B findings per agent run: this stage <x>; earlier stages <y, z>.

Findings that need your letter (at most about 15):
1. <id> <grade>, <file and function>: <what goes wrong, with which input>. Verifier: <verdict>. Bites: <where>.
   Proposed: a) fix in the task "<family or area>"; b) later (roadmap); c) known bug; d) not a fault.
...
Taken by the defaults you approved: <counts: C to the register; confirmed B into the fix task "<name>">.
For measuring, if you pick them: <speed hypotheses, one line each, with the measurement and its lane>.
Questions from the readers: <at most five, each answerable in a word>.
Next: <the next wave>, effort <low, medium, high>, machine <light, heavy lane, exclusive lane>.
```

Rules of the page: the result first; every number with its source; an estimate marked as one; a failure stated as
a failure; choices answerable with letters, the recommendation first. Security findings about the public site are
shown in the terminal only and stay out of any page that leaves the PC. The user's answers go verbatim into
`user-inputs.md` and, by id, into `gate<n>/decisions.json` (id, options, what was measured, the recommendation,
the answer).

## The ledger (`ledger.json`, printed by the tool)

One row per sweep part and per unit (or half of a file):

| Field | Holds |
|---|---|
| `id` | `SW2p1` (part 1 of a sweep), `W1a` (a unit or a half), `V-web` (a verifier's batch); in the catch-up `late-W2a` (a unit's late code), `late-web` (an area's late places), `late-SW6` (a sweep's own run), `V-late` (its verifier's batch) |
| `kind`, `stage` | sweep, unit read, verifier, unused, proposal, late read, late places, fix task (only its commit on `main`, so that the catch-up's list can leave it out); 0 to 5, or `catch-up` |
| `commit` | the snapshot's commit |
| `state` | `planned`, `in flux` (a live branch changes it), `running`, `returned`, `read in full` or `cut` (from the account), `verified`, `at the gate`, `decided` |
| `agent`, `model`, `effort`, `tokens`, `stops` | the agent's id; what it ran on; the tokens it used; stops by a usage limit |
| `findings` | counts by grade and by verdict |
| `files` | the paths of its findings, account, card or verdicts in the private folder |

## A session's handoff (`handoff.md`)

What the next session needs and nothing more: the stage and wave reached; the ledger's path and its counts by
state; the gates passed and their decisions, by id; what is running or queued in the test lock; the worktrees and
scratch folders still there; what the user was last asked and has not answered; the next wave, ready to brief.
