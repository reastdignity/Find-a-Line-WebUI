"""
A read-only inventory of a folder of rasters (run by hand, not by the app): every file hashed, its TIFF header
recorded and every block of its full-resolution band decoded, one JSON line per file, so that a large folder of
GeoTIFFs (a provider's downloads, the only copy) is known file by file before anything is cut from it.

    python tools/raster_inventory.py scan <folder> --out <file.jsonl> [--include GLOB ...] [--exclude GLOB ...]
           [--first-written A B] [--threads N] [--max-memory-gb G] [--no-decode] [--limit N]
    python tools/raster_inventory.py summary <file.jsonl> [--json]

`scan` lists every file below <folder> (its name: the path below the folder, forward slashes; --include and
--exclude are fnmatch patterns on that name, letters in either case, every file when no --include is given) and
appends one line per file to --out, flushed as the file ends:

    {"name", "bytes", "mtime" (UTC, seconds, Z), "magic": "tiff" | "bigtiff" | "zeros" | "other", "sha256",
     "header": {"crs", "width", "height", "res", "origin" (left and top edge), "dtype", "bands", "nodata",
                "area_or_point", "compression", "predictor", "tiled", "block", "overviews", "bigtiff"} | null,
     "blocks": {"total", "sparse", "failed", "zero"} | null, "values": {"min", "max", "valid_share"} | null,
     "decode": "ok" | "failed" | "skipped", "error": the first error (one line) | null, "seconds"}

- Read-only: a file is opened for reading only (Python's "rb", rasterio's "r" with the GTiff driver alone);
  GDAL_PAM_ENABLED=NO (no .aux.xml beside a file), GDAL_NUM_THREADS=1 (an error inside one of GDAL's own threads
  could go unseen) and GDAL_DISABLE_READDIR_ON_OPEN=EMPTY_DIR (a folder of 60 000 files is not listed at every
  open; external .ovr files are therefore not seen) are set before rasterio is imported when the tool runs as a
  script, and for the time of scan() when it is called from Python (then restored, as the rasterio logger is).
  --out inside the scanned folder is refused before any file is read. Nothing is written but --out.
- One read of the bytes: a file whose bytes and DECODE_RESERVE fit in --max-memory-gb is read once; its sha256 is
  taken from those bytes and the decode works on them (rasterio.MemoryFile, which uses the bytes without a copy).
  A larger file is hashed in chunks of CHUNK bytes and then decoded from disk: it is read twice. --threads files are
  in flight at once; each holds its bytes (or a chunk) plus DECODE_RESERVE for the block being decoded, and a file
  starts only when the sum stays within the bound (files start in their order; a big file waits for the others:
  the scan runs fewer threads rather than exceed the bound). A block wider than BLOCK_CAP bytes decoded (a strip of
  a whole image) is read in parts of rows, still counted as one block.
- Every block: the full-resolution band 1 is read block by block (the file's own tiles, a striped file's strips),
  overviews never. A block is "sparse", and not decoded, when the file gives no bytes for it: its offset or byte
  count is 0, read from GDAL's TIFF metadata items BLOCK_OFFSET_<x>_<y> and BLOCK_SIZE_<x>_<y> of band 1 (x the
  column, y the row of blocks; a strip is x 0; right for tiled, striped and BigTIFF files alike). GDAL itself takes
  a block as sparse only when it has no offset, and returns nodata for it without an error. A block whose read
  raises, or during whose read GDAL reports an error that rasterio only logs (a record of the "rasterio" loggers
  at INFO or above, caught per thread), is "failed"; the first error's text is kept and the scan goes on with the
  next block. A block that decodes to nothing but 0.0 counts in "zero". An uncompressed file has no checksum of
  its own: a zeroed stretch inside it decodes without an error and shows only in "zero" (and in its values).
- "decode" is "ok" only when every block was decoded and none failed: a sparse block makes it "failed" too (its
  error names the block when nothing else failed). "skipped" with --no-decode, and for a file whose header cannot
  be read (magic "zeros" or "other", a TIFF GDAL cannot open): header, blocks and values are null then, and
  "error" says why.
- Values: the band's minimum and maximum over the valid pixels (finite and not the file's nodata) and their share
  of all the band's pixels (a sparse or failed block's pixels count as not valid); min and max are null when no
  pixel is valid; "values" is null when no block was decoded. A NaN or infinite nodata is written as null.
- Resumable and stoppable: a second scan with the same --out skips a file whose last line has the same bytes and
  mtime and a sha256 (a file that could not be read, its error in the line and its sha256 null, is read again; a
  later line of a name replaces an earlier one; a torn last line is ignored and the next line starts on a line of
  its own). An error of one file ends in its line, never in the scan. Ctrl-C stops the files in flight at their next block and keeps every line written (a stopped
  file gets no line). Order: --first-written A B (UTC ISO times) takes the files modified between A and B first,
  each group by name. A progress line on stderr every PROGRESS_FILES files or PROGRESS_SECONDS: files done and
  left, GB read, MB/s, the count that is not "ok".

`summary` reads an inventory (finished or still written) and prints: files and bytes by magic and by decode; the
blocks' totals; the header variety (count per crs, res, dtype, nodata, compression, predictor, tiled, block,
bigtiff, area_or_point); per crs and res the distinct origins modulo the 2 km tile (TILE) and modulo the pixel
(whether the edges fall on multiples of the pixel); the files that are not "ok" with why (at most LIST_MAX, then a
count; --json prints every number and every name as JSON). The text is ASCII.

It imports rasterio and numpy, nothing of the project, and makes no request.
"""

