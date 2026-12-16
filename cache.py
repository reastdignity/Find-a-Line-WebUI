"""
The data folder and the index of downloaded files.

Data folder (--data-dir or FINDALINE_DATA; default: the folder of the scripts):
    cache/     downloaded data (below)
    runs/      saved runs (runs.py)
    work/      working grids of the searches in progress, one folder per search,
               deleted when the search ends without an error; the web worker's are
               work/jobs/<job>/<phase>

Cache layout: <country or global dataset>/<dataset>/<edition>/<tiling>/<tile>, e.g.
    poland/nmt/<year>_<sheet file>.tif           (sheets never change: no edition)
    malta/dtm/2018/epsg32633-1m-2000px-tif/12_34.tif
    spain/mdt05/live/epsg25830-5m-2000px-asc/1_2.tif   ("live": the current state of a service)
    copernicus30/2021/dem/N50E019.tif
    osm/water-polygons/<date>/..., osm/themes/<theme>/<tile>.geojson, osm/nominatim.sqlite
    (osm/nominatim-rate.sqlite and osm/overpass.lock: the shared limits of those services, osm.py)
    locks/hosts/<host>.<n>.lock, locks/tiles/<n>.lock: the download slots of a host and the
    locks of tiles shared by the searches of the data folder (sources.host_slot, tile_lock);
    a fixed number of empty files, not a dataset (no index)
Deleting a top-level folder (a country or a global dataset) removes everything about it,
its index included. cache/LAYOUT holds the layout version; a cache of another layout
is not read (delete it: everything is downloaded again when needed).

Every top-level folder has an index.sqlite with one row per file: its status
("ok", or "missing" when the service has no data there), when it was fetched,
checked and last used, ETag / Last-Modified, sha256, the date of the source data and
the processing version. URLs are stored without API keys. A row without its file
counts as not downloaded; a file without a row is adopted. A run records the stored sha256 of every
cached file it read (touch's checksums: its data entries' `identity`), null for a file adopted without one.

Updates (update.py, and --update of a search) never happen on their own. Data that
can change is checked again after its interval (TTL_DAYS); versioned releases
(Copernicus 2021, FABDEM v1-2, Malta 2018...) never change and are never checked.
A file downloaded again with the same content keeps its fetch time (only the check
time changes), so the fetch time says when the data last changed.

Float tiles are cached as LERC_ZSTD with a bound of 5 mm (sources.layer._write_tile; the providers' float
files are written so too). A tile in the older encoding (deflate, or the provider's file as it came) is
written again before a search reads it, and `findaline.py cache migrate` does it for all of them; only the
file and its sha256 in the index change (reencoded), the layout and the schema stay.
"""

import contextlib
import hashlib
import json
import os
import re
import shutil
import sqlite3
import sys
import tempfile
import time
import tomllib
from datetime import datetime, timedelta, timezone
from typing import Callable, Dict, Iterable, List, Optional, Sequence

LAYOUT = 1
LOCKS = "locks"  # the lock files of downloads (sources.host_slot, tile_lock), not a dataset


def _version() -> str:
    """The version of pyproject.toml (the scripts are not an installed package)."""
    try:
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "pyproject.toml"), "rb") as f:
            return str(tomllib.load(f)["project"]["version"])
    except (OSError, KeyError, tomllib.TOMLDecodeError):
        return "unknown"


VERSION = _version()
USER_AGENT = f"Find-a-Line/{VERSION} (highline finder"  # of every request, closed by http_headers

# Days after which `update stale` checks data again
TTL_DAYS = {
    "live": 730,         # tiles of services that serve the current state (IGN Spain, WMS orthophotos)
    "sheet-index": 180,  # answers of the geoportal.gov.pl sheet index (new surveys)
    # The USA's 1 m DEM: its TNM answers and the list of the bucket's files the index does not list
    # (sources/layers/tnmbucket.py), for `cache update`: the public site's weekly timer renews one it renewed itself
    # at its fifth run, 35 days later, and one a search cached or a run by hand renewed at its first run after these
    # 28 days (the user's D3a of 2026-11-22, "every month", and the answer of 2026-11-23); a download row asks them
    # on every start anyway, a country run before a cube's first tile (sources/renewal.py)
    "usgs-1m-index": 28,
    "osm-theme": 365,    # OSM theme tiles from Overpass (tiles built from an extract follow the extract)
    "osm-extract": 30,   # Geofabrik extracts (daily diffs)
    "water-polygons": 365,  # OSM water polygons of the world (regenerated daily, about 900 MB)
}
MISSING_TTL_DAYS = 90    # "missing" tiles of data that can change
SCHEMA = """CREATE TABLE IF NOT EXISTS files (
    path TEXT PRIMARY KEY,      -- relative to the top-level folder, with /
    status TEXT NOT NULL,       -- ok | missing
    url TEXT, fetched_at TEXT, checked_at TEXT, last_used_at TEXT,
    etag TEXT, last_modified TEXT, sha256 TEXT, source_date TEXT, processing INTEGER)"""


