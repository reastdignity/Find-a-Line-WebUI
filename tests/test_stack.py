"""A stack of layers (sources/layers/stack.py): the cover and the count table, the two phases of download_layers, the
mosaic and a run's record, the estimate, a lower member that cannot be read, and the choice of a source. The upper
members are made up here (local listings and readers, no request); the lower member is USGS's OPR layer on the
local test server (tests/test_opr.py's Place), whose requests are counted. No test asks an outside host."""

import hashlib
import json
import os
import sqlite3
import sys

import numpy as np
import pytest
from rasterio.transform import from_origin

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import cache  # noqa: E402
import sources as src  # noqa: E402
from grid import make_grid  # noqa: E402
from http_server import only_local_hosts  # noqa: E402
from sources.composed import Reader  # noqa: E402
from sources.indexes.cached import CachedIndex, Listing  # noqa: E402
from sources.indexes.versions import ComposedBlocks, NewestPerSheet  # noqa: E402
from sources.layer import Fetched, _write_tile  # noqa: E402
from sources.layers import stack as st  # noqa: E402
from sources.layers.indexed import IndexedTiles  # noqa: E402
from test_opr import X0, Y0, ZONE, Place, terrain, wesm_row  # noqa: E402

UPPER = 100.0  # the made-up upper member's heights: the terrain plus this, so the mosaic tells the members apart
GRID = (X0 + 50, Y0 + 50, X0 + 1950, Y0 + 1950)  # over the four 1 km blocks (500..501, 4400..4401) of zone 13


@pytest.fixture(autouse=True)
def _only_the_test_server():
    with only_local_hosts() as asked:
        yield
    assert not asked, f"the test asked outside hosts: {sorted(set(asked))}"


@pytest.fixture(autouse=True)
def _no_record():
    src.mosaic.used_data.clear()
    yield
    src.mosaic.used_data.clear()


class LocalListing(Listing):
    """A made-up index: every item in every tile; its answers counted."""
    url = "https://local.example/index"

    def __init__(self, items):
        self.items, self.calls = list(items), 0

    def fetch(self, lat, lon):
        self.calls += 1
        return {"sheets": [dict(i) for i in self.items]}


class LocalReader(Reader):
    """A made-up reader: a tile's heights are the terrain plus an offset, by its first file's spec in the URL
    (local://<spec>/...): full, strip (its ten top rows empty), none (no data: no file)."""
    rewrites = True

    def __init__(self, offset):
        self.offset, self.calls = offset, 0

    def _values(self, request):
        spec = request.files[0][1].split("//")[1].split("/")[0]
        if spec == "none":
            return None
        h, w = request.shape
        cols, rows = np.meshgrid(np.arange(w) + 0.5, np.arange(h) + 0.5)
        xs, ys = request.transform @ (cols, rows)
        values = terrain(xs, ys) + np.float32(self.offset)
        if spec == "strip":
            values[:10] = np.nan
        return values

    def fetch(self, request, path):
        self.calls += 1
        values = self._values(request)
        if values is None:
            return Fetched(0)
        _write_tile(path, values, request.crs, request.transform)
        return Fetched(os.path.getsize(path), request.files[0][1])


class GroupReader(LocalReader):
    def fetch_group(self, requests):
        self.calls += len(requests)
        return [(self._values(r), {}) for r in requests]


def _item(i, j, spec, size=1000, crs=ZONE, year=2020):
    return {"name": f"up_{i}_{j}", "url": f"local://{spec}/{i}_{j}", "crs": crs,
            "extent": [i * size, j * size, (i + 1) * size, (j + 1) * size], "year": year, "published": f"{year}-01-01"}


class LocalBlocks(IndexedTiles):
    """A made-up block layer (ComposedBlocks over a local listing and reader), cached under usa/<name>."""

    def __init__(self, items, name="test-up", block_m=1000, offset=UPPER, reader=LocalReader):
        super().__init__(f"Local {name}", "local", name, f"usa/{name}", 1.0, 2e6)
        self.listing = LocalListing(items)
        self.index = CachedIndex(self.description, self.listing, ComposedBlocks(self.folder, block_m, 1.0), name, "usa")
        self.reader = reader(offset)
        self.credit = src.Credit(f"{name} data", "© test", "CC BY 4.0", "https://example.org")


