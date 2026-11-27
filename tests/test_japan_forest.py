"""The Forestry Agency's tiled DEM files (sources/catalogue/japan_forest.py, tools/forest_files.py): the quarters of
the 1/50000 sheets, the shipped table and its data masks, the tool that makes it, the files of a block, has_data_near,
a recorded window read through the catalogue's own layer from a host that answers only the asked ranges, and the
source `mie`.

Recorded (tests/data/recorded/forest/, 2026-11-27): dem_06ne4_2025_pieces.zip, pieces of Kitaise's dem_06ne4_2025.tif
(380 489 100 bytes) byte for byte: its first 64 KB (the header with every tile's offset and byte count) and the nine
tiles under the 500 m block x 33 500-34 000, y -118 000..-117 500 (two hold data, 13 569 and 4 588 bytes, their valid
pixels outside the block; the others are empty); kitaise_081_rows.json, five resources of the record's package_show
answer as served."""

import json
import os
import sys
import zipfile

import numpy as np
import pytest
import rasterio as rio
from rasterio.transform import from_origin

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "tools"))
import cache  # noqa: E402
import sources as src  # noqa: E402
from grid import make_grid  # noqa: E402
from http_server import Answer  # noqa: E402
from sources.catalogue import japan_forest as jf  # noqa: E402
from sources.readers.windows import BlockRequest  # noqa: E402

RECORDED = os.path.join(HERE, "data", "recorded", "forest")
NE4_KEY = "ckan/resources/0ef7dcca-5f70-4090-a037-be6974385c14/dem_06ne4_2025.tif"
BLOCK = (67, -236)  # x 33 500-34 000, y -118 000..-117 500 (the recorded tiles)


def _pieces():
    """The recorded pieces of 06NE4: {first byte: bytes}, and the file's size."""
    with zipfile.ZipFile(os.path.join(RECORDED, "dem_06ne4_2025_pieces.zip")) as z:
        pieces = {int(n): z.read(n) for n in z.namelist() if n != "size"}
        return pieces, int(z.read("size"))


def _head():
    pieces, size = _pieces()
    return pieces[0], size


