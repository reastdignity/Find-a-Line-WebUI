---
paths:
  - "tools/cdd_fetch.py"
  - "tools/raster_inventory.py"
  - "tests/test_cdd_fetch*.py"
  - "tests/test_raster_inventory.py"
---
# The bulk fetches: Portugal's and Wallonia's download centres, Spain's CNIG, and the inventory of a download

What the tools hold: docs/code-map/tools.md (`cdd_fetch.py`, `raster_inventory.py`). How Spain's files are followed
from one CNIG list to the next, and what has run on real data: docs/mirror-hosting/updates.md. Cutting a fetch area
into a mirror dataset is `providers.md` (`tools/mirror_tiles.py`), publishing it `mirror.md`.

## Must stay in sync

- The fetch area (`<inputs>/<product>/`: `manifest.jsonl`, `done.jsonl`, the files) is written by `cdd_fetch.py` and
  read by `mirror_tiles.Fetched` and `_resolve_fetched`: a manifest's `size` is the file's exact bytes or empty (the
  cutter refuses a file whose bytes differ), Spain's list size goes under a key of its own, and `version` is
  `spain_version` (CNIG's id and the list's size text), so a file CNIG issues again under its name is a newer version
  to the cutter until it is fetched. `tests/test_cdd_fetch_spain.py::test_mirror_tiles_reads_the_area_unchanged`.
- **Held** = the last row of an id is whole (a sha256) **and** the file is at its path. `_resolve_fetched` skips a row
  without a sha256 before "the last row holds", so a damaged file is moved to `old/` first and its damaged row
  appended after (`test_a_damaged_adopted_file_is_replaced_and_its_source_keeps_its_bytes`); nothing in `old/` is
  overwritten or deleted by the tool, and only `spain-restore` moves a file out of it (a held copy back to its path).
- **Check first** (the user's S24): a new version of a held whole file is fetched into `new/` through the `Job.into`
  hook of `_fetch_loop` (the identity for Portugal and Wallonia) and recorded in `incoming.jsonl`, no done row; only
  spain-check's promote ((1) held file to `old/` under `_own_version`, (2) copy in, (3) done row, (4) state) puts it
  in place (`test_a_changed_version_moves_the_held_file_to_old_first` now runs fetch then promote). An id with any
  waiting copy is not asked (`spain_waiting`, one definition); the held pass skips `new/` and an id mid-promote only
  when the path's bytes hash to its copy's. `mirror_tiles` reports a waiting id as "a newer version in the manifest".
- **The kept row** (`_record_kept`, `_kept`): a held copy recorded under the manifest's version, `kept_version` the
  bytes' own, `served_sha256` the damaged served copy's. Whole, so held and the cutter's input of the listed version
  (`test_mirror_tiles_reads_a_kept_row_as_the_listed_versions_input`); `spain-diff` and `status` count it apart;
  neither `spain-fetch` nor `--retry-served` asks it (the user's S23). "older heights" when width, height, dtype,
  nodata differ or res or origin by more than 1 mm (`_within`); the CRS code never.
- **spain-restore's candidates**: a last row "damaged as served" for the listed version, or a zero start only
  (`_ZERO_STARTS`: the exact texts of `download()` as of d80026e0 and of `ZeroStart`, in step with both) dated after
  the last row and after manifest.jsonl's mtime (so: spain-check and spain-restore before any new spain-plan). A file
  at a path is taken only through `restore.jsonl` (the journal written before each rename) and only with the line's
  sha256. `_old_base` gives the names `_aside` gives: the restore finds copies by it.
- **spain-check's damage** (`_check_damage`): "damaged as served" only for a row whose check is "fetched"; a header
  unreadable for the file's own sake (`_UNREADABLE`, in step with what `raster_inventory` writes after "header:" on
  GDAL 3.12: `test_a_header_unreadable_as_the_scan_writes_it_is_damaged_as_served` scans real damaged files) but never
  for the environment's words (`_NOT_THE_FILES`). Every writer of done.jsonl calls `_repair` before its first append.
- The inventory's lines (`raster_inventory.py`, format 1 in its docstring) are what `spain-adopt` and `spain-check`
  read: `decode` ok, sparse, failed or skipped, `checked == total` for a file whose every DEFLATE block passed its
  checksum (an uncompressed file has none: decoded, not verified), `magic` zeros
  (`tests/test_cdd_fetch_inventory.py`: a real inventory into both commands, and the fields the fetch reads).
- Spain's name rule (`spain_name`: `SPAIN_DATUMS`, `SPAIN_ZONES` 27 to 31, `_SPAIN_COLLECTION`) gives the collection
  `<product>-h<zone>` and the sheet key; V1's and V2's spellings of one sheet give one key. A name it cannot read is
  reported, never guessed. A new spelling in a fresh list: a case in `test_cdd_fetch_spain.py`'s name table first.
- `spain-adopt --list`: several lists are kept lists, taken oldest first by their `taken` in lists.jsonl whatever the
  command line's order; a file takes the version of the newest list whose size text its bytes fit (within 0.005
  MiB), else the oldest naming it (`test_adopt_orders_the_lists_by_when_they_were_answered`,
  `test_adopt_records_a_file_under_the_newest_list_its_bytes_fit`). A damaged row only for damage beyond doubt
  (inventory "failed" or zeros); none while a sparse or open-messages copy of the id is still under `--from`.