import argparse
import concurrent.futures as cf
import datetime as dt
import fnmatch
import hashlib
import json
import logging
import math
import os
import sys
import threading
import time
from collections import Counter, defaultdict
from typing import Callable, Dict, Iterable, List, Optional, Sequence, Tuple

# No side files, one GDAL thread, no folder listing at every open: as a script before rasterio (GDAL) is loaded;
# called from Python, for the time of scan() (`gdal_settings`), so that importing the module changes nothing.
GDAL_SETTINGS = {"GDAL_PAM_ENABLED": "NO", "GDAL_NUM_THREADS": "1", "GDAL_DISABLE_READDIR_ON_OPEN": "EMPTY_DIR"}
if __name__ == "__main__":
    os.environ.update(GDAL_SETTINGS)

import numpy as np  # noqa: E402
import rasterio  # noqa: E402
from rasterio.io import MemoryFile  # noqa: E402
from rasterio.windows import Window  # noqa: E402

THREADS = 4
MAX_MEMORY_GB = 8.0
CHUNK = 16 * 2**20              # a hashing read of a file decoded from disk
BLOCK_CAP = 64 * 2**20          # the most bytes of values decoded at once (a larger block is read in parts of rows)
DECODE_RESERVE = 4 * BLOCK_CAP  # a file's decode beside its bytes: the values, the masks and GDAL's buffers (estimate)
PROGRESS_FILES = 100
PROGRESS_SECONDS = 60.0
TILE = 2000.0                   # the mirror's tile (metres): origins are printed modulo it
LIST_MAX = 50
MAGICS = ("tiff", "bigtiff", "zeros", "other")


class Stopped(Exception):
    """The scan was asked to stop (Ctrl-C): the file in flight gets no line."""


# ---------------------------------------------------------------------------------------------------------- files

