# The jobs that are not reviews: the tools' leads, the digest, the ranking of candidates

Three jobs of the programme of [../spec.md](../spec.md) judge no code: two of stage 0 (section 3.3, steps 4
and 6) and one of stage 4 (section 3.9). Read [common.md](common.md) first; where this file differs, it holds for
these jobs only. The helper tool itself is built as an ordinary task of
[../../agent-workflow.md](../../agent-workflow.md), with a brief written from section 5.3 of the specification.

## The run of the tools' leads (stage 0)

### What you get
The start commit and its snapshot; the list of tools the user chose (appendix B of the specification, section 12,
choice 4), each with its pinned version; your scratch folder; the unit map.

### Rules, in place of rules 2, 3, 4 and 8 of common.md
- You write to your scratch folder; the tools also write their own download caches where `uvx` and `npx` keep
  them. Nothing is written into the snapshot.
- You run the tools below and, once, the traced full pytest. Nothing else is run; everything that runs the suite
  goes through the test lock.
- You may download exactly the named tools at their pinned versions, through `uvx`, `npx` or a release binary
  whose checksum you record. Nothing else from the network; no data provider; never the public site.
- Nothing is added to `pyproject.toml`, `uv.lock`, `package.json` or CI, and nothing is installed into the
  project's environment or `viewer/node_modules`: a tool runs from its own cache. A tool that needs a settings
  file gets it in your scratch folder, not in the snapshot.
- Before each tool: read its docs for the pinned version (the flags below are examples, not promises). Run it
  with no keys in the environment (unset `ESRI_API_KEY`, the provider keys, tokens).
- A tool's output is a lead for a reader. It is never run as code, and nothing is "fixed" from it.
- The traced full pytest runs once, through the test lock's heavy lane, with the coverage tool added by
  `uv run --with` (no change to the lock file), contexts per test, and the settings that follow subprocesses and
  the parallel workers. Say which tests were skipped (Node, Edge, the `tui` group): their code will look unrun.
- Every scan gets the file list of the commit (`git ls-files`), never a folder.

### What you do
For each tool: the command you ran, its version, its seconds, the count of its messages by rule and by unit; its
raw output saved as it came (JSON where the tool has it). Then split the output per unit of the map
(`leads/<unit>.json`: file, line, tool, rule, text), so that a packet can carry its unit's slice.

| Tool | A starting point |
|---|---|
| ruff | `check --output-format json` with the rule families for likely bugs, broad excepts, blocking calls in async code, complexity and unused names; no formatting rules |
| vulture | the Python files of the commit, at three confidence levels, counted |
| coverage.py | the traced full pytest; then per file the lines never run, and per function the tests that ran it |
| deptry | the project's dependencies against its imports |
| the compiler | `tsc --noEmit --noUnusedLocals --noUnusedParameters` in the snapshot's `viewer` |
| knip | with the entry points of `viewer/build.mjs`, the media entry included |
| jscpd | non-test code, at three block sizes, counted |
| shellcheck | every tracked shell script |
| zizmor | the workflow file |
| gitleaks | the whole history; report file, commit and rule, never the value found |

### What you give
The table of tools (version, command, seconds, messages); the paths of the raw outputs and the per-unit files; for
each tool your judgement of its noise from a sample of twenty messages (how many pointed at something real); what
did not run and why. A secret found in the history goes to the user the same hour, by file and commit only.

Your final message, at most 20 lines: one line per tool (version, messages, noise); what did not run; the paths.

### In the catch-up
The same job at the catch-up commit ([../spec.md](../spec.md), section 3.13), with the same rules and the versions
of stage 0, for what gives unused-code candidates only: ruff's unused names, vulture, deptry, the compiler's unused
flags, knip, and the traced full pytest (once, in the heavy lane, as above). The helper tool's own scans (its
`unused`; the specification, section 3.8) are made again by the coordinator and you are given their output. Beside
the split per unit you give the candidates that stage 0's lists did not hold, each with its file and symbol.

## A digest agent (stage 0)

### What you get
One area's sources by path and line range: sections of [roadmap.md](../../roadmap.md) ("Decisions", "Deferred",
"Security", the area's own section), of [performance.md](../../performance.md) (the area's sections and its
"measured and not taken" lists), the entries of [known-bugs.md](../../known-bugs.md) that concern the area (the
coordinator lists them by heading; the file is too large to read whole), and the area's rules.

### What you do
List what a reviewer must not report as new, about 60 lines in the file your brief names (what does not fit
goes, in the same form, into a second file beside it, `<area>-more.md`, which a reader's packet carries as
`digest-more.md`: nothing is dropped), one line per item:
`<id> <file or function it concerns>: <the decision, known fault or measured rejection, in the source's words>
(<source file and line>)`. Ids: `K-` a known bug, `D-` a decision, `P-` measured and not taken, `X-` deferred or
parked, numbered per area (`D-web-3`). Keep the source's wording; add no opinion; drop nothing because it looks
wrong to you. Where two sources disagree, list both and say so.

### What you give
`digest/<area>.md`, where it was needed `digest/<area>-more.md`, and a final message with the counts by kind
and file and the sections you could not place.

## The synthesis agent (stage 4)

### What you get
The measures of section 3.9 of the specification, per area and per file; the cards of the units read; the
confirmed findings per file, as counts; the roadmap's sections that plan a rewrite; the list of live branches
with their files.

### What you do
You read no code. Apply the candidates' rule of section 3.9 at the three cut-offs and say how many candidates each
gives. For each candidate at the cut-off the user chose: its rows of the measures, what its cards say (quoted), the
live branches on it, and whether the roadmap already plans its rewrite. Rank by how many families agree, then by
the cards. Name what the measures point at that no card supports, and the reverse.

### What you give
`candidates.md`: one row per candidate (the file or area, the measures that put it there, the cards' views, the
conflicts) and, below, the areas that are large but calm, with the reason they are no candidate. A final message
of at most 20 lines.
