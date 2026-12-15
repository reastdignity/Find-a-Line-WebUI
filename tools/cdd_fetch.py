"""
Bulk fetch of elevation models into a folder, for the mirror: Portugal's lidar terrain and surface models from
DGT's data centre (CDD: https://cdd.dgterritorio.gov.pt, CC BY 4.0, a free account's login) and plain file lists
(`fetch-list wallonia`: Wallonia's ten province ZIPs, CC BY 4.0, no login) and Spain's 2 m and 0.5 m terrain and
surface models from CNIG's Centro de Descargas (the `spain-*` commands, below). It runs for days on another machine (a
home server) in a stock Python container: standard library only, Python 3.11 or newer, no import of this project.
Cutting the files into mirror tiles is a later step, not this tool's.

    python cdd_fetch.py plan [--collections MDT-50cm MDS-50cm ...] [--bbox S N W E]
    python cdd_fetch.py fetch [--pause 3] [--retries 2] [--min-free-gb 50] [--limit N] [--outage-hours 6]
                              [--max-signins-per-hour 6] [--min-rate-kb 20] [--no-lock]
    python cdd_fetch.py fetch-list wallonia
    python cdd_fetch.py spain-lists --jnlp FILE [FILE ...] | --import FILE [FILE ...] --taken <UTC ISO>
    python cdd_fetch.py spain-adopt --inventory FILE --from FOLDER --list LISTFILE [...] [--link] [--take-sparse]
                                    [--take-messages]
    python cdd_fetch.py spain-diff [--json FILE]
    python cdd_fetch.py spain-plan [--allow-gone N]
    python cdd_fetch.py spain-fetch [the options of fetch-list] [--retry-served]
    python cdd_fetch.py spain-check --inventory FILE
    python cdd_fetch.py spain-restore --inventory FILE [--inventory FILE ...] [--apply] [--json FILE]
                                   (lists, adopt --link, plan, check, restore --apply: also --no-lock)
    python cdd_fetch.py status

Everything lives in `--out`, by default `downloads/` beside the script: `downloads/portugal/` (manifest.jsonl,
plan.json, done.jsonl, failed.jsonl, status.json, signins.json (the times the credentials were sent in the last
hour), fetch.log, fetch.lock and `<collection>/<folder>/<item id>.tif`: the folder is a mainland sheet's first three
digits or an Azores island's code), `downloads/wallonia/` (the ZIPs under their own names and the same state
files) and `downloads/spain/` (below). The tool never deletes a fetched file, only its own `.part` files (Spain: and
a fetched copy of bytes known damaged, see "damaged as served"). One fetch at a time per folder: a second one exits at
once (fetch.lock, freed by the system when its holder ends); on a filesystem without locks the run stops
with exit 1 and names `--no-lock`, to be used only when you are sure no other fetch runs on that folder.

`plan` asks the public search (POST /dgt-be/v1/search, CQL2-JSON `s_intersects` for `--bbox`, no login) for every
item of the collections, page after page (1000 items, the `next` link's body token; a repeated page ends it with an
error), keeps the newest version of each sheet and writes one line per item (collection, item id, sheet, folder,
version, size). A download address is minted anew by every search (two searches for one item gave two addresses,
2026-11-15), so none is stored: `fetch` resolves them from the signed-in search just before use, 20 ids per search.

Every request, redirects included, comes at least 1.5 s after the previous one to the same host, one at a time,
only over https (Spain: only CNIG's two hosts, its file server over http too; no ftp:, file: or data: handler; a
redirect elsewhere fails that file) and none after a stop. The tool connects directly: proxy variables of the
environment (HTTP_PROXY, HTTPS_PROXY) are not used.

`fetch` signs in through the site's Keycloak form (credentials only from the environment: CDD_USER, CDD_PASSWORD;
each of 3 characters at least, as a shorter value could not be masked). The sign-in never leaves https and the
site's and the realm's hosts (a redirect or a form action elsewhere stops the run before anything is sent there);
the credentials are sent at most --max-signins-per-hour times an hour, 60 s apart at least, across restarts too
(signins.json, written before they are sent; a time in the future counts as now; a file that is not a list of
numbers stops the run before any request: remove it to start the count anew); a host is the same with or without its
default port (:443). Every sending of the credentials counts towards three sign-ins in a row, answered or not. It
then fetches every file of the manifest not yet done, a pause between files, into `<file>.part`, synced and renamed
when it checks (TIFF magic, the item's stated size); its sha256 goes into done.jsonl. A download answered by the
login page, a 401/403 or an HTML page means: sign in again and retry the file once; a 404 means: a fresh address and
one retry; three sign-ins without a file between them stop the run; a refused sign-in stops it at once (no loop
against the login form). 429/503: a growing wait honouring Retry-After (at most 30 min, 6 times a file; status.json:
"waiting: server asked to wait"). A network error before an answer's headers (no route, DNS, a reset, a TLS failure,
a timeout) is an outage of the step that failed (the sign-in, the address search or the download with its
redirects): it fails no file; only that same step coming through ends its outage (the sign-in or the search
returned, the download got its headers), another request to the same host does not; the waits double with each such
error (30 s to 15 min) and go back to 30 s only when the failing step has come through or a file completed; when one
step's outage has lasted --outage-hours the run stops (exit 4, the message names the host and the step). A body
failure is not an outage, so hours of a good transfer never count (status.json: "waiting: network"). An error after
the headers (the body stalls, is reset or cut short) is that file's attempt: tried again after 30 s and 60 s, the
third time it counts as failed (not again in this run). A malformed answer (a bad redirect, a broken status line)
fails the file. A failed file is tried again at the end of the run (at most `--retries` times) and at the next run,
after the others; five failed files in a row stop the run; a file slower than --min-rate-kb for 5 minutes fails.
Free space under `--min-free-gb` (plus the next file) stops it. SIGTERM or Ctrl-C drops the current `.part` and
exits 0 with the state saved; a second `fetch` continues where it stopped. `status.json` is rewritten every few
files and every 1 GB of a long file; an unexpected error leaves it at "stopped: error (...)". A line of done.jsonl
or failed.jsonl that is not UTF-8 or JSON is skipped with a log line. done.jsonl decides what is done: a file
deleted by hand after it was recorded is not fetched again, nor an item a new plan lists with another version or
size (fetch and status count them and say how to fetch them again: remove their lines from done.jsonl). Delete a
collection's files only when its mirror product is cut and verified (tools/mirror_tiles.py cuts a product once, when
all its files are there): a file deleted earlier holds that product back until its done.jsonl line is removed and it
is fetched again.

`fetch-list wallonia` fetches the embedded list (addresses and sizes read 2026-11-15) the same way without a login;
that server ignores Range, so a broken file starts again from zero; the size must equal the list's (a different
Content-Length stops that file before its body is read). `status` prints every area: files and bytes done and left,
the last error, the time left at the measured rate (Spain's: held (adopted, kept), wanted, left by the lists' sizes,
waiting for spain-check, the newest list's time; no request).

Spain (`downloads/spain/`, the area): CNIG publishes MDT02/MDS02 (2 m) and MDT50CM/MDS50CM (0.5 m) as tens of
thousands of GeoTIFF sheets, and the 0.5 m models change (a definitive V2 replaces a provisional V1 region by region,
new regions come, a file may be issued again under its name). The area knows what it holds and says, from a fresh
list, what changed; then it fetches only that.
- A collection is `<product>-h<zone>` (mdt50, mds50, mdt02, mds02; zones 27 to 31); WGS84 files have none and are
  counted, never fetched. `spain_name` reads a file's name whatever its separators and case: product, zone (H30 or
  HU30), sheet (the four-digit number, a letter after it, every part up to COB<n>: `extendida`, `Bis`, `C`
  included; its parts joined by `-`), release (a closing V<n>; none without one); the folder is the sheet number's
  first three digits. A name it cannot read is reported by every command that meets it and is in no collection; two
  names with one (product, zone, sheet, release) are twins, both kept and reported; an address whose folder names
  another zone (Huso29, H29) is reported. A file's version is `spain_version`: CNIG's own id of the file and the
  list's size text (`<id>:<MiB>`, a decimal comma read as a point).
- `spain-lists --jnlp`: a JNLP file of CNIG's Java client gives a download id (its second `argument`; the file is
  refused unless its codebase is exactly SPAIN_CODEBASE), and the tool asks SPAIN_LIST_URL (its own constant, never
  an address from the file) once: one GET, `User-Agent: Java/21.0.11` and `Accept: */*` (every Spanish request
  carries these two headers, Portugal's and Wallonia's AGENT), no redirect followed, no retry. The answer (one
  `<URL>|<size in MiB>|<CNIG's number>` per line) is refused whole when it is not 200, empty, HTML, cut short
  (Content-Length), holds the id, has a line of another form or an address off ftpcdd.cnig.es (http or https):
  only the log's sentence remains. A good one is kept as it came, `lists/<taken, UTC>-<n>.list`, with its row in
  lists.jsonl (file, taken, entries, sha256, origin "jnlp" or "import"). `--import` keeps answers already on disk
  (no request; `--taken` says when they were answered; the same bytes are kept once).
- The current lists: each product is spoken for by the newest list (by `taken`, then the later row) naming a file of
  it with a zone: one list per product basket, so a newer list of one basket leaves the other baskets' lists current.
  Of each (product, zone, sheet) the highest release is wanted (no release counts as 0; twins all).
- done.jsonl is the ledger (appended; the last line of an id holds): {id, collection, path, sha256, size, version,
  etag, last_modified, fetched, check "fetched" | "decoded" | "damaged: <why>" | "damaged as served: <why>" |
  "kept: <...>", and as they apply: adopted, list_fit (adopted files), was_sha256 (damaged rows: the damaged bytes'
  sha256), checked, blocks_sparse, verified (rows from an inventory), kept_version, served_sha256 (kept rows, see
  spain-restore)}. Held = the id's last row is whole (a sha256) and its file is at
  its path (one stat per row): the ledger alone never holds a file; a whole row whose file is gone is "recorded, file
  missing", counted by spain-diff, spain-plan, spain-fetch and status, and fetched again. A file at a path is
  trusted only through its row: one found where no whole row describes it is never recorded.
- Check first, then replace (the user's S24, from the round after 2026-12): a new version of a held whole file never
  displaces it before it is shown whole. The fetch puts it beside the held copy, `new/<collection>/<folder>/<id>.<version
  tag>.tif` (its .part there; `.2`, `.3` when the name is taken), and records it in incoming.jsonl ({id, collection,
  path (the new/ name), target (the id's path), sha256, size, version, etag, last_modified, fetched, state
  "waiting"}; a later row of a path holds); done.jsonl gets no row, so the held copy and its row stay as they were
  (mirror_tiles, which reads the rows' paths and never new/, reports the id as "a newer version in the manifest" until
  the copy is taken or the held copy kept). An id with a copy waiting, of any version (a promote or keep begun and
  not finished included), is not asked by the fetch at all, whatever the manifest names now: it is logged and
  counted "waiting for spain-check" until spain-check has settled every copy of it.
  `spain-check` with an inventory that covers new/ (see below) puts a copy that decodes, its bytes hashed again, in
  the held file's place ((1) the held file to old/ under its own version, (2) the copy to the path, (3) a "decoded"
  done row with the copy's ETag, Last-Modified and `fetched`, (4) the state "taken"), keeps the held copy for a
  damaged one when the held copy's own line in the same inventory decodes ((1) the copy to old/ as `.damaged`, (2) a
  kept row, see spain-restore, `served_sha256` the copy's, (3) the state "kept"), and a rerun after a kill between
  any two steps completes them. The other states: "damaged" (a damaged copy with no held copy at the path: a "damaged
  as served" row of its version), "stale" (a copy of a version the manifest no longer names: a newer list came
  before the check; moved to old/ as `<id>.<version tag>.stale.tif` unjudged, never put in place or deleted; the
  fetch asks the listed version once it is settled), "unrecorded" (other bytes than its row's in new/: moved to old/
  as `.unrecorded`), "missing" (found nowhere): after these the fetch asks the version again. A kept row's bytes are
  filed in old/ under their own version (its `kept_version`, which a second keep passes on), never the listed one it
  was kept for. An id with no held whole copy (new, recorded with its file missing, damaged, or other bytes at its
  path) and no copy waiting is fetched straight to its path, as before. Nothing but a `.tif.part` in new/ is ever
  removed (by the next fetch, after a kill); the queue walks new/ only for that, and no command reads a file in new/
  as a held file.
- Every rename, link and removal of the area's files (the rasters, old/, new/, lists/, the manifest, the .part files)
  passes `_guard`: its paths must lie below the area's own folder, compared by identity (os.path.samefile on each
  folder above, after realpath), never the area itself; `_move` (the one rename of a raster) never goes over an
  existing file. Nothing in old/ is overwritten or deleted. Nothing is made or opened before its guard (an item's
  folder, a list's and the manifest's .part, the manifest's dated copy, status.json, diff.json), so a junction
  inside the area leading out gets nothing created behind it; a refused path in spain-fetch or spain-check is that
  file's error (logged, failed.jsonl for the fetch, exit 1 at the end) and the run goes on. Outside the guard: the
  appended jsonl files and their repair at fixed names in the area, and spain-diff's --json FILE, where the user
  names it. Where the filesystem gives no file identity (st_ino 0 on some network shares, where samefile holds for
  any two paths) the guard refuses everything, by design.
- The inventory (tools/raster_inventory.py, format 1 version 2): an inventory holding a line without "v": 2 is
  refused whole; an "unread" line is no line (it drops what an earlier line of its name said).
- `spain-adopt` takes the files of an earlier fetch into the area without a byte copied: for each line of an
  inventory of `--from` of a wanted file in the given lists, decode "ok" and no open_messages ("sparse" too with
  --take-sparse, open_messages too with --take-messages), its size and time on disk still the inventory's: a hard
  link `<collection>/<folder>/<id>.tif` and a done row (the inventory's sha256 and bytes, the list's version,
  `fetched` the file's time, check "decoded", list_fit, blocks_sparse, verified). A taken file whose blocks were not
  all checked (`checked` below `total`) is counted apart: "no checksum: not verified". Every file not taken is
  counted by its reason (not in a list, a name the rule cannot read, not wanted (no zone), held already, recorded,
  file missing, damaged in the ledger, zeros, not a TIFF, not decoded, failed, sparse, open messages, missing under
  --from, changed since the inventory, another file at its path in the area, its path in the area leads outside
  the area: exit 1). With --link a wanted file refused as
  failed or zeros gets a damaged row (`"adopted": false`, was_sha256 its bytes; no file moved, no link made): the
  fetch then knows the bytes it must not accept again, and adopt never takes it later. A file refused as sparse or
  for its open messages gets no row, only its count: a later run with --take-sparse or --take-messages takes it,
  and without that spain-fetch asks for it and spain-check judges what the server gave. Every copy of an id is
  looked at (two inventory names for one id): a good copy is taken even when a failed one sorts first, no damaged
  row is written for an id that got adopted, and the ids with more than one copy are counted. The link target
  passes the guard always, there or not (a junction inside the area leading to --from is refused). The area and --from must not lie one inside the other (by identity: \\\\?\\ spellings, 8.3
  names, case, junctions); on two volumes, or a link refused, is one error; never a copy; nothing is written under
  --from. Without --link it only reports. A second run does nothing; a run after a kill between a link and its row
  writes the row (the link is the same file as the source). The lists are named by their number, never by their path.
  Several lists are taken oldest first by when each was answered (`taken` in lists.jsonl), whatever their order
  on the command line, so each must be a kept list (one not kept is refused); a file is recorded under the newest
  list whose size text its bytes fit (that list caught up with the file), else under the oldest naming it (the list
  it was fetched from: a size text changed since makes it "changed" in spain-diff, and spain-fetch fetches it
  again). The files whose bytes fit lists that give different CNIG ids are counted apart (recorded under the
  newest). A sparse or open-messages copy keeps the damaged row of another copy of its id from being written only
  while it is still under --from as the inventory saw it.
- `spain-diff` (a report only: stdout and diff.json, with every id in --json FILE) counts per collection: new (wanted,
  no row), changed (held, wanted, another version: by CNIG's id only, the size text only, both, and how many held
  files' bytes fit the new size within its rounding, +-0.005 MiB), superseded (held, its sheet listed with a higher
  release), gone (held, not listed, no higher release), damaged, served (damaged as served for the listed version),
  missing (recorded, file missing), same, kept (held, a kept row of the listed version: not fetched), waiting (not
  held in the listed version, a copy of it, any version, waiting in new/ for spain-check: not fetched until spain-check
  has settled it, not "changed"), held_misfit
  (same, its bytes not fitting the size text; a report only); per
  product the sheets with V1 only, V2 only, both; twins, unreadable names, the files not wanted, ids of the lists
  and the ledger that differ only by case, the MiB to fetch (new, changed, damaged, missing).
- `spain-plan` writes manifest.jsonl whole from the current lists: {collection, id, folder, version, size (null:
  the list's size is approximate), url, sheet, release, cnig_id, list_mib, list}; a held file no longer listed stays,
  marked `gone` (the current list of its product). It refuses when held files are gone unless --allow-gone names at
  least their count (a list cut short must not pass unseen), and always when two ids of the lists and the ledger
  differ only by case (one path on Windows; no flag overrides it); the previous manifest is kept as
  manifest.<UTC>.jsonl.
- `spain-fetch` fetches every manifest row not held in its version one at a time with the machinery above (the
  pacing, the waits, outages, the disk guard, `.part`, the lock, SIGTERM): plain GETs, no Range, no cookie, only
  ftpcdd.cnig.es (http or https; a redirect elsewhere fails the file); a file counts when its body is its
  Content-Length and starts with the TIFF magic; its sha256, ETag and Last-Modified go into its row (check
  "fetched"). A file still at the path is hashed first: when its sha256 is the sha256 of the id's whole last row (a
  held whole copy) it stays, and the new version is fetched beside it into new/ (check first, above; the version
  tag: every character of the version that is not a letter or digit written `-`); else it is moved by a rename to
  `old/<collection>/<folder>/<id>.unrecorded.tif` (`.2`, `.3` when a name is taken) and the new file takes the path
  by a rename. An adopted hard link's source keeps its bytes either way. An id with a copy of any version waiting in
  new/ is not asked ("waiting for spain-check"; --retry-served neither). Damaged as served: a fetched file
  whose sha256 is the was_sha256 of the id's last damaged row is not kept (the damaged bytes are already in old/ or
  under --from); its row is `sha256: null, was_sha256, check "damaged as served: <why>"`, and the id is not asked
  again until the manifest names another version of it. Only a non-null was_sha256 does this, and only bytes shown
  damaged get one ("failed" and "zeros" at adopt or at check, a fetched file's unreadable header at check): bytes
  merely undescribed by a row never do. A false "failed"
  verdict is undone by `--retry-served`: every id whose last row is "damaged as served" is asked again and what
  comes is recorded as "fetched" whatever its sha256 (`"retried": true`); spain-check then judges it like any
  fetched file. A file served with its first 8 bytes zero and a Content-Length whose id's last row says its first
  bytes were zero (an earlier copy's damage) gets a "damaged as served" row at once (sha256 and was_sha256 null,
  size its Content-Length; nothing written, the body not read on), neither a failure nor a break in the failures in
  a row; any other file without the TIFF magic is a failed file. So a page still stops the run at five, while an
  outage serving zeros records the known ids it meets (--retry-served asks them again). Rows marked gone are not
  fetched, nor a kept row of the manifest's version (held; --retry-served neither). A rename that fails (a file
  held open) is that file's error; a later attempt of the run removes the `.part` it left first (a `.part` it
  cannot remove is again that file's error), and a file fetched by a later attempt no longer counts for the exit
  code.
- `spain-check --inventory FILE`: an inventory of the area's own files (names `<collection>/<folder>/<id>.tif`), for
  held files whose line's sha256 is the row's: decode "ok" or "sparse" makes the row "decoded" (with checked,
  blocks_sparse, verified; a kept row stays as it is, counted "kept"); "failed" or `magic` "zeros" moves the file to
  old/ first (`.damaged` before the extension) and then appends a damaged row (was_sha256 the row's sha256), so
  tools/mirror_tiles.py (which skips a row without a sha256 and keeps the one before) finds its file gone and counts
  it missing. The row's words: "damaged as served: <why>" when its check was "fetched" (the bytes as CNIG sent them,
  hashed from the stream: the fetch does not ask it again for that version, --retry-served does), else "damaged:
  <why>" (adopted, kept, or "decoded" before: bytes whose verdict changed since are not shown to be the server's). A
  fetched file whose header cannot be read for its own sake (decode "skipped", no header, the error "header: ..."
  with GDAL's "not recognized as being in a supported file format", a libtiff "<Function>:" message such as
  "TIFFReadDirectory:Failed to read directory at offset N", "Cannot open TIFF file with ...", or a missing codec of
  code 0, which no TIFF has) is "damaged as served: header unreadable" too; a "header:" error of the environment (no
  such file, permission, a file in use, out of memory, an I/O error; another missing codec or a CRS call match
  neither), any other "skipped" and "unread" change
  nothing. A torn last line of done.jsonl is closed before the first row (`_repair`; spain-adopt --link and
  spain-restore --apply too). A line whose sha256 is not the
  row's: when the file's size and time are still the line's, the bytes at the path are not the row's: moved to
  `<id>.unrecorded.tif` and a damaged row with was_sha256 null (undescribed, not shown damaged: a fetch of the
  same bytes records them as fetched); else the line is older than the file and nothing
  changes (counted), as for a line of the bytes a copy that waited replaced (an id whose last row is a taken copy's)
  and for an id whose waiting copy has left new/ and whose path holds that copy's bytes (hashed: a promote stopped
  after its rename; the waiting pass settles it; anything else at the path is judged as usual). A kept row's bytes
  found damaged go to old/ under their own version (`kept_version`). A move that fails (a file held open) is that
  file's error: no row, the check goes on, exit 1. Then the copies waiting in new/ (check first, above), in the order
  they were fetched; the inventory must cover new/ (names `new/<collection>/<folder>/<id>.<version tag>.tif`) and,
  for a keep, the held copy too: its line of a copy is found by that name: decode "ok" or "sparse" with the row's
  sha256, and the copy's bytes hashed again still that sha256, puts the copy in place; a verdict of damage (as above,
  for bytes as CNIG served them) keeps the held copy when a line of the held copy's bytes (by sha256, in the same
  inventory) decodes: a kept row whose check compares the copy's header with that line's ("older heights" as
  spain-restore says). Without such a line, or with the held file not settled by this check (held open), the copy
  still waits; a held copy whose line says damaged has been moved aside by the held pass, so the copy is "damaged as
  served". A copy without a line, with a decode not done, with a line of other bytes from before the file changed,
  or whose bytes changed since the scan still waits (counted, named); a line of other bytes with the file unchanged
  since the scan: "unrecorded". Without manifest.jsonl a copy waits (no version to judge it by). After a kill: an id
  whose last row is the copy's gets only its state; a copy no longer in new/ is looked for at the id's path (hashed;
  its row from a decoding line of its bytes, by sha256), then in old/ as `.damaged` (hashed; its kept or damaged
  row), as `.stale` (its sha256) or `.unrecorded` (its line's other bytes) (only its state, with that old path), else
  it is "missing". The files in new/ without an incoming row (a kill between their rename and their row) are
  counted, never taken.
- `spain-restore --inventory FILE [--inventory FILE ...] [--apply] [--json FILE]` (the user's decision of
  2026-12-08, once after the round whose fetch moved held copies aside for versions CNIG served damaged): a held
  copy back at its path as a kept row. An id with a copy waiting in new/ (any version) is left to spain-check
  (reported apart). A candidate is a manifest id not held in its version whose last row is
  "damaged as served" for that version (a "damaged:" row, adopted bytes or bytes decoded before, is not shown to be
  what CNIG served: never a candidate), or whole under an older version with nothing at its path and its newest
  failed.jsonl line a zero start, exactly "not the expected file (it starts b'\\x00\\x00\\x00\\x00')" (the tool as of
  2026-12) or "not the expected file (its first 8 bytes are zero)" (`ZeroStart`), dated after that row's `fetched`
  and after manifest.jsonl was last written (a refusal from before the newest plan may be of another version). A
  page, an empty body, any other start, a kill, an outage, a slow file or an older line leaves the same state:
  reported, never kept, as CNIG may serve it whole. Its held copy: the newest whole row (the last included) whose
  sha256 is no later row's was_sha256 (the damaged fetched copy's own row never counts), its bytes in old/ where
  `_aside` filed them under that row's own version (`<id>.<version tag>.tif`, then `.2`, `.3`; hashed again; a kept
  row's `kept_version`, the running tool's rows' version; for a kept row also its listed version, where a tool that
  knows no kept rows files them), and an
  inventory line of those bytes (by sha256; the inventories are read each alone, never merged by name) decoding "ok"
  or "sparse", none "failed" or zeros. Per id: the copy hashed; a line appended to restore.jsonl (the restore
  journal: {id, from (the old/ path), to (the id's path), sha256, version (the manifest's), time}); the copy renamed
  to the id's path (`_move`: guarded, never over a file); then the kept row appended (`_record_kept`): {id,
  collection, path, sha256, size, version (the manifest's), kept_version (the copy's own: a kept row passes its
  kept_version on), served_sha256 (the damaged
  served copy's, or null), etag and last_modified null, fetched (when kept), check, adopted as the copy's row had
  it}. Its check compares the two copies' inventory headers (by sha256; the served copy's by the damaged row's
  was_sha256): "kept: older heights; the served copy is damaged (<why>)" when they differ in width, height, dtype or
  nodata, or in res or origin by more than 1 mm (never the CRS code: CNIG's re-encoding changes it alone), "kept:
  the served copy is damaged (<why>)" when they agree, "kept: the served copy failed (<why>); headers not compared"
  without the served copy's header (a zero start keeps no bytes). A file at an id's path is taken only for an id
  whose newest journal line has no kept row after it (its sha256 and version) and only when its sha256 is the
  line's (a run killed between the rename and the row: the row is written; a copy still in old/ is moved again);
  any other is never overwritten and is reported. A torn last line of done.jsonl or restore.jsonl is closed before
  the first append. A kept row is held: spain-fetch and --retry-served do not ask it, spain-diff and status count it
  as kept, mirror_tiles reads it as the listed version's input; a later version in a list is fetched as for any held
  file. The report: the restored per check text (the "older heights" ids named), every zero-start candidate by id
  with its failed line, those at their path already, the served copies without an inventory line or header, every
  id not restored with why (by id), apart the damaged-as-served ids never held under another version (nothing to
  put back; 20 named), and journal lines of a restore that stopped before its row whose id is no longer a candidate;
  --json FILE holds every list. Without --apply only the report (no lock, nothing written in the area); a second run
  does nothing; nothing copied or deleted.
- tools/mirror_tiles.py `Fetched("spain", collection=...)` reads the area: the manifest's rows of a collection, a file
  an input when its done row's version is the manifest's and the file is there with its size.

Secrets never appear in any output: the username, the password, cookies and download addresses (their tokens and
queries) are masked in every printed or written text (`Scrub`); the item id names a file in the log. Spain's download
id is masked the same way the moment it is read; it is never printed, logged or written (no file's name, row or log
line holds it), nor is a JNLP's path (a JNLP is named by its number on the command line).

Exit codes: 0 done or stopped by a signal; 1 an error (a filesystem without locks too); 2 credentials missing,
refused or the sign-in leading elsewhere; 3 three sign-ins without a file, or too many in an hour; 4 five failed
files in a row, or an outage longer than --outage-hours; 5 the disk is full (under --min-free-gb); 6 another fetch
holds the folder.

On a home server, the script in its own folder with an env file `cdd.env` beside it (two lines,
`CDD_USER=...` and `CDD_PASSWORD=...`, readable by its owner only; a password with `$`, `#` or quotes may be read
differently by docker's env-file and compose's env_file: check that first when the sign-in is refused):

    docker run -d --name cdd-fetch --stop-timeout 150 --env-file /path/to/folder/cdd.env \\
        -v /path/to/folder:/work -w /work python:3.12-slim python cdd_fetch.py fetch

    services:                      # compose.yaml in the same folder
      cdd-fetch:
        image: python:3.12-slim
        working_dir: /work
        volumes: ["./:/work"]
        env_file: [cdd.env]
        command: python cdd_fetch.py fetch
        restart: "no"
        stop_grace_period: 150s
        # user: "<uid>:<gid>"        # the folder's owner, if the files should not belong to root

The restart policy must stay "no": a restart after exit 2 or 3 would send the credentials again and again (the
account could be locked); after any exit read fetch.log and start it again by hand. The stop timeout of 150 s
covers a read that stalls (up to 120 s) before the stop is seen. `plan` runs once before (`docker run --rm -v
...:/work -w /work python:3.12-slim python cdd_fetch.py plan`), `status` any time; `fetch-list wallonia` is the
same service with that command.
"""

