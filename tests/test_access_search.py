"""The access mark through the search (--access; docs/line-volume/spec-search.md 3, step 1d-2): access.py's grid
computed once per search on step 1's grid, at once or in blocks (the same answers), each line's two anchors' answers
(access1, access2: 0 hard access, 1 cannot tell, 2 easy access; the measure's own, as the study's), the inputs the
search gives the measure (its water, its filled pixels, the alpine variant), the memory check and the blocks' size,
the four text files, the store and the favourites with them, a search without the option as before, tiles that give
one grid's answers, the store's coded note, the warm-up of the access kernels, the web process that never imports
access.py, and today's page reading a run made with the option as one made without it."""

import dataclasses
import glob
import json
import math
import os
import re
import shutil
import subprocess
import sys
from datetime import datetime

import numpy as np
import pytest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)
import access  # noqa: E402
import helpers as sh  # noqa: E402
import linestore  # noqa: E402
import messages  # noqa: E402
import runs as rn  # noqa: E402
import search  # noqa: E402
from params import SearchParams  # noqa: E402
from test_offline import DATA, OFFLINE_ENV, _square, _water_and_fallback, write_raster  # noqa: E402

VIEWER = os.path.join(REPO, "viewer")
LEFT, TOP, SIZE = 500000.0, 300000.0, 300  # the made-up scene: EPSG:2180, 1 m pixels
TOWER = (slice(140, 148), slice(146, 154))  # rows, columns of the tower's top
WEST_RIM, EAST_RIM = 129, 170  # the columns of the canyon's rims


def scene(whole: bool = False, no_data: bool = False) -> np.ndarray:
    """A canyon 40 m wide and 50 m deep with a tower of 8 x 8 m in it, standing as high as its rims. West of it a
    meadow of 3.9 ha (open ground: its rim reads easy access), east of it a shelf of 0.9 ha (not open ground) whose
    only way down is a slope of 45 degrees to a meadow (cannot tell: only the loose walk reaches it); the tower's
    top no walk reaches (hard access). The heights tilt 6 m from north to south, so no flat region reads as a lake
    held as data. whole: the heights in whole metres (their smoothed copy decides too); no_data: the west meadow
    beyond 20 m of its rim without data (an end of the data: its rim reads cannot tell)."""
    z = np.full((SIZE, SIZE), 150.0)
    z[:, 130:170] = 100.0  # the canyon floor (its rims: columns 129 and 170)
    z[TOWER] = 150.0
    z[:, 200:250] = 150.0 - (np.arange(200, 250) - 199)  # 45 degrees down to the east meadow
    z[:, 250:] = 100.0
    z += 0.02 * np.arange(SIZE)[:, None] + (0.0 if whole else 0.25)
    if whole:
        z = np.round(z)
    if no_data:
        z[:, :110] = np.nan
    return z.astype(np.float32)


def _plan(tmp_path, z: np.ndarray, name: str, events=None, **values) -> search.Plan:
    """The plan of a circle over the scene (its grid a window of the scene's pixels), offline."""
    write_raster(tmp_path / f"{name}.tif", z, LEFT, TOP)
    params = SearchParams(**{**dict(
        elevation_file=str(tmp_path / f"{name}.tif"), northing=TOP - SIZE / 2, easting=LEFT + SIZE / 2, radius=135,
        resolution=1, nmpt="off", water="off", fill_gaps="off", min_length=10, max_length=80, slope_threshold=60,
        prominence_span=10, drop_radius=10, ortho="never", name=name, access=True), **values})
    paths = search.Paths(str(tmp_path / name), str(tmp_path / name / "work"))
    os.makedirs(paths.work, exist_ok=True)
    emit = (lambda kind, text: events.append((kind, text))) if events is not None else (lambda kind, text: None)
    plan = dataclasses.replace(search.plan_search(params, paths, emit), index_runs=False)
    grid = plan.grid
    r0, c0 = TOP - grid.top, grid.left - LEFT
    assert r0 == int(r0) >= 0 and c0 == int(c0) >= 0 and r0 + grid.height <= SIZE and c0 + grid.width <= SIZE
    return plan


def _grid_answers(plan: search.Plan, z: np.ndarray, rows: np.ndarray, cols: np.ndarray) -> np.ndarray:
    """access.access_grid (the alpine variant on) of the search's grid, a window of the scene z, at scene pixels."""
    grid = plan.grid
    r0, c0 = int(TOP - grid.top), int(grid.left - LEFT)
    answers = access.access_grid(z[r0:r0 + grid.height, c0:c0 + grid.width], None, 1.0, alpine=True)
    return answers[rows - r0, cols - c0]


def _pixels(xy: np.ndarray) -> tuple:
    """Rows and columns of the scene of [easting, northing] pixel centres."""
    return (np.round(TOP - xy[:, 1] - 0.5).astype(int), np.round(xy[:, 0] - LEFT - 0.5).astype(int))


def _ends(lines: sh.LineTable) -> tuple:
    """(rows, columns, answers) of every line end."""
    c = lines.columns
    r1, c1 = _pixels(c["a1_xy"])
    r2, c2 = _pixels(c["a2_xy"])
    return np.concatenate([r1, r2]), np.concatenate([c1, c2]), np.concatenate([c["access1"], c["access2"]])


def _search(tmp_path, z, name, events=None, **values):
    plan = _plan(tmp_path, z, name, events, **values)
    lines, run = search.search_lines(plan)
    return plan, lines, run


@pytest.fixture(scope="module")
def offline():
    with pytest.MonkeyPatch.context() as patch:
        for key, value in OFFLINE_ENV.items():
            patch.setenv(key, value)
        yield


def test_marks_through_the_search(tmp_path, offline):
    """Each line end's answer is the access grid's at its pixel (access.access_grid of the search's terrain, the
    alpine variant on), uint8: the west rim by the meadow easy access (2), the east rim above the slope of 45
    degrees cannot tell (1), the tower's top hard access (0); the search prints no note of filled anchors."""
    z = scene()
    events = []
    plan, lines, _ = _search(tmp_path, z, "float", events)
    rows, cols, answers = _ends(lines.results)
    assert lines.results.columns["access1"].dtype == lines.results.columns["access2"].dtype == np.uint8
    assert len(rows) > 50 and np.array_equal(answers, _grid_answers(plan, z, rows, cols))
    tower = (rows >= 140) & (rows < 148) & (cols >= 146) & (cols < 154)
    assert tower.any() and set(answers[tower].tolist()) == {access.CANNOT}
    assert (cols == WEST_RIM).any() and set(answers[cols == WEST_RIM].tolist()) == {access.CAN}
    assert (cols == EAST_RIM).any() and set(answers[cols == EAST_RIM].tolist()) == {access.UNSURE}
    assert not [text for _, text in events if "on filled data" in str(text)]


def test_whole_metres_and_the_end_of_the_data(tmp_path, offline):
    """On whole-metre heights the smoothed copy decides too (access.access_grid's whole_metres: the rim by the
    meadow cannot tell where the float heights say easy access), and beside the end of the data a rim no walk
    reaches cannot tell (never hard access): through the search as the grid says."""
    whole = scene(whole=True)
    assert access.whole_metres(whole.ravel()) and not access.whole_metres(scene().ravel())
    plan, lines, _ = _search(tmp_path, whole, "whole")
    rows, cols, answers = _ends(lines.results)
    assert np.array_equal(answers, _grid_answers(plan, whole, rows, cols))
    assert (cols == WEST_RIM).any() and access.UNSURE in answers[cols == WEST_RIM].tolist()
    ended = scene(no_data=True)
    plan, lines, _ = _search(tmp_path, ended, "ended")
    rows, cols, answers = _ends(lines.results)
    assert np.array_equal(answers, _grid_answers(plan, ended, rows, cols))
    assert (cols == WEST_RIM).any() and set(answers[cols == WEST_RIM].tolist()) == {access.UNSURE}


def test_anchors_take_the_measures_own_answer():
    """search._access_columns: each anchor's answer is the access grid's at its pixel, also on a filled pixel or a
    shore face (the answer of the data around it, as the study's); an anchor on a pixel without heights is refused."""
    grid = np.array([[2, 0, 1, 0], [1, 2, 0, 1], [0, 1, 2, 0], [2, 2, 1, 0]], np.uint8)
    filled = np.zeros((4, 4), bool)
    filled[1, 1] = filled[2, 2] = filled[0, 0] = True
    data = search.Data(np.full((4, 4), 5.0, np.float32), None, None, filled, None, access=grid)
    a1, a2 = np.array([[1, 1], [2, 2], [3, 3], [0, 0]]), np.array([[3, 3], [1, 1], [0, 0], [0, 2]])
    lines = sh.LineTable({"a1": a1, "a2": a2})
    search._access_columns(None, lines, data)
    assert lines.columns["access1"].tolist() == grid[a1[:, 0], a1[:, 1]].tolist() == [2, 2, 0, 2]
    assert lines.columns["access2"].tolist() == grid[a2[:, 0], a2[:, 1]].tolist() == [0, 2, 2, 1]
    assert lines.columns["access1"].dtype == np.uint8
    data.elevation[3, 3] = np.nan
    with pytest.raises(AssertionError):
        search._access_columns(None, sh.LineTable({"a1": a1, "a2": a2}), data)


def _canyon(tilt: float = 0.02) -> np.ndarray:
    """A canyon 40 m wide and 50 m deep between two meadows (open ground), the heights tilting so no flat region
    reads as a lake held as data."""
    z = np.full((SIZE, SIZE), 150.0)
    z[:, 130:170] = 100.0
    return z + tilt * np.arange(SIZE)[:, None] + 0.25


def test_water_and_filled_reach_the_measure(tmp_path, monkeypatch):
    """Through the search with the water filled and gaps filled from a fallback: the measure is given the search's
    water and its filled pixels. Along each rim a band of meadow 3 m wide (the rim's standing ground) is cut off from
    the meadow behind it by a strip 6 m wide closed at both ends: a lake (700 m2, too small to read as a flat lake
    held as data) on the west, a gap filled from the fallback on the east. The west rim beside it is hard access (no
    walk crosses the water), where without the water mask the lake's level would be walked on (easy access); the
    east rim cannot tell (the filled gap is no data for the walk and an end of the data), where filled pixels taken
    as data would be walked on (easy access). Elsewhere both rims are easy access."""
    import sources as src
    z = _canyon()
    terrain = z.copy()
    water = np.zeros((SIZE, SIZE), np.uint8)
    for cols in (slice(120, 126), slice(174, 180)):  # the strips behind the bands (cols 126-128, 171-173)
        terrain[100:200, cols] = np.nan
    for cols in (slice(120, 129), slice(171, 180)):  # closed at both ends
        terrain[100:104, cols] = terrain[196:200, cols] = np.nan
    water[100:200, 120:129] = src.LAKE
    water[104:196, 126:129] = 0  # the band is land with data
    write_raster(tmp_path / "nmt.tif", terrain.astype(np.float32), LEFT, TOP)
    _water_and_fallback(tmp_path, monkeypatch, water, z.astype(np.float32), LEFT, TOP)
    params = SearchParams(elevation_file=str(tmp_path / "nmt.tif"), northing=TOP - SIZE / 2, easting=LEFT + SIZE / 2,
                          radius=135, resolution=1, nmpt="off", water="fill", fill_gaps="on", coastline="copernicus",
                          min_length=10, max_length=80, slope_threshold=60, prominence_span=10, drop_radius=10,
                          ortho="never", name="inputs", access=True)
    paths = search.Paths(str(tmp_path / "inputs"), str(tmp_path / "inputs" / "work"))
    os.makedirs(paths.work)
    plan = search.plan_search(params, paths, lambda kind, text: None)
    lines, _ = search.search_lines(plan)
    rows, cols, answers = _ends(lines.results)
    beside = (rows >= 106) & (rows < 194)
    away = (rows < 96) | (rows >= 204)
    for rim, state in ((WEST_RIM, access.CANNOT), (EAST_RIM, access.UNSURE)):
        assert (beside & (cols == rim)).sum() > 10 and set(answers[beside & (cols == rim)].tolist()) == {state}, rim
        assert (away & (cols == rim)).any() and set(answers[away & (cols == rim)].tolist()) == {access.CAN}, rim


def test_the_alpine_variant_through_the_search(tmp_path, offline):
    """The search uses the alpine variant (the user's choice): two towers on a slope of 35 degrees with no open ground
    within 250 m, whose tops no walk reaches: cannot tell (the share of open ground around them is under 5 %), where
    the study's main measure says hard access."""
    rows = width = SIZE
    z = 100 + np.tan(np.radians(35)) * np.arange(rows)[:, None] + np.zeros((rows, width))
    top = 100 + np.tan(np.radians(35)) * 150 + 50
    z[146:154, 120:128] = top
    z[146:154, 170:178] = top
    z = (z + 0.25).astype(np.float32)
    write_raster(tmp_path / "alpine.tif", z, LEFT, TOP)
    params = SearchParams(elevation_file=str(tmp_path / "alpine.tif"), northing=TOP - rows / 2,
                          easting=LEFT + width / 2, radius=135, resolution=1, nmpt="off", water="off",
                          fill_gaps="off", min_length=10, max_length=80, slope_threshold=60, prominence_span=10,
                          drop_radius=10, ortho="never", name="alpine", access=True)
    paths = search.Paths(str(tmp_path / "alpine"), str(tmp_path / "alpine" / "work"))
    os.makedirs(paths.work)
    plan = search.plan_search(params, paths, lambda kind, text: None)
    lines, _ = search.search_lines(plan)
    c = lines.results.columns
    ends = np.concatenate([c["a1_xy"], c["a2_xy"]])
    answers = np.concatenate([c["access1"], c["access2"]])
    on_top = np.isclose(np.concatenate([c["elev_a1"], c["elev_a2"]]), top + 0.25, atol=0.05)
    assert on_top.sum() > 10 and set(answers[on_top].tolist()) == {access.UNSURE}
    g = plan.grid
    r = np.round((g.top - ends[on_top, 1]) / g.res - 0.5).astype(int)
    k = np.round((ends[on_top, 0] - g.left) / g.res - 0.5).astype(int)
    window = z[int(TOP - g.top):int(TOP - g.top) + g.height, int(g.left - LEFT):int(g.left - LEFT) + g.width]
    assert set(access.access_grid(window, None, 1.0, alpine=False)[r, k].tolist()) == {access.CANNOT}


def test_a_mid_face_ledge_is_hard_access(tmp_path, offline):
    """Spec 3.7: a ledge halfway down both walls of a canyon (8 m wide, 200 m long, 25 m below the meadows' rims and
    25 m above the floor): lines between the two ledges' edges read hard access at both ends, lines between the
    rims easy access."""
    z = np.full((SIZE, SIZE), 150.0)
    z[:, 130:170] = 100.0
    z[50:250, 122:130] = 125.0  # the west ledge
    z[50:250, 170:178] = 125.0  # the east ledge
    z = (z + 0.02 * np.arange(SIZE)[:, None] + 0.25).astype(np.float32)
    _, lines, _ = _search(tmp_path, z, "ledge")
    c = lines.results.columns
    elev = np.concatenate([c["elev_a1"], c["elev_a2"]])
    answers = np.concatenate([c["access1"], c["access2"]])
    rows, cols, _ = _ends(lines.results)
    ledge = (np.abs(elev - (125.25 + 0.02 * rows)) < 0.5) & ((cols == 129) | (cols == 170))
    rim = (np.abs(elev - (150.25 + 0.02 * rows)) < 0.5) & ((rows < 46) | (rows >= 254))
    assert ledge.sum() > 10 and set(answers[ledge].tolist()) == {access.CANNOT}
    assert rim.sum() > 10 and set(answers[rim].tolist()) == {access.CAN}


def _rough(whole: bool) -> np.ndarray:
    """A made-up grid of 600 x 600 pixels at 5 m (3 km, over 2 x access.MARGIN_M): hills, two canyons, a few
    meadows and a hole without data."""
    from scipy import ndimage
    if whole is None:
        return _path()
    rng = np.random.default_rng(11)
    z = ndimage.gaussian_filter(rng.normal(0, 1, (600, 600)), 25) * 4000 + 400
    z[:, 200:216] -= 80  # a canyon
    z[380:396, :] -= 60  # another
    z[40:120, 400:520] = 450.0 + 0.3 * np.arange(80)[:, None]  # a meadow
    z[450:470, 60:90] = np.nan
    z = z + 0.37
    return (np.round(z) if whole else z).astype(np.float32)


def _path() -> np.ndarray:
    """600 x 600 pixels at 5 m: a slope of 35 degrees (walkable, no open ground) with a level path along it, the only
    open ground (the middle row of three flat ones: 3 km x 5 m, 1.5 ha), from which the walk reaches the slope, and
    a canyon (the lines). A window of a block holds less than 1 ha of the path: judged alone it has no open ground."""
    z = 100 + np.tan(np.radians(35)) * 5 * np.arange(600)[:, None] + np.zeros((600, 600))
    z[300:303] = z[301] + 0.1 * np.arange(600)  # rising 1 in 50 along it: no flat lake held as data
    z[:250, 280:296] -= 40  # the canyon, ending 250 m before the path
    return (z + 0.37).astype(np.float32)


