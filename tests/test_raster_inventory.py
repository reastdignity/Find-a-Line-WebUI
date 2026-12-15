"""tools/raster_inventory.py: a read-only scan of a folder of rasters (hash, header, every block decoded and a
DEFLATE block's own checksum verified, one JSON line of version 2 per file), on small GeoTIFFs written here and
damaged on purpose: zeroed headers, blocks, offsets and stretches inside a tile (plain, BigTIFF, COG; predictors 1, 2,
3), a file cut short, an uncompressed strip of zeros, a file that is no TIFF; messages at open; --out by identity; the
resume, the order, Ctrl-C, the memory bound and the summary."""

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
import rasterio.shutil  # noqa: E402
from rasterio.transform import from_origin  # noqa: E402

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools"))
import raster_inventory as ri  # noqa: E402

_ENV_AFTER_IMPORT = {k: os.environ.get(k) for k in _GDAL_KEYS}

W, H, B = 600, 500, 256          # 3 x 2 blocks of 256 px
KEYS = {"v", "name", "bytes", "mtime", "magic", "sha256", "header", "open_messages", "blocks", "values", "decode",
        "error", "seconds"}
HEADER_KEYS = {"crs", "width", "height", "res", "origin", "dtype", "bands", "nodata", "area_or_point", "compression",
               "predictor", "tiled", "block", "overviews", "bigtiff", "datetime", "software"}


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
    assert h["datetime"] is None and h["software"] is None and row["v"] == 2 and row["open_messages"] == []
    assert row["blocks"] == {"total": 6, "sparse": 0, "failed": 0, "checked": 6, "checksum": 0, "zero": 0}
    assert row["values"]["zero_share"] == 0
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
    assert row["blocks"] == {"total": 6, "sparse": 0, "failed": 1, "checked": 6, "checksum": 1, "zero": 0}
    assert row["decode"] == "failed" and row["error"].startswith("block 1,0: checksum: ")
    assert row["values"]["valid_share"] < 1 - 100 / (W * H) - 0.1   # a sixth of the pixels not valid


def test_a_zeroed_offset_is_sparse(tmp_path):
    def make(p):
        _tiled(p)
        _patch(p, _tile_offsets_entry(p, 1 * 3 + 1), struct.pack("<I", 0))
    row = _one(tmp_path, "sparse.tif", make)
    assert row["blocks"]["sparse"] == 1 and row["blocks"]["failed"] == 0
    assert row["blocks"]["checked"] == 5 and row["blocks"]["checksum"] == 0
    assert row["decode"] == "sparse" and "sparse" in row["error"] and row["error"].startswith("block 1,1")


def test_a_file_cut_short_is_not_ok(tmp_path):
    def make(p):
        _tiled(p)
        size = os.path.getsize(p)
        with open(p, "r+b") as f:
            f.truncate(size - 6000)
    row = _one(tmp_path, "short.tif", make)
    assert row["decode"] == "failed" and row["error"]
    assert row["blocks"]["failed"] >= 1 and row["blocks"]["checksum"] >= 1


def test_an_uncompressed_strip_of_zeros_decodes_and_shows_in_zero(tmp_path):
    def make(p):
        _tif(p)
        offset, size = _block(p, 0, 10)
        _patch(p, offset, bytes(size))
    row = _one(tmp_path, "strip.tif", make)
    h = row["header"]
    assert h["tiled"] is False and h["compression"] is None and h["block"][0] == W
    assert row["decode"] == "ok" and row["blocks"]["zero"] == 1 and row["blocks"]["failed"] == 0
    assert row["blocks"]["checked"] == 0 and row["values"]["min"] == 0.0
    assert row["values"]["zero_share"] == pytest.approx(3 * W / (W * H))   # one strip of 3 rows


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
    assert row["blocks"] == {"total": 6, "sparse": 0, "failed": 0, "checked": 6, "checksum": 0, "zero": 0}
    assert len(calls) == 3 * (16 + 16)
    assert row["decode"] == "ok" and row["values"]["max"] == 997.0
    assert row["values"]["valid_share"] == pytest.approx(1 - 100 / (W * H))


