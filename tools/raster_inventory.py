"""
A read-only inventory of a folder of rasters (run by hand, not by the app): every file hashed, its TIFF header
recorded and every block of its full-resolution band decoded, and for a DEFLATE file every block's own checksum
verified, one JSON line per file, so that a large folder of GeoTIFFs (a provider's downloads, the only copy) is known
file by file before anything is cut from it.

    python tools/raster_inventory.py scan <folder> --out <file.jsonl> [--include GLOB ...] [--exclude GLOB ...]
           [--first-written A B] [--threads N] [--max-memory-gb G] [--no-decode] [--limit N]
    python tools/raster_inventory.py summary <file.jsonl> [--json]

`scan` lists every file below <folder> (its name: the path below the folder, forward slashes; --include and
--exclude are fnmatch patterns on that name, letters in either case, every file when no --include is given) and
appends one line per file to --out, flushed as the file ends (version 2 of the line, `"v": 2`):

    {"v": 2, "name", "bytes", "mtime" (UTC, seconds, Z), "magic": "tiff" | "bigtiff" | "zeros" | "other" | "unread",
     "sha256" (null only with "unread"),
     "header": {"crs", "width", "height", "res", "origin" (left and top edge), "dtype", "bands", "nodata",
                "area_or_point", "compression", "predictor", "tiled", "block", "overviews", "bigtiff",
                "datetime", "software"} | null,
     "open_messages": [GDAL's messages while the file was opened, at most OPEN_MESSAGES distinct, one line each],
     "blocks": {"total", "sparse", "failed", "checked", "checksum", "zero"} | null,
     "values": {"min", "max", "valid_share", "zero_share"} | null,
     "decode": "ok" | "sparse" | "failed" | "skipped", "error": the first error (one line) | null, "seconds"}

- Read-only: a file is opened for reading only (Python's "rb", rasterio's "r" with the GTiff driver alone);
  GDAL_PAM_ENABLED=NO (no .aux.xml beside a file), GDAL_NUM_THREADS=1 (an error inside one of GDAL's own threads
  could go unseen) and GDAL_DISABLE_READDIR_ON_OPEN=EMPTY_DIR (a folder of 60 000 files is not listed at every
  open; external .ovr files are therefore not seen) are set before rasterio is imported when the tool runs as a
  script, and for the time of scan() when it is called from Python (then restored, as the rasterio logger is).
  --out is refused before any file is read when its parent folder is the scanned folder or any folder below it,
  compared by identity (os.path.samefile: volume and file index, on the path as given and as resolved, so a \\\\?\\
  spelling, an 8.3 name, a junction or another case are one test), when --out is a symbolic link, and when an
  existing --out has more than one link (either may point into the folder). Nothing is written but --out.
- One read of the bytes: a file whose bytes and DECODE_RESERVE fit in --max-memory-gb is read once; its sha256 is
  taken from those bytes, the decode works on them (rasterio.MemoryFile, which uses the bytes without a copy) and so
  does the block check. A larger file is hashed in chunks of CHUNK bytes and then decoded from disk (each block's
  bytes for the check by a seek and a read): it is read twice. --threads files are in flight at once; each holds
  its bytes (or a chunk) plus DECODE_RESERVE for the block being decoded, and a file starts only when the sum stays
  within the bound (files start in their order; a big file waits for the others: the scan runs fewer threads rather
  than exceed the bound). A block wider than BLOCK_CAP bytes decoded (a strip of a whole image) is read in parts of
  rows, still counted as one block.
- Every block: the full-resolution band 1 is read block by block (the file's own tiles, a striped file's strips).
  Overviews are neither decoded nor checked: a damaged overview of an "ok" file goes unseen (the mirror reads full
  resolution). A block is "sparse", and not decoded, when the file gives no bytes for it: its offset or byte count
  is 0, read from GDAL's TIFF metadata items BLOCK_OFFSET_<x>_<y> and BLOCK_SIZE_<x>_<y> of band 1 (x the column, y
  the row of blocks; a strip is x 0; right for tiled, striped and BigTIFF files alike). A block whose read raises,
  or during whose read GDAL reports an error that rasterio only logs (a record of the "rasterio" loggers at INFO or
  above, caught per thread), is "failed" (GDAL's count); the scan goes on with the next block.
- The block's own check: GDAL decodes most DEFLATE tiles with a zeroed stretch inside without an error (libtiff
  does not apply the stream's Adler-32 everywhere). So for a file whose compression GDAL names DEFLATE (both of
  TIFF's deflate codes, 8 and 32946, are DEFLATE to GDAL; CHECKED_COMPRESSIONS) each block's raw bytes
  (BLOCK_OFFSET, BLOCK_SIZE; a COG's 4-byte leader and trailer lie outside them) go through zlib.decompress, which
  verifies the Adler-32, and the length of what comes out is compared with the block's: a tile's full width x
  height (edge tiles are written full), a strip's own rows x the width (the last strip holds only the rows left),
  either accepted, times the item size, times the bands when they are pixel-interleaved (one band in the files
  this was written for; a band-interleaved file's band 1 alone). "checked" counts the blocks the check ran on,
  "checksum" those it refused, whether or not GDAL failed on them too. For any other compression and for an
  uncompressed file "checked" is 0: no checksum exists. The first error says which check spoke: "block 3,2:
  checksum: ..." against "block 3,2: <GDAL's words>".
- Without a checksum (uncompressed, LZW, ...) a zeroed stretch decodes without an error: a whole block of 0.0
  counts in "zero", a stretch shorter than a block shows only in "values" (zero_share above 0, a min of 0).
- Open-time messages: GDAL's messages while a file is opened and its header read (caught through rasterio's
  catch_errors, which routes them to the "rasterio" logger) go into "open_messages" (at most OPEN_MESSAGES distinct,
  the dataset's name replaced by the file's); the decode goes on. Header damage GDAL tolerates without a word (a
  zeroed GeoKey: crs null, origin 0) is seen only in the header's fields.
- "decode", derived: "failed" when "failed" or "checksum" is above 0, or the decode ended on an error of the file;
  "sparse" when nothing failed and a block is sparse (the error names the first); "ok" when every block was decoded
  and none failed, none refused, none sparse; "skipped" with --no-decode, for a file whose header cannot be read
  (magic "zeros" or "other", a TIFF GDAL cannot open: header, blocks and values null, "error" says why), and when
  the decode was given up for a reason that is not the file's (out of memory: read again by the next scan). "ok"
  says the file decodes; checked == total says its bytes were verified.
- "unread": the file's bytes could not be read (locked, vanished since the listing, an I/O error): sha256 and
  everything else null, decode "skipped", "error" says why; the scan goes on and the next scan reads it again.
- Values: the band's minimum and maximum over the valid pixels (finite and not the file's nodata) and their share
  of all the band's pixels (a sparse or failed block's pixels count as not valid); zero_share: the share of all the
  band's pixels that are exactly 0; min and max are null when no pixel is valid; "values" is null when no block was
  decoded. A NaN or infinite nodata is written as null.
- Resumable and stoppable: a second scan with the same --out skips a file whose last line has "v": 2, a sha256, the
  same bytes and mtime, and, when the scan decodes, is not "skipped" with a header (so a full scan after --no-decode
  decodes, and a decode given up is done again; a file whose header could not be read is not read again). A later
  line of a name replaces an earlier one; a torn last line is ignored and the next line starts on a line of its own.
  An error of one file ends in its line, never in the scan. Ctrl-C stops the files in flight at their next block and
  keeps every line written (a stopped file gets no line). Order: --first-written A B (UTC ISO times) takes the files
  modified between A and B first, each group by name. A progress line on stderr every PROGRESS_FILES files or
  PROGRESS_SECONDS: files done and left, GB read, MB/s, the count that is not "ok".

`summary` reads an inventory (finished or still written) and prints: files and bytes by magic and by decode; of the
"ok" files how many are verified (checked == total) and how many have no checksum; the blocks' totals; the files
GDAL passed and the check refused (checksum above 0, failed 0); the distinct open messages; the header variety
(count per crs, res, dtype, nodata, compression, predictor, tiled, block, bigtiff, area_or_point, software and
datetime by month); per crs and res the distinct origins modulo the 2 km tile (TILE) and modulo the pixel (whether
the edges fall on multiples of the pixel); the files that are not "ok" with why; the unverified "ok" files with a
zero_share above 0; the "unread" files (each list at most LIST_MAX, then a count; --json prints every number and
every name as JSON). Lines without "v": 2 (the first build's) are counted apart and named. The text is ASCII.

It imports rasterio and numpy, nothing of the project, and makes no request.
"""