@contextlib.contextmanager
def replacing(path: str, mode: str = "wb", **kwargs):
    """A file that replaces `path` once it is written completely: written under a unique
    temporary name next to it (tempfile, so searches, downloads and the web worker never
    share one) and moved over `path` at the end; removed if writing fails."""
    tmp = tempfile.NamedTemporaryFile(mode, dir=os.path.dirname(path) or ".", prefix=os.path.basename(path) + ".",
                                      suffix=".part", delete=False, **kwargs)
    try:
        with tmp as f:
            yield f
        os.chmod(tmp.name, 0o644)  # tempfile creates it readable by its owner only (POSIX)
        os.replace(tmp.name, path)
    except BaseException:
        with contextlib.suppress(OSError):
            os.remove(tmp.name)
        raise


RUNS_LOCK = "_runs.lock"  # in the runs folder (runs_lock); "_": no run (Jobs.adopt_runs, runs.list_runs)
RUNS_LOCK_SECONDS = 300   # how long a process waits for it (it holds it for a listing and a few small files)


def runs_lock(runs_dir: str):
    """The lock of the files all runs share in the runs folder (runs/_viewer by mapping.install_viewer,
    runs.js by runs.write_index, a run's removal by runs.park_run): one process at a time. Two compute slots saving their
    runs at once both found the viewer's files missing or unread and moved their copies over them
    together, which Windows refuses while the other process has the file open (PermissionError: the
    job failed); and each wrote runs.js from its own listing, so the later could leave out the run of
    the other. An OS lock (filelock): a killed process releases it; filelock.Timeout after
    RUNS_LOCK_SECONDS."""
    from filelock import FileLock
    os.makedirs(runs_dir, exist_ok=True)
    return FileLock(os.path.join(runs_dir, RUNS_LOCK), timeout=RUNS_LOCK_SECONDS)


RUN_LOCKS = "_locks"  # in the runs folder: a lock file per tiled run in use (run_lock); "_": no run


def run_lock(runs_dir: str, run_id: str):
    """The lock of a tiled run in use (search._hold_run): runs/_locks/<run id>.lock, held by the process that
    computes the run. An OS lock (filelock: LockFileEx on Windows, flock on Linux), so a killed process frees it at
    once; never filelock's soft lock (fallback_to_soft=False), which a killed process would leave held. Shared by
    the process's threads (thread_local=False): a release from another thread than the one that took it ends the
    hold too. Its folder is made when the lock is taken."""
    from filelock import FileLock
    return FileLock(os.path.join(runs_dir, RUN_LOCKS, f"{run_id}.lock"), thread_local=False,
                    fallback_to_soft=False)


def _statements(script: str) -> Iterable[str]:
    """The SQL statements of a script, one by one (executescript would commit before it runs)."""
    current = ""
    for part in script.split(";"):
        current += part + ";"
        if sqlite3.complete_statement(current):
            if current.strip(" \t\r\n;"):
                yield current
            current = ""


WAL_PAUSES = (0.02, 0.05, 0.1, 0.2, 0.4, 0.8)  # seconds between the tries of a connection's opening (wal)


def mapped_elsewhere(error: sqlite3.Error) -> bool:
    """SQLite's SQLITE_IOERR_TRUNCATE ("disk I/O error"), which on Windows a connection's first statement gets for
    a moment after a process that used the database was killed: see wal."""
    return getattr(error, "sqlite_errorcode", None) == sqlite3.SQLITE_IOERR_TRUNCATE


def wal(db: sqlite3.Connection):
    """`PRAGMA journal_mode=WAL`, a new connection's first statement, tried again (WAL_PAUSES) after SQLite's
    SQLITE_IOERR_TRUNCATE ("disk I/O error"). That error is Windows': right after a process that used the database
    was killed (a quick task over its time, a cancelled job, the worker's stop, a stopped command of the test
    lock), a connection that finds itself the only one resets the database's shared-memory file, which Windows
    refuses while the process going away still has that file mapped. Measured 2026-11-23 with killed processes of
    up to 600 MB: errors up to 149 ms after the kill, none once the opening was tried again;
    `tests/test_web.py::test_quick_lane` met it in 5 of 46 runs. Any other error, and this one after the last
    pause, is raised, with the connection closed. The pauses run where the opening runs: in the web's thread pool
    for most calls, on the event loop itself where the web calls the queue directly (`web.quick`'s `quick_forget`
    on its error path, the app's end with `scheduler.stop()`, `osm_job`). Used by jobs.sqlite, accounts.sqlite,
    audit.sqlite and a country's manifest; the cache's index (_connect) and tools/test_lock.py, which wait for a
    locked database too, try again after the same error in their own loops."""
    for pause in (*WAL_PAUSES, None):
        try:
            db.execute("PRAGMA journal_mode=WAL")
            return
        except sqlite3.OperationalError as error:
            if pause is None or not mapped_elsewhere(error):
                db.close()
                raise
            time.sleep(pause)


