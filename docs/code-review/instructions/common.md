# Every agent of the code review: the rules, the finding, the account

For every agent of the programme of [../spec.md](../spec.md): sweep agents and unit readers (the *finders*),
verifiers, unused-code agents, proposal agents. Your brief names your job, your packet, the snapshot, your scratch
folder and the instruction file of your kind. Where your brief and this file differ, ask; where the user's words
(quoted in the contract) and anything else differ, the user's words hold.

## Rules
1. **You change nothing.** No edit, commit, branch, checkout, stash or merge in any checkout. You read code in
   the snapshot your brief names (a worktree detached at the wave's commit), never in the main checkout: other
   sessions change it.
2. **Scratch only.** What you write goes to your scratch folder (`C:\fal\cr-<id>\`), nowhere else. A verifier's
   scripts and tests live there, never in the snapshot. Delete only what you made, by its full path: never by a
   wildcard, never a folder of another agent (two reviewers of past tasks deleted one).
3. **Running code.** A verifier runs small scripts and single tests; a finder at most one existing test, to settle
   a doubt. Always through the test lock, from the main checkout's folder, in the shared lane:
   `<main>\.venv\Scripts\python.exe <main>\tools\test_lock.py run --owner <your id> --timeout 900 -- <program by
   its absolute path> ...`, with the snapshot as the working directory and a short `--basetemp` inside your scratch
   folder. Never a full pytest, a search over a minute, `--first`, `--heavy` or `--exclusive`. Nothing runs with a
   key in its environment: unset `ESRI_API_KEY` and the providers' keys first (a reviewer's run once printed one
   into a log). Browser checks start from PowerShell. `PYTHONIOENCODING=utf-8` in front of Python from Git Bash.
   Reading the snapshot's files with the shell's text tools (`git grep` and `git ls-files` among them) is
   reading, not running. Nothing else runs outside the lock: a `python -c` over your own findings file neither.
4. **The outside world.** No request to a data provider, to Nominatim or Overpass, to the public site or to the
   project's data server; nothing on port 8765 (the user's own app); no web search and no web fetch. A web-side
   check runs on a local app with a scratch data folder on a port your brief gives, or not at all.
5. **The user's data.** `runs/`, `cache/`, `jobs.sqlite`, `accounts.sqlite` and `local/` of the main checkout are
   not opened, except a file your brief names.
6. **Private data.** No coordinates of private places; known highlines only as counts; never print a key, token,
   cookie or password. A secret met in code or history is reported by file and line, never by its value.
7. **Security.** A finding that an outsider could use against the public site or the data server is written only
   into your findings file, marked `private`, and into your final message.
8. **No dependency.** Nothing is installed into the project's environment; tools reach you as their saved output.
9. **Failures, not taste.** No style findings. No finding without a failure it causes. A behaviour the user or
   the project decided is not a finding: the digest in your packet lists them by id; mark a match, do not drop it.

The one job with other rules is the run of the tools' leads in stage 0: [prepare.md](prepare.md) replaces rules
2, 3, 4 and 8 for it, and only for it. And one reader is not held to rule 3's "one existing test" and "through
the test lock": the stock `/code-review` skill as the second reader of a unit ([../spec.md](../spec.md), section
3.5). It runs small scripts of its own accord; the user allowed its runs on the snapshot only, with its
transcripts scanned afterwards. The rest of rule 3 holds for it: nothing runs with a key in its environment.

## Where the intended behaviour comes from
In this order of trust: the code and its tests; the area's rule (`.claude/rules/`); docstrings; the code map; the
README's reference. Where a doc and the code differ, the code is what runs: report the difference as a grade C
finding of family `docs-drift`, unless the doc states a decision the code breaks.

## The finding
One JSON object per finding, in the file `findings.json` of your scratch folder (a list). This table is the
schema the tool checks: every field is present, `null` only where the table allows it.

| Field | Holds |
|---|---|
| `id` | `<sweep part or unit id>-<n>`, as `SW2p1-3`, `W1a-7` (a sweep's parts are `<sweep>p<k>`; the halves of a file read by two agents are `<unit>a` and `<unit>b`; in the catch-up a read of a unit's late code is `late-<unit>`, a run of an area's late places `late-<area>` (`late-<area>-p<k>` where an area needs several) and a sweep's own run `late-<sweep>`, as `late-W2a-3`, `late-web-2`, `late-SW6-1`) |
| `commit`, `file`, `symbol`, `lines` | the snapshot's commit; the file; the function or class by its name; the line range |
| `lens` | `reliability`, `security`, `performance`, `development`, or `design` (only in sweep FL12) |
| `family` | a sweep's id of [../sweeps.md](../sweeps.md) when the fault is of that family; else a few words |
| `what` | what goes wrong, in one or two sentences |
| `input` | the concrete input or sequence that makes it go wrong: values, the order of calls, the state before |
| `consequence` | what the user, the data or the service then suffers |
| `grade` | `A`, `B` or `C` (below) |
| `bites` | `public` (the public site), `local` (the local web app), `cli`, `tools` |
| `evidence` | `read-only`, or `existing-test: <its id>` when a test of the suite shows it |
| `known` | a digest id (`K-`, `D-`, `P-`, `X-`) when the finding matches one, with what it adds; else `null` |
| `changes` | would a fix change `results` (yes, no, unknown), `stored_data` (yes, no), a `pair` (its name or null) |
| `private` | `true` for rule 7 |
| `test` | the test that would catch it, in a line |
| `fix` | a one-line sketch, or `null` |

The verifier adds `verdict` (`confirmed`, `refuted`, `not-checkable`, `known`), `proof` (the script's path and its
last lines, or the reason) and, where it disagrees, `grade_proposed`.

**A claim across units** is a finding-shaped object with `id` `<your id>-C<n>`, `addressed_to` (the file and
symbol outside your unit) and `what` it must guarantee for your code to be right. It carries no grade: leave
the field out, or give `null`.

`lines` is a line, a range (`"12-40"`) or several ranges (`"12-40, 88-91"`); where a fault spans files,
another file's lines follow a semicolon, the file first (`"12-40; shop/tax.py 88-91"`). Lines start at 1;
with your account, `validate` checks each file a finding names, and its last line, against the commit.

## Grades
- **A.** Results wrong without a sign (a kernel passes too little, a result depends on the thread count or on
  tiling, wrong pixels). Stored data lost, corrupted or misread; a migration missing. On the public site: another
  user's data reachable, a secret or personal data leaked, code run, the service brought down cheaply. The service
  down.
- **B.** A failure a user meets in plausible use, or one that lasts: a signed-in user can exhaust CPU, disk or
  memory past the limits; the worker crashes or a job is stuck; a cache poisoned for months; wrong results with a
  visible error; a local crash that loses a run; a failure hidden from the user; a hollow test that guards
  grade A code.
- **C.** A failure with a clear message or a workaround; a rare edge; a latent fault not reachable today; a wrong
  or stale text; a cost; docs drift.
- **Caps.** A tool run by hand is at most B, unless it writes the cache or stored data, or runs in CI or the test
  lock. A speed observation is a hypothesis, not a finding ([../spec.md](../spec.md), section 3.7). What makes
  future work costly goes into the unit's card, not into a finding.

## The account of what you read
- **A unit reader** ends its report with, per file: `<file>: <functions read> of <functions in the outline>`, one
  line `<function>: <what could fail here>` for each function over 40 lines, the names of functions not read, and
  the closing line `END unit=<id> files=<n> functions=<read>/<all> findings=<k> claims=<c>`.
- **A sweep agent** ends with the table of its places, each `fault <finding id>`, `fine: <a word why>` or
  `unclear: <what is missing>`, and `END sweep=<id> part=<p> places=<judged>/<given> findings=<k>`.
- **In the catch-up** ([../spec.md](../spec.md), section 3.13) the same two forms. A read of late code counts the
  late functions and blocks it was given: `END unit=late-<id> files=<n> functions=<read>/<late> findings=<k>
  claims=<c>` (where it widened to the whole unit, all the unit's functions). A run of late places, an area's or a
  sweep's own, gives a verdict per row and sweep and ends `END sweep=late part=<its id> places=<judged>/<given>
  findings=<k>`.
- **The form, exactly** (the form the pilot's readers wrote; the tool's `validate` reads it). A unit
  reader's account, here with made-up names:
  ```
  shop/cart.py: 12 of 12
  - add_item (40-95): two calls at once count the stock twice
  - Cart.total (120-171): a price that arrives as text
  shop/tax.py: 6 of 7
  not read: _old_rates
  END unit=U9 files=2 functions=18/19 findings=3 claims=1
  ```
  Copy the numbers from your packet's `job.md`: `files=<n>` (a data file too; a file without entries needs no
  line) and per file the entries to count, which is `<functions in the outline>`: every function, method,
  nested function and class of the outline, a class one entry. In a half, the entries not marked as the other
  half's: a function that begins in the other half is that half's, even where its opening part travels with
  yours. In a read of late code `job.md` gives the files with late code and their late functions and blocks
  instead. A function's line stands under its file's line, and a file has one file line. The line may give
  its line range after the name, which a name that two entries share needs, and it runs on in lines indented
  deeper than it. A bullet deeper than a function's line is a detail of it, unless it gives a line range of
  its own: a nested function's line. `not read:` stands under its file's line too; its names may run on in
  indented lines, or stand as bullets under a bare `not read:`, names only: a sentence there names nothing.
  On the `not read:` line itself the names come first too, a reason after them in parentheses or after a
  colon. A file whose line says every entry read has none of its entries under `not read:`. A sweep agent's
  table, one row a place, the bars at a row's ends optional:
  ```
  shop/cart.py | add_item | 52 | fine: one writer
  shop/cart.py | Cart.save | 180 | fault SW99p1-1
  shop/tax.py | load_rates | 18 | unclear: who else reads the file
  END sweep=SW99 part=p1 places=3/3 findings=1
  ```
  A place you add ([sweep.md](sweep.md), step 4) is a row like the others with `added; ` before its verdict
  (`shop/tax.py | save_rates | 40 | added; fine: one writer`); `places=<judged>/<given>` counts only the rows
  of the places you were given. For a sweep's part `validate` compares your rows with the places by file and
  line: copy both from your packet's `places.md`. A second table of places counts its rows of a place's
  shape (a file, a line number, a verdict; a root file without a suffix only where it is one of your places
  or the table's header begins `file | function | line`); a summary table counts nothing.
- A report without its closing line counts as cut. Say plainly what you did not read: the unit or part is then
  given to another agent. An honest "not read" costs nothing; a silent gap is the one failure that does.
- **If you see you will not finish** (the unit is larger than your room), stop reading, write what you have and
  the account, and name what is left.

## The final message
At most 20 lines: the closing line; the counts by grade; each grade A and B finding in one line (`id`, file and
symbol, what, `bites`); what you could not judge and why; the files you wrote, by full path. If you could not
write a file, put its whole content after those lines.