import argparse
import concurrent.futures as cf
import contextlib
import datetime as dt
import fnmatch
import hashlib
import json
import logging
import math
import os
import re
import sys
import threading
import time
import zlib
from collections import Counter, defaultdict
from typing import Callable, Dict, Iterable, List, Optional, Sequence, Tuple

# No side files, one GDAL thread, no folder listing at every open: as a script before rasterio (GDAL) is loaded;
# called from Python, for the time of scan() (`gdal_settings`), so that importing the module changes nothing.
GDAL_SETTINGS = {"GDAL_PAM_ENABLED": "NO", "GDAL_NUM_THREADS": "1", "GDAL_DISABLE_READDIR_ON_OPEN": "EMPTY_DIR"}
if __name__ == "__main__":
    os.environ.update(GDAL_SETTINGS)
    for _stream in (sys.stdout, sys.stderr):  # redirected output in UTF-8, not the Windows code page
        if hasattr(_stream, "reconfigure"):
            _stream.reconfigure(encoding="utf-8", errors="replace")

import numpy as np  # noqa: E402
import rasterio  # noqa: E402
from rasterio.io import MemoryFile  # noqa: E402
from rasterio.windows import Window  # noqa: E402

try:   # rasterio's own: routes GDAL's messages at open (otherwise printed by GDAL) to the "rasterio" logger
    from rasterio._env import catch_errors as _catch_errors  # noqa: E402