def _decode_window(pieces, left, top, shape=(1000, 1000)):
    """A window of the recorded file decoded by hand from its pieces (forest_files.decode_tile), NaN for no data: what
    the layer must give."""
    import forest_files
    with rio.io.MemoryFile(pieces[0]) as mem, mem.open() as f:
        t = f.transform
        th, tw = f.block_shapes[0]
        c1, r1 = round((left - t.c) / t.a), round((top - t.f) / t.e)
        h, w = shape
        out = np.full(shape, np.nan, dtype=np.float32)
        for y in range(r1 // th, (r1 + h - 1) // th + 1):
            for x in range(c1 // tw, (c1 + w - 1) // tw + 1):
                offset = int(f.get_tag_item(f"BLOCK_OFFSET_{x}_{y}", "TIFF", bidx=1))
                tile = forest_files.decode_tile(pieces[offset], (th, tw), (th, tw), 2, True).astype(np.float32)
                tile[tile == -9999] = np.nan
                ra, rb = max(y * th, r1), min((y + 1) * th, r1 + h)
                ca, cb = max(x * tw, c1), min((x + 1) * tw, c1 + w)
                out[ra - r1:rb - r1, ca - c1:cb - c1] = tile[ra - y * th:rb - y * th, ca - x * tw:cb - x * tw]
    return out


class _Size(bytes):
    """A body of no bytes whose length is the file's: a HEAD's Content-Length (the server never writes it)."""

    def __new__(cls, n):
        obj = super().__new__(cls, b"")
        obj.n = n
        return obj

    def __len__(self):
        return self.n


def _serve_pieces(http_server, path, pieces, size):
    """The file at path answered range by range from the recorded pieces (zeros between them), never whole: a GET
    without a Range is refused (400). Returns the list of asked ranges."""
    asked = []

    def answer(request):
        if request.method == "HEAD":
            return Answer(200, _Size(size), {"Accept-Ranges": "bytes"})
        spec = request.headers.get("range", "")
        if not spec.startswith("bytes=") or "," in spec:
            return Answer(400, b"one range only", {"Content-Type": "text/plain"})
        first, last = spec[6:].split("-")
        first, last = int(first), min(int(last), size - 1)
        asked.append((first, last))
        body = bytearray(last - first + 1)
        for start, data in pieces.items():
            a, b = max(first, start), min(last + 1, start + len(data))
            if a < b:
                body[a - first:b - first] = data[a - start:b - start]
        return Answer(206, bytes(body), {"Content-Range": f"bytes {first}-{last}/{size}"})
    http_server.route(path, answer)
    return asked


# --- the quarters ----------------------------------------------------------------------------------------------------
def test_quarter_code_and_box_against_the_files_tie_point():
    """A point's quarter and a quarter's box both ways: 06NE4 (zone VI) is x 20 000-40 000, y -120 000..-105 000, the
    recorded file's own tie point its north-west corner (with the file's float noise); Gozaisho (R100) lies in it; the
    four quarters of sheet NE in their order (1 north-west .. 4 south-east)."""
    assert jf.rf_box("06NE4") == (6, 20_000, -120_000, 40_000, -105_000)
    head, _ = _head()
    with rio.io.MemoryFile(head) as mem, mem.open() as f:
        t = f.transform
        assert f.crs.to_epsg() == 6674
    assert abs(t.c - 20_000) < 1e-6 and abs(t.f - -105_000) < 1e-6
    assert jf.rf_quarter(6, t.c + 1, t.f - 1) == "06NE4"
    assert jf.rf_quarter(6, 39_066.4, -108_447.7) == "06NE4"  # Gozaisho's Fujiuchi wall
    for code, (x, y) in (("06NE1", (1, -90_001)), ("06NE2", (20_001, -90_001)), ("06NE3", (1, -105_001)),
                         ("06NE4", (39_999, -119_999))):
        assert jf.rf_quarter(6, x, y) == code
        zone, left, bottom, right, top = jf.rf_box(code)
        assert left <= x < right and bottom < y <= top
    assert jf.rf_quarter(6, -170_000, 0) is None
    for bad in ("06NE5", "6NE4", "06NI4"):
        with pytest.raises(ValueError):
            jf.rf_box(bad)


# --- the shipped table -----------------------------------------------------------------------------------------------
def test_shipped_table():
    """Kitaise's 13 files (tools/forest_files.py, 2026-11-27): EPSG:6674 by their tags (the record says 6675), 0.5 m,
    tiled 512 x 512, each on its quarter, masks of one cell per tile; 06NE4 with 817 tiles of data of 4 661; nothing of
    another record."""
    rows = jf.rf_table()
    assert sorted(r.code for r in rows) == ["06ME4", "06MF3", "06NE2", "06NE4", "06NF1", "06NF3", "06OE2", "06OE4",
                                            "06OF1", "06PE1", "06PE2", "06PE3", "06PE4"]
    assert {r.record for r in rows} == {"kitaise"} and {r.epsg for r in rows} == {6674}
    assert sum(r.size for r in rows) == 4_949_405_915
    for r in rows:
        zone, left, bottom, right, top = jf.rf_box(r.code)
        assert abs(r.a - 0.5) < 1e-9 and abs(r.e + 0.5) < 1e-9 and (r.tile_w, r.tile_h) == (512, 512)
        assert left - 1e-6 <= r.c and r.c + r.width * r.a <= right + 0.5 + 1e-6
        assert bottom - 0.5 - 1e-6 <= r.f + r.height * r.e and r.f <= top + 1e-6
        assert r.mask.shape == (-(-r.height // 512), -(-r.width // 512))
        assert r.key.endswith(f"dem_{r.code.lower()}_2025.tif")
    ne4 = next(r for r in rows if r.code == "06NE4")
    assert ne4.key == NE4_KEY and int(ne4.mask.sum()) == 817 and ne4.etag == "adc10fbd648aefa05e690b293d7e71be-46"
    assert ne4.mask[22, 71] and not ne4.mask[23, 71]  # 45 valid pixels (1 877 bytes) beside an empty tile (1 626)


def _row(record, code, mask, size=1000, etag="e"):
    zone, left, bottom, right, top = jf.rf_box(code)
    return {"record": record, "code": code, "key": f"k/{record}/dem_{code.lower()}_2025.tif", "edition": 2025,
            "size": size, "etag": etag, "modified": "m", "epsg": 6668 + zone, "transform": (0.5, -0.5, left, top),
            "width": 40001, "height": 30001, "tile_w": 512, "tile_h": 512, "mask": mask}


def test_a_code_in_two_records_newest_first(tmp_path, monkeypatch):
    """Two records with the same quarter (as h28 and r2 share 02JD4): a block gets both files, the newer record first
    (the records' order), each only where its mask has data; a strip file (no mask) is never used."""
    import forest_files
    full, part = np.ones((59, 79), dtype=bool), np.zeros((59, 79), dtype=bool)
    part[:4, :4] = True  # the north-west 1 x 1 km
    path = str(tmp_path / "t.npz")
    strip = {**_row("c", "06NE4", None), "tile_w": 0, "tile_h": 0}
    forest_files.save(path, [_row("a", "06NE4", part), _row("b", "06NE4", full), strip])
    monkeypatch.setattr(jf, "rf_table", lambda: jf.load_table(path))
    files = jf.rf_files(("b", "a", "c"), 6, {"a": 2016, "b": 2020, "c": 2024})
    corner = (40, -211)  # x 20 000-20 500, y -105 500..-105 000: both masks
    assert [(n, y) for n, _, y in files(*corner)] == [("b_06NE4", 2020), ("a_06NE4", 2016)]
    assert files(*corner)[0][1] == f"{jf.RF_BUCKET}/k/b/dem_06ne4_2025.tif"
    assert [n for n, _, _ in files(60, -230)] == ["b_06NE4"]  # beyond a's data
    files = jf.rf_files(("a", "b"), 6, {"a": 2016, "b": 2020})
    assert [n for n, _, _ in files(*corner)] == ["a_06NE4", "b_06NE4"]


def test_files_of_a_block():
    """The catalogue's files(i, j): a block inside 06NE4 reads it alone; a block on 06NF3's western edge reads 06NF3
    first and 06NE4 after it (its 40 001st column lies in the block: only for what 06NF3 leaves without data); the
    corner of four quarters lists the four, its own first; outside every file and where the masks are empty, none."""
    files = jf.KS_DTM.index.files
    assert files(78, -217) == [("kitaise_06NE4", f"{jf.RF_BUCKET}/{NE4_KEY}", 2023)]
    assert [n for n, _, _ in files(80, -217)] == ["kitaise_06NF3", "kitaise_06NE4"]
    corner = [n for n, _, _ in files(80, -211)]
    assert corner[0] == "kitaise_06NF3" and sorted(corner) == ["kitaise_06NE2", "kitaise_06NE4", "kitaise_06NF1",
                                                               "kitaise_06NF3"]
    assert files(0, 0) == [] and files(40, -180) == []
    ne4 = next(r for r in jf.rf_table() if r.code == "06NE4")
    assert not ne4.mask[:4, :4].any() and files(40, -211) == []  # 06NE4's empty north-west corner: no request
    request = jf.KS_DTM.index.request((78, -217))
    assert request.crs == "EPSG:6674" and request.shape == (1000, 1000)
    assert (request.transform.c, request.transform.f, request.transform.a) == (39_000, -108_000, 0.5)


def test_tiles_are_the_blocks_with_data():
    """The tiles over a grid are the blocks with a file holding data there: every block of a grid over R100's place,
    none in Tsu's centre (in the quarter 06OF3, which has no file)."""
    tiling = jf.KS_DTM.index
    assert tiling.tiles(make_grid((39_001, -108_999, 39_999, -108_001), 1.0, jf.KS_CRS)) == [
        (78, -218), (79, -218), (78, -217), (79, -217)]
    assert tiling.tiles(make_grid((46_001, -140_999, 46_999, -140_001), 1.0, jf.KS_CRS)) == []


def test_has_data_near_from_the_masks(monkeypatch, tmp_path):
    """Within 2 km of a tile with data (the masks; no request): inside the data (R100), on its edge and 1 km outside it
    (east of the Suzuka range at 35.03 N, where the data end at 136.560 E), not 5 km outside (Yokkaichi's plain) nor in
    Tsu's centre; --source auto in jp-24 takes mie, else europe."""
    def no_request(*args, **kwargs):
        raise AssertionError("a request")
    monkeypatch.setattr(src.net, "_get", no_request)
    monkeypatch.setattr(src.choose, "country_code", lambda lat, lon, cache_dir: "jp")
    monkeypatch.setattr(src.choose, "region_codes", lambda lat, lon, cache_dir, code: ("jp-24",))
    layer = jf.KS_DTM
    inside, edge, near, far = (35.0217, 136.4281), (35.0300, 136.5600), (35.0300, 136.5710), (35.0300, 136.6149)
    assert layer.has_data_near(*inside, str(tmp_path)) is True
    assert layer.has_data_near(*edge, str(tmp_path)) is True
    assert layer.has_data_near(*near, str(tmp_path)) is True
    assert layer.has_data_near(*far, str(tmp_path)) is False
    assert layer.has_data_near(34.7339, 136.5103, str(tmp_path)) is False
    assert layer.index.has_data_near(*far, str(tmp_path), metres=8000) is True
    assert src.choose_source("auto", *inside, str(tmp_path))[0].id == "mie"
    assert src.choose_source("auto", *far, str(tmp_path)) == (
        src.SOURCES["europe"], "the centre is in JP-24, but mie has no terrain data near it")


# --- the tool --------------------------------------------------------------------------------------------------------
def _package():
    with open(os.path.join(RECORDED, "kitaise_081_rows.json"), encoding="utf-8") as f:
        return json.load(f)["result"]


def test_tool_rows_of_a_listing():
    """dem_resources: the DEM GeoTIFFs of a record's resources (not the DCHM, not the PDF), their keys in the bucket
    (CKAN's download link becomes ckan/resources/<id>/<file>), codes upper case, the edition from the name; a DEM
    file behind CKAN's own download name (www.geospatial.jpdem_...) is left out and named (skipped_dems)."""
    import forest_files
    assert forest_files.dem_resources(_package()) == [
        ("06NE2", "ckan/resources/f32fcb50-0c82-4c9a-ae21-a2011b96e198/dem_06ne2_2025.tif", 2025),
        ("06NE4", NE4_KEY, 2025)]
    other = {"resources": [{"id": "x", "url": "https://example.org/files/dem_06NE4_2025.tif"}]}
    with pytest.raises(ValueError, match="neither the bucket nor CKAN"):
        forest_files.dem_resources(other)
    national = {"resources": [{"id": "x", "url": f"{forest_files.BUCKET}/national-gov/a/b/dem_06OE2_2025.tif"}]}
    assert forest_files.dem_resources(national) == [("06OE2", "national-gov/a/b/dem_06OE2_2025.tif", 2025)]
    assert forest_files.skipped_dems(_package()) == []
    behind = {"resources": [{"id": "y", "name": "dem_04FE4_2025", "url": "https://www.geospatial.jp/ckan/dataset/d/"
                             "resource/y/download/www.geospatial.jpdem_04fe4_2025.tif"}]}  # Yoshinokawa's 14
    assert forest_files.dem_resources(behind) == [] and forest_files.skipped_dems(behind) == ["dem_04FE4_2025"]


def test_tool_row_from_a_recorded_header():
    """file_row on 06NE4's recorded header: the row of the shipped table (CRS from the tags, size, ETag, the mask),
    the empty sizes found by decoding each class's smallest tile (1 626 full, 1 390 the last row; the last column
    and the corner hold data); refused under another code (not on its quarter) and another zone (other CRS)."""
    import forest_files
    pieces, size = _pieces()
    head = (pieces[0], size, "adc10fbd648aefa05e690b293d7e71be-46", "Fri, 02 Oct 2026 07:41:47 GMT")
    wanted = []

    def read(offset, n):
        wanted.append((offset, n))
        if offset in pieces and len(pieces[offset]) == n:
            return pieces[offset]
        return _empty_tile(n)
    row = forest_files.file_row("kitaise", "06NE4", NE4_KEY, 2025, head, read)
    shipped = next(r for r in jf.rf_table() if r.code == "06NE4")
    assert row["epsg"] == 6674 and (row["width"], row["height"]) == (40001, 30001) and row["size"] == shipped.size
    assert np.array_equal(row["mask"], shipped.mask)
    assert row["empties"] == {(512, 512): 1626, (305, 512): 1390, (512, 65): None, (305, 65): None}
    assert len(wanted) == 4  # one tile per class, a few KB
    with pytest.raises(ValueError, match="does not lie on its quarter"):
        forest_files.file_row("kitaise", "06NE2", NE4_KEY, 2025, head, read)
    with pytest.raises(ValueError, match="not EPSG:6675 of zone 7"):
        forest_files.file_row("kitaise", "07NE4", NE4_KEY, 2025, head, read)


def _empty_tile(n):
    """A tile of the class asked: the recorded empty full tile serves for every empty size; other sizes are tiles
    with data (a constant height of 100 m), compressed as the files' (Deflate, predictor 2)."""
    import zlib
    pieces, _ = _pieces()
    empty = next(d for d in pieces.values() if len(d) == 1626)
    if n == 1626:
        return empty
    words = np.full((512, 512), 100.0, dtype="<f4").view("<u4").astype(np.int64)
    words[:, 1:] = (words[:, 1:] - words[:, :-1]) & 0xFFFFFFFF
    if n == 1390:  # the last row's empty tile: 305 rows of nodata, zeros below
        nodata = np.full((512, 512), 0.0, dtype="<f4")
        nodata[:305] = -9999.0
        w = nodata.view("<u4").astype(np.int64)
        w[:, 1:] = (w[:, 1:] - w[:, :-1]) & 0xFFFFFFFF
        return zlib.compress(w.astype("<u4").tobytes(), 9)
    return zlib.compress(words.astype("<u4").tobytes(), 9)


def _written(path, band, **options):
    """A file as the Agency's (float32, Deflate, predictor 2, 512 px tiles, nodata -9999), its bytes."""
    with rio.open(path, "w", driver="GTiff", width=band.shape[1], height=band.shape[0], count=1, dtype="float32",
                  crs="EPSG:6674", transform=from_origin(20_000, -105_000, 0.5, 0.5), tiled=True, blockxsize=512,
                  blockysize=512, compress="deflate", predictor=2, nodata=-9999, **options) as dst:
        dst.write(band, 1)
    with open(path, "rb") as f:
        return f.read()


def test_data_mask_rule_on_a_written_file(tmp_path):
    """data_mask on a file GDAL writes as the Agency's are: the empty tiles of each class (full, last row, last
    column) found empty by decoding the class's smallest tile, a tile with 3 valid pixels and the full ones found
    holding data, the corner's one tile (data) too. A tile of one constant height compresses about as small as an
    empty one (2 009 against 2 011 bytes with this GDAL): it counts as data whatever its size, and when it is its
    class's smallest the whole class does (a request rather than a lost tile)."""
    import forest_files
    band = np.full((1100, 1300), -9999.0, dtype=np.float32)
    band[600:603, 10] = 412.5          # three pixels in tile (0, 1)
    band[0:512, 512:1024] = 300.0 + np.arange(512, dtype=np.float32) * 0.01  # tile (1, 0): a slope
    band[1050:1100, 1200:1300] = 50.0  # the corner tile (2, 2)
    path = str(tmp_path / "f.tif")
    data = _written(path, band)
    with rio.open(path) as f:
        mask, empties = forest_files.data_mask(f, lambda o, n: data[o:o + n], True)
    expected = np.array([[(band[y * 512:(y + 1) * 512, x * 512:(x + 1) * 512] != -9999).any() for x in range(3)]
                         for y in range(3)])
    assert np.array_equal(mask, expected), (mask, expected)
    assert empties[(512, 512)] is not None and empties[(512, 276)] is not None and empties[(76, 276)] is None
    band[0:512, 512:1024] = 300.0  # one constant height
    data = _written(path, band)
    with rio.open(path) as f:
        mask, empties = forest_files.data_mask(f, lambda o, n: data[o:o + n], True)
        constant = int(f.get_tag_item("BLOCK_SIZE_1_0", "TIFF", bidx=1))
        smallest = min(int(f.get_tag_item(f"BLOCK_SIZE_{x}_{y}", "TIFF", bidx=1)) for x, y in ((0, 0), (1, 1)))
    assert mask[expected].all() and mask[0, 1]  # no tile with data lost, the constant one among them
    if constant < smallest:  # this build: the class's smallest is the constant tile, so all of the class is data
        assert empties[(512, 512)] is None and mask[:2, :2].all()
    data = _written(path, band, sparse_ok=True)  # the empty tiles not written: offset and byte count 0
    with rio.open(path) as f:
        assert f.get_tag_item("BLOCK_OFFSET_2_0", "TIFF", bidx=1) in (None, "0")
        mask, empties = forest_files.data_mask(f, lambda o, n: data[o:o + n], True)
    assert np.array_equal(mask[:, 2], [False, False, True]) and np.array_equal(mask[2], [False, False, True])


def test_tool_reads_more_when_the_header_is_cut(tmp_path):
    """A header cut before its directory or tile entries (GDAL writes a file's directory at its end): file_row asks
    the file's first MAX_HEAD_BYTES once and makes the row from them; without a way to read more it refuses."""
    import forest_files
    band = np.full((1100, 1300), -9999.0, dtype=np.float32)
    band[600:700, 10:400] = 412.5 + np.arange(390, dtype=np.float32) * 0.01
    path = str(tmp_path / "f.tif")
    data = _written(path, band)
    asked = []

    def more(n):
        asked.append(n)
        return data[:n], len(data), "e", "m"
    row = forest_files.file_row("kitaise", "06NE4", "k", 2025, (data[:200], len(data), "e", "m"),
                                lambda o, n: data[o:o + n], more)
    assert asked == [forest_files.MAX_HEAD_BYTES] and row["epsg"] == 6674 and row["mask"][1, 0]
    assert int(row["mask"].sum()) == 1
    with pytest.raises(ValueError, match="does not fit"):
        forest_files.file_row("kitaise", "06NE4", "k", 2025, (data[:200], len(data), "e", "m"),
                              lambda o, n: data[o:o + n])


def test_tool_save_load_and_changes(tmp_path):
    """save and load keep every row and mask; changes names a file added, removed, re-published in place (another
    ETag or size) and a changed mask."""
    import forest_files
    m = np.zeros((59, 79), dtype=bool)
    m[3, 4] = True
    rows = [_row("kitaise", "06NE4", m), _row("kitaise", "06NE2", m.copy())]
    path = str(tmp_path / "t.npz")
    forest_files.save(path, rows)
    old = forest_files.load(path)
    back = jf.load_table(path)
    assert [r.code for r in back] == ["06NE2", "06NE4"] and np.array_equal(back[1].mask, m)
    assert back[1].epsg == 6674 and (back[1].a, back[1].e, back[1].c, back[1].f) == (0.5, -0.5, 20_000, -105_000)
    m2 = m.copy()
    m2[5, 5] = True
    new_rows = [_row("kitaise", "06NE4", m, etag="other"), _row("kitaise", "06NF3", m), _row("kitaise", "06NE2", m2)]
    forest_files.save(path, new_rows)
    lines = forest_files.changes(old, forest_files.load(path))
    assert lines[0] == "files added: 1 ['kitaise 06NF3']" and lines[1] == "files removed: 0 []"
    assert lines[2] == "files replaced (size, ETag or address): 1 ['kitaise 06NE4']"
    assert lines[3] == "masks changed: 1 [('kitaise 06NE2', 1, 2)]"


# --- the layer -------------------------------------------------------------------------------------------------------
@pytest.fixture
def ne4_served(http_server, monkeypatch):
    """06NE4 at the local server where the catalogue's layer looks for it (RF_BUCKET), answered from the recorded
    pieces range by range."""
    monkeypatch.setattr(jf, "RF_BUCKET", http_server.base)
    monkeypatch.setattr(src.net, "_sleep", lambda attempt: None)
    pieces, size = _pieces()
    return pieces, _serve_pieces(http_server, "/" + NE4_KEY, pieces, size)


def test_recorded_window_through_the_layer(ne4_served, http_server, tmp_path):
    """The catalogue's reader (Windows, range by range) reads a window of the recorded file from the host by ranges
    (the header, then the one tile under the window: tile 54, 48 of 06NE4, 4 832 valid pixels near its north-east
    corner), on the file's own 0.5 m pixels without resampling: equal to the tile decoded by hand within LERC's
    5 mm, tagged with the file. The block's files are the layer's own (files(i, j))."""
    pieces, asked = ne4_served
    layer = jf.KS_DTM
    left, top, shape = 34_020.0, -117_288.0, (120, 120)  # file columns 28 040-28 159, rows 24 576-24 695
    files = layer.index.request((68, -235)).files
    assert [n for n, _, _ in files] == ["kitaise_06NE4"] and files[0][1] == f"{http_server.base}/{NE4_KEY}"
    request = BlockRequest(files, jf.KS_CRS, from_origin(left, top, 0.5, 0.5), shape)
    path = str(tmp_path / "window.tif")
    assert layer.reader.fetch(request, path).received > 0
    expected = _decode_window(pieces, left, top, shape)
    with rio.open(path) as window:
        values = window.read(1)
        assert window.crs.to_epsg() == 6674 and window.transform == from_origin(left, top, 0.5, 0.5)
        assert window.tags()["sources"] == "kitaise_06NE4" and window.tags()["years"] == "2023"
    assert 0 < np.isfinite(expected).sum() < expected.size
    assert np.array_equal(np.isnan(values), np.isnan(expected))
    assert np.allclose(values[np.isfinite(values)], expected[np.isfinite(expected)], atol=0.0051)
    tile = min(o for o in pieces if len(pieces[o]) == 13569)
    assert any(a <= tile and tile + 13569 - 1 <= b for a, b in asked)  # the tile, by a range
    assert sum(b - a + 1 for a, b in asked) < 200_000  # the header and a tile, not the file's 380 MB


def test_recorded_block_without_data_inside_is_missing(ne4_served, http_server, tmp_path):
    """The recorded block x 33 500-34 000, y -118 000..-117 500: its masks say data (two of its nine tiles hold some),
    but none of their valid pixels lies in the block: the layer reads it once (its tiles, by ranges) and records it as
    missing, no file; a second search asks nothing."""
    pieces, asked = ne4_served
    layer = jf.KS_DTM
    cache_dir = str(tmp_path)
    left, bottom = BLOCK[0] * 500, BLOCK[1] * 500
    assert np.isnan(_decode_window(pieces, left, bottom + 500)).all()
    grid = make_grid((left + 1, bottom + 1, left + 499, bottom + 499), 0.5, jf.KS_CRS)
    assert layer.tiles(grid) == [BLOCK]
    layer.download(grid, cache_dir, None, "terrain")
    path = layer.tile_path(cache_dir, BLOCK)
    assert not os.path.exists(path) and not cache.due(cache_dir, path)
    assert sum(b - a + 1 for a, b in asked) < 200_000
    n = len(http_server.requests("/" + NE4_KEY))
    layer.download(grid, cache_dir, None, "terrain")
    assert len(http_server.requests("/" + NE4_KEY)) == n


# --- the source ------------------------------------------------------------------------------------------------------
def test_mie_catalogue_entry():
    """The catalogue's own settings: region jp-24, zone VI, the Kitaise record's files read in blocks of 500 m range by
    range (two connections at once to the bucket), the credit in the Agency's form for local bodies' surveys (PDL1.0)
    with the edited work's sentence, no surface model, no neighbours, europe where no data lie near."""
    source = src.SOURCES["mie"]
    assert source.regions == ("jp-24",) and source.countries == ("jp",) and source.crs == "EPSG:6674"
    assert source.nmt is jf.KS_DTM and source.nmpt is None and source.credits == (jf.KS_CREDIT,)
    assert source.neighbours == () and source.border_boxes == () and source.instead_without_data == "europe"
    layer = jf.KS_DTM
    assert isinstance(layer.index, jf.RfBlockTiling) and layer.reader.serial and not layer.reader.ranged
    assert layer.native_res == 0.5 and layer.block_m == 500 and layer.folder == "mie/kitaise-dem/2025"
    assert layer.reader.warp is None and layer.reader.geoid is None and layer.bytes_per_tile() == 2.3e6
    assert jf.RF_BUCKET == "https://gsic-opendata.s3.ap-northeast-1.amazonaws.com"
    credit = jf.KS_CREDIT
    assert credit.licence == "PDL 1.0" and credit.url == jf.PDL[1]
    for text in ("出典：", "津市", "菰野町", "三重県森林・林業経営課", "（林野庁加工）", jf.KS_RECORD, "PDL1.0（"):
        assert text in credit.attribution, text
    assert "をもとにFind-a-Lineが作成" in credit.notice and "not made by" in credit.notice
    assert src.net.HOST_SLOTS_OF["gsic-opendata.s3.ap-northeast-1.amazonaws.com"] == 2
    assert src.net.HOST_SLOTS_OF["www.geospatial.jp"] == 2
    assert source.sample == (35.0217, 136.4281) and layer.has_data_near(*source.sample, "") is True
    assert "2013-2023" in source.note and source.coverage.partial and source.coverage.survey == "2013–2023"


def test_mie_offline_boxes():
    """Mie's offline boxes (region jp-24) hold the data's places, not the plain without data: Gozaisho, the Nunobiki
    hills, Kameyama's forests; not Yokkaichi's port, Tsu's station or Ise."""
    from sources import choose
    source = src.SOURCES["mie"]
    assert all(region == "jp-24" for region, _ in source.offline) and source.offline == jf.KS_BOXES

    def offline(lat, lon):
        return next((region for region, (s, n, w, e) in choose.OFFLINE_BOXES if s <= lat <= n and w <= lon <= e),
                    None)
    for lat, lon in ((35.0217, 136.4281), (34.6000, 136.3000), (34.9000, 136.4000)):
        assert offline(lat, lon) == "jp-24", (lat, lon)
    for lat, lon in ((34.9650, 136.6400), (34.7339, 136.5103), (34.4870, 136.7090)):
        assert offline(lat, lon) is None, (lat, lon)
