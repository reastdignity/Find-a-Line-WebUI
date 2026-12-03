"""The window reader's slack (windows.PIXEL_SLACK, Windows(pixel_slack=), FileBlocks(pixel_slack=)): how far a file's
pixels may lie off a block's and the block still be copied from the file's own pixels. Offline against
tests/http_server.py: the default changes nothing (0.01 px, the calls of before, the OPR path), and a layer's slack
holds at each call site (a block read serially and through GDAL's own reads, a group, the ranged path, the probe's
window): a file 0.03 px off is copied pixel for pixel with the slack and resampled without it, a file beyond the
slack is resampled as before."""

import os
import sys
from types import SimpleNamespace

import numpy as np
import pytest
import rasterio as rio
import rasterio.cache
from affine import Affine
from rasterio.transform import from_origin

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import grid as gd  # noqa: E402
from sources import probe  # noqa: E402
from sources.layers.fileblocks import FileBlocks  # noqa: E402
from sources.readers import windows  # noqa: E402
from sources.readers.windows import PIXEL_SLACK, BlockRequest, Windows, _coincide  # noqa: E402

CRS = "EPSG:3035"
SIZE = 64            # pixels a side of a file (1 m), 16 px internal tiles
E0, N0 = 4400000, 2650000
SLACK = 0.05         # the layer's slack of these tests
FILES = {"on": 0.0, "off": 0.03, "far": 0.2}  # a file's origin off the blocks' pixels, in its pixels (both axes)
BLOCKS = {"inside": (16, 8, (20, 20)), "edge": (54, 50, (20, 20))}  # (column, row of the file's lattice, shape)
PROBE_READS = {fn: getattr(probe, fn) for fn in ("_values_on", "_read_ranged")}  # the probe's own, before a patch


def _band(seed):
    return np.random.default_rng(seed).normal(800, 40, (SIZE, SIZE)).astype(np.float32)


@pytest.fixture
def served(http_server, tmp_path):
    """The three files on the server: on the blocks' pixels, 0.03 px off (east and south), 0.2 px off."""
    folder = tmp_path / "files"
    folder.mkdir()
    for k, (name, off) in enumerate(FILES.items()):
        with rio.open(folder / f"{name}.tif", "w", driver="GTiff", width=SIZE, height=SIZE, count=1,
                      dtype="float32", crs=CRS, nodata=-9999.0, transform=from_origin(E0 + off, N0 + SIZE - off, 1, 1),
                      tiled=True, blockxsize=16, blockysize=16) as dst:
            dst.write(_band(k), 1)
    http_server.add_folder("/files", str(folder))
    yield http_server
    for name in FILES:
        rasterio.cache.invalidate(http_server.url(f"/files/{name}.tif"))


def _request(server, name, block):
    column, row, shape = BLOCKS[block]
    return BlockRequest([(name, server.url(f"/files/{name}.tif"), 2020)], CRS,
                        from_origin(E0 + column, N0 + SIZE - row, 1, 1), shape)


def _own(name, block):
    """The file's own pixels under a block on the lattice (by row and column), NaN beyond the file."""
    column, row, shape = BLOCKS[block]
    out = np.full(shape, np.nan, dtype=np.float32)
    part = _band(list(FILES).index(name))[row:row + shape[0], column:column + shape[1]]
    out[:part.shape[0], :part.shape[1]] = part
    return out


def _fetched(monkeypatch, reader, request, tmp_path):
    """reader.fetch(request), the block as composed (before _write_tile's encoding)."""
    got = {}

    def write(path, block, *args, **kwargs):
        got["block"] = block.copy()
        open(path, "wb").close()
    monkeypatch.setattr(windows, "_write_tile", write)
    reader.fetch(request, str(tmp_path / "block.tif"))
    return got.get("block")


READS = {  # a call site: how a layer's reader reads one block there
    "serial": lambda mp, server, slack, request, tmp: _fetched(mp, Windows("t", serial=True, pixel_slack=slack),
                                                               request, tmp),
    "block": lambda mp, server, slack, request, tmp: _fetched(mp, Windows("t", pixel_slack=slack), request, tmp),
    "group": lambda mp, server, slack, request, tmp: Windows("t", pixel_slack=slack).fetch_group([request])[0][0],
    "ranged": lambda mp, server, slack, request, tmp: _fetched(mp, Windows("t", ranged=True, pixel_slack=slack),
                                                               request, tmp),
}


def _probe_values(monkeypatch, server, slack, name, ranged, tmp_path):
    """The probe's window (WINDOW_PX at a block's top left) of a FileBlocks layer whose block starts on the lattice
    at the file's column and row 16 and 8, as the probe reads it (its _values_on or _read_ranged)."""
    seen = {}
    for fn, real in PROBE_READS.items():
        monkeypatch.setattr(probe, fn, lambda *a, real=real, **k: seen.setdefault("values", real(*a, **k)))
    layer = FileBlocks("t", "test/slack/1", CRS, 1.0, 4, server.url(f"/files/{name}.tif"), ranged=ranged,
                       pixel_slack=slack)
    tile = layer.tiles(gd.Grid(left=E0 + 16.5, top=N0 + SIZE - 8.5, res=1.0, height=2, width=2, crs=CRS))[0]
    assert layer.index.request(tile).transform == from_origin(E0 + 16, N0 + SIZE - 8, 1, 1)
    probe._window(str(tmp_path / "cache"), layer, tile)
    return seen["values"]