except ImportError:  # pragma: no cover - another rasterio: open messages then go to stderr unseen
    _catch_errors = contextlib.nullcontext

VERSION = 2
THREADS = 4
MAX_MEMORY_GB = 8.0
CHUNK = 16 * 2**20              # a hashing read of a file decoded from disk
BLOCK_CAP = 64 * 2**20          # the most bytes of values decoded at once (a larger block is read in parts of rows)
DECODE_RESERVE = 4 * BLOCK_CAP  # a file's decode beside its bytes: the values, the masks and GDAL's buffers (estimate)
CHECKED_COMPRESSIONS = ("DEFLATE",)   # GDAL's name for TIFF compression 8 and 32946 alike
OPEN_MESSAGES = 5
PROGRESS_FILES = 100
PROGRESS_SECONDS = 60.0
TILE = 2000.0                   # the mirror's tile (metres): origins are printed modulo it
LIST_MAX = 50
MAGICS = ("tiff", "bigtiff", "zeros", "other", "unread")


class Stopped(Exception):
    """The scan was asked to stop (Ctrl-C): the file in flight gets no line."""


class GivenUp(Exception):
    """The decode was given up for a reason that is not the file's (out of memory)."""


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


def _ancestors(path: str) -> Iterable[str]:
    while True:
        yield path
        parent = os.path.dirname(path)
        if not parent or parent == path:
            return
        path = parent


def out_refusal(out_path: str, folder: str) -> Optional[str]:
    """Why --out may not be written (inside the scanned folder by identity, a link, or a hard link), or None."""
    if os.path.islink(out_path):  # appending would follow it, wherever it leads
        return "--out is a symbolic link: refused (it may point into the folder)"
    parent = os.path.dirname(os.path.abspath(out_path))
    for start in (parent, os.path.realpath(parent)):
        for candidate in _ancestors(start):
            try:
                if os.path.samefile(candidate, folder):
                    return "--out lies inside the scanned folder: refused (nothing is written there)"
            except OSError:      # a folder that does not exist (yet)
                continue
    try:
        if os.stat(out_path).st_nlink > 1:
            return "--out has more than one link (a hard link may point into the folder): refused"
    except FileNotFoundError:
        pass
    return None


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
            try:
                st = os.stat(path)
            except FileNotFoundError:   # gone since the folder was listed
                continue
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


_SIGNALLED = re.compile(r"^GDAL signalled an error: err_no=\d+, msg='(.*)'$", re.S)
_CPLE = re.compile(r"^CPLE_\w+ in (.*)$", re.S)


def _renamed(text: str, names: Sequence[str], name: str) -> str:
    """`text` with each of the dataset's own names (longest first) replaced by the file's, in one pass (the file's
    name may end with one of them)."""
    names = [n for n in names if n]
    if not names:
        return text
    return re.sub("|".join(re.escape(n) for n in names), lambda m: name, text)