def migrate(db: sqlite3.Connection, steps: List) -> int:
    """Bring a database of the data folder to its newest schema; returns its version.

    The schema version is PRAGMA user_version: steps[0] makes version 1, steps[1]
    version 2 and so on. Each step is an SQL script or a callable taking the connection.
    The missing steps run in one transaction (BEGIN IMMEDIATE, so two processes opening
    the database at once migrate it once); if one fails, the database stays as it was.
    A step is never changed once released: a change of the schema is a new step.
    """
    version = db.execute("PRAGMA user_version").fetchone()[0]
    if version >= len(steps):
        return version
    isolation, db.isolation_level = db.isolation_level, None  # our own BEGIN / COMMIT
    try:
        db.execute("BEGIN IMMEDIATE")
        try:
            version = db.execute("PRAGMA user_version").fetchone()[0]  # another process may have migrated
            for number, step in enumerate(steps[version:], version + 1):
                if callable(step):
                    step(db)
                else:
                    for statement in _statements(step):
                        db.execute(statement)
                db.execute(f"PRAGMA user_version = {number:d}")
            db.execute("COMMIT")
        except BaseException:
            db.execute("ROLLBACK")
            raise
    finally:
        db.isolation_level = isolation
    return max(version, len(steps))


def data_dir(arg: Optional[str] = None) -> str:
    """The data folder: --data-dir, else FINDALINE_DATA, else the folder of the scripts."""
    return os.path.abspath(arg or os.environ.get("FINDALINE_DATA") or os.path.dirname(os.path.abspath(__file__)))


def check_layout(cache_dir: str, mark: bool = True):
    """Stop with a clear message when the cache has another layout; mark a new cache (mark False: a missing or empty
    cache is left as it is, for a command that only reads: `cache status`)."""
    marker = os.path.join(cache_dir, "LAYOUT")
    if os.path.isdir(cache_dir) and os.listdir(cache_dir):
        found = open(marker).read().strip() if os.path.exists(marker) else "none"
        if found != str(LAYOUT):
            sys.exit(f"The cache in {cache_dir} has another layout ({found}, expected {LAYOUT}). "
                     "Delete that folder (everything is downloaded again when needed), or keep only "
                     "what you need after moving it to the new layout (see cache.py).")
        return
    if not mark:
        return
    os.makedirs(cache_dir, exist_ok=True)
    with open(marker, "w") as f:
        f.write(f"{LAYOUT}\n")


def new_work(data: str) -> str:
    """A fresh work folder for one search."""
    path = os.path.join(data, "work", f"{datetime.now():%Y%m%d-%H%M%S}-{os.getpid()}")
    os.makedirs(path, exist_ok=True)
    return path


def remove_stale_parts(cache_dir: str, days: float = 1.0) -> int:
    """Delete the temporary files of downloads (*.part: replacing, sources._part, orthophoto tiles)
    not written to for `days`: left by a process killed while writing. Returns their number."""
    limit, removed = time.time() - days * 86400, 0
    for folder, _, names in os.walk(cache_dir):
        for name in names:
            if name.endswith(".part"):
                path = os.path.join(folder, name)
                with contextlib.suppress(OSError):  # gone meanwhile, or still open (Windows)
                    if os.path.getmtime(path) < limit:
                        os.remove(path)
                        removed += 1
    return removed


def remove_work(path: str):
    try:
        shutil.rmtree(path)
    except OSError as e:  # e.g. a memory-mapped grid still open on Windows
        print(f"Could not delete the work folder {path}: {e}")


def now_iso(ago: float = 0) -> str:
    """The time now (or `ago` seconds before) in UTC with its offset, as the databases store it."""
    return (datetime.now(timezone.utc) - timedelta(seconds=ago)).isoformat(timespec="seconds")


def utc_iso(value: Optional[str]) -> Optional[str]:
    """A stored time in UTC with its offset; one without an offset (stored before) is the local
    time of this process (UTC in the container). Anything else is returned as it is."""
    if not value:
        return value
    try:
        moment = datetime.fromisoformat(value)
    except ValueError:
        return value
    return moment.astimezone(timezone.utc).isoformat(timespec="seconds")