def _probe_own(name):
    return _band(list(FILES).index(name))[8:8 + probe.WINDOW_PX, 16:16 + probe.WINDOW_PX]


# --- the default ------------------------------------------------------------------------------------------------

def test_the_default_slack():
    """0.01 px, the test of before, in every reader not given another (Windows, FileBlocks, the OPR reader); the OPR
    reader cannot be given another (its method is in a block's key)."""
    assert PIXEL_SLACK == 0.01
    assert Windows("t").pixel_slack == PIXEL_SLACK
    assert FileBlocks("t", "test/x/1", CRS, 1.0, 20, "http://x/a.tif").reader.pixel_slack == PIXEL_SLACK
    assert Windows("t", opr=lambda url: None).pixel_slack == PIXEL_SLACK
    with pytest.raises(ValueError, match="OPR path"):
        Windows("t", opr=lambda url: None, pixel_slack=SLACK)
    block = Affine(1, 0, E0, 0, -1, N0)
    for off, on in ((0.0, True), (0.009, True), (0.011, False), (0.03, False)):
        file = SimpleNamespace(transform=Affine(1, 0, E0 + off, 0, -1, N0 - off))
        assert (_coincide(file, block) is not None) is on, off
        assert (_coincide(file, block, SLACK) is not None) is (off < SLACK), off


@pytest.mark.parametrize("slack", [0.009, 0.0, -0.01, 0.5, 0.6, float("nan"), float("inf"), float("-inf")])
def test_a_slack_out_of_bounds_is_refused(slack):
    """A layer's slack is at least PIXEL_SLACK and below 0.5 px: below 0.01 files read on their own pixels today would
    be resampled, at 0.5 the nearest pixel is no longer one pixel (NaN refused too); FileBlocks hands it on."""
    with pytest.raises(ValueError, match="pixel_slack"):
        Windows("t", pixel_slack=slack)
    with pytest.raises(ValueError, match="pixel_slack"):
        FileBlocks("t", "test/x/1", CRS, 1.0, 20, "http://x/a.tif", pixel_slack=slack)


def test_a_slack_within_bounds_is_taken():
    """The default, a value just above it, Tokushima's 0.055 and one just below 0.5 are taken as given."""
    for slack in (PIXEL_SLACK, 0.0100001, 0.055, 0.4999):
        assert Windows("t", pixel_slack=slack).pixel_slack == slack
        assert FileBlocks("t", "test/x/1", CRS, 1.0, 20, "http://x/a.tif", pixel_slack=slack).reader.pixel_slack == slack
    assert Windows("t").pixel_slack == PIXEL_SLACK


def test_coincide_is_strict_at_the_slack():
    """A block whose origin lies exactly the slack off a file's pixel is not on the file's pixels (the test is strict,
    as rf_rows refuses a file whose offset equals its layer's slack): 0.25 px off (exact in binary) against a slack of
    0.25 is resampled, against 0.2500001 copied; the default's own boundary likewise (0.0078125 = 2^-7 against 2^-7)."""
    block = Affine(1, 0, E0, 0, -1, N0)
    file = SimpleNamespace(transform=Affine(1, 0, E0 + 0.25, 0, -1, N0 - 0.25))
    assert _coincide(file, block, 0.25) is None
    assert _coincide(file, block, 0.2500001) is not None
    tiny = SimpleNamespace(transform=Affine(1, 0, E0 + 2 ** -7, 0, -1, N0))
    assert _coincide(tiny, block, 2 ** -7) is None and _coincide(tiny, block, 2 ** -7 + 1e-9) is not None


def test_the_opr_path_keeps_the_default(served, tmp_path):
    """windows.opr_method copies a file only within the default slack: a file 0.03 px off is not copied (OPR blocks
    never see Windows(pixel_slack=))."""
    block = from_origin(E0 + 16, N0 + SIZE - 8, 1, 1)
    with rio.open(tmp_path / "files" / "off.tif") as f:
        assert windows.opr_method(f, CRS, block)[0] == "cubic"
    with rio.open(tmp_path / "files" / "on.tif") as f:
        assert windows.opr_method(f, CRS, block)[0] == "copy"