def _open_messages(caught: Sequence[str], names: Sequence[str], name: str) -> List[str]:
    """GDAL's messages at open, one line each, the dataset's name replaced by the file's, distinct, at most
    OPEN_MESSAGES."""
    out: List[str] = []
    for text in caught:
        text = _one_line(text)
        for pattern in (_SIGNALLED, _CPLE):
            m = pattern.match(text)
            if m:
                text = m.group(1)
        text = _renamed(text, names, name)
        if text and text not in out:
            out.append(text)
        if len(out) == OPEN_MESSAGES:
            break
    return out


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
        "datetime": tags.get("TIFFTAG_DATETIME"), "software": tags.get("TIFFTAG_SOFTWARE"),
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


class _RawBlocks:
    """A block's raw bytes: from the bytes held, or by a seek and a read of the file (opened "rb")."""

    def __init__(self, data: Optional[bytes], path: str):
        self.view = memoryview(data) if data is not None else None
        self.file = None if data is not None else open(path, "rb")

    def read(self, offset: int, size: int) -> bytes:
        if self.view is not None:
            return self.view[offset:offset + size]
        self.file.seek(offset)
        return self.file.read(size)

    def close(self) -> None:
        if self.file is not None:
            self.file.close()


def _check_block(raw, sizes: Tuple[int, ...]) -> Optional[str]:
    """None when the DEFLATE stream verifies (its Adler-32) and inflates to one of the block's sizes, else why."""
    try:
        out = zlib.decompress(raw)
    except zlib.error as exc:
        return _one_line(str(exc))
    if len(out) not in sizes:
        return f"inflates to {len(out)} bytes, expected {' or '.join(str(s) for s in sorted(set(sizes)))}"
    return None