import argparse
import datetime
import email.utils
import errno
import hashlib
import html
import http.client
import http.cookiejar
import itertools
import json
import os
import re
import shutil
import signal
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree
from collections import deque

SITE = "https://cdd.dgterritorio.gov.pt"
SEARCH = "/dgt-be/v1/search"
# The realm's own address of the login, asked when the site's /auth/login does not lead to the form
AUTH_URL = ("https://auth.cdd.dgterritorio.gov.pt/realms/dgterritorio/protocol/openid-connect/auth?"
            + urllib.parse.urlencode({"client_id": "aai-oidc-dgt", "response_type": "code",
                                      "redirect_uri": SITE + "/auth/callback", "scope": "openid profile email"}))
AGENT = "Find-a-Line/0.1 (highline finder; mirror fetch)"
COLLECTIONS = ("MDT-50cm", "MDS-50cm", "ACORES-MDE-1", "ACORES-MDS-1")
FIELDS = {"include": ["id", "collection", "properties.version", "properties.file:size", "properties.datetime",
                      "assets"],
          "exclude": ["properties.proj:wkt2", "properties.eo:bands", "geometry", "links"]}
PAGE = 1000            # items per search page while planning
MAX_PAGES = 10_000     # pages of one collection at most (92 on 2026-11-15)
RESOLVE_BATCH = 20     # ids per search resolving download addresses
ADDRESS_SECONDS = 900  # a resolved address is used within this time, else resolved again
REQUEST_PAUSE = 1.5    # seconds between two requests to one host (redirects and sign-in steps included)
SCHEMES = {"https"}    # the only scheme asked (the tests' fake server adds http)
BODY_TRIES = 3         # body failures of one file in one run before it counts as failed (30 s, 60 s between)
TIMEOUT = 120          # seconds a socket may wait
CHUNK = 1 << 20
STATUS_EVERY = 5       # files between rewrites of status.json
DISK_EVERY = 1 << 30   # bytes between free-space checks within one file
MAX_SIGNINS = 3        # sign-ins in a row without a fetched file
SIGNIN_GAP = 60.0      # seconds at least between two sendings of the credentials
MAX_FAILED_IN_ROW = 5
THROTTLE_TRIES = 6     # 429/503 answers to one file before it counts as failed
WAIT_BASE = 60.0       # the first wait after a 429/503 (doubled each time)
WAIT_MAX = 1800.0
NET_WAIT_BASE = 30.0   # the first wait after a network error (doubled each time) ...
NET_WAIT_MAX = 900.0   # ... up to 15 min, until the outage lasts --outage-hours
RATE_WINDOW = 300.0    # seconds over which --min-rate-kb is measured
RATE = 16e6 / 2.1      # bytes per second of one CDD download, measured by the coordinator on 2026-11-15
TIFF_MAGIC = (b"II*\x00", b"MM\x00*", b"II+\x00", b"MM\x00+")
ZIP_MAGIC = (b"PK\x03\x04",)

# Spain (CNIG's Centro de Descargas): the list's address is this constant, never one read from a JNLP file; the files
# come from one server, over http or https (the list names http); every request says what CNIG's own Java client says
SPAIN_CODEBASE = "https://centrodedescargas.cnig.es/CentroDescargas"  # a JNLP's codebase must be exactly this
SPAIN_LIST_URL = SPAIN_CODEBASE + "/generarFichero.do"
SPAIN_FILE_HOSTS = {("http", "ftpcdd.cnig.es:80"), ("https", "ftpcdd.cnig.es:443")}
SPAIN_HEADERS = {"User-Agent": "Java/21.0.11", "Accept": "*/*"}
SPAIN_LIST_CAP = 64 << 20  # bytes of a list answer at most (a list of 37 271 lines had 4.3 MB, 2026-11)

EXIT_OK, EXIT_ERROR, EXIT_CREDENTIALS, EXIT_SIGNINS, EXIT_FAILURES, EXIT_DISK, EXIT_LOCKED = 0, 1, 2, 3, 4, 5, 6

_WALLONIA = "https://geoservices.wallonie.be/geotraitement/spwdatadownload/results/"
_MNT = _WALLONIA + "a004e570-99d6-4fe5-b83d-49b774409278/RELIEF_WALLONIE_MNT_50CM_2021_2022_GEOTIFF_3812_PROV_"
_MNS = _WALLONIA + "5a4c28fe-d30c-493e-861e-a80ebc703b64/RELIEF_WALLONIE_MNS_50CM_2021_2022_GEOTIFF_3812_PROV_"
# Plain file lists: name -> the folder below --out, the files' magic, (group, address, bytes) in the order fetched.
# Wallonia: SPW's MNT and MNS 2021-2022 at 0.5 m in EPSG:3812, per province (catalogue pages a004e570... and
# 5a4c28fe..., tab "Téléchargement"; addresses and sizes read 2026-11-15); Namur first (the coordinator's
# suggested order)
LISTS = {
    "wallonia": {"folder": "wallonia", "read": "2026-11-15", "magic": ZIP_MAGIC, "files": [
        ("MNT", _MNT + "NAMUR.zip", 46_315_489_746),
        ("MNS", _MNS + "NAMUR.zip", 55_838_449_055),
        ("MNT", _MNT + "LIEGE.zip", 48_579_593_210),
        ("MNS", _MNS + "LIEGE.zip", 58_215_171_576),
        ("MNT", _MNT + "LUXEMBOURG.zip", 55_936_435_422),
        ("MNS", _MNS + "LUXEMBOURG.zip", 67_265_946_378),
        ("MNT", _MNT + "HAINAUT.zip", 47_398_087_781),
        ("MNS", _MNS + "HAINAUT.zip", 59_195_352_259),
        ("MNT", _MNT + "BRABANT_WALLON.zip", 13_919_501_421),
        ("MNS", _MNS + "BRABANT_WALLON.zip", 16_928_007_009),
    ]},
}

STOP = threading.Event()  # set by SIGTERM / SIGINT: the current file is dropped, the state saved
HTTPException = http.client.HTTPException


def _wait(seconds):
    """A pause that a stop ends early (tests replace it)."""
    STOP.wait(max(seconds, 0))


_clock = time.monotonic  # the pacing's clock (tests give it a fake one with _wait)


def default_out():
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), "downloads")


def now():
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# Secrets and output

class Scrub:
    """Masks what must never be printed or written: the credentials, cookie values, tokens of 64 hex digits and
    every address's path and query (an address is cut to its host)."""

    URL = re.compile(r"[A-Za-z][A-Za-z0-9+.-]*://[^\s'\"<>]+")
    TOKEN = re.compile(r"[0-9A-Fa-f]{32,}")

    def __init__(self):
        self.secrets = set()

    def add(self, value):
        if value and len(value) >= 3:
            self.secrets.add(value)
            quoted = urllib.parse.quote(value, safe="")
            if quoted != value:
                self.secrets.add(quoted)
            plus = urllib.parse.quote_plus(value)
            if plus != value:
                self.secrets.add(plus)

    def text(self, text):
        text = str(text)
        for secret in sorted(self.secrets, key=len, reverse=True):
            text = text.replace(secret, "***")
        text = self.URL.sub(lambda m: "%s://%s/..." % (urllib.parse.urlsplit(m.group(0)).scheme,
                                                       urllib.parse.urlsplit(m.group(0)).hostname or "?"), text)
        return self.TOKEN.sub("<token>", text)


class Log:
    """Lines to stdout and to <area>/<name>.log, each scrubbed and dated."""

    def __init__(self, scrub, path=None):
        self.scrub, self.path = scrub, path

    def __call__(self, *parts, error=False):
        line = "%s %s" % (now(), self.scrub.text(" ".join(str(p) for p in parts)))
        print(line, file=sys.stderr if error else sys.stdout, flush=True)
        if self.path:
            try:
                with open(self.path, "a", encoding="utf-8") as f:
                    f.write(line + "\n")
            except OSError:
                pass


def _write_json(path, data):
    with open(path + ".part", "w", encoding="utf-8") as f:
        json.dump(data, f, indent=1, ensure_ascii=False)
    os.replace(path + ".part", path)


def _read_jsonl(path, log=None):
    """The JSON rows of a file (none if it is missing); a line that is not UTF-8 or not JSON (one cut by a kill)
    is skipped, each with a log line naming the file and the line. A file that cannot be opened raises."""
    rows = []
    if os.path.exists(path):
        with open(path, "rb") as f:
            for number, raw in enumerate(f, 1):
                try:
                    line = raw.decode("utf-8").strip()
                    if line:
                        rows.append(json.loads(line))
                except ValueError:  # UnicodeDecodeError too
                    if log is not None:
                        log("%s, line %d: not UTF-8 or not JSON, skipped" % (os.path.basename(path), number),
                            error=True)
    return rows


def _append_jsonl(path, row):
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")
        f.flush()
        os.fsync(f.fileno())


# HTTP

class SessionLost(Exception):
    """The download was answered by the login (a redirect to it, 401/403, an HTML page)."""


class Throttled(Exception):
    def __init__(self, status, retry_after):
        super().__init__("HTTP %d" % status)
        self.retry_after = retry_after


class Stale(Exception):
    """404/410 of a download address: resolved again once."""


class BadFile(Exception):
    """The file failed (an HTTP error, a wrong magic or size, a broken connection): tried again later."""


class NetworkDown(BadFile):
    """No answer from `host`: no route, a name not resolved, a reset, a TLS failure or a timeout before an answer's
    headers came."""

    def __init__(self, message, host=None):
        super().__init__(message)
        self.host = host


class BodyFailed(BadFile):
    """The answer's headers came, then its body stalled, was reset or cut short: that file's failed attempt."""


class ZeroStart(BadFile):
    """The answer's first 8 bytes are all zero: nothing written, the body not read on. A failed file like any other,
    unless the job records it (Spain: a damage already known of the id, SpainJob.served_zeros). `length`: the
    answer's Content-Length, or None."""

    def __init__(self, length):
        super().__init__("not the expected file (its first 8 bytes are zero)")
        self.length = length


class UnsafeLogin(Exception):
    """The sign-in would go outside the site and its realm, or off the site's scheme (https): refused."""


class SigninCeiling(Exception):
    """More sign-ins in the last hour than allowed."""


class DiskLow(Exception):
    pass


class Stopped(Exception):
    pass


class CredentialsRefused(Exception):
    pass


def _retry_after(headers):
    value = (headers or {}).get("Retry-After")
    if not value:
        return None
    try:
        return max(float(value), 0.0)
    except ValueError:
        try:
            when = email.utils.parsedate_to_datetime(value)
            return max((when - datetime.datetime.now(datetime.timezone.utc)).total_seconds(), 0.0)
        except (TypeError, ValueError):
            return None


DEFAULT_PORTS = {"https": 443, "http": 80}


def _host(url):
    """(scheme, "host:port") with the scheme's default port filled in: https://a and https://a:443 are one host."""
    parts = urllib.parse.urlsplit(url)
    scheme = parts.scheme.lower()
    return scheme, "%s:%s" % ((parts.hostname or "").lower(), parts.port or DEFAULT_PORTS.get(scheme, ""))


def _where(url):
    """scheme://host, with the port when it is not the scheme's default: for messages (never a path or query)."""
    parts = urllib.parse.urlsplit(url)
    scheme = parts.scheme.lower()
    port = parts.port if parts.port and parts.port != DEFAULT_PORTS.get(scheme) else None
    return "%s://%s%s" % (scheme, parts.hostname or "", ":%d" % port if port else "")


def signin_hosts():
    """Where a sign-in may go: the site's and the realm's hosts, on the site's scheme (https) only."""
    scheme = _host(SITE)[0]
    return {(scheme, _host(SITE)[1]), (scheme, _host(AUTH_URL)[1])}


class _Gate(urllib.request.BaseHandler):
    """Every request passes here, each redirect too: Http.before (the stop, the scheme, the pause, the sign-in's
    hosts)."""

    def __init__(self, owner):
        self.owner = owner

    def http_request(self, request):
        self.owner.before(request.full_url)
        return request

    https_request = http_request


class _Redirects(urllib.request.HTTPRedirectHandler):
    """urllib's redirects, the target checked first (Http.check): a scheme other than SCHEMES (ftp:, file:) or a
    malformed Location is refused before any connection to it."""

    def __init__(self, owner):
        self.owner = owner

    def http_error_302(self, req, fp, code, msg, headers):
        if not self.owner.redirects:
            fp.close()
            raise BadFile("a redirect (HTTP %d), not followed" % code)
        location = headers.get("location") or headers.get("uri")
        if location:
            try:
                target = urllib.parse.urljoin(req.full_url, location)
                urllib.parse.urlsplit(target).port  # a malformed address raises here, not in urllib
            except ValueError:
                fp.close()
                raise BadFile("a malformed redirect") from None
            try:
                self.owner.check(target)
            except BaseException:
                fp.close()
                raise
        return super().http_error_302(req, fp, code, msg, headers)

    http_error_301 = http_error_303 = http_error_307 = http_error_308 = http_error_302


class _CookiesNotSent(urllib.request.HTTPCookieProcessor):
    """The jar learns the cookies an answer sets (Http masks their values); a request carries none of them."""

    def http_request(self, request):
        return request

    https_request = http_request


class Http:
    """One opener with a cookie jar kept in memory only and only the handlers it needs (http, https, cookies,
    redirects, errors: no ftp, file or data); one request at a time, at least REQUEST_PAUSE after the previous one
    to the same host, none after a stop; only SCHEMES; while `guard` is set (a sign-in) a request elsewhere raises
    UnsafeLogin before it is sent; every cookie value is masked. `asking`: the host of the request under way (a
    NetworkDown names it). No proxy: the tool connects directly. `headers`: those every request carries (by default
    the User-Agent AGENT); `hosts`: when given, the only (scheme, host) pairs asked, redirects included, whatever
    SCHEMES says (Spain: CNIG's two hosts); `redirects`: False refuses every redirect (BadFile); `cookies`: False
    sends no cookie back (Spain: the contract's two headers only), while the jar still learns what an answer sets,
    so its values stay masked."""

    def __init__(self, scrub, headers=None, hosts=None, redirects=True, cookies=True):
        self.scrub = scrub
        self.jar = http.cookiejar.CookieJar()
        self.opener = urllib.request.OpenerDirector()
        for handler in (urllib.request.HTTPHandler(), urllib.request.HTTPSHandler(),
                        urllib.request.HTTPDefaultErrorHandler(), _Redirects(self),
                        urllib.request.HTTPErrorProcessor(),
                        (urllib.request.HTTPCookieProcessor if cookies else _CookiesNotSent)(self.jar), _Gate(self)):
            self.opener.add_handler(handler)
        self.opener.addheaders = list((headers or {"User-Agent": AGENT}).items())
        self.hosts = set(hosts) if hosts is not None else None
        self.redirects = redirects
        self.last = {}     # host -> when it was last asked
        self.guard = None  # the (scheme, host) pairs a sign-in may reach
        self.asking = None

    def check(self, url):
        """UnsafeLogin (during a sign-in) or BadFile for an address the tool must not ask."""
        scheme, host = _host(url)
        if self.hosts is not None:
            if (scheme, host) not in self.hosts:
                raise BadFile("an address on %s refused (only %s)" % (
                    _where(url), ", ".join(sorted("%s://%s" % pair for pair in self.hosts))))
            return
        if scheme not in SCHEMES or (self.guard is not None and (scheme, host) not in self.guard):
            where = _where(url)
            if self.guard is not None:
                raise UnsafeLogin(where)
            raise BadFile("an address on %s refused (only %s)" % (where, ", ".join(sorted(SCHEMES))))

    def before(self, url):
        if STOP.is_set():
            raise Stopped()
        self.check(url)
        host = self.asking = _host(url)[1]
        pause = REQUEST_PAUSE - (_clock() - self.last.get(host, -1e9))
        if pause > 0:
            _wait(pause)
            if STOP.is_set():
                raise Stopped()
        self.last[host] = _clock()

    def open(self, url, data=None, headers=None):
        """The answer (an HTTPError is an answer too); no answer (a connection, DNS, a reset or a timeout before
        the headers) raises NetworkDown, a malformed one BadFile; the caller closes it."""
        try:
            self.check(url)
            request = urllib.request.Request(url, data=data, headers=headers or {})
            self.asking = _host(url)[1]
            answer = self.opener.open(request, timeout=TIMEOUT)
        except urllib.error.HTTPError as error:
            answer = error
        except urllib.error.URLError as error:
            if isinstance(error.reason, OSError):
                raise NetworkDown("network: %s" % type(error.reason).__name__, self.asking) from None
            raise BadFile("refused: %s" % error.reason) from None
        except OSError as error:  # a reset or a timeout waiting for the status line
            raise NetworkDown("network: %s" % type(error).__name__, self.asking) from None
        except (HTTPException, ValueError) as error:  # a malformed answer: this file's failure
            raise BadFile("a malformed answer: %s" % type(error).__name__) from None
        finally:
            for cookie in self.jar:
                self.scrub.add(cookie.value)
        return answer

    def page(self, url, data=None, headers=None, cap=2_000_000):
        """(status, final address, body) of a small answer, read whole; a broken body raises BodyFailed."""
        with self.open(url, data, headers) as answer:
            try:
                return answer.getcode(), answer.geturl(), answer.read(cap)
            except (OSError, HTTPException, ValueError) as error:
                raise BodyFailed("the answer broke off: %s" % type(error).__name__) from None

    def json(self, url, body):
        """A search's answer, a JSON object."""
        answer = self.open(url, json.dumps(body).encode(), {"Content-Type": "application/json",
                                                            "Accept": "application/json"})
        with answer:
            status = answer.getcode()
            if status in (429, 503):
                raise Throttled(status, _retry_after(answer.headers))
            try:
                raw = answer.read(100_000_000)
            except (OSError, HTTPException, ValueError) as error:
                raise BodyFailed("the search's answer broke off: %s" % type(error).__name__) from None
        if status != 200:
            raise BadFile("the search answered HTTP %d" % status)
        try:
            found = json.loads(raw)
        except ValueError:
            raise BadFile("the search answered something not JSON") from None
        if not isinstance(found, dict):
            raise BadFile("the search answered JSON that is not an object")
        return found


# Planning

MAINLAND = re.compile(r"(?P<product>MD[TS])-50cm-(?P<sheet>\d{6})-(?P<block>\d{2})-(?P<year>\d{4})")
AZORES = re.compile(r"(?P<year>\d{4})_(?P<island>[A-Z]{3})_(?P<places>(?:[A-Z]{3}_){1,6})"
                    r"(?P<sheet>[0-9A-Z][0-9A-Z_-]*?)_(?P<version>\d{2})_(?P<product>MDE|MDS)")
SAFE_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,200}")


def sheet_of(collection, item_id, version):
    """(sheet key, folder, version as a number, year) of an item; of the items of one key only the newest (year,
    then version) is fetched. Mainland ids are MD?-50cm-<sheet>-<block>-<year> with the version in the item's
    properties ("01".."03"); the key holds the block: on 2026-11-15 nine sheets had two items, of two blocks and
    years (213437-213442: block 07 of 2025 and block 09 of 2024, of different sizes), both kept (the older may
    cover what the newer lacks). Azores ids are <year>_<island>_<places>_<sheet>_<version>_<product>, with one to
    four municipalities (a sheet over a border names each) and sheets like 31-2-3-4, 22A-4-5-3 or 21A-4_1-4; the key
    is the island and the sheet (all 2024, version 01 on 2026-11-15)."""
    match = MAINLAND.fullmatch(item_id)
    if match:
        return ((collection, match["sheet"], match["block"]), match["sheet"][:3],
                int(version) if (version or "").isdigit() else 0, int(match["year"]))
    match = AZORES.fullmatch(item_id)
    if match:
        return ((collection, match["island"], match["sheet"]), match["island"],
                int(match["version"]), int(match["year"]))
    return (collection, item_id), "other", int(version) if (version or "").isdigit() else 0, 0


# Spain: the name rule and the list

SPAIN_PRODUCTS = {"MDT50CM": "mdt50", "MDS50CM": "mds50", "MDT02": "mdt02", "MDS02": "mds02"}
# REGCAN: the Canaries' 0.5 m V2 files (MDT50CM-REGCAN-H27/H28-..., list of 2026-12-04); zone 27 is theirs too
SPAIN_DATUMS = ("ETRS89", "REGCAN95", "REGCAN", "WGS84")
SPAIN_ZONES = (27, 28, 29, 30, 31)
_SPAIN_FILE = re.compile(r"(?P<stem>.+)\.(?:tiff?)", re.I)
_SPAIN_ZONE = re.compile(r"HU?(?P<zone>\d{2})")
_SPAIN_SHEET = re.compile(r"\d{4}[A-Z]?")
_SPAIN_TAIL = re.compile(r"(?P<cob>COB\d+)|V(?P<release>\d+)")