def _holes():
    """The upper member over the grid: (500, 4400) full, (501, 4400) partly empty, (500, 4401) recorded missing,
    (501, 4401) not listed at all."""
    return [_item(500, 4400, "full"), _item(501, 4400, "strip"), _item(500, 4401, "none")]


def _complete():
    return [_item(i, j, "full") for i in (500, 501) for j in (4400, 4401)]


@pytest.fixture
def place(http_server, tmp_path, monkeypatch):
    """The OPR layer's server: one survey of 0.5 m UTM tiles over the four blocks (2 km)."""
    monkeypatch.setattr(src.net, "_sleep", lambda attempt: None)
    p = Place(http_server, tmp_path, monkeypatch)
    p.wesm = [wesm_row("W_UTM", project="U_2016", end="2016/04/01")]
    p.add_file("W_UTM", "u0", ZONE, X0 - 5, Y0 + 2005, 0.5, 4010, project="U_2016")
    return p


def _never_over_the_grid(monkeypatch, layer):
    """A lower member is never asked over a whole grid (its tiles, files, downloaded): the per-square path only."""
    def boom(*args, **kwargs):
        raise AssertionError("a lower member asked over the whole grid")
    for name in ("tiles", "files", "downloaded", "missing", "to_download"):
        monkeypatch.setattr(layer, name, boom)


def _opr_requests(server):
    return [r.path for r in server.log if r.path.startswith("/api") or "/OPR/" in r.path or r.path == "/wesm.csv"]


def _mosaic(stack, grid, cache_dir, path, download=True, masks=True):
    src.mosaic.used_data.clear()
    src.prepare_layer(stack, grid, cache_dir, path, "terrain", download=download, masks=masks)
    return np.load(path)


def _truth(grid):
    xs, ys = grid.transform @ np.meshgrid(np.arange(grid.width) + 0.5, np.arange(grid.height) + 0.5)
    return terrain(xs, ys)


def _sha(paths):
    return {p: hashlib.sha256(open(p, "rb").read()).hexdigest() for p in paths}


# The count table and the cover