@pytest.mark.parametrize("whole", [False, True, None], ids=["float", "whole-metres", "path"])
def test_blocks_give_one_grids_answers(tmp_path, offline, monkeypatch, whole):
    """The access grid in blocks (access.block_grid: the grid-wide judgements once, every block from its window of
    access.margin_px) equals the grid at once at every pixel, on made-up grids of 3 km at 5 m in blocks of 300 m
    (many windows, most inside the grid), on float and on whole-metre heights, and where the only open ground is a
    path whose part in any window is under 1 ha (a window judged alone would find none); and through the search the
    lines' marks are the same. E: through the search the blocks without a pixel of the search area are left out
    (access.NOT_COMPUTED), so the grids are equal inside the area and wherever a block was computed; the same grid
    made whole by a direct call without the area equals the grid at once at every pixel."""
    import rasterio as rio
    from rasterio.transform import from_origin
    z = _rough(whole)
    path = tmp_path / "rough.tif"
    with rio.open(path, "w", driver="GTiff", width=600, height=600, count=1, dtype="float32", crs="EPSG:2180",
                  transform=from_origin(LEFT, TOP, 5, 5), nodata=np.nan) as dst:
        dst.write(z, 1)
    params = SearchParams(elevation_file=str(path), northing=TOP - 1500, easting=LEFT + 1500, radius=1400,
                          resolution=5, nmpt="off", water="off", fill_gaps="off", min_length=50, max_length=300,
                          slope_threshold=55, prominence_span=10, drop_radius=10, ortho="never", name="rough",
                          access=True)
    runs = {}
    for name, block in (("one", None), ("blocks", 60)):
        events = []
        monkeypatch.setattr(search, "_access_block_px", lambda plan, block=block: block)
        paths = search.Paths(str(tmp_path / name), str(tmp_path / name / "work"))
        os.makedirs(paths.work)
        plan = search.plan_search(params, paths, lambda kind, text: events.append(str(text)))
        data = search.prepare_data(plan)
        runs[name] = np.array(search._access_grid(plan, data))
        lines = search.find_lines(plan, data)
        runs[name + "-lines"] = {k: lines.results.columns[k] for k in ("a1_xy", "a2_xy", "access1", "access2")}
        if block:
            blocks = [e for e in events if e.startswith("Access to anchors in ")]
            assert blocks and int(blocks[0].split()[4]) > 50, blocks
            assert re.search(r" Mpx a window; \d+ more blocks left out, outside the search area\)$", blocks[0]), blocks
            runs["mask"] = np.array(data.mask, bool)  # the search area: the blocks without it left out (E)
            work = tmp_path / "direct"  # the same grid whole: a direct call without the area
            access.block_grid(data.elevation, data.water, plan.resolution, data.filled_pixels(),
                              str(work / "access.npy"), str(work), block, alpine=True)
            runs["direct"] = np.array(np.load(work / "access.npy", mmap_mode="r"))
        del data
    assert runs["one"].shape == (plan.grid.height, plan.grid.width) and len(set(runs["one"].ravel().tolist())) >= 2
    assert np.array_equal(runs["one"], runs["direct"])
    inside, left_out = runs["mask"], runs["blocks"] == access.NOT_COMPUTED  # E: equal inside the area, 255 or equal
    assert left_out.any() and not (inside & left_out).any()  # outside it
    assert np.array_equal(runs["one"][~left_out], runs["blocks"][~left_out])
    for k, v in runs["one-lines"].items():
        assert len(v) > 20 and np.array_equal(v, runs["blocks-lines"][k]), k
    assert access.whole_metres(z[np.isfinite(z)]) == bool(whole)
    if whole is None:  # the walk from the path (open ground of the whole grid only) reaches the slope around it
        assert (runs["one"] == access.CAN).sum() > 10000


# --- The grid-wide judgements of the blocks, each on a grid where it decides answers (code review 2 of 1d-2) ---