def utc_columns(db: sqlite3.Connection, columns: Dict[str, Iterable[str]],
                json_columns: Optional[Dict[tuple, Iterable[str]]] = None):
    """A migration step: the times of these columns (and of these keys of JSON columns) in UTC
    (utc_iso); a table that does not exist is skipped."""
    tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    for table, names in columns.items():
        if table not in tables:
            continue
        for name in names:
            rows = db.execute(f"SELECT rowid, {name} FROM {table} WHERE {name} IS NOT NULL").fetchall()
            db.executemany(f"UPDATE {table} SET {name} = ? WHERE rowid = ?",
                           [(utc_iso(value), rowid) for rowid, value in rows if utc_iso(value) != value])
    for (table, name), keys in (json_columns or {}).items():
        if table not in tables:
            continue
        changed = []
        for rowid, text in db.execute(f"SELECT rowid, {name} FROM {table} WHERE {name} IS NOT NULL").fetchall():
            try:
                data = json.loads(text)
            except ValueError:
                continue
            if not isinstance(data, dict) or not any(isinstance(data.get(k), str) for k in keys):
                continue
            new = {**data, **{k: utc_iso(data[k]) for k in keys if isinstance(data.get(k), str)}}
            if new != data:
                changed.append((json.dumps(new), rowid))
        db.executemany(f"UPDATE {table} SET {name} = ? WHERE rowid = ?", changed)


def http_headers() -> Dict[str, str]:
    """Headers of every request to a data service: one User-Agent naming the app and who runs it.

    A public site (FINDALINE_PUBLIC_URL, set by `worker --public`) gives its address, anything
    else says "self-hosted"; FINDALINE_CONTACT adds the operator's contact, as the Nominatim and
    Overpass usage policies ask of an application with many users.
    """
    def one_line(name: str) -> str:  # no line breaks in a header
        return " ".join(os.environ.get(name, "").split())
    site, contact = one_line("FINDALINE_PUBLIC_URL"), one_line("FINDALINE_CONTACT")
    agent = f"{USER_AGENT}; {'+' + site if site else 'self-hosted'}"
    return {"User-Agent": f"{agent}; contact: {contact})" if contact else agent + ")"}


def clean_url(url: Optional[str]) -> Optional[str]:
    """The URL without API keys: the values of key and token parameters, of a signed URL's parameters (_unsigned:
    AWS signature version 4's X-Amz-*, Cloudflare R2's signed downloads), and the values of the service keys
    wherever they are (settings.redact)."""
    if not url:
        return url
    from settings import redact
    return redact(_unsigned(re.sub(r"((?:api_?key|key|token)=)[^&]+", r"\1...", url, flags=re.I)))


# A signed URL's parameters (AWS signature version 4: X-Amz-Credential, X-Amz-Signature, X-Amz-Security-Token and
# the other X-Amz-*; the older Signature=), also URL-encoded once (%3D for =)
SIGNED_PARAMETER = re.compile(r"((?:X-Amz-[A-Za-z-]+|Signature)(?:=|%3D))[^&\s'\"()<>]+", re.I)


def _unsigned(text: str) -> str:
    """text with the values of signed URLs' parameters masked."""
    return SIGNED_PARAMETER.sub(r"\1...", text)


def clean_error(error) -> str:
    """The message of an error (or a text) with the query strings of its URLs cut off.

    requests puts the whole URL into its errors ("... for url: https://...?API_Key=..."),
    and these messages reach the terminal, job events and the web page; a key or token
    in a query must not. A query is "?" followed by text with "=" and no spaces. The values of
    the service keys are masked wherever they are (settings.redact: a server may echo one).
    """
    from settings import redact
    return redact(_unsigned(re.sub(r"\?[^\s'\"()<>?]*=[^\s'\"()<>]*", "?...", str(error))))


def _split(cache_dir: str, path: str):
    rel = os.path.relpath(path, cache_dir).replace("\\", "/")
    top, _, inner = rel.partition("/")
    return top, inner


def relative(cache_dir: str, path: str) -> str:
    """A path in the cache as stored in runs and listings: relative, with /."""
    return os.path.relpath(path, cache_dir).replace("\\", "/")


def _connect(cache_dir: str, top: str) -> sqlite3.Connection:
    os.makedirs(os.path.join(cache_dir, top), exist_ok=True)
    db = sqlite3.connect(os.path.join(cache_dir, top, "index.sqlite"), timeout=60)
    # Switching a new database to WAL fails at once ("locked", no busy wait) while another
    # connection switches it too (threads or searches downloading at the same time): wait for it. The same wait
    # after Windows' error of a moment after a process that used the index was killed (mapped_elsewhere: a
    # cancelled search's, a quick task's over its time), within this loop's own bound: about 10 s, where wal() gives
    # up after 1.6 s, so such an error that stays (a failing disk) is raised that much later
    for attempt in range(100):
        try:
            if db.execute("PRAGMA journal_mode").fetchone()[0].lower() != "wal":
                db.execute("PRAGMA journal_mode=WAL")
            break
        except sqlite3.OperationalError as e:
            if ("locked" not in str(e) and not mapped_elsewhere(e)) or attempt == 99:
                raise
            time.sleep(0.05 + 0.1 * attempt / 100)
    db.execute(SCHEMA)
    return db