def test_a_source_without_a_stack_keeps_its_index(tmp_path):
    """Point 1: a layer that is no stack's upper member records its tiles as today: index.sqlite holds the table files
    alone, its 11 columns as cache.SCHEMA makes them (nothing read for a count), the blocks' paths and keys as before;
    a stack's upper member gets the table counts beside it."""
    cache_dir = str(tmp_path / "cache")
    plain = LocalBlocks(_holes(), name="plain")
    grid = make_grid(GRID, 1.0, ZONE)
    plain.download(grid, cache_dir, None, "terrain")
    db = sqlite3.connect(os.path.join(cache_dir, "usa", "index.sqlite"))
    tables = db.execute("SELECT type, name, sql FROM sqlite_master ORDER BY name").fetchall()
    db.close()
    assert tables == [("table", "files", cache.SCHEMA.replace("CREATE TABLE IF NOT EXISTS", "CREATE TABLE")),
                      ("index", "sqlite_autoindex_files_1", None)]
    assert not plain.counted
    paths = sorted(os.path.relpath(p, cache_dir).replace(os.sep, "/") for p in plain.files(grid, cache_dir))
    assert len(paths) == 2 and all(p.startswith("usa/plain/epsg26913/50_440/2020_50") for p in paths)
    upper = LocalBlocks(_holes(), name="upper")
    st.Stack(upper, LocalBlocks(_complete(), name="lower", offset=0.0))
    assert upper.counted
    upper.download(grid, cache_dir, None, "terrain")
    db = sqlite3.connect(os.path.join(cache_dir, "usa", "index.sqlite"))
    names = [r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type = 'table' ORDER BY name")]
    rows = db.execute("SELECT path, valid, pixels FROM counts ORDER BY path").fetchall()
    db.close()
    assert names == ["counts", "files"]
    assert [(os.path.basename(p), v, n) for p, v, n in rows] == [
        (os.path.basename(upper.tile_path(cache_dir, b)), v, 10 ** 6)
        for b, v in sorted(((b, 10 ** 6 if b.i == 500 else 10 ** 6 - 10_000) for b in upper.tiles(grid)
                            if b.j == 4400), key=lambda t: upper.tile_path(cache_dir, t[0]))]


def test_counts_at_both_record_paths_never_stale(tmp_path):
    """Point 5: a count is stored when a block is recorded, tile by tile and in a group (from the array); a block
    replaced by code that does not know the table (a full block over the partly empty one) gets its count taken again,
    never the stale one; cache.forget deletes the row; counting a block cached before reads it and leaves its bytes as
    they were."""
    cache_dir = str(tmp_path / "cache")
    grid = make_grid(GRID, 1.0, ZONE)
    for reader, name in ((LocalReader, "one"), (GroupReader, "group")):
        upper = LocalBlocks(_holes(), name=name, reader=reader)
        lower = LocalBlocks(_complete(), name=f"{name}-lower", offset=0.0)
        stack = st.Stack(upper, lower)
        src.download_layers([(stack, "terrain")], grid, cache_dir, group_m=10_000 if name == "group" else None)
        strip = next(b for b in upper.tiles(grid) if (b.i, b.j) == (501, 4400))
        path = upper.tile_path(cache_dir, strip)
        assert cache.counts(cache_dir, [path], lambda p: pytest.fail("taken again")) == [(10 ** 6 - 10_000, 10 ** 6)]
        assert st.cover(stack, 1, grid, cache_dir).wanted(ZONE, 501000, 4400000, 502000, 4401000)
    # older code writes a full block in its place and records it without a count
    request = upper.index.request(strip)
    full = terrain(*(request.transform @ np.meshgrid(np.arange(1000) + 0.5, np.arange(1000) + 0.5)))
    _write_tile(path, full, ZONE, request.transform)
    os.utime(path, ns=(os.stat(path).st_atime_ns, os.stat(path).st_mtime_ns + 10 ** 9))
    cache.record(cache_dir, path, "ok")
    assert cache.counts(cache_dir, [path], src.layer.count_file) == [(10 ** 6, 10 ** 6)]
    assert not st.cover(stack, 1, grid, cache_dir).wanted(ZONE, 501000, 4400000, 502000, 4401000)
    cache.forget(cache_dir, [path])
    db = sqlite3.connect(os.path.join(cache_dir, "usa", "index.sqlite"))
    assert db.execute("SELECT count(*) FROM counts WHERE path = ?", (cache._split(cache_dir, path)[1],)).fetchone() \
        == (0,)
    db.execute("DELETE FROM counts")
    db.commit()
    db.close()
    files = [upper.tile_path(cache_dir, b) for b in upper.tiles(grid) if os.path.exists(upper.tile_path(cache_dir, b))]
    before = _sha(files)
    st.cover(stack, 1, grid, cache_dir)
    assert _sha(files) == before


def test_the_cover_rule(tmp_path):
    """The cover's cases: no tile above, missing, partly empty by the count, full, listed and not cached (counts as
    full, not known), another lattice (a square in another zone at the seam: wanted unless full tiles cover its part
    inside the grid); the delete takes only squares covered whole by cached full tiles."""
    cache_dir = str(tmp_path / "cache")
    grid = make_grid(GRID, 1.0, ZONE)
    upper = LocalBlocks(_holes(), name="rule")
    stack = st.Stack(upper, LocalBlocks(_complete(), name="rule-lower", offset=0.0))
    pending = st.cover(stack, 1, grid, cache_dir)
    assert not pending.known
    assert not any(pending.wanted(ZONE, i * 1000, j * 1000, (i + 1) * 1000, (j + 1) * 1000)
                   for i, j in ((500, 4400), (501, 4400), (500, 4401)))
    assert pending.wanted(ZONE, 501000, 4401000, 502000, 4402000)  # no tile above
    upper.download(grid, cache_dir, None, "terrain")
    c = st.cover(stack, 1, grid, cache_dir)
    assert c.known
    wanted = {(i, j) for i in (499, 500, 501, 502) for j in (4399, 4400, 4401, 4402)
              if c.wanted(ZONE, i * 1000, j * 1000, (i + 1) * 1000, (j + 1) * 1000)}
    assert wanted == {(501, 4400), (500, 4401), (501, 4401)}  # partly empty, missing, none; outside the grid: never
    # a square of another lattice: half over the full block, half over the partly empty one
    assert c.wanted(ZONE, 500500, 4400100, 501500, 4400900)
    assert not c.wanted(ZONE, 500100, 4400100, 500900, 4400900)
    # another zone (12): the full block's middle as a square of zone 12, and one reaching the missing block
    from pyproj import Transformer
    to12 = Transformer.from_crs(ZONE, "EPSG:26912", always_xy=True).transform
    x, y = to12(500500, 4400500)
    assert not c.wanted("EPSG:26912", x - 200, y - 200, x + 200, y + 200)
    x, y = to12(500500, 4401000)
    assert c.wanted("EPSG:26912", x - 200, y - 200, x + 200, y + 200)
    assert c.deletable(ZONE, 500000, 4400000, 501000, 4401000)
    assert not c.deletable(ZONE, 501000, 4400000, 502000, 4401000)
    assert not pending.deletable(ZONE, 500000, 4400000, 501000, 4401000)  # listed, not cached: never deletes
    assert st.partly_empty(999_999, 10 ** 6) and not st.partly_empty(10 ** 6, 10 ** 6)


# The two phases, the mosaic, the record

def test_no_lower_request_over_complete_data(place, tmp_path, monkeypatch, capsys):
    """Point 2: over complete first-member data the lower member asks nothing: no index answer, no WESM, no file
    (the stand-in server's log), its tiles never listed over the grid; the mosaic is the first member's alone and the
    run's record its entry alone."""
    cache_dir = str(tmp_path / "cache")
    grid = make_grid(GRID, 1.0, ZONE)
    upper, lower = LocalBlocks(_complete(), name="complete"), place.layer()
    stack = st.Stack(upper, lower, names=(None, "Lower"))
    _never_over_the_grid(monkeypatch, lower)
    mosaic = _mosaic(stack, grid, cache_dir, str(tmp_path / "m.npy"))
    assert _opr_requests(place.server) == []
    assert np.allclose(mosaic, _truth(grid) + UPPER, atol=0.01)
    assert [e["layer"] for e in src.mosaic.used_data] == ["Local complete"]
    assert src.mosaic.member_masks(str(tmp_path / "m.npy"), stack) == []
    assert "not read" not in capsys.readouterr().out
    assert stack.estimate(grid, cache_dir, None) == (4, 0, 0.0) and not stack.estimate(grid, cache_dir, None).at_least


def test_cold_warm_and_unwanted_blocks_one_mosaic(place, tmp_path, monkeypatch, capsys):
    """Points 3 and 7: an empty cache, a warm one, and a warm one that also holds OPR blocks nobody wants (a usa_opr
    search fetched every block of the grid first) give one mosaic: the first member where it has data, OPR in its
    holes (the partly empty block's strip, the missing block, the block not listed); the record: the first member's
    entry as alone (every file over the grid), then OPR's with only the files that wrote; no "not read" line."""
    grid = make_grid(GRID, 1.0, ZONE)
    upper, lower = LocalBlocks(_holes(), name="holes"), place.layer()
    stack = st.Stack(upper, lower, names=(None, "Lower"))
    cold = str(tmp_path / "cold")
    a = _mosaic(stack, grid, cold, str(tmp_path / "a.npy"))
    record = [dict(e) for e in src.mosaic.used_data]
    out = capsys.readouterr().out
    assert "not read" not in out and "3 tiles (0 cached, 3 to download)" in out
    truth = _truth(grid)
    assert np.isfinite(a).all()
    assert np.allclose(a[1850:], truth[1850:] + UPPER, atol=0.01)  # the full block (500, 4400): its south-west part
    assert np.abs(a[:900] - truth[:900]).max() < 0.5  # the blocks of 4401: OPR
    strip = slice(1950 - 1000 + 0, 1950 - 1000 + 10)  # the partly empty block's top rows: OPR
    assert np.abs(a[strip, 1000:] - truth[strip, 1000:]).max() < 0.5
    assert [e["layer"] for e in record] == ["Local holes", "Test OPR"]
    assert record[0]["paths"] == sorted(cache.relative(cold, p) for p in upper.files(grid, cold))
    assert record[1]["files"] == 3 and record[1]["folder"] == "usa/3dep-opr" and record[1]["identity"]["sha256"][0]
    (k, mask_path), = src.mosaic.member_masks(str(tmp_path / "a.npy"), stack)  # OPR's pixels: the upper's holes
    mask = np.load(mask_path)
    assert k == 1 and mask[:900].all() and not mask[1850:].any() and mask[950:960, 1000:].all()
    assert not mask[960:1850, :].any()
    _never_over_the_grid(monkeypatch, lower)
    b = _mosaic(stack, grid, cold, str(tmp_path / "b.npy"), masks=False)  # a country tile, a profile: no mask
    assert np.array_equal(a, b, equal_nan=True) and src.mosaic.member_masks(str(tmp_path / "b.npy"), stack) == []
    assert [e["layer"] for e in src.mosaic.used_data] == ["Local holes", "Test OPR"]
    warm = str(tmp_path / "warm")
    alone = place.layer()  # usa_opr's own layer (another object): every OPR block of the grid, (500, 4400) too
    alone.download(grid, warm, None, "usa_opr")
    assert len(alone.files(grid, warm)) == 4
    c = _mosaic(stack, grid, warm, str(tmp_path / "c.npy"))
    assert np.array_equal(a, c, equal_nan=True)
    assert len(src.mosaic.used_data[1]["paths"]) == 3


def test_tiles_where_with_nothing_above_is_the_query(place, tmp_path):
    """Phase 2's per-square listing with an empty cover gives the blocks the layer's own query gives over the grid
    (those meeting the grid's area), with the same files, keys and order; with an outline too."""
    from shapely.geometry import box
    cache_dir = str(tmp_path / "cache")
    lower = place.layer()
    for shape in (None, box(X0 + 60, Y0 + 60, X0 + 900, Y0 + 1900)):
        grid = make_grid(GRID, 1.0, ZONE)
        grid.area_shape = shape
        empty = st.Cover(grid, [], True)
        lower._use(cache_dir, None)
        query = lower.index.versions.query(lower.index, grid, cache_dir, None)
        blocks, cached, reasons = lower.tiles_where(grid, empty, cache_dir, None)
        assert not cached and not reasons
        assert blocks == [b for b in query if empty.wanted(*lower.tile_box(b))]
        assert blocks and len(blocks) == (4 if shape is None else 2)


def test_a_sheet_layer_above_a_block_layer(tmp_path):
    """Point 4: a stack of a sheet layer (NewestPerSheet, 600 m sheets) above a block layer of another lattice (500 m
    blocks): the cover goes by the boxes; the lower blocks fill only where the sheets leave the grid empty."""
    cache_dir = str(tmp_path / "cache")
    grid = make_grid((X0, Y0, X0 + 1200, Y0 + 1200), 1.0, ZONE)

    class Sheets(IndexedTiles):
        def __init__(self):
            super().__init__("Local sheets", "local", "sheets", "usa/test-sheets", 1.0, 2e6)
            items = [{"godlo": f"s{a}{b}", "url": f"local://full/s{a}{b}.tif", "crs": ZONE, "res": 1.0, "year": 2021,
                      "extent": [X0 + a * 600, Y0 + b * 600, X0 + (a + 1) * 600, Y0 + (b + 1) * 600]}
                     for a in (0, 1) for b in (0, 1) if (a, b) != (1, 1)]  # no sheet in the north-east
            self.listing = LocalListing(items)
            self.boxes = {f"s{a}{b}": (ZONE, X0 + a * 600, Y0 + b * 600, X0 + (a + 1) * 600, Y0 + (b + 1) * 600)
                          for a in (0, 1) for b in (0, 1)}
            self.index = CachedIndex("Local sheets", self.listing, NewestPerSheet(self.folder, ZONE, 1.0), "sheets",
                                     "usa")
            self.reader = SheetReader(self.boxes)

        def tile_box(self, sheet):
            return self.boxes[sheet.godlo]

    class SheetReader(Reader):
        rewrites = True

        def __init__(self, boxes):
            self.boxes = boxes

        def fetch(self, sheet, path):
            box = self.boxes[sheet.godlo]
            t = from_origin(box[1], box[4], 1.0, 1.0)
            values = terrain(*(t @ np.meshgrid(np.arange(600) + 0.5, np.arange(600) + 0.5))) + np.float32(UPPER)
            _write_tile(path, values, ZONE, t)
            return Fetched(os.path.getsize(path))

    lower = LocalBlocks([_item(i, j, "full", size=500) for i in range(1000, 1003) for j in range(8800, 8803)],
                        name="test-lower", block_m=500, offset=0.0)
    stack = st.Stack(Sheets(), lower)
    mosaic = _mosaic(stack, grid, cache_dir, str(tmp_path / "s.npy"))
    truth = _truth(grid)
    assert np.allclose(mosaic[600:, :], truth[600:, :] + UPPER, atol=0.01)  # the southern sheets
    assert np.allclose(mosaic[:600, :600], truth[:600, :600] + UPPER, atol=0.01)  # the north-western sheet
    assert np.allclose(mosaic[:600, 600:], truth[:600, 600:], atol=0.01)  # the north-east: the lower blocks
    # wanted: the blocks reaching the north-east square only (x 500600-501200, y 4400600-4401200 in 500 m blocks)
    assert sorted((b.i, b.j) for b in lower.cached_where(grid, st.cover(stack, 1, grid, cache_dir), cache_dir)) == [
        (1001, 8801), (1001, 8802), (1002, 8801), (1002, 8802)]


def test_terrain_shares_by_member(tmp_path):
    """Point 7: terrain_origins with a stack's lower member: its pixels on the land are its share, taken from the
    source's, so the shares add up with a fallback's; a member that gave no land leaves the dict as without it."""
    grid = make_grid((X0, Y0, X0 + 100, Y0 + 100), 1.0, ZONE)
    z = np.full((100, 100), 50.0, np.float32)
    np.save(tmp_path / "z.npy", z)
    filled = np.zeros((100, 100), bool)
    filled[:10] = True
    np.save(tmp_path / "f.npy", filled)
    member = np.zeros((100, 100), bool)
    member[10:30] = True
    np.save(tmp_path / "m.npy", member)
    np.save(tmp_path / "none.npy", np.zeros((100, 100), bool))
    area = np.ones((100, 100), bool)
    args = (str(tmp_path / "z.npy"), area, grid, ("Source", 1.0), None, [], [str(tmp_path / "f.npy")],
            [("Fallback", 10.0)])
    plain = src.filling.terrain_origins(*args)
    origins = src.filling.terrain_origins(*args, members=[("Lower", 1.0, str(tmp_path / "m.npy"))])
    assert [(l["role"], l["name"], l["share"]) for l in origins["layers"]] == [
        ("source", "Source", 0.7), ("source", "Lower", 0.2), ("fallback", "Fallback", 0.1)]
    assert sum(l["share"] for l in origins["layers"]) == pytest.approx(1.0)
    assert all(r["layer"] == 2 for r in origins["regions"]) and origins["fallback_share"] == plain["fallback_share"]
    assert src.filling.terrain_origins(*args, members=[("Lower", 1.0, str(tmp_path / "none.npy"))]) == plain


# A lower member that cannot be read

def test_opr_not_read_a_search_goes_on(place, tmp_path, monkeypatch, capsys):
    """Point 6: the OPR index not answering (HTTP 500 after its retries): the download does not fail, one line says
    OPR was not read and why, the cached OPR blocks of the wanted squares are used (a warm cache: the same mosaic) and
    with none cached those squares stay empty (the fallback's); an OPR block whose read fails after its retries: the
    same line, the other blocks used. The first member is downloaded as ever."""
    grid = make_grid(GRID, 1.0, ZONE)
    upper, lower = LocalBlocks(_holes(), name="nr"), place.layer()
    stack = st.Stack(upper, lower)
    warm = str(tmp_path / "warm")
    good = _mosaic(stack, grid, warm, str(tmp_path / "good.npy"))
    capsys.readouterr()
    from http_server import Answer
    place.server.routes.insert(0, ("/api/v1/products", lambda request: Answer(500, b"down", {})))
    for name in os.listdir(os.path.join(warm, "usa", "sheet-index", "opr")):
        os.remove(os.path.join(warm, "usa", "sheet-index", "opr", name))
    again = _mosaic(stack, grid, warm, str(tmp_path / "again.npy"))
    out = capsys.readouterr().out
    assert out.count("Test OPR: not read here") == 1 and "the rest is filled as without it" in out
    assert np.array_equal(good, again, equal_nan=True)
    cold = str(tmp_path / "cold")
    empty = _mosaic(stack, grid, cold, str(tmp_path / "empty.npy"))
    assert capsys.readouterr().out.count("not read here") == 1
    assert np.isnan(empty[:900]).all() and np.isfinite(empty[1850:]).all()
    assert [e["layer"] for e in src.mosaic.used_data] == ["Local nr"]
    # a survey that cannot be read (its measurement fails: tnm.SurveyNotRead), the index answering
    place.server.routes.pop(0)
    from sources.layers import oprsurveys
    monkeypatch.setattr(oprsurveys, "survey_record", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("no file")))
    surveyless = _mosaic(stack, grid, str(tmp_path / "surveyless"), str(tmp_path / "surveyless.npy"))
    out = capsys.readouterr().out
    assert out.count("Test OPR: not read here (survey W_UTM: its record could not be made") == 1
    assert np.isnan(surveyless[:900]).all() and np.isfinite(surveyless[1850:]).all()