def _hills(n: int, m: int, res: float, seed: int, relief: float = 60.0) -> np.ndarray:
    """Made-up hills with two canyons and a block of rock (walls), n x m pixels at res."""
    from scipy import ndimage
    rng = np.random.default_rng(seed)
    z = ndimage.gaussian_filter(rng.normal(0, 1, (n, m)), 30 / res * 5) * relief * 400 / res + 300
    z[:, m // 3:m // 3 + max(3, int(40 / res))] -= 70
    z[n // 2:n // 2 + max(3, int(30 / res)), :] -= 50
    z[n // 5:n // 5 + 40, m // 2:m // 2 + 40] += 60
    return z


def _lakes(z: np.ndarray) -> np.ndarray:
    """Flat lakes held as data on float heights: a long thin one crossing the blocks (spread 0.1 m: kept by the
    lowest/highest), one with a cone of 0.8 m on 3 % of it (p95 - p5 under 0.3 m: kept by the exact percentiles)
    across a strip's edge, and a large flat region rising 0.5 m (refused by them)."""
    n, m = z.shape
    rng = np.random.default_rng(1)
    z[40:46, 20:m - 20] = 250.0 + rng.uniform(0, 0.1, (6, m - 40))
    k = n - 140
    z[k:k + 40, 30:200] = 240.0 + rng.uniform(0, 0.2, (40, 170))
    rr, cc = np.mgrid[0:40, 0:170]
    z[k:k + 40, 30:200] += np.maximum(0.0, 0.8 * (1 - np.hypot(rr - 20, cc - 60) / 8.0))
    z[100:300, m - 260:m - 60] = 260.0 + np.linspace(0, 0.5, 200)[:, None]
    return z


def _mixed() -> np.ndarray:
    """Heights whole metres over 90 % of the grid but not in its west part: whole metres only as a whole."""
    z = _hills(640, 700, 5.0, 4)
    mixed = np.round(z)
    mixed[:, :60] = z[:, :60] + 0.37
    return mixed.astype(np.float32)


def _smoothed_path() -> np.ndarray:
    """Whole metres on a slope of 35 degrees with a level path 5 pixels wide (its middle open ground on the smoothed
    heights too, 1.5 ha only as a whole: a window holds less than 1 ha of it), at 5 m."""
    z = 100 + np.tan(np.radians(35)) * 5 * np.arange(600)[:, None] + np.zeros((600, 600))
    z[298:303] = z[300] + 0.1 * np.arange(600)
    return np.round(z).astype(np.float32)


GRID_CASES = {
    "lakes": lambda: _lakes(_hills(760, 820, 5.0, 2)).astype(np.float32),
    "mixed": _mixed,
    "smoothed-path": _smoothed_path,
    "path": lambda: _path(),
}


@pytest.mark.parametrize("case", list(GRID_CASES))
def test_block_grid_equals_one_grid_where_the_whole_grid_decides(tmp_path, monkeypatch, case):
    """access.block_grid = access.access_grid at every pixel on grids where a grid-wide judgement decides answers
    that a window alone would get wrong: flat lakes held as data crossing blocks and strips (kept by the lowest and
    highest, by the exact percentiles, one refused), heights whole metres only as a whole, open ground on the smoothed
    heights only the whole grid sees, open ground only the whole grid sees; the grid-wide pass in strips of 64 rows
    (their halos), blocks of 60 pixels (300 m at 5 m) and few flat heights gathered at a time
    (access.GATHER_PX). The work folder holds only the grid afterwards (no scratch file left)."""
    z = GRID_CASES[case]()
    res = 5.0
    one = access.access_grid(z, None, res, alpine=True)
    monkeypatch.setattr(access, "STRIP_PX", 1)  # 64 rows a strip
    monkeypatch.setattr(access, "GATHER_PX", 5_000)
    work = tmp_path / "work"
    done = access.block_grid(z, None, res, None, str(work / "access.npy"), str(work), 60, alpine=True)
    blocks = np.array(np.load(work / "access.npy", mmap_mode="r"))
    assert done["blocks"] > 50 and np.array_equal(blocks, one), int((blocks != one).sum())
    assert os.listdir(work) == ["access.npy"]
    if case == "lakes":  # the lakes decide answers: without them the grid differs
        s = access.slope_deg(z, res)
        assert access.flat_water(z, s, res).sum() > 3000
        assert not access.whole_metres(z[np.isfinite(z)])
    if case == "mixed":  # whole metres only as a whole
        assert access.whole_metres(z[np.isfinite(z)]) and not access.whole_metres(z[:, :300].ravel())
    if case in ("smoothed-path", "path"):
        assert (one == access.CAN).sum() > 10000


@pytest.mark.parametrize("whole", [False, True], ids=["float", "whole-metres"])
def test_block_grid_leaves_no_scratch_file(tmp_path, whole):
    """After access.block_grid the work folder holds the grid only (the grid-wide masks and labels removed: no view of
    a map left at its removal), on float and on whole-metre heights, with lakes held as data on float."""
    z = _lakes(_hills(400, 420, 5.0, 8))
    z = (np.round(z) if whole else z).astype(np.float32)
    work = tmp_path / "work"
    access.block_grid(z, None, 5.0, None, str(work / "access.npy"), str(work), 100, alpine=True)
    assert os.listdir(work) == ["access.npy"]


class _Recorded:
    """A function of numpy or scipy.ndimage whose every array it returns is recorded (its name, shape and type);
    anything else (a ufunc's `at`, `reduce`) passes through."""

    def __init__(self, name, f, seen):
        self._name, self._f, self._seen = name, f, seen

    def __call__(self, *a, **k):
        out = self._f(*a, **k)
        for x in out if isinstance(out, tuple) else (out,):
            if isinstance(x, np.ndarray):
                self._seen.add((self._name, x.shape, x.dtype.str))  # a set: the same strip shapes once
        return out

    def __getattr__(self, name):
        return getattr(self._f, name)


class _Recording:
    """A module (numpy, scipy.ndimage, and the modules under them) whose functions record the arrays they make."""

    def __init__(self, module, seen):
        self._module, self._seen = module, seen

    def __getattr__(self, name):
        import types
        attr = getattr(self._module, name)
        if isinstance(attr, types.ModuleType):
            return _Recording(attr, self._seen)
        if callable(attr) and not isinstance(attr, type):
            return _Recorded(f"{self._module.__name__}.{name}", attr, self._seen)
        return attr


@pytest.mark.parametrize("whole", [False, True], ids=["float", "whole-metres"])
def test_the_grid_wide_pass_makes_nothing_of_4_bytes_a_pixel(tmp_path, monkeypatch, whole):
    """The grid-wide pass of access.block_grid creates no array and no file of the grid's shape with more than 1 B per
    pixel (spec A: no label array of the whole grid): every array access.py makes through numpy's and scipy.ndimage's
    functions in the pass is recorded (shape and type), and every file it removes (its size); none has the grid's
    shape (or as many elements) with more than 1 B an element, no file more bytes than the grid has pixels (and the
    .npy header). Python's traced peak of the pass after the whole-metre sample (a fixed size, about
    WHOLE_METRE_SAMPLE heights) stays under 2 B per pixel of the grid and the fixed counters of the selection of a
    large flat region (spec B: three arrays of SELECT_BINS int64): a catch-all for arrays made by operators and
    methods, which an array of 4 B per pixel breaks. The blocks then run unrecorded (numba compiles them with the real
    modules) and give the grid at once."""
    import tracemalloc
    from sources import filling
    z = _lakes(_hills(4800, 420, 5.0, 8))
    z = (np.round(z) if whole else z).astype(np.float32)
    h, w = z.shape
    one = access.access_grid(z, None, 5.0, alpine=True)
    monkeypatch.setattr(access, "STRIP_PX", 1)  # 64 rows a strip: 75 strips
    monkeypatch.setattr(access, "GATHER_PX", 5_000)  # the lakes over it: B decides them
    seen, removed, peak = set(), [], []
    real_np, real_ndimage, real_remove = access.np, access.ndimage, access._remove

    def remove(path):
        if os.path.exists(path):
            removed.append((os.path.basename(path), os.path.getsize(path)))
        real_remove(path)

    def on_part(name):
        if name == "blocks":
            peak.append(tracemalloc.get_traced_memory()[1])
            tracemalloc.stop()
            access.np, access.ndimage = real_np, real_ndimage

    def sample(*a, real=access._whole_metres_rows):
        try:
            return real(*a)
        finally:  # the whole-metre sample: about WHOLE_METRE_SAMPLE heights whatever the grid (K's own test)
            peak.append(tracemalloc.get_traced_memory()[1])
            tracemalloc.reset_peak()

    monkeypatch.setattr(access, "_remove", remove)
    monkeypatch.setattr(access, "_whole_metres_rows", sample)
    work = tmp_path / "work"
    tracemalloc.start()
    try:
        access.np, access.ndimage = _Recording(real_np, seen), _Recording(real_ndimage, seen)
        access.block_grid(z, None, 5.0, None, str(work / "access.npy"), str(work), 400, alpine=True, on_part=on_part)
    finally:
        access.np, access.ndimage = real_np, real_ndimage
        if tracemalloc.is_tracing():
            tracemalloc.stop()
    assert seen and removed and len(peak) == 2
    big = [(name, shape, str(dtype)) for name, shape, dtype in seen  # the grid's shape, or its pixels in a row
           if np.dtype(dtype).itemsize > 1 and (tuple(shape) == (h, w) or int(np.prod(shape)) >= h * w)]
    assert not big, big
    assert all(size <= h * w + 4096 for _, size in removed), removed  # a bool grid and its .npy header at most
    counters = 3 * 8 * filling.SELECT_BINS
    assert 2 * h * w + counters < 4 * h * w  # an int32 grid would break the bound
    assert peak[0] < 16 * access.WHOLE_METRE_SAMPLE and peak[1] < 2 * h * w + counters, (peak, h * w)
    blocks = np.array(np.load(work / "access.npy", mmap_mode="r"))
    assert np.array_equal(blocks, one), int((blocks != one).sum())
    assert os.listdir(work) == ["access.npy"]


@pytest.mark.parametrize("mapped", [False, True], ids=["array", "mapped-file"])
def test_blocks_only_where_the_area_is(tmp_path, monkeypatch, mapped):
    """E: access.block_grid with `needed` (the search area) computes only the blocks whose core holds a pixel of it:
    their pixels are the grid at once's, every pixel of the others is access.NOT_COMPUTED, and access.at refuses one
    (ValueError) while it reads the computed ones. The blocks' table (_blocks_needed, the area read strip by strip,
    as an array or a memory-mapped file read through a mapping of its own) is every block's own `any`, for blocks of
    any size and strips of 64 rows. Without `needed` every block is computed."""
    z = _hills(400, 420, 5.0, 8).astype(np.float32)
    h, w = z.shape
    one = access.access_grid(z, None, 5.0, alpine=True)
    rr, cc = np.mgrid[0:h, 0:w]
    area = (rr - 120) ** 2 + (cc - 300) ** 2 < 70 ** 2  # a disc in a corner of the grid
    area[350:353, 10:12] = True  # and a speck far from it
    if mapped:
        np.save(tmp_path / "mask.npy", area)
        area = np.load(tmp_path / "mask.npy", mmap_mode="r")
    monkeypatch.setattr(access, "STRIP_PX", 1)  # 64 rows a strip
    for block in (7, 60, 100, 1000):
        table = access._blocks_needed(area, h, w, block)
        want = np.array([[np.asarray(area[r:r + block, c:c + block]).any() for c in range(0, w, block)]
                         for r in range(0, h, block)])
        assert np.array_equal(table, want), block
    work = tmp_path / "work"
    done = access.block_grid(z, None, 5.0, None, str(work / "access.npy"), str(work), 60, alpine=True,
                             needed=area)
    got = np.array(np.load(work / "access.npy", mmap_mode="r"))
    table = access._blocks_needed(area, h, w, 60)
    assert done["blocks"] == table.sum() and done["left_out"] == table.size - table.sum() > 0
    computed = np.kron(table, np.ones((60, 60), bool))[:h, :w]
    assert np.array_equal(got[computed], one[computed]) and (got[~computed] == access.NOT_COMPUTED).all()
    assert (computed | ~np.asarray(area)).all()  # every pixel of the area computed
    pixels = np.argwhere(np.asarray(area))[::97]
    assert np.array_equal(access.at(got, pixels), one[pixels[:, 0], pixels[:, 1]])
    outside = np.argwhere(~computed)[:1]
    with pytest.raises(ValueError):
        access.at(got, outside)
    with pytest.raises(ValueError):
        access.at(got, np.concatenate([pixels[:3], outside]))
    whole = access.block_grid(z, None, 5.0, None, str(work / "access.npy"), str(work), 60, alpine=True)
    assert whole["left_out"] == 0 and whole["blocks"] == table.size
    assert np.array_equal(np.array(np.load(work / "access.npy", mmap_mode="r")), one)
    del area
    assert os.listdir(work) == ["access.npy"]


def test_the_blocks_table_of_any_area(tmp_path, monkeypatch):
    """access._blocks_needed reads the area as it is given: a raw np.memmap (no .npy header), a view of a mapped
    .npy in another order (upside down; transposed on a square grid) and a slice of a larger mapped .npy each give
    every block's own `any` of the pixels given, not of the file's own order; a whole mapped .npy too (through its
    own mapping). Strips of 64 rows, blocks of 7 to 70 pixels."""
    monkeypatch.setattr(access, "STRIP_PX", 1)
    rng = np.random.default_rng(3)
    h = w = 150
    area = np.zeros((h + 9, w), bool)
    for _ in range(6):
        r, c = rng.integers(0, h, 2)
        area[r:r + 9, c:c + 5] = True
    raw = np.memmap(tmp_path / "raw.bin", dtype=bool, mode="w+", shape=(h, w))
    raw[:] = area[:h]
    np.save(tmp_path / "square.npy", area[:h])
    np.save(tmp_path / "taller.npy", area)
    square = np.load(tmp_path / "square.npy", mmap_mode="r")
    taller = np.load(tmp_path / "taller.npy", mmap_mode="r")
    for name, given in (("raw", raw), ("whole", square), ("upside down", square[::-1]), ("transposed", square.T),
                        ("slice", taller[9:])):
        assert isinstance(given, np.memmap), name
        pixels = np.asarray(given)
        for block in (7, 64, 70):
            want = np.array([[pixels[r:r + block, c:c + block].any() for c in range(0, w, block)]
                             for r in range(0, h, block)])
            assert np.array_equal(access._blocks_needed(given, h, w, block), want), (name, block)
    del raw, square, taller, given


def test_a_tiled_search_over_blocks_left_out(tmp_path, offline, monkeypatch):
    """E in a tiled search: a triangle in the made-up box of 3 km at 5 m in tiles, the access grid in blocks (a small
    budget of free memory) with the blocks outside the triangle left out: the tiles' lines and marks are those of the
    same tiled search with the grid at once, the blocks left out are named in the search's line, and no grid of the
    work folder is left after the tiles. The fixed term (search.ACCESS_FIXED_BYTES) set to 0: with it no grid this
    small is ever made in blocks (at once costs less), and the blocks, not the term, are what this test reads."""
    from rasterio.warp import transform
    monkeypatch.setattr(search, "ACCESS_FIXED_BYTES", 0)
    z = _rough(False)
    path = tmp_path / "rough.tif"
    _write_5m(path, z)
    corners = [(LEFT + 200, TOP - 2800), (LEFT + 2800, TOP - 2800), (LEFT + 200, TOP - 400), (LEFT + 200, TOP - 2800)]
    lon, lat = transform("EPSG:2180", "EPSG:4326", [x for x, _ in corners], [y for _, y in corners])
    triangle = {"type": "Polygon", "coordinates": [list(map(list, zip(lon, lat)))]}
    (tmp_path / "triangle.geojson").write_text(json.dumps({"type": "Feature", "properties": {}, "geometry": triangle}))
    params = SearchParams(elevation_file=str(path), area=str(tmp_path / "triangle.geojson"), resolution=5, nmpt="off",
                          water="off", fill_gaps="off", min_length=50, max_length=300, slope_threshold=55,
                          prominence_span=10, drop_radius=10, ortho="never", tile_size=800, name="tiled", access=True,
                          threads=1)  # today's way, one thread (access_way)
    tables, made = {}, []
    for name, free in (("at-once", 10 ** 12), ("blocks", 9_000_000)):
        monkeypatch.setattr(search, "available_memory", lambda free=free: free)
        events = []
        paths = search.Paths(str(tmp_path / name), str(tmp_path / name / "work"))
        os.makedirs(paths.work)
        plan = dataclasses.replace(search.plan_search(params, paths, lambda kind, text: events.append(str(text))),
                                   index_runs=False)
        assert plan.tiles and len(plan.tiles) > 1
        lines, run = search.search_lines(plan)
        made += [e for e in events if e.startswith("Access to anchors in ")]
        assert not glob.glob(os.path.join(paths.work, "*.npy"))
        c = lines.results.columns
        tables[name] = {k: c[k] for k in ("a1_xy", "a2_xy", "access1", "access2")}
    left = re.search(r"; (\d+) more blocks left out, outside the search area\)$", made[0]) if len(made) == 1 else None
    assert left and int(left.group(1)) > 0, made
    for k, v in tables["at-once"].items():
        assert len(v) > 20 and np.array_equal(v, tables["blocks"][k]), k


@pytest.mark.parametrize("where", ["flat lakes", "open ground", "a block"])
def test_a_failed_grid_lets_its_masks_go(tmp_path, monkeypatch, where):
    """When the grid in blocks fails (in the flat lakes' pass, in the open ground's regions, in a block), its masks'
    handles are let go, and in a block the result grid's too: while the exception is still held, every mask file of
    the work folder and access.npy can be removed (on Windows an open handle would refuse it), and a second grid in
    blocks into the same folder leaves only its access.npy; their removal stays the caller's, as after any failed
    search."""
    z = _lakes(_hills(300, 260, 5.0, 8)).astype(np.float32)

    class Boom(Exception):
        pass

    def boom(*a, **k):
        raise Boom

    monkeypatch.setattr(access, "STRIP_PX", 1)
    work = tmp_path / "work"
    with monkeypatch.context() as failing:
        if where == "flat lakes":
            failing.setattr(access, "_spread_flat", boom)
        elif where == "open ground":
            real = access._Regions._backward
            failing.setattr(access._Regions, "_backward",
                            lambda self: boom() if self.mask.path.endswith("access_og.npy") else real(self))
        else:
            failing.setattr(access, "_answers", boom)
        with pytest.raises(Boom) as held:
            access.block_grid(z, None, 5.0, None, str(work / "access.npy"), str(work), 100, alpine=True)
    masks = [p for p in os.listdir(work) if p.startswith("access_")]
    assert masks, os.listdir(work)
    for name in masks:  # the exception (and its frames) still held
        os.remove(work / name)
    if where == "a block":  # the result grid made before the blocks: let go as well
        assert "access.npy" in os.listdir(work)
        os.remove(work / "access.npy")
    assert held.value is not None
    assert os.listdir(work) == []
    access.block_grid(z, None, 5.0, None, str(work / "access.npy"), str(work), 100, alpine=True)
    assert os.listdir(work) == ["access.npy"]


# --- The blocks side by side (docs/search-limits/spec.md 5.5: block_grid's workers, access_grid's blocks from memory) ---

@pytest.mark.parametrize("case", list(GRID_CASES))
def test_side_by_side_gives_one_grids_answers(tmp_path, monkeypatch, case):
    """Blocks side by side at 2 and 3 workers, in files (access.block_grid) and from memory (access.access_grid with
    block_px: the grid-wide judgements held in memory), give access.access_grid's pixels on the grids where a
    grid-wide judgement decides answers (the test above: blocks of 60 pixels, the pass in strips of 64 rows, few flat
    heights gathered at a time), and the work folder holds the grid only."""
    z = GRID_CASES[case]()
    res = 5.0
    one = access.access_grid(z, None, res, alpine=True)
    monkeypatch.setattr(access, "STRIP_PX", 1)
    monkeypatch.setattr(access, "GATHER_PX", 5_000)
    for workers in (2, 3):
        work = tmp_path / f"work{workers}"
        done = access.block_grid(z, None, res, None, str(work / "access.npy"), str(work), 60, alpine=True,
                                 workers=workers)
        blocks = np.array(np.load(work / "access.npy", mmap_mode="r"))
        assert done["blocks"] > 50 and np.array_equal(blocks, one), (workers, int((blocks != one).sum()))
        assert os.listdir(work) == ["access.npy"]
        memory = access.access_grid(z, None, res, alpine=True, block_px=60, workers=workers)
        assert np.array_equal(memory, one), (workers, int((memory != one).sum()))


def _triangle(h: int, w: int) -> np.ndarray:
    """A triangle in the grid's south-west half (a polygon area in a wide box: many blocks hold none of it)."""
    rr, cc = np.mgrid[0:h, 0:w]
    return (rr > h // 8) & (cc > w // 10) & (rr * w > cc * h + h * w // 6)


def test_the_grid_is_the_same_for_any_number_of_workers(tmp_path):
    """One block side, 1, 2, 4 and 7 workers: the same file (access.block_grid, every byte of access.npy, with the
    search area and without it) and the same grid from memory, on whole metres (the smoothed open ground) and on float
    heights with lakes held as data."""
    for whole in (False, True):
        z = _lakes(_hills(400, 420, 5.0, 8))
        z = (np.round(z) if whole else z).astype(np.float32)
        area = _triangle(*z.shape)
        files, memory = {}, {}
        for workers in (1, 2, 4, 7):
            for name, needed in (("area", area), ("every", None)):
                work = tmp_path / f"w{int(whole)}{workers}{name}"
                access.block_grid(z, None, 5.0, None, str(work / "access.npy"), str(work), 50, alpine=True,
                                  needed=needed, workers=workers)
                files.setdefault(name, []).append((work / "access.npy").read_bytes())
                memory.setdefault(name, []).append(access.access_grid(z, None, 5.0, alpine=True, block_px=50,
                                                                      workers=workers, needed=needed))
        for name in files:
            assert all(f == files[name][0] for f in files[name]), (whole, name)
            assert all(np.array_equal(m, memory[name][0]) for m in memory[name]), (whole, name)
        assert (memory["area"][0] == access.NOT_COMPUTED).any() and not (memory["every"][0] == access.NOT_COMPUTED).any()


def test_blocks_side_by_side_leave_no_area_pixel_out(tmp_path):
    """An area in a wide box (a triangle): at every worker count, in files and from memory, every pixel of the area
    is computed and is the grid at once's, the blocks without a pixel of it are left out (access.NOT_COMPUTED), and
    the blocks' count and the blocks left out are those of the area's blocks' table."""
    z = _hills(400, 420, 5.0, 3).astype(np.float32)
    h, w = z.shape
    one = access.access_grid(z, None, 5.0, alpine=True)
    area = _triangle(h, w)
    table = access._blocks_needed(area, h, w, 40)
    computed = np.kron(table, np.ones((40, 40), bool))[:h, :w]
    assert 0 < table.sum() < table.size
    for workers in (1, 2, 4, 7):
        work = tmp_path / f"work{workers}"
        done = access.block_grid(z, None, 5.0, None, str(work / "access.npy"), str(work), 40, alpine=True,
                                 needed=area, workers=workers)
        assert done["blocks"] == table.sum() and done["left_out"] == table.size - table.sum()
        files = np.array(np.load(work / "access.npy", mmap_mode="r"))
        memory = access.access_grid(z, None, 5.0, alpine=True, block_px=40, workers=workers, needed=area)
        for got in (files, memory):
            assert not (got[area] == access.NOT_COMPUTED).any() and np.array_equal(got[area], one[area]), workers
            assert np.array_equal(got[computed], one[computed]) and (got[~computed] == access.NOT_COMPUTED).all()


def test_no_parallel_kernel_from_a_worker_thread(tmp_path, monkeypatch):
    """With access._stands_near (the one numba parallel kernel) made to raise when a thread other than the main one
    calls it, blocks at 3 workers in files and from memory pass and give the grid at once: the workers' walks take
    the one-thread twin _stands_near_one, and only they do; one worker (and the grid at once) keeps the parallel
    kernel on the caller's thread."""
    import threading
    z = _lakes(_hills(300, 320, 5.0, 5)).astype(np.float32)
    one = access.access_grid(z, None, 5.0, alpine=True)
    calls = {"parallel": set(), "one": set()}
    real_parallel, real_one = access._stands_near, access._stands_near_one

    def parallel(*a):
        if threading.current_thread() is not threading.main_thread():
            raise AssertionError("a numba parallel region started from a worker thread")
        calls["parallel"].add(threading.get_ident())
        return real_parallel(*a)

    def one_thread(*a):
        calls["one"].add(threading.get_ident())
        return real_one(*a)

    monkeypatch.setattr(access, "_stands_near", parallel)
    monkeypatch.setattr(access, "_stands_near_one", one_thread)
    work = tmp_path / "work"
    access.block_grid(z, None, 5.0, None, str(work / "access.npy"), str(work), 60, alpine=True, workers=3)
    assert np.array_equal(np.array(np.load(work / "access.npy", mmap_mode="r")), one)
    assert np.array_equal(access.access_grid(z, None, 5.0, alpine=True, block_px=60, workers=3), one)
    main = threading.main_thread().ident
    assert calls["one"] and main not in calls["one"] and not calls["parallel"], calls
    access.block_grid(z, None, 5.0, None, str(work / "access.npy"), str(work), 60, alpine=True, workers=1)
    assert calls["parallel"] == {main}


WORKQUEUE_SCRIPT = r"""
import sys, os, tempfile
sys.path.insert(0, sys.argv[1])
import numpy as np, numba
import access
from test_access_search import _hills, _lakes
z = _lakes(_hills(300, 320, 5.0, 5)).astype(np.float32)
one = access.access_grid(z, None, 5.0, alpine=True)  # the parallel kernel on the main thread: the layer starts
assert numba.threading_layer() == "workqueue", numba.threading_layer()
work = tempfile.mkdtemp(dir=sys.argv[2])
access.block_grid(z, None, 5.0, None, os.path.join(work, "access.npy"), work, 60, alpine=True, workers=3)
assert np.array_equal(np.load(os.path.join(work, "access.npy")), one)
assert np.array_equal(access.access_grid(z, None, 5.0, alpine=True, block_px=60, workers=3), one)
access.block_grid(z, None, 5.0, None, os.path.join(work, "access.npy"), work, 60, alpine=True, workers=1)
print("ok", numba.threading_layer())
"""


def test_access_blocks_under_workqueue(tmp_path):
    """Under numba's workqueue layer (which ends the process when two threads start a parallel region at once): the
    grid at once (its parallel kernel on the main thread, the layer checked), then blocks at 3 workers in files and
    from memory, then one worker again, in a subprocess: exit code 0 and the grid at once's pixels."""
    env = {**os.environ, "NUMBA_THREADING_LAYER": "workqueue", "NUMBA_NUM_THREADS": "4"}
    result = subprocess.run([sys.executable, "-c", WORKQUEUE_SCRIPT, REPO, str(tmp_path)],
                            cwd=os.path.join(REPO, "tests"), capture_output=True, text=True, encoding="utf-8",
                            timeout=900, env=env)
    assert result.returncode == 0 and "ok workqueue" in result.stdout, result.stdout + result.stderr


def test_a_failed_block_surfaces_and_lets_its_masks_go(tmp_path, monkeypatch):
    """A block that fails at 3 workers: the failure surfaces from access.block_grid (and from the blocks from memory),
    the blocks not started are dropped (fewer blocks begun than the grid has), and while the exception is still held
    every mask file of the work folder and access.npy can be removed (on Windows an open handle would refuse it); a
    second grid at 3 workers into the same folder then leaves only its access.npy."""
    import threading
    z = _lakes(_hills(300, 260, 5.0, 8)).astype(np.float32)

    class Boom(Exception):
        pass

    begun, lock, real = [], threading.Lock(), access._answers

    def failing(*a, **k):
        with lock:
            begun.append(1)
            first = len(begun) == 1
        if first:
            raise Boom
        return real(*a, **k)

    monkeypatch.setattr(access, "STRIP_PX", 1)
    work = tmp_path / "work"
    blocks = len(access._grid_blocks(*z.shape, 40)[0])
    with monkeypatch.context() as patch:
        patch.setattr(access, "_answers", failing)
        with pytest.raises(Boom) as held:
            access.block_grid(z, None, 5.0, None, str(work / "access.npy"), str(work), 40, alpine=True, workers=3)
        assert len(begun) < blocks, (len(begun), blocks)
        names = os.listdir(work)
        assert "access.npy" in names and any(p.startswith("access_") for p in names), names
        for name in names:  # the exception (and its frames) still held
            os.remove(work / name)
        assert held.value is not None and os.listdir(work) == []
        begun.clear()
        with pytest.raises(Boom):
            access.access_grid(z, None, 5.0, alpine=True, block_px=40, workers=3)
        assert len(begun) < blocks
    access.block_grid(z, None, 5.0, None, str(work / "access.npy"), str(work), 40, alpine=True, workers=3)
    assert os.listdir(work) == ["access.npy"]


def test_two_blocks_run_at_the_same_time(tmp_path, monkeypatch):
    """At 3 workers, in files and from memory, the first two blocks meet inside access._answers at a barrier of two
    (timed out after 60 s): it passes only when two blocks are inside at once, so a pool that runs one block at a
    time fails with a broken barrier, not by a measured time. The grid is still the grid at once."""
    import threading
    z = _lakes(_hills(300, 260, 5.0, 8)).astype(np.float32)
    one = access.access_grid(z, None, 5.0, alpine=True)
    real = access._answers

    def run(make):
        meet, lock, calls = threading.Barrier(2, timeout=60), threading.Lock(), []

        def meeting(*a, **k):
            with lock:
                calls.append(threading.get_ident())
                waits = len(calls) <= 2
            if waits:
                meet.wait()  # BrokenBarrierError when no second block comes in
            return real(*a, **k)

        with monkeypatch.context() as patch:
            patch.setattr(access, "_answers", meeting)
            grid = make()
        assert len(set(calls[:2])) == 2, calls
        return grid

    work = tmp_path / "work"
    run(lambda: access.block_grid(z, None, 5.0, None, str(work / "access.npy"), str(work), 60, alpine=True,
                                  workers=3))
    assert np.array_equal(np.array(np.load(work / "access.npy", mmap_mode="r")), one)
    assert np.array_equal(run(lambda: access.access_grid(z, None, 5.0, alpine=True, block_px=60, workers=3)), one)


def test_every_use_of_a_masks_handle_holds_its_lock(tmp_path):
    """access._Mask's handle is shared by the blocks side by side: a stand-in handle records, at every seek, read,
    write, flush and close, whether the mask's lock is held, and fails on one that is not; driven through write,
    rows, window, flush and close (and a read after close, which opens the file again)."""
    path = str(tmp_path / "mask.npy")
    mask = access._Mask(path, (37, 21))
    seen = []

    class Handle:
        def __init__(self, f):
            self._f = f

        def __getattr__(self, name):
            real = getattr(self._f, name)
            if name not in ("seek", "readinto", "read", "write", "flush", "close"):
                return real

            def call(*a, **k):
                seen.append((name, mask._lock.locked()))
                assert mask._lock.locked(), f"_Mask's handle: {name} without its lock"
                return real(*a, **k)
            return call

    real_open = access._Mask._file

    def wrapped(self):
        if self._f is None:
            self._f = Handle(open(self.path, "r+b"))
        return real_open(self)

    rows = np.random.default_rng(3).random((37, 21)) > 0.5
    access._Mask._file = wrapped
    try:
        mask.write(0, 37, rows)
        assert np.array_equal(mask.rows(5, 30), rows[5:30])
        assert np.array_equal(mask.window(2, 20, 3, 17), rows[2:20, 3:17])
        mask.flush()
        mask.close()
        assert np.array_equal(mask.rows(0, 37), rows)  # opened again through the stand-in
        mask.remove()
    finally:
        access._Mask._file = real_open
    names = {n for n, _ in seen}
    assert {"seek", "write", "readinto", "flush", "close"} <= names, seen
    assert all(held for _, held in seen), seen


def test_the_one_thread_kernel_answers_as_the_parallel_one():
    """access._stands_near_one (the worker threads') against access._stands_near (the parallel one) on the same
    arrays: several shapes and resolutions, random ground with heights on whole metres (so a difference falls on
    the band's bounds exactly), the answer only at the window's rim, nothing walkable, everything walkable and
    reached. They must stay in step: a drift of either fails here by name."""
    rng = np.random.default_rng(11)
    below, above = access.STAND_BELOW_M, access.STAND_ABOVE_M
    cases = []
    for h, w in ((1, 1), (2, 9), (7, 13), (40, 33), (97, 64)):
        z = rng.integers(-6, 7, (h, w)).astype(np.float32)
        cases.append((f"random {h}x{w}", rng.random((h, w)) > 0.4, rng.random((h, w)) > 0.3, z))
        cases.append((f"none {h}x{w}", np.zeros((h, w), bool), np.zeros((h, w), bool), z))
        cases.append((f"all {h}x{w}", np.ones((h, w), bool), np.ones((h, w), bool), z))
        rim = np.zeros((h, w), bool)
        rim[0, :] = rim[-1, :] = rim[:, 0] = rim[:, -1] = True
        cases.append((f"rim {h}x{w}", rim, rim.copy(), z))
    # the band's lower bound exactly: flat ground whose only reached ground within reach lies -below under it (rows
    # of -below) or past the band (columns of above + 0.5)
    z = np.zeros((30, 30), np.float32)
    z[::3, :] = -below
    z[:, ::4] = above + 0.5
    reached = (z == -below) | (z == above + 0.5)
    cases.append(("bounds", np.ones((30, 30), bool), reached, z))
    for res in (1.0, 2.0, 5.0):
        odr, odc = access._offsets(res)
        for name, walk, reached, z in cases:
            walk, reached, z = (np.ascontiguousarray(a) for a in (walk, reached, z))
            par = access._stands_near(reached, walk, z, odr, odc, below, above)
            one = access._stands_near_one(reached, walk, z, odr, odc, below, above)
            assert np.array_equal(par, one), (name, res, int((par != one).sum()))
    # not trivial: in the bounds case at 5 m (only the pixel itself in reach) the flat ground stands on nothing,
    # at 1 m on the ground just -below under it
    for res, flat in ((5.0, False), (1.0, True)):
        odr, odc = access._offsets(res)
        par = access._stands_near(reached, np.ones((30, 30), bool), z, odr, odc, below, above)
        assert bool(par[2, 1]) is flat, res


# The rule of the blocks side by side (search.access_way) on the grids it was measured on (rows, columns, metres a
# pixel, whole metres, the budget: RULE_BUDGET, the compute slot's budget the earlier builds were measured with,
# unless given), at the margin
# search.ACCESS_GAIN_MARGIN holds (0.20): (way, side, workers) at 1, 2, 4 and 7 workers. "the coast, a share of
# 9.0 GB" is the coast at EXAMPLE_BUDGET, a compute slot's share of the docs' example worker (two compute and two
# download slots of 20 GiB), which its whole grid fits at once in (blocks in files weighed against at once). A change
# of a constant of the rule changes this table (and the measurement behind it: docs/performance.md, "Blocks side by
# side"); the rule's own picks at the constants of the day are printed by `python tests/test_access_search.py`
# (rule_table below), to be checked against the measured ratios before they replace these
RULE_BUDGET = 5_630_000_000
EXAMPLE_BUDGET = search.slot_memory(search.Limits(compute_slots=2, download_slots=2), 20 * 1024 ** 3)
RULE_CASES = {
    "1 km circle": ((2601, 2601, 1.0, False), {1: ("once", None, 1), 2: ("once", None, 1),
                                               4: ("memory", 1301, 4), 7: ("memory", 1301, 4)}),
    "2 km circle": ((4601, 4601, 1.0, False), {1: ("once", None, 1), 2: ("once", None, 1),
                                               4: ("memory", 2301, 4), 7: ("memory", 2301, 4)}),
    "Gozo 1 m square": ((3601, 3601, 1.0, True), {1: ("once", None, 1), 2: ("once", None, 1),
                                                  4: ("blocks", 1801, 4), 7: ("blocks", 1801, 4)}),
    "steep square": ((7673, 7674, 1.0, False), {1: ("once", None, 1), 2: ("once", None, 1),
                                                4: ("memory", 3837, 4), 7: ("memory", 3837, 4)}),
    "the coast": ((8665, 14547, 1.0, True), {1: ("blocks", 8907, 1), 2: ("blocks", 4849, 2),
                                             4: ("blocks", 3637, 4), 7: ("blocks", 2425, 7)}),
    "the coast, a share of 9.0 GB": ((8665, 14547, 1.0, True, EXAMPLE_BUDGET),
                                     {1: ("once", None, 1), 2: ("once", None, 1),
                                      4: ("blocks", 3637, 4), 7: ("blocks", 4849, 6)}),
    "Gozo 2 m": ((4390, 8010, 2.0, True), {1: ("once", None, 1), 2: ("once", None, 1),
                                           4: ("blocks", 2003, 4), 7: ("blocks", 2670, 6)}),
}


def _rule_budget(shape: tuple) -> int:
    """A RULE_CASES grid's budget: its fifth value, else RULE_BUDGET."""
    return shape[4] if len(shape) > 4 else RULE_BUDGET


def rule_table() -> dict:
    """RULE_CASES's table as search.access_way picks it at the constants of the day (`python
    tests/test_access_search.py` prints it)."""
    return {case: {workers: tuple(search.access_way(_rule_plan(*shape[:3], _rule_budget(shape)), workers,
                                                    lambda whole=shape[3]: whole)[:3]) for workers in table}
            for case, (shape, table) in RULE_CASES.items()}


def _rule_plan(height: int, width: int, res: float, budget: int):
    """What search.access_way reads of a plan: its grid, its resolution, its budget (Plan.memory)."""
    from types import SimpleNamespace
    return SimpleNamespace(grid=SimpleNamespace(height=height, width=width), resolution=res, memory=budget,
                           params=SimpleNamespace(threads=None))


# Where the rule before blocks in files were weighed on grids made at once picked blocks from memory, the pick it
# keeps: (case, workers) -> (side, workers), over RULE_CASES at 1, 2, 3, 4, 5, 7, 8 and 16 workers (none at 1, 2, 3)
# and a float grid of 112 Mpx (10 603 x 10 604 at 1 m) at EXAMPLE_BUDGET, where blocks in files of 5302 px on 4
# workers were predicted faster and measured slower (the stage alone, development PC: from memory 14.4 s, in files
# 17.9 s)
MEMORY_PICKS = {
    **{("1 km circle", n): (1301, 4) for n in (4, 5, 7, 8, 16)},
    **{("2 km circle", n): (2301, 4) for n in (4, 5, 7, 8, 16)},
    **{("steep square", n): (3837, 4) for n in (4, 5, 7, 8, 16)},
    ("the coast, a share of 9.0 GB", 8): (2910, 8), ("the coast, a share of 9.0 GB", 16): (2910, 8),
    ("Gozo 2 m", 8): (2003, 8), ("Gozo 2 m", 16): (1602, 15),
}
FLOAT_112_MPX = (10603, 10604, 1.0, False)


def test_a_pick_from_memory_keeps_its_place():
    """Blocks in files are weighed on a grid made at once only where no way from memory is taken: every pick
    from memory of MEMORY_PICKS stays (the same side and workers), on RULE_CASES and on the float grid of 112 Mpx at 4
    workers; the other worker counts of RULE_CASES take no way from memory."""
    for case, (shape, _) in RULE_CASES.items():
        (height, width, res, whole), budget = shape[:4], _rule_budget(shape)
        for workers in (1, 2, 3, 4, 5, 7, 8, 16):
            way = search.access_way(_rule_plan(height, width, res, budget), workers, lambda: whole)
            expected = MEMORY_PICKS.get((case, workers))
            if expected:
                assert (way.way, way.block_px, way.workers) == ("memory", *expected), (case, workers, way)
            else:
                assert way.way != "memory", (case, workers, way)
    height, width, res, whole = FLOAT_112_MPX
    way = search.access_way(_rule_plan(height, width, res, EXAMPLE_BUDGET), 4, lambda: whole)
    assert (way.way, way.block_px, way.workers) == ("memory", 2651, 4), way


# Long grids made at once today (rows, columns, metres a pixel), the budgets they are pinned at, and the rule's pick at
# a search of 2 workers on whole metres and on float heights: a grid of 600 by 30 000 px at 1 m, the coast measured at
# 2 m (12 858 by 5 258 px) and the strip measured at 1 m (28 334 by 1 392 px; docs/performance.md, "Blocks in files
# where the grid fits at once"). The pins sit just under the margin (predicted 0.796 to 0.799) and are refreshed by
# hand when a constant of the rule changes: rule_table() does not print them
LONG_GRIDS = (
    ((600, 30000, 1.0), (RULE_BUDGET, EXAMPLE_BUDGET), ("blocks", 15000, 2), ("memory", 15000, 2)),
    ((12858, 5258, 2.0), (EXAMPLE_BUDGET,), ("blocks", 6429, 2), ("memory", 6429, 2)),
    ((28334, 1392, 1.0), (EXAMPLE_BUDGET,), ("blocks", 14167, 2), ("memory", 14167, 2)),
)


def test_two_blocks_in_files_at_two_workers_on_a_long_grid():
    """At a search of 2 workers a long whole-metre grid made at once today takes 2 blocks in files, one a worker
    (LONG_GRIDS); float heights take blocks from memory there; at 1 worker the grid stays at once."""
    for (height, width, res), budgets, whole_way, float_way in LONG_GRIDS:
        for budget in budgets:
            plan = _rule_plan(height, width, res, budget)
            assert search._access_block_px(plan) is None, (height, width, budget)  # made at once today
            for whole, expected in ((True, whole_way), (False, float_way)):
                way = search.access_way(plan, 2, lambda: whole)
                assert tuple(way[:3]) == expected, (height, width, budget, whole, way)
                assert way.predicted <= 1 - search.ACCESS_GAIN_MARGIN and way.count <= budget
                assert tuple(search.access_way(plan, 1, lambda: whole)[:3]) == ("once", None, 1), \
                    (height, width, budget, whole)


@pytest.mark.parametrize("case", list(RULE_CASES))
def test_the_rule_of_the_blocks(case):
    """search.access_way's choice on the measured grids at 1, 2, 4 and 7 workers (RULE_CASES, at the margin search.py
    holds): today's way at one worker; where the grid is made at once today blocks from memory, and blocks in files
    only where no way from memory is taken (MEMORY_PICKS names where one is); in blocks today, blocks in files. Then at
    the margin the rule has (search.ACCESS_GAIN_MARGIN): a way side by side only with a predicted gain of at least that
    margin, inside the budget, and the fastest predicted of the ways the rule weighs; whole_metres() asked at most
    once."""
    shape, table = RULE_CASES[case]
    (height, width, res, whole), budget = shape[:4], _rule_budget(shape)
    for workers, expected in table.items():
        way = search.access_way(_rule_plan(height, width, res, budget), workers, lambda: whole)
        assert (way.way, way.block_px, way.workers) == expected, (case, workers, way)
    today = search._access_block_px(_rule_plan(height, width, res, budget))
    for workers in (1, 2, 3, 4, 5, 7, 8, 16):
        asked = []
        way = search.access_way(_rule_plan(height, width, res, budget), workers, lambda: asked.append(1) or whole)
        assert len(asked) <= 1 and way.workers <= workers
        if way.workers == 1:
            assert (way.way, way.block_px, way.predicted) == ("once" if today is None else "blocks", today, 1.0)
            continue
        assert way.way == ("memory" if today is None and (case, workers) in MEMORY_PICKS else "blocks"), \
            (case, workers, way)
        assert way.predicted <= 1 - search.ACCESS_GAIN_MARGIN
        assert way.count <= budget and way.block_px >= math.ceil(search.ACCESS_BLOCK_MIN_M / res)
        if today is not None:
            assert way.block_px <= today


def test_the_rule_never_plans_beyond_the_searchs_budget():
    """No way side by side the rule takes counts more than the search's budget (search._access_budget: here
    Plan.memory) or is slower than today's by the rule's own prediction: every grid of RULE_CASES, every worker count
    from 1 to 12, whole metres or not, and a ladder of budgets from 0.25 GB to 64 GB. Its count is the bytes it would
    hold (ACCESS_MEMORY_AREA_BYTES or ACCESS_AREA_BYTES a pixel of the grid, ACCESS_FIXED_BYTES and a window a
    worker); one worker is today's way, which _check_access judges as before. No blocks from memory for a grid of
    2^31 pixels or more. Where the grid is made in blocks today, blocks no larger than today's side (a narrow grid,
    10 km by 1 km at 0.5 m, where a larger side would fit the budget with two windows)."""
    budgets = [int(0.25e9 * 2 ** (k / 2)) for k in range(17)]
    grids = [shape[:3] for shape, _ in RULE_CASES.values()] + [(48000, 48000, 1.0), (1200, 900, 5.0),
                                                               (2000, 20000, 0.5)]
    taken = 0
    for height, width, res in grids:
        for budget in budgets:
            for workers in range(1, 13):
                for whole in (False, True):
                    plan = _rule_plan(height, width, res, budget)
                    way = search.access_way(plan, workers, lambda: whole)
                    assert way.predicted <= 1.0, (height, width, budget, workers, way)
                    today = search._access_block_px(plan)
                    if today is not None and way.way == "blocks":
                        assert way.block_px <= today, (height, width, budget, workers, way, today)
                    if way.workers > 1:
                        taken += 1
                        assert way.count <= budget, (height, width, budget, workers, way)
                        assert way.predicted <= 1 - search.ACCESS_GAIN_MARGIN
                    if height * width >= access.WALK_PX_MAX:
                        assert way.way != "memory"
    assert taken > 100  # the ladder reaches ways side by side


# The stage's measured peak above its start (the largest of the private bytes and the working set, sampled and the
# OS's own, over the runs of tools/perf_access.py `ways`, development PC) for every way of RULE_CASES's table, with
# the day it was measured: (case, way, side, workers) -> bytes. The coast's blocks of 4849 px on 6 workers: the access
# stage of a whole search taking that way (its private bytes and working set sampled every 0.2 s, the largest of
# three runs), as `ways` did not run it
MEASURED_PEAKS = {
    ("1 km circle", "once", None, 1): (212_508_672, "2026-12-03"),
    ("1 km circle", "memory", 1301, 4): (408_403_968, "2026-12-06"),
    ("2 km circle", "once", None, 1): (661_164_032, "2026-12-03"),
    ("2 km circle", "memory", 2301, 4): (985_206_784, "2026-12-03"),
    ("Gozo 1 m square", "once", None, 1): (547_504_128, "2026-12-03"),
    ("Gozo 1 m square", "blocks", 1801, 4): (759_857_152, "2026-12-09"),
    ("steep square", "once", None, 1): (1_831_624_704, "2026-12-06"),
    ("steep square", "memory", 3837, 4): (2_367_782_912, "2026-12-06"),
    ("the coast", "blocks", 8907, 1): (3_612_303_360, "2026-12-06"),
    ("the coast", "blocks", 4849, 2): (2_632_765_440, "2026-12-06"),
    ("the coast", "blocks", 3637, 4): (3_043_909_632, "2026-12-06"),
    ("the coast", "blocks", 2425, 7): (2_840_686_592, "2026-12-06"),
    ("the coast, a share of 9.0 GB", "once", None, 1): (5_307_027_456, "2026-12-09"),
    ("the coast, a share of 9.0 GB", "blocks", 3637, 4): (3_061_518_336, "2026-12-09"),
    ("the coast, a share of 9.0 GB", "blocks", 4849, 6): (5_247_590_400, "2026-12-11"),
    ("Gozo 2 m", "once", None, 1): (1_481_097_216, "2026-12-03"),
    ("Gozo 2 m", "blocks", 2003, 4): (912_879_616, "2026-12-09"),
    ("Gozo 2 m", "blocks", 2670, 6): (1_478_447_104, "2026-12-09"),
}
# The grid-wide part of blocks from memory, its private bytes a pixel of the grid at their highest (2026-12-03: the
# Gozo 1 m square, whole metres; 19.1 on float heights), and the grid-wide pass's own memory in blocks (2026-11-26,
# docs/performance.md "The rule's constants": 117 MB at the highest)
MEASURED_MEMORY_PASS_PX = 22.2
MEASURED_PASS_OWN = 117_000_000


def test_the_count_covers_the_measured_peaks():
    """The bytes access_way counts for each way of RULE_CASES's table are at least the stage's measured peak with
    that way (MEASURED_PEAKS), and made of the terms docs/search-limits/spec.md 5.5 names, each in its place:
    ACCESS_WINDOW_BYTES a pixel of the grid at once; in blocks ACCESS_MEMORY_AREA_BYTES (from memory) or
    ACCESS_AREA_BYTES (in files) a pixel of the grid, ACCESS_FIXED_BYTES and ACCESS_WINDOW_BYTES a pixel of the
    largest windows, one a worker. Each constant is at least its measured part (ACCESS_MEMORY_AREA_BYTES the
    grid-wide part from memory, ACCESS_FIXED_BYTES the pass's own memory). A way the table takes that was never
    measured fails here: measure it first."""
    import access
    assert search.ACCESS_MEMORY_AREA_BYTES >= MEASURED_MEMORY_PASS_PX
    assert search.ACCESS_FIXED_BYTES >= MEASURED_PASS_OWN
    for case, (shape, table) in RULE_CASES.items():
        height, width, res, whole = shape[:4]
        for workers in table:
            way = search.access_way(_rule_plan(height, width, res, _rule_budget(shape)), workers, lambda: whole)
            key = (case, way.way, way.block_px, way.workers)
            assert key in MEASURED_PEAKS, f"{key}: a way never measured"
            assert way.count >= MEASURED_PEAKS[key][0], (key, way.count, MEASURED_PEAKS[key])
            pixels = height * width
            if way.way == "once":
                terms = pixels * search.ACCESS_WINDOW_BYTES
            else:
                windows = search._access_windows(height, width, way.block_px, access.margin_px(res))
                area = {"memory": search.ACCESS_MEMORY_AREA_BYTES, "blocks": search.ACCESS_AREA_BYTES}[way.way]
                terms = (pixels * area + search.ACCESS_FIXED_BYTES
                         + sum(sorted(windows, reverse=True)[:way.workers]) * search.ACCESS_WINDOW_BYTES)
            assert way.count == terms, (key, way.count, terms)


@pytest.mark.parametrize("numba_threads, expected", [(2, {None: 1, 1: 1, 3: 2, 16: 2}),
                                                     (8, {None: 7, 1: 1, 3: 3, 16: 8})])
def test_the_blocks_workers_come_from_the_search_threads(monkeypatch, numba_threads, expected):
    """search._access_workers, the workers search.access_way takes when it is not given them (docs/search-limits/
    spec.md 5.5): search.line_threads(plan.params) (--threads; no container here), else numba's threads less one,
    and never more than numba's threads. Written out for numba at 2 (CI's Tests job) and at 8 threads."""
    import numba
    from types import SimpleNamespace
    monkeypatch.setattr(numba.config, "NUMBA_NUM_THREADS", numba_threads)
    monkeypatch.setattr(search, "cgroup_limits", lambda root=None: SimpleNamespace(cpus=None, memory=None))
    for threads, workers in expected.items():
        plan = SimpleNamespace(params=SimpleNamespace(threads=threads))
        assert search._access_workers(plan) == workers, (numba_threads, threads)


def _wide_scene(folder, whole: bool = False):
    """Made-up hills of 12 km at 20 m (600 x 600 pixels; access.margin_px 33) and a square area inside them: a grid
    wide against the access mark's margin, so that search.access_way takes blocks side by side at 3 or more threads.
    whole: the heights rounded to whole metres (the rule then weighs blocks in files against the grid at once).
    (elevation file, area file)."""
    import rasterio as rio
    from rasterio.transform import from_origin
    path = os.path.join(str(folder), "hills-whole.tif" if whole else "hills.tif")
    heights = _hills(600, 600, 20.0, 5)
    with rio.open(path, "w", driver="GTiff", width=600, height=600, count=1, dtype="float32", crs="EPSG:2180",
                  transform=from_origin(LEFT, TOP, 20, 20), nodata=np.nan) as dst:
        dst.write((np.round(heights) if whole else heights).astype(np.float32), 1)
    import pathlib
    area = _square(pathlib.Path(str(folder)) / "hills.geojson", LEFT + 400, TOP - 11600, LEFT + 11600, TOP - 400)
    return path, area


def _rule_at_the_search_threads(ways: list, events: list = None):
    """search.access_way as _access_grid asks it, each answer recorded in `ways` (and "access_way" in `events`), its
    workers the search's --threads instead of _access_workers' (which caps them at numba's threads: 2 on CI's Tests
    job, NUMBA_NUM_THREADS=2, where the rule keeps the grid at once on _wide_scene at the margin 0.20). The blocks'
    workers are Python threads running the one-thread kernel and need no numba threads, so a test that needs blocks
    side by side gets them on every machine; the rule itself is the real one."""
    real = search.access_way

    def way(plan, workers=None, *args, **values):
        if events is not None:
            events.append("access_way")
        ways.append(real(plan, plan.params.threads if workers is None else workers, *args, **values))
        return ways[-1]
    return way


def _side_by_side_text(ways, threads) -> str:
    """The text of an assert that needs blocks side by side on _wide_scene at `threads`."""
    return (f"the rule must take blocks side by side (2 or more workers) on _wide_scene at {threads} threads, at the "
            f"margin {search.ACCESS_GAIN_MARGIN}: it took {[(w.way, w.block_px, w.workers) for w in ways]}")


def _wide_params(folder, whole: bool = False, **values) -> SearchParams:
    """A tiled search of _wide_scene with --access (tiles of 6 km); whole: its heights whole metres."""
    path, area = _wide_scene(folder, whole)
    return SearchParams(**{"elevation_file": path, "area": area, "resolution": 20, "nmpt": "off", "water": "off",
                           "fill_gaps": "off", "ortho": "never", "min_length": 60, "max_length": 300,
                           "slope_threshold": 40, "prominence_span": 10, "drop_radius": 40, "tile_size": 6000,
                           "access": True, **values})


def test_a_tiled_search_marks_the_same_ends_at_any_threads(tmp_path, offline, monkeypatch):
    """A tiled search with --access at 1 and at 4 threads: at 4 search.access_way makes the access grid in blocks
    side by side (from memory, 2 or more workers), at 1 at once; the two runs' CSV exports are equal byte for byte,
    and so are the found lines' anchors and access1, access2 of every line."""
    ways = []
    monkeypatch.setattr(search, "access_way", _rule_at_the_search_threads(ways))
    tables, exports = {}, {}
    for threads in (1, 4):
        paths = search.Paths(str(tmp_path / f"t{threads}"), str(tmp_path / f"t{threads}" / "work"))
        os.makedirs(paths.work)
        plan = dataclasses.replace(search.plan_search(_wide_params(tmp_path, threads=threads), paths,
                                                      lambda kind, text: None), index_runs=False)
        assert plan.tiles and len(plan.tiles) > 1
        lines, _ = search.search_lines(plan)
        c = lines.results.columns
        tables[threads] = {k: np.array(c[k]) for k in ("a1_xy", "a2_xy", "access1", "access2")}
        del c
        exports[threads] = _saved_export(plan, lines, tmp_path / f"t{threads}" / "runs" / "wide")
        del lines
    assert [(w.way, w.workers) for w in ways][0] == ("once", 1)
    assert ways[1].way == "memory" and ways[1].workers >= 2, _side_by_side_text(ways[1:], 4)
    for k, v in tables[1].items():
        assert len(v) > 20 and np.array_equal(v, tables[4][k]), k
    assert len(np.unique(tables[1]["access1"])) >= 2  # marks of more than one kind
    assert exports[1].count(b"\n") > 20 and exports[1] == exports[4]


def _saved_export(plan, lines, folder) -> bytes:
    """The search's run saved under `folder` (one id, name and time for every run) and its CSV export."""
    folder.mkdir(parents=True)
    search.save_run(plan, lines, {"id": "wide", "path": str(folder), "created": datetime(2026, 12, 6), "name": "wide"})
    return _export(folder)


@pytest.mark.parametrize("tile_size", [6000, 20000], ids=["tiled", "one grid"])
def test_blocks_in_files_where_the_grid_fits_at_once(tmp_path, offline, monkeypatch, tile_size):
    """A search whose access grid fits at once (_access_block_px None) on whole-metre heights: at 4 threads
    search.access_way takes blocks in files side by side (blocks from memory lose there: their grid-wide part on
    whole metres, asked through the real access._whole_metres_rows), at 1 thread the grid at once; the two runs' CSV
    exports are equal byte for byte, and so are the lines' anchors and access1, access2. Tiled (tiles of 6 km) and
    as one grid. The rule is the real one, its workers the search's --threads (_rule_at_the_search_threads)."""
    ways, today, real_block_px = [], [], search._access_block_px
    monkeypatch.setattr(search, "access_way", _rule_at_the_search_threads(ways))
    monkeypatch.setattr(search, "_access_block_px", lambda plan: today.append(real_block_px(plan)) or today[-1])
    tables, exports = {}, {}
    for threads in (1, 4):
        paths = search.Paths(str(tmp_path / f"t{threads}"), str(tmp_path / f"t{threads}" / "work"))
        os.makedirs(paths.work)
        plan = dataclasses.replace(search.plan_search(_wide_params(tmp_path, True, threads=threads,
                                                                   tile_size=tile_size), paths,
                                                      lambda kind, text: None), index_runs=False)
        assert bool(plan.tiles) == (tile_size == 6000)
        lines, _ = search.search_lines(plan)
        c = lines.results.columns
        tables[threads] = {k: np.array(c[k]) for k in ("a1_xy", "a2_xy", "access1", "access2")}
        del c
        exports[threads] = _saved_export(plan, lines, tmp_path / f"t{threads}" / "runs" / "wide")
        del lines
    assert today and all(side is None for side in today), today  # the grid fits at once: today's way is at once
    assert [(w.way, w.workers) for w in ways][0] == ("once", 1)
    assert ways[1].way == "blocks" and ways[1].workers >= 2, _side_by_side_text(ways[1:], 4)
    for k, v in tables[1].items():
        assert len(v) > 20 and np.array_equal(v, tables[4][k]), k
    assert len(np.unique(tables[1]["access1"])) >= 2  # marks of more than one kind
    assert exports[1].count(b"\n") > 20 and exports[1] == exports[4]


WORKQUEUE_SEARCH = r"""
import os, sys
sys.path.insert(0, sys.argv[1])
sys.path.insert(0, os.path.join(sys.argv[1], "tests"))
import dataclasses
import numba
import search
from test_access_search import _wide_params
ways, real = [], search.access_way
search.access_way = lambda plan, *a, **k: ways.append(real(plan, *a, **k)) or ways[-1]
paths = search.Paths(os.path.join(sys.argv[2], "run"), os.path.join(sys.argv[2], "run", "work"))
os.makedirs(paths.work)
plan = dataclasses.replace(search.plan_search(_wide_params(sys.argv[2], threads=3), paths, lambda kind, text: None),
                           index_runs=False)
lines, _ = search.search_lines(plan)
assert numba.threading_layer() == "workqueue", numba.threading_layer()
assert ways and ways[0].workers >= 2, ways
from test_access_search import _saved_export
from pathlib import Path
export = _saved_export(plan, lines, Path(sys.argv[2]) / "runs" / "wide")
with open(os.path.join(sys.argv[2], "lines.csv"), "wb") as f:
    f.write(export)
print("ok workqueue", ways[0].way, ways[0].workers, len(lines.results.columns["access1"]))
"""


def test_a_search_with_access_blocks_under_workqueue(tmp_path, offline):
    """A whole tiled search with --access at 3 threads under numba's workqueue layer (which ends the process when two
    threads start a parallel region at once), in a subprocess: search.access_way takes blocks side by side, the
    pair search runs on the layer after them, exit code 0, and the run's CSV export is the pinned one: that of the
    same search at one thread on the default layer (the grid at once), byte for byte."""
    env = {**os.environ, **OFFLINE_ENV, "NUMBA_THREADING_LAYER": "workqueue", "NUMBA_NUM_THREADS": "4"}
    result = subprocess.run([sys.executable, "-c", WORKQUEUE_SEARCH, REPO, str(tmp_path)],
                            cwd=os.path.join(REPO, "tests"), capture_output=True, text=True, encoding="utf-8",
                            timeout=900, env=env)
    assert result.returncode == 0 and "ok workqueue" in result.stdout, result.stdout + result.stderr
    paths = search.Paths(str(tmp_path / "one"), str(tmp_path / "one" / "work"))
    os.makedirs(paths.work)
    plan = dataclasses.replace(search.plan_search(_wide_params(tmp_path, threads=1), paths, lambda kind, text: None),
                               index_runs=False)
    lines, _ = search.search_lines(plan)
    pinned = _saved_export(plan, lines, tmp_path / "one" / "runs" / "wide")
    assert pinned.count(b"\n") > 20 and (tmp_path / "lines.csv").read_bytes() == pinned


def test_the_rule_is_asked_inside_step_2(tmp_path, offline, monkeypatch):
    """_access_grid sets its step ("Step 2/...: access to anchors") before it asks search.access_way, so the rule's
    own passes over the grid (_whole_metres_rows) are booked to step 2 (jobs.StepClock), not to the step before: an
    untiled search at 3 threads, where the rule asks whether the heights are whole metres (blocks from memory are
    predicted to gain), and that pass comes after the step's text."""
    import access
    events, ways, real_step, real_whole = [], [], search.progress.set_step, access._whole_metres_rows
    monkeypatch.setattr(search, "access_way", _rule_at_the_search_threads(ways, events))
    monkeypatch.setattr(search.progress, "set_step", lambda text: events.append(text) or real_step(text))
    monkeypatch.setattr(access, "_whole_metres_rows",
                        lambda *a, **k: events.append("_whole_metres_rows") or real_whole(*a, **k))
    paths = search.Paths(str(tmp_path / "run"), str(tmp_path / "run" / "work"))
    os.makedirs(paths.work)
    plan = dataclasses.replace(search.plan_search(_wide_params(tmp_path, threads=3, tile_size=20000), paths,
                                                  lambda kind, text: None), index_runs=False)
    assert not plan.tiles
    search.search_lines(plan)
    assert "_whole_metres_rows" in events, f"the rule never asked whether the heights are whole metres: {ways}"
    step = next(at for at, event in enumerate(events) if event.endswith("access to anchors"))
    assert step < events.index("access_way") < events.index("_whole_metres_rows"), events
    assert events[events.index("access_way") - 1] == events[step], events


def test_warm_up_compiles_the_side_by_side_kernel(tmp_path, monkeypatch):
    """warmup.run makes an access grid in blocks side by side on two workers, so that access._stands_near_one (a
    worker thread's kernel) is compiled by the warm-up, not by the first search that takes blocks side by side: the
    kernel is called on access.py's pool threads during the warm-up (with --access's at-once grid too)."""
    import threading

    import warmup
    threads, real = set(), access._stands_near_one

    def one(*a):
        threads.add(threading.current_thread().name)
        return real(*a)

    monkeypatch.setattr(access, "_stands_near_one", one)
    warmup.run(str(tmp_path / "warm"))
    assert threads and all(name.startswith(access.BLOCK_THREAD + "_") for name in threads), threads


def test_a_polygon_in_a_wide_box(tmp_path, offline, monkeypatch):
    """E through the search: a triangle in the made-up box of 3 km at 5 m, the access grid in blocks of 300 m with
    the blocks outside the triangle left out: the lines and their marks are those of the grid at once, and the blocks
    left out are named in the search's line."""
    from rasterio.warp import transform
    z = _rough(False)
    path = tmp_path / "rough.tif"
    _write_5m(path, z)
    corners = [(LEFT + 200, TOP - 2800), (LEFT + 2800, TOP - 2800), (LEFT + 200, TOP - 400), (LEFT + 200, TOP - 2800)]
    lon, lat = transform("EPSG:2180", "EPSG:4326", [x for x, _ in corners], [y for _, y in corners])
    triangle = {"type": "Polygon", "coordinates": [list(map(list, zip(lon, lat)))]}
    (tmp_path / "triangle.geojson").write_text(json.dumps({"type": "Feature", "properties": {}, "geometry": triangle}))
    params = SearchParams(elevation_file=str(path), area=str(tmp_path / "triangle.geojson"), resolution=5, nmpt="off",
                          water="off", fill_gaps="off", min_length=50, max_length=300, slope_threshold=55,
                          prominence_span=10, drop_radius=10, ortho="never", name="triangle", access=True, threads=1)
    tables, made = {}, []
    for name, block in (("one", None), ("blocks", 60)):
        events = []
        monkeypatch.setattr(search, "_access_block_px", lambda plan, block=block: block)
        paths = search.Paths(str(tmp_path / name), str(tmp_path / name / "work"))
        os.makedirs(paths.work)
        plan = search.plan_search(params, paths, lambda kind, text: events.append(str(text)))
        assert not plan.tiles
        lines = search.find_lines(plan, search.prepare_data(plan))
        tables[name] = {k: lines.results.columns[k] for k in ("a1_xy", "a2_xy", "access1", "access2")}
        made += [e for e in events if e.startswith("Access to anchors in ")]
    left = re.search(r"^Access to anchors in (\d+) blocks of 300 m \(the memory: [0-9.]+ Mpx a window; (\d+) more "
                     r"blocks left out, outside the search area\)$", made[0]) if len(made) == 1 else None
    assert left and int(left.group(1)) > 20 and int(left.group(2)) > 5, made
    for k, v in tables["one"].items():
        assert len(v) > 20 and np.array_equal(v, tables["blocks"][k]), k


@pytest.mark.parametrize("whole", [False, True], ids=["float", "whole-metres"])
def test_the_masks_files_are_bits(tmp_path, monkeypatch, whole):
    """The grid-wide masks of access.block_grid (the water with the lakes, the flat mask, the open ground, on whole
    metres the smoothed open ground) are files of one bit a pixel, rows packed to whole bytes, and their .npy header:
    each one's size when it is removed, on a grid 421 pixels wide (no multiple of 8)."""
    z = _lakes(_hills(400, 421, 5.0, 8))
    z = (np.round(z) if whole else z).astype(np.float32)
    h, w = z.shape
    sizes, real_remove = {}, access._remove

    def remove(path):
        if os.path.exists(path):
            sizes[os.path.basename(path)] = os.path.getsize(path)
        real_remove(path)

    monkeypatch.setattr(access, "_remove", remove)
    work = tmp_path / "work"
    access.block_grid(z, None, 5.0, None, str(work / "access.npy"), str(work), 100, alpine=True)
    masks = {k: v for k, v in sizes.items() if k != access.REGIONS_FILE}
    want = {"access_water.npy", "access_og.npy"} | ({"access_og2.npy"} if whole else {"access_flat.npy"})
    assert set(masks) == want, masks
    for name, size in masks.items():
        assert h * -(-w // 8) < size <= h * -(-w // 8) + 128, (name, size)
    assert os.listdir(work) == ["access.npy"]


def test_a_walk_too_large_is_refused(tmp_path, monkeypatch):
    """A grid at once, or a block's window, of access.WALK_PX_MAX pixels or more is refused (the walk's int32
    indices); the search's block rule keeps every window under it."""
    monkeypatch.setattr(access, "WALK_PX_MAX", 400)
    z = _hills(30, 30, 5.0, 3).astype(np.float32)
    with pytest.raises(ValueError):
        access.access_grid(z, None, 5.0)
    with pytest.raises(ValueError):
        access.block_grid(z, None, 5.0, None, str(tmp_path / "a.npy"), str(tmp_path), 10)
    small = z[:19, :20]
    assert access.access_grid(small, None, 5.0).shape == small.shape


def test_blocks_from_the_free_memory(tmp_path, offline, monkeypatch):
    """Without Plan.memory (the command line) the access grid's budget is the memory free (search.available_memory):
    a small one gives blocks, the same answers as at once (E: inside the search area; the blocks without it hold
    access.NOT_COMPUTED, and the same grid made whole by a direct call is the grid at once). The fixed term
    (search.ACCESS_FIXED_BYTES) set to 0, as in test_a_tiled_search_over_blocks_left_out: a grid this small gets
    blocks only without it."""
    monkeypatch.setattr(search, "ACCESS_FIXED_BYTES", 0)
    z = _rough(False)
    path = tmp_path / "rough.tif"
    _write_5m(path, z)
    params = SearchParams(elevation_file=str(path), northing=TOP - 1500, easting=LEFT + 1500, radius=1400,
                          resolution=5, nmpt="off", water="off", fill_gaps="off", min_length=50, max_length=300,
                          slope_threshold=55, prominence_span=10, drop_radius=10, ortho="never", name="free",
                          access=True, threads=1)  # threads=1: today's way (access_way)
    grids = {}
    for name, free in (("at-once", 10 ** 12), ("blocks", 12_000_000)):
        monkeypatch.setattr(search, "available_memory", lambda free=free: free)
        events = []
        paths = search.Paths(str(tmp_path / name), str(tmp_path / name / "work"))
        os.makedirs(paths.work)
        plan = search.plan_search(params, paths, lambda kind, text: events.append(str(text)))
        assert plan.memory is None
        data = search.prepare_data(plan)
        grids[name] = np.array(search._access_grid(plan, data))
        made = [e for e in events if e.startswith("Access to anchors in ")]
        assert bool(made) == (name == "blocks"), made
        if name == "blocks":
            mask = np.array(data.mask, bool)  # the search area: the blocks without it left out (E)
            work = tmp_path / "direct"  # the same grid whole: a direct call without the area
            access.block_grid(data.elevation, data.water, plan.resolution, data.filled_pixels(),
                              str(work / "access.npy"), str(work), search._access_block_px(plan), alpine=True)
            grids["direct"] = np.array(np.load(work / "access.npy", mmap_mode="r"))
        del data
    assert np.array_equal(grids["at-once"], grids["direct"])
    left_out = grids["blocks"] == access.NOT_COMPUTED  # E: equal inside the area, 255 or equal outside it
    assert not (mask & left_out).any()
    assert np.array_equal(grids["at-once"][~left_out], grids["blocks"][~left_out])


def _write_5m(path, z):
    import rasterio as rio
    from rasterio.transform import from_origin
    with rio.open(path, "w", driver="GTiff", width=z.shape[1], height=z.shape[0], count=1, dtype="float32",
                  crs="EPSG:2180", transform=from_origin(LEFT, TOP, 5, 5), nodata=np.nan) as dst:
        dst.write(z, 1)


def test_a_tiled_search_in_blocks(tmp_path, offline, monkeypatch):
    """A tiled search whose access grid is made in blocks (a small budget of free memory) gives the lines and marks of
    the same tiled search with the grid at once; no grid of the work folder is left after the tiles. The fixed term
    (search.ACCESS_FIXED_BYTES) set to 0, as in test_a_tiled_search_over_blocks_left_out: a grid this small gets
    blocks only without it."""
    monkeypatch.setattr(search, "ACCESS_FIXED_BYTES", 0)
    z = _rough(False)
    path = tmp_path / "rough.tif"
    _write_5m(path, z)
    area = _square(tmp_path / "square.geojson", LEFT + 300, TOP - 2700, LEFT + 2700, TOP - 300)
    params = SearchParams(elevation_file=str(path), area=area, resolution=5, nmpt="off", water="off",
                          fill_gaps="off", min_length=50, max_length=300, slope_threshold=55, prominence_span=10,
                          drop_radius=10, ortho="never", tile_size=800, name="tiled", access=True, threads=1)
    tables = {}
    for name, free in (("at-once", 10 ** 12), ("blocks", 9_000_000)):
        monkeypatch.setattr(search, "available_memory", lambda free=free: free)
        events = []
        paths = search.Paths(str(tmp_path / name), str(tmp_path / name / "work"))
        os.makedirs(paths.work)
        plan = dataclasses.replace(search.plan_search(params, paths, lambda kind, text: events.append(str(text))),
                                   index_runs=False)
        assert plan.tiles and len(plan.tiles) > 1
        lines, run = search.search_lines(plan)
        made = [e for e in events if e.startswith("Access to anchors in ")]
        assert bool(made) == (name == "blocks"), made
        assert not glob.glob(os.path.join(paths.work, "*.npy"))
        c = lines.results.columns
        tables[name] = {k: c[k] for k in ("a1_xy", "a2_xy", "access1", "access2")}
    for k, v in tables["at-once"].items():
        assert len(v) > 20 and np.array_equal(v, tables["blocks"][k]), k


# The seed of the 2 % sample (search.sample_estimate) in test_the_access_stage_after_the_estimate. The app's default,
# the first 8 hex digits of the search's hash, holds the scene's path in pytest's temporary folder, so the sample
# changed from run to run. A sample whose every anchor starts no line estimates 0: the estimate refuses nothing, the
# search computes the access grid and is refused later (too_many_lines_early), and the test fails. Counted exactly
# (2026-12-06, from the lines each open anchor starts): one grid draws 11 of 560 anchors, 272 of which start no line,
# so about 1 run in 3 100 failed (C(272, 11) / C(560, 11) = 3.2e-4); the tiles draw from tiles 1, 4 and 7 only (4 of
# 198, 5 of 228, 2 of 122; 99, 106 and 61 start no line), all three counting 0 in about 1 run in 3 200 (3.1e-4).
# Seeds 2597 (one grid) and 1896 (tiles) are such seeds: each failed 5 runs of 5 in a scratch copy. Seeds 0-199 all
# pass both (one grid's estimates 5 142 to 54 524; the search finds 31 774 lines, the tiles 30 952). Seed 20: 9 of
# one grid's 11 anchors start lines (estimate 49 331), and of the tiles' 4, 3 and 1 (tile 1 alone passes the limit,
# so the tiled estimate stops with 7 tiles left). A change of the scene, of the anchors or of numpy's permutation
# stream draws other anchors: the seed then fails with about the same chance, and if it does, in every run.
ESTIMATE_SEED = 20


@pytest.mark.parametrize("tiled", [False, True], ids=["one-grid", "tiles"])
def test_the_access_stage_after_the_estimate(tmp_path, offline, monkeypatch, tiled):
    """The access grid is made after the cheap refusals: a search the 2 % estimate refuses (the line limit) never
    computes it, as one grid and as tiles. The codes differ: one grid's sample is one part, so its estimate ends
    whole (too_many_lines_estimate); the tiled estimate passes the limit with tiles still left, so it stops there
    (too_many_lines_estimate_stopped; the user, 2026-12-04: "Test expects stopped code"). The sample is drawn with
    ESTIMATE_SEED, the same in every run."""
    import settings
    calls = []
    real = search._access_grid
    monkeypatch.setattr(search, "_access_grid", lambda *a, **k: calls.append(1) or real(*a, **k))
    estimate = search.sample_estimate
    monkeypatch.setattr(search, "sample_estimate",  # ESTIMATE_SEED where its caller passes none
                        lambda *a, seed=None, **k: estimate(*a, seed=ESTIMATE_SEED if seed is None else seed, **k))
    z = scene()
    write_raster(tmp_path / "est.tif", z, LEFT, TOP)
    values = dict(elevation_file=str(tmp_path / "est.tif"), resolution=1, nmpt="off", water="off", fill_gaps="off",
                  min_length=10, max_length=80, slope_threshold=60, prominence_span=10, drop_radius=10,
                  ortho="never", name="est", access=True)
    if tiled:
        values.update(area=_square(tmp_path / "sq.geojson", LEFT + 20, TOP - SIZE + 20, LEFT + SIZE - 20, TOP - 20),
                      tile_size=100)
    else:
        values.update(northing=TOP - SIZE / 2, easting=LEFT + SIZE / 2, radius=135)
    paths = search.Paths(str(tmp_path / "est"), str(tmp_path / "est" / "work"))
    os.makedirs(paths.work)
    plan = search.plan_search(SearchParams(**values), paths, lambda kind, text: None,
                              limits=settings.Limits(lines_max=1))
    assert bool(plan.tiles) == tiled
    with pytest.raises(search.SearchError) as refused:
        search.search_lines(plan)
    expected = "too_many_lines_estimate_stopped" if tiled else "too_many_lines_estimate"
    assert refused.value.code == expected and calls == []


@pytest.mark.parametrize("tiled", [False, True], ids=["one-grid", "tiles"])
def test_the_access_stage_has_its_own_step(tmp_path, offline, tiled):
    """The bar "access to anchors" runs under its own step text, "Step 2/5: access to anchors", after the estimate's
    (a search with limits), as one grid and as tiles, and jobs.StepClock books it to step 2 (the anchors)."""
    import jobs
    import settings
    from progress import progress as bars
    write_raster(tmp_path / "s.tif", scene(), LEFT, TOP)
    values = dict(elevation_file=str(tmp_path / "s.tif"), resolution=1, nmpt="off", water="off", fill_gaps="off",
                  min_length=10, max_length=80, slope_threshold=60, prominence_span=10, drop_radius=10,
                  ortho="never", name="step", access=True)
    if tiled:
        values.update(area=_square(tmp_path / "sq.geojson", LEFT + 20, TOP - SIZE + 20, LEFT + SIZE - 20, TOP - 20),
                      tile_size=100)
    else:
        values.update(northing=TOP - SIZE / 2, easting=LEFT + SIZE / 2, radius=135)
    paths = search.Paths(str(tmp_path / "step"), str(tmp_path / "step" / "work"))
    os.makedirs(paths.work)
    plan = search.plan_search(SearchParams(**values), paths, lambda kind, text: None,
                              limits=settings.Limits(lines_max=10 ** 7))  # with limits: the estimate runs first
    plan.index_runs = False
    states, keys, clock = [], [], jobs.StepClock()

    def listener(state):
        states.append(dict(state))
        clock(state)
        if state["stage"] == "access to anchors":
            keys.append(clock.key)
    bars.subscribe(listener)
    try:
        search.search_lines(plan)
    finally:
        bars.unsubscribe(listener)
    access_states = [s for s in states if s["stage"] == "access to anchors"]
    assert access_states and {s["step"] for s in access_states} == {"Step 2/5: access to anchors"}
    assert set(keys) == {"2"}
    first = states.index(access_states[0])
    assert any("estimating the lines" in (s["step"] or "") for s in states[:first])  # the estimate came first


def test_shore_faces_reach_the_measure_as_no_data(tmp_path, monkeypatch):
    """Through the search with the water filled and a surface model: the shore faces the terrain model lacks, taken
    from the surface model (Data.covered), reach the measure as no data for the walk (Data.filled_pixels), not only
    the gaps (Data.filled): the search's access grid is access_grid's with them, which differs from the grid that
    would walk on them (a shore whose lower part, a slope of 17 degrees down to the sea, only the surface model has:
    open ground were it walked on)."""
    import sources as src
    rows = np.arange(SIZE)[:, None]
    z = np.full((SIZE, SIZE), np.nan)
    z[:, :150] = 30.25 + 0.02 * rows + np.zeros((1, 150))  # the land: a meadow to the terrain model's last data
    surface = z.copy()
    surface[:, 150:240] = 30.0 - 0.3 * np.arange(1, 91)[None, :] + 0.02 * rows  # the face, from the surface model
    surface[:, 240:] = 0.0  # the sea's surface
    write_raster(tmp_path / "nmt.tif", z.astype(np.float32), LEFT, TOP)
    write_raster(tmp_path / "nmpt.tif", surface.astype(np.float32), LEFT, TOP)
    water = np.zeros((SIZE, SIZE), np.uint8)
    water[:, 160:] = src.OCEAN  # the coarse mask reaches over the shore: its zone holds the whole face
    _water_and_fallback(tmp_path, monkeypatch, water, np.full((SIZE, SIZE), 30.0, np.float32), LEFT, TOP)
    params = SearchParams(elevation_file=str(tmp_path / "nmt.tif"), surface_file=str(tmp_path / "nmpt.tif"),
                          northing=TOP - SIZE / 2, easting=LEFT + SIZE / 2, radius=135, resolution=1, water="fill",
                          fill_gaps="off", coastline="copernicus", min_length=10, max_length=80, slope_threshold=60,
                          prominence_span=10, drop_radius=10, ortho="never", name="faces", access=True)
    paths = search.Paths(str(tmp_path / "faces"), str(tmp_path / "faces" / "work"))
    os.makedirs(paths.work)
    plan = search.plan_search(params, paths, lambda kind, text: None)
    data = search.prepare_data(plan)
    gaps = np.asarray(data.filled, bool) if data.filled is not None else np.zeros((1, 1), bool)
    assert data.covered is not None and (np.asarray(data.covered, bool) & ~gaps).sum() > 1000  # faces, not gaps
    got = np.array(search._access_grid(plan, data))
    as_no_data = access.access_grid(data.elevation, data.water, 1.0, data.filled_pixels())
    walked = access.access_grid(data.elevation, data.water, 1.0, data.filled)
    assert np.array_equal(got, as_no_data) and (as_no_data != walked).sum() > 100


def test_blocks_sized_from_the_budget(tmp_path, offline):
    """access_memory is the least the access grid needs (the grid at once, or in blocks the per-pixel term, the fixed
    term and the smallest block's window); a search that fits keeps one block or gets the largest blocks the memory
    leaves (search._access_block_px: on the scene's small grid the least block, on a grid of 16 Mpx larger ones);
    without the option no check and no note."""
    z = scene()
    write_raster(tmp_path / "mem.tif", z, LEFT, TOP)
    values = dict(elevation_file=str(tmp_path / "mem.tif"), northing=TOP - SIZE / 2, easting=LEFT + SIZE / 2,
                  radius=135, resolution=1, nmpt="off", water="off", fill_gaps="off", ortho="never", name="m")
    paths = search.Paths(str(tmp_path), str(tmp_path / "work"))
    plan = search.plan_search(SearchParams(**values, access=True), paths, lambda k, t: None, memory=10 ** 9)
    h, w = plan.grid.height, plan.grid.width
    pixels, block = h * w, 500 + 2 * access.margin_px(1.0)
    need = min(pixels * search.ACCESS_WINDOW_BYTES,
               pixels * search.ACCESS_AREA_BYTES + search.ACCESS_FIXED_BYTES
               + min(h, block) * min(w, block) * search.ACCESS_WINDOW_BYTES)
    assert search.access_memory(plan) == need and plan.access_on and plan.access_skipped is None
    assert search._access_block_px(plan) is None  # the grid at once
    events = []
    off = search.plan_search(SearchParams(**values), paths, lambda k, t: events.append(t), memory=1000)
    assert not off.access_on and off.access_skipped is None  # the option off: nothing, no note
    assert not [t for t in events if getattr(t, "code", None) == "access_skipped"]
    small = dataclasses.replace(plan, memory=pixels * search.ACCESS_WINDOW_BYTES - 1)
    room = small.memory - pixels * search.ACCESS_AREA_BYTES - search.ACCESS_FIXED_BYTES
    assert room < 0 and search._access_block_px(small) == 500  # nothing left for a window: the least block
    wide = _wide(plan, 4000)  # a grid of 16 Mpx at 1 m, one byte short of the grid at once
    pixels = 4000 * 4000
    big = dataclasses.replace(wide, memory=pixels * search.ACCESS_WINDOW_BYTES - 1)
    room = big.memory - pixels * search.ACCESS_AREA_BYTES - search.ACCESS_FIXED_BYTES
    side = int(np.sqrt(room / search.ACCESS_WINDOW_BYTES)) - 2 * access.margin_px(1.0)
    assert side > 500 and search._access_block_px(big) == side


def _wide(plan, side: int):
    """The plan on a grid of side x side pixels: the access rule (search.access_memory, _access_block_px,
    _check_access) reads only the grid's size, the resolution and the budget, so no grid of that size is made."""
    return dataclasses.replace(plan, grid=dataclasses.replace(plan.grid, height=side, width=side))


def _export(folder, fmt: str = "csv") -> bytes:
    """A run's CSV or GeoJSON export (its lines.csv, lines.geojson before store wave 4)."""
    import clip_runs
    return clip_runs.export_text(folder, fmt)


def _store_rows(folder) -> list:
    """The store's rows (without the result view's columns, which follow the row order), sorted, as JSON texts."""
    import pyarrow as pa
    with pa.OSFile(os.path.join(str(folder), linestore.LINES_FILE), "rb") as f:
        table = pa.ipc.open_file(f).read_all()
    table = table.drop_columns([n for n, _ in linestore.VIEW if n in table.schema.names])
    return sorted(json.dumps(row) for row in table.to_pylist())


def _old_copy(folder, tmp_path) -> "os.PathLike":
    """A copy of a run with its data.js and lines.js beside its store, as the search wrote them before store wave 4
    (tests/old_scripts.py's frozen writer): the rows these tests read into columns as the page's reference."""
    import old_scripts
    import pathlib
    target = pathlib.Path(tmp_path) / "old" / pathlib.Path(folder).name
    target.parent.mkdir(parents=True, exist_ok=True)
    if not target.exists():
        shutil.copytree(folder, target)
        old_scripts.write_scripts(target)
    return target


def test_too_wide_for_the_mark_runs_without_it(tmp_path, offline, monkeypatch):
    """A search with --access whose access grid cannot fit its memory even in the smallest blocks is not refused
    (the user's choice of 2026-11-16): the coded note access_skipped once (need, have in GiB), the step "access to
    anchors" not run, the run made as without the option (the CSV export byte for byte, no access columns, no
    "ends") with "access_skipped": "memory" in run.json and the store's head (data.js's, lines.js's before store
    wave 4); with enough memory
    the same search is marked and has no such key."""
    import pyarrow as pa
    z = scene()
    write_raster(tmp_path / "wide.tif", z, LEFT, TOP)
    values = dict(elevation_file=str(tmp_path / "wide.tif"), northing=TOP - SIZE / 2, easting=LEFT + SIZE / 2,
                  radius=135, resolution=1, nmpt="off", water="off", fill_gaps="off", min_length=10, max_length=80,
                  slope_threshold=60, prominence_span=10, drop_radius=10, ortho="never")
    folders, calls = {}, []
    real = search._access_grid
    for name, access_on, free in (("off", False, 10 ** 10), ("skipped", True, 10_000), ("marked", True, 10 ** 10)):
        events = []
        monkeypatch.setattr(search, "available_memory", lambda free=free: free)  # the command line's budget
        paths = search.Paths(str(tmp_path / name), str(tmp_path / name / "work"))
        os.makedirs(paths.work)
        plan = dataclasses.replace(search.plan_search(SearchParams(**values, access=access_on, name=name), paths,
                                                      lambda kind, text: events.append((kind, text))),
                                   index_runs=False)
        search._access_grid = lambda *a, name=name, **k: calls.append(name) or real(*a, **k)
        try:
            lines, run = search.search_lines(plan)
        finally:
            search._access_grid = real
        folder = tmp_path / name / "runs" / name
        folder.mkdir(parents=True)
        search.save_run(plan, lines, {"id": name, "path": str(folder), "created": datetime(2026, 11, 16), "name": name})
        folders[name] = folder
        notes = [t for _, t in events if getattr(t, "code", None) == "access_skipped"]
        if name == "skipped":
            assert plan.access_skipped == "memory" and not plan.access_on and len(notes) == 1
            need = search.access_memory(plan)
            assert notes[0].params == {"need": round(need / 2 ** 30, 1), "have": round(10_000 / 2 ** 30, 1)}
            assert notes[0].web_text() == messages.text("error.access_skipped", **notes[0].params)
            assert [k for k, t in events if t is notes[0]] == ["warning"]
        else:
            assert plan.access_skipped is None and notes == []
    assert calls == ["marked"]  # the step not run for the skipped search
    off, skipped, marked = folders["off"], folders["skipped"], folders["marked"]
    assert _export(skipped) == _export(off)
    assert b",access1,access2" in _export(marked)[:2000]
    for name, folder, key in (("off", off, None), ("skipped", skipped, "memory"), ("marked", marked, None)):
        meta = json.loads((folder / "run.json").read_text(encoding="utf-8"))
        assert meta.get("access_skipped") == key and ("access" in meta["params"]) == (name == "marked"), name
        heads = []
        with pa.OSFile(str(folder / "lines.arrow"), "rb") as source:
            schema = pa.ipc.open_file(source).schema
        heads.append(json.loads(schema.metadata[b"findaline"])["head"])
        for head in heads:
            assert head.get("access_skipped") == key, (name, head.get("access_skipped"))
            assert ("ends" in head) == (name == "marked"), name
        assert ("access1" in schema.names) == (name == "marked"), name


def _estimate_request(tmp_path) -> dict:
    write_raster(tmp_path / "est.tif", scene(), LEFT, TOP)
    return {"params": dict(elevation_file=str(tmp_path / "est.tif"), northing=TOP - SIZE / 2, easting=LEFT + SIZE / 2,
                           radius=135, resolution=1, nmpt="off", water="off", fill_gaps="off", ortho="never",
                           access=True)}


def test_estimate_of_a_search_too_wide_for_the_mark(tmp_path, offline, monkeypatch):
    """The web app's estimate (jobs.quick_estimate, a compute slot's budget) of a search too wide for the access grid:
    nothing refused, its messages carry the note with its code; with the budget large enough, no note. The note's two
    readings (the user's word of 2026-11-16): locally with the memory (error.access_skipped, its info the code and
    params need, have), on the public site without it (the quick lane's jobs.PUBLIC_TEXTS): the text and the info's
    "key" error.access_skipped_public and no params, so no figure of the server's memory anywhere in the answer's
    JSON (code review 4, F1: the page reads info.key)."""
    import jobs
    request = _estimate_request(tmp_path)
    for budget, noted, public in ((10_000, True, False), (10_000, True, True), (10 ** 10, False, False)):
        monkeypatch.setattr(jobs, "SLOT_MEMORY", budget)
        monkeypatch.setattr(jobs, "PUBLIC_TEXTS", public)
        result = jobs.quick_estimate(str(tmp_path), request)
        coded = [m for m in result["messages"] if len(m) == 3 and m[2]["code"] == "access_skipped"]
        assert len(coded) == int(noted), result["messages"]
        if noted:
            kind, text, info = coded[0]
            assert kind == "warning" and "--" not in text
            if public:
                assert info == {"code": "access_skipped", "key": "error.access_skipped_public", "params": {}}
                assert text == messages.text("error.access_skipped_public") and "GiB" not in text
                assert "need" not in json.dumps(result["messages"]) and "have" not in json.dumps(info)
            else:
                assert set(info) == {"code", "params"} and set(info["params"]) == {"need", "have"}
                assert text == messages.text("error.access_skipped", **info["params"]) and "GiB" in text


def test_the_boundary_of_the_mark(tmp_path, offline):
    """The mark is made when its least memory (search.access_memory) fits the budget exactly, and left out a byte
    below it: on the scene's grid (at once) and on a grid of 16 Mpx in blocks, where the least memory is the
    per-pixel term, the fixed term and the least block's window, and that block is what the budget gives."""
    z = scene()
    write_raster(tmp_path / "edge.tif", z, LEFT, TOP)
    values = dict(elevation_file=str(tmp_path / "edge.tif"), northing=TOP - SIZE / 2, easting=LEFT + SIZE / 2,
                  radius=135, resolution=1, nmpt="off", water="off", fill_gaps="off", ortho="never", name="e",
                  access=True)
    paths = search.Paths(str(tmp_path), str(tmp_path / "work"))
    need = search.access_memory(search.plan_search(SearchParams(**values), paths, lambda k, t: None, memory=10 ** 10))
    for memory, skipped in ((need, None), (need - 1, "memory")):
        events = []
        plan = search.plan_search(SearchParams(**values), paths, lambda k, t: events.append(t), memory=memory)
        assert plan.access_skipped == skipped and plan.access_on == (skipped is None), memory
        assert len([t for t in events if getattr(t, "code", None) == "access_skipped"]) == int(skipped is not None)
    wide = _wide(search.plan_search(SearchParams(**values), paths, lambda k, t: None, memory=10 ** 10), 4000)
    pixels, window = 4000 * 4000, (500 + 2 * access.margin_px(1.0)) ** 2
    need = pixels * search.ACCESS_AREA_BYTES + search.ACCESS_FIXED_BYTES + window * search.ACCESS_WINDOW_BYTES
    assert search.access_memory(wide) == need < pixels * search.ACCESS_WINDOW_BYTES  # in blocks
    for memory, skipped in ((need, None), (need - 1, "memory")):
        events = []
        plan = dataclasses.replace(wide, memory=memory, emit=lambda k, t: events.append(t))
        search._check_access(plan)
        assert plan.access_skipped == skipped, memory
        assert len([t for t in events if getattr(t, "code", None) == "access_skipped"]) == int(skipped is not None)
    assert search._access_block_px(dataclasses.replace(wide, memory=need)) == 500


def test_the_fixed_term_counts_the_pass(tmp_path, offline, monkeypatch):
    """A grid in blocks whose budget holds the per-pixel term and the least window but not the grid-wide pass's own
    memory (search.ACCESS_FIXED_BYTES) is left out with it, the note's need counting it; the same budget would be
    taken without the fixed term."""
    write_raster(tmp_path / "fixed.tif", scene(), LEFT, TOP)
    values = dict(elevation_file=str(tmp_path / "fixed.tif"), northing=TOP - SIZE / 2, easting=LEFT + SIZE / 2,
                  radius=135, resolution=1, nmpt="off", water="off", fill_gaps="off", ortho="never", name="f",
                  access=True)
    paths = search.Paths(str(tmp_path), str(tmp_path / "work"))
    wide = _wide(search.plan_search(SearchParams(**values), paths, lambda k, t: None, memory=10 ** 10), 4000)
    pixels, window = 4000 * 4000, (500 + 2 * access.margin_px(1.0)) ** 2
    without = pixels * search.ACCESS_AREA_BYTES + window * search.ACCESS_WINDOW_BYTES  # the rule without the term
    assert search.ACCESS_FIXED_BYTES == 140_000_000
    assert without + search.ACCESS_FIXED_BYTES < pixels * search.ACCESS_WINDOW_BYTES  # in blocks, not at once
    events = []
    plan = dataclasses.replace(wide, memory=without, emit=lambda k, t: events.append(t))
    search._check_access(plan)
    notes = [t for t in events if getattr(t, "code", None) == "access_skipped"]
    assert plan.access_skipped == "memory" and len(notes) == 1
    assert notes[0].params["need"] == round((without + search.ACCESS_FIXED_BYTES) / 2 ** 30, 1)
    monkeypatch.setattr(search, "ACCESS_FIXED_BYTES", 0)  # the same budget without the term: the mark made
    plan = dataclasses.replace(wide, memory=without, emit=lambda k, t: None)
    search._check_access(plan)
    assert plan.access_skipped is None and search._access_block_px(plan) == 500


def test_a_tiled_search_without_the_mark(tmp_path, offline, monkeypatch):
    """A tiled search too wide for the mark (the code review's probe, cr3): no access columns in any tile, its
    progress.json records the choice, the same request with enough memory never resumes it (a run of its own, the same
    search hash) and a later skipped one does; once saved, the key only on the skipped run (run.json, every head)."""
    import pyarrow as pa
    z = _rough(False)
    path = tmp_path / "rough.tif"
    _write_5m(path, z)
    area = _square(tmp_path / "square.geojson", LEFT + 300, TOP - 2700, LEFT + 2700, TOP - 300)
    params = SearchParams(elevation_file=str(path), area=area, resolution=5, nmpt="off", water="off",
                          fill_gaps="off", min_length=50, max_length=300, slope_threshold=55, prominence_span=10,
                          drop_radius=10, ortho="never", tile_size=800, name="tiled", access=True)
    paths = search.Paths(str(tmp_path / "d"), str(tmp_path / "d" / "work"))
    os.makedirs(paths.work)
    calls = []
    real = search._access_grid
    monkeypatch.setattr(search, "_access_grid", lambda *a, **k: calls.append(1) or real(*a, **k))

    def planned(free):
        monkeypatch.setattr(search, "available_memory", lambda: free)
        return dataclasses.replace(search.plan_search(params, paths, lambda k, t: None), index_runs=False)

    def state(run):
        return json.load(open(os.path.join(run["path"], "progress.json"), encoding="utf-8"))
    plan = planned(10_000)
    assert plan.tiles and len(plan.tiles) > 1 and plan.access_skipped == "memory"
    run = search._open_run(plan)
    assert state(run).get("access_skipped") == "memory"
    lines, run_s = search.search_lines(plan)
    assert run_s["id"] == run["id"] and "access1" not in lines.results.columns and calls == []
    plan_m = planned(10 ** 12)
    assert plan_m.access_skipped is None and search._search_hash(plan_m) == search._search_hash(plan)
    run_m = search._open_run(plan_m)
    assert run_m["id"] != run["id"] and "access_skipped" not in state(run_m)
    assert search._open_run(planned(10_000))["id"] == run["id"]  # skipped again: the skipped run, not the marked
    search.save_run(plan, lines, run_s)
    monkeypatch.setattr(search, "available_memory", lambda: 10 ** 12)
    lines_m, run_m2 = search.search_lines(plan_m)
    assert run_m2["id"] == run_m["id"] and "access1" in lines_m.results.columns and calls == [1]
    search.save_run(plan_m, lines_m, run_m2)
    for r, key in ((run_s, "memory"), (run_m2, None)):
        folder = r["path"]
        meta = json.load(open(os.path.join(folder, "run.json"), encoding="utf-8"))
        assert meta.get("access_skipped") == key and ("access" in meta["params"]) == (key is None)
        with pa.OSFile(os.path.join(folder, "lines.arrow"), "rb") as source:
            schema = pa.ipc.open_file(source).schema
        head = json.loads(schema.metadata[b"findaline"])["head"]
        assert head.get("access_skipped") == key and ("access1" in schema.names) == (key is None)


@pytest.mark.parametrize("public", [True, False], ids=["public", "local"])
def test_a_jobs_note_once_in_the_sites_reading(tmp_path, offline, monkeypatch, public):
    """A job too wide for the mark (jobs.run_phase, a compute slot's budget): one note access_skipped in its events,
    from the compute phase (the download phase plans too and says nothing: code review 4, F2), in the site's reading
    (Jobs.public: error.access_skipped_public without the memory; locally error.access_skipped with it); the events
    store the text only."""
    import jobs as jb
    import osm
    import progress
    import servicecounts
    monkeypatch.setattr(sys, "stdout", sys.stdout)  # run_phase in this process: what it changes is put back
    monkeypatch.setattr(progress, "TEXT_INTERVAL", progress.TEXT_INTERVAL)
    monkeypatch.setattr(progress, "_listeners", list(progress._listeners))
    monkeypatch.setattr(osm, "BEFORE_REQUEST", osm.BEFORE_REQUEST)
    for name in ("ACCESS_AREA_BYTES", "ACCESS_WINDOW_BYTES"):  # too wide for the mark, the lines fitting the memory
        monkeypatch.setattr(search, name, 10 ** 9)
    jobs = jb.Jobs(str(tmp_path), public=public)
    request = {**_estimate_request(tmp_path), "geometry": None}
    request["params"].update(min_length=10, max_length=80, slope_threshold=60, prominence_span=10, drop_radius=10)
    job = jobs.add(request, "wide", user_id=7)
    try:
        jobs.claim("queued", "downloading", "w1")
        jb.run_phase(str(tmp_path), job, "download", None, public)
        downloaded = [e["data"] for e in jobs.events(0, job) if e["kind"] in ("info", "warning")]
        jobs.claim("ready", "computing", "w1")
        jb.run_phase(str(tmp_path), job, "compute", None, public)
    finally:
        servicecounts.disable()
    assert jobs.get(job)["status"] == "done", jobs.get(job)["error"]
    said = [e["data"] for e in jobs.events(0, job) if e["kind"] in ("info", "warning")]
    notes = [t for t in said if isinstance(t, str) and t.startswith("The anchors' access will not be marked")]
    assert len(notes) == 1 and not [t for t in downloaded if t in notes], said
    if public:
        assert notes[0] == messages.text("error.access_skipped_public") and "GiB" not in notes[0]
    else:
        assert notes[0].startswith(messages.text("error.access_skipped_public").split(":")[0]) and "GiB" in notes[0]


def test_the_quick_lane_reads_the_sites_texts(tmp_path, offline, monkeypatch):
    """jobs.run_quick sets the lane's reading (PUBLIC_TEXTS) and budget (SLOT_MEMORY) from its worker: an estimate it
    serves on the public site carries the note's public reading and no figure of the memory."""
    import psutil
    import jobs as jb
    import servicecounts
    monkeypatch.setattr(jb, "PUBLIC_TEXTS", False)
    monkeypatch.setattr(jb, "SLOT_MEMORY", None)
    monkeypatch.setattr(sys, "stdout", sys.stdout)
    monkeypatch.setattr(psutil, "pid_exists", lambda pid: False)  # its worker gone: it ends after the task
    jobs = jb.Jobs(str(tmp_path), public=True)
    task = jobs.quick_add("estimate", _estimate_request(tmp_path))

    def failing(data_dir, request, limits):  # a coded error with a public reading: the lane's answer reads it so
        raise messages.UserError("cli", "access_skipped", need=4.2, have=2.5)
    monkeypatch.setitem(jb.QUICK, "failing", failing)
    refused = jobs.quick_add("failing", {})
    try:
        jb.run_quick(str(tmp_path), "w1", 1, None, public=True, memory=10_000)
    finally:
        servicecounts.disable()
    assert jb.PUBLIC_TEXTS is True and jb.SLOT_MEMORY == 10_000
    answer = jobs.quick_take(task)
    assert answer["code"] == 200, answer
    coded = [m for m in answer["body"]["messages"] if len(m) == 3 and m[2]["code"] == "access_skipped"]
    assert [m[2] for m in coded] == [{"code": "access_skipped", "key": "error.access_skipped_public", "params": {}}]
    assert coded[0][1] == messages.text("error.access_skipped_public") and "GiB" not in json.dumps(answer)
    assert jobs.quick_take(refused) == {"code": 400, "body": {"message": messages.text("error.access_skipped_public"),
                                                              "code": "access_skipped",
                                                              "key": "error.access_skipped_public", "params": {}}}


@pytest.mark.parametrize("public", [True, False], ids=["public", "local"])
def test_a_jobs_coded_error_in_the_sites_reading(tmp_path, public):
    """Jobs.set of a coded error with a public reading: on the public site its text and error_info as the note's
    (the key, no params), locally the code's own with its params."""
    import jobs as jb
    jobs = jb.Jobs(str(tmp_path), public=public)
    job = jobs.add({"params": {}}, "e", user_id=7)
    jobs.set(job, "failed", error=messages.UserError("cli", "access_skipped", need=4.2, have=2.5))
    row = jobs.get(job)
    info = json.loads(row["error_info"])
    if public:
        assert row["error"] == messages.text("error.access_skipped_public")
        assert info == {"code": "access_skipped", "key": "error.access_skipped_public", "params": {}}
    else:
        assert "4.2 GiB" in row["error"] and info == {"code": "access_skipped", "params": {"need": 4.2, "have": 2.5}}


def test_the_public_reading_of_a_coded_note():
    """messages.Coded.web_text(public=True) takes the catalogue's "error.<code>_public" where it has one (the note
    access_skipped without the memory), else the code's own text (a note without a public reading)."""
    note = messages.Note("cli text", "access_skipped", need=4.2, have=2.5)
    local, public = note.web_text(), note.web_text(public=True)
    assert "4.2 GiB" in local and "2.5 GiB" in local and "GiB" not in public
    assert public == messages.text("error.access_skipped_public") and public.startswith(local.split(" (about")[0])
    other = messages.Note("cli", "store_failed")
    from test_store_only import STORE_FAILED
    assert other.web_text(public=True) == other.web_text() == STORE_FAILED
    assert note.info() == {"code": "access_skipped", "params": {"need": 4.2, "have": 2.5}}
    assert note.info(public=True) == {"code": "access_skipped", "key": "error.access_skipped_public", "params": {}}
    assert other.info(public=True) == other.info() == {"code": "store_failed", "params": {}}
    error = messages.UserError("cli", "access_skipped", need=4.2, have=2.5)  # the same for an error (a job's, the lane's)
    assert error.detail(public=True) == {"message": public, **note.info(public=True)}
    assert error.detail() == {"message": local, "code": "access_skipped", "params": {"need": 4.2, "have": 2.5}}


def test_disk_estimate_counts_the_access_grid(tmp_path, offline):
    """With --access the disk estimate counts the access grid's files of the whole grid (search.ACCESS_DISK_BYTES:
    blocks at most) and a tile's copy of its window (search.tile_bytes, 1 B per pixel); off, nothing."""
    write_raster(tmp_path / "disk.tif", scene(), LEFT, TOP)
    area = _square(tmp_path / "square.geojson", LEFT + 20, TOP - SIZE + 20, LEFT + SIZE - 20, TOP - 20)
    plans = {}
    for on in (False, True):
        params = SearchParams(elevation_file=str(tmp_path / "disk.tif"), area=area, max_length=80, nmpt="off",
                              water="off", fill_gaps="off", ortho="never", tile_size=100, name="d", access=on,
                              prominence_span=10, drop_radius=10)
        plans[on] = search.plan_search(params, search.Paths(str(tmp_path), str(tmp_path / "work")),
                                       lambda k, t: None)
    assert plans[True].tiles and search.tile_bytes(plans[True]) == search.tile_bytes(plans[False]) + 1
    pixels = plans[True].grid.width * plans[True].grid.height
    largest = max(t.width * t.height for _, t in plans[True].tiles)
    off, on = (search.estimate_search(plans[k]).work_gb for k in (False, True))
    assert on - off == pytest.approx((pixels * search.ACCESS_DISK_BYTES + largest) / 1e9)


@pytest.fixture(scope="module")
def scene_runs(tmp_path_factory, offline):
    """The float scene searched without and with --access, each saved by search.save_run: {name: run folder}. Beside
    each run folder (`<name>.expected/`): the lines.csv and lines.geojson the search wrote from its own lines and
    groups before store wave 4 (runs.save_results in memory), the reference of its exports."""
    folder = tmp_path_factory.mktemp("scene-runs")
    runs = {}
    for name, on in (("off", False), ("on", True)):
        plan = _plan(folder, scene(), name, access=on)
        lines, _ = search.search_lines(plan)
        path = folder / name / "runs" / name
        path.mkdir(parents=True)
        result = search.save_run(plan, lines, {"id": name, "path": str(path), "created": datetime(2026, 11, 15, 12),
                                               "name": name})
        expected = folder / name / f"{name}.expected"
        expected.mkdir()
        rn.save_results(str(expected), lines.results, lines.spot_groups,
                        {k: v for k, v in result.meta.items() if k != "store"}, files=("lines.csv", "lines.geojson"))
        runs[name] = path
    return runs


def test_files_with_the_option_and_without(scene_runs):
    """Off: no column, no "ends", run.json's params and the search's key without "access". On: the CSV and GeoJSON
    exports hold access1, access2 after the anchors' columns (the rest byte for byte the run without the option),
    the store's head names them in "ends" and its two uint8 columns are read back as the search's (data.js and
    lines.js held two values before the profile before store wave 4), run.json's params "access": true. Both exports
    of both runs are byte for byte the text the search writes from its own lines in memory (runs.save_results)."""
    off, on = scene_runs["off"], scene_runs["on"]
    for folder in (off, on):
        expected = folder.parent.parent / f"{folder.name}.expected"
        assert _export(folder) == (expected / "lines.csv").read_bytes(), folder.name
        assert _export(folder, "geojson") == (expected / "lines.geojson").read_bytes(), folder.name
    meta = {name: json.loads((folder / "run.json").read_text(encoding="utf-8")) for name, folder in scene_runs.items()}
    assert "access" not in meta["off"]["params"] and meta["on"]["params"]["access"] is True
    assert meta["on"]["summary"]["lines"] == meta["off"]["summary"]["lines"] > 50
    # lines.csv: the on run's less its two columns is the off run's, byte for byte
    table = _export(on).decode("utf-8-sig").split("\r\n")
    header = table[0].split(",")
    assert header[-2:] == rn.ACCESS and header[:-2] == rn.FIELDS
    cut = "\r\n".join(",".join(row.split(",")[:-2]) for row in table[:-1]) + "\r\n"
    assert cut.encode("utf-8-sig") == _export(off)
    assert {row.split(",")[-1] for row in table[1:-1]} <= {"0", "1", "2"}
    # lines.geojson: the same features with two properties more, the same "findaline" but its params
    geo = {name: json.loads(_export(folder, "geojson")) for name, folder in scene_runs.items()}
    for feature in geo["on"]["features"]:
        assert list(feature["properties"])[-2:] == rn.ACCESS
        for name in rn.ACCESS:
            assert feature["properties"].pop(name) in (0, 1, 2)
    assert geo["on"]["features"] == geo["off"]["features"]
    # the store's head: "ends" names the two columns; nothing else differs
    heads = {name: linestore.read(str(folder), profiles=False)[1] for name, folder in scene_runs.items()}
    assert "ends" not in heads["off"] and heads["on"]["ends"] == rn.ACCESS
    heads["on"].pop("ends")
    for head in heads.values():
        head.pop("run", None)
    assert heads["on"] == heads["off"]
    # the store: two uint8 columns, read back as the search wrote them, the rest the run's without the option
    import pyarrow as pa
    with pa.OSFile(str(on / linestore.LINES_FILE), "rb") as source:
        schema = pa.ipc.open_file(source).schema
    assert [schema.field(name).type for name in rn.ACCESS] == [pa.uint8(), pa.uint8()]
    with pa.OSFile(str(off / linestore.LINES_FILE), "rb") as source:
        assert not set(rn.ACCESS) & set(pa.ipc.open_file(source).schema.names)
    lines, _ = linestore.read(str(on), profiles=False)
    assert lines.columns["access1"].dtype == np.uint8
    plain, _ = linestore.read(str(off), profiles=False)
    assert set(lines.columns) - set(plain.columns) == set(rn.ACCESS)
    assert all(np.array_equal(plain.columns[k], lines.columns[k], equal_nan=lines.columns[k].dtype.kind == "f")
               for k in plain.columns)


def test_search_key_without_the_option(tmp_path, offline):
    """The search's key (the hash a tiled search resumes by, and the 2 % sample's seed) has no "access" when the
    option is off, so unfinished searches of before resume; with it on the key holds it and the hash differs."""
    z = scene()
    on = _plan(tmp_path, z, "key-on")
    off = _plan(tmp_path, z, "key-off", access=False, elevation_file=str(tmp_path / "key-on.tif"))  # one file
    assert "access" not in search._search_key(off)["params"] and search._search_key(on)["params"]["access"] is True
    assert search._search_hash(off) != search._search_hash(on)
    key = search._search_key(on)
    key["params"].pop("access")
    assert search._hash_of(key) == search._search_hash(off)


def test_tiles_give_one_grids_answers(tmp_path, monkeypatch):
    """With --access an area computed in tiles gives exactly the lines of one grid, their access too, with the sea
    and a lake filled and gaps on land filled from a fallback (the clip of
    test_offline.py::test_area_in_tiles_with_water_and_gaps): the access grid is computed once on the whole grid
    (access.npy in the work folder, removed after the last tile) and each tile reads its window."""
    import rasterio as rio
    import sources as src
    from scipy import ndimage
    with rio.open(os.path.join(DATA, "zabi_kon_nmt.tif")) as s:
        terrain, left, top = s.read(1), s.bounds.left, s.bounds.top
    with rio.open(os.path.join(DATA, "zabi_kon_nmpt.tif")) as s:
        surface = s.read(1)
    fallback = (ndimage.uniform_filter(terrain, 5) + 1.5).astype(np.float32)
    size = terrain.shape[0]
    terrain[:, :80] = surface[:, :80] = np.nan  # the sea in the west, without data
    terrain[200:260, 300:360] = surface[200:260, 300:360] = np.nan  # a lake
    terrain[400:430, 150:190] = surface[400:430, 150:190] = np.nan  # gaps on land
    terrain[290:310, 240:260] = surface[290:310, 240:260] = np.nan
    write_raster(tmp_path / "nmt.tif", terrain, left, top)
    write_raster(tmp_path / "nmpt.tif", surface, left, top)
    water = np.zeros((size, size), np.uint8)
    water[:, :85] = src.OCEAN
    water[195:265, 295:365] = src.LAKE
    _water_and_fallback(tmp_path, monkeypatch, water, fallback, left, top)
    area = _square(tmp_path / "square.geojson", left + 40, top - size + 60, left + size - 60, top - 40)
    computed = []
    grid_of = search._access_grid
    monkeypatch.setattr(search, "_access_grid", lambda *a, **k: computed.append(a[2] if len(a) > 2 else None)
                        or grid_of(*a, **k))
    runs = {}
    for name, tile_size in (("one", None), ("tiled", 150)):
        params = SearchParams(elevation_file=str(tmp_path / "nmt.tif"), surface_file=str(tmp_path / "nmpt.tif"),
                              area=area, max_length=150, water="fill", fill_gaps="on", coastline="copernicus",
                              ortho="never", tile_size=tile_size, access=True, name=name)
        paths = search.Paths(str(tmp_path / name), str(tmp_path / name / "work"))
        os.makedirs(paths.work)
        plan = dataclasses.replace(search.plan_search(params, paths, lambda kind, text: None), index_runs=False)
        assert bool(plan.tiles) == (tile_size is not None)
        lines, run = search.search_lines(plan)
        c = lines.results.columns
        assert (c["water_m"] > 0).any() and (c["filled_m"] > 0).any()
        assert len(set(c["access1"].tolist()) | set(c["access2"].tolist())) >= 2
        result = search.save_run(plan, lines, run)
        runs[name] = result.run["path"]
        if plan.tiles:
            assert not glob.glob(os.path.join(paths.work, "*.npy"))  # access.npy too, after the tiles
    assert computed == [None, os.path.join(str(tmp_path / "tiled" / "work"), search.ACCESS_FILE)]  # once each
    read = lambda name, file: open(os.path.join(runs[name], file), "rb").read()  # noqa: E731
    assert _export(runs["one"]) == _export(runs["tiled"]) and b",access1,access2" in _export(runs["one"])
    assert _store_rows(runs["one"]) == _store_rows(runs["tiled"])  # data.js's and lines.js's rows before wave 4
    assert len(glob.glob(os.path.join(runs["tiled"], "tiles", "*.table.pkl.gz"))) > 1
    # with the square rule too: the access columns pass the reducer and the join of the tiles' kept lines
    kept = {}
    for name, tile_size in (("one-square", None), ("tiled-square", 150)):
        params = SearchParams(elevation_file=str(tmp_path / "nmt.tif"), surface_file=str(tmp_path / "nmpt.tif"),
                              area=area, max_length=150, water="fill", fill_gaps="on", coastline="copernicus",
                              ortho="never", tile_size=tile_size, access=True, same_line_square=5, name=name)
        paths = search.Paths(str(tmp_path / name), str(tmp_path / name / "work"))
        os.makedirs(paths.work)
        plan = dataclasses.replace(search.plan_search(params, paths, lambda kind, text: None), index_runs=False)
        lines, run = search.search_lines(plan)
        kept[name] = search.save_run(plan, lines, run).run["path"]
    table = _export(kept["one-square"])
    assert table == _export(kept["tiled-square"])
    assert b",access1,access2,stands_for\r\n" in table[:2000]


def test_the_store_error_is_coded(tmp_path, offline, monkeypatch):
    """A store that cannot be written fails the search (store wave 4: a run without its store has no lines): a coded
    SearchError (error.run_not_saved) whose page text holds no exception text (it may hold paths); the command line's
    text names the error, and no run folder is kept."""
    events = []
    plan = _plan(tmp_path, scene(), "note", events, access=False)
    lines, _ = search.search_lines(plan)

    def failing(run_path, lines, head, view=None):
        raise MemoryError(r"no memory at C:\secret\path")
    monkeypatch.setattr(linestore, "write", failing)
    folder = tmp_path / "note" / "runs" / "note"
    folder.mkdir(parents=True)
    with pytest.raises(search.SearchError) as error:
        search.save_run(plan, lines, {"id": "note", "path": str(folder), "created": datetime(2026, 11, 15),
                                      "name": "n"})
    assert error.value.code == "run_not_saved"
    assert str(error.value) == r"The run could not be saved (MemoryError: no memory at C:\secret\path)"
    from test_store_only import RUN_NOT_SAVED, catalogue_text
    assert error.value.web_text() == catalogue_text("error.run_not_saved") == RUN_NOT_SAVED
    assert "secret" not in error.value.web_text()
    assert not folder.exists()


def test_favourite_keeps_the_access_mark():
    """web.FavouriteLine: access1 and access2 optional (0, 1 or 2; kept only when given, as the A-frame heights);
    anything else refused."""
    import web
    values = {"len": 50.0, "clr": 2.0, "clrN": None, "e1": 10.0, "e2": 11.0, "over": False, "water": 0.0,
              "filled": 0.0, "hmax": 5.0, "hmean": 3.0, "highPct": 40.0, "angle1": 10.0, "angle2": 12.0,
              "prom1": None, "prom2": None, "drop1": None, "drop2": None}
    request = lambda data: {"line": "50.1,19.1,50.2,19.2", "favourite": True, "data": data}  # noqa: E731
    _, stored = web.checked_favourite(request(values))
    assert "access1" not in stored and "access2" not in stored
    _, stored = web.checked_favourite(request({**values, "access1": 2, "access2": 0}))
    assert (stored["access1"], stored["access2"]) == (2, 0)
    _, stored = web.checked_favourite(request({**values, "access1": None, "access2": 1}))
    assert "access1" not in stored and stored["access2"] == 1
    for wrong in (3, -1, 1.5, True, "2"):
        with pytest.raises(ValueError):
            web.checked_favourite(request({**values, "access1": wrong}))


def test_web_process_never_imports_access(tmp_path):
    """The web app (create_app) imports neither access.py nor numba nor search (heavy work only in the worker)."""
    code = (f"import json, sys; sys.path.insert(0, {REPO!r}); import web\n"
            f"web.create_app({str(tmp_path)!r}, token='t', start_scheduler=False)\n"
            "print(json.dumps(sorted(m for m in sys.modules if m.split('.')[0] in ('access', 'numba', 'search'))))")
    result = subprocess.run([sys.executable, "-c", code], cwd=REPO, capture_output=True, text=True, encoding="utf-8",
                            timeout=300, env={**os.environ, **OFFLINE_ENV})
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout.strip().splitlines()[-1]) == []


def test_warm_up_compiles_the_access_kernels(tmp_path):
    """warmup.warm_up compiles access.py's kernels too (on the read-only memory-mapped terrain and on the smoothed
    heights of whole metres; the one-thread twin through the blocks side by side): afterwards a search with --access
    compiles nothing (no new file in numba's cache)."""
    numba_dir = tmp_path / "numba"
    env = {**os.environ, **OFFLINE_ENV, "NUMBA_CACHE_DIR": str(numba_dir)}
    result = subprocess.run([sys.executable, "-c", f"import sys; sys.path.insert(0, {REPO!r}); import warmup; "
                                                   f"warmup.warm_up({str(tmp_path / 'data')!r})"],
                            capture_output=True, text=True, encoding="utf-8", timeout=900, env=env)
    assert result.returncode == 0 and "warm-up failed" not in result.stderr, result.stdout + result.stderr
    files = lambda pattern: {os.path.basename(p) for p in glob.glob(str(numba_dir / "**" / pattern),  # noqa: E731
                                                                  recursive=True)}
    kernels = {name.split("-")[0] for name in files("*.nbi")}
    assert {"access._walk", "access._stands_near", "access._stands_near_one"} <= kernels, kernels
    compiled = files("*.nbc")
    result = subprocess.run(
        [sys.executable, "findaline.py", "--elevation-file", os.path.join(DATA, "zabi_kon_nmt.tif"),
         "--surface-file", os.path.join(DATA, "zabi_kon_nmpt.tif"), "--northing", "254608", "--easting", "553966",
         "--radius", "290", "--water", "off", "--fill-gaps", "off", "--ortho", "never", "--no-plot", "--yes",
         "--access", "--data-dir", str(tmp_path / "clip")],
        cwd=REPO, capture_output=True, text=True, encoding="utf-8", timeout=600, env=env)
    assert result.returncode == 0, result.stdout + result.stderr
    assert files("*.nbc") == compiled


PAGE_SCRIPT = r"""
const fs = require("fs");
const read = (path) => { const t = fs.readFileSync(path, "utf-8"); return JSON.parse(t.slice(t.indexOf(" = {") + 3).trim().replace(/;$/, "")); };
const off = read(process.argv[2]), on = read(process.argv[3]);
const lines = (d) => d.lines.map((r) => m.toLine(r, undefined, d.terrain, d.ends));
const columns = (d) => { const c = m.lineColumns(d.lines, d.terrain, d.ends); return d.lines.map((_, i) => m.lineAt(c, i)); };
const text = (ls) => JSON.stringify(ls);
// a line without its two marks, and the marks met (as text: "0", "1", "2", or "null" in a run without them)
const bare = (ls) => ls.map(({access1, access2, ...rest}) => rest);
const marks = (ls) => [...new Set(ls.flatMap((l) => [String(l.access1), String(l.access2)]))].sort();
console.log(JSON.stringify({n: on.lines.length, rows: text(bare(lines(on))) === text(bare(lines(off))),
                            cols: text(bare(columns(on))) === text(bare(columns(off))), same: text(columns(on)) === text(lines(on)),
                            on: [marks(lines(on)), marks(columns(on))], off: [marks(lines(off)), marks(columns(off))]}));
"""


@pytest.mark.skipif(shutil.which("node") is None or not os.path.isdir(os.path.join(VIEWER, "node_modules", "esbuild")),
                    reason="needs Node and `npm install` in viewer/")
def test_the_page_reads_the_run_as_without_the_option_and_its_marks(tmp_path, scene_runs):
    """The rows' reader of the tests (viewer/test/rows.ts toLine, lineColumns; types.ts lineAt, the page's) gives
    every line of a run made with --access the very values of the run made without it, and beside them the two
    access values its head's "ends" names (step 1d-P: `Line.access1`/`access2`, 0, 1 or 2), the same from the rows
    and from the columns; the run made without the option reads null for both."""
    bundle = tmp_path / "types.cjs"
    subprocess.run(["node", "-e", f"require('esbuild').buildSync({{entryPoints: ['test/types_rows.ts'], bundle: true, "
                                  f"format: 'cjs', platform: 'node', outfile: {json.dumps(str(bundle))}}})"],
                   cwd=VIEWER, check=True)
    off, on = (_old_copy(scene_runs[name], tmp_path) for name in ("off", "on"))  # runs of before (data.js)
    for file in ("data.js", "lines.js"):
        script = tmp_path / "page-test.cjs"
        script.write_text(f"const m = require({json.dumps(str(bundle))});\n{PAGE_SCRIPT}", encoding="utf-8")
        result = subprocess.run(["node", str(script), str(off / file), str(on / file)],
                                capture_output=True, text=True, encoding="utf-8", check=True)
        out = json.loads(result.stdout)
        assert (out["rows"], out["cols"], out["same"]) == (True, True, True) and out["n"] > 50, (file, out)
        assert out["on"][0] == out["on"][1] and set(out["on"][0]) <= {"0", "1", "2"} and out["on"][0], (file, out)
        assert out["off"] == [["null"], ["null"]], (file, out)
        assert re.search(r'"ends":\["access1","access2"\]', (on / file).read_text(encoding="utf-8"))


ACCESS_STORE_SCRIPT = r"""
const fs = require("fs");
const folder = process.argv[2];
const bytes = (p) => { const b = fs.readFileSync(p), ab = new ArrayBuffer(b.length); new Uint8Array(ab).set(b); return ab; };
const window = {};
new Function("window", fs.readFileSync(folder + "/data.js", "utf-8"))(window);
const data = window.FINDALINE_RUN;
const table = m.tableFromIPC(new Uint8Array(bytes(folder + "/lines.arrow")));
const at = (name) => data.ends.indexOf(name);
const bad = [];
for (const name of ["access1", "access2"]) {
  const column = table.getChild(name);
  if (!column) { bad.push([name, "no column"]); continue; }
  const k = 25 + at(name), type = column.type.toString();
  if (type !== "Uint8") bad.push([name, type]);
  data.lines.forEach((row, i) => { if (column.get(i) !== row[k]) bad.push([name, i, row[k], column.get(i)]); });
}
console.log(JSON.stringify({bad: bad.slice(0, 20), n: data.lines.length, rows: table.numRows, ends: data.ends}));
"""


@pytest.mark.skipif(shutil.which("node") is None or not os.path.isdir(os.path.join(VIEWER, "node_modules", "esbuild")),
                    reason="needs Node and `npm install` in viewer/")
def test_the_page_reads_the_store_of_a_run_with_the_option(tmp_path, scene_runs):
    """The page's store reader (result/load.ts readStore, types.ts storedColumns) reads a run made with --access with
    the same Line values, profiles, keys and head as its data.js, and the page's model on it gives data.js's spots and
    counts (test_viewer.py's STORE_SCRIPT, with Python's linestore.read as its reference); the store's access1,
    access2 (apache-arrow, the page's library) are uint8 with each row's values of data.js (named by its "ends"). Its
    data.js is written from Python's reading of the store (tests/old_scripts.py); the store's fidelity is
    test_linestore's."""
    sys.path.insert(0, os.path.join(REPO, "tests"))
    from test_viewer import STORE_SCRIPT, _run_node, _store_bundle, python_reference
    folder = _old_copy(scene_runs["on"], tmp_path)  # its data.js beside the store: the page's reference
    cases = tmp_path / "cases.json"
    cases.write_text(json.dumps({"access": str(folder).replace("\\", "/")}), encoding="utf-8")
    reference = python_reference({"access": folder}, tmp_path)
    out = _run_node(tmp_path, _store_bundle(tmp_path), STORE_SCRIPT, cases, reference)["access"]
    assert out["python"] == [] and out["columns"] >= 27, out
    assert out["bad"] == [] and out["head"] and out["n"] == out["length"] > 50, out
    assert out["model"]["differ"] == [] and out["model"]["lines"] == out["n"]
    entry = tmp_path / "arrow_entry.ts"
    entry.write_text('export { tableFromIPC } from "apache-arrow";' + chr(10), encoding="utf-8")
    bundle = tmp_path / "arrow.cjs"
    subprocess.run(["node", "-e", f"require('esbuild').buildSync({{entryPoints: [{json.dumps(str(entry))}], "
                                  f"bundle: true, format: 'cjs', platform: 'node', outfile: {json.dumps(str(bundle))}, "
                                  f"nodePaths: [{json.dumps(os.path.join(VIEWER, 'node_modules'))}]}})"],
                   cwd=VIEWER, check=True)
    access_out = _run_node(tmp_path, bundle, ACCESS_STORE_SCRIPT, folder)
    assert access_out["bad"] == [] and access_out["n"] == access_out["rows"] > 50, access_out
    assert access_out["ends"] == ["access1", "access2"]


if __name__ == "__main__":  # the rule's picks at the constants of the day, beside RULE_CASES's table
    import progress
    progress.utf8_output()
    for _case, _picks in rule_table().items():
        print(_case, _picks, "" if _picks == RULE_CASES[_case][1] else "(differs from RULE_CASES)")
