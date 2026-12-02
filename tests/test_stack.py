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
    assert "not read" not in out and "could not be read" not in out and "3 tiles (0 cached, 3 to download)" in out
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
    assert out.count("Test OPR could not be read (") == 1
    assert "): its blocks already downloaded are used; the rest of its holes come from the coarser data." in out
    assert np.array_equal(good, again, equal_nan=True)
    cold = str(tmp_path / "cold")
    empty = _mosaic(stack, grid, cold, str(tmp_path / "empty.npy"))
    assert capsys.readouterr().out.count("could not be read (") == 1
    assert np.isnan(empty[:900]).all() and np.isfinite(empty[1850:]).all()
    assert [e["layer"] for e in src.mosaic.used_data] == ["Local nr"]
    # a survey that cannot be read (its measurement fails: tnm.SurveyNotRead), the index answering
    place.server.routes.pop(0)
    from sources.layers import oprsurveys
    monkeypatch.setattr(oprsurveys, "survey_record", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("no file")))
    surveyless = _mosaic(stack, grid, str(tmp_path / "surveyless"), str(tmp_path / "surveyless.npy"))
    out = capsys.readouterr().out
    assert out.count("Test OPR could not be read (survey W_UTM: its record could not be made") == 1
    assert np.isnan(surveyless[:900]).all() and np.isfinite(surveyless[1850:]).all()


def test_one_of_two_index_tiles_failing(place, tmp_path, capsys):
    """A grid over two index tiles of the lower member (across 39.75° N), the southern one failing (HTTP 500): the
    blocks whose own index tiles are all northern are read, those reaching the southern tile are not (nothing of
    them cached: empty, the fallback's), one line; nothing above (an empty first member)."""
    from http_server import Answer
    place.add_file("W_UTM", "u1", ZONE, X0 - 5, Y0, 0.5, 4010, project="U_2016")  # the 2 km south of Y0
    place.server.routes.insert(0, ("/api/v1/products", lambda request: Answer(500, b"down", {})
                                   if dict(request.query).get("bbox", "").split(",")[1:2] == ["39.5"] else None))
    grid = make_grid((X0 + 50, Y0 - 1950, X0 + 1950, Y0 + 1950), 1.0, ZONE)  # y 4400010 is 39.75° N here
    stack = st.Stack(LocalBlocks([], name="none"), place.layer())
    mosaic = _mosaic(stack, grid, str(tmp_path / "cache"), str(tmp_path / "m.npy"))
    out = capsys.readouterr().out
    assert out.count("Test OPR could not be read (") == 1
    truth = _truth(grid)
    north = slice(0, 950)  # y 4401000 and up: blocks j >= 4401, their 5 m reach north of 39.75°
    assert np.abs(mosaic[north] - truth[north]).max() < 0.5
    assert np.isnan(mosaic[950:]).all()  # j <= 4400: their reach meets the southern tile
    assert any("bbox" in dict(r.query) and dict(r.query)["bbox"].split(",")[1] == "39.75" for r in place.server.log)


def test_the_first_members_index_unreachable(place, tmp_path, capsys):
    """A2 (changed after the core review): the first member's index cannot be reached: its part is what the cache
    holds (as today) and a square is wanted only by what is known, a cached partly empty block or a `missing` row
    (the strip and the missing block keep their OPR); a square with no cached block and no row (the one never
    listed) is not wanted that day: as a run of `main` on such a day, nothing there (the fallback's); the estimate
    says "at least"; Stack.tiles is None, as such a layer's (F4)."""
    grid = make_grid(GRID, 1.0, ZONE)
    upper, lower = LocalBlocks(_holes(), name="away"), place.layer()
    stack = st.Stack(upper, lower)
    cache_dir = str(tmp_path / "cache")
    good = _mosaic(stack, grid, cache_dir, str(tmp_path / "good.npy"))
    from sources.indexes.cached import IndexUnavailable

    def away(lat, lon):
        raise IndexUnavailable("the made-up index is away")
    upper.listing.fetch = away
    upper.index._listed.clear()
    folder = os.path.join(cache_dir, "usa", "sheet-index", "away")
    for name in os.listdir(folder):
        os.remove(os.path.join(folder, name))
    capsys.readouterr()
    again = _mosaic(stack, grid, cache_dir, str(tmp_path / "again.npy"))
    out = capsys.readouterr().out
    assert "Local away: index not available" in out and "could not be read (" not in out
    assert np.array_equal(good[950:], again[950:], equal_nan=True)  # j 4400: the full block and the strip's OPR
    assert np.array_equal(good[:950, :950], again[:950, :950], equal_nan=True)  # the missing block's OPR
    assert np.isnan(again[:950, 950:]).all() and np.isfinite(good[:950, 950:]).all()  # never listed: not wanted
    assert sorted(b.i for b in upper.missing_tiles(grid, cache_dir)) == [500]
    assert len(upper.cached_tiles(grid, cache_dir)) == 2
    assert stack.estimate(grid, cache_dir, None).at_least and stack.tiles(grid) is None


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
    assert out.count("Test OPR could not be read (") == 1 and "of its blocks could not be read" in out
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
    parts = [("3DEP 1 m DEM (terrain)", 4, 100, 200.0, False), ("3DEP source DEMs, OPR (terrain)", 6, 100, 200.0, True)]
    plan.limits = types.SimpleNamespace(download_mb_max=300)
    for answer, lines, word in (
            ((10, 200, 400.0), ["3DEP 1 m DEM (terrain): 10 tiles, 200 to download (~400 MB)"], "about"),
            (st.AtLeast((10, 200, 400.0), True, parts),
             ["3DEP 1 m DEM (terrain): 4 tiles, 100 to download (~200 MB)",
              "3DEP source DEMs, OPR (terrain): 6 tiles, 100 to download (at least 200 MB)"], "at least"),
            (st.AtLeast((10, 200, 400.0), False, [p[:4] + (False,) for p in parts]),
             ["3DEP 1 m DEM (terrain): 4 tiles, 100 to download (~200 MB)",
              "3DEP source DEMs, OPR (terrain): 6 tiles, 100 to download (~200 MB)"], "about")):
        monkeypatch.setattr(src.layer, "estimate_layers", lambda *a, answer=answer, **k: [answer])
        monkeypatch.setattr(search, "CONFIRM_DOWNLOAD_MB", 100)
        messages.clear()
        estimate = search.estimate_search(plan)
        assert messages[:len(lines)] == lines
        assert estimate.reasons == [f"{word} 400 MB to download (USGS 3DEP (1 m DEM))"]
        assert estimate.download_mb == 400.0
        with pytest.raises(search.SearchError, match="download_too_large|400 MB"):  # the limit on this estimate
            search.check_estimate(plan, estimate)
    plan.limits = types.SimpleNamespace(download_mb_max=400)
    search.check_estimate(plan, estimate)  # at the limit: no refusal (phase 2 checks nothing of its own)


# The choice of a source and a neighbour's stack

def test_has_data_near_member_by_member(monkeypatch, tmp_path):
    """Point 9: usa's terrain has data near a point when a member has, the OPR member asked only after the 1 m DEM
    says no; None (not known) keeps the source; auto picks usa at an OPR-only place, usgs10m where neither has data.
    No request (both members' answers patched)."""
    usa = src.SOURCES["usa"]
    assert isinstance(usa.nmt, st.Stack) and st.members_of(usa.nmt) == [src.USGS_1M, src.catalogue.usa.USGS_OPR]
    assert src.SOURCES["alaska"].nmt is usa.nmt and st.members_of(src.USGS_1M) == [src.USGS_1M]  # one stack (B-3)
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


# Milestone 2: around the layer (a download row, the country tile and its retry, the delete, the tools)

def _row(tmp_path, monkeypatch, stack, grid, name="strip"):
    """An area download's row over a made-up plan holding the stack (tools/area_download.py, its search never run)."""
    import types
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools"))
    import area_download as ad
    data, state = tmp_path / "data", tmp_path / "state"
    (data / "cache").mkdir(parents=True, exist_ok=True)
    state.mkdir(exist_ok=True)
    monkeypatch.setattr(ad, "machine_free_gb", lambda: (1000.0, 2.0))
    plan = types.SimpleNamespace(layers=[stack], grid=grid, paths=types.SimpleNamespace(cache=str(data / "cache")))
    monkeypatch.setattr(ad, "plan_of", lambda _: plan)
    return ad, ad.Area(name, "osm:Strip", "fake", 1.0, str(data), str(state), min_free_gb=0), str(data / "cache")


def test_a_download_row_over_a_stack(place, tmp_path, monkeypatch, capsys):
    """A download row (point 2 of milestone 2): phase 1 as today, then OPR over the wanted squares only, in rows of
    their own; the pass's counts and totals add up; a second pass fetches nothing and renews only the OPR answers
    cached (renews_cached_only); OPR blocks nobody wants, cached before (a usa_opr search), deleted at the pass's end
    under the full 1 m block (W2)."""
    grid = make_grid(GRID, 1.0, ZONE)
    upper, lower = LocalBlocks(_holes(), name="row"), place.layer()
    stack = st.Stack(upper, lower)
    ad, area, cache_dir = _row(tmp_path, monkeypatch, stack, grid)
    place.layer().download(grid, cache_dir, None, "usa_opr")  # every OPR block of the grid, (500, 4400) too
    unwanted = [p for p in lower.cached_where(grid, None, cache_dir) if (p.i, p.j) == (500, 4400)]
    assert len(unwanted) == 1
    assert ad.run_pass(area, 1) == ad.EXIT_DONE
    state = ad.read_state(area.state_dir, area.name)
    assert [(r["label"], r["tiles"], r["to_download"]) for r in state["layers"]] == [
        ("terrain", 3, 3), ("terrain (Test OPR)", 3, 0)]
    assert (state["tiles_done"], state["tiles_total"], state["failed"]) == (6, 6, 0)
    assert not os.path.exists(lower.tile_path(cache_dir, unwanted[0]))  # deleted: under the full 1 m block
    assert "Test OPR: deleted 1 cached block that the Local row now covers" in capsys.readouterr().out
    before = len(place.server.log)
    assert ad.run_pass(area, 2) == ad.EXIT_DONE
    asked = [r for r in place.server.log[before:]]
    assert not [r for r in asked if "/OPR/" in r.path]  # no file read again
    renewed = [dict(r.query)["bbox"] for r in asked if r.path == "/api/v1/products"]
    assert renewed == []  # the start's renewal went through in pass 1 (only cached OPR answers: the test below)
    state = ad.read_state(area.state_dir, area.name)
    assert (state["tiles_done"], state["tiles_total"]) == (6, 6)


