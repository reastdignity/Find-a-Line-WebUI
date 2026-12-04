"""tools/raster_inventory.py: a read-only scan of a folder of rasters (hash, header, every block decoded, one JSON
line per file), on small GeoTIFFs written here and damaged on purpose: zeroed headers, blocks and offsets, a file cut
short, an uncompressed strip of zeros, a BigTIFF, a file that is no TIFF; the resume, the order, Ctrl-C, the memory
bound and the summary."""

import hashlib
import json
import logging
import os
import struct
import sys
import threading
import time

_GDAL_KEYS = ("GDAL_PAM_ENABLED", "GDAL_NUM_THREADS", "GDAL_DISABLE_READDIR_ON_OPEN")
_ENV_BEFORE = {k: os.environ.get(k) for k in _GDAL_KEYS}

import numpy as np  # noqa: E402
import pytest  # noqa: E402
import rasterio  # noqa: E402
import rasterio.io  # noqa: E402
from rasterio.transform import from_origin  # noqa: E402

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools"))
import raster_inventory as ri  # noqa: E402

_ENV_AFTER_IMPORT = {k: os.environ.get(k) for k in _GDAL_KEYS}

W, H, B = 600, 500, 256          # 3 x 2 blocks of 256 px
KEYS = {"name", "bytes", "mtime", "magic", "sha256", "header", "blocks", "values", "decode", "error", "seconds"}
HEADER_KEYS = {"crs", "width", "height", "res", "origin", "dtype", "bands", "nodata", "area_or_point", "compression",
               "predictor", "tiled", "block", "overviews", "bigtiff"}


def test_importing_the_tool_changes_no_setting_of_this_process():
    """GDAL's settings are the script's, and scan()'s while it runs: the other tests of a pytest worker keep theirs."""
    assert _ENV_AFTER_IMPORT == _ENV_BEFORE
    assert set(ri.GDAL_SETTINGS) == set(_GDAL_KEYS)


def _values(nodata=-9999.0):
    a = (np.arange(W * H, dtype="float32").reshape(H, W) % 997) + 1
    a[:10, :10] = nodata          # 100 nodata pixels
    return a


def _tif(path, nodata=-9999.0, values=None, **kw):
    profile = dict(driver="GTiff", width=W, height=H, count=1, dtype="float32", crs="EPSG:25830",
                   transform=from_origin(400000, 4500000, 2, 2), nodata=nodata)
    profile.update(kw)
    with rasterio.open(path, "w", **profile) as ds:
        ds.write(_values(nodata) if values is None else values, 1)
    return str(path)


def _tiled(path, **kw):
    return _tif(path, tiled=True, blockxsize=B, blockysize=B, compress="deflate", **kw)


def _block(path, col, row):
    with rasterio.open(path) as ds:
        return (int(ds.get_tag_item(f"BLOCK_OFFSET_{col}_{row}", "TIFF", bidx=1)),
                int(ds.get_tag_item(f"BLOCK_SIZE_{col}_{row}", "TIFF", bidx=1)))


def _patch(path, offset, data):
    with open(path, "r+b") as f:
        f.seek(offset)
        f.write(data)


def _tile_offsets_entry(path, index):
    """Where the TileOffsets array (tag 324, classic little-endian TIFF, LONG) holds entry `index`."""
    with open(path, "rb") as f:
        b = f.read()
    assert b[:4] == b"II*\x00"
    ifd = struct.unpack_from("<I", b, 4)[0]
    for i in range(struct.unpack_from("<H", b, ifd)[0]):
        tag, typ, count, value = struct.unpack_from("<HHII", b, ifd + 2 + 12 * i)
        if tag == 324:
            assert typ == 4
            return value + 4 * index
    raise AssertionError("no TileOffsets")


def _scan(folder, out, **kw):
    kw.setdefault("log", lambda text: None)
    return ri.scan(str(folder), str(out), **kw)


def _lines(out):
    with open(out, encoding="utf-8") as f:
        return [json.loads(t) for t in f]


def _one(tmp_path, name, make, **kw):
    folder = tmp_path / "in"
    folder.mkdir(exist_ok=True)
    make(str(folder / name))
    out = tmp_path / "inv.jsonl"
    _scan(folder, out, include=[name], **kw)
    rows = [r for r in _lines(out) if r["name"] == name]
    assert len(rows) == 1
    return rows[0]