@pytest.mark.parametrize("site", list(READS) + ["probe", "probe ranged"])
def test_the_default_calls_are_those_of_before(served, monkeypatch, tmp_path, site):
    """With the default slack every call site calls _read_window and _ranged_values as before the option (no slack
    passed: a wrapper of the old signature serves them, as tests elsewhere wrap them), and reads as before: a file on
    the blocks' pixels copied, a file 0.03 px off resampled."""
    calls = []
    read_window, ranged_values = windows._read_window, windows._ranged_values

    def old_read_window(src, transform, shape):
        calls.append("read_window")
        return read_window(src, transform, shape)

    def old_ranged_values(src, file, crs, transform, shape, warp=None):
        calls.append("ranged_values")
        return ranged_values(src, file, crs, transform, shape, warp)
    monkeypatch.setattr(windows, "_read_window", old_read_window)
    monkeypatch.setattr(windows, "_ranged_values", old_ranged_values)
    for name in ("on", "off"):
        if site.startswith("probe"):
            values, own = _probe_values(monkeypatch, served, PIXEL_SLACK, name, site == "probe ranged", tmp_path), \
                _probe_own(name)
        else:
            values, own = READS[site](monkeypatch, served, PIXEL_SLACK, _request(served, name, "inside"), tmp_path), \
                _own(name, "inside")
        assert np.array_equal(values, own) is (name == "on"), name
    assert calls, "no call went through the wrappers"


def test_a_file_on_the_pixels_asks_the_same_ranges(served, tmp_path, monkeypatch):
    """A file on the blocks' pixels is read with the same requests whatever the slack (serial, group, ranged)."""
    for site in ("serial", "group", "ranged"):
        asked = []
        for slack in (PIXEL_SLACK, SLACK):
            before = len(served.requests("/files/on.tif"))
            rasterio.cache.invalidate(served.url("/files/on.tif"))
            READS[site](monkeypatch, served, slack, _request(served, "on", "inside"), tmp_path)
            asked.append([(r.method, r.headers.get("range")) for r in served.requests("/files/on.tif")[before:]])
        assert asked[0] == asked[1] and asked[0], site


@pytest.mark.parametrize("site", READS)
def test_a_file_within_the_slack_is_read_as_one_on_the_pixels(served, tmp_path, monkeypatch, site):
    """With the layer's slack a file 0.03 px off takes the path of a file on the pixels at every decision of the read
    (the ranged path's and the group's strips, _read_window's copy): the same requests as the file on the pixels
    (the two files are laid out alike); without the slack the group and the ranged path ask other ranges (GDAL's
    window two pixels larger, not the strips' tiles). The requests are compared without their order: GDAL fetches a
    window's tiles on several threads (the "block" site), so two of them reach the server in either order (CI on
    Linux, 2026-11-30 and 2026-12-02: the same two ranges swapped)."""
    def ranges(name, slack):
        before = len(served.requests(f"/files/{name}.tif"))
        rasterio.cache.invalidate(served.url(f"/files/{name}.tif"))
        READS[site](monkeypatch, served, slack, _request(served, name, "inside"), tmp_path)
        return sorted((r.method, r.headers.get("range") or "") for r in served.requests(f"/files/{name}.tif")[before:])
    assert ranges("off", SLACK) == ranges("on", SLACK)
    if site in ("group", "ranged"):
        assert ranges("off", PIXEL_SLACK) != ranges("off", SLACK)


# --- the option at each call site -------------------------------------------------------------------------------

@pytest.mark.parametrize("block", BLOCKS)
@pytest.mark.parametrize("site", READS)
def test_a_file_off_by_less_than_the_slack_is_copied(served, monkeypatch, tmp_path, site, block):
    """A file 0.03 px off: copied pixel for pixel with the layer's slack (the same row and column of the file, also on
    its far edge, NaN beyond it), resampled without it (other values); the file 0.2 px off resampled with the slack as
    without it."""
    read = lambda name, slack: READS[site](monkeypatch, served, slack, _request(served, name, block),  # noqa: E731
                                           tmp_path)
    own = _own("off", block)
    with_slack, without = read("off", SLACK), read("off", PIXEL_SLACK)
    assert np.array_equal(with_slack, own, equal_nan=True)
    assert not np.allclose(without, own, equal_nan=True)
    far_with, far_without = read("far", SLACK), read("far", PIXEL_SLACK)
    assert np.array_equal(far_with, far_without, equal_nan=True)
    assert not np.allclose(far_with, _own("far", block), equal_nan=True)


@pytest.mark.parametrize("ranged", [False, True])
def test_the_probe_reads_with_the_layers_slack(served, monkeypatch, tmp_path, ranged):
    """The probe's window of a FileBlocks layer (sources check) reads as the layer's blocks are read: the file 0.03 px
    off copied with the layer's slack, resampled without it; the file 0.2 px off resampled either way."""
    values = lambda name, slack: _probe_values(monkeypatch, served, slack, name, ranged, tmp_path)  # noqa: E731
    assert np.array_equal(values("off", SLACK), _probe_own("off"))
    assert not np.allclose(values("off", PIXEL_SLACK), _probe_own("off"))
    assert np.array_equal(values("far", SLACK), values("far", PIXEL_SLACK))
    assert not np.allclose(values("far", SLACK), _probe_own("far"))