def test_a_download_row_with_opr_unavailable(place, tmp_path, monkeypatch, capsys):
    """An OPR survey unavailable (its index answers HTTP 500): the row downloads the first member, names OPR and is
    not finished (EXIT_FAILED, its message), so the next pass tries the rest; the first member's index unreachable
    still stops the row, as today."""
    from http_server import Answer
    grid = make_grid(GRID, 1.0, ZONE)
    upper, lower = LocalBlocks(_holes(), name="rowx"), place.layer()
    ad, area, cache_dir = _row(tmp_path, monkeypatch, st.Stack(upper, lower), grid)
    place.server.routes.insert(0, ("/api/v1/products", lambda request: Answer(500, b"down", {})))
    assert ad.run_pass(area, 1) == ad.EXIT_FAILED
    state = ad.read_state(area.state_dir, area.name)
    assert state["message"].startswith("Test OPR could not be read: ") and state["stage"] != "done"
    assert state["not_read"]["layer"] == "Test OPR"
    assert len(upper.files(grid, cache_dir)) == 2 and "NOT READ Test OPR" in capsys.readouterr().out
    place.server.routes.pop(0)
    assert ad.run_pass(area, 2) == ad.EXIT_DONE  # the next pass tries the rest
    assert len(lower.cached_where(grid, None, cache_dir)) == 3


def test_alaskas_row_lists_opr_where_no_1m_block_is(place, tmp_path, monkeypatch):
    """Wave B-3 (A3, A8 point 5): alaska's own terrain (the catalogue's stack, shared with usa) in a download row: phase
    1 lists the 1 m DEM's one block, phase 2 lists and fetches OPR over the three squares without a 1 m block ("Yes,
    as usa's rows do"; in Alaska today every square). The 1 m member's listing and reader are made up (one full block),
    OPR's listing points at the test server; nothing else of the catalogue is changed. (A row of the 1 m DEM alone
    with no block at all would stop "no tiles under the outline": Alaska's row is not, its stand-in alaska_ifsar's
    plan lists the IfSAR blocks.)"""
    stack = src.SOURCES["alaska"].nmt
    one_m, opr = stack.members
    monkeypatch.setattr(one_m.index, "listing", LocalListing([_item(500, 4400, "full")]))
    monkeypatch.setattr(one_m, "reader", LocalReader(UPPER))
    monkeypatch.setattr(opr.index.listing, "url", place.server.url("/api/v1/products"))
    grid = make_grid(GRID, 1.0, ZONE)
    ad, area, cache_dir = _row(tmp_path, monkeypatch, stack, grid, name="alaska-row")
    assert ad.run_pass(area, 1) == ad.EXIT_DONE
    state = ad.read_state(area.state_dir, area.name)
    assert [(r["label"], r["tiles"], r["to_download"]) for r in state["layers"]] == [
        ("terrain", 1, 1), ("terrain (3DEP source DEMs, OPR)", 3, 3)]
    assert sorted((b.i, b.j) for b in opr.cached_where(grid, None, cache_dir)) == [(500, 4401), (501, 4400),
                                                                                   (501, 4401)]
    assert [p for p in _opr_requests(place.server) if "/OPR/" in p]  # the survey's files were read


def test_alaskas_row_with_no_1m_block_plans_opr_and_the_stand_in(place, tmp_path, monkeypatch):
    """Fix round 1, item 2 (the scope review's F3): Alaska's row as tools/area_download.py plans it (plans_of: the
    source's plan and its stand-in's, alaska_ifsar) where the 1 m member lists no block at all (Alaska today): the
    row is not stopped ("no tiles under the outline"), phase 2 lists and fetches OPR over every square, and the
    stand-in's IfSAR blocks are listed and fetched. The catalogue's own layers; the 1 m and IfSAR listings made up
    (the 1 m empty, IfSAR complete with a made-up reader), OPR's on the test server."""
    import types
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools"))
    import area_download as ad
    stack, ifsar = src.SOURCES["alaska"].nmt, src.SOURCES["alaska_ifsar"].nmt
    one_m, opr = stack.members
    monkeypatch.setattr(one_m.index, "listing", LocalListing([]))  # no 1 m DEM in Alaska
    monkeypatch.setattr(opr.index.listing, "url", place.server.url("/api/v1/products"))
    monkeypatch.setattr(ifsar.index, "listing", LocalListing([_item(100, 880, "full", size=5000)]))
    monkeypatch.setattr(ifsar, "reader", LocalReader(0.0))
    grid = make_grid(GRID, 1.0, ZONE)
    data, state = tmp_path / "data", tmp_path / "state"
    (data / "cache").mkdir(parents=True)
    state.mkdir()
    cache_dir = str(data / "cache")
    monkeypatch.setattr(ad, "machine_free_gb", lambda: (1000.0, 2.0))
    planned = []

    def plan_of(area):  # area_download's planning without plan_search: each source's own terrain over the grid
        planned.append(area.source)
        return types.SimpleNamespace(source=src.SOURCES[area.source], layers=[src.SOURCES[area.source].nmt],
                                     grid=grid, paths=types.SimpleNamespace(cache=cache_dir))
    monkeypatch.setattr(ad, "plan_of", plan_of)
    area = ad.Area("ak", "osm:Alaska", "alaska", 1.0, str(data), str(state), min_free_gb=0)
    assert [p.source.id for p in ad.plans_of(area)] == ["alaska", "alaska_ifsar"]
    assert ad.run_pass(area, 1) == ad.EXIT_DONE
    row = ad.read_state(area.state_dir, area.name)
    assert [(r["label"], r["tiles"], r["to_download"]) for r in row["layers"]] == [
        ("terrain", 0, 0), ("terrain (alaska_ifsar)", 1, 1), ("terrain (3DEP source DEMs, OPR)", 4, 4)]
    assert row["failed"] == 0 and "no tiles under the outline" not in (row.get("message") or "")
    assert len(opr.cached_where(grid, None, cache_dir)) == 4 and len(ifsar.files(grid, cache_dir)) == 1


def test_remove_parts_walks_the_members_only(place, tmp_path, monkeypatch):
    """_remove_parts over a stack: the old .part files of each member's folder, never the whole cache."""
    import time as clock
    grid = make_grid(GRID, 1.0, ZONE)
    stack = st.Stack(LocalBlocks(_holes(), name="parts"), place.layer())
    ad, area, cache_dir = _row(tmp_path, monkeypatch, stack, grid)
    old = clock.time() - ad.PART_AGE_SECONDS - 60
    made = []
    for folder in ("usa/parts/x", "usa/3dep-opr/epsg26913", "elsewhere/data"):
        path = os.path.join(cache_dir, *folder.split("/"), "a.tif.part")
        os.makedirs(os.path.dirname(path), exist_ok=True)
        open(path, "wb").close()
        os.utime(path, (old, old))
        made.append(path)
    plan = ad.plan_of(area)
    assert ad._remove_parts([plan]) == 2
    assert [os.path.exists(p) for p in made] == [False, False, True]


def test_the_delete_and_a_usa_opr_search_after_it(place, tmp_path, monkeypatch):
    """W2's delete (milestone 2's point 4): only the OPR blocks under cached, counted, full blocks of the member above
    (a partly empty one, a missing one, one listed and not cached never delete); never by a search; at `cache
    update`'s end (update._delete_covered); a usa_opr search there fetches the block again."""
    import update
    grid = make_grid(GRID, 1.0, ZONE)
    upper, lower = LocalBlocks(_holes(), name="del"), place.layer()
    stack = st.Stack(upper, lower)
    cache_dir = str(tmp_path / "cache")
    alone = place.layer()
    alone.download(grid, cache_dir, None, "usa_opr")  # all four OPR blocks
    assert len(lower.cached_where(grid, None, cache_dir)) == 4
    assert st.delete_covered(stack, grid, cache_dir) == 0  # the first member not cached yet: nothing deleted
    _mosaic(stack, grid, cache_dir, str(tmp_path / "m.npy"))  # a search: it deletes nothing
    assert len(lower.cached_where(grid, None, cache_dir)) == 4
    monkeypatch.setitem(src.SOURCES, "zz_stack", types_source(stack))
    update._delete_covered(cache_dir, "usa", None)  # the first member's answers of the folder's grid not all cached
    assert len(lower.cached_where(grid, None, cache_dir)) == 4  # (the code review's C1): nothing deleted
    from sources.indexes.cached import index_tiles
    for lat, lon in index_tiles(make_grid((X0, Y0, X0 + 10000, Y0 + 10000), 1000.0, ZONE)):
        upper.index.answers(cache_dir, lat, lon)  # every answer of the folder's grid cached (a renewal's)
    update._delete_covered(cache_dir, "usa", None)
    left = sorted((b.i, b.j) for b in lower.cached_where(grid, None, cache_dir))
    assert left == [(500, 4401), (501, 4400), (501, 4401)]  # (500, 4400) under the full block: gone
    db = sqlite3.connect(os.path.join(cache_dir, "usa", "index.sqlite"))
    rows = [r[0] for r in db.execute("SELECT path FROM files WHERE path LIKE '3dep-opr/%' AND status = 'ok'")]
    db.close()
    assert not any("_500_4400_" in r for r in rows)
    alone.download(grid, cache_dir, None, "usa_opr")  # a usa_opr search fetches it again
    assert len(lower.cached_where(grid, None, cache_dir)) == 4


