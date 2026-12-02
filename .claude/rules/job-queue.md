---
paths:
  - "jobs.py"
---
# The job queue: the claim and the worker's shared memory budget

What `jobs.py` holds: docs/code-map/web.md. `web-app.md` loads with `jobs.py` too (the worker's processes, the
events, the tiers, the waiting loops); `search-pipeline.md` holds a compute slot's budget (`search.slot_memory`).

## Must stay in sync

- The worker's shared memory budget (migration 20; `Limits.memory_fixed_gb`, `memory_pixel_bytes`,
  `Limits.reservation`, `Scheduler.budget`): `Jobs.claim(budget=)` stays one statement in one write transaction, its
  head (`_HEAD`) taken only if `_FITS` (this worker's computing jobs' `_RESERVED`, the sum of `_RESERVES` of
  `jobs.box_mpx`, which the download phase's `set_search` stores; NULL: the whole room); without a budget the
  statement is `tests/test_web.py::CLAIM_BEFORE`, word for word. The head is the claim's order, taken anew at every
  claim (the user's "As built", 2026-12-01): a held job is passed only by one that ranks ahead of it then (a user with
  fewer jobs downloading or computing, or a job added earlier). The room is `search.compute_room` of the one reading that
  `slot_memory` takes (`Scheduler.memory`); a search's own budget never follows the queue. `Jobs.hold` writes
  `held_at` only when `_HELD_HEAD` reads true (no write transaction otherwise); the page's note is
  `error.memory_wait` (`viewer/src/app/useJobs.ts` `waitingLine`). `metrics.py` counts the reserved bytes through
  `reserved_bytes` (the same `_RESERVED`) in `Metrics._compute_budget`, a part of its own, from `BUDGET_FILE`.