def _sha256(path: str) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def record(cache_dir: str, path: str, status: str = "ok", url: Optional[str] = None,
           etag: Optional[str] = None, last_modified: Optional[str] = None,
           source_date: Optional[str] = None, processing: int = 1):
    """Note a downloaded file (or that the service has no data for it)."""
    record_many(cache_dir, [path], status, url, etag, last_modified, source_date, processing)


def record_many(cache_dir: str, paths: Iterable[str], status: str = "ok", url: Optional[str] = None,
                etag: Optional[str] = None, last_modified: Optional[str] = None,
                source_date: Optional[str] = None, processing: int = 1):
    by_top: Dict[str, List[str]] = {}
    for path in paths:
        top, inner = _split(cache_dir, path)
        by_top.setdefault(top, []).append((path, inner))
    now = now_iso()
    for top, items in by_top.items():
        with _connect(cache_dir, top) as db:
            rows = []
            for path, inner in items:
                sha = _sha256(path) if status == "ok" else None
                old = db.execute("SELECT status, sha256, fetched_at, last_used_at FROM files WHERE path = ?",
                                 (inner,)).fetchone()
                # The same content again: only the check time changes
                fetched = old[2] if old and old[0] == status and old[1] == sha and old[2] else now
                rows.append((inner, status, clean_url(url), fetched, now, (old and old[3]) or now, etag,
                             last_modified, sha, source_date, processing))
            db.executemany("INSERT OR REPLACE INTO files VALUES (?,?,?,?,?,?,?,?,?,?,?)", rows)
        db.close()


def reencoded(cache_dir: str, path: str):
    """Note that a cached file was written again with the same data in another encoding (sources.layer.reencode):
    its sha256 is the new file's; fetched_at, checked_at, the ETag and the rest of the row stay as they are, so
    nothing is fetched or checked again because of it. A file with no row gets none."""
    top, inner = _split(cache_dir, path)
    with _connect(cache_dir, top) as db:
        db.execute("UPDATE files SET sha256 = ? WHERE path = ? AND status = 'ok'", (_sha256(path), inner))
    db.close()


def checked(cache_dir: str, paths: Iterable[str]):
    """Note that files were checked and are still current."""
    now = now_iso()
    by_top: Dict[str, List[str]] = {}
    for path in paths:
        top, inner = _split(cache_dir, path)
        by_top.setdefault(top, []).append(inner)
    for top, inners in by_top.items():
        with _connect(cache_dir, top) as db:
            db.executemany("UPDATE files SET checked_at = ? WHERE path = ?", [(now, i) for i in inners])
        db.close()


def forget(cache_dir: str, paths: Iterable[str]):
    """Delete files and their rows (e.g. a sheet replaced by a newer survey), a count's row too (counts)."""
    for path in paths:
        if os.path.exists(path):
            os.remove(path)
        top, inner = _split(cache_dir, path)
        with _connect(cache_dir, top) as db:
            db.execute("DELETE FROM files WHERE path = ?", (inner,))
            try:
                db.execute("DELETE FROM counts WHERE path = ?", (inner,))
            except sqlite3.OperationalError as e:  # an index without the table (every source without a stack)
                if "no such table" not in str(e):
                    raise
        db.close()


# A block's count of valid pixels (sources/layers/stack.py: the cover of a stack's lower member), in a table of its own
# beside `files` in the top folder's index.sqlite, made on first use and only by the code of a stack's upper member, so
# the index of every other source keeps today's schema and `files` its 11 columns (older code inserts its rows by
# position). A count holds the size and the time of the file it was taken from and is ignored when they differ: older
# code replaces a block or forgets its row without knowing the table, and the count never outlives its file
COUNTS_SCHEMA = """CREATE TABLE IF NOT EXISTS counts (
    path TEXT PRIMARY KEY,      -- relative to the top-level folder, with /, as in files
    valid INTEGER NOT NULL,     -- pixels with data
    pixels INTEGER NOT NULL,    -- pixels of the file
    size INTEGER NOT NULL, mtime_ns INTEGER NOT NULL)  -- of the file counted"""


def _file_stats(paths: Sequence[str]) -> Dict[str, Optional[tuple]]:
    """(size, mtime_ns) of each file from one listing of each folder (os.scandir: on a share a question per file
    takes a round trip), None for a file that is not there."""
    out: Dict[str, Optional[tuple]] = {p: None for p in paths}
    folders: Dict[str, Dict[str, str]] = {}
    for path in paths:
        folders.setdefault(os.path.dirname(path), {})[os.path.normcase(os.path.basename(path))] = path
    for folder, names in folders.items():
        try:
            with os.scandir(folder or ".") as found:
                for entry in found:
                    path = names.get(os.path.normcase(entry.name))
                    if path is not None and entry.is_file():
                        st = entry.stat()
                        out[path] = (st.st_size, st.st_mtime_ns)
        except OSError:  # no such folder: none of its files
            continue
    return out