def types_source(stack):
    import types
    return types.SimpleNamespace(nmt=stack, nmpt=None)


def test_a_country_tile_fails_without_opr(place, tmp_path):
    """The country tile (search.Plan.lower_fails: lower_not_read): a tile over a wanted square whose OPR cannot be
    read raises LowerNotRead (the count's attempts, then failed); a tile that wants no OPR goes on."""
    from http_server import Answer
    place.server.routes.insert(0, ("/api/v1/products", lambda request: Answer(500, b"down", {})))
    grid = make_grid(GRID, 1.0, ZONE)
    holes = st.Stack(LocalBlocks(_holes(), name="tile"), place.layer())
    with pytest.raises(src.layer.LowerNotRead, match="Test OPR could not be read"):
        src.download_layers([(holes, "terrain")], grid, str(tmp_path / "a"), on_lower=src.layer.lower_not_read)
    complete = st.Stack(LocalBlocks(_complete(), name="tile-full"), place.layer())
    src.download_layers([(complete, "terrain")], grid, str(tmp_path / "b"), on_lower=src.layer.lower_not_read)
    # TileWork.count's Plan.lower_fails: test_country.py::test_a_lower_member_fails_a_tile_and_a_retry_counts_it


def test_country_run_retry_failed(tmp_path, monkeypatch):
    """`country run --retry-failed`: the failed tiles of the run's bands back to pending with their attempts at 0
    before the run (the other bands', the done tiles and the pending ones as they were); without it a run leaves
    them failed; the option reaches run()."""
    import country
    m = country.Manifest(str(tmp_path))
    tiles = [type("T", (), {"name": n, "core": (0, 0, 1, 1)}) for n in ("a", "b", "c")]
    m.add_tiles("S", tiles)
    m.add_tiles("M", tiles[:1])
    m.set_run(["S", "M"], None, 1)
    for _ in range(country.ATTEMPTS):  # a fails twice: failed; b done; c pending
        band, name, *_ = m.claim("w", 1)
        m.fail(band, name, "OPR not read")
    claimed = m.claim("w", 1)
    m.done(claimed[0], claimed[1], 1.0, 0, 0)
    status = {(r["band"], r["name"]): (r["status"], r["attempts"]) for r in m.rows()}
    failed = [k for k, v in status.items() if v[0] == "failed"]
    assert len(failed) == 1
    assert m.retry_failed(["M" if failed[0][0] == "S" else "S"]) == 0  # another band's: untouched
    assert m.retry_failed([failed[0][0]]) == 1
    after = {(r["band"], r["name"]): (r["status"], r["attempts"]) for r in m.rows()}
    assert after[failed[0]] == ("pending", 0)
    assert {k: v for k, v in after.items() if k != failed[0]} == {k: v for k, v in status.items() if k != failed[0]}
    m.close()
    calls = []
    monkeypatch.setattr(country, "run", lambda *a: calls.append(a) or 0)
    country.main(["run", "slovakia", "--retry-failed", "--data-dir", str(tmp_path)])
    country.main(["run", "slovakia", "--data-dir", str(tmp_path)])
    assert [c[-1] for c in calls] == [True, False]


def test_the_credits_and_links_of_usa():
    """usa's credits name OPR's (the README table, the About page); a row's links hold usa/3dep-opr."""
    import web
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools"))
    import area_rows
    usa = src.SOURCES["usa"]
    assert [c.data for c in usa.credits] == ["3DEP 1 m DEM (USGS)", "USGS 3DEP source DEMs (OPR)"]
    assert area_rows.layer_folders("usa") == ["usa/3dep-1m", "usa/3dep-opr"]
    assert area_rows.link_folders("usa") == ["usa/3dep-1m", "usa/3dep-opr", "usa/3dep-13/live"]
    page = web.about_page("someone")
    assert "USGS 3DEP source DEMs (OPR)" in page and "3DEP 1 m DEM (USGS)" in page


# The core review's fix list (2026-11-28)

def _forget_answers(cache_dir):
    """The cached OPR answers removed: a stand-in for an answer renewed since (the index asked again)."""
    folder = os.path.join(cache_dir, "usa", "sheet-index", "opr")
    for name in os.listdir(folder):
        os.remove(os.path.join(folder, name))


def test_f1_a_withdrawn_file_is_never_placed(place, tmp_path):
    """F1 (fix before merge): the index no longer lists the survey's file (USGS withdrew it): a warm cache places
    none of its cached blocks while the answers read (a cold cache has none either); the run records none."""
    grid = make_grid(GRID, 1.0, ZONE)
    upper, lower = LocalBlocks(_holes(), name="gone"), place.layer()
    stack = st.Stack(upper, lower)
    warm = str(tmp_path / "warm")
    _mosaic(stack, grid, warm, str(tmp_path / "first.npy"))
    assert len(lower.cached_where(grid, None, warm)) == 3
    place.products.clear()
    _forget_answers(warm)
    again = _mosaic(stack, grid, warm, str(tmp_path / "again.npy"))
    cold = _mosaic(stack, grid, str(tmp_path / "cold"), str(tmp_path / "cold.npy"))
    assert np.array_equal(again, cold, equal_nan=True) and np.isnan(again[:900]).all()
    assert [e["layer"] for e in src.mosaic.used_data] == ["Local gone"]


def test_f1_a_survey_left_out_is_never_placed(place, tmp_path, monkeypatch):
    """F1: the rules now leave the survey out (its record not readable) while its answer reads: its cached blocks
    are not placed."""
    from sources.layers import oprsurveys
    grid = make_grid(GRID, 1.0, ZONE)
    upper, lower = LocalBlocks(_holes(), name="out"), place.layer()
    stack = st.Stack(upper, lower)
    cache_dir = str(tmp_path / "cache")
    _mosaic(stack, grid, cache_dir, str(tmp_path / "first.npy"))
    monkeypatch.setattr(oprsurveys, "readable", lambda record: False)
    again = _mosaic(stack, grid, cache_dir, str(tmp_path / "again.npy"))
    assert np.isnan(again[:900]).all() and st.Stack.lower_files(stack, 1, grid, cache_dir) == []


def test_f1_a_new_key_recorded_missing_keeps_the_old_block_out(place, tmp_path):
    """F1: the survey's file is replaced by one with no data there (another name: a new key, recorded missing, so
    the old key's block is never pruned): the old block is not placed."""
    from test_opr import write_tif
    grid = make_grid(GRID, 1.0, ZONE)
    upper, lower = LocalBlocks(_holes(), name="newkey"), place.layer()
    stack = st.Stack(upper, lower)
    cache_dir = str(tmp_path / "cache")
    _mosaic(stack, grid, cache_dir, str(tmp_path / "first.npy"))
    old = lower.cached_where(grid, None, cache_dir)
    place.products.clear()
    path = place.file_path("W_UTM", "u9", "U_2016")
    write_tif(path, ZONE, from_origin(X0 - 5, Y0 + 2005, 0.5, 0.5), np.full((4010, 4010), np.nan, np.float32))
    place.add_path("W_UTM", "u9", "U_2016")
    _forget_answers(cache_dir)
    again = _mosaic(stack, grid, cache_dir, str(tmp_path / "again.npy"))
    assert all(os.path.exists(lower.tile_path(cache_dir, b)) for b in old)  # kept: the new ones are missing
    assert np.isnan(again[:900]).all()


def test_f5_unwanted_blocks_that_would_write(place, tmp_path):
    """F5: cached OPR blocks nobody wants that would write if placed. A grid smaller than its outline's box (a
    country tile's): the squares of the grid's box outside the outline are wanted by nobody, the first member lists
    no block there, and the OPR blocks a usa_opr search cached there would fill those pixels; a cold cache leaves
    them empty: the warm mosaic is the cold one, and the record names no such block."""
    from shapely.geometry import box
    grid = make_grid(GRID, 1.0, ZONE)
    grid.area_shape = box(X0 + 50, Y0 + 50, X0 + 1950, Y0 + 900)  # the southern blocks only
    upper, lower = LocalBlocks(_complete(), name="outline", offset=0.0), place.layer()
    stack = st.Stack(upper, lower)
    cold = _mosaic(stack, grid, str(tmp_path / "cold"), str(tmp_path / "cold.npy"))
    warm = str(tmp_path / "warm")
    plain = make_grid(GRID, 1.0, ZONE)
    alone = place.layer()
    alone.download(plain, warm, None, "usa_opr")  # all four OPR blocks of the grid's box
    everything = src.build_mosaic(alone.files(plain, warm), grid, str(tmp_path / "opr.npy"), "opr")
    would = np.isnan(cold) & np.isfinite(everything)
    assert would[:900].all()  # the north: no first-member block there, the OPR blocks would write
    again = _mosaic(stack, grid, warm, str(tmp_path / "warm.npy"))
    assert np.array_equal(cold, again, equal_nan=True)
    assert [e["layer"] for e in src.mosaic.used_data] == ["Local outline"]


def test_f6_the_survey_rule_guard_is_no_lower_failure(place, tmp_path, monkeypatch):
    """The survey-rule guard (windows.NoSurveyRule: an OPR file read without its survey's record in the process) is a
    fault of the code: the download raises it, never one printed line and the fallback."""
    from sources.readers import windows
    grid = make_grid(GRID, 1.0, ZONE)
    upper, lower = LocalBlocks(_holes(), name="guard"), place.layer()
    stack = st.Stack(upper, lower)
    monkeypatch.setattr(lower.reader, "opr", lambda url: None)
    with pytest.raises(windows.NoSurveyRule):
        src.download_layers([(stack, "terrain")], grid, str(tmp_path / "cache"))
    assert issubclass(windows.NoSurveyRule, RuntimeError)