# ------------------------------------------------------------------------------------------- format and damage

def test_a_good_tiled_deflate_file(tmp_path):
    row = _one(tmp_path, "good.tif", _tiled)
    path = tmp_path / "in" / "good.tif"
    assert set(row) == KEYS and set(row["header"]) == HEADER_KEYS
    assert row["magic"] == "tiff" and row["decode"] == "ok" and row["error"] is None
    assert row["sha256"] == hashlib.sha256(path.read_bytes()).hexdigest()
    assert row["bytes"] == path.stat().st_size
    assert row["mtime"].endswith("Z") and len(row["mtime"]) == 20
    h = row["header"]
    assert h["crs"] == "EPSG:25830" and (h["width"], h["height"]) == (W, H)
    assert h["res"] == [2.0, 2.0] and h["origin"] == [400000.0, 4500000.0]
    assert h["dtype"] == "float32" and h["bands"] == 1 and h["nodata"] == -9999
    assert h["compression"] == "DEFLATE" and h["tiled"] is True and h["block"] == [B, B]
    assert h["bigtiff"] is False and h["overviews"] == [] and h["area_or_point"] == "Area"
    assert row["blocks"] == {"total": 6, "sparse": 0, "failed": 0, "zero": 0}
    assert row["values"]["min"] == 1.0 and row["values"]["max"] == 997.0
    assert row["values"]["valid_share"] == pytest.approx(1 - 100 / (W * H))


def test_first_4kb_zeroed_is_zeros_and_not_ok(tmp_path):
    def make(p):
        _tiled(p)
        _patch(p, 0, bytes(4096))
    row = _one(tmp_path, "zeros.tif", make)
    assert row["magic"] == "zeros" and row["decode"] != "ok" and row["header"] is None and row["error"]
    assert row["sha256"]


def test_a_zeroed_middle_block_is_failed(tmp_path):
    def make(p):
        _tiled(p)
        offset, size = _block(p, 1, 0)
        _patch(p, offset, bytes(size))
    row = _one(tmp_path, "block.tif", make)
    assert row["blocks"] == {"total": 6, "sparse": 0, "failed": 1, "zero": 0}
    assert row["decode"] == "failed" and row["error"].startswith("block 1,0: ")
    assert row["values"]["valid_share"] < 1 - 100 / (W * H) - 0.1   # a sixth of the pixels not valid


def test_a_zeroed_offset_is_sparse(tmp_path):
    def make(p):
        _tiled(p)
        _patch(p, _tile_offsets_entry(p, 1 * 3 + 1), struct.pack("<I", 0))
    row = _one(tmp_path, "sparse.tif", make)
    assert row["blocks"]["sparse"] == 1 and row["blocks"]["failed"] == 0
    assert row["decode"] == "failed" and "sparse" in row["error"] and row["error"].startswith("block 1,1")


def test_a_file_cut_short_is_not_ok(tmp_path):
    def make(p):
        _tiled(p)
        size = os.path.getsize(p)
        with open(p, "r+b") as f:
            f.truncate(size - 6000)
    row = _one(tmp_path, "short.tif", make)
    assert row["decode"] != "ok" and row["error"]
    if row["blocks"] is not None:
        assert row["blocks"]["failed"] >= 1


def test_an_uncompressed_strip_of_zeros_decodes_and_shows_in_zero(tmp_path):
    def make(p):
        _tif(p)
        offset, size = _block(p, 0, 10)
        _patch(p, offset, bytes(size))
    row = _one(tmp_path, "strip.tif", make)
    h = row["header"]
    assert h["tiled"] is False and h["compression"] is None and h["block"][0] == W
    assert row["decode"] == "ok" and row["blocks"]["zero"] == 1 and row["blocks"]["failed"] == 0
    assert row["values"]["min"] == 0.0


def test_a_bigtiff(tmp_path):
    row = _one(tmp_path, "big.tif", lambda p: _tiled(p, BIGTIFF="YES"))
    assert row["magic"] == "bigtiff" and row["header"]["bigtiff"] is True and row["decode"] == "ok"
    assert row["blocks"]["total"] == 6


