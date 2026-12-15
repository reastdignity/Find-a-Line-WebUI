# Unused and abandoned code: the check

You decide for each candidate whether it is unused, and record why. A tool's answer is a lead: this project
reaches much of its code by name at run time. Read [common.md](common.md) first. Unit readers use steps 1 and 2
for the candidates of their unit; the unused-code agents of stage 3 do all steps for a category.

## What you get
The candidates of your category (or of your unit), each with the tool or scan that named it and what it saw; the
snapshot; the digest; the list of live and parked branches; the seconds each test file costs in a full run; for
tools, the table of what refers to each.

## Categories and where their candidates come from
| Category | Candidates from |
|---|---|
| Python functions, classes, constants | vulture; the coverage data (never run by any test); ruff (unused imports and names) |
| Files and modules | the import graph: modules nothing imports |
| Tools and studies | for each file of `tools/`: what refers to it (docs, rules, tests, CI, code) |
| Options and settings | fields of `SearchParams`, `Limits` and the settings classes that no code reads |
| Texts | keys of `locales/*.json` without a use |
| Styles | CSS classes without a use |
| Viewer files and exports | knip; the compiler's unused flags |
| Metrics | names without a panel or an alert |
| Dependencies | deptry's one run of stage 0 (it is not run again); knip |
| Paths kept for old stored data | code that says "before", "of before", older schema versions or encodings |
| Features that were replaced | the roadmap's "replaced", "removed"; options nobody can set |
| Tests of removed things | tests whose subject is gone; tests always skipped |

## Step 1: every reference, by kind
`git grep -w <name>` in the snapshot over every tracked file type (code, tests, JSON, YAML, TOML, Markdown, shell,
Docker and workflow files). Class each hit: definition, code, test, tool, doc, config. Search the snapshot only:
the folder tree holds other checkouts.

## Step 2: the dynamic uses, ticked one by one
For each, "checked, absent" or "present at file and line":
- a route or a handler: a nested function with a decorator inside `create_app`, never called by name;
- a subcommand: chosen from `sys.argv` in `findaline.py` and the tools' `main`;
- a process target: a function handed to `spawn` or run as `python <file>`;
- a source or a layer: reached through the catalogue's `FAMILIES` and `SOURCES`, or by `getattr`;
- a field read through a built name (`f"{kind}_rate"`, `f"{kind}_day_max"`);
- a setting read from the environment by a prefix (`FINDALINE_LIMIT_`, `FINDALINE_3D_`), named in `compose.yaml`
  or an example file;
- a locale key built at run time (`field.{}.label`, `error.{}`, `choice.{}.{}`, the viewer's `ui.layer.…`
  patterns): a key is "used by pattern" until the pattern's values are checked;
- a name used only from JSON or YAML: a metric in a dashboard or an alert rule, a secret's file name;
- a viewer export used only by a Python test that bundles the module by its path; a global written by Python
  for the page;
- a numba kernel: the coverage data cannot see it, so "never run" means nothing for it;
- an optional dependency group (`tui`, `ui`, `tools`), a module found by `find_spec`;
- a name in a string of the Dockerfile, `compose.yaml`, a start script or the CI workflow.

## Step 3: the live branches
The same search on every branch ahead of `main` and on the parked ones your brief names. Used there: the verdict
is "used on a live branch".

## Step 4: the history
`git log -S<name>`: the task that removed the last use (its `history/` tag), and any decision of the roadmap to
keep the code.

## Step 5: what a run can tell
The coverage data (not for kernels). For a route, whether the user can supply the public site's per-route counts.
For a tool, whether its `--help` still runs in the snapshot.

## Step 6: is it a public interface
Documented in the README, a `--help`, an environment variable's example or an endpoint: then removing it is a
change of behaviour, and the verdict is "public interface".

## Verdicts
`unused`; `used only by its own tests`; `used only by tools`; `kept for old stored data` (which data, since when);
`a record of a past measurement`; `public interface`; `used on a live branch`; `not unused` (the dynamic use, with
file and line); `cannot tell` (what would settle it). Without steps 1 and 2 recorded, the only verdict you may
give is `cannot tell`.

## Tools and studies
- **Operational:** a rule or a doc names it for verifying or measuring (the truth check, the perf tools,
  `check_source`, `source_docs`, the test lock).
- **Generator:** it makes committed data and runs again when a provider adds data.
- **Record:** a number it made stands in the docs or the roadmap: cite the line and the commit that made it.
- **Dead:** none of these, or it no longer starts.
Give the kind, the evidence, and the seconds its test file costs in a full run (from the test times of your
packet).

## What you give
One row per item for the register: `id`, category, path and symbol, lines, verdict, the record of steps 1 to 6
(a file in your scratch folder), your proposal (remove, keep, freeze, later) and a group (category and area), so
that the user can decide group by group. Then the final message of [common.md](common.md).

## In the catch-up
Your brief says so ([../spec.md](../spec.md), section 3.13). Your candidates are then only those the catch-up
takes: new against the start's list, and in late code or with their last use removed by a picked commit. Steps 1
to 6 and the verdicts are the same, at the catch-up commit.

## Limits
You remove nothing. An item that only old stored data needs is never proposed for removal without saying which
data would become unreadable.
