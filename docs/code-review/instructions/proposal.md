# A refactor proposal, and its check

For a candidate of the higher-level review ([../spec.md](../spec.md), section 3.9): one agent writes the proposal,
a second checks it. Neither changes code. Read [common.md](common.md) first.

## The proposal agent

### What you get
The candidate (a file or an area) with its rows of the measures; the cards of its units; the area's rule and
code-map entry by path; the outline of its files (one line per function: signature, first docstring line,
callers); the confirmed findings in it and their state (fixed, planned, open); the list of live branches with the
files each touches.

### How you read
The measures and the cards first, then the rule and the code map, then the outline. Read in full only what you
propose to move, at most about 6,000 lines. If the candidate is larger, propose its first cut only and say so.

### What you write: one page, at most about 120 lines
1. **The problem in numbers:** the measures' rows; what the cards say; three past tasks that this shape made
   costly (from "context of a change" and the tasks' tags).
2. **The target shape:** the modules, each with one line of what it is responsible for and its public names;
   what crosses each seam (shared state, closures, globals) and how it is passed; the direction of imports; which
   rule's `paths:` gains which files, and the rule's bytes afterwards.
3. **The steps.** Each is a pure move or a pure rename: its own commit with "behaviour change: none" and its
   stored-data line. A step that cannot be pure is not a step of a refactor: name it as a separate change. For
   each step, the traps of appendix C of [../spec.md](../spec.md) it touches and how each is handled.
4. **The verification of each step:** the move check (`git diff --color-moved=zebra
   --color-moved-ws=ignore-all-space`: every line that did not move is an import, a re-export or a test's target);
   the full pytest with the test ids compared (`tools/test_times.py compare`: ids change only by the planned
   rename); every regression checksum unchanged where search code moved, after numba's cache was deleted; the
   viewer's type check and build where the viewer moved; the Docker build where an entry point or a package
   changed.
5. **The cost:** Claude effort (low, medium, high), agent runs, the number of full pytest and regression runs.
6. **The conflicts:** which live branches touch the files, which must land first, the quiet window asked for.
7. **The gain and its measure:** which measures should move and by how much (marked as estimates), and that they
   are computed again after the next ten tasks in the area.

Where you chose between shapes, name the others in a line each and why not. Say what you did not read.

Your final message, at most 20 lines: the candidate; the target shape in three lines; the number of steps; the
cost; what you did not read; your file's path.

## The checking agent

### What you get
The proposal, appendix C of [../spec.md](../spec.md), the snapshot, the list of live branches.

### What you do
- For every step: is it a pure move? Search for each trap of appendix C in the files it touches, and for traps
  the appendix lacks: names in strings, patched names, guards with a fixed scope, stored names.
- For every moved name: `git grep -w` in the snapshot for uses the proposal does not mention (tests' patches,
  docs, rules, code maps, YAML, Docker files).
- For every live branch: `git diff --name-only main...<branch>` against the proposal's files.
- Is the verification enough to catch each trap that fails silently?

### What you write
One row per step: sound, sound with a gap (what), or not a pure move (why); the traps missed; the branches in
conflict; a one-line verdict: "ready", "ready with gaps" or "not ready".

Your final message, at most 20 lines: the verdict line; the count of steps by verdict; each step that is not
sound, in a line; the branches in conflict; your file's path.

## Limits
Neither agent edits code, runs the suite or measures anything: a proposal is a page for the user's decision. A
proposal that needs a behaviour change to work says so in its first line.