def test_a_file_that_is_no_tiff(tmp_path):
    def make(p):
        with open(p, "wb") as f:
            f.write(b"\x89PNG\r\n\x1a\n" + bytes(range(256)) * 4)
    row = _one(tmp_path, "notes.tif", make)
    assert row["magic"] == "other" and row["decode"] == "skipped" and row["header"] is None
    assert "not a TIFF" in row["error"]


def test_a_nodata_that_is_no_json_number_is_null():
    assert ri._nodata_json(float("nan")) is None and ri._nodata_json(float("-inf")) is None
    assert ri._nodata_json(-9999.0) == -9999 and ri._nodata_json(None) is None and ri._nodata_json(0.5) == 0.5


@pytest.mark.parametrize("nodata", [-9999, -32767])
def test_nodata_is_read_from_the_file(tmp_path, nodata):
    row = _one(tmp_path, f"nd{-nodata}.tif", lambda p: _tiled(p, nodata=float(nodata)))
    assert row["header"]["nodata"] == nodata
    assert row["values"]["min"] == 1.0 and row["values"]["valid_share"] == pytest.approx(1 - 100 / (W * H))


def test_an_error_gdal_only_logs_counts_as_failed(tmp_path, monkeypatch):
    original = rasterio.io.DatasetReader.read

    def read(self, *args, **kwargs):
        window = kwargs.get("window")
        if window is not None and int(window.col_off) == B and int(window.row_off) == B:
            logging.getLogger("rasterio._err").info("GDAL signalled an error: err_no=1, msg='made up'")
        return original(self, *args, **kwargs)

    monkeypatch.setattr(rasterio.io.DatasetReader, "read", read)
    row = _one(tmp_path, "logged.tif", _tiled)
    assert row["blocks"]["failed"] == 1 and row["decode"] == "failed"
    assert row["error"].startswith("block 1,1: ") and "made up" in row["error"]
    assert ri._ERRORS not in logging.getLogger("rasterio").handlers   # taken off after the scan


@pytest.mark.parametrize("big", [False, True])
def test_from_disk_the_same_line_as_from_memory(tmp_path, big, monkeypatch):
    kw = {"BIGTIFF": "YES"} if big else {}
    memory = _one(tmp_path, "f.tif", lambda p: _tiled(p, **kw))
    monkeypatch.setattr(ri, "DECODE_RESERVE", 1024)
    item = ri.list_files(str(tmp_path / "in"), ["f.tif"])[0]
    assert ri._cost(item["bytes"], 2048) == (ri.CHUNK + 1024, False)
    disk = ri.inspect_file(item, in_memory=False)
    for line in (memory, disk):
        line.pop("seconds")
    assert disk == memory and disk["decode"] == "ok"


def test_a_block_larger_than_the_cap_is_read_in_parts(tmp_path, monkeypatch):
    monkeypatch.setattr(ri, "BLOCK_CAP", B * 4 * 16)  # 16 rows of a block at a time
    calls = []
    original = rasterio.io.DatasetReader.read

    def read(self, *args, **kwargs):
        calls.append(kwargs.get("window"))
        return original(self, *args, **kwargs)

    monkeypatch.setattr(rasterio.io.DatasetReader, "read", read)
    row = _one(tmp_path, "parts.tif", _tiled)
    # rows of blocks 256 and 244 px high: 16 parts each, three columns
    assert row["blocks"] == {"total": 6, "sparse": 0, "failed": 0, "zero": 0} and len(calls) == 3 * (16 + 16)
    assert row["decode"] == "ok" and row["values"]["max"] == 997.0
    assert row["values"]["valid_share"] == pytest.approx(1 - 100 / (W * H))


def test_an_unforeseen_error_ends_in_the_line(tmp_path, monkeypatch):
    def boom(*args, **kwargs):
        raise MemoryError("no room")
    monkeypatch.setattr(ri, "_read_and_hash", boom)
    row = _one(tmp_path, "g.tif", _tiled)
    assert row["sha256"] is None and row["decode"] == "skipped" and row["error"] == "MemoryError: no room"


# --------------------------------------------------------------------------------------------- read-only

