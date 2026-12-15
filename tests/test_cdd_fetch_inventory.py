"""The two tools of Spain's fetch area together: what tools/raster_inventory.py really writes about real GeoTIFFs
(a good one, one with a zeroed stretch inside a DEFLATE tile, one with a zeroed header) goes into
tools/cdd_fetch.py's spain-adopt and spain-check. Each tool's own tests build the other side by hand; this one
keeps the inventory's line and its reader in step. Offline: the files come from the fake server of the fetch tests.
"""

import hashlib
import json
import os
import sys

import numpy as np
import rasterio
from rasterio.transform import from_origin

from test_cdd_fetch import cf, nowhere, plenty_of_disk  # noqa: F401 (the autouse fixtures apply here)
from test_cdd_fetch_spain import area, keep, listing, nowhere_in_spain, rows, run, spain, stamps  # noqa: F401

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools"))
import raster_inventory as ri  # noqa: E402

GOOD, STRETCH, ZEROS, SERVED = ("MDT50CM-ETRS89-H30-0458-2-%d-COB3-V1.tif" % n for n in (1, 2, 3, 4))


def _geotiff(path, seed):
    """A tiled DEFLATE float32 GeoTIFF of 2 x 2 blocks, its heights noisy enough for a tile to hold many bytes."""
    values = np.random.default_rng(seed).normal(500.0, 50.0, (96, 128)).astype("float32")
    with rasterio.open(path, "w", driver="GTiff", width=128, height=96, count=1, dtype="float32", crs="EPSG:25830",
                       transform=from_origin(400000, 4500000, 0.5, 0.5), nodata=-32767.0, tiled=True, blockxsize=64,
                       blockysize=64, compress="deflate") as ds:
        ds.write(values, 1)
    with open(path, "rb") as f:
        return f.read()


def _stretch_zeroed(path, body):
    """The same file with 64 bytes inside its second tile zeroed: the damage GDAL alone mostly reads as heights."""
    with rasterio.open(path) as ds:
        offset = int(ds.get_tag_item("BLOCK_OFFSET_1_0", "TIFF", bidx=1))
        size = int(ds.get_tag_item("BLOCK_SIZE_1_0", "TIFF", bidx=1))
    assert size > 256
    at = offset + size // 2
    return body[:at] + b"\x00" * 64 + body[at + 64:]


def _scan(folder, out, **kw):
    ri.scan(str(folder), str(out), log=lambda text: None, **kw)
    return ri.read_inventory(str(out))


def test_a_real_inventory_feeds_adopt_and_check(spain, tmp_path, capsys):  # noqa: F811
    out, source, made = tmp_path / "out", tmp_path / "src", tmp_path / "made"
    source.mkdir()
    made.mkdir()
    good = {name: _geotiff(made / name, seed) for seed, name in enumerate((GOOD, STRETCH, ZEROS, SERVED))}
    damaged = _stretch_zeroed(made / SERVED, good[SERVED])
    held = {GOOD: good[GOOD],                                      # whole
            STRETCH: _stretch_zeroed(made / STRETCH, good[STRETCH]),  # damaged in the user's copy only
            ZEROS: b"\x00" * 4096 + good[ZEROS][4096:],            # its header zeroed in the user's copy only
            SERVED: damaged}                                       # damaged, and CNIG serves the same bytes
    for name, body in held.items():
        (source / name).write_bytes(body)
    spain.files.update(good)
    spain.files[SERVED] = damaged
    names = [GOOD, STRETCH, ZEROS, SERVED]
    assert keep(tmp_path, out, listing(spain, names), "2026-11-20T10:00:00Z") == 0
    lists = rows(area(out) / "lists.jsonl")[0]["file"]
    before = stamps(source)

    first = _scan(source, tmp_path / "inventory.jsonl")
    assert first[GOOD]["decode"] == "ok" and first[GOOD]["blocks"]["checked"] == first[GOOD]["blocks"]["total"] == 4
    assert first[STRETCH]["decode"] == "failed" and first[STRETCH]["blocks"]["checksum"] == 1
    assert first[ZEROS]["magic"] == "zeros" and first[ZEROS]["decode"] == "skipped"
    assert first[SERVED]["decode"] == "failed"

    assert run(out, "spain-adopt", "--inventory", str(tmp_path / "inventory.jsonl"), "--from", str(source), "--list",
               lists, "--link") == 0
    ledger = cf.spain_ledger(str(area(out)))
    row = ledger[GOOD[:-4]]
    assert row["adopted"] is True and row["check"] == "decoded" and row["verified"] is True
    assert row["sha256"] == hashlib.sha256(held[GOOD]).hexdigest()
    assert os.path.samefile(area(out) / row["path"], source / GOOD)
    for name in (STRETCH, ZEROS, SERVED):  # damage beyond doubt: the bytes the fetch must not accept again
        assert ledger[name[:-4]]["sha256"] is None
        assert ledger[name[:-4]]["was_sha256"] == hashlib.sha256(held[name]).hexdigest()

    assert run(out, "spain-plan") == 0
    capsys.readouterr()
    assert run(out, "spain-fetch", "--pause", "0") == 0
    assert "damaged as served" in capsys.readouterr().err
    ledger = cf.spain_ledger(str(area(out)))
    for name in (STRETCH, ZEROS):
        assert ledger[name[:-4]]["check"] == "fetched"
        assert (area(out) / ledger[name[:-4]]["path"]).read_bytes() == good[name]
    assert ledger[SERVED[:-4]]["check"].startswith("damaged as served: ") and ledger[SERVED[:-4]]["sha256"] is None
    assert sorted(path for _, path, _ in spain.log) == sorted("/ftp/MDT/Huso30/" + n for n in (STRETCH, ZEROS, SERVED))

    second = _scan(area(out), tmp_path / "area.jsonl", include=["*.tif"])  # the area's own files, as spain-check wants
    assert set(second) == {"mdt50-h30/045/" + n for n in (GOOD, STRETCH, ZEROS)}
    assert all(line["decode"] == "ok" for line in second.values())
    assert run(out, "spain-check", "--inventory", str(tmp_path / "area.jsonl")) == 0
    ledger = cf.spain_ledger(str(area(out)))
    for name in (STRETCH, ZEROS):
        assert ledger[name[:-4]]["check"] == "decoded" and ledger[name[:-4]]["verified"] is True
        assert ledger[name[:-4]]["sha256"] == hashlib.sha256(good[name]).hexdigest()
    assert ledger[GOOD[:-4]]["adopted"] is True and ledger[GOOD[:-4]]["sha256"] == hashlib.sha256(held[GOOD]).hexdigest()
    assert stamps(source) == before  # the source's bytes and times as they were
    asked = len(spain.log)
    assert run(out, "spain-fetch", "--pause", "0") == 0 and len(spain.log) == asked  # nothing left to ask


def test_an_inventory_line_has_the_fields_the_fetch_reads(tmp_path):
    """The reader's fields, by name, in a line the tool writes (a renamed field would otherwise pass both tools' own
    tests)."""
    _geotiff(tmp_path / GOOD, 7)
    line = _scan(tmp_path, tmp_path.parent / (tmp_path.name + "-inventory.jsonl"))[GOOD]
    assert line["v"] == 2 and line["name"] == GOOD and line["magic"] == "tiff" and len(line["sha256"]) == 64
    assert line["open_messages"] == [] and line["decode"] == "ok"
    assert {"total", "sparse", "failed", "checked", "checksum"} <= set(line["blocks"])
    assert isinstance(line["bytes"], int) and line["mtime"].endswith("Z")
    json.dumps(line)