def store_counts(cache_dir: str, found: Dict[str, tuple]):
    """Store the counts of files (path -> (valid, pixels)) with the size and time of each file as it is now."""
    stats = _file_stats(list(found))
    by_top: Dict[str, list] = {}
    for path, (valid, pixels) in found.items():
        if stats[path] is not None:
            top, inner = _split(cache_dir, path)
            by_top.setdefault(top, []).append((inner, int(valid), int(pixels), *stats[path]))
    for top, rows in by_top.items():
        with _connect(cache_dir, top) as db:
            db.execute(COUNTS_SCHEMA)
            db.executemany("INSERT OR REPLACE INTO counts VALUES (?,?,?,?,?)", rows)
        db.close()


def counts(cache_dir: str, paths: Sequence[str], take: Callable[[str], Optional[tuple]]) -> List[Optional[tuple]]:
    """(valid, pixels) of each file, in the order of paths: the stored count while the file is the one it was taken
    from, else take(path) (the file read; its bytes never change) stored then; None for a file that is not there (or
    that take gives None for). One connection and one listing of each folder for all of them."""
    paths = list(paths)
    stats = _file_stats(paths)
    out: List[Optional[tuple]] = [None] * len(paths)
    by_top: Dict[str, List[int]] = {}
    for k, path in enumerate(paths):
        if stats[path] is not None:
            by_top.setdefault(_split(cache_dir, path)[0], []).append(k)
    for top, ks in by_top.items():
        fresh = []
        with _connect(cache_dir, top) as db:
            db.execute(COUNTS_SCHEMA)
            for k in ks:
                inner = _split(cache_dir, paths[k])[1]
                row = db.execute("SELECT valid, pixels, size, mtime_ns FROM counts WHERE path = ?", (inner,)).fetchone()
                if row is not None and (row[2], row[3]) == stats[paths[k]]:
                    out[k] = (row[0], row[1])
                    continue
                taken = take(paths[k])
                if taken is not None:
                    out[k] = (int(taken[0]), int(taken[1]))
                    fresh.append((inner, out[k][0], out[k][1], *stats[paths[k]]))
                if len(fresh) >= COUNTS_BATCH:  # stored as they are taken: a stop keeps what was counted (F2)
                    db.executemany("INSERT OR REPLACE INTO counts VALUES (?,?,?,?,?)", fresh)
                    db.commit()
                    fresh.clear()
            db.executemany("INSERT OR REPLACE INTO counts VALUES (?,?,?,?,?)", fresh)
        db.close()
    return out


# Counts taken (a file read each: about 8 ms a 1 m block) that cache.counts stores at once, in one transaction
COUNTS_BATCH = 50


def _dicts(db: sqlite3.Connection, query: str, args: Sequence = ()) -> List[Dict]:
    """The rows a query on an index gives, as dicts."""
    db.row_factory = sqlite3.Row
    return [dict(r) for r in db.execute(query, args)]


def info(cache_dir: str, path: str, read: Optional[Callable] = None) -> Optional[Dict]:
    """The index row of a file, as a dict (None if it has none). read: a reading door, read(index file, ask) ->
    ask(connection) or an empty answer without the file or its table (update._query: read-only, makes nothing),
    instead of the index's writing connection (_connect: makes the folder, the file and the table, switches to WAL)."""
    top, inner = _split(cache_dir, path)
    if read is not None:
        found = read(os.path.join(cache_dir, top, "index.sqlite"),
                     lambda db: _dicts(db, "SELECT * FROM files WHERE path = ?", (inner,))) or []
        return found[0] if found else None
    with _connect(cache_dir, top) as db:
        db.row_factory = sqlite3.Row
        row = db.execute("SELECT * FROM files WHERE path = ?", (inner,)).fetchone()
    db.close()
    return dict(row) if row else None


def rows(cache_dir: str, top: str, read: Optional[Callable] = None) -> List[Dict]:
    """All index rows of a top-level folder; "path" is relative to cache_dir. read: a reading door, as info's."""
    if not os.path.exists(os.path.join(cache_dir, top, "index.sqlite")):
        return []
    if read is not None:
        found = read(os.path.join(cache_dir, top, "index.sqlite"), lambda db: _dicts(db, "SELECT * FROM files")) or []
    else:
        with _connect(cache_dir, top) as db:
            db.row_factory = sqlite3.Row
            found = [dict(r) for r in db.execute("SELECT * FROM files")]
        db.close()
    for row in found:
        row["path"] = f"{top}/{row['path']}"
    return found


def age_days(timestamp: Optional[str]) -> float:
    """Days since an index time (infinite for none)."""
    if not timestamp:
        return float("inf")
    return (datetime.now(timezone.utc) - datetime.fromisoformat(timestamp)) / timedelta(days=1)


def stale(row: Optional[Dict], ttl: Optional[int], update: Optional[str]) -> bool:
    """Whether an update ("stale" or "all") checks a file of an index row again.

    ttl: days between checks of data that can change; None for data that never changes.
    """
    if not update or ttl is None or row is None:
        return False
    if update == "all":
        return True
    limit = MISSING_TTL_DAYS if row["status"] == "missing" else ttl
    return age_days(row["checked_at"]) > limit