def _decode(ds, stop: threading.Event, raw: Optional[_RawBlocks], check: bool = True
            ) -> Tuple[dict, Optional[dict], Optional[str]]:
    """Every block of band 1: the block counts, the values and the first error."""
    bh, bw = ds.block_shapes[0]
    cols, rows = math.ceil(ds.width / bw), math.ceil(ds.height / bh)
    nodata = ds.nodata
    itemsize = np.dtype(ds.dtypes[0]).itemsize
    structure = ds.tags(ns="IMAGE_STRUCTURE")
    check = check and raw is not None and structure.get("COMPRESSION") in CHECKED_COMPRESSIONS
    samples = ds.count if structure.get("INTERLEAVE") == "PIXEL" else 1
    part_rows = max(1, min(bh, BLOCK_CAP // max(1, bw * itemsize)))
    counts = {"total": cols * rows, "sparse": 0, "failed": 0, "checked": 0, "checksum": 0, "zero": 0}
    lo, hi, valid, zeros, decoded = math.inf, -math.inf, 0, 0, 0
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
                if check:
                    counts["checked"] += 1
                    try:
                        block_bytes = raw.read(offset, size)
                    except OSError as exc:   # a read of the disk, not the block's content
                        raise GivenUp(f"a block's bytes could not be read: {_one_line(str(exc))}")
                    why = _check_block(block_bytes,
                                       (bw * bh * itemsize * samples, bw * height * itemsize * samples))
                    if why is not None:
                        counts["checksum"] += 1
                        if first_error is None:
                            first_error = f"block {col},{row}: checksum: {why}"
                b_lo, b_hi, b_valid, b_zeros = math.inf, -math.inf, 0, 0
                try:
                    for top in range(0, height, part_rows):
                        data = _read_part(ds, Window(x0, y0 + top, width, min(part_rows, height - top)), caught)
                        b_zeros += int(np.count_nonzero(data == 0))
                        ok = np.isfinite(data) if data.dtype.kind == "f" else np.ones(data.shape, bool)
                        if nodata is not None and not math.isnan(nodata):
                            ok &= data != nodata
                        n = int(np.count_nonzero(ok))
                        if n:
                            sel = data[ok]
                            b_lo, b_hi = min(b_lo, float(sel.min())), max(b_hi, float(sel.max()))
                            b_valid += n
                except MemoryError:
                    raise GivenUp("out of memory")
                except Exception as exc:   # rasterio's errors (RasterioIOError is an OSError) and GDAL's logged ones
                    counts["failed"] += 1
                    if first_error is None:
                        first_error = f"block {col},{row}: {_error_text(exc)}"
                    continue
                decoded += 1
                if b_zeros == width * height:
                    counts["zero"] += 1
                lo, hi, valid, zeros = min(lo, b_lo), max(hi, b_hi), valid + b_valid, zeros + b_zeros
    finally:
        _ERRORS.stop()
    values = None
    if decoded:
        pixels = float(ds.width * ds.height)
        values = {"min": lo if valid else None, "max": hi if valid else None,
                  "valid_share": valid / pixels, "zero_share": zeros / pixels}
    return counts, values, first_error or first_sparse


def _verdict(blocks: dict) -> str:
    if blocks["failed"] or blocks["checksum"]:
        return "failed"
    if blocks["sparse"]:
        return "sparse"
    return "ok"


def _read_and_hash(path: str, nbytes: int, in_memory: bool,
                   stop: threading.Event) -> Tuple[Optional[bytes], int, str, bytes]:
    """A file's bytes (in memory: read once and kept; else None, read in chunks), its size, sha256 and first 16
    bytes."""
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        if in_memory:
            data = f.read(nbytes + 1)   # one read; +1 sees a file that grew since it was listed
            view = memoryview(data)
            for start in range(0, len(data), CHUNK):
                if stop.is_set():
                    raise Stopped()
                digest.update(view[start:start + CHUNK])
            return data, len(data), digest.hexdigest(), data[:16]
        total, head = 0, b""
        while True:
            if stop.is_set():
                raise Stopped()
            chunk = f.read(CHUNK)
            if not chunk:
                break
            if not total:
                head = chunk[:16]
            digest.update(chunk)
            total += len(chunk)
        return None, total, digest.hexdigest(), head


def _new_line(item: dict) -> dict:
    return {"v": VERSION, "name": item["name"], "bytes": item["bytes"], "mtime": item["mtime"], "magic": "unread",
            "sha256": None, "header": None, "open_messages": [], "blocks": None, "values": None,
            "decode": "skipped", "error": None, "seconds": 0.0}


def inspect_file(item: dict, *, decode: bool = True, in_memory: bool = True,
                 stop: Optional[threading.Event] = None) -> dict:
    """One file's line: read (once when in memory), hashed, its header, every block of band 1 decoded and, for a
    DEFLATE file, checked. Every error but Stopped ends in the line, never in the scan."""
    stop = stop or threading.Event()
    started = time.perf_counter()
    line = _new_line(item)
    try:
        data, nbytes, sha256, head = _read_and_hash(item["path"], item["bytes"], in_memory, stop)
    except Stopped:
        raise
    except (OSError, MemoryError) as exc:    # locked, vanished, an I/O error, no room for the bytes: "unread"
        line["error"] = f"read: {type(exc).__name__}: {_one_line(str(exc))}"
        line["seconds"] = round(time.perf_counter() - started, 3)
        return line
    line["bytes"], line["sha256"] = nbytes, sha256
    line["magic"] = magic = magic_of(head)
    try:
        _inspect(item, line, data, decode, stop)
    except Stopped:
        raise
    except GivenUp as exc:
        line["blocks"] = line["values"] = None
        line["decode"] = "skipped"
        line["error"] = f"decode given up ({exc}): not the file's, read again by the next scan"
    except MemoryError:
        line["blocks"] = line["values"] = None
        line["decode"] = "skipped"
        line["error"] = "decode given up (out of memory): not the file's, read again by the next scan"
    except Exception as exc:    # the unforeseen: the file gets a line, the scan goes on
        line["error"] = f"{type(exc).__name__}: {_one_line(str(exc))}"
        if line["header"] is not None and decode:
            line["decode"] = "failed"
    line["seconds"] = round(time.perf_counter() - started, 3)
    return line


def _inspect(item: dict, line: dict, data: Optional[bytes], decode: bool, stop: threading.Event) -> None:
    magic = line["magic"]
    if magic == "zeros":
        line["error"] = "the first 16 bytes are zero: no TIFF header"
        return
    if magic == "other":
        line["error"] = "not a TIFF: its first bytes are not a TIFF's"
        return
    path = item["path"]
    dataset = _Dataset(data, path)
    caught = _ERRORS.start()
    try:
        try:
            with _catch_errors():
                ds = dataset.__enter__()
                line["header"] = _header(ds, magic)
        except MemoryError:
            raise
        except Exception as exc:
            line["open_messages"] = _open_messages(caught, dataset.names(), item["name"])
            line["header"] = None
            # the in-memory dataset's name says nothing: the file's instead
            line["error"] = "header: " + _renamed(_error_text(exc), dataset.names(), item["name"])
            return
        finally:
            _ERRORS.stop()
        line["open_messages"] = _open_messages(caught, dataset.names(), item["name"])
        if not decode:
            return
        try:
            raw = _RawBlocks(data, path)
        except OSError as exc:       # the file went away between its hashing and its decode: not the file's
            raise GivenUp(f"its bytes could not be read again: {_one_line(str(exc))}")
        try:
            blocks, values, error = _decode(ds, stop, raw)
        except (Stopped, GivenUp, MemoryError):
            raise
        except Exception as exc:     # an error of the file outside a block's read
            line["error"] = _error_text(exc)
            line["decode"] = "failed"
            return
        finally:
            raw.close()
        line["blocks"], line["values"], line["error"] = blocks, values, error
        line["decode"] = _verdict(blocks)
    finally:
        dataset.__exit__(None, None, None)


class _Dataset:
    """rasterio's dataset over the bytes held (MemoryFile, no copy) or over the file on disk, read-only."""

    def __init__(self, data: Optional[bytes], path: str):
        self.data, self.path, self.memfile, self.ds = data, path, None, None

    def names(self) -> Tuple[str, ...]:
        """The names GDAL may give the dataset in its messages (longest first)."""
        names = [self.path, os.path.basename(self.path)]
        if self.memfile is not None:
            names += [self.memfile.name, os.path.basename(self.memfile.name)]
        return tuple(sorted({n for n in names if n}, key=len, reverse=True))

    def __enter__(self):
        if self.data is not None:
            self.memfile = MemoryFile(self.data)
            self.ds = self.memfile.open(driver="GTiff")
        else:
            self.ds = rasterio.open(self.path, "r", driver="GTiff")
        return self.ds

    def __exit__(self, *exc):
        if self.ds is not None:
            self.ds.close()
        if self.memfile is not None:
            self.memfile.close()
        self.ds = self.memfile = None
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


def _held(row: Optional[dict], item: dict, decode: bool = True) -> bool:
    """Whether an inventory line stands for the file as listed now: version 2, read (a sha256), the same bytes and
    mtime, and in a scan that decodes not "skipped" with a header (a decode not done or given up is done now)."""
    if not row or row.get("v") != VERSION or row.get("sha256") is None:
        return False
    if row.get("bytes") != item["bytes"] or row.get("mtime") != item["mtime"]:
        return False
    return not (decode and row.get("decode") == "skipped" and row.get("header") is not None)


def scan(folder: str, out_path: str, *, include: Sequence[str] = (), exclude: Sequence[str] = (),
         first_written: Optional[Tuple[float, float]] = None, threads: int = THREADS,
         max_memory_gb: float = MAX_MEMORY_GB, decode: bool = True, limit: Optional[int] = None,
         log: Callable[[str], None] = lambda text: print(text, file=sys.stderr, flush=True),
         on_line: Optional[Callable[[dict], None]] = None) -> dict:
    """Scans `folder` into `out_path` (format: the module's docstring); returns the run's counts."""
    if not os.path.isdir(folder):
        raise ValueError(f"not a folder: {folder}")
    refusal = out_refusal(out_path, folder)
    if refusal:
        raise ValueError(refusal)
    threads = max(1, int(threads))
    bound = int(max_memory_gb * 2**30)
    held = read_inventory(out_path)
    files = order_files(list_files(folder, include, exclude), first_written)
    todo = [f for f in files if not _held(held.get(f["name"]), f, decode)]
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
            stats["bytes"] += line["bytes"] or 0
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


def _month(value: Optional[str]) -> str:
    """A TIFF DateTime ("YYYY:MM:DD HH:MM:SS") as its month, "YYYY-MM"; anything else as it is."""
    if not value:
        return "null"
    m = re.match(r"^(\d{4})[:-](\d{2})", value)
    return f"{m.group(1)}-{m.group(2)}" if m else value


def summarize(lines: Dict[str, dict]) -> dict:
    """The numbers `summary` prints, from an inventory's last lines."""
    by_magic: Dict[str, List[int]] = defaultdict(lambda: [0, 0])
    by_decode: Dict[str, List[int]] = defaultdict(lambda: [0, 0])
    blocks = Counter()
    variety: Dict[str, Counter] = {k: Counter() for k in (
        "crs", "res", "dtype", "nodata", "compression", "predictor", "tiled", "block", "bigtiff", "area_or_point",
        "software", "datetime (month)")}
    origins: Dict[str, Dict[str, Counter]] = defaultdict(lambda: {"tile": Counter(), "pixel": Counter()})
    messages = Counter()
    not_ok, zero_but_ok, checksum_only, unverified_zero, unread, first_build = [], [], [], [], [], []
    ok_verified = ok_unchecked = ok_partly = 0
    for name in sorted(lines):
        row = lines[name]
        if row.get("v") != VERSION:
            first_build.append(name)
            continue
        size = row.get("bytes") or 0
        by_magic[row.get("magic")][0] += 1
        by_magic[row.get("magic")][1] += size
        by_decode[row.get("decode")][0] += 1
        by_decode[row.get("decode")][1] += size
        b = row.get("blocks") or {}
        for k, v in b.items():
            blocks[k] += v
        for text in row.get("open_messages") or []:
            messages[text] += 1
        head = row.get("header")
        if head:
            for k in variety:
                value = _month(head.get("datetime")) if k == "datetime (month)" else _key(head.get(k))
                variety[k][value] += 1
            res, origin = head.get("res") or [0, 0], head.get("origin") or [0, 0]
            group = origins[f"{head.get('crs')} res {_key(res)}"]
            group["tile"][f"{_key(_mod(origin[0], TILE))}, {_key(_mod(origin[1], TILE))}"] += 1
            group["pixel"][f"{_key(_mod(origin[0], res[0]))}, {_key(_mod(origin[1], res[1]))}"] += 1
        if row.get("magic") == "unread":
            unread.append({"name": name, "error": row.get("error")})
        if b.get("checksum") and not b.get("failed"):
            checksum_only.append({"name": name, "checksum": b["checksum"], "total": b.get("total"),
                                  "error": row.get("error")})
        if row.get("decode") != "ok":
            not_ok.append({"name": name, "magic": row.get("magic"), "decode": row.get("decode"),
                           "blocks": row.get("blocks"), "error": row.get("error")})
            continue
        if b.get("checked") == b.get("total"):
            ok_verified += 1
        elif not b.get("checked"):
            ok_unchecked += 1
        else:
            ok_partly += 1
        if b.get("zero"):
            zero_but_ok.append({"name": name, "zero": b["zero"], "total": b["total"]})
        share = (row.get("values") or {}).get("zero_share") or 0
        if b.get("checked", 0) < b.get("total", 0) and share > 0:
            unverified_zero.append({"name": name, "zero_share": share, "min": (row.get("values") or {}).get("min")})
    kept = [r for r in lines.values() if r.get("v") == VERSION]
    return {
        "files": len(kept), "bytes": sum((r.get("bytes") or 0) for r in kept),
        "first_build": first_build,
        "by_magic": {k: {"files": v[0], "bytes": v[1]} for k, v in sorted(by_magic.items(), key=lambda kv: str(kv[0]))},
        "by_decode": {k: {"files": v[0], "bytes": v[1]} for k, v in sorted(by_decode.items(), key=lambda kv: str(kv[0]))},
        "ok": {"verified": ok_verified, "no_checksum": ok_unchecked, "partly": ok_partly},
        "blocks": dict(blocks),
        "checksum_only": checksum_only,
        "open_messages": dict(messages.most_common()),
        "variety": {k: dict(v.most_common()) for k, v in variety.items()},
        "origins": {g: {"tile": dict(v["tile"].most_common()), "pixel": dict(v["pixel"].most_common()),
                        "on_pixel": sum(n for key, n in v["pixel"].items() if key == "0, 0"),
                        "files": sum(v["pixel"].values())}
                    for g, v in sorted(origins.items())},
        "not_ok": not_ok, "zero_but_ok": zero_but_ok, "unverified_zero_share": unverified_zero, "unread": unread,
    }


def _listed(out: List[str], rows: List[dict], list_max: int, text: Callable[[dict], str]) -> None:
    for row in rows[:list_max]:
        out.append("  " + text(row))
    if len(rows) > list_max:
        out.append(f"  and {len(rows) - list_max} more (--json lists all)")


def _capped(items: List[Tuple[str, int]], fmt: str = "{}: {}") -> str:
    text = "; ".join(fmt.format(k, n) for k, n in items[:12])
    return text + (f"; and {len(items) - 12} more" if len(items) > 12 else "")


def format_summary(s: dict, list_max: Optional[int] = None) -> str:
    """The summary as ASCII text (at most `list_max`, by default LIST_MAX, names per list)."""
    list_max = LIST_MAX if list_max is None else list_max
    out = [f"files {s['files']}, {s['bytes'] / 1e9:.2f} GB"]
    if s["first_build"]:
        out.append(f"lines of the first build (no \"v\": 2), counted apart and not summarised: "
                   f"{len(s['first_build'])}")
        _listed(out, [{"name": n} for n in s["first_build"]], list_max, lambda r: r["name"])
    for title, key in (("by magic", "by_magic"), ("by decode", "by_decode")):
        out.append(f"{title}:")
        for k, v in s[key].items():
            out.append(f"  {k}: {v['files']} files, {v['bytes'] / 1e9:.2f} GB")
    ok = s["ok"]
    out.append(f"ok files: {ok['verified']} verified (checked == total), {ok['no_checksum']} with no checksum, "
               f"{ok['partly']} partly checked")
    out.append("blocks: " + ", ".join(f"{k} {s['blocks'].get(k, 0)}"
                                      for k in ("total", "sparse", "failed", "checked", "checksum", "zero")))
    out.append(f"GDAL passed, the check refused (checksum above 0, failed 0): {len(s['checksum_only'])}")
    _listed(out, s["checksum_only"], list_max,
            lambda r: f"{r['name']}: checksum {r['checksum']} of {r['total']} blocks: {r.get('error')}")
    out.append(f"open messages (distinct: {len(s['open_messages'])}):")
    _listed(out, [{"text": t, "n": n} for t, n in s["open_messages"].items()], list_max,
            lambda r: f"{r['n']} files: {r['text']}")
    out.append("header variety (files per value):")
    for k, counts in s["variety"].items():
        out.append(f"  {k}: {_capped(list(counts.items()))}")
    out.append(f"origins per crs and res (modulo {_key(TILE)} m, and modulo the pixel):")
    for group, v in s["origins"].items():
        on = "yes" if v["on_pixel"] == v["files"] else f"no ({v['files'] - v['on_pixel']} of {v['files']} off)"
        out.append(f"  {group}: {v['files']} files, edges on multiples of the pixel: {on}")
        out.append("    mod tile: " + _capped(list(v["tile"].items()), "({}): {}"))
        out.append("    mod pixel: " + _capped(list(v["pixel"].items()), "({}): {}"))
    out.append(f"not ok: {len(s['not_ok'])}")

    def why(row):
        b = row.get("blocks") or {}
        counts = (f" [failed {b.get('failed')}, checksum {b.get('checksum')} of {b.get('checked')} checked, "
                  f"sparse {b.get('sparse')}, zero {b.get('zero')} of {b.get('total')}]") if b else ""
        return f"{row['name']}: {row['decode']}, {row['magic']}{counts}: {row.get('error')}"
    _listed(out, s["not_ok"], list_max, why)
    out.append(f"ok, with blocks of nothing but 0: {len(s['zero_but_ok'])}")
    _listed(out, s["zero_but_ok"], list_max, lambda r: f"{r['name']}: {r['zero']} of {r['total']} blocks")
    out.append(f"ok but not verified, with pixels of exactly 0 (a zeroed stretch shorter than a block shows only "
               f"here): {len(s['unverified_zero_share'])}")
    _listed(out, s["unverified_zero_share"], list_max,
            lambda r: f"{r['name']}: zero_share {r['zero_share']:.6f}, min {r['min']}")
    out.append(f"unread: {len(s['unread'])}")
    _listed(out, s["unread"], list_max, lambda r: f"{r['name']}: {r.get('error')}")
    return "\n".join(line.encode("ascii", "replace").decode("ascii") for line in out)


# ------------------------------------------------------------------------------------------------------ main

def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="A read-only inventory of a folder of rasters: hashes, headers, "
                                                 "every block decoded and checked (one JSON line per file).")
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