def test_an_opr_block_that_cannot_be_read(place, tmp_path, capsys):
    """Point 6: an OPR file cut short on every read: its blocks cannot be read after their retries; the download goes
    on with one line, the first member's data and no OPR block (none of them could be read)."""
    grid = make_grid(GRID, 1.0, ZONE)
    upper, lower = LocalBlocks(_holes(), name="cut"), place.layer()
    stack = st.Stack(upper, lower)
    cache_dir = str(tmp_path / "cache")
    lower.index.answers(cache_dir, 39.75, -105.0)  # the survey measured before the fault bites the blocks
    place.server.fault("/StagedProducts/Elevation/OPR/Projects/U_2016/W_UTM/TIFF/u0.tif", "truncate",
                       lambda n, rng: True)
    mosaic = _mosaic(stack, grid, cache_dir, str(tmp_path / "m.npy"))
    out = capsys.readouterr().out
    assert out.count("Test OPR: not read here") == 1 and "of its blocks could not be read" in out
    assert np.isnan(mosaic[:900]).all() and np.isfinite(mosaic[1850:]).all()


# The estimate

def test_the_estimate_at_least_and_no_request(place, tmp_path):
    """Point 8: the estimate asks the lower member nothing (no answer, no WESM, no survey); "at least" while the
    first member's blocks are not cached or a wanted square's answer is not, "about" when everything is known; its
    count then the wanted blocks still to download; a source without a stack: a plain tuple."""
    grid = make_grid(GRID, 1.0, ZONE)
    upper, lower = LocalBlocks(_holes(), name="est"), place.layer()
    stack = st.Stack(upper, lower)
    cache_dir = str(tmp_path / "cache")
    cold = stack.estimate(grid, cache_dir, None)  # the first member's 3 blocks to download; OPR's part unknown
    assert cold.at_least and tuple(cold) == (3, 3, 6.0) and _opr_requests(place.server) == []
    upper.download(grid, cache_dir, None, "terrain")
    known_upper = stack.estimate(grid, cache_dir, None)  # the wanted squares known, their answer not cached
    assert known_upper.at_least and tuple(known_upper) == (3, 0, 0.0) and _opr_requests(place.server) == []
    src.download_layers([(stack, "terrain")], grid, cache_dir)
    asked = len(_opr_requests(place.server))
    known = stack.estimate(grid, cache_dir, None)
    assert not known.at_least and tuple(known) == (6, 0, 0.0) and len(_opr_requests(place.server)) == asked
    for name in os.listdir(os.path.join(cache_dir, "usa", "3dep-opr", "epsg26913", "50_440")):
        if "_501_4401_" in name:
            cache.forget(cache_dir, [os.path.join(cache_dir, "usa", "3dep-opr", "epsg26913", "50_440", name)])
    again = stack.estimate(grid, cache_dir, None)
    assert tuple(again) == (6, 1, 2.0) and not again.at_least and len(_opr_requests(place.server)) == asked
    assert not isinstance(upper.estimate(grid, cache_dir, None), st.AtLeast)