def spain_name(name):
    """What a CNIG file name says, or None when the rule cannot read it: {"product", "zone", "sheet", "release",
    "collection", "folder"}. The name is split at every run of `-` and `_` and read in capitals, so the sheet key
    never depends on the separators or the case: <product> <datum> [<zone>] [PM 2] <sheet ...> [COB<n>] [V<n>],
    the product one of SPAIN_PRODUCTS, the datum ETRS89, REGCAN95, REGCAN or WGS84, the zone H<nn> or HU<nn> (27 to 31; none
    for WGS84: such a file has no collection), the sheet the four-digit number (a letter may follow it) and every
    part after it up to the coverage (`extendida`, `Bis`, `C` included), its parts joined by `-`; the release is the
    number of a closing V<n> (null without one). The folder is the sheet number's first three digits."""
    found = _SPAIN_FILE.fullmatch(str(name).rsplit("/", 1)[-1])
    if found is None or not SAFE_ID.fullmatch(found["stem"]):
        return None
    tokens = re.split(r"[-_]+", found["stem"].upper())
    if len(tokens) < 3 or not all(tokens) or tokens[0] not in SPAIN_PRODUCTS or tokens[1] not in SPAIN_DATUMS:
        return None
    product, rest, zone = SPAIN_PRODUCTS[tokens[0]], tokens[2:], None
    if tokens[1] != "WGS84":
        zoned = _SPAIN_ZONE.fullmatch(rest[0])
        if zoned is None or int(zoned["zone"]) not in SPAIN_ZONES:
            return None
        zone, rest = int(zoned["zone"]), rest[1:]
    if len(rest) >= 2 and rest[0] == "PM" and rest[1].isdigit():  # MDS02's grid step, "PM-2"
        rest = rest[2:]
    release, cover = None, None
    while rest:
        tail = _SPAIN_TAIL.fullmatch(rest[-1])
        if tail is None:
            break
        if tail["cob"]:
            if cover is not None:
                return None
            cover = tail["cob"]
        else:
            if release is not None:
                return None
            release = int(tail["release"])
        rest = rest[:-1]
    if not rest or not _SPAIN_SHEET.fullmatch(rest[0]):
        return None
    return {"product": product, "zone": zone, "sheet": "-".join(rest), "release": release,
            "collection": "%s-h%d" % (product, zone) if zone is not None else None, "folder": rest[0][:3]}


def spain_version(entry):
    """The version of a listed file, compared with the ledger's: CNIG's own id and the size text as listed (a decimal
    comma read as a point, so that a change of the server's locale alone changes no version). The one place that
    decides it (whether CNIG's ids stay between lists is not known yet)."""
    return "%s:%s" % (entry["cnig_id"], entry["size_text"].replace(",", "."))


class BadList(Exception):
    """A list answer refused whole (one sentence why)."""


_SPAIN_SIZE = re.compile(r"[0-9]+(?:[.,][0-9]+)?")


def spain_parse_list(data):
    """The entries of a list answer (bytes), in its order: {"url", "name", "id", "size_text", "mib", "cnig_id",
    "line"}; `id` is the name without its extension (None when the name is no .tif). BadList when the answer must be
    refused whole: empty, not UTF-8, an HTML or XML page, a line that is not <URL>|<size>|<number>, or an address
    that is not on CNIG's file server (SPAIN_FILE_HOSTS, http or https)."""
    if not data or not data.strip():
        raise BadList("the answer is empty")
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise BadList("the answer is not UTF-8 text") from None
    if text.lstrip()[:1] == "<":
        raise BadList("the answer is an HTML or XML page, not a list")
    entries = []
    for number, line in enumerate(text.splitlines(), 1):
        line = line.strip()
        if not line:
            continue
        parts = [part.strip() for part in line.split("|")]
        if len(parts) != 3 or not _SPAIN_SIZE.fullmatch(parts[1]) or not re.fullmatch(r"[0-9]+", parts[2]):
            raise BadList("line %d is not <URL>|<size>|<number>" % number)
        url = parts[0]
        try:
            split = urllib.parse.urlsplit(url)
            split.port  # a malformed address raises here
        except ValueError:
            raise BadList("line %d: a malformed address" % number) from None
        if _host(url) not in SPAIN_FILE_HOSTS or split.username or split.password or not split.path:
            raise BadList("line %d: an address on %s, not CNIG's file server" % (number, _where(url)))
        name = urllib.parse.unquote(split.path.rsplit("/", 1)[-1])
        stem = _SPAIN_FILE.fullmatch(name)
        entries.append({"url": url, "name": name, "id": stem["stem"] if stem else None, "size_text": parts[1],
                        "mib": float(parts[1].replace(",", ".")), "cnig_id": parts[2], "line": number})
    if not entries:
        raise BadList("the answer holds no line")
    return entries


def _bbox_filter(bbox):
    south, north, west, east = bbox
    ring = [[west, south], [east, south], [east, north], [west, north], [west, south]]
    return {"filter-lang": "cql2-json",
            "filter": {"op": "s_intersects", "args": [{"property": "geometry"},
                                                      {"type": "Polygon", "coordinates": [ring]}]}}


def walk(http, collection, bbox, log):
    """Every item of a collection (over bbox), as (items by id, the search's own count)."""
    body = {"collections": [collection], "limit": PAGE, "fields": FIELDS}
    if bbox:
        body.update(_bbox_filter(bbox))
    items, matched, pages, asked = {}, None, 0, set()
    while body is not None:
        if STOP.is_set():
            raise Stopped()
        key = json.dumps(body, sort_keys=True)
        if key in asked or pages >= MAX_PAGES:
            raise BadFile("%s: the search's paging repeats a page or never ends (page %d)" % (collection, pages))
        asked.add(key)
        answer = http.json(SITE + SEARCH, body)
        pages += 1
        matched = (answer.get("context") or {}).get("matched", matched)
        features = answer.get("features") or []
        for feature in features:
            items[feature.get("id")] = feature
        following = [link for link in answer.get("links") or [] if link.get("rel") == "next"]
        # the link's href is ".../search?undefined": its body (with the paging token) goes to the search itself
        body = following[0].get("body") if following and features and isinstance(following[0].get("body"), dict) \
            else None
        if pages % 20 == 0:
            log(collection, ": page", pages, ",", len(items), "items of", matched)
    return items, matched


def plan(args, scrub, log):
    area = os.path.join(args.out, "portugal")
    os.makedirs(area, exist_ok=True)
    log.path = os.path.join(area, "plan.log")
    http = Http(scrub)
    rows, summary = [], {"made": now(), "bbox": args.bbox, "collections": {}}
    for collection in dict.fromkeys(args.collections):  # each once, in the order given
        items, matched = walk(http, collection, args.bbox, log)
        newest, skipped = {}, 0
        for item_id, feature in items.items():
            if not isinstance(item_id, str) or not SAFE_ID.fullmatch(item_id):
                skipped += 1
                log("an item id that cannot name a file, left out:", repr(item_id)[:80])
                continue
            props = feature.get("properties") or {}
            key, folder, version, year = sheet_of(collection, item_id, props.get("version"))
            asset = next((name for name, a in (feature.get("assets") or {}).items()
                          if isinstance(a, dict) and "/download/" in str(a.get("href", ""))), None)
            if asset is None:
                skipped += 1
                log(item_id, ": no download asset, left out")
                continue
            size = props.get("file:size")
            row = {"collection": collection, "id": item_id, "sheet": "_".join(key[1:]), "folder": folder,
                   "version": version, "year": year, "datetime": props.get("datetime"),
                   "size": size if isinstance(size, int) and size > 0 else None, "asset": asset}
            order = (year, version, row["datetime"] or "", item_id)
            if key not in newest or order > newest[key][0]:
                newest[key] = (order, row)
        kept = sorted((row for _, row in newest.values()), key=lambda r: (r["folder"], r["id"]))
        listed = {r["id"] for r in rows}
        kept = [r for r in kept if r["id"] not in listed]  # one row per item
        rows += kept
        size = sum(r["size"] or 0 for r in kept)
        summary["collections"][collection] = {
            "matched": matched, "found": len(items), "files": len(kept), "older_versions": len(items) - len(kept) -
            skipped, "left_out": skipped, "bytes": size, "without_size": sum(1 for r in kept if r["size"] is None)}
        log("%s: %d items (the search counts %s), %d files after keeping the newest version of each sheet, "
            "%.1f GB" % (collection, len(items), matched, len(kept), size / 1e9))
        if matched is not None and matched != len(items):
            log("WARNING: %s: the walk found %d items, the search counts %s: run plan again" % (
                collection, len(items), matched), error=True)
    files = len(rows)
    total = sum(r["size"] or 0 for r in rows)
    seconds = total / RATE + files * args.pause
    summary.update(files=files, bytes=total, pause=args.pause, rate=RATE,
                   days_at_measured_rate=round(seconds / 86400, 1))
    path = os.path.join(area, "manifest.jsonl")
    with open(path + ".part", "w", encoding="utf-8") as f:
        for row in rows:
            f.write(json.dumps(row) + "\n")
    os.replace(path + ".part", path)
    _write_json(os.path.join(area, "plan.json"), summary)
    log("manifest: %d files, %.2f TB; about %.1f days at %.1f MB/s with a pause of %g s" % (
        files, total / 1e12, seconds / 86400, RATE / 1e6, args.pause))
    return EXIT_OK


# Fetching

def _is_login(url, body_start, headers):
    path = urllib.parse.urlsplit(url or "").path
    kind = (headers.get("Content-Type") or "").lower() if headers else ""
    return ("/realms/" in path or "openid-connect" in path or path.startswith("/auth/login")
            or "text/html" in kind or body_start.lstrip()[:1] == b"<")


class Job:
    """What a fetch run needs of its source: items (id, path, size, group), how an item's address is found, how to
    sign in, which run state it keeps and how it queues. The base is a plain list. `need_length`: a download without a
    Content-Length fails; `meta`: a dict download() fills with each answer's ETag and Last-Modified (None: not
    asked)."""

    signin_needed = False
    need_length = False
    meta = None

    def __init__(self, area, items, magic):
        self.area, self.items, self.magic = area, items, magic

    def new_run(self, log):
        return Run(self, log)

    def queue(self, run, args, log):
        return _queue(self, run, args, log)

    def signin(self, http, log):
        pass

    def address(self, http, item, pending):
        return item["url"]

    def into(self, item, path):
        """Where download() writes the item's file (its `.part`), asked after address(): here its path."""
        return path

    def forget(self, item):
        pass

    def place(self, run, item, path, size, sha):
        """A fetched file (path + ".part", checked) put at its path and recorded."""
        os.replace(path + ".part", path)
        run.record_done(item, size, sha)

    def served_zeros(self, run, item, error):
        """Whether the job records a file served with its first 8 bytes zero (a ZeroStart), which then is neither
        done nor failed; here never: a failed file."""
        return False


class SigninsUnreadable(Exception):
    pass


def read_signins(path):
    """The times in signins.json (none if it is missing); SigninsUnreadable when it is not a list of numbers: the
    ceiling and the gap must never forget (fail closed)."""
    try:
        with open(path, encoding="utf-8") as f:
            times = json.load(f)
    except FileNotFoundError:
        return []
    except (OSError, ValueError) as error:
        raise SigninsUnreadable(type(error).__name__) from None
    if not isinstance(times, list) or not all(isinstance(t, (int, float)) and not isinstance(t, bool)
                                              for t in times):
        raise SigninsUnreadable("not a list of numbers")
    return [float(t) for t in times]


class CddJob(Job):
    signin_needed = True

    def __init__(self, area, items, user, password, per_hour=6):
        super().__init__(area, items, TIFF_MAGIC)
        self.user, self.password = user, password
        self.addresses = {}  # id -> (address, when resolved): in memory only
        self.per_hour = per_hour
        self.sent = self.completed = 0  # this run's sendings of the credentials and the sign-ins they completed

    def signin(self, http, log):
        """The Keycloak form as the site leads to it. Every request of it, redirects included, stays on the site's
        and the realm's hosts over the site's scheme (UnsafeLogin otherwise, before anything is sent there); the
        credentials go only to a form action there, at least SIGNIN_GAP after the previous time and at most
        `per_hour` times an hour (SigninCeiling). CredentialsRefused when the form comes back."""
        http.jar.clear()
        self.addresses.clear()
        http.guard = signin_hosts()
        try:
            http.page(SITE + "/")
            _, page_url, body = http.page(SITE + "/auth/login")
            form = _login_form(body)
            if form is None:
                _, page_url, body = http.page(AUTH_URL)
                form = _login_form(body)
            if form is None:
                raise BadFile("no login form found")
            action, hidden = form
            target = urllib.parse.urljoin(page_url, action)
            for url in (page_url, target):
                if _host(url) not in http.guard:
                    raise UnsafeLogin(_where(url))
            self._turn()
            fields = dict(hidden)
            fields.update(username=self.user, password=self.password)
            fields.setdefault("credentialId", "")
            status, _, body = http.page(target, urllib.parse.urlencode(fields).encode(),
                                        {"Content-Type": "application/x-www-form-urlencoded"})
        finally:
            http.guard = None
        if b"kc-form-login" in body:
            raise CredentialsRefused()
        if status >= 400:
            raise BadFile("the sign-in answered HTTP %d" % status)
        self.completed += 1
        log("signed in")

    def _turn(self):
        """Waits for the gap since the previous sending of the credentials and records this one in signins.json
        (wall-clock times of the last hour, written before the credentials are sent): the gap and the ceiling hold
        across restarts; a time in the future (a clock set back) counts as now. SigninCeiling beyond per_hour."""
        path = os.path.join(self.area, "signins.json")
        times = read_signins(path)
        clock = time.time()
        times = [min(t, clock) for t in times if clock - min(t, clock) <= 3600]
        if len(times) >= self.per_hour:
            raise SigninCeiling(
                "the credentials were sent %d times within the last hour (--max-signins-per-hour %d); of this run's "
                "%d sendings %d did not complete a sign-in" % (len(times), self.per_hour, self.sent,
                                                               self.sent - self.completed))
        if times:
            gap = SIGNIN_GAP - (clock - max(times))
            if gap > 0:
                _wait(gap)
            if STOP.is_set():
                raise Stopped()
        _write_json(path, times + [time.time()])
        self.sent += 1

    def address(self, http, item, pending):
        found = self.addresses.get(item["id"])
        if found is None or time.monotonic() - found[1] > ADDRESS_SECONDS:
            batch = [item] + list(itertools.islice(
                (other for other in pending if other["collection"] == item["collection"] and other["id"] != item["id"]
                 and other["id"] not in self.addresses), RESOLVE_BATCH - 1))
            ids = [other["id"] for other in batch]
            answer = http.json(SITE + SEARCH, {"collections": [item["collection"]], "ids": ids, "limit": len(ids),
                                               "fields": {"include": ["id", "assets"], "exclude": ["geometry",
                                                                                                    "links"]}})
            when = time.monotonic()
            for feature in answer.get("features") or []:
                other = next((o for o in batch if o["id"] == feature.get("id")), None)
                asset = (feature.get("assets") or {}).get(other["asset"] if other else "data")
                if other and isinstance(asset, dict) and asset.get("href"):
                    href = urllib.parse.urljoin(SITE, asset["href"])
                    self.addresses[other["id"]] = (href, when)
            found = self.addresses.get(item["id"])
        if found is None:
            raise BadFile("the search does not give this item any more")
        del self.addresses[item["id"]]  # used once: a retry asks for a fresh address
        return found[0]

    def forget(self, item):
        self.addresses.pop(item["id"], None)


def _login_form(body):
    """(action, hidden fields) of Keycloak's form `kc-form-login` (its attributes in any order), or None."""
    match = next((m for m in re.finditer(rb"<form\b[^>]*>", body) if b'id="kc-form-login"' in m.group(0)), None)
    if match is None:
        return None
    action = re.search(rb"\baction=\"([^\"]+)\"", match.group(0))
    if action is None:
        return None
    rest = body[match.end():]
    rest = rest[:rest.find(b"</form>")] if b"</form>" in rest else rest
    hidden = []
    for field in re.finditer(rb"<input\b[^>]*>", rest):
        attrs = dict((k.decode(), html.unescape(v.decode())) for k, v in
                     re.findall(rb"\b(type|name|value)=\"([^\"]*)\"", field.group(0)))
        if attrs.get("type") == "hidden" and attrs.get("name"):
            hidden.append((attrs["name"], attrs.get("value", "")))
    return html.unescape(action.group(1).decode()), hidden


def download(http, url, part, size, magic, min_free, sign_aware, progress=None, min_rate=0, meta=None,
             need_length=False):
    """One GET of url into part, checked and synced to disk: (bytes, sha256). Raises SessionLost, Throttled,
    Stale, BadFile (NetworkDown before the headers came, BodyFailed after them: the body stalled, was reset or cut
    short), DiskLow, Stopped; the .part is removed on any failure. Every DISK_EVERY bytes the free space is
    checked and progress(bytes so far) called; a file coming slower than min_rate bytes/s over RATE_WINDOW seconds
    fails. `meta` (a dict) gets the answer's ETag and Last-Modified; need_length: an answer without a
    Content-Length fails."""
    answer = http.open(url)
    with answer:
        status = answer.getcode()
        headers = answer.headers
        if meta is not None:
            meta.clear()
            meta.update(etag=headers.get("ETag"), last_modified=headers.get("Last-Modified"))
        if status in (429, 503):
            raise Throttled(status, _retry_after(headers))
        if sign_aware and status in (401, 403):
            raise SessionLost()
        if status in (404, 410):
            raise Stale("HTTP %d" % status)
        if status != 200:
            raise BadFile("HTTP %d" % status)
        read = getattr(answer, "read1", answer.read)  # what has come, not a whole chunk: the rate is seen

        def take(n):
            try:
                return read(n)
            except (OSError, HTTPException, ValueError) as error:  # after the headers: this file's attempt
                raise BodyFailed("the body broke off: %s" % type(error).__name__) from None

        first = b""
        while len(first) < 8:
            more = take(8 - len(first))
            if not more:
                break
            first += more
        if sign_aware and _is_login(answer.geturl(), first, headers):
            raise SessionLost()
        if not any(first.startswith(m) for m in magic):
            if first == bytes(8):
                length = headers.get("Content-Length")
                raise ZeroStart(int(length) if length and length.isdigit() else None)
            raise BadFile("not the expected file (it starts %r)" % first[:4])
        length = headers.get("Content-Length")
        if need_length and not (length and length.isdigit()):
            raise BadFile("the answer has no Content-Length")
        if size is not None and length is not None and length.isdigit() and int(length) != size:
            raise BadFile("the server's file has %s bytes, %d expected (the data has changed?)" % (length, size))
        digest, done, checked = hashlib.sha256(first), len(first), len(first)
        window, window_bytes = _clock(), done
        try:
            with open(part, "wb") as f:
                f.write(first)
                while True:
                    if STOP.is_set():
                        raise Stopped()
                    chunk = take(CHUNK if size is None else min(CHUNK, size - done + 1))
                    if not chunk:
                        break
                    done += len(chunk)
                    if size is not None and done > size:
                        raise BadFile("more than the %d bytes expected (the data has changed?)" % size)
                    digest.update(chunk)
                    f.write(chunk)
                    if done - checked >= DISK_EVERY:
                        checked = done
                        if shutil.disk_usage(os.path.dirname(part)).free < min_free:
                            raise DiskLow()
                        if progress is not None:
                            progress(done)
                    seconds = _clock() - window
                    if min_rate and seconds >= RATE_WINDOW:
                        if (done - window_bytes) / seconds < min_rate:
                            raise BadFile("slower than %g kB/s for %d s" % (min_rate / 1000, seconds))
                        window, window_bytes = _clock(), done
                f.flush()
                os.fsync(f.fileno())
            expected = size if size is not None else int(length) if length and length.isdigit() else None
            if expected is not None and done != expected:
                raise BodyFailed("cut short: %d of %d bytes" % (done, expected))
        except OSError as error:  # writing: a full disk stops the run, anything else ends it with its state
            _remove(part)
            if error.errno == errno.ENOSPC:
                raise DiskLow() from None
            raise
        except BaseException:
            _remove(part)
            raise
    return done, digest.hexdigest()


def _remove(path):
    try:
        os.remove(path)
    except OSError:
        pass


def _repair(path):
    """A line cut by a kill (no newline at its end) is closed, so the next row starts on its own line."""
    try:
        with open(path, "rb+") as f:
            f.seek(0, os.SEEK_END)
            if f.tell():
                f.seek(-1, os.SEEK_END)
                if f.read(1) != b"\n":
                    f.write(b"\n")
    except FileNotFoundError:
        pass


def _magic_ok(path, magic):
    try:
        with open(path, "rb") as f:
            start = f.read(8)
    except OSError:
        return False
    return any(start.startswith(m) for m in magic)


def _sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(CHUNK), b""):
            digest.update(chunk)
    return digest.hexdigest()


class Run:
    """The state of one fetch run: done items, counters, status.json."""

    def __init__(self, job, log):
        self.job, self.log = job, log
        for name in ("done.jsonl", "failed.jsonl"):
            _repair(os.path.join(job.area, name))
        self.done = {row["id"]: row for row in _read_jsonl(os.path.join(job.area, "done.jsonl"), log)
                     if isinstance(row, dict) and "id" in row}
        self.failed_before = {row.get("id") for row in _read_jsonl(os.path.join(job.area, "failed.jsonl"), log)
                              if isinstance(row, dict)}
        self.failed = {}
        self.last_error = None
        self.started = self.last_good = time.monotonic()
        self.files, self.bytes = 0, 0
        self.state = "running"
        old = os.path.join(job.area, "status.json")
        if os.path.exists(old):
            try:
                with open(old, encoding="utf-8") as f:
                    self.last_error = json.load(f).get("last_error")
            except (OSError, ValueError, AttributeError):
                pass

    def record_done(self, item, size, sha):
        row = {"id": item["id"], "group": item["group"], "path": item["path"], "size": size, "sha256": sha,
               "version": item.get("version"), "time": now()}
        _append_jsonl(os.path.join(self.job.area, "done.jsonl"), row)
        self.done[item["id"]] = row

    def record_failed(self, item, reason):
        text = self.log.scrub.text(reason)
        self.failed[item["id"]] = text
        self.last_error = {"time": now(), "id": item["id"], "error": text}
        _append_jsonl(os.path.join(self.job.area, "failed.jsonl"), dict(self.last_error))

    def status(self, current=None):
        groups = {}
        for item in self.job.items:
            g = groups.setdefault(item["group"], {"files": 0, "done": 0, "bytes_done": 0, "bytes_left": 0,
                                                  "failed_this_run": 0})
            g["files"] += 1
            if item["id"] in self.done:
                g["done"] += 1
                g["bytes_done"] += self.done[item["id"]].get("size") or 0
            else:
                g["bytes_left"] += item["size"] or 0
                g["failed_this_run"] += item["id"] in self.failed
        elapsed = time.monotonic() - self.started
        moved = self.bytes + (current[1] if current else 0)  # a long file's bytes count while it comes
        rate = moved / elapsed if moved and elapsed > 0 else None
        left = sum(g["bytes_left"] for g in groups.values()) - (current[1] if current else 0)
        return {"updated": now(), "state": self.state, "groups": groups, "last_error": self.last_error,
                "current": {"id": current[0], "bytes": current[1]} if current else None,
                "seconds_since_last_good_file": round(time.monotonic() - self.last_good),
                "this_run": {"files": self.files, "bytes": self.bytes, "seconds": round(elapsed),
                             "bytes_per_second": round(rate) if rate else None},
                "seconds_left": round(left / rate) if rate else None}

    def save(self, current=None):
        _write_json(os.path.join(self.job.area, "status.json"), self.status(current))


class TooManySignins(Exception):
    pass


def fetch_run(job, args, http, log):
    """Fetch every item of job not yet done (see the module's docstring); the exit code. Anything unexpected ends
    the run with its state written ("stopped: error ..."), never left at "running"."""
    run = None
    try:
        run = job.new_run(log)
        return _fetch_loop(job, args, http, log, run)
    except Exception as error:
        state = "stopped: error (%s)" % type(error).__name__
        log("error: %s: %s" % (type(error).__name__, error), error=True)
        try:
            if run is not None:
                run.state = state
                run.save()
            else:  # the state files could not be read: status.json says so, never "running"
                _write_json(os.path.join(job.area, "status.json"), {"updated": now(), "state": state})
        except OSError:
            pass
        return EXIT_ERROR