def due(cache_dir: str, path: str, processing: int = 1, update: Optional[str] = None,
        ttl: Optional[int] = None) -> bool:
    """Whether a file has to be downloaded: not there yet, or to be checked again (stale)."""
    return due_many(cache_dir, [path], processing, update, ttl)[0]  # one connection, not two


def due_many(cache_dir: str, paths: Iterable[str], processing: int = 1, update: Optional[str] = None,
             ttl: Optional[int] = None,
             exists: Optional[Callable[[List[str]], List[bool]]] = None) -> List[bool]:
    """due() of each of many files (the tiles of a layer), in their order: the same answers, with
    one connection per top-level folder instead of two per file (stale() reads the status and
    checked_at of the row).

    exists: how the files are asked about, None for os.path.exists of each as ever; else a callable giving that
    answer for each of a list of paths (sources.indexes.versions.existing: one listing of a folder instead of a
    question a file). The tiles of a whole area on a network share: Utah's 207 897 took 463 s file by file and
    38 s by folder (docs/performance.md, "The check of cached tiles"); tools/area_download.py asks so."""
    paths = list(paths)
    answers: List[Optional[bool]] = [None] * len(paths)
    by_top: Dict[str, List[int]] = {}
    for k, path in enumerate(paths):
        by_top.setdefault(_split(cache_dir, path)[0], []).append(k)
    for top, ks in by_top.items():
        there = dict(zip(ks, exists([paths[k] for k in ks]))) if exists is not None else {}
        db = _connect(cache_dir, top)
        try:
            for k in ks:
                inner = _split(cache_dir, paths[k])[1]
                if _state(db, paths[k], inner, processing, there.get(k)) is None:
                    answers[k] = True
                elif not update or ttl is None:
                    answers[k] = False  # stale() without looking at the row
                else:
                    row = db.execute("SELECT status, checked_at FROM files WHERE path = ?", (inner,)).fetchone()
                    answers[k] = stale({"status": row[0], "checked_at": row[1]} if row else None, ttl, update)
        finally:
            db.close()
    return answers


def _state(db: sqlite3.Connection, path: str, inner: str, processing: int,
           there: Optional[bool] = None) -> Optional[str]:
    """state() on an open connection to the index of the file's top-level folder; a file adopted
    (one without a row) is committed at once, as state() does. there: whether the file exists, when the
    caller asked already (due_many's `exists`); None: asked here. The caller's answer may be a minute old (the
    folders of a whole area listed first): a file gone since, with no row, is to be downloaded, not an error;
    one with an "ok" row counts as there until the next question."""
    row = db.execute("SELECT status, processing FROM files WHERE path = ?", (inner,)).fetchone()
    if row and row[1] is not None and row[1] != processing:
        return None  # made by another version of the processing: fetch again
    if os.path.exists(path) if there is None else there:
        if row is None:  # a file without a row is adopted
            try:
                seconds = os.path.getmtime(path)
            except FileNotFoundError:
                if there is None:
                    raise
                return None  # listed, and deleted before its turn here
            mtime = datetime.fromtimestamp(seconds, timezone.utc).isoformat(timespec="seconds")
            with db:
                db.execute("INSERT INTO files (path, status, fetched_at, checked_at, processing) "
                           "VALUES (?, 'ok', ?, ?, ?)", (inner, mtime, mtime, processing))
        return "ok"
    return "missing" if row and row[0] == "missing" else None


def state(cache_dir: str, path: str, processing: int = 1) -> Optional[str]:
    """"ok", "missing" (the service has no data there) or None (to be downloaded)."""
    top, inner = _split(cache_dir, path)
    db = _connect(cache_dir, top)
    try:
        return _state(db, path, inner, processing)
    finally:
        db.close()


def states(cache_dir: str, paths: Iterable[str], processing: int = 1,
           exists: Optional[Callable[[List[str]], List[bool]]] = None) -> List[Optional[str]]:
    """state() of each of many files (the tiles of a layer), in their order: the same answers on
    one connection per top-level folder instead of one per file. exists: as due_many's (a stack's cover over an
    area download's grid: sources.layer.EXISTING, one listing of a folder instead of a question a file)."""
    paths = list(paths)
    answers: List[Optional[str]] = [None] * len(paths)
    by_top: Dict[str, List[int]] = {}
    for k, path in enumerate(paths):
        by_top.setdefault(_split(cache_dir, path)[0], []).append(k)
    for top, ks in by_top.items():
        there = dict(zip(ks, exists([paths[k] for k in ks]))) if exists is not None else {}
        db = _connect(cache_dir, top)
        try:
            for k in ks:
                answers[k] = _state(db, paths[k], _split(cache_dir, paths[k])[1], processing, there.get(k))
        finally:
            db.close()
    return answers