def test_counts_stored_in_batches(tmp_path, monkeypatch):
    """F2: counts are stored as they are taken, in batches: a stop halfway keeps those of the batches done."""
    folder = tmp_path / "cache" / "usa" / "b"
    folder.mkdir(parents=True)
    paths = []
    for k in range(7):
        path = str(folder / f"{k}.tif")
        _write_tile(path, np.ones((4, 4), np.float32), ZONE, from_origin(0, 4, 1, 1))
        paths.append(path)
    monkeypatch.setattr(cache, "COUNTS_BATCH", 2)
    taken = []

    def take(path):
        if len(taken) == 5:
            raise RuntimeError("stopped")
        taken.append(path)
        return (16, 16)
    with pytest.raises(RuntimeError):
        cache.counts(str(tmp_path / "cache"), paths, take)
    db = sqlite3.connect(str(tmp_path / "cache" / "usa" / "index.sqlite"))
    assert db.execute("SELECT count(*) FROM counts").fetchone() == (4,)
    db.close()


def test_a_row_stops_when_the_first_members_index_is_away(place, tmp_path, monkeypatch):
    """F4 / A4: a download row over a stack stops as today when the first member's index cannot be reached, and its
    listing takes no cover (the lower member is never listed before the first member's download)."""
    from sources.indexes.cached import IndexUnavailable
    grid = make_grid(GRID, 1.0, ZONE)
    upper, lower = LocalBlocks(_holes(), name="awayrow"), place.layer()
    stack = st.Stack(upper, lower)
    ad, area, cache_dir = _row(tmp_path, monkeypatch, stack, grid)

    def away(lat, lon):
        raise IndexUnavailable("away")
    upper.listing.fetch = away
    monkeypatch.setattr(st, "cover", lambda *a, **k: pytest.fail("a cover in the listing"))
    assert ad.run_pass(area, 1) == ad.EXIT_STOPPED
    assert "could not be reached" in ad.read_state(area.state_dir, area.name)["message"]


def test_listed_and_a_stop_before_phase_two(place, tmp_path):
    """listed= keyed by the stack holds phase 1 (the first member not listed again); what on_error raises in phase 1
    skips phase 2 (no OPR request)."""
    grid = make_grid(GRID, 1.0, ZONE)
    upper, lower = LocalBlocks(_holes(), name="listed"), place.layer()
    stack = st.Stack(upper, lower)
    cache_dir = str(tmp_path / "a")
    known = stack.to_download(grid, cache_dir, None)
    calls = upper.listing.calls
    src.download_layers([(stack, "terrain")], grid, cache_dir, listed={id(stack): known})
    assert upper.listing.calls == calls and len(lower.cached_where(grid, None, cache_dir)) == 3

    class Broken(LocalReader):
        def fetch(self, request, path):
            raise RuntimeError("broken")
    bad = LocalBlocks(_holes(), name="listed-bad", reader=Broken)
    before = len(_opr_requests(place.server))

    def stop(layer, tiles, error):
        raise RuntimeError("stop")
    with pytest.raises(RuntimeError, match="stop"):
        src.download_layers([(st.Stack(bad, place.layer()), "terrain")], grid, str(tmp_path / "b"), on_error=stop)
    assert len(_opr_requests(place.server)) == before


def test_prune_tiles_deletes_an_older_key(place, tmp_path):
    """Phase 2's prune: a wanted square's block of an older key is deleted once its new key is cached (a new file of
    the survey there)."""
    grid = make_grid(GRID, 1.0, ZONE)
    upper, lower = LocalBlocks(_holes(), name="prune"), place.layer()
    stack = st.Stack(upper, lower)
    cache_dir = str(tmp_path / "cache")
    _mosaic(stack, grid, cache_dir, str(tmp_path / "first.npy"))
    old = [lower.tile_path(cache_dir, b) for b in lower.cached_where(grid, None, cache_dir)]
    place.add_file("W_UTM", "u1", ZONE, X0 + 995, Y0 + 2005, 0.5, 2020, project="U_2016")  # a second file there
    _forget_answers(cache_dir)
    _mosaic(stack, grid, cache_dir, str(tmp_path / "again.npy"))
    new = [lower.tile_path(cache_dir, b) for b in lower.cached_where(grid, None, cache_dir)]
    assert len(new) == 3 and set(new) != set(old) and not any(os.path.exists(p) for p in set(old) - set(new))