def test_no_room_for_the_bytes_is_unread(tmp_path, monkeypatch):
    def boom(*args, **kwargs):
        raise MemoryError("no room")
    monkeypatch.setattr(ri, "_read_and_hash", boom)
    row = _one(tmp_path, "g.tif", _tiled)
    assert row["magic"] == "unread" and row["sha256"] is None and row["decode"] == "skipped"
    assert row["error"] == "read: MemoryError: no room" and row["header"] is None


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


def _line(name, **kw):
    """A version-2 line for the summary's tests."""
    row = {"v": 2, "name": name, "bytes": 1000, "mtime": "2026-11-11T10:00:00Z", "magic": "tiff", "sha256": "ab",
           "header": {"crs": "EPSG:25830", "width": 10, "height": 10, "res": [1.0, 1.0], "origin": [0.0, 10.0],
                      "dtype": "float32", "bands": 1, "nodata": -9999, "area_or_point": "Area",
                      "compression": "DEFLATE", "predictor": None, "tiled": True, "block": [256, 256],
                      "overviews": [], "bigtiff": False, "datetime": "2026:11:11 10:00:00", "software": "x"},
           "open_messages": [], "blocks": {"total": 4, "sparse": 0, "failed": 0, "checked": 4, "checksum": 0,
                                           "zero": 0},
           "values": {"min": 1.0, "max": 2.0, "valid_share": 1.0, "zero_share": 0.0}, "decode": "ok", "error": None,
           "seconds": 0.1}
    for k, v in kw.items():
        if isinstance(v, dict) and isinstance(row.get(k), dict):
            row[k] = dict(row[k], **v)
        else:
            row[k] = v
    return row


def test_summary_of_version_2(tmp_path, monkeypatch, capsys):
    rows = [
        _line("good.tif"),
        _line("lzw.tif", header={"compression": "LZW", "software": "y", "datetime": "2026:12:01 00:00:00"},
              blocks={"checked": 0}, values={"min": 0.0, "zero_share": 0.01}),
        _line("refused.tif", blocks={"checksum": 1}, decode="failed", error="block 1,0: checksum: Error -3"),
        _line("gdal.tif", blocks={"failed": 1, "checksum": 1}, decode="failed", error="block 0,0: checksum: x"),
        _line("sparse.tif", blocks={"sparse": 1, "checked": 3}, decode="sparse", error="block 1,1: sparse"),
        _line("msg.tif", open_messages=["GeoTIFF tags apparently corrupt, they are being ignored."]),
        _line("msg2.tif", open_messages=["GeoTIFF tags apparently corrupt, they are being ignored."]),
        _line("locked.tif", magic="unread", sha256=None, header=None, blocks=None, values=None, decode="skipped",
              error="read: PermissionError: locked"),
        {"name": "old.tif", "bytes": 5, "mtime": "2026-11-11T10:00:00Z", "magic": "tiff", "sha256": "cd",
         "decode": "ok"},
    ]
    out = tmp_path / "inv.jsonl"
    out.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    s = ri.summarize(ri.read_inventory(str(out)))
    assert s["files"] == 8 and s["first_build"] == ["old.tif"]
    assert s["by_decode"]["ok"]["files"] == 4 and s["by_decode"]["sparse"]["files"] == 1
    assert s["by_decode"]["failed"]["files"] == 2 and s["by_magic"]["unread"]["files"] == 1
    assert s["ok"] == {"verified": 3, "no_checksum": 1, "partly": 0}
    assert [r["name"] for r in s["checksum_only"]] == ["refused.tif"]
    assert s["blocks"]["checked"] == 4 * 5 + 3 and s["blocks"]["checksum"] == 2
    assert s["open_messages"] == {"GeoTIFF tags apparently corrupt, they are being ignored.": 2}
    assert s["variety"]["software"] == {"x": 6, "y": 1}
    assert s["variety"]["datetime (month)"] == {"2026-11": 6, "2026-12": 1}
    assert [r["name"] for r in s["unverified_zero_share"]] == ["lzw.tif"]
    assert [r["name"] for r in s["unread"]] == ["locked.tif"]
    assert ri.main(["summary", str(out)]) == 0
    text = capsys.readouterr().out
    text.encode("ascii")
    assert "lines of the first build" in text and "old.tif" in text
    assert "ok files: 3 verified (checked == total), 1 with no checksum, 0 partly checked" in text
    assert "GDAL passed, the check refused (checksum above 0, failed 0): 1" in text
    assert "  refused.tif: checksum 1 of 4 blocks" in text
    assert "2 files: GeoTIFF tags apparently corrupt" in text
    assert "lzw.tif: zero_share 0.010000, min 0.0" in text and "locked.tif: read: PermissionError" in text
    assert "checked 23, checksum 2" in text


