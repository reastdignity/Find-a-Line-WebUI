---
paths:
  - "search.py"
  - "cache.py"
  - "runs.py"
  - "tests/regression.json"
  - "tests/test_run_hold.py"
  - "tests/test_resume_cut.py"
---
# Which unfinished run a tiled search takes up (`search._open_run`)

What the functions hold: docs/code-map/search.md. The user's decisions of 2026-12-16. `search-pipeline.md` and
`run-files.md` load with `search.py` too.

## Must stay in sync

- What a run is compared by, beside the search's hash: `search.CUT_KEYS`, `_cut_of` and `_open_run`'s `fitting`
  change together, and the tests' stand-ins follow (`tests/test_search_findings.py` `_plan`, `_unfinished`).
  Something new that shapes a tile's lines and is not in `_search_key` goes into `_cut_of`, never into
  `_search_hash`. A run whose `progress.json` lacks a key of `CUT_KEYS` is never taken up (stored data: no
  migration; its search starts anew and the folder stays).
- `search.RESULTS_DIGESTS`: every change of a pinned checksum or count of `tests/regression.json` (a re-baseline,
  one of new data too, and a new entry) adds a row, the next version with the digest that
  `tests/test_resume_cut.py::test_the_results_version_follows_the_pinned_results` names. A row is never changed:
  the test cannot tell a changed row from a right one.
- `data_used.json`'s `data` holds the entries of every session once a tile of an earlier session exists
  (`search._sessions_data`, this session's first); its `area` and `slope_file` are this session's.

## Pitfalls

- The process that computes a tiled run holds it (`cache.run_lock`: an OS lock on `runs/_locks/<run id>.lock`,
  which ends with the process) from `_open_run` until `save_run` saved it or failed, or `search_lines` raised. A
  new caller of `search_lines` calls `save_run` after it or ends its process; a long-lived process that kept a
  hold would keep every later search of the same request off that run.
- The lock file never lies in the run folder (tests pin the folder's listing; a removal renames the folder). A
  name in `runs/` that starts with "_" or "." is no run: a new reader of the runs folder skips them. On Linux
  a lock file stays after a run that was not saved; it is empty and harmless.
- A folder that holds `run.json` is never taken up (one whose state still says "running" gets its "done" mark
  from the next search of the same request). The cleanup of a failed save (`_not_saved`) rests on both rules: only
  the holder saves into a run, and a saved folder is never taken up. Change neither alone.
- `fitting` is asked before the hold and again under it (the state may have changed). A run that does not fit and
  is not saved is never held, written or named in a line.
- A kept tile size is checked against the site's limits and a compute slot's budget (`_kept_size_allowed`), never
  against the memory free now: it moves between sessions, and the tiles must stay the same.