- A served file whose first 8 bytes are zero is recorded ("damaged as served", not a failure, no break in the
  failures in a row) only with a Content-Length and when the id's last row already says its first bytes were zero
  (`_ZERO_ROW`, adopt's "its first 16 bytes are zero"; never another damaged row). Anything else without the magic
  stays a failed file: a page stops the run at five, an outage serving zeros records the known ids it meets
  (`--retry-served` asks them again). Tests: `test_a_known_zero_start_served_again_is_recorded_not_failed`,
  `test_other_starts_still_stop_the_run_at_five`, `test_recorded_zero_starts_do_not_break_the_failures_in_a_row`.
- `cdd_fetch.py` is standard library only (it runs alone beside a fetch area, also from a copy of the file);
  `raster_inventory.py` imports nothing of the repository and reconfigures its own streams to UTF-8.

## Pitfalls

- **A download id is personal** (issued to the user's account): it never reaches a file name, a row, a log, an
  error text or a printed line; it is masked the moment it is read (`test_the_id_is_masked_the_moment_it_is_read`).
  A JNLP's own file name holds the id: never list a folder of JNLPs unmasked, never commit a JNLP, a list answer or
  a network capture. Nothing of CNIG's Java client enters the repository (no jar, no decompiled code, no quoted
  expression): the tool speaks the protocol from three facts (docs/mirror-hosting/updates.md).
- **Requests to CNIG**: one list GET per JNLP (CNIG's https host, no redirect) and one GET per file, files only from
  `ftpcdd.cnig.es` (http or https); no HEAD in the tool and Java's headers (the user's decisions of 2026-12-04; one
  small HEAD test from a script on their word of 2026-12-05, updates.md); no cookie sent back (`Http(cookies=False)`,
  `test_a_cookie_the_*_host_sets_is_never_sent_back`); Portugal's and Wallonia's stay https only with the project's
  name (`test_the_real_addresses_hosts_and_headers`). A real request to CNIG only on the user's word.
- **The inventory never writes under the folder it scans**: `GDAL_SETTINGS` (no `.aux.xml`), `out_refusal` (an
  `--out` inside the folder by any spelling, or a symbolic link). The user's download may be their only copy.
- **List sizes are approximate** (MiB with two decimals) and CNIG corrects them in batches: never compare a list's
  size with a file's bytes to call it changed; only the server's Content-Length decides a fetched file.
- A detached `spain-fetch` runs from a copy of the tool beside its area: a change on a branch does not reach it.