def _snapshot(folder):
    out = {}
    for root, dirs, names in os.walk(folder):
        for n in dirs + names:
            p = os.path.join(root, n)
            st = os.stat(p)
            out[p] = (st.st_size, st.st_mtime_ns, open(p, "rb").read() if os.path.isfile(p) else None)
    return out


def test_a_scan_changes_nothing_in_the_folder(tmp_path):
    folder = tmp_path / "in"
    (folder / "sub").mkdir(parents=True)
    _tiled(str(folder / "good.tif"))
    _tif(str(folder / "sub" / "strip.tif"))
    p = _tiled(str(folder / "bad.tif"))
    offset, size = _block(p, 1, 0)
    _patch(p, offset, bytes(size))
    (folder / "readme.txt").write_text("x")
    before = _snapshot(folder)
    time.sleep(0.05)
    during = []
    _scan(folder, tmp_path / "inv.jsonl", threads=2,
          on_line=lambda r: during.append({k: os.environ.get(k) for k in _GDAL_KEYS}))
    assert _snapshot(folder) == before
    names = sorted(r["name"] for r in _lines(tmp_path / "inv.jsonl"))
    assert names == ["bad.tif", "good.tif", "readme.txt", "sub/strip.tif"]
    assert during and all(env == ri.GDAL_SETTINGS for env in during)
    assert {k: os.environ.get(k) for k in _GDAL_KEYS} == _ENV_BEFORE      # restored after the scan


def test_a_file_in_memory_is_read_once_and_never_opened_by_gdal(tmp_path, monkeypatch):
    folder = _folder_of(tmp_path, 1)
    opened = []
    real_open = open

    def counting_open(path, *args, **kwargs):
        opened.append((os.path.basename(str(path)), args[0] if args else kwargs.get("mode", "r")))
        return real_open(path, *args, **kwargs)

    def no_gdal_open(*args, **kwargs):
        raise AssertionError("rasterio.open on a file held in memory")

    monkeypatch.setattr(ri, "open", counting_open, raising=False)
    monkeypatch.setattr(ri.rasterio, "open", no_gdal_open)
    _scan(folder, tmp_path / "inv.jsonl")
    assert [o for o in opened if o[0] == "f0.tif"] == [("f0.tif", "rb")]
    row = _lines(tmp_path / "inv.jsonl")[0]
    assert row["decode"] == "ok" and row["sha256"] == hashlib.sha256((folder / "f0.tif").read_bytes()).hexdigest()


def test_a_progress_line(tmp_path, monkeypatch):
    folder = _folder_of(tmp_path, 4)
    bad = str(folder / "f3.tif")
    offset, size = _block(bad, 1, 0)
    _patch(bad, offset, bytes(size))
    monkeypatch.setattr(ri, "PROGRESS_FILES", 2)
    said = []
    ri.scan(str(folder), str(tmp_path / "inv.jsonl"), threads=1, log=said.append)
    progress = [s for s in said if s.startswith("progress: ")]
    assert progress[0].startswith("progress: 2 files done, 2 left, ") and progress[0].endswith(" 0 not ok")
    assert " GB, " in progress[0] and " MB/s, " in progress[0]
    assert said[0].startswith("scan: 4 files, 0 already in the inventory, 4 to read")
    assert said[-1].startswith("end: 4 files done, 0 left, ") and said[-1].endswith(" 1 not ok")


@pytest.mark.parametrize("where", ["inv.jsonl", "sub/inv.jsonl"])
def test_out_inside_the_folder_is_refused(tmp_path, where, monkeypatch):
    folder = tmp_path / "in"
    (folder / "sub").mkdir(parents=True)
    _tiled(str(folder / "good.tif"))
    opened = []
    monkeypatch.setattr(ri, "inspect_file", lambda *a, **k: opened.append(a))
    before = _snapshot(folder)
    with pytest.raises(ValueError, match="inside the scanned folder"):
        _scan(folder, folder / where)
    assert ri.main(["scan", str(folder), "--out", str(folder / where)]) == 2
    assert ri.main(["scan", str(folder / "sub" / ".."), "--out", str(folder / where)]) == 2
    assert _snapshot(folder) == before and not opened