def test_the_estimate_sentence(monkeypatch):
    """Point 8: estimate_search's sentence says "at least" exactly when a layer's estimate is at least (the info line
    and the reasons), "about" otherwise, byte for byte as before for every layer that is no stack; the download limit
    is checked on that estimate alone (check_estimate takes no other number)."""
    import types
    import search
    import area as ar
    messages = []
    plan = types.SimpleNamespace(
        params=types.SimpleNamespace(update=None, water="off", coastline="world", slope_file=None, fill_gaps="off"),
        layers=[src.USGS_1M], grid=make_grid(GRID, 1.0, ZONE), paths=types.SimpleNamespace(cache="c", work="w"),
        emit=lambda kind, text: messages.append(text), area=ar.Circle(39.8, -105.0, 500.0), tiles=None,
        access_on=False, nmpt=None, obstacles=None, source=types.SimpleNamespace(name="USGS 3DEP (1 m DEM)",
                                                                                  fallbacks=[], neighbours=(),
                                                                                  fallback=None))
    for answer, word in (((10, 200, 400.0), "~400 MB"), (st.AtLeast((10, 200, 400.0), True), "at least 400 MB")):
        monkeypatch.setattr(src.layer, "estimate_layers", lambda *a, answer=answer, **k: [answer])
        monkeypatch.setattr(search, "CONFIRM_DOWNLOAD_MB", 100)
        messages.clear()
        estimate = search.estimate_search(plan)
        assert messages[0] == f"3DEP 1 m DEM (terrain): 10 tiles, 200 to download ({word})"
        assert estimate.reasons == [f"{'about' if word.startswith('~') else 'at least'} 400 MB to download "
                                    f"(USGS 3DEP (1 m DEM))"]
        assert estimate.download_mb == 400.0


