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
- A search equal to one of the same user's that waits, downloads or computes is refused (`Jobs.same_search`, 409
  `same_search`; the user's decisions of 2026-12-16): for every user whatever the limits, so it never sits behind
  `admission`'s early returns; whatever stores a search goes through `web.queue` with its validated parameters, which
  hands the check to `add(check=)` (the insert's transaction: `tests/test_same_search.py`). Equal is `jobs.compared`:
  the validated `SearchParams` without `name`, the drawn or uploaded geometry as it was sent. A new request field
  that must not make another search goes into `compared`'s `exclude`. A stored row of the same geometry is validated
  by `_SameArea` (no second check of the area inside the write transaction). `error.same_search` is the user's
  sentence, word for word.