# ----------------------------------------------------------------------------------- resume, order, memory

def _folder_of(tmp_path, n):
    folder = tmp_path / "in"
    folder.mkdir()
    for i in range(n):
        _tiled(str(folder / f"f{i}.tif"))
    return folder


def test_a_second_scan_skips_what_is_held_and_reads_what_changed(tmp_path):
    folder = _folder_of(tmp_path, 3)
    out = tmp_path / "inv.jsonl"
    seen = []
    _scan(folder, out, on_line=lambda r: seen.append(r["name"]))
    assert sorted(seen) == ["f0.tif", "f1.tif", "f2.tif"]
    seen.clear()
    _scan(folder, out, on_line=lambda r: seen.append(r["name"]))
    assert seen == []
    os.utime(folder / "f1.tif", (time.time() + 10, time.time() + 10))
    _scan(folder, out, on_line=lambda r: seen.append(r["name"]))
    assert seen == ["f1.tif"]
    assert len(_lines(out)) == 4 and len(ri.read_inventory(str(out))) == 3


def test_a_torn_last_line_and_an_unread_file_are_read_again(tmp_path):
    folder = _folder_of(tmp_path, 3)
    out = tmp_path / "inv.jsonl"
    _scan(folder, out)
    rows = _lines(out)
    rows[0]["sha256"] = None
    text = "".join(json.dumps(r) + "\n" for r in rows[:2]) + json.dumps(rows[2])[:30]   # torn
    out.write_text(text, encoding="utf-8")
    seen = []
    _scan(folder, out, on_line=lambda r: seen.append(r["name"]))
    assert sorted(seen) == sorted([rows[0]["name"], rows[2]["name"]])
    held = ri.read_inventory(str(out))
    assert len(held) == 3 and all(r["sha256"] for r in held.values())


def test_ctrl_c_keeps_whole_lines_and_the_rest_follows(tmp_path):
    folder = _folder_of(tmp_path, 5)
    out = tmp_path / "inv.jsonl"
    count = []

    def interrupt(row):
        count.append(row)
        if len(count) == 2:
            raise KeyboardInterrupt

    stats = _scan(folder, out, threads=1, on_line=interrupt)
    assert stats["stopped"] is True
    text = out.read_text(encoding="utf-8")
    assert text.endswith("\n") and len(_lines(out)) == 2
    seen = []
    _scan(folder, out, on_line=lambda r: seen.append(r["name"]))
    assert len(seen) == 3 and len(_lines(out)) == 5 and len(ri.read_inventory(str(out))) == 5


def test_first_written_files_come_first_then_by_name(tmp_path):
    folder = _folder_of(tmp_path, 4)
    base = ri.parse_utc("2026-11-10T00:00:00Z")
    for i, day in enumerate((1, 12, 11, 20)):          # f1 and f2 written between the 10th and the 13th
        t = base + (day - 10) * 86400 if day >= 10 else base - 9 * 86400
        os.utime(folder / f"f{i}.tif", (t, t))
    out = tmp_path / "inv.jsonl"
    first = (ri.parse_utc("2026-11-10T00:00:00Z"), ri.parse_utc("2026-11-13T23:59:59Z"))
    _scan(folder, out, threads=1, first_written=first)
    assert [r["name"] for r in _lines(out)] == ["f1.tif", "f2.tif", "f0.tif", "f3.tif"]
    assert ri.main(["scan", str(folder), "--out", str(tmp_path / "b.jsonl"), "--threads", "1",
                    "--first-written", "2026-11-10T00:00:00Z", "2026-11-13T23:59:59Z", "--limit", "2"]) == 0
    assert [r["name"] for r in _lines(tmp_path / "b.jsonl")] == ["f1.tif", "f2.tif"]


def test_include_exclude_and_limit(tmp_path):
    folder = _folder_of(tmp_path, 3)
    (folder / "x.TIF").write_bytes((folder / "f0.tif").read_bytes())
    out = tmp_path / "inv.jsonl"
    _scan(folder, out, include=["*.tif"], exclude=["F1.*"], limit=2, threads=1)
    assert [r["name"] for r in _lines(out)] == ["f0.tif", "f2.tif"]
    _scan(folder, out, include=["*.tif"], exclude=["F1.*"])
    assert [r["name"] for r in _lines(out)][2:] == ["x.TIF"]


