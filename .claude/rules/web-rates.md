---
paths:
  - "web.py"
  - "jobs.py"
  - "accounts.py"
  - "audit.py"
  - "settings.py"
  - "tests/test_public_rates.py"
---
# The web app's rates, the favourites lists' bound and the database connections

What each holds: docs/code-map/web.md. `web-app.md` loads with these files too; the limits' table is
docs/public-site.md.

## Must stay in sync

- A database connection of `jobs.py`, `accounts.py` or `audit.py` is opened with `_use()` (committed, then closed),
  `_write()`, `contextlib.closing(self._db())` or try/finally: `with self._db() as db:` commits and leaves the
  connection open. `tests/test_public_rates.py` reads the three modules for any other form.
- A rate that must refuse before a route reads anything is a dependency named first among the route's parameters
  (`favourites_user`, `edit_user`, `starting_user`: FastAPI resolves them in their order and once a request);
  `run_access`, `own_run` and `own_job` stay named on the route itself
  (`tests/test_public.py::test_every_route_has_its_access_rule` reads them there). A new route that changes a
  user's own things names `edit_user` first; `run_again` keeps `add_job`'s order (the rate, the quotas, then the
  request's validation); `estimate` checks its rate before `parse`.
- A new rate kind: `Limits.<kind>_rate` and the validator's list, `settings.PUBLIC`, `web.RATE_NAMES`,
  `error.rate_<kind>`, the row of docs/public-site.md, tests/test_units.py's list of kinds, the bundle rebuilt.
- The two favourites lists (`GET /api/favourites`, `GET /api/runs/<run>/favourites`) stay `async` and build their
  answer in a pool thread through `FavouriteListSlots` (`app.state.favourite_lists`), all SQLite work in the build
  or in sync dependencies. A favourite's stored `data` goes into the answer as its stored text, never parsed row
  by row (`jobs.readable_text` tells which rows a browser reads); whether a run may be opened is `may_open` with
  the runs' rows of one query.
- Whatever stores a job or a quick task for a user goes through `queue` or `quick`: they read the user's status
  once more after the insert (`blocked_now`) and cancel or drop what a user blocked meanwhile has stored.
- The web process only reads the Geofabrik index (`osmextract.cached_index`, `web.osm_index`): it never calls
  `osmextract._index`, `region` or `download`. The worker fetches it (the OSM job `OSM_INDEX_JOB`).