def test_forget_without_the_count_table(tmp_path):
    """cache.forget on an index without the table counts: no error, no table made (every source without a stack)."""
    cache_dir = str(tmp_path / "cache")
    path = os.path.join(cache_dir, "plain", "a.tif")
    _write_tile(path, np.ones((4, 4), np.float32), ZONE, from_origin(0, 4, 1, 1))
    cache.record(cache_dir, path)
    cache.forget(cache_dir, [path])
    db = sqlite3.connect(os.path.join(cache_dir, "plain", "index.sqlite"))
    assert [r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type = 'table'")] == ["files"]
    db.close()


def test_work_bytes_terrain_sources_and_masks_through_a_stack(place, tmp_path):
    """search.work_bytes counts a byte per lower member where gaps are filled; _terrain_sources reads the member masks
    prepare_layer(masks=True) wrote and names the lower member's share."""
    import types
    import search
    grid = make_grid(GRID, 1.0, ZONE)
    upper, lower = LocalBlocks(_holes(), name="ws"), place.layer()
    stack = st.Stack(upper, lower, names=(None, "Lower name"))
    source = types.SimpleNamespace(nmt=stack, name="Upper name", fallback="usgs10m", fallbacks=["usgs10m"],
                                   neighbours=(), sea_fill=None)
    params = types.SimpleNamespace(water="off", fill_gaps="on", slope_file=None)
    plan = types.SimpleNamespace(params=params, source=source, nmpt=None, obstacles=None, grid=grid,
                                 emit=lambda kind, text: None)
    plain = types.SimpleNamespace(**{**vars(plan), "source": types.SimpleNamespace(**{**vars(source),
                                                                                       "nmt": upper})})
    assert search.work_bytes(plan) == search.work_bytes(plain) + 1
    path = str(tmp_path / "nmt.npy")
    _mosaic(stack, grid, str(tmp_path / "cache"), path, masks=True)
    filled = np.zeros((grid.height, grid.width), bool)
    filled[:10] = True
    np.save(tmp_path / "f.npy", filled)
    origins = search._terrain_sources(plan, path, np.ones((grid.height, grid.width), bool), None, [],
                                      [str(tmp_path / "f.npy")], [(types.SimpleNamespace(name="Fallback",
                                                                                         nmt=upper), 10)],
                                      None, None, None)
    names = [(l["role"], l["name"]) for l in origins["layers"]]
    assert names == [("source", "Upper name"), ("source", "Lower name"), ("fallback", "Fallback")]


def test_the_probe_and_the_renewal_over_a_stack(tmp_path):
    """The probe takes a stack by its first member (its note names the members below); renewal.renewing walks the
    members (usa: the 1 m DEM and OPR, both renew)."""
    import types
    from sources import probe, renewal
    _write_tile(str(tmp_path / "x.tif"), np.ones((4, 4), np.float32), ZONE, from_origin(X0, Y0 + 4, 1, 1))
    first = src.FileLayer("A file", str(tmp_path / "x.tif"))
    stack = st.Stack(first, LocalBlocks([], name="pl"))
    row = probe.probe_layer(types.SimpleNamespace(id="s", sample=(39.8, -105.0)), stack, "terrain", str(tmp_path),
                            str(tmp_path), False)
    assert probe.strategy(stack) == "stack" and "the first of a stack of 2" in " ".join(row.notes)
    usa = src.SOURCES["usa"].nmt
    assert renewal.renewing([usa]) == [src.USGS_1M, src.catalogue.usa.USGS_OPR]
    assert renewal.renewing([usa, src.USGS_1M]) == [src.USGS_1M, src.catalogue.usa.USGS_OPR]


def test_the_stacks_layer_surface_by_its_members(place, tmp_path):
    """The Layer surface a stack keeps, each method by the member a tile belongs to: tile_of, tile_path, tile_url,
    download_tile, _download_and_record, source_date, missing, to_download, downloaded, used, keys, reach, name_of,
    tiles."""
    grid = make_grid(GRID, 1.0, ZONE)
    upper, lower = LocalBlocks(_holes(), name="surf"), place.layer()
    stack = st.Stack(upper, lower, names=(None, "Lower name"))
    cache_dir = str(tmp_path / "cache")
    upper._use(cache_dir)  # what its index needs before tiles() (a download's listing gives it)
    assert stack.tiles(grid) == [st.StackTile(0, t) for t in upper.tiles(grid)]
    assert len(stack.missing(grid, cache_dir, None)) == 3 and stack.to_download(grid, cache_dir, None)[1]
    block = upper.tiles(grid)[0]
    tile = st.StackTile(0, block)
    path = stack.tile_path(cache_dir, tile)
    assert stack._download_and_record(tile, cache_dir) > 0 and os.path.exists(path)
    lower.tile_of = lambda p: "t" if p.startswith("usa/3dep-opr/") else None  # its index cannot tell; patched
    assert stack.tile_of("usa/3dep-opr/x.tif") == st.StackTile(1, "t") and stack.tile_of("usa/other/x.tif") is None
    assert stack.tile_url(tile) is None and stack.source_date(tile) == "2020"
    other = upper.tiles(grid)[1]
    assert stack.download_tile(st.StackTile(0, other), str(tmp_path / "x.tif")).received > 0
    stack.downloaded(grid, cache_dir)
    assert stack.used(grid, cache_dir)["layer"] == "Local surf"
    assert stack.keys == () and stack.reach() is None and stack.unavailable() is None
    assert stack.name_of(0, "Source") == "Source" and stack.name_of(1, "Source") == "Lower name"
    assert st.Stack(upper, lower).name_of(1, "Source") == lower.description
    assert stack.floor_of(path) is None and stack.member_of(path) == 0


def test_the_renewal_over_a_stack_asks_the_cached_opr_answers_only(place, tmp_path):
    """The renewal over usa-like stack (renewal.renew walks the members): the OPR member asks again only the answers
    cached under the grid (renews_cached_only, the user's "Only cached answers, as built"), not the others."""
    from sources import renewal
    grid = make_grid(GRID, 1.0, ZONE)
    stack = st.Stack(LocalBlocks(_holes(), name="renew"), place.layer())
    cache_dir = str(tmp_path / "cache")
    place.layer().download(grid, cache_dir, None, "usa_opr")
    import osm
    folder = os.path.join(cache_dir, "usa", "sheet-index", "opr")
    own = f"{osm.tile_name(39.75, -105.0)}.json"  # the grid's own index tile; the others only its blocks' reach
    assert own in os.listdir(folder) and len(os.listdir(folder)) > 1
    from test_opr import _age
    for name in os.listdir(folder):  # checked a day ago: a renewal skips an answer checked since its start
        _age(cache_dir, os.path.join(folder, name), 1)
    before = len(place.server.log)
    renewal.renew([stack], grid, cache_dir, lambda text: None)
    asked = {dict(r.query)["bbox"] for r in place.server.log[before:] if r.path == "/api/v1/products"}
    assert asked == {"-105.0,39.75,-104.75,40.0"}
    cache.forget(cache_dir, [os.path.join(folder, own)])  # not cached: not asked again
    before = len(place.server.log)
    renewal.renew([stack], grid, cache_dir, lambda text: None)
    assert not [r for r in place.server.log[before:] if r.path == "/api/v1/products"]


def test_the_country_tile_plan_fails_and_a_search_goes_on(place, tmp_path, capsys):
    """search._download_layers with Plan.lower_fails (the country layer's tile) raises when the OPR it wants cannot
    be read; the same plan without it (a search) goes on with its one line."""
    import types
    import search
    from http_server import Answer
    place.server.routes.insert(0, ("/api/v1/products", lambda request: Answer(500, b"down", {})))
    grid = make_grid(GRID, 1.0, ZONE)
    stack = st.Stack(LocalBlocks(_holes(), name="planned"), place.layer())
    for fails, cache_dir in ((True, str(tmp_path / "a")), (False, str(tmp_path / "b"))):
        plan = types.SimpleNamespace(layers=[stack], grid=grid, paths=types.SimpleNamespace(cache=cache_dir),
                                     params=types.SimpleNamespace(update=None, water="off", fill_gaps="off"),
                                     source=types.SimpleNamespace(fallback=None, neighbours=()), lower_fails=fails)
        if fails:
            with pytest.raises(src.layer.LowerNotRead):
                search._download_layers(plan)
        else:
            search._download_layers(plan)
            assert capsys.readouterr().out.count("Test OPR could not be read (") == 1


def test_f5_bites_without_the_rule(place, tmp_path, monkeypatch):
    """The F5 test's case with A5's rule taken away (every cached OPR block placed, as the core review's r7 did): the
    warm mosaic is no longer the cold one, so the test above tests the rule."""
    from shapely.geometry import box
    grid = make_grid(GRID, 1.0, ZONE)
    grid.area_shape = box(X0 + 50, Y0 + 50, X0 + 1950, Y0 + 900)
    upper, lower = LocalBlocks(_complete(), name="outline2", offset=0.0), place.layer()
    stack = st.Stack(upper, lower)
    cold = _mosaic(stack, grid, str(tmp_path / "cold"), str(tmp_path / "cold.npy"))
    warm = str(tmp_path / "warm")
    place.layer().download(make_grid(GRID, 1.0, ZONE), warm, None, "usa_opr")
    monkeypatch.setattr(st.Stack, "lower_files", lambda self, k, g, c: [
        self.members[k].tile_path(c, b) for b in self.members[k].cached_where(g, None, c)])
    again = _mosaic(stack, grid, warm, str(tmp_path / "warm.npy"))
    assert not np.array_equal(cold, again, equal_nan=True)


# Fix round 1 (the code review's C1, C2, C3; 2026-11-29)

def _opr_files(server):
    return [r.path for r in server.log if "/OPR/" in r.path]


def _withdrawn(cache_dir, name):
    """The first member's block (501, 4401) cached full, then withdrawn by its index (the answer renewed without it:
    prune never deletes it, its block not being listed): a LocalBlocks of _holes() over that folder."""
    grid = make_grid(GRID, 1.0, ZONE)
    LocalBlocks(_holes() + [_item(501, 4401, "full")], name=name).download(grid, cache_dir, None, "terrain")
    answers = os.path.join(cache_dir, "usa", "sheet-index", name)
    for entry in os.listdir(answers):
        os.remove(os.path.join(answers, entry))
    return LocalBlocks(_holes(), name=name)


def test_c1_the_delete_takes_the_first_members_listing(place, tmp_path):
    """C1: a cached full block of the first member its index no longer lists covers nothing for the delete (the
    mosaic's cover takes the listing): the OPR block a search placed there stays, and the next search reads no
    file."""
    grid = make_grid(GRID, 1.0, ZONE)
    cache_dir = str(tmp_path / "cache")
    upper, lower = _withdrawn(cache_dir, "pp"), place.layer()
    stack = st.Stack(upper, lower)
    first = _mosaic(stack, grid, cache_dir, str(tmp_path / "a.npy"))
    assert any("_501_4401_" in os.path.basename(p) for p in stack.lower_files(1, grid, cache_dir))
    assert st.delete_covered(stack, grid, cache_dir) == 0
    reads = len(_opr_files(place.server))
    second = _mosaic(stack, grid, cache_dir, str(tmp_path / "b.npy"))
    assert len(_opr_files(place.server)) == reads and np.array_equal(first, second, equal_nan=True)


def test_c1_a_rows_second_pass_fetches_nothing(place, tmp_path, monkeypatch):
    """C1 in a download row: the pass's delete keeps the OPR block under the withdrawn first-member block, so the
    second pass reads no OPR file."""
    import types
    grid = make_grid(GRID, 1.0, ZONE)
    ad, area, cache_dir = _row(tmp_path, monkeypatch, None, grid)
    stack = st.Stack(_withdrawn(cache_dir, "pr"), place.layer())
    monkeypatch.setattr(ad, "plan_of", lambda _: types.SimpleNamespace(
        layers=[stack], grid=grid, paths=types.SimpleNamespace(cache=cache_dir)))
    assert ad.run_pass(area, 1) == ad.EXIT_DONE
    reads = len(_opr_files(place.server))
    assert reads > 0
    assert ad.run_pass(area, 2) == ad.EXIT_DONE
    assert len(_opr_files(place.server)) == reads


def test_c2_a_rows_lower_blocks_failing_never_stop_the_pass(place, tmp_path, monkeypatch, capsys):
    """C2: OPR's answers read but every block fails, more than FAILURES_IN_A_ROW of them (2 here, 3 blocks): the pass
    tries them all, prints its NOT READ line, runs the delete and ends EXIT_FAILED
    with the blocks in .failed.json; the first member's failures still stop it (test_a_row_stops_when...)."""
    import types
    grid = make_grid(GRID, 1.0, ZONE)
    ad, area, cache_dir = _row(tmp_path, monkeypatch, None, grid)
    upper, lower = LocalBlocks(_holes(), name="inrow"), place.layer()
    stack = st.Stack(upper, lower)
    monkeypatch.setattr(ad, "plan_of", lambda _: types.SimpleNamespace(
        layers=[stack], grid=grid, paths=types.SimpleNamespace(cache=cache_dir)))
    monkeypatch.setattr(ad, "FAILURES_IN_A_ROW", 2)
    place.layer().download(grid, cache_dir, None, "usa_opr")  # (500, 4400) too: deleted at the pass's end
    for block in lower.cached_where(grid, None, cache_dir):
        if (block.i, block.j) != (500, 4400):
            cache.forget(cache_dir, [lower.tile_path(cache_dir, block)])
    tried = []

    def unreadable(tile, *args, **kwargs):
        tried.append(tile)
        raise RuntimeError("Could not read OPR file u0 completely: a read cut short (simulated)")
    monkeypatch.setattr(lower, "_download_and_record", unreadable)
    assert ad.run_pass(area, 1) == ad.EXIT_FAILED
    out = capsys.readouterr().out
    state = ad.read_state(area.state_dir, area.name)
    assert len(tried) == 3 and "NOT READ Test OPR: " in out and state["message"].startswith("Test OPR could not be read: ")
    assert "Test OPR: deleted 1 cached block that the Local inrow now covers" in out
    with open(area.file(".failed.json"), encoding="utf-8") as f:
        assert len(json.load(f)) == 3


def test_c3_a_neighbours_stack_fails_a_country_tile(place, tmp_path, capsys):
    """C3: a border gap filled from a neighbour whose terrain is a stack (usa's, at a Canadian or Mexican tile), its
    OPR index answering HTTP 500: with on_lower=lower_not_read (search.Plan.lower_fails, a country tile) the fill
    raises LowerNotRead, never swallowed as a neighbour that failed; without it (a search) one line and the fill goes
    on, in strips too."""
    from http_server import Answer
    place.server.routes.insert(0, ("/api/v1/products", lambda request: Answer(500, b"down", {})))
    grid = make_grid(GRID, 1.0, ZONE)
    upper, lower = LocalBlocks(_holes(), name="nbx", offset=0.0), place.layer()
    neighbour = src.Source(id="nbr", name="Neighbour", description="nbr", nmt=st.Stack(upper, lower),
                           credits=(upper.credit,), offline=(("xx", (39.0, 40.5, -106.0, -104.0)),))

    def gap(name):
        elevation = np.full((grid.height, grid.width), np.nan, np.float32)
        elevation[:, 1500:] = _truth(grid)[:, 1500:]
        path = str(tmp_path / f"{name}.npy")
        np.save(path, elevation)
        return path
    for rows in (None, 500):
        with pytest.raises(src.layer.LowerNotRead, match="Test OPR could not be read"):
            src.filling.fill_from_neighbours(gap(f"a{rows}"), None, grid, [neighbour], str(tmp_path / f"a{rows}"),
                                             str(tmp_path / f"joined{rows}.npy"), rows=rows,
                                             on_lower=src.layer.lower_not_read)
    capsys.readouterr()
    _, counts = src.filling.fill_from_neighbours(gap("b"), None, grid, [neighbour], str(tmp_path / "b"),
                                                 str(tmp_path / "joined.npy"))
    assert counts[0][1] > 0 and capsys.readouterr().out.count("Test OPR could not be read (") == 1


def test_c1_nothing_deleted_where_the_first_members_answers_are_not_cached(place, tmp_path):
    """C1: where the first member's answers cannot be read (not cached), nothing is deleted under them, though its
    full block is cached; with its answer there, the block under it goes (the delete's test above)."""
    grid = make_grid(GRID, 1.0, ZONE)
    cache_dir = str(tmp_path / "cache")
    upper, lower = LocalBlocks(_holes(), name="blind"), place.layer()
    stack = st.Stack(upper, lower)
    place.layer().download(grid, cache_dir, None, "usa_opr")  # all four OPR blocks
    _mosaic(stack, grid, cache_dir, str(tmp_path / "m.npy"))
    answers = os.path.join(cache_dir, "usa", "sheet-index", "blind")
    kept = {name: open(os.path.join(answers, name), "rb").read() for name in os.listdir(answers)}
    for name in kept:
        os.remove(os.path.join(answers, name))
    assert st.delete_covered(stack, grid, cache_dir) == 0
    assert len(lower.cached_where(grid, None, cache_dir)) == 4
    for name, data in kept.items():
        open(os.path.join(answers, name), "wb").write(data)
    assert st.delete_covered(stack, grid, cache_dir) == 1


def test_m3_the_cover_holds_on_squares_whose_answers_fail(place, tmp_path):
    """The code review's M3: on a day OPR's answers cannot be read, a square's cached blocks are used only where the
    cover wants them: the block a usa_opr search cached under the full first-member block is not placed."""
    from http_server import Answer
    grid = make_grid(GRID, 1.0, ZONE)
    cache_dir = str(tmp_path / "cache")
    upper, lower = LocalBlocks(_holes(), name="m3"), place.layer()
    stack = st.Stack(upper, lower)
    place.layer().download(grid, cache_dir, None, "usa_opr")  # (500, 4400) too, which nobody wants
    _forget_answers(cache_dir)
    place.server.routes.insert(0, ("/api/v1/products", lambda request: Answer(500, b"down", {})))
    _mosaic(stack, grid, cache_dir, str(tmp_path / "m.npy"))
    placed = sorted(os.path.basename(p).split("_")[1:3] for p in stack.lower_files(1, grid, cache_dir))
    assert placed == [["500", "4401"], ["501", "4400"], ["501", "4401"]]


# Fix round 1: the branches the code review found without a test (its section 2)

def test_header_box_of_a_cached_file(tmp_path):
    """stack._header_box: a cached file's box from its own header (a member that cannot tell a tile's box); None for a
    file that cannot be read."""
    path = str(tmp_path / "a.tif")
    _write_tile(path, np.ones((4, 4), np.float32), ZONE, from_origin(X0, Y0 + 4, 1, 1))
    assert st._header_box(path) == (ZONE, X0, Y0, X0 + 4, Y0 + 4)
    (tmp_path / "b.tif").write_bytes(b"not a tiff")
    assert st._header_box(str(tmp_path / "b.tif")) is None


def test_the_kept_listings_evict_the_oldest(place, tmp_path, monkeypatch):
    """Stack.lower_part keeps PARTS_KEPT listings (the mosaics after their downloads take them): the oldest goes first,
    lower_tiles of an evicted grid lists again (the same blocks), of a kept one not."""
    monkeypatch.setattr(st, "PARTS_KEPT", 2)
    stack = st.Stack(LocalBlocks(_holes(), name="kept"), place.layer())
    cache_dir = str(tmp_path / "cache")
    grids = [make_grid((X0 + 50 + d, Y0 + 50, X0 + 1950 + d, Y0 + 1950), 1.0, ZONE) for d in (0, 10, 20)]
    src.download_layers([(stack, "terrain")], grids[0], cache_dir)
    first = stack.lower_tiles(1, grids[0], cache_dir)
    assert len(first) == 3
    for grid in grids[1:]:
        stack.lower_part(1, grid, cache_dir)
    assert list(stack._parts) == [stack._part_key(1, g, cache_dir) for g in grids[1:]]
    calls = []
    real = stack.members[1].tiles_where
    monkeypatch.setattr(stack.members[1], "tiles_where", lambda *a, **k: calls.append(1) or real(*a, **k))
    assert stack.lower_tiles(1, grids[2], cache_dir) and calls == []
    assert stack.lower_tiles(1, grids[0], cache_dir) == first and calls == [1]


def _covered_cache(place, tmp_path, name):
    """All four OPR blocks cached (a usa_opr search), then a stack's mosaic, and every first-member answer of the
    folder's grid cached: (stack, grid, cache_dir), the OPR block (500, 4400) under the full first-member block."""
    from sources.indexes.cached import index_tiles
    grid = make_grid(GRID, 1.0, ZONE)
    cache_dir = str(tmp_path / "cache")
    stack = st.Stack(LocalBlocks(_holes(), name=name), place.layer())
    place.layer().download(grid, cache_dir, None, "usa_opr")
    _mosaic(stack, grid, cache_dir, str(tmp_path / "m.npy"))
    for lat, lon in index_tiles(make_grid((X0, Y0, X0 + 10000, Y0 + 10000), 1000.0, ZONE)):
        stack.members[0].index.answers(cache_dir, lat, lon)
    return stack, grid, cache_dir


def test_the_delete_everywhere_within_a_box(place, tmp_path):
    """delete_covered_everywhere's bbox (`cache update --bbox`): the folders meeting it only."""
    stack, grid, cache_dir = _covered_cache(place, tmp_path, "bbox")
    assert st.delete_covered_everywhere(stack, cache_dir, (-104.0, 41.0, -103.0, 42.0)) == 0
    assert len(stack.members[1].cached_where(grid, None, cache_dir)) == 4
    assert st.delete_covered_everywhere(stack, cache_dir, (-105.1, 39.6, -104.9, 39.9)) == 1


def test_the_renewal_step_of_country_run_deletes(place, tmp_path, monkeypatch):
    """country._renew (a cube's first start): after the renewal, the stack's covered lower blocks are deleted and
    said."""
    import types
    import country
    from sources import renewal
    stack, grid, cache_dir = _covered_cache(place, tmp_path, "ren")
    monkeypatch.setattr(renewal, "renew", lambda layers, g, c, say, asked: renewal.Renewal())
    monkeypatch.setattr(country, "_fallback_layers", lambda c: [])
    monkeypatch.setattr(country, "_write_json", lambda path, state: None)
    said = []
    plans = {"S": types.SimpleNamespace(layers=[stack], grid=grid, paths=types.SimpleNamespace(cache=cache_dir))}
    country._renew(None, plans, str(tmp_path), {}, said.append)
    assert "Test OPR: deleted 1 cached block that the Local ren now covers" in said
    assert len(stack.members[1].cached_where(grid, None, cache_dir)) == 3


def test_prefetch_bytes_counts_a_stacks_parts(place, tmp_path):
    """country.prefetch_bytes over a stack: its first member's missing tiles by their share and each lower member's
    known part (stack.AtLeast.parts), asking OPR nothing."""
    import country
    grid = make_grid(GRID, 1.0, ZONE)
    cache_dir = str(tmp_path / "cache")
    upper, lower = LocalBlocks(_holes(), name="pre"), place.layer()
    stack = st.Stack(upper, lower)
    src.download_layers([(stack, "terrain")], grid, cache_dir)
    blocks = [lower.tile_path(cache_dir, b) for b in lower.cached_where(grid, None, cache_dir)]
    cache.forget(cache_dir, blocks + [upper.tile_path(cache_dir, b) for b in upper.tiles(grid) if b.i == 501])
    asked = len(_opr_requests(place.server))
    estimate = stack.estimate(grid, cache_dir, None)
    first, lower_part = estimate.parts[0][3], estimate.parts[1][3]
    assert first > 0 and lower_part > 0
    assert country.prefetch_bytes([(1.0, [(stack, "terrain")], grid)], cache_dir) == int(first * 1e6 + lower_part * 1e6)
    assert len(_opr_requests(place.server)) == asked


def test_group_m_takes_a_stacks_first_member(tmp_path, monkeypatch):
    """area_download._group_m: a stack's first member decides (its lower members are read block by block)."""
    import types
    import country
    grid = make_grid(GRID, 1.0, ZONE)
    ad, area, _ = _row(tmp_path, monkeypatch, None, grid)
    first = LocalBlocks(_holes(), name="gm", reader=GroupReader)
    lower = LocalBlocks(_complete(), name="gm-low", reader=GroupReader)
    lower.native_res = 0.5
    assert first.groups and lower.groups
    assert ad._group_m(area, types.SimpleNamespace(layers=[st.Stack(first, lower)])) == country.PREFETCH_GROUP_M
    assert ad._group_m(area, types.SimpleNamespace(layers=[lower])) == country.PREFETCH_GROUP_M * 0.5


def test_cache_updates_lists_walk_a_stacks_members():
    """update's lists (_live_layers, _sheet_layers, _layers_with_folders) hold usa's members, never the stack."""
    import update
    members = (src.USGS_1M, src.catalogue.usa.USGS_OPR)
    for listed in (update._sheet_layers(), update._layers_with_folders()):
        assert all(any(layer is m for layer in listed) for m in members)
    for listed in (update._live_layers(), update._sheet_layers(), update._layers_with_folders()):
        assert not any(isinstance(layer, src.Stack) for layer in listed)


def test_check_source_over_a_stack(place, tmp_path):
    """tools/check_source.py over a stack: its tiles by member (_tiles, StackTiles), their states through the member
    (_state, _unwrap), the cached ones and the check of tiles without data."""
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools"))
    import check_source
    grid = make_grid(GRID, 1.0, ZONE)
    cache_dir = str(tmp_path / "cache")
    stack = st.Stack(LocalBlocks(_holes(), name="chk"), place.layer())
    _mosaic(stack, grid, cache_dir, str(tmp_path / "m.npy"))
    tiles = check_source._tiles(stack, grid, cache_dir)
    assert sorted(t.member for t in tiles) == [0, 0, 0, 1, 1, 1]
    assert check_source._unwrap(stack, tiles[-1])[0] is stack.members[1]
    assert len(check_source._cached_tiles(stack, grid, cache_dir)) == 5
    assert check_source.check_missing(stack, grid, cache_dir)["text"].startswith("1 of 6 tiles without data")


def test_prepare_data_writes_member_masks_only_for_a_runs_terrain_sources(monkeypatch):
    """search.prepare_data asks prepare_layer for a stack's member masks only where the run's terrain sources are
    counted (gaps filled, shore "segments"), never for a country tile or a profile (shore "none")."""
    import types
    import search

    class Seen(Exception):
        pass
    asked = []

    def prepare(*args, masks=False, **kwargs):
        asked.append(masks)
        raise Seen()
    monkeypatch.setattr(search, "_download_layers", lambda plan: None)
    monkeypatch.setattr(src, "prepare_layer", prepare)
    for fill_gaps, shore, masks in (("on", "segments", True), ("on", "none", False), ("off", "segments", False)):
        plan = types.SimpleNamespace(
            params=types.SimpleNamespace(update=None, water="off", fill_gaps=fill_gaps), grid=make_grid(GRID, 1.0, ZONE),
            source=types.SimpleNamespace(name="S", nmt=None, fallback="usgs10m", neighbours=()), tile_label="",
            paths=types.SimpleNamespace(cache="c", work="w"), emit=lambda kind, text: None)
        asked.clear()
        with pytest.raises(Seen):
            search.prepare_data(plan, shore=shore)
        assert asked == [masks]


def test_only_the_stacks_upper_members_are_counted():
    """The catalogue's counted layers (the count table, A1) are the stacks' upper members only: the 1 m DEM of the
    stack usa's and alaska's terrain share (one object since wave B-3)."""
    counted = {id(m): m for s in src.SOURCES.values() for layer in (s.nmt, s.nmpt) if layer is not None
               for m in st.members_of(layer) if m.counted}
    uppers = {id(m): m for s in src.SOURCES.values() if isinstance(s.nmt, st.Stack) for m in s.nmt.members[:-1]}
    assert set(counted) == set(uppers) == {id(src.USGS_1M)}
    assert src.SOURCES["alaska"].nmt is src.SOURCES["usa"].nmt


# Fix round 2: the texts (user-inputs.md sections 51 and 52; the design review of wave B-2)

def _cove_masks(tmp_path, own_rows):
    """A 100 x 100 terrain at nmt.npy, its lower member's mask beside it (nmt.member1.npy: rows own_rows to 48) and a
    fallback's filled rows 48 to 100 (f.npy): the cove's shape when own_rows is 0 (0 / 0.48 / 0.52)."""
    np.save(tmp_path / "nmt.npy", np.full((100, 100), 50.0, np.float32))
    member = np.zeros((100, 100), bool)
    member[own_rows:48] = True
    np.save(src.mosaic.member_mask_path(str(tmp_path / "nmt.npy"), 1), member)
    filled = np.zeros((100, 100), bool)
    filled[48:] = True
    np.save(tmp_path / "f.npy", filled)
    return str(tmp_path / "nmt.npy"), str(tmp_path / "f.npy")


def test_r2_the_record_leaves_out_a_first_member_that_gave_no_land(tmp_path):
    """Section 51, answer 1 (the design review's F1, B): the first member's entry goes when its share is 0 and a lower
    member gave land, the fallback's regions still pointing at its entry; with a share above 0 it stays first (the
    test above: 0.7 / 0.2 / 0.1); with no lower land the record is as without a stack (the test above)."""
    grid = make_grid((X0, Y0, X0 + 100, Y0 + 100), 1.0, ZONE)
    path, filled = _cove_masks(tmp_path, 0)
    origins = src.filling.terrain_origins(path, np.ones((100, 100), bool), grid, ("Source", 1.0), None, [], [filled],
                                          [("Fallback", 10.0)], members=[("Lower", 1.0, src.mosaic.member_mask_path(
                                              path, 1))])
    assert [(l["role"], l["name"], l["share"]) for l in origins["layers"]] == [
        ("source", "Lower", 0.48), ("fallback", "Fallback", 0.52)]
    assert origins["regions"] and all(origins["layers"][r["layer"]]["name"] == "Fallback" for r in origins["regions"])


def _stack_source(name="Upper name"):
    import types
    stack = st.Stack(LocalBlocks(_holes(), name="r2"), LocalBlocks(_complete(), name="r2-low", offset=0.0),
                     names=(None, "Lower name"))
    return types.SimpleNamespace(name=name, nmt=stack, sea_fill=None)


def test_r2_the_terrain_line_and_the_warning_of_a_stack(tmp_path):
    """The terrain line holds no "0.0%" entry (its values joined by ", " as on main); the warning names the members
    that could have given the land; the cove (nothing from the first member) and both members with land."""
    import types
    import search
    from messages import Note
    grid = make_grid((X0, Y0, X0 + 100, Y0 + 100), 1.0, ZONE)
    fallback = types.SimpleNamespace(name="Fallback 10 m", nmt=types.SimpleNamespace(native_res=10.0))
    for own_rows, line in ((0, "48.0% Lower name, 52.0% Fallback 10 m"),
                           (20, "20.0% Upper name, 28.0% Lower name, 52.0% Fallback 10 m")):
        folder = tmp_path / str(own_rows)
        folder.mkdir()
        path, filled = _cove_masks(folder, own_rows)
        events = []
        plan = types.SimpleNamespace(source=_stack_source(), grid=grid, emit=lambda kind, text: events.append((kind, text)))
        search._terrain_sources(plan, path, np.ones((100, 100), bool), None, [], [filled], [(fallback, 5200)],
                                None, None, None)
        assert ("info", f"Terrain of the search area's land: {line}") in events
        notes = [text for kind, text in events if kind == "warning"]
        assert str(notes[0]).split("\n")[0] == (
            "52% of the land in the search area has no Upper name or Lower name data; its heights come from Fallback "
            "10 m, which is coarser.")
        assert isinstance(notes[0], Note) and notes[0].params["source"] == "Upper name or Lower name"


def test_r2_the_refusals_say_at_least(tmp_path):
    """Section 51, answer 2 (F2): with Estimate.at_least the download limit's refusal and the daily limit's take their
    twin texts; without it every text is main's."""
    import types
    import jobs as jobs_module
    import search
    plan = types.SimpleNamespace(limits=types.SimpleNamespace(download_mb_max=300))
    for at_least, code, line, web in (
            (True, "download_too_large_at_least", "At least 400 MB to download, at most 300 MB on this site: ",
             "The search needs at least 400 MB of data, limit 300 MB. Use a smaller area, a larger Grid size, or set "
             "Trees and buildings to Do not check."),
            (False, "download_too_large", "About 400 MB to download, at most 300 MB on this site: ",
             "The search needs about 400 MB of data, limit 300 MB. Use a smaller area, a larger Grid size, or set "
             "Trees and buildings to Do not check.")):
        with pytest.raises(search.SearchError) as refused:
            search.check_estimate(plan, search.Estimate(400.0, 0.1, at_least=at_least))
        assert refused.value.code == code and str(refused.value).startswith(line) and refused.value.web_text() == web
    store = jobs_module.Jobs(str(tmp_path))
    for at_least, code, web in (
            (True, "quota_use_download_mb_at_least", "This search needs at least 400 MB of data: you used 0 of 300 MB "
                                                     "in the last 24 hours. Try again later or use a smaller area."),
            (False, "quota_use_download_mb", "This search needs about 400 MB of data: you used 0 of 300 MB in the "
                                             "last 24 hours. Try again later or use a smaller area.")):
        with pytest.raises(jobs_module.QuotaExceeded) as refused:
            store.use(1, "download_mb", 400.0, 300, at_least=at_least)
        assert refused.value.code == code and refused.value.web_text() == web
    with pytest.raises(jobs_module.QuotaExceeded) as refused:
        store.use(1, "km2", 40.0, 30, at_least=True)  # no twin for another kind
    assert refused.value.code == "quota_use_km2"


def test_r2_the_web_process_imports_no_search_and_no_numba():
    import subprocess
    code = "import sys; import web; print(sorted(m for m in ('search', 'numba') if m in sys.modules))"
    out = subprocess.run([sys.executable, "-c", code], cwd=os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                         capture_output=True, text=True, timeout=300)
    assert out.stdout.strip().splitlines()[-1] == "[]", out.stderr[-500:]


def test_r2_the_estimate_lines_of_a_stack(monkeypatch):
    """Section 53 (D4): nothing of the lower member's part counted: "not known before the download"; something known:
    its count and "at least"; an area's reason "(at least K min)" beside "at least N MB" (F3b), "(~K min)" else."""
    import types
    import search
    import area as ar
    from shapely.geometry import box
    messages = []
    plan = types.SimpleNamespace(
        params=types.SimpleNamespace(update=None, water="off", coastline="world", slope_file=None, fill_gaps="off"),
        layers=[src.USGS_1M], grid=make_grid(GRID, 1.0, ZONE), paths=types.SimpleNamespace(cache="c", work="w"),
        emit=lambda kind, text: messages.append(text), area=ar.Polygon(box(-105.0, 39.75, -104.98, 39.77)),
        tiles=None, access_on=False, nmpt=None, obstacles=None,
        source=types.SimpleNamespace(name="USGS 3DEP (1 m DEM)", fallbacks=[], neighbours=(), fallback=None))
    first = ("3DEP 1 m DEM (terrain)", 4, 4, 8.0, False)
    for lower, line, minutes in (
            (("3DEP source DEMs, OPR (terrain)", 0, 0, 0.0, True),
             "3DEP source DEMs, OPR (terrain): not known before the download", "(at least "),
            (("3DEP source DEMs, OPR (terrain)", 3, 2, 4.0, True),
             "3DEP source DEMs, OPR (terrain): 3 tiles, 2 to download (at least 4 MB)", "(at least "),
            (("3DEP source DEMs, OPR (terrain)", 3, 2, 4.0, False),
             "3DEP source DEMs, OPR (terrain): 3 tiles, 2 to download (~4 MB)", "(~")):
        answer = st.AtLeast((7, 6, 12.0), lower[4], [first, lower])
        monkeypatch.setattr(src.layer, "estimate_layers", lambda *a, answer=answer, **k: [answer])
        messages.clear()
        estimate = search.estimate_search(plan)
        assert messages[:2] == ["3DEP 1 m DEM (terrain): 4 tiles, 4 to download (~8 MB)", line]
        assert estimate.at_least == lower[4] and minutes in estimate.reasons[0].split("MB to download ")[1]


def test_r2_the_data_line_names_the_members_that_gave_pixels(tmp_path):
    """Section 52, answer 4: "Elevation data: X% of the search area from ..." names the stack's members that gave the
    mosaic pixels, by their terrain-line names joined by " and "; none, or a source without a stack: its name."""
    import types
    import search
    source = _stack_source()
    cache_dir = str(tmp_path / "cache")
    cases = (((X0 + 50, Y0 + 50, X0 + 950, Y0 + 950), "Upper name"),                # the full first-member block only
             ((X0 + 50, Y0 + 1050, X0 + 950, Y0 + 1950), "Lower name"),            # the first member's missing block
             (GRID, "Upper name and Lower name"),
             ((X0 + 5050, Y0 + 5050, X0 + 5950, Y0 + 5950), "Upper name"))         # no data: the source's name
    for k, (bounds, named) in enumerate(cases):
        grid = make_grid(bounds, 1.0, ZONE)
        path = str(tmp_path / f"nmt{k}.npy")
        src.prepare_layer(source.nmt, grid, cache_dir, path, "terrain")
        assert search.data_names(source, path) == named, bounds
    assert src.mosaic.members_wrote[str(tmp_path / "nmt3.npy")] == ()
    plain = types.SimpleNamespace(name="Plain", nmt=source.nmt.members[0])
    assert search.data_names(plain, str(tmp_path / "nmt2.npy")) == "Plain"


def test_r2_the_corrected_lines():
    """Section 51, answer 4: the design review's items 7 and 8 (plurals by the count) and item 9 (usa's
    description)."""
    stack = st.Stack(LocalBlocks(_holes(), name="txt"), LocalBlocks(_complete(), name="txt-low", offset=0.0))
    assert st.deleted_text(stack, 12) == "Local txt-low: deleted 12 cached blocks that the Local txt now covers"
    assert st.deleted_text(stack, 1) == "Local txt-low: deleted 1 cached block that the Local txt now covers"
    assert src.SOURCES["usa"].description == (
        "USGS 3DEP (USA with Hawaii, Puerto Rico, US Virgin Islands): 1 m lidar DEM, newest survey first, in its holes "
        "the lidar surveys' own DEMs (OPR) of 1 m or finer; NAD83 / UTM, NAVD88; gaps from the 1/3 arc-second DEM")


def test_r2_the_corrected_sentences_whole(place, tmp_path, monkeypatch, capsys):
    """The design review's items 2 to 6 and 8 as printed, whole: "1 tile (...)", a search's and a tile's "could not be
    read (...)", the row's NOT READ line, its state message and label, the retry's line for one and for several."""
    import types
    import country
    member = types.SimpleNamespace(description="3DEP source DEMs, OPR (terrain)")
    src.layer._say_not_read(member, ["TNM API: 504", "a block"])
    assert capsys.readouterr().out == (
        "3DEP source DEMs, OPR (terrain) could not be read (TNM API: 504 (and 1 more)): its blocks already downloaded "
        "are used; the rest of its holes come from the coarser data.\n")
    with pytest.raises(src.layer.LowerNotRead) as failed:
        src.layer.lower_not_read(member, ["TNM API: 504"])
    assert str(failed.value) == ("3DEP source DEMs, OPR (terrain) could not be read (TNM API: 504): the tile fails; a "
                                 "later `country run --retry-failed` counts it again.")
    grid = make_grid(GRID, 1.0, ZONE)
    ad, area, cache_dir = _row(tmp_path, monkeypatch, None, grid)
    failures = ad.Failures(cache_dir)
    failures.not_read(member, ["TNM API: 504"])
    assert capsys.readouterr().out == "NOT READ 3DEP source DEMs, OPR (terrain): TNM API: 504\n"
    reporter = ad.Reporter(area, 1, [], failures)
    reporter.lower_listed(member, ["a", "b"], 1)
    assert reporter.state["layers"][-1]["label"] == "terrain (3DEP source DEMs, OPR)"
    assert country.retry_text(1, ["S"]) == "--retry-failed: 1 failed tile of S is pending again"
    assert country.retry_text(3, ["S", "M"]) == "--retry-failed: 3 failed tiles of S, M are pending again"
    one = make_grid((X0 + 1100, Y0 + 1100, X0 + 1900, Y0 + 1900), 1.0, ZONE)  # one wanted square: (501, 4401)
    src.download_layers([(st.Stack(LocalBlocks(_holes(), name="one"), place.layer()), "terrain")], one,
                        str(tmp_path / "one"))
    assert "Test OPR: 1 tile (0 cached, 1 to download)\n" in capsys.readouterr().out


# Fix round 3 (the second code review)

def test_r3_the_first_entry_goes_when_its_share_rounds_to_0(tmp_path):
    """D3: the first member's entry is left out when its stored share rounds to 0 at the record's four decimals (1 px
    of 100,000 land px) and a lower member gave land; a share that rounds above 0 (10 px: 0.0001) keeps it first."""
    grid = make_grid((X0, Y0, X0 + 1000, Y0 + 100), 1.0, ZONE)
    np.save(tmp_path / "z.npy", np.full((100, 1000), 50.0, np.float32))
    filled = np.zeros((100, 1000), bool)
    filled[50:] = True
    np.save(tmp_path / "f.npy", filled)
    for own, kept in ((1, False), (10, True)):
        member = np.zeros((100, 1000), bool)
        member[:50] = True
        member[0, :own] = False  # the first member's own pixels
        path = str(tmp_path / f"m{own}.npy")
        np.save(path, member)
        origins = src.filling.terrain_origins(str(tmp_path / "z.npy"), np.ones((100, 1000), bool), grid,
                                              ("Source", 1.0), None, [], [str(tmp_path / "f.npy")],
                                              [("Fallback", 10.0)], members=[("Lower", 1.0, path)])
        names = [(l["name"], l["share"]) for l in origins["layers"]]
        if kept:
            assert names[0] == ("Source", 0.0001) and [n for n, _ in names] == ["Source", "Lower", "Fallback"]
        else:
            assert [n for n, _ in names] == ["Lower", "Fallback"]


# Fix round 4: the tiles without data, per member

def test_r4_the_tiles_without_data_per_member(tmp_path, capsys):
    """The line "N of M tiles without data" of a stack's mosaic, per member under its own description with its own
    tiles (the cove printed the 1 m DEM's name for OPR's): the first member only, the lower only, both, none."""
    grid = make_grid(GRID, 1.0, ZONE)
    strip = [_item(500, 4400, "full"), _item(501, 4400, "strip"), _item(500, 4401, "full"), _item(501, 4401, "full")]
    lower_none = [_item(i, j, "none" if (i, j) in ((501, 4400), (501, 4401)) else "full")
                  for i in (500, 501) for j in (4400, 4401)]
    cases = (("first", _holes(), _complete(), ["Local first: 1 of 3 tiles without data (the service has none there)"]),
             ("lower", strip, lower_none, ["Local lower-low: 1 of 1 tiles without data (the service has none there)"]),
             ("both", _holes(), lower_none, ["Local both: 1 of 3 tiles without data (the service has none there)",
                                             "Local both-low: 2 of 3 tiles without data (the service has none there)"]),
             ("none", _complete(), lower_none, []))
    for name, upper, lower, lines in cases:
        stack = st.Stack(LocalBlocks(upper, name=name), LocalBlocks(lower, name=f"{name}-low", offset=0.0))
        capsys.readouterr()
        _mosaic(stack, grid, str(tmp_path / name), str(tmp_path / f"{name}.npy"))
        printed = [l for l in capsys.readouterr().out.splitlines() if "tiles without data" in l]
        assert printed == lines, name