# The choice of a source and a neighbour's stack

def test_has_data_near_member_by_member(monkeypatch, tmp_path):
    """Point 9: usa's terrain has data near a point when a member has, the OPR member asked only after the 1 m DEM
    says no; None (not known) keeps the source; auto picks usa at an OPR-only place, usgs10m where neither has data.
    No request (both members' answers patched)."""
    usa = src.SOURCES["usa"]
    assert isinstance(usa.nmt, st.Stack) and st.members_of(usa.nmt) == [src.USGS_1M, src.catalogue.usa.USGS_OPR]
    assert src.SOURCES["alaska"].nmt is src.USGS_1M and st.members_of(src.USGS_1M) == [src.USGS_1M]
    monkeypatch.setattr(src.choose, "country_code", lambda lat, lon, cache_dir: "us")
    asked = []
    for first, second, expected, chosen in ((True, "boom", True, "usa"), (False, True, True, "usa"),
                                            (False, False, False, "usgs10m"), (None, "boom", None, "usa"),
                                            (False, None, None, "usa")):
        def one(lat, lon, cache_dir, a=first):
            asked.append("1m")
            return a

        def two(lat, lon, cache_dir, a=second):
            asked.append("opr")
            if a == "boom":
                raise AssertionError("OPR asked although the 1 m DEM answered")
            return a
        monkeypatch.setattr(src.USGS_1M, "has_data_near", one)
        monkeypatch.setattr(src.catalogue.usa.USGS_OPR, "has_data_near", two)
        assert usa.nmt.has_data_near(44.77, -124.07, str(tmp_path)) is expected
        assert src.choose_source("auto", 44.77, -124.07, str(tmp_path))[0].id == chosen