def _in_flight(monkeypatch):
    lock, now, peak = threading.Lock(), [0], [0]
    original = ri.inspect_file

    def wrapped(*args, **kwargs):
        with lock:
            now[0] += 1
            peak[0] = max(peak[0], now[0])
        time.sleep(0.2)
        try:
            return original(*args, **kwargs)
        finally:
            with lock:
                now[0] -= 1

    monkeypatch.setattr(ri, "inspect_file", wrapped)
    return peak


def test_the_memory_bound_lowers_the_threads(tmp_path, monkeypatch):
    folder = _folder_of(tmp_path, 4)
    size = os.path.getsize(folder / "f0.tif")
    monkeypatch.setattr(ri, "DECODE_RESERVE", 1000)
    peak = _in_flight(monkeypatch)
    _scan(folder, tmp_path / "a.jsonl", threads=4, max_memory_gb=(size + 1000) * 1.5 / 2**30)
    assert peak[0] == 1 and len(_lines(tmp_path / "a.jsonl")) == 4
    peak[0] = 0
    _scan(folder, tmp_path / "b.jsonl", threads=4, max_memory_gb=(size + 1000) * 2.5 / 2**30)
    assert peak[0] == 2
    peak[0] = 0
    _scan(folder, tmp_path / "c.jsonl", threads=4, max_memory_gb=1)
    assert peak[0] == 4


def test_a_file_above_the_bound_is_decoded_from_disk(tmp_path, monkeypatch):
    folder = _folder_of(tmp_path, 1)
    modes = []
    original = ri.inspect_file
    monkeypatch.setattr(ri, "inspect_file", lambda item, **kw: (modes.append(kw["in_memory"]), original(item, **kw))[1])
    monkeypatch.setattr(ri, "DECODE_RESERVE", 1000)
    _scan(folder, tmp_path / "a.jsonl", max_memory_gb=2000 / 2**30)
    assert modes == [False] and _lines(tmp_path / "a.jsonl")[0]["decode"] == "ok"


# ---------------------------------------------------------------------------------------------- summary

def test_summary(tmp_path, monkeypatch, capsys):
    folder = tmp_path / "in"
    folder.mkdir()
    _tiled(str(folder / "a.tif"))
    _tif(str(folder / "b.tif"), transform=from_origin(400001, 4500000, 2, 2))   # an edge off the pixel
    for i in range(3):
        p = _tiled(str(folder / f"bad{i}.tif"))
        offset, size = _block(p, 1, 0)
        _patch(p, offset, bytes(size))
    (folder / "z.tif").write_bytes(bytes(5000))
    out = tmp_path / "inv.jsonl"
    _scan(folder, out)
    s = ri.summarize(ri.read_inventory(str(out)))
    assert s["files"] == 6 and s["by_magic"]["tiff"]["files"] == 5 and s["by_magic"]["zeros"]["files"] == 1
    assert s["by_decode"]["ok"]["files"] == 2 and s["by_decode"]["failed"]["files"] == 3
    assert s["blocks"]["failed"] == 3
    assert s["variety"]["compression"] == {"DEFLATE": 4, "null": 1}
    group = s["origins"]["EPSG:25830 res 2 x 2"]
    assert group["files"] == 5 and group["on_pixel"] == 4 and group["pixel"] == {"0, 0": 4, "1, 0": 1}
    assert group["tile"] == {"0, 0": 4, "1, 0": 1}
    assert [r["name"] for r in s["not_ok"]] == ["bad0.tif", "bad1.tif", "bad2.tif", "z.tif"]
    monkeypatch.setattr(ri, "LIST_MAX", 2)
    assert ri.main(["summary", str(out)]) == 0
    text = capsys.readouterr().out
    text.encode("ascii")
    assert "bad0.tif" in text and "bad1.tif" in text and "bad2.tif" not in text and "and 2 more" in text
    assert "edges on multiples of the pixel: no (1 of 5 off)" in text
    assert ri.main(["summary", str(out), "--json"]) == 0
    assert len(json.loads(capsys.readouterr().out)["not_ok"]) == 4