# ------------------------------------------------------------------------------- the block's own check (F1)

def _noisy(seed, h=512, w=512):
    rng = np.random.default_rng(seed)
    return (np.cumsum(rng.normal(0, 1, (h, w)), axis=1) + 500).astype("float32")


def _write_kind(path, kind, predictor, values):
    h, w = values.shape
    profile = dict(driver="GTiff", width=w, height=h, count=1, dtype="float32", crs="EPSG:25830",
                   transform=from_origin(400000, 4500000, 0.5, 0.5), nodata=-32767.0, tiled=True,
                   blockxsize=B, blockysize=B, compress="deflate", predictor=predictor)
    if kind == "bigtiff":
        profile["BIGTIFF"] = "YES"
    target = path if kind != "cog" else path + ".src.tif"
    with rasterio.open(target, "w", **profile) as ds:
        ds.write(values, 1)
    if kind == "cog":
        rasterio.shutil.copy(target, path, driver="COG", compress="DEFLATE", predictor=predictor, blocksize=B)
        os.remove(target)
    return path


def _tiles(path):
    with rasterio.open(path) as ds:
        bh, bw = ds.block_shapes[0]
        cols, rows = -(-ds.width // bw), -(-ds.height // bh)
        return [(int(ds.get_tag_item(f"BLOCK_OFFSET_{c}_{r}", "TIFF", bidx=1)),
                 int(ds.get_tag_item(f"BLOCK_SIZE_{c}_{r}", "TIFF", bidx=1))) for r in range(rows) for c in range(cols)]


@pytest.mark.parametrize("kind", ["gtiff", "bigtiff", "cog"])
@pytest.mark.parametrize("predictor", [1, 2, 3])
def test_a_zeroed_stretch_inside_a_deflate_tile_is_refused(tmp_path, kind, predictor):
    import random
    import shutil
    folder = tmp_path / "in"
    folder.mkdir()
    values = _noisy(predictor)
    good = _write_kind(str(folder / "good.tif"), kind, predictor, values)
    tiles = _tiles(good)
    original = open(good, "rb").read()
    rng = random.Random(f"{kind}-{predictor}")
    for i in range(5):
        while True:
            offset, size = rng.choice(tiles)
            n = rng.choice([16, 64, 512])
            if size < n + 8:
                continue
            at = rng.randrange(offset + 2, offset + size - n - 4)
            if any(original[at:at + n]):
                break
        bad = str(folder / f"bad{i}.tif")
        shutil.copy(good, bad)
        _patch(bad, at, bytes(n))
    out = tmp_path / "inv.jsonl"
    _scan(folder, out)
    rows = ri.read_inventory(str(out))
    control = rows["good.tif"]
    assert control["decode"] == "ok" and control["blocks"]["checksum"] == 0
    assert control["blocks"]["checked"] == control["blocks"]["total"] == len(tiles)
    for i in range(5):
        row = rows[f"bad{i}.tif"]
        assert row["decode"] == "failed" and row["blocks"]["checksum"] >= 1, row
        assert row["blocks"]["checked"] == len(tiles)
        if row["blocks"]["failed"] == 0:
            assert ": checksum: " in row["error"]


def test_a_stretch_across_two_tiles_is_refused_in_both(tmp_path):
    folder = tmp_path / "in"
    folder.mkdir()
    p = _write_kind(str(folder / "two.tif"), "gtiff", 1, _noisy(7))
    tiles = sorted(_tiles(p))
    (o1, s1), (o2, _s2) = next((a, b) for a, b in zip(tiles, tiles[1:]) if a[0] + a[1] == b[0])
    _patch(p, o2 - 20, bytes(40))
    row = ri.read_inventory(str(_scan_to(tmp_path, folder)))["two.tif"]
    assert row["decode"] == "failed" and row["blocks"]["checksum"] == 2


def _scan_to(tmp_path, folder, **kw):
    out = tmp_path / "inv.jsonl"
    _scan(folder, out, **kw)
    return out


def test_a_striped_deflate_file_is_checked(tmp_path):
    folder = tmp_path / "in"
    folder.mkdir()
    noisy = _noisy(9, H, W)
    _tif(str(folder / "good.tif"), values=noisy, compress="deflate")
    bad = _tif(str(folder / "bad.tif"), values=noisy, compress="deflate")
    offset, size = _block(bad, 0, 40)
    _patch(bad, offset + size // 2, bytes(16))
    rows = ri.read_inventory(str(_scan_to(tmp_path, folder)))
    g, b = rows["good.tif"], rows["bad.tif"]
    assert g["header"]["tiled"] is False and H % g["header"]["block"][1] != 0     # a last strip of fewer rows
    assert g["decode"] == "ok" and g["blocks"]["checked"] == g["blocks"]["total"] and g["blocks"]["checksum"] == 0
    assert b["decode"] == "failed" and b["blocks"]["checksum"] >= 1


@pytest.mark.parametrize("compress", ["lzw", None])
def test_no_checksum_for_lzw_and_uncompressed(tmp_path, compress):
    kw = {"compress": compress} if compress else {}
    row = _one(tmp_path, "plain.tif", lambda p: _tif(p, tiled=True, blockxsize=B, blockysize=B, **kw))
    assert row["decode"] == "ok" and row["blocks"]["checked"] == 0 and row["blocks"]["checksum"] == 0
    assert row["blocks"]["total"] == 6


def test_a_stretch_in_a_file_decoded_from_disk_is_refused(tmp_path):
    folder = tmp_path / "in"
    folder.mkdir()
    p = _write_kind(str(folder / "d.tif"), "gtiff", 1, _noisy(5))
    offset, size = _tiles(p)[2]
    _patch(p, offset + size // 2, bytes(64))
    item = ri.list_files(str(folder))[0]
    row = ri.inspect_file(item, in_memory=False)
    assert row["decode"] == "failed" and row["blocks"]["checksum"] == 1 and row["blocks"]["checked"] == 4


def test_the_check_on_a_wrong_length(tmp_path):
    import zlib
    assert ri._check_block(zlib.compress(bytes(100)), (100,)) is None
    assert ri._check_block(zlib.compress(bytes(100)), (64, 80)) == "inflates to 100 bytes, expected 64 or 80"
    assert ri._check_block(b"\x78\x9c" + bytes(30), (100,)) is not None


# ------------------------------------------------------------------------------------ header and open time

def test_datetime_and_software_are_read(tmp_path):
    def make(p):
        with rasterio.open(p, "w", driver="GTiff", width=10, height=10, count=1, dtype="float32",
                           crs="EPSG:25830", transform=from_origin(0, 10, 1, 1)) as ds:
            ds.update_tags(TIFFTAG_SOFTWARE="made by a test", TIFFTAG_DATETIME="2026:11:11 10:00:00")
            ds.write(np.ones((10, 10), "float32"), 1)
    row = _one(tmp_path, "tags.tif", make)
    assert row["header"]["software"] == "made by a test" and row["header"]["datetime"] == "2026:11:11 10:00:00"


@pytest.mark.filterwarnings("ignore::rasterio.errors.NotGeoreferencedWarning")
def test_messages_at_open_are_kept_and_the_decode_goes_on(tmp_path):
    folder = tmp_path / "in"
    folder.mkdir()
    good = _tiled(str(folder / "good.tif"))
    first = min(o for o, _ in _tiles(good))
    original = open(good, "rb").read()
    for at in range(16, first, 32):
        b = bytearray(original)
        b[at:at + 32] = bytes(32)
        (folder / f"h{at:04d}.tif").write_bytes(bytes(b))
    rows = ri.read_inventory(str(_scan_to(tmp_path, folder, threads=4)))
    assert rows["good.tif"]["open_messages"] == []
    spoke = [r for r in rows.values() if r["header"] is not None and r["open_messages"]]
    assert spoke, "GDAL said nothing at open for any zeroed header stretch"
    for r in spoke:
        assert r["blocks"] is not None and len(r["open_messages"]) <= ri.OPEN_MESSAGES
        assert len(set(r["open_messages"])) == len(r["open_messages"])
        assert not any("vsimem" in m or "\n" in m for m in r["open_messages"])
    # header damage GDAL tolerates without a word: only the header's fields show it
    silent = [r for r in rows.values() if r["header"] is not None and not r["open_messages"]
              and r["header"]["crs"] != "EPSG:25830"]
    assert silent


# ------------------------------------------------------------------------------------------------ --out (F2)

@pytest.mark.skipif(os.name != "nt", reason="the \\\\?\\ spelling is Windows'")
def test_out_spelled_with_the_long_path_prefix_is_refused(tmp_path):
    folder = tmp_path / "in"
    folder.mkdir()
    _tiled(str(folder / "good.tif"))
    long_out = "\\\\?\\" + str(folder / "inv.jsonl")
    long_folder = "\\\\?\\" + str(folder)
    with pytest.raises(ValueError, match="inside the scanned folder"):
        ri.scan(str(folder), long_out, log=lambda t: None)
    with pytest.raises(ValueError, match="inside the scanned folder"):
        ri.scan(long_folder, str(folder / "sub-none" / ".." / "inv.jsonl"), log=lambda t: None)
    with pytest.raises(ValueError, match="inside the scanned folder"):
        ri.scan(str(folder), str(folder).upper() + "\\INV.JSONL", log=lambda t: None)
    assert sorted(os.listdir(folder)) == ["good.tif"]


def test_a_hard_linked_out_is_refused(tmp_path):
    folder = tmp_path / "in"
    folder.mkdir()
    notes = folder / "notes.txt"
    notes.write_text("keep me")
    out = tmp_path / "inv.jsonl"
    try:
        os.link(notes, out)
    except (OSError, NotImplementedError, AttributeError):
        pytest.skip("no hard links here")
    with pytest.raises(ValueError, match="more than one link"):
        _scan(folder, out)
    assert notes.read_text() == "keep me"


# ------------------------------------------------------------------------------------------ resume (F4-F6)

def test_a_full_scan_after_no_decode_decodes(tmp_path):
    folder = _folder_of(tmp_path, 2)
    (folder / "z.tif").write_bytes(bytes(5000))
    out = tmp_path / "inv.jsonl"
    _scan(folder, out, decode=False)
    assert all(r["decode"] == "skipped" for r in _lines(out))
    seen = []
    _scan(folder, out, decode=False, on_line=lambda r: seen.append(r["name"]))
    assert seen == []
    _scan(folder, out, on_line=lambda r: seen.append(r["name"]))
    assert sorted(seen) == ["f0.tif", "f1.tif"]      # z.tif: no header, not read again
    held = ri.read_inventory(str(out))
    assert held["f0.tif"]["decode"] == "ok" and held["z.tif"]["decode"] == "skipped"


def test_a_line_of_the_first_build_is_read_again(tmp_path):
    folder = _folder_of(tmp_path, 1)
    out = tmp_path / "inv.jsonl"
    _scan(folder, out)
    row = _lines(out)[0]
    del row["v"]
    out.write_text(json.dumps(row) + "\n", encoding="utf-8")
    seen = []
    _scan(folder, out, on_line=lambda r: seen.append(r["name"]))
    assert seen == ["f0.tif"]


def test_out_of_memory_in_a_decode_is_skipped_and_read_again(tmp_path, monkeypatch):
    folder = _folder_of(tmp_path, 1)
    original = rasterio.io.DatasetReader.read
    calls = []

    def read(self, *args, **kwargs):
        calls.append(1)
        if len(calls) == 3:
            raise MemoryError("no room")
        return original(self, *args, **kwargs)

    monkeypatch.setattr(rasterio.io.DatasetReader, "read", read)
    out = tmp_path / "inv.jsonl"
    _scan(folder, out)
    row = _lines(out)[0]
    assert row["decode"] == "skipped" and row["header"] is not None and row["sha256"]
    assert "read again" in row["error"] and row["blocks"] is None
    _scan(folder, out)
    assert ri.read_inventory(str(out))["f0.tif"]["decode"] == "ok"


def test_a_file_gone_before_its_read_is_unread_and_the_scan_goes_on(tmp_path, monkeypatch):
    folder = _folder_of(tmp_path, 3)
    original = ri.list_files

    def listing(*args, **kwargs):
        files = original(*args, **kwargs)
        os.remove(folder / "f1.tif")
        return files

    monkeypatch.setattr(ri, "list_files", listing)
    out = tmp_path / "inv.jsonl"
    _scan(folder, out)
    rows = ri.read_inventory(str(out))
    assert rows["f1.tif"]["magic"] == "unread" and rows["f1.tif"]["sha256"] is None
    assert rows["f1.tif"]["decode"] == "skipped" and "FileNotFoundError" in rows["f1.tif"]["error"]
    assert rows["f0.tif"]["decode"] == rows["f2.tif"]["decode"] == "ok"


def test_a_symbolic_link_at_out_is_refused(tmp_path):
    folder = tmp_path / "in"
    folder.mkdir()
    notes = folder / "notes.txt"
    notes.write_text("keep me")
    out = tmp_path / "inv.jsonl"
    try:
        os.symlink(notes, out)
    except (OSError, NotImplementedError, AttributeError):
        pytest.skip("no symbolic links here")
    with pytest.raises(ValueError, match="symbolic link"):
        _scan(folder, out)
    assert notes.read_text() == "keep me"


def test_a_header_error_names_the_file_not_the_dataset_in_memory(tmp_path):
    folder = tmp_path / "in"
    (folder / "sub").mkdir(parents=True)
    (folder / "sub" / "bad.tif").write_bytes(b"II*\x00\x08\x00\x00\x00" + b"\xff" * 400)  # a TIFF's magic, no header
    out = tmp_path / "inv.jsonl"
    _scan(folder, out)
    row = _lines(out)[0]
    assert row["magic"] == "tiff" and row["header"] is None and row["error"].startswith("header: ")
    assert "vsimem" not in row["error"] and "sub/sub/" not in row["error"]
    assert row["error"].startswith("header: sub/bad.tif: ")  # GDAL names the bytes in memory by a made-up name


def test_the_datasets_names_are_replaced_in_one_pass():
    names = ("C:\\data\\sub\\a.tif", "/vsimem/0f/0f.tif", "0f.tif", "a.tif")
    assert ri._renamed("'/vsimem/0f/0f.tif' not recognized", names, "sub/a.tif") == "'sub/a.tif' not recognized"
    assert ri._renamed("a.tif: bad tag; 0f.tif: bad tag", names, "sub/a.tif") == "sub/a.tif: bad tag; sub/a.tif: bad tag"
    assert ri._renamed("nothing of it", (), "sub/a.tif") == "nothing of it"