def test_a_neighbours_stack_fills_a_border_gap(place, tmp_path):
    """Point 9: a neighbour whose terrain is a stack fills a border gap of a search's grid in two phases on that grid:
    its first member where it has data, OPR in its holes (the 1 km blocks of the made-up first member's listing that
    is not there)."""
    cache_dir = str(tmp_path / "cache")
    grid = make_grid(GRID, 1.0, ZONE)
    elevation = np.full((grid.height, grid.width), np.nan, np.float32)
    elevation[:, 1500:] = _truth(grid)[:, 1500:]  # the grid's own data in the east only: the west a border gap
    path = str(tmp_path / "nmt.npy")
    np.save(path, elevation)
    upper, lower = LocalBlocks(_holes(), name="nb", offset=0.0), place.layer()
    neighbour = src.Source(id="nbr", name="Neighbour", description="nbr", nmt=st.Stack(upper, lower),
                           credits=(upper.credit,), offline=(("xx", (39.0, 40.5, -106.0, -104.0)),))
    joined_path, counts = src.filling.fill_from_neighbours(path, None, grid, [neighbour], cache_dir,
                                                           str(tmp_path / "joined.npy"))
    filled = np.load(path)
    assert counts[0][1] > 0 and joined_path
    truth = _truth(grid)
    west = slice(0, 1900), slice(0, 1500)  # the gap: the first member's full block and OPR in its holes
    assert np.isfinite(filled[west]).all() and np.abs(filled[west] - truth[west]).max() < 0.5
    assert len(_opr_requests(place.server)) > 0
    assert json.dumps([e["layer"] for e in src.mosaic.used_data]) == json.dumps(["Local nb", "Test OPR"])