def utc_text(seconds: float) -> str:
    """A modification time as UTC ISO text with whole seconds and Z."""
    return dt.datetime.fromtimestamp(int(seconds), tz=dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_utc(text: str) -> float:
    """UTC ISO text (Z or an offset; without one taken as UTC) as seconds since the epoch."""
    value = dt.datetime.fromisoformat(text.strip().replace("Z", "+00:00"))
    if value.tzinfo is None:
        value = value.replace(tzinfo=dt.timezone.utc)
    return value.timestamp()


def _matches(name: str, patterns: Sequence[str]) -> bool:
    low = name.lower()
    return any(fnmatch.fnmatchcase(low, p.lower()) for p in patterns)


def _inside(path: str, folder: str) -> bool:
    path, folder = os.path.normcase(os.path.realpath(path)), os.path.normcase(os.path.realpath(folder))
    try:
        return os.path.commonpath([path, folder]) == folder
    except ValueError:      # another drive
        return False


def list_files(folder: str, include: Sequence[str] = (), exclude: Sequence[str] = ()) -> List[dict]:
    """Every file below `folder` that the patterns let through: name, path, bytes, mtime (text) and its seconds."""
    found = []
    for root, dirs, names in os.walk(folder):
        dirs.sort()
        for base in names:
            path = os.path.join(root, base)
            name = os.path.relpath(path, folder).replace(os.sep, "/")
            if include and not _matches(name, include):
                continue
            if exclude and _matches(name, exclude):
                continue
            st = os.stat(path)
            found.append({"name": name, "path": path, "bytes": st.st_size, "mtime": utc_text(st.st_mtime),
                          "mtime_s": int(st.st_mtime)})
    return found


def order_files(files: List[dict], first_written: Optional[Tuple[float, float]] = None) -> List[dict]:
    """By name; with `first_written` (seconds from, to) the files modified between them first, each group by name."""
    files = sorted(files, key=lambda f: f["name"])
    if not first_written:
        return files
    low, high = first_written
    first = [f for f in files if low <= f["mtime_s"] <= high]
    return first + [f for f in files if not low <= f["mtime_s"] <= high]


def read_inventory(path: str) -> Dict[str, dict]:
    """The last line of every name in an inventory; a line that does not parse (a torn last line) is skipped."""
    lines: Dict[str, dict] = {}
    if not os.path.exists(path):
        return lines
    with open(path, encoding="utf-8") as f:
        for text in f:
            try:
                row = json.loads(text)
            except ValueError:
                continue
            if isinstance(row, dict) and "name" in row:
                lines[row["name"]] = row
    return lines


def magic_of(head: bytes) -> str:
    """What a file's first 16 bytes say: a classic TIFF, a BigTIFF, all zero, or anything else."""
    if len(head) >= 16 and not any(head[:16]):
        return "zeros"
    if head[:4] in (b"II*\x00", b"MM\x00*"):
        return "tiff"
    if head[:4] in (b"II+\x00", b"MM\x00+"):
        return "bigtiff"
    return "other"


# ------------------------------------------------------------------------------------------- GDAL's logged errors

class _ThreadErrors(logging.Handler):
    """Collects the rasterio loggers' records (INFO and above) of the threads that asked for it."""

    def __init__(self):
        super().__init__(level=logging.INFO)
        self._lists: Dict[int, List[str]] = {}
        self._lock = threading.Lock()

    def start(self) -> List[str]:
        caught: List[str] = []
        with self._lock:
            self._lists[threading.get_ident()] = caught
        return caught

    def stop(self) -> None:
        with self._lock:
            self._lists.pop(threading.get_ident(), None)

    def emit(self, record: logging.LogRecord) -> None:
        with self._lock:
            caught = self._lists.get(record.thread)
        if caught is not None:
            try:
                caught.append(record.getMessage())
            except Exception:
                caught.append(str(record.msg))


_ERRORS = _ThreadErrors()


class gdal_settings:
    """While it lasts GDAL_SETTINGS are in the environment and the collector hangs on the "rasterio" logger (GDAL's
    errors arrive there at INFO); the environment, the logger's level and its handlers are as they were afterwards."""

    def __enter__(self):
        self.env = {k: os.environ.get(k) for k in GDAL_SETTINGS}
        os.environ.update(GDAL_SETTINGS)
        self.logger = logging.getLogger("rasterio")
        self.level = self.logger.level
        self.added = _ERRORS not in self.logger.handlers
        if self.added:
            self.logger.addHandler(_ERRORS)
        if self.logger.getEffectiveLevel() > logging.INFO:
            self.logger.setLevel(logging.INFO)
        return self

    def __exit__(self, *exc):
        if self.added:
            self.logger.removeHandler(_ERRORS)
        self.logger.setLevel(self.level)
        for key, value in self.env.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        return False


def _one_line(text: str) -> str:
    return " ".join(str(text).split())


def _error_text(exc: BaseException) -> str:
    """The deepest cause of a rasterio error (GDAL's own words), one line."""
    root = exc
    seen = set()
    while root.__cause__ is not None and id(root) not in seen:
        seen.add(id(root))
        root = root.__cause__
    return _one_line(str(root)) or type(root).__name__


# -------------------------------------------------------------------------------------------------- one file

def _nodata_json(value) -> Optional[float]:
    if value is None:
        return None
    value = float(value)
    if not math.isfinite(value):    # NaN or infinite: no JSON number
        return None
    return int(value) if value.is_integer() and abs(value) < 2**53 else value


def _header(ds, magic: str) -> dict:
    tags = ds.tags()
    structure = ds.tags(ns="IMAGE_STRUCTURE")
    crs = None
    if ds.crs is not None:
        epsg = ds.crs.to_epsg()
        crs = f"EPSG:{epsg}" if epsg else ds.crs.to_wkt()[:80]
    predictor = structure.get("PREDICTOR")
    bh, bw = ds.block_shapes[0]
    return {
        "crs": crs, "width": ds.width, "height": ds.height,
        "res": [float(ds.res[0]), float(ds.res[1])],
        "origin": [float(ds.transform.c), float(ds.transform.f)],
        "dtype": str(ds.dtypes[0]), "bands": ds.count, "nodata": _nodata_json(ds.nodata),
        "area_or_point": tags.get("AREA_OR_POINT"), "compression": structure.get("COMPRESSION"),
        "predictor": int(predictor) if predictor and predictor.isdigit() else None,
        "tiled": bool(ds.profile.get("tiled", False)), "block": [bw, bh],
        "overviews": list(ds.overviews(1)), "bigtiff": magic == "bigtiff",
    }


def _block_bytes(ds, col: int, row: int) -> Tuple[int, int]:
    """The offset and byte count the file gives for block (col, row) of band 1 (0, 0 when it gives none)."""
    def item(kind):
        value = ds.get_tag_item(f"{kind}_{col}_{row}", "TIFF", bidx=1)
        try:
            return int(value) if value is not None else 0
        except ValueError:
            return 0
    return item("BLOCK_OFFSET"), item("BLOCK_SIZE")


def _read_part(ds, window: Window, caught: List[str]) -> np.ndarray:
    """One read of band 1; an error GDAL only logs during it is raised as an error."""
    del caught[:]
    data = ds.read(1, window=window)
    if caught:
        raise RuntimeError(caught[0])
    return data


def _decode(ds, stop: threading.Event) -> Tuple[dict, Optional[dict], Optional[str]]:
    """Every block of band 1: the block counts, the values and the first error."""
    bh, bw = ds.block_shapes[0]
    cols, rows = math.ceil(ds.width / bw), math.ceil(ds.height / bh)
    nodata = ds.nodata
    itemsize = np.dtype(ds.dtypes[0]).itemsize
    part_rows = max(1, min(bh, BLOCK_CAP // max(1, bw * itemsize)))
    counts = {"total": cols * rows, "sparse": 0, "failed": 0, "zero": 0}
    lo, hi, valid, decoded = math.inf, -math.inf, 0, 0
    first_error: Optional[str] = None
    first_sparse: Optional[str] = None
    caught = _ERRORS.start()
    try:
        for row in range(rows):
            for col in range(cols):
                if stop.is_set():
                    raise Stopped()
                offset, size = _block_bytes(ds, col, row)
                if offset == 0 or size == 0:
                    counts["sparse"] += 1
                    if first_sparse is None:
                        first_sparse = f"block {col},{row}: sparse (offset {offset}, bytes {size})"
                    continue
                x0, y0 = col * bw, row * bh
                width, height = min(bw, ds.width - x0), min(bh, ds.height - y0)
                b_lo, b_hi, b_valid, all_zero = math.inf, -math.inf, 0, True
                try:
                    for top in range(0, height, part_rows):
                        data = _read_part(ds, Window(x0, y0 + top, width, min(part_rows, height - top)), caught)
                        if all_zero and np.any(data != 0):
                            all_zero = False
                        ok = np.isfinite(data) if data.dtype.kind == "f" else np.ones(data.shape, bool)
                        if nodata is not None and not math.isnan(nodata):
                            ok &= data != nodata
                        n = int(np.count_nonzero(ok))
                        if n:
                            sel = data[ok]
                            b_lo, b_hi = min(b_lo, float(sel.min())), max(b_hi, float(sel.max()))
                            b_valid += n
                except Exception as exc:   # rasterio's errors and GDAL's logged ones
                    counts["failed"] += 1
                    if first_error is None:
                        first_error = f"block {col},{row}: {_error_text(exc)}"
                    continue
                decoded += 1
                if all_zero:
                    counts["zero"] += 1
                lo, hi, valid = min(lo, b_lo), max(hi, b_hi), valid + b_valid
    finally:
        _ERRORS.stop()
    values = None
    if decoded:
        values = {"min": lo if valid else None, "max": hi if valid else None,
                  "valid_share": valid / float(ds.width * ds.height)}
    return counts, values, first_error or first_sparse


def _read_and_hash(path: str, nbytes: int, in_memory: bool,
                   stop: threading.Event) -> Tuple[Optional[bytes], int, str]:
    """A file's bytes (in memory: read once and kept; else None, read in chunks), its size and its sha256."""
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        if in_memory:
            data = f.read(nbytes + 1)   # one read; +1 sees a file that grew since it was listed
            view = memoryview(data)
            for start in range(0, len(data), CHUNK):
                if stop.is_set():
                    raise Stopped()
                digest.update(view[start:start + CHUNK])
            return data, len(data), digest.hexdigest()
        total = 0
        while True:
            if stop.is_set():
                raise Stopped()
            chunk = f.read(CHUNK)
            if not chunk:
                break
            digest.update(chunk)
            total += len(chunk)
        return None, total, digest.hexdigest()


def _head(path: str) -> bytes:
    with open(path, "rb") as f:
        return f.read(16)


def inspect_file(item: dict, *, decode: bool = True, in_memory: bool = True,
                 stop: Optional[threading.Event] = None) -> dict:
    """One file's line: read (once when in memory), hashed, its header and every block of band 1. Every error but
    Stopped ends in the line (a file that cannot be read: sha256 null, decode "skipped"), never in the scan."""
    stop = stop or threading.Event()
    started = time.perf_counter()
    line = {"name": item["name"], "bytes": item["bytes"], "mtime": item["mtime"], "magic": "other", "sha256": None,
            "header": None, "blocks": None, "values": None, "decode": "skipped", "error": None, "seconds": 0.0}
    try:
        _inspect(item, line, decode, in_memory, stop)
    except Stopped:
        raise
    except OSError as exc:
        line["error"] = "read: " + _one_line(str(exc))
    except Exception as exc:    # MemoryError and the unforeseen: the file gets a line, the scan goes on
        line["error"] = f"{type(exc).__name__}: {_one_line(str(exc))}"
        if line["header"] is not None and decode:
            line["decode"] = "failed"
    line["seconds"] = round(time.perf_counter() - started, 3)
    return line


def _inspect(item: dict, line: dict, decode: bool, in_memory: bool, stop: threading.Event) -> None:
    path = item["path"]
    data, nbytes, sha256 = _read_and_hash(path, item["bytes"], in_memory, stop)
    head = data[:16] if data is not None else _head(path)
    line["bytes"], line["sha256"] = nbytes, sha256
    line["magic"] = magic = magic_of(head)
    if magic == "zeros":
        line["error"] = "the first 16 bytes are zero: no TIFF header"
    elif magic == "other":
        line["error"] = "not a TIFF: the first bytes are " + head[:4].hex()
    else:
        try:
            with _Dataset(data, path) as ds:
                line["header"] = _header(ds, magic)
                if decode:
                    blocks, values, error = _decode(ds, stop)
                    line["blocks"], line["values"], line["error"] = blocks, values, error
                    line["decode"] = "ok" if blocks["failed"] == 0 and blocks["sparse"] == 0 else "failed"
        except Stopped:
            raise
        except Exception as exc:
            line["error"] = "header: " + _error_text(exc) if line["header"] is None else _error_text(exc)
            if line["header"] is not None and decode:
                line["decode"] = "failed"


class _Dataset:
    """rasterio's dataset over the bytes held (MemoryFile, no copy) or over the file on disk, read-only."""

    def __init__(self, data: Optional[bytes], path: str):
        self.data, self.path, self.memfile, self.ds = data, path, None, None

    def __enter__(self):
        try:
            if self.data is not None:
                self.memfile = MemoryFile(self.data)
                self.ds = self.memfile.open(driver="GTiff")
            else:
                self.ds = rasterio.open(self.path, "r", driver="GTiff")
        except Exception:
            self.__exit__(None, None, None)
            raise
        return self.ds

    def __exit__(self, *exc):
        if self.ds is not None:
            self.ds.close()
        if self.memfile is not None:
            self.memfile.close()
        return False


# ------------------------------------------------------------------------------------------------------ scan

def _cost(nbytes: int, bound: int) -> Tuple[int, bool]:
    """What a file holds while in flight, and whether it is read into memory."""
    if nbytes + DECODE_RESERVE <= bound:
        return nbytes + DECODE_RESERVE, True
    return CHUNK + DECODE_RESERVE, False


def _append(out, line: dict) -> None:
    out.write(json.dumps(line, allow_nan=False) + "\n")
    out.flush()


def _start_on_new_line(path: str) -> None:
    """A torn last line (a crash, not Ctrl-C) ends with a newline before the next line is appended."""
    if os.path.exists(path) and os.path.getsize(path):
        with open(path, "rb") as f:
            f.seek(-1, os.SEEK_END)
            last = f.read(1)
        if last != b"\n":
            with open(path, "ab") as f:
                f.write(b"\n")


def _held(row: Optional[dict], item: dict) -> bool:
    """Whether an inventory line stands for the file as listed now (a file that could not be read is read again)."""
    return bool(row) and row.get("bytes") == item["bytes"] and row.get("mtime") == item["mtime"] \
        and row.get("sha256") is not None


def scan(folder: str, out_path: str, *, include: Sequence[str] = (), exclude: Sequence[str] = (),
         first_written: Optional[Tuple[float, float]] = None, threads: int = THREADS,
         max_memory_gb: float = MAX_MEMORY_GB, decode: bool = True, limit: Optional[int] = None,
         log: Callable[[str], None] = lambda text: print(text, file=sys.stderr, flush=True),
         on_line: Optional[Callable[[dict], None]] = None) -> dict:
    """Scans `folder` into `out_path` (format: the module's docstring); returns the run's counts."""
    if not os.path.isdir(folder):
        raise ValueError(f"not a folder: {folder}")
    if _inside(out_path, folder):
        raise ValueError("--out lies inside the scanned folder: refused (nothing is written there)")
    threads = max(1, int(threads))
    bound = int(max_memory_gb * 2**30)
    held = read_inventory(out_path)
    files = order_files(list_files(folder, include, exclude), first_written)
    todo = [f for f in files if not _held(held.get(f["name"]), f)]
    skipped = len(files) - len(todo)
    if limit is not None:
        todo = todo[:max(0, limit)]
    log(f"scan: {len(files)} files, {skipped} already in the inventory, {len(todo)} to read "
        f"({sum(f['bytes'] for f in todo) / 1e9:.2f} GB)")
    _start_on_new_line(out_path)
    stop = threading.Event()
    stats = {"done": 0, "not_ok": 0, "bytes": 0, "left": len(todo), "skipped": skipped, "stopped": False}
    started = last_report = time.monotonic()
    used = 0
    pending: Dict[cf.Future, int] = {}

    def report(final: bool = False) -> None:
        seconds = max(1e-9, time.monotonic() - started)
        log(f"{'end' if final else 'progress'}: {stats['done']} files done, {stats['left']} left, "
            f"{stats['bytes'] / 1e9:.2f} GB, {stats['bytes'] / 1e6 / seconds:.1f} MB/s, "
            f"{stats['not_ok']} not ok")

    def collect(done: Iterable[cf.Future], out) -> None:
        nonlocal used, last_report
        for future in done:
            used -= pending.pop(future)
            line = future.result()      # Stopped propagates only after stop was set
            _append(out, line)
            stats["done"] += 1
            stats["left"] -= 1
            stats["bytes"] += line["bytes"]
            if line["decode"] != "ok":
                stats["not_ok"] += 1
            if on_line is not None:
                on_line(line)
            if stats["done"] % PROGRESS_FILES == 0 or time.monotonic() - last_report >= PROGRESS_SECONDS:
                last_report = time.monotonic()
                report()

    with gdal_settings(), open(out_path, "a", encoding="utf-8", newline="\n") as out, \
            cf.ThreadPoolExecutor(max_workers=threads, thread_name_prefix="inventory") as pool:
        try:
            for item in todo:
                cost, in_memory = _cost(item["bytes"], bound)
                while pending and (len(pending) >= threads or used + cost > bound):
                    done, _ = cf.wait(list(pending), timeout=1.0, return_when=cf.FIRST_COMPLETED)
                    collect(done, out)
                used += cost
                pending[pool.submit(inspect_file, item, decode=decode, in_memory=in_memory, stop=stop)] = cost
            while pending:
                done, _ = cf.wait(list(pending), timeout=1.0, return_when=cf.FIRST_COMPLETED)
                collect(done, out)
        except KeyboardInterrupt:
            stats["stopped"] = True
            stop.set()
            for future in pending:
                future.cancel()
            log("stopping: the files in flight end at their next block; every line written stays")
            cf.wait(list(pending))
    report(final=True)
    return stats


# --------------------------------------------------------------------------------------------------- summary

def _mod(value: float, step: float) -> float:
    if not step:
        return value
    r = round(value % step, 6)
    return 0.0 if abs(r - step) < 1e-6 else r


def _key(value) -> str:
    if isinstance(value, list):
        return " x ".join(_key(v) for v in value)
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return "null" if value is None else str(value)


def summarize(lines: Dict[str, dict]) -> dict:
    """The numbers `summary` prints, from an inventory's last lines."""
    by_magic: Dict[str, List[int]] = defaultdict(lambda: [0, 0])
    by_decode: Dict[str, List[int]] = defaultdict(lambda: [0, 0])
    blocks = Counter()
    variety: Dict[str, Counter] = {k: Counter() for k in (
        "crs", "res", "dtype", "nodata", "compression", "predictor", "tiled", "block", "bigtiff", "area_or_point")}
    origins: Dict[str, Dict[str, Counter]] = defaultdict(lambda: {"tile": Counter(), "pixel": Counter()})
    not_ok, zero_but_ok = [], []
    for name in sorted(lines):
        row = lines[name]
        by_magic[row.get("magic")][0] += 1
        by_magic[row.get("magic")][1] += row.get("bytes") or 0
        by_decode[row.get("decode")][0] += 1
        by_decode[row.get("decode")][1] += row.get("bytes") or 0
        for k, v in (row.get("blocks") or {}).items():
            blocks[k] += v
        head = row.get("header")
        if head:
            for k in variety:
                variety[k][_key(head.get(k))] += 1
            res, origin = head.get("res") or [0, 0], head.get("origin") or [0, 0]
            group = origins[f"{head.get('crs')} res {_key(res)}"]
            group["tile"][f"{_key(_mod(origin[0], TILE))}, {_key(_mod(origin[1], TILE))}"] += 1
            group["pixel"][f"{_key(_mod(origin[0], res[0]))}, {_key(_mod(origin[1], res[1]))}"] += 1
        if row.get("decode") != "ok":
            not_ok.append({"name": name, "magic": row.get("magic"), "decode": row.get("decode"),
                           "blocks": row.get("blocks"), "error": row.get("error")})
        elif (row.get("blocks") or {}).get("zero"):
            zero_but_ok.append({"name": name, "zero": row["blocks"]["zero"], "total": row["blocks"]["total"]})
    return {
        "files": len(lines), "bytes": sum((r.get("bytes") or 0) for r in lines.values()),
        "by_magic": {k: {"files": v[0], "bytes": v[1]} for k, v in sorted(by_magic.items(), key=lambda kv: str(kv[0]))},
        "by_decode": {k: {"files": v[0], "bytes": v[1]} for k, v in sorted(by_decode.items(), key=lambda kv: str(kv[0]))},
        "blocks": dict(blocks),
        "variety": {k: dict(v.most_common()) for k, v in variety.items()},
        "origins": {g: {"tile": dict(v["tile"].most_common()), "pixel": dict(v["pixel"].most_common()),
                        "on_pixel": sum(n for key, n in v["pixel"].items() if key == "0, 0"),
                        "files": sum(v["pixel"].values())}
                    for g, v in sorted(origins.items())},
        "not_ok": not_ok, "zero_but_ok": zero_but_ok,
    }


def format_summary(s: dict, list_max: Optional[int] = None) -> str:
    """The summary as ASCII text (at most `list_max`, by default LIST_MAX, names per list)."""
    list_max = LIST_MAX if list_max is None else list_max
    out =[f"files {s['files']}, {s['bytes'] / 1e9:.2f} GB"]
    for title, key in (("by magic", "by_magic"), ("by decode", "by_decode")):
        out.append(f"{title}:")
        for k, v in s[key].items():
            out.append(f"  {k}: {v['files']} files, {v['bytes'] / 1e9:.2f} GB")
    out.append("blocks: " + ", ".join(f"{k} {s['blocks'].get(k, 0)}" for k in ("total", "sparse", "failed", "zero")))
    out.append("header variety (files per value):")
    for k, counts in s["variety"].items():
        shown = list(counts.items())
        text = "; ".join(f"{v}: {n}" for v, n in shown[:12])
        more = f"; and {len(shown) - 12} more" if len(shown) > 12 else ""
        out.append(f"  {k}: {text}{more}")
    out.append(f"origins per crs and res (modulo {_key(TILE)} m, and modulo the pixel):")
    for group, v in s["origins"].items():
        on = "yes" if v["on_pixel"] == v["files"] else f"no ({v['files'] - v['on_pixel']} of {v['files']} off)"
        out.append(f"  {group}: {v['files']} files, edges on multiples of the pixel: {on}")
        tiles = list(v["tile"].items())
        out.append("    mod tile: " + "; ".join(f"({k}): {n}" for k, n in tiles[:12])
                   + (f"; and {len(tiles) - 12} more" if len(tiles) > 12 else ""))
        pixels = list(v["pixel"].items())
        out.append("    mod pixel: " + "; ".join(f"({k}): {n}" for k, n in pixels[:12])
                   + (f"; and {len(pixels) - 12} more" if len(pixels) > 12 else ""))
    out.append(f"not ok: {len(s['not_ok'])}")
    for row in s["not_ok"][:list_max]:
        b = row.get("blocks") or {}
        counts = f" [failed {b.get('failed')}, sparse {b.get('sparse')}, zero {b.get('zero')} of {b.get('total')}]" \
            if b else ""
        out.append(f"  {row['name']}: {row['decode']}, {row['magic']}{counts}: {row.get('error')}")
    if len(s["not_ok"]) > list_max:
        out.append(f"  and {len(s['not_ok']) - list_max} more (--json lists all)")
    out.append(f"ok, with blocks of nothing but 0 (an uncompressed file's zeroed stretch shows only here): "
               f"{len(s['zero_but_ok'])}")
    for row in s["zero_but_ok"][:list_max]:
        out.append(f"  {row['name']}: {row['zero']} of {row['total']} blocks")
    if len(s["zero_but_ok"]) > list_max:
        out.append(f"  and {len(s['zero_but_ok']) - list_max} more (--json lists all)")
    return "\n".join(line.encode("ascii", "replace").decode("ascii") for line in out)


# ------------------------------------------------------------------------------------------------------ main

def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="A read-only inventory of a folder of rasters: hashes, headers, "
                                                 "every block decoded (one JSON line per file).")
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("scan", help="scan a folder into an inventory (resumable)")
    p.add_argument("folder")
    p.add_argument("--out", required=True, help="the inventory (JSON lines), outside the folder")
    p.add_argument("--include", nargs="+", default=[], metavar="GLOB")
    p.add_argument("--exclude", nargs="+", default=[], metavar="GLOB")
    p.add_argument("--first-written", nargs=2, metavar=("A", "B"), help="UTC ISO times: these files first")
    p.add_argument("--threads", type=int, default=THREADS)
    p.add_argument("--max-memory-gb", type=float, default=MAX_MEMORY_GB)
    p.add_argument("--no-decode", action="store_true", help="hash and header only")
    p.add_argument("--limit", type=int, help="read at most N files this run")
    q = sub.add_parser("summary", help="summarise an inventory")
    q.add_argument("inventory")
    q.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    if args.command == "summary":
        s = summarize(read_inventory(args.inventory))
        print(json.dumps(s, indent=1) if args.json else format_summary(s))
        return 0
    first = None
    if args.first_written:
        first = (parse_utc(args.first_written[0]), parse_utc(args.first_written[1]))
    try:
        stats = scan(args.folder, args.out, include=args.include, exclude=args.exclude, first_written=first,
                     threads=args.threads, max_memory_gb=args.max_memory_gb, decode=not args.no_decode,
                     limit=args.limit)
    except ValueError as exc:
        print(f"raster_inventory: {exc}", file=sys.stderr)
        return 2
    return 130 if stats["stopped"] else 0


if __name__ == "__main__":
    sys.exit(main())