def _queue(job, run, args, log):
    """The items to fetch: those that failed in an earlier run after the others (bad files at the head of the
    manifest never hold the rest back), each id once."""
    skipped, present, paths = set(), set(), {item["path"] for item in job.items}
    for root, _, files in os.walk(job.area):  # one walk, not a look per item (a network share is slow)
        for name in files:
            rel = os.path.relpath(os.path.join(root, name), job.area).replace(os.sep, "/")
            if rel.endswith(".part") and rel[:-5] in paths:
                _remove(os.path.join(root, name))  # left by a kill: fetched again
            elif rel in paths:
                present.add(rel)
    for item in job.items:  # a file renamed but not recorded (a kill between): hashed and recorded
        path = os.path.join(job.area, item["path"])
        if item["id"] not in run.done and item["path"] in present:
            size = os.path.getsize(path)
            if _magic_ok(path, job.magic) and (item["size"] is None or size == item["size"]):
                run.record_done(item, size, _sha256(path))
                log(item["id"], ": on disk, recorded")
            else:
                skipped.add(item["id"])
                log(item["id"], ": a file on disk that does not check, left as it is (move it away to fetch it again)",
                    error=True)
    seen, fresh, again = set(), [], []
    for item in job.items:
        if item["id"] in run.done or item["id"] in skipped or item["id"] in seen:
            continue
        seen.add(item["id"])
        (again if item["id"] in run.failed_before else fresh).append(item)
    pending = fresh + again
    return deque(pending[:args.limit] if args.limit is not None else pending)


def _newer(items, done):
    """The ids done whose manifest row now has another version or size than the file fetched."""
    found = []
    for item in items:
        row = done.get(item["id"])
        if row is None:
            continue
        if (item.get("size") is not None and row.get("size") not in (None, item["size"])) or \
                (item.get("version") is not None and row.get("version") not in (None, item["version"])):
            found.append(item["id"])
    return found


def _newer_line(ids):
    return ("%d items have a newer version in the manifest (another version or size than the file fetched); they "
            "are not fetched again (done.jsonl decides): to fetch them, remove their lines from done.jsonl: %s%s" % (
                len(ids), ", ".join(ids[:5]), ", ..." if len(ids) > 5 else ""))


def _fetch_loop(job, args, http, log, run):
    pending = job.queue(run, args, log)
    newer = _newer(job.items, run.done)
    if newer:
        log(_newer_line(newer))
    log("%d files to fetch, %d done before" % (len(pending), len(run.done)))
    run.save()
    attempts, bodies, code = {}, {}, EXIT_OK  # bodies: body failures per file in this run
    failed_in_row = signins = net_waits = 0
    signed_in, outages, last_error = False, {}, None  # outages: step -> when its outage began
    came = {}  # step -> when it last came through: "sign-in" returned, "address" returned, "download" answered
    min_free = args.min_free_gb * 1e9

    def fetch_one(item, path):
        nonlocal signins, signed_in
        session_renewed = stale_renewed = False
        throttled = 0
        while True:
            step = None
            try:
                if job.signin_needed and not signed_in:
                    if signins >= MAX_SIGNINS:
                        raise TooManySignins()
                    signins += 1
                    sent = getattr(job, "sent", 0)
                    step = "sign-in"
                    try:
                        job.signin(http, log)
                    except BadFile:  # counted only when the credentials were sent, answered or not
                        if getattr(job, "sent", 0) == sent:
                            signins -= 1
                        raise
                    signed_in, came[step] = True, _clock()
                step = "address"
                url = job.address(http, item, pending)
                came[step] = _clock()
                into = job.into(item, path)  # Spain: a copy waiting for its check goes to new/
                os.makedirs(os.path.dirname(into), exist_ok=True)  # after address(): Spain's guards the path first
                step = "download"
                try:
                    done = download(http, url, into + ".part", item["size"], job.magic, min_free,
                                    job.signin_needed, lambda n, i=item["id"]: run.save(current=(i, n)),
                                    args.min_rate_kb * 1000, job.meta, job.need_length)
                except (NetworkDown, Stopped):
                    raise
                except Exception:  # the download's headers came: the step came through, whatever followed
                    came[step] = _clock()
                    raise
                came[step] = _clock()
                return done
            except NetworkDown as e:
                e.step = step  # the step whose outage it is
                raise
            except Throttled as t:
                throttled += 1
                if throttled >= THROTTLE_TRIES:
                    raise BadFile("HTTP 429/503 %d times" % throttled) from None
                seconds = min(max(WAIT_BASE * 2 ** (throttled - 1), t.retry_after or 0), WAIT_MAX)
                log(item["id"], ": the server asks to slow down (%s), waiting %d s" % (t, seconds))
                run.state = "waiting: server asked to wait (%d s)" % seconds
                run.save()
                _wait(seconds)
                run.state = "running"
                if STOP.is_set():
                    raise Stopped() from None
            except SessionLost:
                if session_renewed:
                    raise BadFile("the session ended again right after a sign-in") from None
                session_renewed, signed_in = True, False
                job.forget(item)
                log(item["id"], ": the session has ended, signing in again")
            except Stale as e:
                if stale_renewed:
                    raise BadFile(str(e)) from None
                stale_renewed = True
                job.forget(item)

    try:
        first = True
        while pending and not STOP.is_set():
            item = pending.popleft()
            if item["id"] in run.done:  # a second row of an item done in this run
                continue
            if not first:
                _wait(args.pause)
                if STOP.is_set():
                    break
            first = False
            if not _check_disk(job.area, min_free + (item["size"] or 0)):
                raise DiskLow()
            attempts[item["id"]] = attempts.get(item["id"], 0) + 1
            path = os.path.join(job.area, item["path"])
            started, error, recorded = time.monotonic(), None, False
            while True:
                try:
                    size, sha = fetch_one(item, path)
                    break
                except NetworkDown as e:  # the step's outage: growing waits, no failed file until it lasts too long
                    job.forget(item)
                    step, clock = getattr(e, "step", None) or "download", _clock()
                    through = came.get(step, -1e18)  # only that same step coming through ends its outage
                    if step not in outages or through >= outages[step]:
                        outages[step] = clock
                    if last_error is not None and through >= last_error:
                        net_waits = 0  # the failing step came through since the previous error: the waits restart
                    last_error = clock
                    if clock - outages[step] >= args.outage_hours * 3600:
                        log("no answer from %s for %.1f h (%s): stopping (%s)" % (
                            e.host or "?", (clock - outages[step]) / 3600, step, e), error=True)
                        code = EXIT_FAILURES
                        raise Stopped() from None
                    seconds = min(NET_WAIT_BASE * 2 ** net_waits, NET_WAIT_MAX)
                    net_waits += 1
                    run.state = "waiting: network"
                    run.save()
                    log(item["id"], ": %s; waiting %d s" % (e, seconds))
                    _wait(seconds)
                    if STOP.is_set():
                        raise Stopped() from None
                except BodyFailed as e:  # the server answered, then the body broke: tried again after a wait
                    job.forget(item)
                    bodies[item["id"]] = bodies.get(item["id"], 0) + 1
                    if bodies[item["id"]] >= BODY_TRIES:
                        error = "%s (%d times)" % (e, bodies[item["id"]])
                        break
                    seconds = NET_WAIT_BASE * 2 ** (bodies[item["id"]] - 1)
                    run.state = "waiting: the file broke off (%d s)" % seconds
                    run.save()
                    log(item["id"], ": %s; trying again in %d s" % (e, seconds))
                    _wait(seconds)
                    if STOP.is_set():
                        raise Stopped() from None
                except ZeroStart as e:  # recorded by the job (a damage known of the id), else a failed file
                    recorded = job.served_zeros(run, item, e)
                    if not recorded:
                        error = str(e)
                    break
                except BadFile as e:
                    error = str(e)
                    break
            run.state = "running"
            if recorded:  # neither done nor failed: the failures in a row neither grow nor start again
                run.save()
                continue
            if error is None:
                try:
                    job.place(run, item, path, size, sha)
                except BadFile as e:  # Spain: a path the guard refuses is that file's failure
                    error = str(e)
            if error is None:
                run.files += 1
                run.bytes += size
                run.last_good = time.monotonic()
                failed_in_row = signins = net_waits = 0
                last_error = None
                log("%s: %.1f MB in %.1f s; %d of %d done" % (
                    item["id"], size / 1e6, time.monotonic() - started, len(run.done), len(job.items)))
                if run.files % STATUS_EVERY == 0:
                    run.save()
                continue
            job.forget(item)
            run.record_failed(item, error)
            failed_in_row += 1
            log(item["id"], ": failed (%s), attempt %d" % (error, attempts[item["id"]]), error=True)
            run.save()
            if failed_in_row >= MAX_FAILED_IN_ROW:
                log("%d failed files in a row: stopping (their reasons are above; when they are the server's, it "
                    "may be down: run again later)" % failed_in_row, error=True)
                code = EXIT_FAILURES
                break
            if attempts[item["id"]] <= args.retries and bodies.get(item["id"], 0) < BODY_TRIES:
                pending.append(item)
    except Stopped:
        pass
    except DiskLow:
        log("less than %g GB free (with the next file) in %s: stopping" % (args.min_free_gb, job.area), error=True)
        code = EXIT_DISK
    except CredentialsRefused:
        log("the sign-in was refused: check CDD_USER and CDD_PASSWORD", error=True)
        code = EXIT_CREDENTIALS
    except UnsafeLogin as e:
        log("the sign-in would go to %s, outside the site and its realm or off https: not signing in" % e,
            error=True)
        code = EXIT_CREDENTIALS
    except TooManySignins:
        log("%d sign-ins in a row without a fetched file: stopping" % MAX_SIGNINS, error=True)
        code = EXIT_SIGNINS
    except SigninCeiling as e:
        log("stopping: %s" % e, error=True)
        code = EXIT_SIGNINS
    left = sum(1 for item in job.items if item["id"] not in run.done)
    if STOP.is_set() and code == EXIT_OK:
        run.state = "stopped by a signal"
    elif code != EXIT_OK:
        run.state = "stopped (exit code %d)" % code
    else:
        run.state = "finished" if left == 0 else "finished this run, %d left" % left
    run.save()
    log("%s: %d files (%.2f GB) this run, %d left" % (run.state, run.files, run.bytes / 1e9, left))
    return code


def _check_disk(area, need):
    return shutil.disk_usage(area).free >= need


class Locked(Exception):
    pass


class CannotLock(Exception):
    pass


# The errors of a lock another process holds: EWOULDBLOCK/EAGAIN (flock), EACCES (fcntl elsewhere, and Windows'
# msvcrt.locking on a locked region), EDEADLOCK (msvcrt's other answer)
HELD = {errno.EWOULDBLOCK, errno.EAGAIN, errno.EACCES, getattr(errno, "EDEADLOCK", errno.EDEADLK), errno.EDEADLK}


def _lock_file(f):
    if os.name == "nt":
        import msvcrt
        f.seek(0)
        msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
    else:
        import fcntl
        fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)


def _lock(area):
    """<area>/fetch.lock, locked for this process's life (the system frees it when the process ends, killed
    or not); Locked when another process holds it, CannotLock when the folder's filesystem has no locks (any
    other error). The open file, to pass to _unlock."""
    os.makedirs(area, exist_ok=True)
    f = open(os.path.join(area, "fetch.lock"), "a+")
    try:
        _lock_file(f)
    except OSError as error:
        f.close()
        if error.errno in HELD:
            raise Locked() from None
        raise CannotLock("%s (errno %s)" % (type(error).__name__, error.errno)) from None
    return f


def _unlock(f):
    try:
        if os.name == "nt":
            import msvcrt
            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
    except OSError:
        pass
    f.close()


def _locked_run(area, log, run, no_lock=False):
    """run() while holding the area's lock; a second fetch on the same folder stops at once, touching nothing.
    no_lock: without the guard (a filesystem without locks; only when one fetch surely runs)."""
    lock = None
    if not no_lock:
        try:
            lock = _lock(area)
        except Locked:
            log("another fetch holds %s: this one stops and changes nothing" % os.path.join(area, "fetch.lock"),
                error=True)
            return EXIT_LOCKED
        except CannotLock as e:
            log("the filesystem of %s cannot lock fetch.lock (%s): run with --no-lock only when you are sure no "
                "other fetch runs on this folder" % (area, e), error=True)
            return EXIT_ERROR
    else:
        os.makedirs(area, exist_ok=True)
    try:
        log.path = os.path.join(area, "fetch.log")
        return run()
    finally:
        if lock is not None:
            _unlock(lock)


def _portugal_items(area, collections):
    path = os.path.join(area, "manifest.jsonl")
    if not os.path.exists(path):
        return None
    items, seen = [], set()
    for row in _read_jsonl(path):
        if not isinstance(row, dict) or row.get("id") in seen or (collections and row.get("collection") not in
                                                                   collections):
            continue
        if not SAFE_ID.fullmatch(str(row.get("id"))) or \
                not re.fullmatch(r"[A-Za-z0-9_-]{1,40}", str(row.get("folder"))):
            continue
        seen.add(row["id"])
        items.append({"id": row["id"], "group": row["collection"], "collection": row["collection"],
                      "path": "%s/%s/%s.tif" % (row["collection"], row["folder"], row["id"]),
                      "size": row.get("size"), "asset": row.get("asset") or "data", "version": row.get("version")})
    return items


def _list_items(name):
    spec = LISTS[name]
    items = []
    for group, url, size in spec["files"]:
        file_name = urllib.parse.urlsplit(url).path.rsplit("/", 1)[-1]
        items.append({"id": file_name, "group": group, "path": file_name, "size": size, "url": url})
    return items


def _install_handlers():
    """SIGTERM and SIGINT set STOP; the previous handlers, to restore."""
    old = {}
    for sig in (signal.SIGTERM, signal.SIGINT):
        try:
            old[sig] = signal.signal(sig, lambda *_: STOP.set())
        except (ValueError, OSError):  # not the main thread
            pass
    return old


def _restore(old):
    for sig, handler in old.items():
        try:
            signal.signal(sig, handler)
        except (ValueError, OSError, TypeError):
            pass


def fetch(args, scrub, log):
    area = os.path.join(args.out, "portugal")
    user, password = os.environ.get("CDD_USER"), os.environ.get("CDD_PASSWORD")
    scrub.add(user)
    scrub.add(password)
    items = _portugal_items(area, args.collections)
    if items is None:
        log("no manifest in %s: run `plan` first" % area, error=True)
        return EXIT_ERROR
    if not user or not password:
        log("CDD_USER and CDD_PASSWORD must be set in the environment", error=True)
        return EXIT_CREDENTIALS
    if len(user) < 3 or len(password) < 3:
        log("CDD_USER and CDD_PASSWORD must have 3 characters at least (a shorter value could not be masked in "
            "the output)", error=True)
        return EXIT_CREDENTIALS
    job = CddJob(area, items, user, password, args.max_signins_per_hour)

    def run():
        try:  # before any request
            read_signins(os.path.join(area, "signins.json"))
        except SigninsUnreadable as e:
            log("signins.json cannot be read (%s): remove it to start the count anew" % e, error=True)
            return EXIT_ERROR
        return fetch_run(job, args, Http(scrub), log)
    return _locked_run(area, log, run, args.no_lock)


def fetch_list(args, scrub, log):
    spec = LISTS[args.name]
    area = os.path.join(args.out, spec["folder"])

    def run():
        log("list %s (addresses and sizes read %s)" % (args.name, spec["read"]))
        return fetch_run(Job(area, _list_items(args.name), spec["magic"]), args, Http(scrub), log)
    return _locked_run(area, log, run, args.no_lock)


# Spain: the area, its lists and its ledger

SPAIN_MIB = 1 << 20  # the unit of a list's size text
_SPAIN_COLLECTION = re.compile(r"(?:mdt|mds)(?:50|02)-h(?:27|28|29|30|31)")
_SPAIN_URL_ZONE = re.compile(r"(?:HUSO|HU|H)_?(\d{2})", re.I)


def _spain_area(args):
    return os.path.join(args.out, "spain")


def _compact(iso):
    """2026-12-04T10:00:00Z -> 20261204T100000Z (a time in a file's name)."""
    return iso.replace("-", "").replace(":", "")