def count_missing(cache_dir: str, paths: Iterable[str]) -> int:
    """How many of the files (the tiles of a layer) the service has no data for: the rows "missing", one query
    per top-level folder (tools/area_download.py counts a whole area's at the end of a pass)."""
    by_top: Dict[str, set] = {}
    for path in paths:
        top, inner = _split(cache_dir, path)
        by_top.setdefault(top, set()).add(inner)
    count = 0
    for top, inners in by_top.items():
        db = _connect(cache_dir, top)
        try:
            rows = db.execute("SELECT path FROM files WHERE status = 'missing'")
            count += sum(1 for (inner,) in rows if inner in inners)
        finally:
            db.close()
    return count


def missing_under(cache_dir: str, folder: str) -> List[str]:
    """The files of a folder (relative to the cache, with /) recorded "missing" (the service has none there), as full
    paths: a stack's cover when the first member's index cannot be reached (sources/layers/stack.py)."""
    top, _, inner = folder.partition("/")
    if not os.path.exists(os.path.join(cache_dir, top, "index.sqlite")):
        return []
    db = _connect(cache_dir, top)
    try:
        found = db.execute("SELECT path FROM files WHERE status = 'missing' AND substr(path, 1, ?) = ?",
                           (len(inner) + 1, inner + "/")).fetchall()
    finally:
        db.close()
    return [os.path.join(cache_dir, top, *path.split("/")) for (path,) in found]


def touch(cache_dir: str, paths: Iterable[str],
          checksums: Optional[Dict[str, Optional[str]]] = None) -> Dict[str, Optional[str]]:
    """Mark files as used now; return the range of their fetch times (oldest, newest). checksums: filled with each
    file's stored sha256 by its path relative to the cache (relative()), None where the index has none (a file
    adopted by hand), read in the same query as its fetch time, in the transaction of the update of last_used_at (a
    run's record, identity_of). This is the note after the read: prepare_layer and the water mask note the files
    before the read too (sources.mosaic.noted_before, with each file's identity on disk) and keep a checksum only
    where both notes agree (read_window)."""
    by_top: Dict[str, List[str]] = {}
    for path in paths:
        top, inner = _split(cache_dir, path)
        by_top.setdefault(top, []).append(inner)
    now, fetched = now_iso(), []
    for top, inners in by_top.items():
        with _connect(cache_dir, top) as db:
            db.executemany("UPDATE files SET last_used_at = ? WHERE path = ?", [(now, i) for i in inners])
            for inner in inners:
                row = db.execute("SELECT fetched_at, sha256 FROM files WHERE path = ?", (inner,)).fetchone()
                if row and row[0]:
                    fetched.append(row[0])
                if checksums is not None:
                    checksums[f"{top}/{inner}"] = (row[1] or None) if row else None
        db.close()
    return {"oldest": min(fetched, default=None), "newest": max(fetched, default=None)}


def stored_checksums(cache_dir: str, paths: Sequence[str]) -> List[Optional[str]]:
    """The stored sha256 of each file (paths relative to the cache, with /), in their order, None where the index
    has no row or no checksum; writes no row (it opens the index through _connect, as every lookup does), one
    connection per top-level folder, none for a folder without an index (a run's record: the OSM tiles of its
    coastline and of its area, a layer's files before the read: sources.mosaic.noted_before)."""
    answers: List[Optional[str]] = [None] * len(paths)
    by_top: Dict[str, List[int]] = {}
    for k, path in enumerate(paths):
        by_top.setdefault(path.partition("/")[0], []).append(k)
    for top, ks in by_top.items():
        if not os.path.isfile(os.path.join(cache_dir, top, "index.sqlite")):
            continue
        db = _connect(cache_dir, top)
        try:
            for k in ks:
                row = db.execute("SELECT sha256 FROM files WHERE path = ?", (paths[k].partition("/")[2],)).fetchone()
                answers[k] = (row[0] or None) if row else None
        finally:
            db.close()
    return answers


def file_identity(path: str) -> Optional[Dict]:
    """A run's record of a local file it read (--elevation-file, --surface-file, --slope-file): its size and its
    modification time (UTC, ISO, seconds, as run.json's `created`), never a hash of the file; None when it cannot be
    read now."""
    try:
        stat = os.stat(path)
    except OSError:
        return None
    return {"size": stat.st_size,
            "modified": datetime.fromtimestamp(stat.st_mtime, timezone.utc).isoformat(timespec="seconds")}


def identity_of(paths: Sequence[str], checksums: Dict[str, Optional[str]]) -> Dict[str, List[Optional[str]]]:
    """A data entry's `identity` (a run's record of the data it read, never in the public export: runs.public_meta):
    the stored sha256 of each of its paths, parallel to them (touch's checksums), null where not known."""
    return {"sha256": [checksums.get(p) for p in paths]}