def _utc_iso(text):
    """A UTC time given as ISO 8601 with Z or an offset, as YYYY-MM-DDTHH:MM:SSZ; ValueError without a zone."""
    when = datetime.datetime.fromisoformat(str(text).strip().replace("Z", "+00:00"))
    if when.tzinfo is None:
        raise ValueError("a time without a zone")
    return when.astimezone(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _epoch(iso):
    try:
        return datetime.datetime.fromisoformat(str(iso).replace("Z", "+00:00")).timestamp()
    except (TypeError, ValueError):
        return None


def _version_tag(version):
    """A version as part of a file's name: every character that is not a letter or digit written as `-` (a `:` is
    no part of a name on Windows)."""
    return re.sub(r"[^A-Za-z0-9]", "-", str(version)) if version else "unknown"


class Unsafe(Exception):
    """A path the tool would rename, link or remove that does not lie below the area's own folder by identity."""


def _same(a, b):
    try:
        return os.path.samefile(a, b)
    except (OSError, ValueError):
        return False


def _ancestors(path):
    """The path and each folder above it, as spelt (a \\\\?\\ prefix kept)."""
    found, path = [], os.path.abspath(path)
    while True:
        found.append(path)
        parent = os.path.dirname(path)
        if parent == path:
            return found
        path = parent


def _below(path, folder, physical=False):
    """Whether `path` is `folder` or lies below it, compared by identity (os.path.samefile on each folder above it),
    so that \\\\?\\ and \\\\?\\UNC\\ spellings, 8.3 names, case and junctions fall under one rule. physical: only where
    the path really is (its parents after realpath); else either where it is or how it is spelt."""
    starts = [os.path.realpath(path)] if physical else [path, os.path.realpath(path)]
    return any(_same(above, folder) for start in starts for above in _ancestors(start))


def _guard(area, *paths):
    """Unsafe unless every path lies below the area's own folder (not the folder itself), where it really is: every
    rename, link and removal of Spain's commands passes here."""
    for path in paths:
        if _same(path, area) or not _below(path, area, physical=True):
            raise Unsafe("%s is not below the area %s: not touched" % (path, area))


def _move(area, source, target):
    """The one rename of Spain's area: both ends below the area (`_guard`), never over an existing file."""
    _guard(area, source, target)
    if os.path.lexists(target):
        raise Unsafe("%s exists: not overwritten" % target)
    os.makedirs(os.path.dirname(target), exist_ok=True)
    os.rename(source, target)


def _old_base(rel, version, kind=""):
    """The name `_aside` files <rel> under, without `.tif` and the `.2`, `.3` it adds when the name is taken:
    old/<collection>/<folder>/<id>.<version tag>, `.damaged` or `.stale` after it, or old/.../<id>.unrecorded
    (spain-restore looks for a held copy by the same expression, spain-check for a waiting copy it moved)."""
    stem = rel[:-4] if rel.lower().endswith(".tif") else rel
    return "old/%s.%s" % (stem, "unrecorded" if kind == "unrecorded" else
                          _version_tag(version) + {"damaged": ".damaged", "stale": ".stale"}.get(kind, ""))


def _free_name(area, base):
    """<base>.tif, else <base>.2.tif, <base>.3.tif ...: the first name below the area no file has."""
    target, n = base + ".tif", 1
    while os.path.lexists(os.path.join(area, *target.split("/"))):
        n += 1
        target = "%s.%d.tif" % (base, n)
    return target


def _aside(area, rel, version, kind, log, source=None):
    """Moves <area>/<rel> (<collection>/<folder>/<id>.tif), or the file at `source` (a copy in new/ that would have
    taken rel's place), to old/<collection>/<folder>/<id>.<version tag>.tif by a rename: kind "" (a held file of
    another version), "damaged" (`.damaged` before the extension), "stale" (`.stale`: a copy that waited for its check
    while the manifest moved on to another version) or "unrecorded" (`<id>.unrecorded.tif`: bytes no whole row
    describes, so no version is claimed); `.2`, `.3` ... when the name is taken: never over a file. The new path below
    the area."""
    target = _free_name(area, _old_base(rel, version, kind))
    source = source or rel
    _move(area, os.path.join(area, *source.split("/")), os.path.join(area, *target.split("/")))
    log("%s: moved to %s" % (source, target))
    return target


def _spain_list_rows(area, log=None):
    return [row for row in _read_jsonl(os.path.join(area, "lists.jsonl"), log) if isinstance(row, dict)
            and isinstance(row.get("file"), str) and isinstance(row.get("taken"), str)]


def _spain_keep(area, data, entries, taken, origin, log):
    """A list answer kept as it came, lists/<taken>-<n>.list (n: its row's number in lists.jsonl, or the next free
    one), written whole, then its row in lists.jsonl."""
    folder = os.path.join(area, "lists")
    _guard(area, folder)  # before anything is made or opened
    os.makedirs(folder, exist_ok=True)
    n = len(_spain_list_rows(area)) + 1
    while os.path.lexists(os.path.join(folder, "%s-%d.list" % (_compact(taken), n))):
        n += 1
    name = "%s-%d.list" % (_compact(taken), n)
    path = os.path.join(folder, name)
    _guard(area, path + ".part", path)
    with open(path + ".part", "wb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    os.replace(path + ".part", path)
    _append_jsonl(os.path.join(area, "lists.jsonl"), {"file": name, "taken": taken, "entries": len(entries),
                                                      "sha256": hashlib.sha256(data).hexdigest(), "origin": origin})
    log("list kept as lists/%s: %d entries, taken %s (%s)" % (name, len(entries), taken, origin))
    unread = [entry["name"] for entry in entries if spain_name(entry["name"]) is None]
    if unread:
        log("lists/%s: %d names the rule cannot read, in no collection: %s%s" % (
            name, len(unread), ", ".join(unread[:20]), ", ..." if len(unread) > 20 else ""), error=True)
    return name


def spain_jnlp(data, scrub):
    """The download id of a JNLP file (bytes), registered with scrub the moment it is read (before any check); BadList
    when the file is not a JNLP of CNIG's client: not XML, not two `argument`s in its application-desc, an id that is
    not 3 to 200 letters and digits, or a codebase other than SPAIN_CODEBASE. Nothing else of the file is used: the
    list's address is the tool's own."""
    try:
        root = xml.etree.ElementTree.fromstring(data)
    except (xml.etree.ElementTree.ParseError, ValueError):
        raise BadList("the file is not XML") from None
    desc = root.find("application-desc")
    arguments = [(a.text or "").strip() for a in desc.findall("argument")] if desc is not None else []
    if len(arguments) >= 2:
        scrub.add(arguments[1])
    if root.tag != "jnlp" or len(arguments) != 2:
        raise BadList("not a JNLP of CNIG's client (two arguments in its application-desc)")
    if not re.fullmatch(r"[A-Za-z0-9]{3,200}", arguments[1]):
        raise BadList("its download id is not 3 to 200 letters and digits")
    if (root.get("codebase") or "").rstrip("/") != SPAIN_CODEBASE:
        raise BadList("its codebase is not %s" % SPAIN_CODEBASE)
    return arguments[1]


def spain_request_list(http, code):
    """The list of one download id: one GET of SPAIN_LIST_URL (no redirect followed, no retry); (bytes, entries).
    BadList for no answer, a status other than 200, an answer cut short (its Content-Length), larger than
    SPAIN_LIST_CAP, an HTML page, one holding the id itself, or one spain_parse_list refuses."""
    url = SPAIN_LIST_URL + "?" + urllib.parse.urlencode({"codLicencia": code})
    try:
        answer = http.open(url)
    except BadFile as error:  # NetworkDown, a redirect, a refused address
        raise BadList("no list (%s)" % error) from None
    with answer:
        status = answer.getcode()
        kind = (answer.headers.get("Content-Type") or "").lower()
        length = answer.headers.get("Content-Length")
        try:
            data = answer.read(SPAIN_LIST_CAP + 1)
        except (OSError, HTTPException, ValueError) as error:
            raise BadList("the answer broke off (%s)" % type(error).__name__) from None
    if status != 200:
        raise BadList("HTTP %d" % status)
    if len(data) > SPAIN_LIST_CAP:
        raise BadList("the answer is larger than %d MB" % (SPAIN_LIST_CAP >> 20))
    if length is not None and (not length.isdigit() or int(length) != len(data)):
        raise BadList("the answer was cut short: %d of %s bytes" % (len(data), length))
    if "html" in kind:
        raise BadList("the answer is an HTML page, not a list")
    if code.encode() in data:
        raise BadList("the answer holds the download id")
    return data, spain_parse_list(data)


def spain_lists(args, scrub, log):
    area = _spain_area(args)
    if args.import_files:
        try:
            taken = _utc_iso(args.taken or "")
        except ValueError:
            log("--import needs --taken: when the list was answered, in UTC (e.g. 2026-11-20T10:00:00Z)", error=True)
            return EXIT_ERROR
    sources = args.jnlp or args.import_files

    def run():
        failed = 0
        http = (Http(scrub, SPAIN_HEADERS, {_host(SPAIN_LIST_URL)}, redirects=False, cookies=False)
                if args.jnlp else None)
        kept = {row.get("sha256") for row in _spain_list_rows(area, log)}
        for number, path in enumerate(sources, 1):
            what = "%s %d of %d" % ("JNLP" if args.jnlp else "list", number, len(sources))  # never its path
            try:
                with open(path, "rb") as f:
                    data = f.read(1_000_000 if args.jnlp else SPAIN_LIST_CAP + 1)
            except OSError as error:
                log("%s cannot be read (%s)" % (what, type(error).__name__), error=True)
                failed += 1
                continue
            try:
                if args.jnlp:
                    answer, entries = spain_request_list(http, spain_jnlp(data, scrub))
                    _spain_keep(area, answer, entries, now(), "jnlp", log)
                    continue
                if len(data) > SPAIN_LIST_CAP:
                    raise BadList("larger than %d MB" % (SPAIN_LIST_CAP >> 20))
                entries = spain_parse_list(data)
            except BadList as error:
                log("%s refused, nothing kept: %s" % (what, error), error=True)
                failed += 1
                continue
            if hashlib.sha256(data).hexdigest() in kept:
                log("%s is kept already (the same bytes): not kept again" % what)
                continue
            _spain_keep(area, data, entries, taken, "import", log)
            kept.add(hashlib.sha256(data).hexdigest())
        return EXIT_ERROR if failed else EXIT_OK
    return _locked_run(area, log, run, args.no_lock)


def spain_current(area, log=None):
    """What the kept lists say now. A product (mdt50, mds50, mdt02, mds02) is spoken for by the newest list naming a
    file of it with a zone (by `taken`; of two with one time, the later row of lists.jsonl): one list per basket, so
    a newer list of one basket leaves another basket's list current; a product's WGS84 files are counted from the
    list that speaks for it. {"lists": {product: list file}, "taken": {list file: taken},
    "entries": the current lists' entries of a collection (each with "parsed" and "list"), "not_wanted": theirs
    without a zone, "unreadable": names the rule cannot read (of the current lists and of any newer list that speaks
    for no product), "zone_conflicts": ids whose address names another zone}. A kept list that is missing or does
    not parse is left out with a log line."""
    parsed = []
    for index, row in enumerate(_spain_list_rows(area, log)):
        path = os.path.join(area, "lists", os.path.basename(row["file"]))
        try:
            with open(path, "rb") as f:
                entries = spain_parse_list(f.read())
        except (OSError, BadList) as error:
            if log is not None:
                log("lists/%s: left out (%s)" % (row["file"], error if isinstance(error, BadList)
                                                  else type(error).__name__), error=True)
            continue
        parsed.append(((row["taken"], index), row["file"], entries))
    parsed.sort(key=lambda p: p[0], reverse=True)
    out = {"lists": {}, "taken": {file: key[0] for key, file, _ in parsed}, "entries": [], "not_wanted": [],
           "unreadable": [], "zone_conflicts": []}
    speaker_seen = False
    for _, file, entries in parsed:
        names = [(entry, spain_name(entry["name"])) for entry in entries]
        products = {n["product"] for _, n in names if n and n["collection"]} - set(out["lists"])
        for product in products:
            out["lists"][product] = file
        for entry, n in names:
            if n is None:
                if products or not speaker_seen:
                    out["unreadable"].append(dict(entry, list=file))
            elif n["product"] in products:
                entry = dict(entry, list=file, parsed=n)
                (out["entries"] if n["collection"] else out["not_wanted"]).append(entry)
                zones = {int(m.group(1)) for part in urllib.parse.urlsplit(entry["url"]).path.split("/")[:-1]
                         for m in [_SPAIN_URL_ZONE.fullmatch(part)] if m}
                if n["zone"] is not None and zones and zones != {n["zone"]}:
                    out["zone_conflicts"].append(entry["id"])
        speaker_seen = speaker_seen or bool(products)
    return out


def spain_wanted(entries):
    """(wanted, twins, clashes, best) of current entries with a collection: per (product, zone, sheet) the entries of
    the highest release (no release counts as 0; twins all), each id once, in the lists' order; twins: {key: ids} of
    (product, zone, sheet, release) keys named by two ids or more; clashes: ids that differ only by case (one path
    on Windows); best: (product, zone, sheet) -> its highest release."""
    best, keys = {}, {}
    for entry in entries:
        n = entry["parsed"]
        keys.setdefault((n["product"], n["zone"], n["sheet"], n["release"]), set()).add(entry["id"])
        sheet = (n["product"], n["zone"], n["sheet"])
        best[sheet] = max(best.get(sheet, 0), n["release"] or 0)
    wanted, ids = [], set()
    for entry in entries:
        n = entry["parsed"]
        if (n["release"] or 0) == best[(n["product"], n["zone"], n["sheet"])] and entry["id"] not in ids:
            ids.add(entry["id"])
            wanted.append(entry)
    twins = {key: sorted(found) for key, found in keys.items() if len(found) > 1}
    return wanted, twins, _clashes(ids), best


def _clashes(ids):
    """The groups of ids that differ only by case (one path on Windows)."""
    lower = {}
    for item_id in ids:
        lower.setdefault(item_id.lower(), set()).add(item_id)
    return sorted(sorted(found) for found in lower.values() if len(found) > 1)


def spain_ledger(area, log=None):
    """{id: its last row of done.jsonl}: the last line of an id holds; a row without a sha256 (damaged) means the
    file is not held."""
    rows = {}
    for row in _read_jsonl(os.path.join(area, "done.jsonl"), log):
        if isinstance(row, dict) and isinstance(row.get("id"), str):
            rows[row["id"]] = row
    return rows


def _row_path(area, row):
    path = row.get("path") if isinstance(row, dict) else None
    return os.path.join(area, *path.split("/")) if isinstance(path, str) and path else None


def spain_held(area, ledger):
    """(held, missing): {id: row} of the ids whose last row is whole (a sha256; a kept row too) and whose file is at
    its path (one stat per row: the ledger alone never holds a file), and the ids whose last row is whole while their
    file is not there ("recorded, file missing")."""
    held, missing = {}, []
    for item_id, row in ledger.items():
        if row.get("sha256"):
            path = _row_path(area, row)
            if path and os.path.isfile(path):
                held[item_id] = row
            else:
                missing.append(item_id)
    return held, sorted(missing)


def _spain_incoming(area, log=None):
    """{path in new/: its newest row} of incoming.jsonl (check first, the user's S24): a copy fetched beside a held
    whole copy, `new/<collection>/<folder>/<id>.<version tag>.tif` (`.2`, `.3` when taken), {id, collection, path,
    target (the id's path), sha256, size, version, etag, last_modified, fetched, state}. Its state is "waiting" until
    spain-check takes it ("taken"), keeps the held copy for it ("kept"), finds it damaged with no held copy to keep
    ("damaged"), finds the manifest moved on to another version ("stale"), finds other bytes in its place
    ("unrecorded") or finds it nowhere ("missing"); a later row of a path holds. A row that does not name its id's
    path, a target beside it and a sha256 is no row."""
    rows = {}
    for row in _read_jsonl(os.path.join(area, "incoming.jsonl"), log):
        if not isinstance(row, dict) or not all(isinstance(row.get(k), str) for k in ("id", "path", "target", "state")):
            continue
        target = row["target"]
        if target.endswith(".tif") and target.rsplit("/", 1)[-1] == row["id"] + ".tif" and \
                row["path"].startswith("new/" + target[:-4] + ".") and _sha_ok(row.get("sha256")):
            rows[row["path"]] = row
    return rows


def spain_waiting(area, log=None):
    """{id: [its rows]} of the ids with a copy waiting for spain-check (its path's newest row "waiting"), of any
    version: a promote or keep begun and not finished stays "waiting" too. Such an id is not asked by the fetch at
    all, whatever the manifest names now, until spain-check has settled every copy of it (F1 of the review);
    spain-diff and status count it apart, spain-restore leaves it to spain-check; its held copy and its row stay as
    they are until spain-check has decoded a copy whole (mirror_tiles meanwhile reports the id as "a newer version in
    the manifest")."""
    found = {}
    for row in _spain_incoming(area, log).values():
        if row["state"] == "waiting":
            found.setdefault(row["id"], []).append(row)
    return found


def _served(row, version):
    """Whether an id's last row says CNIG served damaged bytes for this version (not asked again for it)."""
    return bool(row) and not row.get("sha256") and str(row.get("check", "")).startswith("damaged as served") \
        and row.get("version") == version


_ZERO_ROW = re.compile(r"^damaged(?: as served)?: its first \d+ bytes are zero$")  # adopt's or served_zeros' words


def _kept(row):
    """Whether a row is a kept row (`_record_kept`): whole, a held copy recorded under a version CNIG served damaged.
    Held like any whole row; spain-diff and status count it apart."""
    return bool(row) and bool(row.get("sha256")) and str(row.get("check") or "").startswith("kept: ")


def _own_version(row):
    """The version a whole row's bytes were recorded under: a kept row's `kept_version` (its `version` is the listed
    one they were kept for, never theirs), else its `version`. A kept row's `kept_version` and the old/ name its bytes
    are filed under follow it, and spain-restore looks a held copy up by it (for the running tool's rows, never kept
    rows, it is their version)."""
    return row.get("kept_version") if _kept(row) and row.get("kept_version") else row.get("version")


def _held_key(item_id, row):
    """(collection, (product, zone, sheet), release) of a held file, from its name (else its row's collection)."""
    n = spain_name(item_id + ".tif")
    if n is None:
        return row.get("collection"), None, None
    return n["collection"] or row.get("collection"), (n["product"], n["zone"], n["sheet"]), n["release"] or 0


def _version_parts(version):
    cnig, sep, size = str(version or "").partition(":")
    return (cnig, size) if sep else None


def _fits(size, mib):
    """Whether a file of `size` bytes fits a size text of `mib` MiB with two decimals (its rounding, +-0.005)."""
    return isinstance(size, int) and abs(size / SPAIN_MIB - mib) <= 0.005 + 1e-9


def spain_compare(area, log=None):
    """The current lists against the ledger (spain-diff): (report, ids by collection and category). A kept row of the
    listed version is "kept", not "same"; of another listed version "changed" like any held file. An id not held in
    the listed version with a copy (of any version) waiting in new/ for spain-check is "waiting" (the fetch does not ask
    it until spain-check has settled it; not "changed")."""
    current = spain_current(area, log)
    wanted, twins, _, best = spain_wanted(current["entries"])
    by_id = {entry["id"]: entry for entry in wanted}
    ledger = spain_ledger(area, log)
    held, _ = spain_held(area, ledger)
    waiting = spain_waiting(area, log)
    clashes = _clashes(set(by_id) | set(ledger))
    ids, cols = {}, {}

    def put(collection, category, item_id, entry=None):
        ids.setdefault(collection, {}).setdefault(category, []).append(item_id)
        c = cols.setdefault(collection, {"new": 0, "changed": 0, "superseded": 0, "gone": 0, "damaged": 0,
                                         "served": 0, "missing": 0, "same": 0, "kept": 0, "waiting": 0,
                                         "held_misfit": 0, "changed_by": {"id only": 0, "size only": 0, "both": 0},
                                         "fits_new": {"id only": 0, "size only": 0, "both": 0}, "mib_to_fetch": 0.0})
        c[category] += 1
        if entry is not None and category in ("new", "changed", "damaged", "missing"):
            c["mib_to_fetch"] = round(c["mib_to_fetch"] + entry["mib"], 2)
        return c

    for item_id, row in sorted(ledger.items()):
        collection, sheet, release = _held_key(item_id, row)
        if not collection:
            continue
        entry = by_id.get(item_id)
        if entry is not None and item_id in waiting and not (
                item_id in held and row.get("version") == spain_version(entry)):
            put(collection, "waiting", item_id)  # a copy waits in new/ for spain-check: not fetched until it settles
        elif not row.get("sha256"):
            if entry is not None and _served(row, spain_version(entry)):
                put(collection, "served", item_id)  # damaged as served: not asked again for this version
            else:
                put(collection, "damaged", item_id, entry)
        elif item_id not in held:
            put(collection, "missing", item_id, entry)  # recorded, file missing: not held
        elif entry is not None:
            if row.get("version") == spain_version(entry):
                if _kept(row):  # a held copy kept under the listed version (spain-restore): not fetched
                    put(collection, "kept", item_id)
                    continue
                c = put(collection, "same", item_id)
                if not _fits(row.get("size"), entry["mib"]):
                    c["held_misfit"] += 1
                    ids[collection].setdefault("held_misfit", []).append(item_id)
                continue
            old, new = _version_parts(row.get("version")), _version_parts(spain_version(entry))
            kind = "both" if old is None or (old[0] != new[0] and old[1] != new[1]) else \
                "id only" if old[0] != new[0] else "size only"
            c = put(collection, "changed", item_id, entry)
            c["changed_by"][kind] += 1
            c["fits_new"][kind] += _fits(row.get("size"), entry["mib"])
        elif sheet is not None and best.get(sheet, -1) > release:
            put(collection, "superseded", item_id)
        else:
            put(collection, "gone", item_id)
    for entry in wanted:
        if entry["id"] not in ledger:
            put(entry["parsed"]["collection"], "new", entry["id"], entry)
    releases = {}
    for (product, zone, sheet, release) in {(e["parsed"]["product"], e["parsed"]["zone"], e["parsed"]["sheet"],
                                             e["parsed"]["release"]) for e in current["entries"]}:
        releases.setdefault(product, {}).setdefault((zone, sheet), set()).add(release)
    sheets = {product: {"v1_only": sum(1 for r in found.values() if r == {1}),
                        "v2_only": sum(1 for r in found.values() if r == {2}),
                        "both": sum(1 for r in found.values() if {1, 2} <= r),
                        "no_release": sum(1 for r in found.values() if r == {None}),
                        "other": sum(1 for r in found.values() if r not in ({1}, {2}, {None}) and not {1, 2} <= r)}
              for product, found in sorted(releases.items())}
    not_wanted = {}
    for entry in current["not_wanted"]:
        not_wanted[entry["parsed"]["product"]] = not_wanted.get(entry["parsed"]["product"], 0) + 1
    report = {"made": now(), "lists": current["lists"], "taken": {f: t for f, t in current["taken"].items()
                                                                  if f in current["lists"].values()},
              "collections": dict(sorted(cols.items())), "sheets": sheets,
              "twins": [{"key": "%s-h%s %s V%s" % (k[0], k[1], k[2], k[3]), "ids": v} for k, v in sorted(
                  twins.items(), key=str)],
              "unreadable": sorted({e["name"] for e in current["unreadable"]}), "not_wanted": not_wanted,
              "zone_conflicts": sorted(current["zone_conflicts"]), "case_clashes": clashes,
              "mib_to_fetch": round(sum(c["mib_to_fetch"] for c in cols.values()), 2)}
    return report, ids


def spain_diff(args, scrub, log):
    area = _spain_area(args)
    report, ids = spain_compare(area, log)
    if not report["lists"]:
        log("no list kept in %s: run spain-lists first" % area, error=True)
        return EXIT_ERROR
    for product, file in sorted(report["lists"].items()):
        print("%s: lists/%s (taken %s)" % (product, file, report["taken"].get(file)))
    print("%-11s %6s %7s %10s %6s %7s %6s %7s %7s %6s %7s %6s %10s" % (
        "collection", "new", "changed", "superseded", "gone", "damaged", "served", "missing", "same", "kept", "waiting",
        "misfit", "MiB"))
    for collection, c in report["collections"].items():
        print("%-11s %6d %7d %10d %6d %7d %6d %7d %7d %6d %7d %6d %10.0f" % (
            collection, c["new"], c["changed"], c["superseded"], c["gone"], c["damaged"], c["served"], c["missing"],
            c["same"], c["kept"], c["waiting"], c["held_misfit"], c["mib_to_fetch"]))
        if c["changed"]:
            print("            changed: %s; their bytes fit the new size: %s" % (
                ", ".join("%s %d" % kv for kv in c["changed_by"].items()),
                ", ".join("%s %d" % kv for kv in c["fits_new"].items())))
    for product, s in report["sheets"].items():
        print("%s sheets: V1 only %d, V2 only %d, both %d, without a release %d%s" % (
            product, s["v1_only"], s["v2_only"], s["both"], s["no_release"],
            ", other %d" % s["other"] if s["other"] else ""))
    print("not wanted (no zone): %s" % (", ".join("%s %d" % kv for kv in sorted(report["not_wanted"].items()))
                                        or "none"))
    for label, found in (("twins", ["%s: %s" % (t["key"], ", ".join(t["ids"])) for t in report["twins"]]),
                         ("names the rule cannot read", report["unreadable"]),
                         ("addresses naming another zone", report["zone_conflicts"]),
                         ("ids differing only by case", [", ".join(c) for c in report["case_clashes"]])):
        print("%s: %d%s" % (label, len(found), "".join("\n  " + line for line in found[:20])
                            + ("\n  ..." if len(found) > 20 else "")))
    print("served: damaged as served (not asked again for this version); missing: recorded, file missing; kept: a "
          "held copy kept under the listed version, its served copy damaged (spain-restore; not fetched); waiting: "
          "a copy waiting in new/ for spain-check (not fetched until spain-check has settled it); misfit: held and "
          "the same, its bytes not fitting the size text")
    print("to fetch (new, changed, damaged, missing): %.0f MiB by the lists' sizes" % report["mib_to_fetch"])
    diff = os.path.join(area, "diff.json")
    _guard(area, diff, diff + ".part")  # written only below the area's own folder
    _write_json(diff, report)
    if args.json:
        _write_json(args.json, dict(report, ids=ids))
    return EXIT_OK


def _spain_row(entry):
    n = entry["parsed"]
    return {"collection": n["collection"], "id": entry["id"], "folder": n["folder"], "version": spain_version(entry),
            "size": None, "url": entry["url"], "sheet": n["sheet"], "release": n["release"],
            "cnig_id": entry["cnig_id"], "list_mib": entry["mib"], "list": entry["list"]}


def spain_plan(args, scrub, log):
    area = _spain_area(args)

    def run():
        current = spain_current(area, log)
        if not current["lists"]:
            log("no list kept in %s: run spain-lists first" % area, error=True)
            return EXIT_ERROR
        wanted, twins, _, best = spain_wanted(current["entries"])
        ledger = spain_ledger(area, log)
        clashes = _clashes({entry["id"] for entry in wanted} | set(ledger))
        if clashes:  # no flag overrides it: the user decides what to do
            log("ids that differ only by case would share one path (the lists' or the ledger's): %s; the manifest is "
                "not written" % "; ".join(", ".join(c) for c in clashes[:5]), error=True)
            return EXIT_ERROR
        held_now, missing = spain_held(area, ledger)
        path = os.path.join(area, "manifest.jsonl")
        before = {row["id"]: row for row in _read_jsonl(path, log) if isinstance(row, dict)
                  and isinstance(row.get("id"), str)}
        rows = [_spain_row(entry) for entry in sorted(wanted, key=lambda e: (e["parsed"]["collection"],
                                                                             e["parsed"]["folder"], e["id"]))]
        listed = {row["id"] for row in rows}
        gone, superseded = [], 0
        for item_id, held in sorted(held_now.items()):
            collection, sheet, release = _held_key(item_id, held)
            if item_id in listed or not collection:
                continue
            if sheet is not None and best.get(sheet, -1) > release:
                superseded += 1
                continue
            gone.append(item_id)
            n = spain_name(item_id + ".tif")
            parts = str(held.get("path", "")).split("/")
            row = dict(before.get(item_id) or {
                "collection": collection, "id": item_id,
                "folder": parts[1] if len(parts) == 3 else (n or {}).get("folder"), "url": None,
                "sheet": (n or {}).get("sheet"), "release": (n or {}).get("release"), "cnig_id": None,
                "list_mib": None, "list": None})
            row.update(version=held.get("version"), size=None,
                       gone=current["lists"].get(n["product"]) if n else None)
            rows.append(row)
        if len(gone) > args.allow_gone:
            log("%d held files are no longer listed (%s%s): a list cut short? Read spain-diff; to write the manifest "
                "anyway (they stay in it, marked gone): --allow-gone %d" % (
                    len(gone), ", ".join(gone[:5]), ", ..." if len(gone) > 5 else "", len(gone)), error=True)
            return EXIT_ERROR
        text = "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows)
        if os.path.exists(path):
            with open(path, encoding="utf-8") as f:
                if f.read() == text:
                    log("manifest unchanged: %d files; recorded, file missing (not held): %d" % (
                        len(rows), len(missing)))
                    return EXIT_OK
            copy = os.path.join(area, "manifest.%s.jsonl" % _compact(now()))
            _guard(area, copy)
            shutil.copyfile(path, copy)
        _guard(area, path + ".part", path)  # before the .part is opened
        with open(path + ".part", "w", encoding="utf-8") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.replace(path + ".part", path)
        counts = {}
        for row in rows:
            counts[row["collection"]] = counts.get(row["collection"], 0) + 1
        log("manifest: %d files (%s); %d held files no longer listed, kept as gone; %d held files superseded by a "
            "higher release; %d twins (both kept); %d names the rule cannot read; %d addresses naming another zone "
            "(spain-diff names them); recorded, file missing (not held): %d" % (
                len(rows), ", ".join("%s %d" % kv for kv in sorted(counts.items())), len(gone), superseded,
                len(twins), len(current["unreadable"]), len(current["zone_conflicts"]), len(missing)))
        return EXIT_OK
    return _locked_run(area, log, run, args.no_lock)


class SpainRun(Run):
    """Spain's run state: an item is done (nothing left to ask for it) when it is held in the manifest's version
    (its last ledger row whole, of that version, and its file at its path: the ledger alone never holds a file; a
    kept row of spain-restore so too, also with --retry-served, which asks only "damaged as served" ids), when a copy
    of it (of any version: a promote or keep begun and not finished included) waits in new/ for spain-check (also with
    --retry-served; "waiting for spain-check", whatever the manifest names now), or when its last row says CNIG
    served damaged bytes for that version; a done row is format 2's (sha256, ETag, Last-Modified, check "fetched")."""

    def __init__(self, job, log):
        super().__init__(job, log)
        _repair(os.path.join(job.area, "incoming.jsonl"))  # a line cut by a kill closed before the first row
        job.ledger = spain_ledger(job.area, log)
        held, missing = spain_held(job.area, job.ledger)
        waiting = spain_waiting(job.area, log)
        self.done, wanted = {}, {item["id"] for item in job.items}
        job.served, job.waiting = [], []
        for item in job.items:
            row = job.ledger.get(item["id"])
            if item["id"] in held and row.get("version") == item["version"]:
                self.done[item["id"]] = row
            elif item["id"] in waiting:  # check first: a copy of it waits for spain-check, of any version (F1)
                self.done[item["id"]] = {"id": item["id"], "size": waiting[item["id"]][-1].get("size"),
                                         "waiting": [row["path"] for row in waiting[item["id"]]]}  # in memory only
                job.waiting.append(item["id"])
            elif _served(row, item["version"]):
                job.served.append(item["id"])
                if not job.retry_served:  # --retry-served asks again
                    self.done[item["id"]] = row
        job.missing = [item_id for item_id in missing if item_id in wanted and item_id not in job.waiting]

    def record_done(self, item, size, sha, retried=False):
        meta = self.job.meta or {}
        row = {"id": item["id"], "collection": item["collection"], "path": item["path"], "sha256": sha, "size": size,
               "version": item["version"], "etag": meta.get("etag"), "last_modified": meta.get("last_modified"),
               "fetched": now(), "check": "fetched"}
        if retried:
            row["retried"] = True
        _append_jsonl(os.path.join(self.job.area, "done.jsonl"), row)
        self.done[item["id"]] = self.job.ledger[item["id"]] = row

    def save(self, current=None):
        status = os.path.join(self.job.area, "status.json")
        _guard(self.job.area, status, status + ".part")  # written only below the area's own folder
        super().save(current)


class SpainJob(Job):
    """The manifest's files from CNIG's file server: plain GETs, a Content-Length required, ETag and Last-Modified
    kept. A file at an item's path is trusted only through its row: just before the item is asked it is hashed. When
    its sha256 is the sha256 of the id's whole last row (a held whole copy, of another version) it stays where it is
    and the new version is fetched beside it into new/ (`into`), where it waits for spain-check (check first, the
    user's S24: an incoming row, no done row); any other file there is moved to old/ as `<id>.unrecorded.tif` (no
    bytes are filed under a version that does not describe them) and the new file takes the path. A file found on
    disk is never recorded."""

    need_length = True

    def __init__(self, area, items, log, retry_served=False):
        super().__init__(area, items, TIFF_MAGIC)
        self.log, self.ledger, self.meta, self.missing, self.served = log, {}, {}, [], []
        self.served_now, self.retry_served, self.troubles = 0, retry_served, []
        self.waiting, self.waiting_now, self.routes = [], 0, {}  # routes: id -> its new/ name, while it is asked

    def new_run(self, log):
        return SpainRun(self, log)

    def trouble(self, item_id, error):
        """A path the guard refuses (or a move that fails) is that file's error: noted for the exit code until the
        file is fetched in a later attempt of the run, and a BadFile for the fetch loop (failed.jsonl, the next
        item)."""
        self.troubles.append((item_id, "%s: %s: %s" % (item_id, type(error).__name__, error)))
        return BadFile("%s: %s" % (type(error).__name__, error))

    def queue(self, run, args, log):
        paths = {item["path"] for item in self.items}
        for root, dirs, files in os.walk(self.area):
            rel_root = os.path.relpath(root, self.area).replace(os.sep, "/")
            if rel_root in ("old", "lists"):
                dirs[:] = []
                continue
            waits = rel_root == "new" or rel_root.startswith("new/")  # only the fetch writes there: a .part is a kill's
            for name in files:
                rel = name if rel_root == "." else rel_root + "/" + name
                if rel.endswith(".tif.part") if waits else (rel.endswith(".part") and rel[:-5] in paths):
                    try:
                        _guard(self.area, os.path.join(root, name))
                    except Unsafe as error:  # not touched
                        self.trouble(rel, error)
                        log("%s: not removed (%s)" % (rel, error), error=True)
                        continue
                    _remove(os.path.join(root, name))  # left by a kill: fetched again
        if self.missing:
            log("recorded, file missing (not held, fetched again): %d (%s%s)" % (
                len(self.missing), ", ".join(self.missing[:5]), ", ..." if len(self.missing) > 5 else ""))
        if self.served:
            log("damaged as served (%s): %d" % (
                "asked again: --retry-served" if self.retry_served else
                "not asked again until the manifest names another version", len(self.served)))
        if self.waiting:  # a copy of them waits in new/ (or a promote or keep stopped): not asked until spain-check
            log("waiting for spain-check (a copy in new/; not asked until spain-check settles it): %d (%s%s)" % (
                len(self.waiting), ", ".join(self.waiting[:5]), ", ..." if len(self.waiting) > 5 else ""))
        seen, fresh, again = set(), [], []
        for item in self.items:
            if item["id"] in run.done or item["id"] in seen:
                continue
            seen.add(item["id"])
            (again if item["id"] in run.failed_before else fresh).append(item)
        pending = fresh + again
        return deque(pending[:args.limit] if args.limit is not None else pending)

    def address(self, http, item, pending):
        """The item's address, after its path is settled: a held whole copy there (hashed: the sha256 of the id's
        whole last row) stays and the new version goes to new/ (`routes`; check first, S24), any other file there is
        moved to old/ as unrecorded. Every path guarded before anything is made or opened: download() writes the
        .part, place() renames it."""
        path = os.path.join(self.area, *item["path"].split("/"))
        self.routes.pop(item["id"], None)
        try:
            _guard(self.area, path, path + ".part", os.path.dirname(path))
            if os.path.lexists(path + ".part"):  # left by an attempt whose rename failed (a file held open)
                os.remove(path + ".part")
            if os.path.lexists(path):
                row = self.ledger.get(item["id"]) or {}
                if row.get("sha256") and os.path.isfile(path) and _sha256(path) == row["sha256"]:
                    rel = _free_name(self.area, "new/%s.%s" % (item["path"][:-4], _version_tag(item["version"])))
                    beside = os.path.join(self.area, *rel.split("/"))
                    _guard(self.area, beside, beside + ".part", os.path.dirname(beside))
                    if os.path.lexists(beside + ".part"):  # an earlier attempt's, whose rename failed
                        os.remove(beside + ".part")
                    self.routes[item["id"]] = rel
                else:  # bytes no whole row describes: never filed under a version's name
                    _aside(self.area, item["path"], None, "unrecorded", self.log)
        except (Unsafe, OSError) as error:
            raise self.trouble(item["id"], error) from None
        return item["url"]

    def into(self, item, path):
        rel = self.routes.get(item["id"])
        return path if rel is None else os.path.join(self.area, *rel.split("/"))

    def place(self, run, item, path, size, sha):
        """The fetched file put at its path and recorded; when its sha256 is the was_sha256 of the id's last
        damaged row (the server gives the same damaged bytes), a "damaged as served" row instead, the copy not
        kept twice; with --retry-served a served id's file is recorded whatever its sha256 ("retried"). A copy
        fetched beside a held whole copy is renamed to its name in new/ and recorded in incoming.jsonl, "waiting":
        done.jsonl gets no row, so the held copy and its row stay as they are until spain-check has decoded the new
        one."""
        try:
            if item["id"] in self.routes:
                self._wait(run, item, size, sha)
            else:
                self._place(run, item, path, size, sha)
        except Unsafe as error:
            raise self.trouble(item["id"], error) from None

    def _wait(self, run, item, size, sha):
        rel = self.routes[item["id"]]
        beside = os.path.join(self.area, *rel.split("/"))
        try:
            _move(self.area, beside + ".part", beside)
        except OSError as error:  # the rename itself (a file held open): this file's failure, not the run's end
            raise self.trouble(item["id"], error) from None
        meta = self.meta or {}
        row = {"id": item["id"], "collection": item["collection"], "path": rel, "target": item["path"], "sha256": sha,
               "size": size, "version": item["version"], "etag": meta.get("etag"),
               "last_modified": meta.get("last_modified"), "fetched": now(), "state": "waiting"}
        _append_jsonl(os.path.join(self.area, "incoming.jsonl"), row)
        run.done[item["id"]] = row
        self.waiting_now += 1
        self.troubles = [t for t in self.troubles if t[0] != item["id"]]  # fetched in a later attempt
        self.log(item["id"], ": waits as %s for its check (spain-check); the held copy and its row stay as they are"
                 % rel)

    def _place(self, run, item, path, size, sha):
        row = self.ledger.get(item["id"]) or {}
        retried = self.retry_served and _served(row, item["version"])
        if not retried and not row.get("sha256") and row.get("was_sha256") and row["was_sha256"] == sha:
            _guard(self.area, path + ".part")
            _remove(path + ".part")
            why = re.sub(r"^damaged(?: as served)?: ?", "", str(row.get("check") or "")) or "damaged"
            meta = self.meta or {}
            new = {"id": item["id"], "collection": item["collection"], "path": item["path"], "sha256": None,
                   "was_sha256": sha, "size": size, "version": item["version"], "etag": meta.get("etag"),
                   "last_modified": meta.get("last_modified"), "fetched": now(),
                   "check": "damaged as served: %s" % why}
            _append_jsonl(os.path.join(self.area, "done.jsonl"), new)
            run.done[item["id"]] = self.ledger[item["id"]] = new
            self.served_now += 1
            self.troubles = [t for t in self.troubles if t[0] != item["id"]]  # settled in a later attempt
            self.log(item["id"], ": the server gave the same damaged bytes again (damaged as served: %s); not kept, "
                     "not asked again until the manifest names another version" % why, error=True)
            return
        try:
            _move(self.area, path + ".part", path)
        except OSError as error:  # the rename itself (a file held open): this file's failure, not the run's end
            raise self.trouble(item["id"], error) from None
        run.record_done(item, size, sha, retried)
        self.troubles = [t for t in self.troubles if t[0] != item["id"]]  # fetched in a later attempt

    def served_zeros(self, run, item, error):
        """A file served with its first 8 bytes zero and a Content-Length when the id's last row says the same of an
        earlier copy (the user's download held 792 such files; CNIG's own damage, my reading): a "damaged as served"
        row (sha256 and was_sha256 null, size the Content-Length), nothing written and the body not read on; the id
        is not asked again for this version unless --retry-served. Any other id served so, or an answer without a
        Content-Length, is a failed file, and a recorded one neither adds to nor ends the failures in a row: a page
        stops the run at five, an outage serving zeros only where it meets other ids (known ids it records, until
        --retry-served asks them again)."""
        row = self.ledger.get(item["id"]) or {}
        if error.length is None or row.get("sha256") or not _ZERO_ROW.search(str(row.get("check") or "")):
            return False
        meta = self.meta or {}
        new = {"id": item["id"], "collection": item["collection"], "path": item["path"], "sha256": None,
               "was_sha256": None, "size": error.length, "version": item["version"], "etag": meta.get("etag"),
               "last_modified": meta.get("last_modified"), "fetched": now(),
               "check": "damaged as served: its first 8 bytes are zero"}
        _append_jsonl(os.path.join(self.area, "done.jsonl"), new)
        run.done[item["id"]] = self.ledger[item["id"]] = new
        self.served_now += 1
        self.troubles = [t for t in self.troubles if t[0] != item["id"]]  # settled in a later attempt
        self.log(item["id"], ": served with its first 8 bytes zero, as its earlier copy (damaged as served); not "
                 "kept, not asked again until the manifest names another version", error=True)
        return True


def _spain_items(area, log):
    """(items to fetch, ids that cannot be fetched) of the manifest; None without one. A row marked gone (or without
    an address) is no item: CNIG no longer lists it."""
    path = os.path.join(area, "manifest.jsonl")
    if not os.path.exists(path):
        return None
    items, unfetchable, seen = [], [], set()
    for row in _read_jsonl(path, log):
        if not isinstance(row, dict) or row.get("id") in seen:
            continue
        if not SAFE_ID.fullmatch(str(row.get("id"))) or not re.fullmatch(r"[0-9]{3}", str(row.get("folder"))) \
                or not _SPAIN_COLLECTION.fullmatch(str(row.get("collection"))):
            log("a manifest row that cannot name a file, left out: %r" % str(row.get("id"))[:80], error=True)
            continue
        seen.add(row["id"])
        if row.get("gone") or not row.get("url"):
            unfetchable.append(row)
            continue
        items.append({"id": row["id"], "group": row["collection"], "collection": row["collection"],
                      "path": "%s/%s/%s.tif" % (row["collection"], row["folder"], row["id"]), "size": None,
                      "url": row["url"], "version": row.get("version")})
    return items, unfetchable


def spain_fetch(args, scrub, log):
    area = _spain_area(args)

    def run():
        found = _spain_items(area, log)
        if found is None:
            log("no manifest in %s: run spain-plan first" % area, error=True)
            return EXIT_ERROR
        items, unfetchable = found
        held, _ = spain_held(area, spain_ledger(area, log))
        lost = [row["id"] for row in unfetchable if row["id"] not in held]
        if lost:
            log("%d files no longer listed are not held whole and cannot be fetched: %s%s" % (
                len(lost), ", ".join(lost[:5]), ", ..." if len(lost) > 5 else ""), error=True)
        job = SpainJob(area, items, log, args.retry_served)
        code = fetch_run(job, args, Http(scrub, SPAIN_HEADERS, SPAIN_FILE_HOSTS, cookies=False), log)
        if job.waiting_now:
            log("%d new copies of held files wait in new/ for their check: spain-check with an inventory that covers "
                "new/ puts each whole one in its held file's place" % job.waiting_now)
        if job.troubles:
            log("%d paths refused by the guard or moves that failed (each that file's error):%s" % (
                len(job.troubles), "".join("\n  " + text for _, text in job.troubles[:20])), error=True)
            return code or EXIT_ERROR
        return code
    return _locked_run(area, log, run, args.no_lock)


class BadInventory(Exception):
    """An inventory the readers refuse whole (a line of the first build, without "v": 2)."""


def _inventory(path, log):
    """{name: its last line} of an inventory (format 1, version 2). An "unread" line is no line: it drops what an
    earlier line of its name said (its bytes could not be read: nothing is known of them now). BadInventory when any
    line lacks "v": 2."""
    lines = {}
    for number, row in enumerate(_read_jsonl(path, log), 1):
        if not isinstance(row, dict):
            continue
        if row.get("v") != 2:
            raise BadInventory("line %d of the inventory has no \"v\": 2 (written by the first build of "
                               "raster_inventory.py): the whole inventory is refused; scan again" % number)
        if not isinstance(row.get("name"), str):
            continue
        if row.get("magic") == "unread":
            lines.pop(row["name"], None)
        else:
            lines[row["name"]] = row
    return lines


def _sha_ok(sha):
    return isinstance(sha, str) and re.fullmatch(r"[0-9a-f]{64}", sha) is not None


def _inventory_problem(line, take_sparse=False, take_messages=False):
    """(reason, why) of an inventory line spain-adopt does not take, or None. reason: one of "zeros", "not a TIFF",
    "not decoded", "failed", "sparse" (unless take_sparse), "open messages" (unless take_messages); why: its words
    for a damaged row."""
    blocks = line.get("blocks") or {}
    if line.get("magic") == "zeros":
        return "zeros", "its first 16 bytes are zero"
    if line.get("magic") not in ("tiff", "bigtiff"):
        return "not a TIFF", "not a TIFF (its first bytes: %s)" % line.get("magic")
    if not _sha_ok(line.get("sha256")):
        return "not decoded", "no sha256 in its inventory line"
    if line.get("decode") == "failed":
        parts = ["%s %s" % (blocks[k], label) for k, label in (("failed", "blocks do not decode"),
                                                                ("checksum", "blocks fail their checksum"))
                 if isinstance(blocks.get(k), int) and blocks[k] > 0]
        error = str(line.get("error") or "").splitlines()[0][:200] if line.get("error") else ""
        return "failed", "decode failed (%s)" % ("; ".join(parts + ([error] if error else [])) or "no reason given")
    if line.get("decode") == "sparse":
        if not take_sparse:
            return "sparse", "%s blocks sparse (the file gives no bytes for them)" % blocks.get("sparse")
    elif line.get("decode") != "ok":
        return "not decoded", "not decoded (%s)" % line.get("decode")
    if line.get("open_messages") and not take_messages:
        return "open messages", "GDAL's messages on opening it: %s" % "; ".join(
            str(m)[:120] for m in line["open_messages"][:2])
    return None


def _adopted_entry(given, size):
    """The list entry an adopted file is recorded under, of the entries of its id in the lists given to spain-adopt
    (oldest first, by when each was answered): the newest whose size text its bytes fit (a list answered after the file was fetched may have
    caught up with it: then the file is that list's version), else the oldest (the list it was most likely fetched
    from, so that a size text changed since shows in spain-diff as "changed" and the file is fetched again)."""
    fitting = [entry for entry in given if _fits(size, entry["mib"])]
    return fitting[-1] if fitting else given[0]


def _gone_from(src, line):
    """Why the file at `src` is no longer the one its inventory line describes ("missing under --from", "changed
    since the inventory": its size, or its time by 2 s or more), or None."""
    try:
        st = os.stat(src)
    except OSError:
        return "missing under --from"
    when = _epoch(line.get("mtime"))
    if st.st_size != line.get("bytes") or when is None or abs(st.st_mtime - when) >= 2:
        return "changed since the inventory"
    return None


def _verified(line):
    blocks = line.get("blocks") or {}
    return isinstance(blocks.get("total"), int) and blocks.get("checked") == blocks["total"]


def spain_adopt(args, scrub, log):
    """Takes the files of an earlier fetch into the area by hard links (see the docstring); without --link a report
    of what it would do, writing nothing."""
    area, source = _spain_area(args), os.path.abspath(args.source)
    if not os.path.isdir(source) or not os.path.isfile(args.inventory):
        log("--from must be a folder and --inventory a file", error=True)
        return EXIT_ERROR
    if _below(area, source) or _below(source, area):  # by identity: \\?\ spellings, 8.3 names, case, junctions
        log("the area (%s) and --from must not lie one inside the other" % area, error=True)
        return EXIT_ERROR
    taken = {}  # a kept list's file: (when it was answered, its row in lists.jsonl): the order of several lists
    for index, row in enumerate(_spain_list_rows(area, log)):
        taken[row["file"]] = (row["taken"], index)
    loaded = []
    for number, given in enumerate(args.lists, 1):
        kept = os.path.join(area, "lists", os.path.basename(given))
        path = given if os.path.isfile(given) else kept
        try:
            with open(path, "rb") as f:
                data = f.read(SPAIN_LIST_CAP + 1)
            if len(data) > SPAIN_LIST_CAP:
                raise BadList("larger than %d MB" % (SPAIN_LIST_CAP >> 20))
            found = spain_parse_list(data)
        except (OSError, BadList) as error:  # the list named by its number: a user's list file may bear the id
            log("--list %d of %d: %s" % (number, len(args.lists), error if isinstance(error, BadList) else
                                         type(error).__name__), error=True)
            return EXIT_ERROR
        loaded.append((taken.get(os.path.basename(given)) if _same(path, kept) else None, number, found))
    if len(loaded) > 1:  # oldest first by when each was answered, whatever the order on the command line
        unkept = [str(number) for key, number, _ in loaded if key is None]
        if unkept:
            log("--list %s: not a list kept in the area (lists.jsonl), so when it was answered is not known; several "
                "lists are taken in that order: keep it first (spain-lists --import FILE --taken TIME)"
                % ", ".join(unkept), error=True)
            return EXIT_ERROR
        loaded.sort(key=lambda item: item[0])
        log("the lists, oldest first: %s" % ", ".join("--list %d" % number for _, number, _ in loaded))
    entries, named = {}, {}  # named: every given list's entry of an id, oldest list first
    for _, _, found in loaded:
        for entry in found:  # a later list wins for the name; the version: _adopted_entry
            if entry["id"]:
                entries[entry["id"]] = entry
                named.setdefault(entry["id"], []).append(entry)
    lower = {item_id.lower(): item_id for item_id in entries}

    def work():
        if args.link:  # a line cut by a kill closed first: no row glued to it
            _repair(os.path.join(area, "done.jsonl"))
        ledger, inventory = spain_ledger(area, log), _inventory(args.inventory, log)
        held, recorded_missing = spain_held(area, ledger)
        if args.link and os.stat(source).st_dev != os.stat(area).st_dev:
            log("--from and the area are on two volumes: a hard link cannot cross them, and nothing is copied",
                error=True)
            return EXIT_ERROR
        counts, reasons, matched, others, unverified, copies = {}, {}, set(), 0, [], {}
        by_list = {"fits the newest list": 0, "fits an older list": 0, "fits no list": 0}  # whose version a file took
        pending, unsafe = {}, []  # pending: {id: its first damaged row}, written after every copy was looked at
        waiting = set()  # ids with a copy only a flag takes (sparse, open messages): no damaged row bars that run
        other_ids = []  # taken files whose bytes fit two lists' size texts under different CNIG ids
        for name, line in sorted(inventory.items()):
            base = name.rsplit("/", 1)[-1]
            stem = _SPAIN_FILE.fullmatch(base)
            if stem is None:
                others += 1  # never named: an inventory may list files that are no rasters
                continue
            item_id = stem["stem"] if stem["stem"] in entries else lower.get(stem["stem"].lower())
            why, problem = None, None
            n = spain_name(entries[item_id]["name"]) if item_id else None
            if item_id is not None:
                matched.add(item_id)
                copies[item_id] = copies.get(item_id, 0) + 1
            sha = line.get("sha256")
            if item_id is None:
                why = "not in a list"
            elif n is None:
                why = "a name the rule cannot read"
            elif n["collection"] is None:
                why = "not wanted (no zone)"
            elif item_id in held:
                why = "held already"
            elif item_id in recorded_missing:  # spain-fetch fetches it: its row may stand for bytes found damaged
                why = "recorded, file missing"
            elif item_id in ledger:  # its file was found damaged: spain-fetch replaces it, adopt never again
                why = "damaged in the ledger"
            else:
                problem = _inventory_problem(line, args.take_sparse, args.take_messages)
                if problem is not None:
                    why = problem[0]
            if why is not None and problem is not None and problem[0] in ("failed", "zeros") \
                    and item_id not in pending:  # sparse, messages: no row, only counted (a later flag takes them,
                # else the fetch asks for them); the row waits until every copy of the id was looked at
                pending[item_id] = {
                    "id": item_id, "collection": n["collection"], "path": "%s/%s/%s.tif" % (
                        n["collection"], n["folder"], item_id), "sha256": None,
                    "was_sha256": sha if _sha_ok(sha) else None, "size": line.get("bytes"),
                    "version": spain_version(_adopted_entry(named[item_id], line.get("bytes"))), "etag": None,
                    "last_modified": None, "fetched": line.get("mtime"), "check": "damaged: %s" % problem[1],
                    "adopted": False}
            src = os.path.join(source, *name.split("/"))
            if problem is not None and problem[0] in ("sparse", "open messages") and _gone_from(src, line) is None:
                waiting.add(item_id)  # a copy a flag could take: still there as the inventory saw it
            if why is None:
                rel = "%s/%s/%s.tif" % (n["collection"], n["folder"], item_id)
                target = os.path.join(area, *rel.split("/"))
                try:  # always, the target there or not: a junction inside the area must not lead to --from
                    _guard(area, target)
                    safe = True
                except Unsafe as error:
                    safe = False
                    unsafe.append("%s: %s" % (item_id, error))
                if not safe:
                    why = "its path in the area leads outside the area"
                else:
                    why = _gone_from(src, line)
                if why is None and os.path.lexists(target) and not _same(target, src):
                    why = "another file at its path in the area"
            if why is not None:
                reasons.setdefault(why, []).append(base)
                continue
            counts[n["collection"]] = counts.get(n["collection"], 0) + 1
            held[item_id] = None  # a second line of the id: held already
            if not _verified(line):
                unverified.append(base)
            chosen = _adopted_entry(named[item_id], line["bytes"])
            by_list["fits the newest list" if _fits(line["bytes"], named[item_id][-1]["mib"]) else
                    "fits an older list" if _fits(line["bytes"], chosen["mib"]) else "fits no list"] += 1
            if len({e["cnig_id"] for e in named[item_id] if _fits(line["bytes"], e["mib"])}) > 1:
                other_ids.append(base)  # recorded under the newest: an issue that kept its size text never shows
            if not args.link:
                continue
            if not os.path.lexists(target):  # else the same file: a link made, then a kill before its row
                os.makedirs(os.path.dirname(target), exist_ok=True)
                try:
                    os.link(src, target)
                except OSError as error:
                    log("a hard link failed (%s, errno %s): the area and --from must be on one volume whose filesystem "
                        "has hard links; nothing is copied. Stopping." % (type(error).__name__, error.errno),
                        error=True)
                    return EXIT_ERROR
            blocks = line.get("blocks") or {}
            row = {"id": item_id, "collection": n["collection"], "path": rel, "sha256": sha, "size": line["bytes"],
                   "version": spain_version(chosen), "etag": None, "last_modified": None,
                   "fetched": line.get("mtime"), "check": "decoded", "adopted": True,
                   "list_fit": _fits(line["bytes"], chosen["mib"]),
                   "blocks_sparse": blocks.get("sparse"), "verified": _verified(line)}
            _append_jsonl(os.path.join(area, "done.jsonl"), row)
            ledger[item_id] = held[item_id] = row
        marked = 0
        for item_id, row in sorted(pending.items()):
            if item_id in held or item_id in waiting:  # another copy of the id was taken, or waits for a flag: no
                continue                               # damaged row (it would bar the copy from a later run)
            marked += 1
            if args.link:  # the fetch then knows the bytes it must not accept again; no file moved or linked
                _append_jsonl(os.path.join(area, "done.jsonl"), row)
                ledger[item_id] = row
        missing = {}
        for item_id, entry in entries.items():
            n = spain_name(entry["name"])
            if item_id not in matched and n is not None and n["collection"] is not None:
                missing.setdefault(n["collection"], []).append(item_id)
        verb = "taken" if args.link else "would take"
        log("%s %d files: %s" % (verb, sum(counts.values()), ", ".join("%s %d" % kv for kv in sorted(counts.items()))
                                 or "none"))
        if counts:
            log("of them, by the lists' size texts: %s (an older list's version: spain-diff shows it as changed; no "
                "list's: the oldest list's version)" % ", ".join("%s %d" % kv for kv in by_list.items()))
        if other_ids:
            log("of them, fitting the size texts of lists that give different CNIG ids: %d, recorded under the newest "
                "(an issue under a new id that kept the size text cannot be told from the lists) (%s%s)"
                % (len(other_ids), ", ".join(other_ids[:20]), ", ..." if len(other_ids) > 20 else ""))
        if unverified:
            log("of them, no checksum: not verified: %d (%s%s)" % (len(unverified), ", ".join(unverified[:20]),
                                                                    ", ..." if len(unverified) > 20 else ""))
        for why, names in sorted(reasons.items()):
            log("not taken, %s: %d%s" % (why, len(names), " (" + ", ".join(names[:20]) + (", ..." if len(names) > 20
                                                                                       else "") + ")"))
        if marked:
            log("%s damaged in the ledger (failed or zeros: the fetch will not accept those bytes again): %d" % (
                "marked" if args.link else "would mark", marked))
        many = sorted(item_id for item_id, k in copies.items() if k > 1)
        if many:
            log("ids with more than one copy in the inventory: %d (%s%s)" % (len(many), ", ".join(many[:5]),
                                                                           ", ..." if len(many) > 5 else ""))
        if others:
            log("inventory lines of other files (no .tif): %d" % others)
        for collection, found in sorted(missing.items()):
            log("listed, no inventory line: %s %d (%s%s)" % (collection, len(found), ", ".join(found[:5]),
                                                            ", ..." if len(found) > 5 else ""))
        if unsafe:
            log("%d files' paths in the area lead outside it (a junction or link inside the area?): nothing done for "
                "them:%s" % (len(unsafe), "".join("\n  " + u for u in unsafe[:20])), error=True)
            return EXIT_ERROR
        return EXIT_OK
    if args.link:
        return _locked_run(area, log, work, args.no_lock)
    return work()


# What raster_inventory writes after "header:" when a TIFF's own header or directory is damaged (GDAL 3.12.2, scanned
# in memory and from disk, 2026-12-08): GDAL's "'<name>' not recognized as being in a supported file format." (an IFD
# offset of 0; the one real case's line), libtiff's "<Function>:<message>" ("TIFFReadDirectory:Failed to read
# directory at offset N" for a zeroed, cut, random or misplaced IFD, "TIFFReadDirectory:Cannot handle zero number of
# tiles", "TIFFFetchNormalTag:Incompatible type for ...", "_TIFFVSetField:<name>: Bad value 0 for ...") and GTiff's
# "Cannot open TIFF file with SampleFormat=... and BitsPerSample=...", and "missing codec of code 0" (TIFF has no
# compression 0: a zeroed compression tag, the file's own damage; the code review's H1).
_UNREADABLE = re.compile(r"not recognized as being in a supported file format|(?:^|: )_?TIFF[A-Za-z]+:|"
                         r"Cannot open TIFF file with |missing codec of code 0(?![0-9])")
# The environment's words, never the file's (checked first): a file gone or held open while it was scanned (from
# disk; GDAL's "used by other process" too), no permission, memory (Python's or GDAL's), an I/O error. "Cannot open
# TIFF file due to missing codec of code N" for N other than 0 (a GDAL built without it) and a CRS call's error match
# neither list: no verdict either.
_NOT_THE_FILES = re.compile(r"no such file|permission denied|access is denied|being used by another process|"
                            r"used by other process|out of memory|outofmemory|cannot allocate|failed to allocate|"
                            r"memory allocation|i/o error|input/output error|too many open files", re.I)


def _check_damage(line, served):
    """Why spain-check finds the bytes of an inventory line damaged, or None: their first 16 bytes zero or a failed
    decode (`_inventory_problem`'s words), and for bytes as CNIG served them (`served`) also a header that cannot be
    read for the file's own sake (decode "skipped", no header, the error "header: ..." matching `_UNREADABLE`, GDAL's
    or libtiff's words, a compression of 0, and none of `_NOT_THE_FILES`): "header unreadable". A "header:" error of
    the environment (a file gone or held open while scanned, GDAL out of memory, a missing codec other than 0, a CRS
    call) and any other "skipped" is no verdict."""
    if line.get("magic") == "zeros" or line.get("decode") == "failed":
        return (_inventory_problem(line) or ("failed", "decode failed"))[1]
    error = str(line.get("error") or "")
    if served and line.get("decode") == "skipped" and line.get("header") is None and error.startswith("header:") \
            and _UNREADABLE.search(error) and not _NOT_THE_FILES.search(error):
        return "header unreadable"
    return None


def spain_check(args, scrub, log):
    """Marks held rows decoded or damaged from an inventory of the area (see the docstring). Damage found in a file
    whose row is "fetched" (its bytes as CNIG sent them, hashed from the stream) is "damaged as served" at once (S25):
    the fetch does not ask it again for that version, --retry-served does. A row that is "decoded" (checked whole
    before), adopted or kept gets "damaged": bytes that changed their verdict since are not shown to be the server's.
    Then the copies waiting in new/ (`_check_waiting`, S24): a whole one takes its held file's place, a damaged one
    leaves the held copy kept."""
    area = _spain_area(args)
    if not os.path.isfile(args.inventory):
        log("--inventory must be a file", error=True)
        return EXIT_ERROR

    def run():
        for name in ("done.jsonl", "incoming.jsonl"):  # a line cut by a kill closed first: no row glued to it
            _repair(os.path.join(area, name))
        history, inventory = _spain_history(area, log), _inventory(args.inventory, log)
        ledger = {item_id: rows[-1] for item_id, rows in history.items()}
        incoming = _spain_incoming(area, log)
        waiting = [row for row in incoming.values() if row["state"] == "waiting"]
        # a copy that left new/ while it waits: a promote or a keep stopped by a kill (or the copy lost); when its
        # id's path holds the copy's bytes (hashed) under the held row, the held files' pass leaves it to the waiting
        # pass; anything else at the path (the held copy of a keep under way) is judged as usual
        moving = {}
        for w in waiting:
            if not os.path.lexists(os.path.join(area, *w["path"].split("/"))):
                moving.setdefault(w["id"], set()).add(w["sha256"])
        troubled = set()  # ids whose held file this pass could not settle: no keep for their copies in this run
        copies = {}  # id -> the sha256s of its copies that waited (took its path, or wait to)
        for row in incoming.values():
            if row["state"] in ("waiting", "taken"):
                copies.setdefault(row["id"], set()).add(row["sha256"])
        held, _ = spain_held(area, ledger)
        by_path = {row.get("path"): item_id for item_id, row in held.items()}
        counts = {"decoded": 0, "decoded before": 0, "kept": 0, "damaged": 0, "damaged as served": 0,
                  "not decoded": 0, "another sha256": 0, "not held": 0}
        errors = []
        for name, line in sorted(inventory.items()):
            if name.startswith("new/"):  # the copies waiting for their check: the waiting pass below
                continue
            item_id = by_path.get(name)
            if item_id is None:
                counts["not held"] += 1
                continue
            row, blocks = ledger[item_id], line.get("blocks") or {}
            evidence = {"checked": now(), "blocks_sparse": blocks.get("sparse"), "verified": _verified(line)}
            path = os.path.join(area, *name.split("/"))
            if item_id in moving:
                try:
                    at_path = _sha256(path)
                except OSError as error:  # that file's error: the waiting pass keeps nothing for it in this run
                    troubled.add(item_id)
                    errors.append("%s: not read (%s: %s)" % (item_id, type(error).__name__, error))
                    log(errors[-1], error=True)
                    continue
                if at_path in moving[item_id]:  # a promote stopped after (2): the waiting pass writes its row
                    continue
            served = row.get("check") == "fetched"  # as the server sent them (S25); not "decoded", adopted or kept
            if line.get("sha256") != row["sha256"] and row["sha256"] in copies.get(item_id, ()) and \
                    line.get("sha256") in {r.get("sha256") for r in history[item_id][:-1]}:
                counts["another sha256"] += 1  # a scan from before a waiting copy took the path: not about it
                log("%s: its inventory line is of the copy it held before a checked copy took its place: unchanged" %
                    item_id)
                continue
            if line.get("sha256") != row["sha256"]:
                try:
                    st = os.stat(path)
                except OSError:
                    st = None
                when = _epoch(line.get("mtime"))
                if st is None or st.st_size != line.get("bytes") or when is None or abs(st.st_mtime - when) >= 2:
                    counts["another sha256"] += 1  # the file changed since the scan: the line is not about it
                    log("%s: its inventory line's sha256 is not its row's, and the file changed since the scan: "
                        "unchanged" % item_id, error=True)
                    continue
                # bytes no whole row describes: undescribed, not shown damaged, so no was_sha256 (a fetch that gets
                # the same bytes records them as fetched); only "failed" and "zeros" bytes are known to be damaged
                why, kind, was, served = "its sha256 is not its row's", "unrecorded", None, False
            else:
                why = _check_damage(line, served)
                kind, was = ("damaged", row["sha256"]) if why else (None, None)
            if kind is not None:
                try:  # moved first: mirror_tiles skips a row without a sha256, so the file must not stay at its path
                    if os.path.lexists(path):  # a kept row's bytes under their own version (kept_version)
                        _aside(area, name, _own_version(row), kind, log)
                except (OSError, Unsafe) as error:  # that file's error: no damaged row, the check goes on
                    troubled.add(item_id)
                    errors.append("%s: not moved (%s: %s)" % (item_id, type(error).__name__, error))
                    log(errors[-1], error=True)
                    continue
                check = "%s: %s" % ("damaged as served" if served else "damaged", why)
                found = dict(row, sha256=None, was_sha256=was, check=check, **evidence)
                log("%s: %s" % (item_id, check), error=True)
            elif line.get("decode") not in ("ok", "sparse"):  # "skipped": changes nothing
                counts["not decoded"] += 1
                continue
            elif _kept(row):  # its bytes decoded when spain-restore kept them: the kept text stays (spain-diff)
                counts["kept"] += 1
                continue
            elif row.get("check") == "decoded" and row.get("blocks_sparse") == evidence["blocks_sparse"] \
                    and row.get("verified") == evidence["verified"]:
                counts["decoded before"] += 1
                continue
            else:  # a fetched file is as the server gave it: sparse blocks and the checksums' reach go in the row
                found = dict(row, check="decoded", **evidence)
            _append_jsonl(os.path.join(area, "done.jsonl"), found)
            ledger[item_id] = found
            counts["decoded" if found["sha256"] else "damaged as served" if found["check"].startswith(
                "damaged as served") else "damaged"] += 1
        unseen = len([1 for path in by_path if path not in inventory])
        log("check: %s; held files without an inventory line: %d" % (
            ", ".join("%s %d" % kv for kv in counts.items()), unseen))
        if waiting:
            _check_waiting(area, waiting, ledger, inventory, log, errors, troubled)
        strays = sorted(name for name in inventory if name.startswith("new/") and name not in incoming)
        if strays:
            log("files in new/ without an incoming row (never taken; a kill between their rename and their row?): "
                "%d (%s%s)" % (len(strays), ", ".join(strays[:5]), ", ..." if len(strays) > 5 else ""))
        if errors:
            log("%d files could not be moved aside (no row written for them; run spain-check again):%s" % (
                len(errors), "".join("\n  " + e for e in errors[:20])), error=True)
            return EXIT_ERROR
        return EXIT_OK
    return _locked_run(area, log, run, args.no_lock)


def _incoming_state(area, row, state, **more):
    """Appends a waiting copy's new state to incoming.jsonl: its row again, the state and when it was set."""
    _append_jsonl(os.path.join(area, "incoming.jsonl"), dict(row, state=state, checked=now(), **more))


def _decoding_line(lines, sha):
    """An inventory line of these bytes ({sha256: [lines]}) decoding as spain-check accepts a fetched file ("ok" or
    "sparse") while none of them says "failed" or zeros; else None."""
    found = lines.get(sha, [])
    if any(line.get("decode") == "failed" or line.get("magic") == "zeros" for line in found):
        return None
    return next((line for line in found if line.get("decode") in ("ok", "sparse")), None)


def _promoted_row(area, w, line):
    """Appends the "decoded" done row of a waiting copy that took its id's path: sha256, size, version, ETag,
    Last-Modified and `fetched` its incoming row's (`w`), checked, blocks_sparse and verified its line's. The row."""
    blocks = line.get("blocks") or {}
    row = {"id": w["id"], "collection": w.get("collection"), "path": w["target"], "sha256": w["sha256"],
           "size": w.get("size"), "version": w.get("version"), "etag": w.get("etag"),
           "last_modified": w.get("last_modified"), "fetched": w.get("fetched"), "check": "decoded",
           "checked": now(), "blocks_sparse": blocks.get("sparse"), "verified": _verified(line)}
    _append_jsonl(os.path.join(area, "done.jsonl"), row)
    return row


def _kept_or_served(area, w, last, line, lines, log):
    """The row of a damaged waiting copy, already moved to old/: a kept row (`_record_kept`: the held copy under the
    copy's version, `served_sha256` its sha256, the check `_kept_check` of the copy's header against the held copy's
    own line, by sha256) when the id is held (its last row whole, its file at its path; the caller has seen that line
    decode: `unkept`), else a "damaged as served" row of that version (was_sha256 the copy's: nothing whole to keep,
    and the fetch does not ask it again). (state, row)."""
    why, target = _check_damage(line, True), os.path.join(area, *w["target"].split("/"))
    if last.get("sha256") and os.path.isfile(target):
        item = {"id": w["id"], "collection": w.get("collection"), "path": w["target"], "version": w.get("version")}
        row = _record_kept(area, item, last, os.path.getsize(target), w["sha256"], _kept_check(
            why, line.get("header"), _header_of(lines.get(last["sha256"], []))))
        state = "kept"
    else:
        blocks = line.get("blocks") or {}
        row = {"id": w["id"], "collection": w.get("collection"), "path": w["target"], "sha256": None,
               "was_sha256": w["sha256"], "size": w.get("size"), "version": w.get("version"), "etag": w.get("etag"),
               "last_modified": w.get("last_modified"), "fetched": w.get("fetched"),
               "check": "damaged as served: %s" % why, "checked": now(), "blocks_sparse": blocks.get("sparse"),
               "verified": _verified(line)}
        _append_jsonl(os.path.join(area, "done.jsonl"), row)
        state = "damaged"
    log("%s: the copy that waited is damaged; %s" % (w["id"], row["check"]), error=True)
    return state, row


def _check_waiting(area, waiting, ledger, inventory, log, errors, troubled=()):
    """spain-check's pass over the copies waiting in new/ (incoming rows "waiting"; check first, the user's S24),
    after the held files' pass (`ledger`: every id's last row as that pass left it; `troubled`: the ids whose held
    file it could not settle). A copy of the version the manifest names, with an inventory line (by its name in new/)
    of its sha256:
    - decoding as spain-check accepts a fetched file ("ok" or "sparse"), and its bytes hashed again still its row's
      (else it waits, reported): it takes the held file's place in four steps, (1) the file at the id's path to old/
      (under its own version, `_own_version`, when its sha256 is the last row's, else `.unrecorded`), (2) the copy to
      the path, (3) a "decoded" done row (`_promoted_row`), (4) the state "taken";
    - damaged (`_check_damage` for bytes as CNIG served them: a failed decode, zeros, a header unreadable): (1) the
      copy to old/ as `<id>.<version tag>.damaged.tif`, (2) a kept row, or a "damaged as served" row when no held
      copy is at the path (`_kept_or_served`), (3) the state "kept" or "damaged". The held copy never moves. It is
      kept only on its own verdict: a line of its bytes in the same inventory decoding (as spain-restore requires;
      a line of it saying damaged has made the held pass move it aside, so the copy is "damaged as served"); without
      such a line, or while the held pass could not settle it (its file held open), the copy still waits (`unkept`);
    - no line, a line of other bytes from before the file changed, or a decode not done ("skipped"): it still waits
      (counted, named); a line of other bytes whose file is unchanged since the scan: the copy to old/ as
      `.unrecorded`, the state "unrecorded" (the fetch asks the version again).
    A copy of a version the manifest no longer names (a newer list came first; the id gone or superseded) is never
    judged or put in place: it goes to old/ as `<id>.<version tag>.stale.tif`, the state "stale" (never deleted; the
    held copy stays; the fetch, which asks no id with a copy waiting, asks the listed version once it is settled). A
    rerun after a kill between any two steps completes them whatever the manifest says now: an id whose last row is
    the copy's (decoded with its sha256, kept with it as served_sha256, damaged as served with it as was_sha256) gets
    only its state; a copy still in new/ whose held file has left the path (its last row whole: a kill after (1)) is
    judged for its own version as above, never "stale" (put in place when whole, the newer listed version then fetched
    beside it into new/; when damaged, no held copy is there to keep: "damaged as served"); a copy no longer in new/
    whose bytes are at the id's path (hashed) gets its row (3) from a decoding line of its bytes and its state; one in
    old/ as `.damaged` (hashed) gets its kept or damaged row and its state; one in old/ as `.stale` (its sha256) or
    `.unrecorded` (its line's other bytes) gets only its state, with that old path; one found nowhere is "missing" (the
    fetch asks it again). A move that fails is that copy's error (no row, no state, exit 1). Without manifest.jsonl
    only those reruns are done."""
    lines = {}
    for line in inventory.values():
        if _sha_ok(line.get("sha256")):
            lines.setdefault(line["sha256"], []).append(line)
    path = os.path.join(area, "manifest.jsonl")
    manifest = {row["id"]: row for row in _read_jsonl(path, log) if isinstance(row, dict)
                and isinstance(row.get("id"), str)} if os.path.exists(path) else None
    counts = {state: 0 for state in ("taken", "kept", "damaged", "stale", "unrecorded", "missing")}
    still = {}  # why a copy still waits -> its ids

    def unkept(item_id, last, target):
        """Why a damaged copy cannot be settled in this run although a held copy is at the id's path, or None: the
        held copy is kept only on its own verdict (a line of its bytes in this inventory decoding, as spain-restore
        requires), and not while the held files' pass could not settle it (its file held open)."""
        if not (last.get("sha256") and os.path.isfile(target)):
            return None  # no held copy at the path: nothing to keep ("damaged as served")
        if item_id in troubled:
            return "damaged; its held file could not be settled in this check (its error above)"
        if _decoding_line(lines, last["sha256"]) is None:
            seen = sorted({str(line.get("decode")) for line in lines.get(last["sha256"], [])})
            if not seen:
                return "damaged; no line of its held copy decodes in this inventory (scan the whole area)"
            return "damaged; its held copy's line does not decode (%s): scan it again" % ", ".join(seen)
        return None

    for w in waiting:
        item_id, sha, version = w["id"], w["sha256"], w.get("version")
        copy, target = os.path.join(area, *w["path"].split("/")), os.path.join(area, *w["target"].split("/"))
        last, why, more = ledger.get(item_id) or {}, None, {}
        started = bool(last.get("sha256")) and not os.path.lexists(target)  # (1) done: the held file left its path
        try:
            if last.get("version") == version and last.get("sha256") == sha and not _kept(last):
                state = "taken"  # (3) written, then a kill: only its state
            elif last.get("version") == version and _kept(last) and last.get("served_sha256") == sha:
                state = "kept"
            elif last.get("version") == version and not last.get("sha256") and last.get("was_sha256") == sha:
                state = "damaged"
            elif not os.path.lexists(copy):  # it left new/: its promote or keep stopped by a kill, or it is lost
                damaged = [line for line in lines.get(sha, []) if _check_damage(line, True)]
                if os.path.isfile(target) and _sha256(target) == sha:  # moved to the path (2): its row (3)
                    line = _decoding_line(lines, sha)
                    if line is None:
                        why = "at its path, no decoding line of its bytes"
                    else:
                        ledger[item_id], state = _promoted_row(area, w, line), "taken"
                else:
                    aside = _old_copy(area, w["target"], version, sha, "damaged")[0]
                    other = (inventory.get(w["path"]) or {}).get("sha256")  # the line of other bytes it was moved for
                    if aside is not None and damaged:  # moved to old/ as damaged (1): its row (2)
                        why = unkept(item_id, last, target)
                        if why is None:
                            state, ledger[item_id] = _kept_or_served(area, w, last, damaged[0], lines, log)
                            more = {"old": aside}
                    elif aside is not None:
                        why = "in old/ as damaged, no inventory line of its bytes saying so"
                    else:  # moved as stale (its sha256) or as unrecorded (its line's other bytes): only its state
                        found, kind = _old_copy(area, w["target"], version, sha, "stale")[0], "stale"
                        if found is None and _sha_ok(other) and other != sha:
                            found, kind = _old_copy(area, w["target"], None, other, "unrecorded")[0], "unrecorded"
                        if found is not None:
                            state, more = kind, {"old": found}
                        else:
                            state = "missing"
                            log("%s: its copy %s is neither in new/, nor at its path, nor in old/: the fetch asks it "
                                "again" % (item_id, w["path"]), error=True)
            elif manifest is None and not started:
                why = "no manifest.jsonl (spain-plan)"
            elif not started and ((manifest.get(item_id) or {}).get("gone") or
                                  (manifest.get(item_id) or {}).get("version") != version):
                state, more = "stale", {"old": _aside(area, w["target"], version, "stale", log, source=w["path"])}
            elif w["path"] not in inventory:
                why = "no inventory line (the inventory must cover new/)"
            elif inventory[w["path"]].get("sha256") != sha:
                line = inventory[w["path"]]
                try:
                    st = os.stat(copy)
                except OSError:
                    st = None
                when = _epoch(line.get("mtime"))
                if st is None or st.st_size != line.get("bytes") or when is None or abs(st.st_mtime - when) >= 2:
                    why = "its line is of other bytes, from before the file changed"
                else:  # not the bytes fetched: never put in place; the fetch asks the version again
                    state, more = "unrecorded", {"old": _aside(area, w["target"], None, "unrecorded", log,
                                                               source=w["path"])}
            elif _check_damage(inventory[w["path"]], True):
                why = unkept(item_id, last, target)  # the held copy is kept only on its own verdict
                if why is None:
                    more = {"old": _aside(area, w["target"], version, "damaged", log, source=w["path"])}  # (1)
                    state, ledger[item_id] = _kept_or_served(area, w, last, inventory[w["path"]], lines, log)  # (2)
            elif inventory[w["path"]].get("decode") not in ("ok", "sparse"):
                why = "not decoded (%s)" % inventory[w["path"]].get("decode")
            elif _sha256(copy) != sha:  # the copy as it is now, not only as scanned: nothing moves for other bytes
                why = "its bytes in new/ are not its row's and its line's (changed since the scan): not put in place"
            else:
                if os.path.lexists(target):  # (1) the held copy to old/: under its own version when it is its bytes
                    if last.get("sha256") and os.path.isfile(target) and _sha256(target) == last["sha256"]:
                        _aside(area, w["target"], _own_version(last), "", log)
                    else:
                        _aside(area, w["target"], None, "unrecorded", log)
                _move(area, copy, target)  # (2)
                log("%s: moved to %s (decoded whole)" % (w["path"], w["target"]))
                ledger[item_id], state = _promoted_row(area, w, inventory[w["path"]]), "taken"  # (3)
            if why is not None:
                still.setdefault(why, []).append(item_id)
                continue
            _incoming_state(area, w, state, **more)  # the last step
            counts[state] += 1
        except (OSError, Unsafe) as error:  # that copy's error: no row, no state, the check goes on
            errors.append("%s: not settled (%s: %s)" % (item_id, type(error).__name__, error))
            log(errors[-1], error=True)
    log("copies waiting in new/: %s; still waiting %d" % (", ".join("%s %d" % kv for kv in counts.items()),
                                                         sum(len(ids) for ids in still.values())))
    for why, ids in sorted(still.items()):
        log("  still waiting, %s: %d (%s%s)" % (why, len(ids), ", ".join(ids[:20]), ", ..." if len(ids) > 20 else ""))


# Spain: held copies kept when CNIG served their new version damaged (S23)

_KEPT_EXACT = ("width", "height", "dtype", "nodata")  # never the CRS code: re-encodings change it alone
_KEPT_GRID = ("res", "origin")  # within 1 mm: one Canary re-encoding moved its origin 0.09 mm, its heights the same
_GRID_MM = 0.001 + 1e-9  # map units: metres in every collection's CRS (UTM), a float's rounding on top
_ZERO_STARTS = ("not the expected file (it starts b'\\x00\\x00\\x00\\x00')",  # the tool as of d80026e0 (2026-12)
                "not the expected file (its first 8 bytes are zero)")  # ZeroStart's: failed.jsonl's zero starts
_KEPT_KINDS = ("kept: older heights", "kept: the served copy is damaged", "kept: the served copy failed")


def _within(a, b, tolerance):
    """Two header values (numbers, or lists of them) equal within `tolerance`; anything else exactly."""
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(_within(x, y, tolerance) for x, y in zip(a, b))
    if all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in (a, b)):
        return abs(a - b) <= tolerance
    return a == b


def _kept_check(why, served, held):
    """A kept row's check from the two copies' inventory headers (dicts, or None): "older heights" when they differ
    in width, height, dtype or nodata, or in res or origin by more than 1 mm (of 84 decodable replacements, the 77
    with an unchanged nodata had identical heights, the 7 with a changed one did not; the CRS code is never compared:
    EPSG:3040-3043, 32628 or a WKT re-encoded as 258xx or 4083 changes it alone), "the served copy is damaged" when
    they agree, "the served copy failed ...; headers not compared" without both."""
    if not isinstance(served, dict) or not isinstance(held, dict):
        return "kept: the served copy failed (%s); headers not compared" % why
    if any(served.get(key) != held.get(key) for key in _KEPT_EXACT) or \
            not all(_within(served.get(key), held.get(key), _GRID_MM) for key in _KEPT_GRID):
        return "kept: older heights; the served copy is damaged (%s)" % why
    return "kept: the served copy is damaged (%s)" % why


def _record_kept(area, item, copy, size, served, check):
    """Appends the kept row, the one writer of it (format 2): the held copy's bytes (`copy`: their whole row) recorded
    under the version the manifest names now (`kept_version` the version they were recorded under, `_own_version`: a
    copy that is itself a kept row passes its own kept_version on), `served_sha256` the damaged served copy's (null
    when none was kept), no ETag or Last-Modified, `fetched` when kept, "adopted" as the copy's row had it. Whole, so
    held like any row: spain-fetch and --retry-served do not ask it, mirror_tiles reads it as the input of the listed
    version. The row."""
    row = {"id": item["id"], "collection": item["collection"], "path": item["path"], "sha256": copy["sha256"],
           "size": size, "version": item["version"], "kept_version": _own_version(copy), "served_sha256": served,
           "etag": None, "last_modified": None, "fetched": now(), "check": check}
    if "adopted" in copy:
        row["adopted"] = copy["adopted"]
    _append_jsonl(os.path.join(area, "done.jsonl"), row)
    return row


def _spain_history(area, log=None):
    """{id: every row of done.jsonl of the id, oldest first} (spain_ledger keeps the last)."""
    rows = {}
    for row in _read_jsonl(os.path.join(area, "done.jsonl"), log):
        if isinstance(row, dict) and isinstance(row.get("id"), str):
            rows.setdefault(row["id"], []).append(row)
    return rows


def _held_copy(rows):
    """The row of an id's held copy, of its rows oldest first: the newest whole row (the last one included) whose
    sha256 is no later row's was_sha256, so the damaged fetched copy's own whole row never counts; None without."""
    damaged = set()
    for row in reversed(rows):
        if row.get("sha256") and row["sha256"] not in damaged:
            return row
        if row.get("was_sha256"):
            damaged.add(row["was_sha256"])
    return None


def _lines_by_sha(paths, log):
    """{sha256: [lines]} of the given inventories (format 1 version 2), each read alone by `_inventory`: lines meet
    the rows by their bytes, never by name (an inventory of the download and one of the area name the same bytes
    differently, two of the area one name for other bytes)."""
    found = {}
    for path in paths:
        for line in _inventory(path, log).values():
            if _sha_ok(line.get("sha256")):
                found.setdefault(line["sha256"], []).append(line)
    return found


def _header_of(lines):
    headers = [line["header"] for line in lines if isinstance(line.get("header"), dict)]
    return headers[-1] if headers else None


def _after(when, *than):
    """Whether the UTC time `when` (ISO) is later than each of `than` (ISO texts or epoch seconds); False when one of
    them is missing or unreadable."""
    a = _epoch(when)
    marks = [t if isinstance(t, (int, float)) else _epoch(t) for t in than]
    return a is not None and all(m is not None and a > m for m in marks)


def _restore_journal(area, log=None):
    """{id: its newest line of restore.jsonl}: spain-restore --apply appends {id, from (its old/ path), to (the id's
    path), sha256, version (the manifest's), time} before each rename, so a rerun knows which file at a path is its
    own."""
    lines = {}
    for row in _read_jsonl(os.path.join(area, "restore.jsonl"), log):
        if isinstance(row, dict) and isinstance(row.get("id"), str):
            lines[row["id"]] = row
    return lines


def _journal_done(line, rows):
    """Whether an id's rows hold the kept row of a journal line (its sha256 and version)."""
    return any(_kept(row) and row.get("sha256") == line.get("sha256") and row.get("version") == line.get("version")
               for row in rows)


def _old_copy(area, rel, version, sha, kind="", also=None):
    """(its name below the area, None) when old/ holds a copy of `rel` where `_aside` filed it under `version` and
    `kind` (`_old_base`, then `.2`, `.3` ...) whose bytes hash to `sha` (hashed again); else (None, why). `also`: a
    second version to look under (a kept row's listed version: a tool that knows no kept rows, such as an older copy
    of this file beside a running area, files a kept row's bytes under it; every candidate is hashed)."""
    seen = 0
    for each in [version] + ([also] if also is not None and also != version else []):
        base = _old_base(rel, each, kind)
        name, n = base + ".tif", 1
        while os.path.lexists(os.path.join(area, *name.split("/"))):
            seen += 1
            path = os.path.join(area, *name.split("/"))
            if os.path.isfile(path) and _sha256(path) == sha:
                return name, None
            n += 1
            name = "%s.%d.tif" % (base, n)
    return None, "its copy in old/ is not its row's bytes" if seen else "no copy in old/ under its row's version"


def spain_restore(args, scrub, log):
    """Puts held copies that the fetch moved to old/ for a version CNIG served damaged back at their paths as kept
    rows (S23; the docstring's spain-restore): the journal line, the rename, the row, in that order; without --apply
    a report of what it would do: no lock, nothing written in the area."""
    area = _spain_area(args)
    absent = [str(n) for n, path in enumerate(args.inventory, 1) if not os.path.isfile(path)]
    if absent:  # named by their number, as the lists
        log("--inventory %s of %d: not a file" % (", ".join(absent), len(args.inventory)), error=True)
        return EXIT_ERROR

    def work():
        found = _spain_items(area, log)
        if found is None:
            log("no manifest in %s: run spain-plan first" % area, error=True)
            return EXIT_ERROR
        planned = os.path.getmtime(os.path.join(area, "manifest.jsonl"))  # when the newest plan wrote it
        if args.apply:  # a line cut by a kill closed first: no row glued to it
            for name in ("done.jsonl", "restore.jsonl"):
                _repair(os.path.join(area, name))
        lines = _lines_by_sha(args.inventory, log)
        history = _spain_history(area, log)
        ledger = {item_id: rows[-1] for item_id, rows in history.items()}
        held, _ = spain_held(area, ledger)
        failed = {row["id"]: row for row in _read_jsonl(os.path.join(area, "failed.jsonl"), log)
                  if isinstance(row, dict) and isinstance(row.get("id"), str)}  # an id's newest line
        journal = _restore_journal(area, log)
        waiting = spain_waiting(area, log)
        report = {"made": now(), "apply": bool(args.apply), "restored": {}, "zero_starts": [], "at_path": [],
                  "no_served_line": [], "no_served_header": [], "not_restored": {}, "never_held": [],
                  "stopped": [], "waiting": [], "errors": []}
        reasons, errors, taken = report["not_restored"], report["errors"], set()
        for item in found[0]:
            item_id, last = item["id"], ledger.get(item["id"])
            if last is None or (item_id in held and last.get("version") == item["version"]):
                continue  # never recorded (fetched as new), or held in the manifest's version
            if item_id in waiting:  # a copy of it waits in new/: spain-check settles it first (S24)
                report["waiting"].append(item_id)
                continue
            path, rows = os.path.join(area, *item["path"].split("/")), history[item_id]
            entry = journal.get(item_id)  # a rename of this restore's own whose row is still to be written
            pending = entry if entry and entry.get("version") == item["version"] and _sha_ok(entry.get("sha256")) \
                and not _journal_done(entry, rows) else None
            there = os.path.lexists(path)
            if not last.get("sha256"):  # case 1: CNIG served damaged bytes of the listed version; a "damaged:" row
                if not _served(last, item["version"]):  # (adopted, or decoded before) is not shown to be CNIG's
                    continue
                served = last.get("was_sha256")
                why = re.sub(r"^damaged(?: as served)?: ?", "", last["check"]) or "damaged"
            elif last.get("version") == item["version"]:
                continue  # recorded in this version, its file missing: spain-fetch asks it again
            else:  # case 2: whole under an older version, moved aside, then CNIG's copy refused for a zero start
                if there and pending is None:
                    continue  # held under an older version: spain-fetch moves it aside when it asks the listed one
                refusal = failed.get(item_id)
                error, when = str((refusal or {}).get("error") or ""), (refusal or {}).get("time")
                if refusal is None or error not in _ZERO_STARTS or not _after(when, last.get("fetched"), planned):
                    if not there:  # a kill, an outage, a slow file, a page or an old line: CNIG may serve it whole
                        why = ("no failure recorded (a kill or an outage)" if refusal is None else
                               "its last failure is not a zero start" if error not in _ZERO_STARTS else
                               "its zero start is not after its row" if not _after(when, last.get("fetched")) else
                               "its zero start is older than the manifest (planned again since)")
                        reasons.setdefault("file missing under an older version, %s" % why, []).append(item_id)
                    continue
                report["zero_starts"].append({"id": item_id, "error": error, "time": when})
                served, why = None, error
            copy = _held_copy(rows)
            if copy is None:  # only an id that held other bytes under another version was moved aside
                if any(row.get("sha256") and row.get("version") != item["version"] for row in rows):
                    reasons.setdefault("no held copy (its older whole rows' bytes were found damaged)", []).append(
                        item_id)
                else:
                    report["never_held"].append(item_id)
                continue
            own = lines.get(copy["sha256"], [])
            if not own:
                reasons.setdefault("no inventory line for its held copy", []).append(item_id)
                continue
            if any(line.get("decode") == "failed" or line.get("magic") == "zeros" for line in own) or \
                    not any(line.get("decode") in ("ok", "sparse") for line in own):
                reasons.setdefault("its held copy's inventory line does not decode", []).append(item_id)
                continue
            source = None
            try:
                if there:  # only this restore's own rename, killed before its row: the journal names its bytes
                    if pending is None or pending["sha256"] != copy["sha256"] or not (
                            os.path.isfile(path) and _sha256(path) == pending["sha256"]):
                        reasons.setdefault("another file at its path (not overwritten)", []).append(item_id)
                        continue
                else:
                    source, problem = _old_copy(area, item["path"], _own_version(copy), copy["sha256"],
                                                also=copy.get("version"))
                    if source is None:
                        reasons.setdefault(problem, []).append(item_id)
                        continue
                if args.apply and source is not None:  # the journal line first, then the rename
                    _append_jsonl(os.path.join(area, "restore.jsonl"), {
                        "id": item_id, "from": source, "to": item["path"], "sha256": copy["sha256"],
                        "version": item["version"], "time": now()})
                    _move(area, os.path.join(area, *source.split("/")), path)
                    log("%s: moved back to %s" % (source, item["path"]))
            except (OSError, Unsafe) as error:  # that file's error: no row, the restore goes on
                errors.append("%s: not restored (%s: %s)" % (item_id, type(error).__name__, error))
                log(errors[-1], error=True)
                continue
            check = _kept_check(why, _header_of(lines.get(served, [])), _header_of(own))
            if args.apply:
                _record_kept(area, item, copy, os.path.getsize(path), served, check)
            taken.add(item_id)
            kind = next(k for k in _KEPT_KINDS if check.startswith(k))[6:]
            report["restored"].setdefault(kind, []).append(item_id)
            if source is None:
                report["at_path"].append(item_id)
            if served and not lines.get(served):
                report["no_served_line"].append(item_id)
            elif served and _header_of(lines[served]) is None:
                report["no_served_header"].append(item_id)
        report["stopped"] = sorted(item_id for item_id, line in journal.items() if item_id not in taken
                                   and not _journal_done(line, history.get(item_id, [])))

        def listed(ids):
            return "%d (%s)" % (len(ids), ", ".join(ids))

        def some(ids):
            return "%d (%s%s)" % (len(ids), ", ".join(ids[:20]), ", ... (all in --json)" if len(ids) > 20 else "")
        restored = report["restored"]
        log("%s %d held copies as kept rows: %s" % (
            "restored" if args.apply else "would restore", sum(len(ids) for ids in restored.values()),
            ", ".join("%s %d" % (kind[6:], len(restored[kind[6:]])) for kind in _KEPT_KINDS if kind[6:] in restored)
            or "none"))
        if restored.get("older heights"):
            log("  older heights: %s" % listed(restored["older heights"]))
        if report["zero_starts"]:
            log("zero-start candidates, copies moved aside whose new version CNIG served with a zero start: %d%s" % (
                len(report["zero_starts"]), "".join("\n  %s: %s (%s)" % (z["id"], z["error"], z["time"])
                                                    for z in report["zero_starts"])))
        if report["at_path"]:
            log("of them, at their path already (a restore stopped before its row): %s" % listed(report["at_path"]))
        if report["no_served_line"]:
            log("of them, headers not compared, no inventory line of the served copy (an inventory of the area "
                "missing?): %s" % listed(report["no_served_line"]))
        if report["no_served_header"]:
            log("of them, headers not compared, the served copy's line has no header: %s" % listed(
                report["no_served_header"]))
        for why, ids in sorted(reasons.items()):
            log("not restored, %s: %s" % (why, listed(ids)))
        if report["never_held"]:
            log("apart: damaged as served, never held under another version (nothing to put back): %s" % some(
                report["never_held"]))
        if report["waiting"]:
            log("apart: a copy waits in new/ for spain-check, which settles the id first: %s" % some(
                report["waiting"]))
        if report["stopped"]:
            log("a restore stopped before its row (restore.jsonl), the id no longer a candidate: %s" % listed(
                report["stopped"]), error=True)
        if args.json:
            _write_json(args.json, report)
        if errors:
            log("%d held copies could not be restored (no row written for them; run spain-restore again):%s" % (
                len(errors), "".join("\n  " + e for e in errors[:20])), error=True)
            return EXIT_ERROR
        return EXIT_OK
    if args.apply:
        return _locked_run(area, log, work, args.no_lock)
    return work()


def _spain_status(area):
    ledger = spain_ledger(area)
    held, missing = spain_held(area, ledger)
    waiting = spain_waiting(area)
    served = sum(1 for row in ledger.values() if not row.get("sha256")
                 and str(row.get("check", "")).startswith("damaged as served"))
    rows = [row for row in _read_jsonl(os.path.join(area, "manifest.jsonl")) if isinstance(row, dict)]
    groups = {}
    for row in rows:
        g = groups.setdefault(row.get("collection"), [0, 0, 0.0, 0, 0])
        if row.get("gone"):
            g[3] += 1
            continue
        g[0] += 1
        if (held.get(row.get("id")) or {}).get("version") == row.get("version") and row.get("id") in held:
            g[1] += 1
        elif row.get("id") in waiting:  # a copy waits in new/: not asked until spain-check settles it
            g[4] += 1
        else:
            g[2] += row.get("list_mib") or 0
    lines = ["  %-11s %7d of %7d files held, %8.1f GB left by the list's sizes%s%s" % (
        name, h, wanted, left * SPAIN_MIB / 1e9, ", %d waiting for spain-check" % wait if wait else "",
        ", %d no longer listed" % gone if gone else "")
        for name, (wanted, h, left, gone, wait) in sorted(groups.items(), key=lambda kv: str(kv[0]))]
    lines.append("  held: %d files, %.1f GB (%d adopted, %d kept); damaged: %d; damaged as served: %d; recorded, "
                 "file missing: %d; waiting for spain-check (a copy in new/): %d" % (
                     len(held), sum(r.get("size") or 0 for r in held.values()) / 1e9,
                     sum(1 for r in held.values() if r.get("adopted")), sum(1 for r in held.values() if _kept(r)),
                     len(ledger) - len(held) - len(missing) - served, served, len(missing), len(waiting)))
    lists = _spain_list_rows(area)
    lines.append("  lists kept: %d, the newest taken %s" % (len(lists), max((r["taken"] for r in lists),
                                                                             default="-")))
    if not rows:
        lines.append("  no manifest yet (spain-plan)")
    saved = {}
    try:
        with open(os.path.join(area, "status.json"), encoding="utf-8") as f:
            saved = json.load(f)
    except (OSError, ValueError):
        pass
    if isinstance(saved, dict) and saved:
        lines.append("  state: %s (%s)" % (saved.get("state", "not started"), saved.get("updated", "-")))
        if saved.get("last_error"):
            e = saved["last_error"]
            lines.append("  last error: %s %s: %s" % (e.get("time"), e.get("id"), e.get("error")))
    return lines


# Status

def _area_status(area, items):
    done = {row["id"]: row for row in _read_jsonl(os.path.join(area, "done.jsonl"))
            if isinstance(row, dict) and "id" in row}
    saved = {}
    if os.path.exists(os.path.join(area, "status.json")):
        try:
            with open(os.path.join(area, "status.json"), encoding="utf-8") as f:
                saved = json.load(f)
        except (OSError, ValueError):
            pass
    if not isinstance(saved, dict):
        saved = {}
    lines, left_bytes = [], 0
    groups = {}
    for item in items:
        g = groups.setdefault(item["group"], [0, 0, 0, 0])
        g[0] += 1
        if item["id"] in done:
            g[1] += 1
            g[2] += done[item["id"]].get("size") or 0
        else:
            g[3] += item["size"] or 0
    for name, (files, n, done_bytes, left) in groups.items():
        left_bytes += left
        lines.append("  %-14s %7d of %7d files, %8.1f GB done, %8.1f GB left" % (
            name, n, files, done_bytes / 1e9, left / 1e9))
    rate = (saved.get("this_run") or {}).get("bytes_per_second")
    lines.append("  state: %s (%s)" % (saved.get("state", "not started"), saved.get("updated", "-")))
    if saved.get("current"):
        lines.append("  now: %s, %.1f GB so far" % (saved["current"]["id"], saved["current"]["bytes"] / 1e9))
    if rate:
        lines.append("  measured rate %.1f MB/s with pauses: about %.1f days left" % (
            rate / 1e6, left_bytes / rate / 86400))
    if saved.get("last_error"):
        e = saved["last_error"]
        lines.append("  last error: %s %s: %s" % (e.get("time"), e.get("id"), e.get("error")))
    newer = _newer(items, done)
    if newer:
        lines.append("  " + _newer_line(newer))
    return lines


def status(args, scrub, log):
    shown = False
    area = os.path.join(args.out, "portugal")
    items = _portugal_items(area, None)
    if items is not None:
        print("portugal (%s)" % area)
        for line in _area_status(area, items):
            print(scrub.text(line))
        shown = True
    for name, spec in LISTS.items():
        area = os.path.join(args.out, spec["folder"])
        if os.path.isdir(area):
            print("%s (%s)" % (name, area))
            for line in _area_status(area, _list_items(name)):
                print(scrub.text(line))
            shown = True
    area = os.path.join(args.out, "spain")
    if os.path.isdir(area):
        print("spain (%s)" % area)
        for line in _spain_status(area):
            print(scrub.text(line))
        shown = True
    if not shown:
        print("nothing planned or fetched in %s yet" % args.out)
    return EXIT_OK


# Command line

def _parser():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)

    def common(p, lock=False):
        p.add_argument("--out", default=default_out(), help="the folder of the data (default: downloads/ beside "
                                                            "the script)")
        if lock:
            p.add_argument("--no-lock", action="store_true",
                           help="run without fetch.lock (a filesystem without locks; only when nothing else runs)")
        return p

    p = common(sub.add_parser("plan", help="list every file of the collections (public search)"))
    p.add_argument("--collections", nargs="+", default=list(COLLECTIONS))
    p.add_argument("--bbox", nargs=4, type=float, metavar=("S", "N", "W", "E"))
    p.add_argument("--pause", type=float, default=3.0, help="the pause the time estimate assumes")
    p = common(sub.add_parser("spain-lists", help="Spain: keep a list answer (one request per JNLP, or an import)"),
               lock=True)
    given = p.add_mutually_exclusive_group(required=True)
    given.add_argument("--jnlp", nargs="+", metavar="FILE", help="JNLP files of CNIG's client: one request each")
    given.add_argument("--import", dest="import_files", nargs="+", metavar="FILE",
                       help="list answers already on disk (no request); needs --taken")
    p.add_argument("--taken", help="with --import: when the list was answered, UTC ISO 8601")
    p = common(sub.add_parser("spain-adopt", help="Spain: take files fetched before into the area by hard links"),
               lock=True)
    p.add_argument("--inventory", required=True, help="tools/raster_inventory.py's inventory.jsonl of --from")
    p.add_argument("--from", dest="source", required=True, help="the folder the inventory scanned")
    p.add_argument("--list", dest="lists", nargs="+", required=True, metavar="LISTFILE",
                   help="list files (a path, or a name under the area's lists/) the files must be in; several: kept "
                        "lists, taken oldest first by when each was answered")
    p.add_argument("--link", action="store_true", help="link and record (without it: only say what it would do)")
    p.add_argument("--take-sparse", action="store_true", help="take files with blocks the file gives no bytes for")
    p.add_argument("--take-messages", action="store_true",
                   help="take files GDAL gave messages for while opening them (open_messages)")
    p = common(sub.add_parser("spain-diff", help="Spain: the newest lists against what is held (a report only)"))
    p.add_argument("--json", metavar="FILE", help="also the report with every id, into FILE")
    p = common(sub.add_parser("spain-plan", help="Spain: manifest.jsonl from the newest lists"), lock=True)
    p.add_argument("--allow-gone", type=int, default=0, metavar="N",
                   help="write it even when up to N held files are no longer listed (default 0)")
    p = common(sub.add_parser("spain-check", help="Spain: an inventory of the area marks files decoded or damaged"),
               lock=True)
    p.add_argument("--inventory", required=True, help="tools/raster_inventory.py's inventory.jsonl of the area")
    p = common(sub.add_parser("spain-restore", help="Spain: held copies displaced by damaged served ones back at their "
                                                   "paths, as kept rows"), lock=True)
    p.add_argument("--inventory", required=True, action="append", metavar="FILE",
                   help="tools/raster_inventory.py's inventory.jsonl (repeat it: of the download and of the area; "
                        "lines are matched by sha256)")
    p.add_argument("--apply", action="store_true", help="move back and record (without it: only say what it would do)")
    p.add_argument("--json", metavar="FILE", help="also the report with every id, into FILE")
    for name in ("fetch", "fetch-list", "spain-fetch"):
        p = common(sub.add_parser(name, help={"fetch": "fetch the planned files", "spain-fetch":
                                              "Spain: fetch the manifest's files not held"}.get(name,
                                  "fetch a named list of plain addresses (%s)" % ", ".join(LISTS))))
        if name == "fetch-list":
            p.add_argument("name", choices=sorted(LISTS))
        elif name == "spain-fetch":
            p.add_argument("--retry-served", action="store_true",
                           help="ask again for every file whose last row is \"damaged as served\" and record what "
                                "comes as fetched (a false \"failed\" verdict; spain-check judges it afterwards)")
        elif name == "fetch":
            p.add_argument("--collections", nargs="+", help="only these collections of the manifest")
            p.add_argument("--max-signins-per-hour", type=int, default=6,
                           help="stop beyond this many sign-ins within an hour (default 6)")
        p.add_argument("--pause", type=float, default=3.0, help="seconds between files (default 3)")
        p.add_argument("--retries", type=int, default=2, help="tries of a failed file in this run after its first")
        p.add_argument("--min-free-gb", type=float, default=50.0, help="stop under this free space (default 50)")
        p.add_argument("--limit", type=int, help="at most this many files (a trial)")
        p.add_argument("--outage-hours", type=float, default=6.0,
                       help="network errors wait (30 s doubling to 15 min) until they last this long (default 6)")
        p.add_argument("--min-rate-kb", type=float, default=20.0,
                       help="a file slower than this (kB/s) for 5 minutes fails (default 20)")
        p.add_argument("--no-lock", action="store_true",
                       help="run without fetch.lock (a filesystem without locks; only when one fetch surely runs)")
    common(sub.add_parser("status", help="files and bytes done and left, the last error"))
    return parser


def main(argv=None):
    args = _parser().parse_args(argv)
    scrub = Scrub()
    log = Log(scrub)
    STOP.clear()
    old = _install_handlers()
    try:
        command = {"plan": plan, "fetch": fetch, "fetch-list": fetch_list, "status": status,
                   "spain-lists": spain_lists, "spain-adopt": spain_adopt, "spain-diff": spain_diff,
                   "spain-plan": spain_plan, "spain-fetch": spain_fetch, "spain-check": spain_check,
                   "spain-restore": spain_restore}[args.command]
        return command(args, scrub, log)
    except Stopped:
        log("stopped")
        return EXIT_OK
    except Exception as error:  # never a traceback: it could carry an address
        log("error: %s: %s" % (type(error).__name__, error), error=True)
        return EXIT_ERROR
    finally:
        _restore(old)


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):  # UTF-8 whatever the console's code page
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
