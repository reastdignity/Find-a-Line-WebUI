"""The size of a search before its pairs (search.sample_estimate, _estimate_check: docs/line-volume/spec-search.md
section 2) and count_tile's sag table built once per process (spec-search.md 5.2). Offline, on the Żabi Koń
clip of tests/data."""

import dataclasses
import gc
import json
import math
import os
import sys

import numpy as np
import pytest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)
DATA = os.path.join(REPO, "tests", "data")
CLIP = os.path.join(DATA, "zabi_kon_nmt.tif")
OFFLINE_ENV = {"HTTP_PROXY": "http://127.0.0.1:9", "HTTPS_PROXY": "http://127.0.0.1:9", "NO_PROXY": ""}
POINT = {"northing": 254608, "easting": 553966, "radius": 290}
SAG = {"model": "sag", "end_zone": 5, "anchor_lift": 2}  # many more lines than the formula's, both rigging classes


@pytest.fixture
def offline(monkeypatch):
    for key, value in OFFLINE_ENV.items():
        monkeypatch.setenv(key, value)


def _plan(tmp_path, limits=None, **values):
    import search
    from params import SearchParams
    params = SearchParams(**{"elevation_file": CLIP, "water": "off", "fill_gaps": "off", "ortho": "never",
                             **values})
    paths = search.Paths(str(tmp_path), str(tmp_path / "work"))
    os.makedirs(paths.work, exist_ok=True)
    return search.plan_search(params, paths, lambda kind, text: None, limits=limits)


def _counts(parts) -> tuple:
    """The lines of a count's parts and the sums of their clearances and lengths (order free)."""
    return (sum(len(p) for p in parts), round(sum(float(p.columns["clearance"].sum()) for p in parts), 6),
            round(sum(float(p.columns["length"].sum()) for p in parts), 6))


def test_count_tile_takes_the_sag_table_of_the_process(tmp_path, offline, monkeypatch):
    """count_tile without a sag table counts the lines of one with the table given, and builds the
    table of a rigging and the lengths once per process (search._sag_table, as _lines): not again for
    the next tile."""
    import sag as sg
    import search
    plan = _plan(tmp_path, **POINT, **SAG)
    data = search.prepare_data(plan)
    given = []
    search.count_tile(plan, data, None, given.append,
                      sg.EnvelopeTable(plan.rigging, plan.params.min_length, plan.params.max_length))
    built = []
    table = sg.EnvelopeTable
    monkeypatch.setattr(search, "_SAG_TABLES", {})
    monkeypatch.setattr(sg, "EnvelopeTable", lambda *a, **k: (built.append(a), table(*a, **k))[1])
    counted = [[], []]
    for parts in counted:
        search.count_tile(plan, data, None, parts.append)
    assert len(built) == 1, built
    assert _counts(counted[0]) == _counts(counted[1]) == _counts(given) and _counts(given)[0] > 0
    del data
    gc.collect()


# --- the sample (spec-search.md 2) ---

SQUARE_AREA = {"type": "Polygon", "coordinates": [[[19.7522, 50.1546], [19.7590, 50.1546], [19.7590, 50.1580],
                                                   [19.7522, 50.1580], [19.7522, 50.1546]]]}
TILES = {"geometry": {"type": "FeatureCollection", "features": [{"type": "Feature", "properties": {},
                                                                 "geometry": SQUARE_AREA}]},
         "max_length": 150, "tile_size": 150}  # an area of the clip in many tiles (test_public's)


def _estimates(monkeypatch) -> list:
    """The arguments of every _estimate_check call from now on: [(estimate, se, pixels)]."""
    import search
    seen, check = [], search._estimate_check
    monkeypatch.setattr(search, "_estimate_check",
                        lambda plan, estimate, se, pixels: (seen.append((estimate, se, pixels)),
                                                            check(plan, estimate, se, pixels))[1])
    return seen


# The seed of the 2 % sample for the tests that need an estimate of some size from the plain search of POINT
# (test_the_band_and_its_codes, test_a_pass_that_crosses_with_its_last_part_ends_as_today's first part,
# test_the_worker_tells_the_estimate). The app's default, the first 8 hex digits of the search's hash, holds the
# clip's absolute path, so the sample changed with the folder of the checkout: at one folder its 12 of the 620 open
# anchors started no line (estimate 0) and two of these tests failed there. Seeds 0-99 measured (2026-12-04): estimates
# from 0 (seed 41 alone) to 5 528, in steps of 620 / 12 lines. Seed 66 gives 1 395 (standard error 725), 7 % over the
# 1 301 lines the search finds: far from 0 and from the tests' bounds (over 10 and 12). test_the_band_and_its_codes
# runs with UNDER_SEED as well (its "close" case has an outcome for each side of the exact count). The app's own rule
# stays shown by test_the_same_estimate_for_any_number_of_threads and
# test_the_estimate_and_its_variance_against_every_unit.
SEED = 66
# Seed 15 gives 1 137 (standard error 452), 13 % under the 1 301 lines the search finds and far from 0: a "close"
# limit of 1 137 is under the exact count, so the full search's checks refuse it.
UNDER_SEED = 15


def _pin_seed(monkeypatch, seed: int = SEED):
    """search.sample_estimate with `seed` where its caller passes no seed (find_lines, search_lines and the worker's
    phases call it through the module), so every checkout draws the same sample."""
    import search
    real = search.sample_estimate
    pinned = seed
    monkeypatch.setattr(search, "sample_estimate",
                        lambda *a, seed=None, **k: real(*a, seed=pinned if seed is None else seed, **k))


def _ready(plan):
    """Step 1, step 2's anchors and the sag table of a plan of one grid."""
    import search
    data = search.prepare_data(plan)
    p = plan.params
    table = search._sag_table(dataclasses.astuple(plan.rigging), p.min_length, p.max_length) \
        if p.model == "sag" else None
    return data, search._anchors(plan, data), table


@pytest.mark.parametrize("values", [{}, SAG, {"model": "sag", "max_anchor_diff_m": 3}])
def test_open_anchors_are_the_line_searchs(tmp_path, offline, monkeypatch, values):
    """The anchors the sample draws from (search._open_anchors, find_valid_lines' set-up of
    free_directions repeated in _open_directions) are exactly the line search's useful anchors: as many,
    and every one of them starts pairs when they are the first-anchor mask; and the three arrays of
    _open_directions (useful, rings, slot) equal those find_valid_lines computes itself."""
    import linesearch as ls
    import search
    plan = _plan(tmp_path, **POINT, **values)
    data, found, table = _ready(plan)
    useful = search._open_anchors(plan, data, found, table)
    assert len(useful) and np.all(np.diff(useful) > 0)
    mask = np.zeros(len(found.anchors), dtype=bool)
    mask[useful] = True
    plan.funnel = {}
    computed, real = [], ls.free_directions
    monkeypatch.setattr(ls, "free_directions", lambda *a: (computed.append(real(*a)), computed[-1])[1])
    search._pair_search(plan, data, found, None, table, sink=lambda part: None, first=mask)
    assert plan.funnel["open"] == plan.funnel["todo"] == len(useful), (plan.funnel, len(useful))
    assert len(computed) == 1
    given = search._open_directions(plan, data, found, table)
    assert len(given) == len(computed[0]) == 3
    for mine, theirs in zip(given, computed[0]):
        assert mine.dtype == theirs.dtype and np.array_equal(mine, theirs)
    del data
    gc.collect()


def test_the_sample_asks_for_its_directions_once(tmp_path, offline, monkeypatch):
    """A sample computes linesearch.free_directions once (_open_directions) and hands them to its pair search,
    which does not compute them again; the estimate is the same as with the pair search computing its own
    (find_valid_lines without directions), for one grid and a tile's core, with and without the square rule."""
    import linesearch as ls
    import search
    for square in (0, 5):
        plan = _plan(tmp_path / str(square), **POINT, **SAG, same_line_square=square)
        data, found, table = _ready(plan)
        cx, cy = plan.center_xy
        for core in (None, (cx - 150.3, cy - 120.7, cx + 130.1, cy + 140.9)):
            calls, real = [], ls.free_directions
            monkeypatch.setattr(ls, "free_directions", lambda *a: (calls.append(1), real(*a))[1])
            got = search.sample_estimate(plan, data, found, core, table, 0, fraction=0.25)
            assert len(calls) == 1, calls
            monkeypatch.setattr(ls, "free_directions", real)
            pair_search = search._pair_search
            monkeypatch.setattr(search, "_pair_search",  # the pair search without the sample's directions: its own
                                lambda *a, directions=None, **k: pair_search(*a, **k))
            assert search.sample_estimate(plan, data, found, core, table, 0, fraction=0.25) == got and got[0] > 0
            monkeypatch.setattr(search, "_pair_search", pair_search)
        del data
        gc.collect()


def test_directions_of_other_anchors_are_refused(tmp_path, offline):
    """find_valid_lines refuses directions whose slot is not one per anchor (directions handed to the wrong
    anchors)."""
    import search
    plan = _plan(tmp_path, **POINT)
    data, found, table = _ready(plan)
    useful, rings, slot = search._open_directions(plan, data, found, table)
    for wrong in (slot[:-1], np.concatenate([slot, slot[:1]])):
        with pytest.raises(ValueError, match="directions of"):
            search._pair_search(plan, data, found, None, table, sink=lambda part: None,
                                directions=(useful, rings, wrong))
    del data
    gc.collect()


def test_a_fraction_of_one_counts_every_line(tmp_path, offline, monkeypatch):
    """With a sample of every unit the estimate is the exact count: the lines of one grid and of an
    area in tiles (every tile sampled before the first tile's pairs, from its window and its own
    anchors), and with the square rule the keys seen from their first square, at most the lines the
    grid or the tiles kept and hardly fewer (a key whose lines all start in its second square)."""
    import search
    from settings import Limits
    monkeypatch.setattr(search, "SAMPLE_FRACTION", 1.0)
    seen = _estimates(monkeypatch)
    calls = []
    sample, lines_of = search.sample_estimate, search._lines
    monkeypatch.setattr(search, "sample_estimate", lambda *a, **k: (calls.append(("sample", a[5])), sample(*a, **k))[1])
    monkeypatch.setattr(search, "_lines", lambda *a, **k: (calls.append(("tile", len(a) > 2 and a[2] is not None)),
                                                           lines_of(*a, **k))[1])
    for name, values, square, share in (("grid", POINT, 0, 1), ("tiles", TILES, 0, 1),
                                        ("grid-sq", {**POINT, **SAG}, 5, 0.999), ("tiles-sq", {**TILES, **SAG}, 5, 0.99)):
        seen.clear()
        calls.clear()
        plan = _plan(tmp_path / name, Limits(), same_line_square=square, **values)
        lines, _ = search.search_lines(plan)
        assert len(seen) == 1, seen
        estimate, se, _ = seen[0]
        assert se == 0 and plan.funnel["estimate"] == estimate  # every unit: no variance
        if plan.tiles:  # each tile with anchors sampled once, all of them before the first tile's own steps
            tiles = [c for c in calls if c[0] == "tile"]
            samples = [k for kind, k in calls if kind == "sample"]
            assert len(tiles) == len(plan.tiles) > 4 and all(core for _, core in tiles)
            assert samples == sorted(set(samples)) and len(samples) > 4 and calls.index(tiles[0]) == len(samples)
        if not square:
            assert estimate == len(lines.results) == plan.funnel["lines"], (name, estimate, len(lines.results))
        else:  # the kept lines (a tiled search's before their join: the funnel's "lines"); measured 18 577 of
            # 18 593 in one grid, 6 364 of 6 405 (0.64 % under) in the tiles of 150 m: 1 % there, not the 0.1 % of
            # one grid, because small tiles carry a larger share of squares cut by a core edge, whose keys a tile
            # sees only from their second square (part M2 measured 0.013 % on GZ1, up to 0.69 % on DOL and 1.14 % on
            # BEL with tiles of kilometres)
            kept = plan.funnel["lines"]
            assert share * kept <= estimate <= kept, (name, estimate, kept)
        del lines
        gc.collect()


@pytest.mark.parametrize("square", [0, 5])
def test_the_estimate_and_its_variance_against_every_unit(tmp_path, offline, square):
    """sample_estimate's estimate, variance, k and n equal an independent computation from one pair search
    from every useful anchor of the core (the code review's check): the lines (anchors) or the distinct keys
    seen from their first square (squares) of each unit, the units drawn by the same generator, and
    Horvitz-Thompson n² (1 - k/n) s² / k; one grid and a core that cuts squares and the circle."""
    import contextlib
    import io
    import samelines
    import search
    plan = _plan(tmp_path, **POINT, **SAG, same_line_square=square)
    data, found, table = _ready(plan)
    grid, anchors = plan.grid, found.anchors
    cx, cy = plan.center_xy
    for core in (None, (cx - 150.3, cy - 120.7, cx + 130.1, cy + 140.9)):
        useful = search._open_anchors(plan, data, found, table)
        if core is not None:
            x, y = grid.pixel_to_xy(anchors[useful, 0], anchors[useful, 1])
            useful = useful[(core[0] <= x) & (x < core[2]) & (core[1] <= y) & (y < core[3])]
        index = {(int(r), int(c)): i for i, (r, c) in enumerate(anchors)}
        firsts, keys = [], set()

        def sink(part):
            a1, a2 = np.asarray(part.columns["a1"]), np.asarray(part.columns["a2"])
            x1, y1 = grid.pixel_to_xy(a1[:, 0], a1[:, 1])
            x2, y2 = grid.pixel_to_xy(a2[:, 0], a2[:, 1])
            one = (x1 < x2) | ((x1 == x2) & (y1 <= y2))
            firsts.extend(index[(int(r), int(c))] for r, c in np.where(one[:, None], a1, a2))
            if square:
                xa, ya = np.where(one, x1, x2), np.where(one, y1, y2)
                ka, kb = samelines.square_keys(xa, ya, np.where(one, x2, x1), np.where(one, y2, y1), plan.square)
                own = (np.floor(xa / plan.square).astype(np.int64) << 32) + np.floor(ya / plan.square).astype(np.int64)
                keys.update((a, b) for a, b, m in zip(ka.tolist(), kb.tolist(), (ka == own).tolist()) if m)

        mask = np.zeros(len(anchors), dtype=bool)
        mask[useful] = True
        with contextlib.redirect_stdout(io.StringIO()):
            search._pair_search(dataclasses.replace(plan, funnel={}), data, found, core, table, sink=sink, first=mask)
        assert np.isin(firsts, useful).all() and len(firsts) > 1000
        if square:
            x, y = grid.pixel_to_xy(anchors[useful, 0], anchors[useful, 1])
            units = np.unique((np.floor(x / plan.square).astype(np.int64) << 32)
                              + np.floor(y / plan.square).astype(np.int64)).tolist()
            per = dict.fromkeys(units, 0)
            for a, _ in keys:
                per[a] += 1
            each = np.array([per[u] for u in units], dtype=np.float64)
        else:
            each = np.bincount(np.searchsorted(useful, firsts), minlength=len(useful)).astype(np.float64)
        n, seed = len(each), int(search._search_hash(plan)[:8], 16)
        for fraction in (0.02, 0.25):
            k = max(1, int(round(fraction * n)))
            drawn = each[np.random.default_rng([seed, 3]).permutation(n)[:k]]
            expect, variance = drawn.sum() * n / k, n ** 2 * (1 - k / n) * drawn.var(ddof=1) / k
            got = search.sample_estimate(plan, data, found, core, table, 3, fraction=fraction, seed=seed)
            assert got[2:] == (k, n) and variance > 0, (got, k, n)
            assert abs(got[0] - expect) <= 1e-6 * expect and abs(got[1] - variance) <= 1e-6 * variance, (got, expect, variance)
    del data
    gc.collect()


@pytest.mark.parametrize("square", [0, 5])
def test_the_same_estimate_for_any_number_of_threads(tmp_path, offline, square):
    """The estimate (both designs) does not depend on the number of threads, and the search's seed is
    the first 8 hex digits of its hash: another seed draws another sample."""
    import search
    plan = _plan(tmp_path, **POINT, **SAG, same_line_square=square)
    data, found, table = _ready(plan)
    results = []
    for threads in (1, 3):
        threaded = dataclasses.replace(plan, params=plan.params.model_copy(update={"threads": threads}))
        results.append(search.sample_estimate(threaded, data, found, None, table, 0))
    assert results[0] == results[1] and results[0][0] > 0 and results[0][2] > 1, results
    seed = int(search._search_hash(plan)[:8], 16)
    assert search.sample_estimate(plan, data, found, None, table, 0, seed=seed) == results[0]
    assert search.sample_estimate(plan, data, found, None, table, 0, seed=seed + 1) != results[0]
    del data
    gc.collect()


@pytest.mark.parametrize("seed, close_refused", [(SEED, False), (UNDER_SEED, True)], ids=["over", "under"])
def test_the_band_and_its_codes(tmp_path, offline, monkeypatch, seed, close_refused):
    """Over 1.25 times the line limit the search is refused at once, before its own pairs
    (too_many_lines_estimate, with the advice); from 0.8 times it goes on with the warning that it is
    close and the full search's checks decide; below, only the note of the estimate. The memory the
    same way (too_many_lines_memory_estimate). The estimate goes to the funnel. With an estimate over the
    exact count (SEED) the close search is accepted, with one under it (UNDER_SEED) the full search's
    checks refuse it."""
    import messages
    import search
    from settings import Limits
    plan = _plan(tmp_path, Limits(), **POINT)
    data = search.prepare_data(plan)
    pixels = plan.grid.width * plan.grid.height
    _pin_seed(monkeypatch, seed)
    seen = _estimates(monkeypatch)
    events = []
    plan.emit = lambda kind, text: events.append((kind, getattr(text, "code", None), getattr(text, "params", None)))
    exact = len(search.find_lines(plan, data).results)
    estimate, se, at = seen[-1]
    n = int(round(estimate))
    assert at == pixels and estimate > 0 and plan.funnel["estimate"] == n and plan.funnel["lines"] == exact
    coded = [e for e in events if e[1]]
    assert [e[:2] for e in coded] == [("info", "estimate_lines")], events
    assert coded[0][2]["n"] == n and coded[0][2]["lo"] <= n <= coded[0][2]["hi"]
    pairs, real = [], search._pair_search
    monkeypatch.setattr(search, "_pair_search", lambda *a, **k: (pairs.append(k.get("first")), real(*a, **k))[1])

    def search_with(limits, memory=None):
        events.clear()
        pairs.clear()
        plan.limits, plan.memory, plan.funnel = limits, memory, {}
        return search.find_lines(plan, data)

    for limits, memory, code, limit in ((Limits(lines_max=int(estimate / 1.3)), None, "too_many_lines_estimate",
                                         int(estimate / 1.3)),
                                        (Limits(), int(search.memory_needed(pixels, int(estimate / 1.3))),
                                         "too_many_lines_memory_estimate", int(estimate / 1.3))):
        with pytest.raises(search.SearchError) as error:
            search_with(limits, memory)
        assert error.value.code == code and error.value.params["max"] == limit, error.value.params
        assert error.value.params["n"] == n and error.value.params["advice"] == messages.line_advice(plan.params)
        assert len(pairs) == 1 and pairs[0] is not None  # the sample's pairs only, never the search's
        assert "estimated from a sample" in str(error.value) and "--same-line-square 5" in str(error.value)
        assert plan.funnel["estimate"] == n
    # close (between 0.8 and 1.25 times the limit): it goes on, the full search's checks decide at its end
    close = int(round(estimate))
    refused = None
    try:
        assert len(search_with(Limits(lines_max=close)).results) == exact <= close
    except search.SearchError as error:
        assert exact > close and error.code in ("too_many_lines_early", "too_many_lines"), error
        refused = error.code
    assert (refused is not None) == close_refused, (seed, close, exact, refused)  # this seed's outcome of the two
    coded = [e for e in events if e[1]]
    assert [e[:2] for e in coded] == [("info", "estimate_lines"), ("warning", "estimate_close")], events
    assert coded[-1][2]["max"] == close and len(pairs) == 2 and pairs[1] is None
    # far below the limit: the note only. The limit is above the exact count too, whatever seed draws the sample (an
    # estimate far under the exact count would put a limit of estimate / 0.7 under the lines found)
    assert len(search_with(Limits(lines_max=max(int(estimate / 0.7), exact) + 1)).results) == exact
    assert [e[:2] for e in events if e[1]] == [("info", "estimate_lines")], events
    del data
    gc.collect()


def test_no_sample_without_limits_or_the_early_stop(tmp_path, offline, monkeypatch):
    """The command line and the regression set (no limits, no memory) never sample, nor a search with
    Limits.lines_early_stop false (no funnel "estimate"); a search with the switch on does."""
    import search
    from settings import Limits
    calls = []
    sample = search.sample_estimate
    monkeypatch.setattr(search, "sample_estimate", lambda *a, **k: (calls.append(1), sample(*a, **k))[1])
    for name, limits, sampled in (("cli", None, False), ("off", Limits(lines_early_stop=False), False),
                                  ("on", Limits(), True)):
        calls.clear()
        plan = _plan(tmp_path / name, limits, **POINT)
        assert (plan.memory is None) == (limits is None)
        search.search_lines(plan)
        assert bool(calls) == sampled and ("estimate" in plan.funnel) == sampled, name
        gc.collect()


def test_the_worker_tells_the_estimate(tmp_path, offline, monkeypatch):
    """The web worker (jobs.run_phase on the public site): a job far over the line limit fails with the
    estimate's refusal, its page's text and code; one under it gets the note of the estimate as an event in
    the page's words, and the estimate beside the lines in the funnel (job_funnel). The estimate's two
    disagreements can be counted: a job it refused keeps its estimate ("refused_estimate"), a job it let go on
    that the early check refused keeps its estimate and the lines it stopped at ("refused_after_estimate",
    "refused_lines"); neither writes the finished searches' FUNNEL_STEPS."""
    import sqlite3
    import jobs as jb
    import osm
    import progress
    import search
    from settings import Limits
    monkeypatch.setattr(sys, "stdout", sys.stdout)  # run_phase in this process: what it changes is put back
    monkeypatch.setattr(progress, "TEXT_INTERVAL", progress.TEXT_INTERVAL)
    monkeypatch.setattr(progress, "_listeners", list(progress._listeners))
    monkeypatch.setattr(osm, "BEFORE_REQUEST", osm.BEFORE_REQUEST)
    _pin_seed(monkeypatch)
    seen = _estimates(monkeypatch)
    jobs = jb.Jobs(str(tmp_path), public=True)
    request = {"params": {"elevation_file": CLIP, "water": "off", "fill_gaps": "off", "nmpt": "off", "ortho": "never",
                          **POINT}, "geometry": None}
    rows = {}
    for name, lines_max, factor in (("refused", 10, search.REFUSE_FACTOR), ("accepted", 1_000_000, search.REFUSE_FACTOR),
                                    ("stopped", 10, float("inf"))):  # the estimate lets it go on: the early check stops it
        monkeypatch.setattr(search, "REFUSE_FACTOR", factor)
        limits = Limits(lines_max=lines_max)
        job = jobs.add(request, name, user_id=7)
        jobs.claim("queued", "downloading", "w1")
        jb.run_phase(str(tmp_path), job, "download", limits, True)
        jobs.claim("ready", "computing", "w1")
        jb.run_phase(str(tmp_path), job, "compute", limits, True)
        db = sqlite3.connect(tmp_path / "jobs.sqlite")
        funnel = dict(db.execute("SELECT step, count FROM job_funnel WHERE job_id = ?", (job,)).fetchall())
        db.close()
        rows[name] = (jobs.get(job), [e["data"] for e in jobs.events(0, job) if e["kind"] in ("info", "warning")],
                      funnel, int(round(seen[-1][0])))
        gc.collect()
    row, said, funnel, estimate = rows["refused"]
    assert row["status"] == "failed" and json.loads(row["error_info"])["code"] == "too_many_lines_estimate", row
    assert row["error"].startswith("About ") and "at most 10 on this site. To find fewer lines" in row["error"], row
    assert funnel == {"refused_estimate": estimate} and estimate > 12, funnel
    row, said, funnel, estimate = rows["stopped"]
    info = json.loads(row["error_info"])
    assert row["status"] == "failed" and info["code"] == "too_many_lines_early", row
    assert funnel == {"refused_after_estimate": estimate, "refused_lines": info["params"]["n"]} and estimate > 12
    assert info["params"]["n"] > 10, funnel
    row, said, funnel, estimate = rows["accepted"]
    assert row["status"] == "done", row["error"]
    notes = [text for text in said if text.startswith("About ") and text.endswith(" with these settings.")]
    assert len(notes) == 1 and "--" not in notes[0] and "estimated" not in notes[0], said
    assert notes[0] == f"About {search._lines_text(estimate)} lines (" + notes[0].split(" lines (")[1], notes
    assert set(funnel) == set(jb.FUNNEL_STEPS) and funnel["estimate"] == estimate and funnel["lines"] > 0, funnel


# --- the estimate's stop (docs/search-limits/spec.md 5.1): the pass stops when its refusal is certain and work is left


def _small_parts(monkeypatch):
    """Parts of a few anchors each in find_valid_lines' sink path, so one sample of the clip has many parts (with the
    sizes of linesearch the clip's sample is one part: no stop can fire there)."""
    import linesearch as ls
    monkeypatch.setattr(ls, "SINK_CHUNK", 16)
    monkeypatch.setattr(ls, "EVAL_PART", 1)
    monkeypatch.setattr(ls, "SINK_PART", 64)


def _parts(monkeypatch) -> list:
    """The valid lines of every evaluated part from now on (linesearch.evaluate_lines, the sink path's too)."""
    import linesearch as ls
    seen, real = [], ls.evaluate_lines
    monkeypatch.setattr(ls, "evaluate_lines", lambda *a, **k: (lambda t: (seen.append(len(t)), t)[1])(real(*a, **k)))
    return seen


def _whole_pass(monkeypatch):
    """The pass without its stop (_stop_limit None): the outcome of the code before the stop."""
    import search
    monkeypatch.setattr(search, "_stop_limit", lambda plan, pixels: None)


def _outcome(search, plan, data, seen, events) -> tuple:
    """find_lines of a plan of one grid: ("accepted", _estimate_check's arguments, the coded messages) or
    ("refused", code, params, _estimate_check's arguments)."""
    seen.clear()
    events.clear()
    plan.funnel = {}
    try:
        search.find_lines(plan, data)
    except search.SearchError as error:
        return "refused", error.code, error.params, list(seen)
    return "accepted", list(seen), list(events)


def _one_grid(tmp_path, monkeypatch, square=0, **limits):
    """A plan of the clip's circle with the sag model and many parts (a sample of every unit: n / k is 1), its
    prepared data, the estimate's arguments seen and the coded messages."""
    import search
    from settings import Limits
    monkeypatch.setattr(search, "SAMPLE_FRACTION", 1.0)
    _small_parts(monkeypatch)
    plan = _plan(tmp_path, Limits(**limits), **POINT, **SAG, same_line_square=square)
    data = search.prepare_data(plan)
    events = []
    plan.emit = lambda kind, text: events.append((kind, getattr(text, "code", None), getattr(text, "params", None)))
    return plan, data, _estimates(monkeypatch), events


def _whole_estimate(search, plan, data, monkeypatch) -> float:
    """The whole pass's estimate of a plan of one grid (its own sample, without a stop)."""
    p = plan.params
    table = search._sag_table(dataclasses.astuple(plan.rigging), p.min_length, p.max_length)
    quiet = dataclasses.replace(plan, emit=lambda kind, text: None, funnel={})
    return search.sample_estimate(quiet, data, search._anchors(quiet, data), None, table, 0)[0]


def test_the_stop_fires_inside_a_tile(tmp_path, offline, monkeypatch):
    """With many parts the pass stops in the middle of its sample: the stopped refusal (its code, n over the limit
    compared and not over the whole pass's estimate, its words and the advice), one part after the crossing and no
    further, no decision on a whole estimate."""
    import messages
    import search
    from settings import Limits
    plan, data, seen, events = _one_grid(tmp_path, monkeypatch)
    parts = _parts(monkeypatch)
    whole = _whole_estimate(search, plan, data, monkeypatch)
    every = list(parts)
    assert len(every) > 20 and whole == sum(every) > 1000, (len(every), whole)
    lines_max = int(whole / search.REFUSE_FACTOR / 3)
    plan.limits = Limits(lines_max=lines_max)
    parts.clear()
    result = _outcome(search, plan, data, seen, events)
    assert result[:2] == ("refused", "too_many_lines_estimate_stopped"), result
    params, checks = result[2], result[3]
    crossing = next(i for i in range(len(every)) if sum(every[:i + 1]) > search.REFUSE_FACTOR * lines_max)
    assert len(parts) == crossing + 2 < len(every), (len(parts), crossing)  # one more part, then the stop
    assert params["n"] == sum(every[:crossing + 1]) and search.REFUSE_FACTOR * lines_max < params["n"] < whole
    assert params["more"] == search._lines_text_down(params["n"]) and params["max"] == lines_max
    assert params["limit"] == search._lines_text(lines_max) and params["advice"] == messages.line_advice(plan.params)
    assert checks == [] and "estimate" not in plan.funnel  # never a decision on a whole estimate
    del data
    gc.collect()


def test_a_pass_that_crosses_with_its_last_part_ends_as_today(tmp_path, offline, monkeypatch):
    """A sample of one part (the clip's at the sizes of linesearch) and a sample of many parts whose last part
    crosses the limit: the whole estimate decides, with today's code, parameters (about, low, high), sentence and
    funnel's estimate."""
    import search
    from settings import Limits
    # one part: the default sizes
    plan = _plan(tmp_path / "one", Limits(), **POINT)
    data = search.prepare_data(plan)
    _pin_seed(monkeypatch)
    seen = _estimates(monkeypatch)
    parts = _parts(monkeypatch)
    search.find_lines(plan, data)
    estimate = seen[-1][0]
    assert parts[0] > 0 and estimate > 10
    plan.limits, plan.funnel = Limits(lines_max=int(estimate / 1.3)), {}
    parts.clear()
    with pytest.raises(search.SearchError) as error:
        search.find_lines(plan, data)
    assert len(parts) == 1 and error.value.code == "too_many_lines_estimate"  # the sample's one part
    assert {"about", "low", "high"} <= set(error.value.params) and plan.funnel["estimate"] == int(round(estimate))
    del data
    gc.collect()
    # many parts, the last one crossing: anchors per part chosen so the last part holds lines
    import linesearch as ls
    plan, data, seen, events = _one_grid(tmp_path / "many", monkeypatch)
    parts = _parts(monkeypatch)
    for chunk in range(16, 48):
        monkeypatch.setattr(ls, "SINK_CHUNK", chunk)
        parts.clear()
        whole = _whole_estimate(search, plan, data, monkeypatch)
        if parts[-1] >= 2:
            break
    every = list(parts)
    lines_max = int((whole - 0.5) / search.REFUSE_FACTOR)  # under the whole estimate, over all parts but the last
    assert len(every) > 20 and sum(every[:-1]) <= search.REFUSE_FACTOR * lines_max < whole, (every[-3:], lines_max)
    plan.limits = Limits(lines_max=lines_max)
    parts.clear()
    result = _outcome(search, plan, data, seen, events)
    assert result[:2] == ("refused", "too_many_lines_estimate"), result
    assert result[3] == [(whole, 0.0, plan.grid.width * plan.grid.height)] and len(parts) == len(every)
    assert result[2]["about"] == search._lines_text(int(round(whole))) and plan.funnel["estimate"] == int(round(whole))
    del data
    gc.collect()


@pytest.mark.parametrize("square", [0, 5])
def test_the_stop_refuses_only_what_the_whole_pass_refuses(tmp_path, offline, monkeypatch, square):
    """Over a ladder of line limits around the whole pass's estimate, the outcome with the stop equals the whole
    pass's: accepted with equal estimate, variance and messages, or refused for the same reason (a stopped refusal
    only where the whole pass refuses at the estimate). One rung just under the limit: armed, it does not fire."""
    import search
    from settings import Limits
    plan, data, seen, events = _one_grid(tmp_path, monkeypatch, square=square)
    whole = _whole_estimate(search, plan, data, monkeypatch)
    edge = math.ceil(whole / search.REFUSE_FACTOR)  # the smallest limit the whole pass accepts at the estimate
    ladder = sorted({int(edge * 0.4), int(edge * 0.9), edge - 1, edge, int(edge * 1.3)})
    for lines_max in ladder:
        plan.limits = Limits(lines_max=lines_max)
        stopped = _outcome(search, plan, data, seen, events)
        with monkeypatch.context() as m:
            _whole_pass(m)
            today = _outcome(search, plan, data, seen, events)
        if today[0] == "accepted" or today[1] != "too_many_lines_estimate":
            assert stopped == today, (lines_max, stopped, today)  # the same outcome, estimate and messages
        else:
            assert stopped[0] == "refused" and stopped[1] in ("too_many_lines_estimate",
                                                              "too_many_lines_estimate_stopped")
            if stopped[1] == "too_many_lines_estimate":
                assert stopped == today
            else:
                assert search.REFUSE_FACTOR * lines_max < stopped[2]["n"] <= whole
        if lines_max == edge:  # just under the limit: the stop is armed and does not fire
            assert search._stop_limit(plan, 0) == search.REFUSE_FACTOR * edge >= whole
            assert stopped == today and (stopped[0] == "accepted" or stopped[1] in ("too_many_lines",
                                                                                    "too_many_lines_early")), stopped
    assert any(lines_max < edge for lines_max in ladder) and any(lines_max >= edge for lines_max in ladder)
    del data
    gc.collect()


def test_the_stop_is_the_same_for_any_number_of_threads(tmp_path, offline, monkeypatch):
    """The place of a stop and its number do not depend on the number of threads, with and without the square
    rule: at 1, 2 and 7 threads, each at most numba's NUMBA_NUM_THREADS (find_valid_lines clamps to it, so a runner
    with fewer cores compares fewer counts; with one thread there is nothing to compare and the test is skipped)."""
    import numba
    import search
    from settings import Limits
    most = numba.config.NUMBA_NUM_THREADS
    if most < 2:
        pytest.skip("one thread: no other number of threads to compare with")
    counts = sorted({1, 2, min(7, most)})
    for square in (0, 5):
        plan, data, seen, events = _one_grid(tmp_path / str(square), monkeypatch, square=square)
        parts = _parts(monkeypatch)
        whole = _whole_estimate(search, plan, data, monkeypatch)
        plan.limits = Limits(lines_max=int(whole / search.REFUSE_FACTOR / 2))
        found = []
        try:
            for threads in counts:
                parts.clear()
                plan.params = plan.params.model_copy(update={"threads": threads})
                result = _outcome(search, plan, data, seen, events)
                assert result[1] == "too_many_lines_estimate_stopped", result
                found.append((result[2], list(parts)))
        finally:
            numba.set_num_threads(most)
        assert len(found) > 1 and all(other == found[0] for other in found[1:]), found
        del data
        gc.collect()


def test_the_stop_with_the_square_rule_counts_distinct_keys(tmp_path, offline, monkeypatch):
    """With the square rule the parts repeat keys: the rows held would pass a limit the distinct keys never pass, and
    the pass does not stop there; a lower limit stops it on the distinct keys so far (never over the whole count)."""
    import search
    from settings import Limits
    plan, data, seen, events = _one_grid(tmp_path, monkeypatch, square=5)
    rows, real = [], search._KeySet.add
    monkeypatch.setattr(search._KeySet, "add", lambda self, a, b: (rows.append(len(set(zip(a.tolist(), b.tolist())))),
                                                                  real(self, a, b))[1])
    whole = _whole_estimate(search, plan, data, monkeypatch)
    held = sum(rows)
    lines_max = math.ceil(whole / search.REFUSE_FACTOR)  # the distinct keys stay under its limit
    assert held > search.REFUSE_FACTOR * lines_max, (held, whole)  # the rows alone would pass it
    plan.limits = Limits(lines_max=lines_max)
    result = _outcome(search, plan, data, seen, events)
    assert result[0] == "accepted" or result[1] in ("too_many_lines", "too_many_lines_early"), result
    assert seen == [(whole, 0.0, plan.grid.width * plan.grid.height)]  # the whole pass ran
    plan.limits = Limits(lines_max=int(whole / search.REFUSE_FACTOR / 2))
    result = _outcome(search, plan, data, seen, events)
    assert result[1] == "too_many_lines_estimate_stopped" and result[2]["n"] <= whole, result
    del data
    gc.collect()


@pytest.mark.parametrize("square", [0, 5])
def test_the_stop_is_strictly_over_its_limit(tmp_path, offline, monkeypatch, square):
    """A running estimate that lands exactly on the stop's limit has not crossed it (strict >, as _estimate_check's):
    the pass goes on and stops at the next part that adds lines (keys), with that part's running estimate; with the
    limit one line under, the same part crosses and is the stop's number. REFUSE_FACTOR is made 1, so the limit is
    the line limit itself and any running count can be one (with 1.25 only multiples of 5 can)."""
    import search
    from settings import Limits
    plan, data, seen, events = _one_grid(tmp_path, monkeypatch, square=square)
    monkeypatch.setattr(search, "REFUSE_FACTOR", 1.0)
    running, real = [], search._KeySet.add
    if square:  # the distinct keys so far after each part that brings keys (what the stop compares after compacting)
        keys = set()

        def add(self, a, b):
            keys.update(zip(a.tolist(), b.tolist()))
            running.append(len(keys))
            return real(self, a, b)

        monkeypatch.setattr(search._KeySet, "add", add)
        _whole_estimate(search, plan, data, monkeypatch)
    else:  # the lines so far after each part (n / k is 1)
        parts = _parts(monkeypatch)
        _whole_estimate(search, plan, data, monkeypatch)
        running = np.cumsum(parts).tolist()
    # a part a third in that adds lines, a later one that adds more, and a part after that (work left)
    at = next(i for i in range(len(running) // 3, len(running)) if running[i] > running[i - 1])
    later = next(j for j in range(at + 1, len(running)) if running[j] > running[at])
    assert later + 1 < len(running), (at, later, len(running))
    for lines_max, crossing in ((running[at], running[later]), (running[at] - 1, running[at])):
        plan.limits = Limits(lines_max=int(lines_max))
        result = _outcome(search, plan, data, seen, events)
        assert result[:2] == ("refused", "too_many_lines_estimate_stopped"), result
        assert result[2]["n"] == crossing, (lines_max, result[2]["n"], crossing)
    del data
    gc.collect()


def test_the_stop_without_a_line_limit_compares_the_memory(tmp_path, offline, monkeypatch):
    """Without a line limit the stop compares the lines that fit into the memory: the stopped memory refusal. With a
    line limit the stop compares that limit alone: a memory that fits fewer lines lets the pass run whole, and it
    refuses with today's memory code."""
    import search
    from settings import Limits
    plan, data, seen, events = _one_grid(tmp_path, monkeypatch)
    parts = _parts(monkeypatch)
    whole = _whole_estimate(search, plan, data, monkeypatch)
    every = len(parts)
    pixels = plan.grid.width * plan.grid.height
    plan.limits, plan.memory = Limits(), int(search.memory_needed(pixels, int(whole / search.REFUSE_FACTOR / 3)))
    fits = search.lines_fitting(plan.memory, pixels)
    assert 0 < fits < whole / search.REFUSE_FACTOR / 2
    parts.clear()
    result = _outcome(search, plan, data, seen, events)
    assert result[1] == "too_many_lines_memory_estimate_stopped" and len(parts) < every, result
    assert result[2]["max"] == fits and result[2]["limit"] == search._lines_text(fits)
    assert search.REFUSE_FACTOR * fits < result[2]["n"] < whole
    plan.limits = Limits(lines_max=int(whole) + 1)  # a line limit the estimate passes
    parts.clear()
    result = _outcome(search, plan, data, seen, events)
    assert result[1] == "too_many_lines_memory_estimate" and len(parts) == every, result
    assert result[3] == [(whole, 0.0, pixels)]
    del data
    gc.collect()


def test_the_stop_between_tiles_is_strictly_over_its_limit(tmp_path, offline, monkeypatch):
    """Between tiles too, a sum exactly on the stop's limit has not crossed it: the pass goes on to the next tiles and
    stops after the next tile that adds lines, with that sum; with the limit one line under, it stops right after the
    tile that reached the limit. At the sizes of linesearch each tile's sample is one part, so no stop fires inside a
    tile. REFUSE_FACTOR is made 1, as in test_the_stop_is_strictly_over_its_limit."""
    import search
    from settings import Limits
    monkeypatch.setattr(search, "SAMPLE_FRACTION", 1.0)
    monkeypatch.setattr(search, "REFUSE_FACTOR", 1.0)
    plan = _plan(tmp_path, Limits(lines_max=10 ** 9), **TILES, **SAG)
    sample, sums, inside = search.sample_estimate, [], []

    def sampled(*a, **k):
        try:
            out = sample(*a, **k)
        except search._EstimateStopped:
            inside.append(True)
            raise
        sums.append((sums[-1] if sums else 0.0) + out[0])
        return out

    class Whole(Exception):
        pass

    def whole(*a, **k):
        raise Whole()

    monkeypatch.setattr(search, "sample_estimate", sampled)
    with monkeypatch.context() as m:  # the whole pass's sums after each tile, the search ended at its decision
        m.setattr(search, "_estimate_check", whole)
        with pytest.raises(Whole):
            search.search_lines(plan)
    every = list(sums)
    at = next(j for j in range(len(every) - 1) if every[j] > (every[j - 1] if j else 0.0))
    later = next(j for j in range(at + 1, len(every)) if every[j] > every[at])
    assert later + 1 < len(every), every  # a tile left after it
    for lines_max, crossing in ((every[at], every[later]), (every[at] - 1, every[at])):
        sums.clear()
        plan.limits = Limits(lines_max=int(lines_max))
        with pytest.raises(search.SearchError) as error:
            search.search_lines(plan)
        assert error.value.code == "too_many_lines_estimate_stopped" and not inside, (error.value, inside)
        assert error.value.params["n"] == int(crossing), (lines_max, error.value.params["n"], crossing)
    gc.collect()


@pytest.mark.parametrize("where", ["between-tiles", "inside-a-tile"])
def test_a_stopped_tiled_estimate_computes_no_later_tile(tmp_path, offline, monkeypatch, where):
    """A tiled search whose estimate stops: the tiles after the stop are never given to _anchors, the tile loop never
    starts, and the work folder holds no sample<k> folder afterwards. Between tiles: at the sizes of linesearch each
    tile's sample is one part, so the sum of the tiles done stops the pass before the next tile; inside a tile: with
    many parts, the part after the crossing."""
    import search
    from settings import Limits
    if where == "inside-a-tile":
        _small_parts(monkeypatch)
    monkeypatch.setattr(search, "SAMPLE_FRACTION", 1.0)
    plan = _plan(tmp_path, Limits(lines_max=1), **TILES, **SAG)
    assert len(plan.tiles) > 4
    tiles, real = [], search._anchors
    monkeypatch.setattr(search, "_anchors", lambda p, *a, **k: (tiles.append(p.tile_label), real(p, *a, **k))[1])
    lines_of = search._lines
    loop = []
    monkeypatch.setattr(search, "_lines", lambda *a, **k: (loop.append(1), lines_of(*a, **k))[1])
    sample, inside = search.sample_estimate, []

    def sampled(*a, **k):
        try:
            return sample(*a, **k)
        except search._EstimateStopped:
            inside.append(True)
            raise

    monkeypatch.setattr(search, "sample_estimate", sampled)
    with pytest.raises(search.SearchError) as error:
        search.search_lines(plan)
    assert error.value.code == "too_many_lines_estimate_stopped", error.value
    assert 0 < len(tiles) < len(plan.tiles) and all(t.startswith("Estimate, tile ") for t in tiles) and not loop
    assert inside == ([] if where == "between-tiles" else [True]), inside  # where the stop fired
    assert not [name for name in os.listdir(plan.paths.work) if name.startswith("sample")]
    gc.collect()


def test_the_lower_bound_is_rounded_down():
    """The words of a stopped refusal's lower bound are rounded down to two significant digits, never above the
    number; _lines_text of the same numbers (the other texts) is unchanged."""
    import search
    down = {1_967_743: "1.9 million", 2_167_328: "2.1 million", 1_875_001: "1.8 million", 1_999_999: "1.9 million",
            42_999: "42 000", 999: "990", 1_000_000: "1 million", 24_310_000: "24 million", 120_400_000: "120 million",
            7: "7", 0: "0"}
    for n, words in down.items():
        assert search._lines_text_down(n) == words, (n, search._lines_text_down(n))
        value = float(words.replace(" million", "e6").replace(" ", ""))
        assert value <= n
    assert [search._lines_text(n) for n in (1_967_743, 2_167_328, 1_875_001, 1_999_999, 42_999, 999)] == \
        ["2 million", "2.2 million", "1.9 million", "2 million", "43 000", "1 000"]


@pytest.mark.parametrize("limit", [{}, {"min_prominence": 3}, {"min_drop": 2}], ids=["none", "prominence", "drop"])
def test_the_estimates_pass_leaves_prominence_and_drop_out(tmp_path, offline, monkeypatch, limit):
    """A tiled search with the estimate: without a limit on prominence or drop the estimate's pass computes neither
    (terrain.prominence runs once per tile, the tile loop's), with one it computes them as before (twice per tile);
    every tile's estimate and variance (sample_estimate's result as repr), the CSV export, the funnel and the
    messages equal those of the same search with the estimate's pass made to compute the values."""
    import clip_runs
    import search
    import terrain
    from settings import Limits
    calls, real = [], terrain.prominence
    monkeypatch.setattr(terrain, "prominence", lambda *a, **k: (calls.append(1), real(*a, **k))[1])
    estimates, sample = [], search.sample_estimate  # every tile's (lines, variance, k, n), compared as repr
    monkeypatch.setattr(search, "sample_estimate", lambda *a, **k: (lambda out: (estimates.append(repr(out)), out)[1])(
        sample(*a, **k)))
    anchors = search._anchors
    found = {}
    for name in ("deferred", "computed"):
        if name == "computed":  # the estimate's pass made to compute the values (the code before)
            monkeypatch.setattr(search, "_anchors", lambda *a, deferred=False, **k: anchors(*a, **k))
        calls.clear()
        estimates.clear()
        events = []
        paths = search.Paths(str(tmp_path / name), str(tmp_path / name / "work"))
        os.makedirs(paths.work, exist_ok=True)
        from params import SearchParams
        params = SearchParams(**{"elevation_file": CLIP, "water": "off", "fill_gaps": "off", "ortho": "never",
                                 **TILES, **SAG, **limit})
        plan = search.plan_search(params, paths, lambda kind, text: events.append((kind, str(text))), limits=Limits())
        lines, run = search.search_lines(plan)
        result = search.save_run(plan, lines, run)
        del lines
        gc.collect()
        events = [e for e in events if " saved to " not in e[1]]  # the run's folder: its own path, time and hash
        found[name] = (clip_runs.export_text(result.run["path"]), dict(plan.funnel), events, len(calls),
                       list(estimates))
    tiles = len(plan.tiles)
    deferred, computed = found["deferred"], found["computed"]
    assert deferred[4] == computed[4] and 1 < len(deferred[4]) <= tiles, (deferred[4], computed[4])
    assert deferred[0] == computed[0] and len(deferred[0]) > 1000
    assert deferred[1] == computed[1] and deferred[1]["estimate"] > 0
    assert deferred[2] == computed[2], [(a, b) for a, b in zip(deferred[2], computed[2]) if a != b][:3]
    if limit:  # computed by both passes, as before
        assert deferred[3] == computed[3], (deferred[3], computed[3])
    else:  # the tile loop's only: half of the pass that computes them in both
        assert 0 < deferred[3] <= tiles and computed[3] == 2 * deferred[3], (deferred[3], computed[3], tiles)


def test_the_worker_tells_a_stopped_estimate(tmp_path, offline, monkeypatch):
    """The web worker (jobs.run_phase on the public site): a job whose estimate stopped fails with the stopped
    refusal, its page's text and code; job_funnel holds the one row "refused_estimate_at_least" (the lower bound) and
    none of FUNNEL_STEPS; error_info holds the stopped code and its parameters."""
    import sqlite3
    import jobs as jb
    import osm
    import progress
    import search
    from settings import Limits
    monkeypatch.setattr(sys, "stdout", sys.stdout)  # run_phase in this process: what it changes is put back
    monkeypatch.setattr(progress, "TEXT_INTERVAL", progress.TEXT_INTERVAL)
    monkeypatch.setattr(progress, "_listeners", list(progress._listeners))
    monkeypatch.setattr(osm, "BEFORE_REQUEST", osm.BEFORE_REQUEST)
    monkeypatch.setattr(search, "SAMPLE_FRACTION", 1.0)
    _small_parts(monkeypatch)
    jobs = jb.Jobs(str(tmp_path), public=True)
    request = {"params": {"elevation_file": CLIP, "water": "off", "fill_gaps": "off", "nmpt": "off", "ortho": "never",
                          **POINT}, "geometry": None}
    limits = Limits(lines_max=10)
    job = jobs.add(request, "stopped", user_id=7)
    jobs.claim("queued", "downloading", "w1")
    jb.run_phase(str(tmp_path), job, "download", limits, True)
    jobs.claim("ready", "computing", "w1")
    jb.run_phase(str(tmp_path), job, "compute", limits, True)
    db = sqlite3.connect(tmp_path / "jobs.sqlite")
    funnel = dict(db.execute("SELECT step, count FROM job_funnel WHERE job_id = ?", (job,)).fetchall())
    db.close()
    row = jobs.get(job)
    info = json.loads(row["error_info"])
    assert row["status"] == "failed" and info["code"] == "too_many_lines_estimate_stopped", row
    params = info["params"]
    assert params["n"] > 12 and params["max"] == 10 and params["limit"] == "10" and params["advice"], params
    assert params["more"] == search._lines_text_down(params["n"])
    advice = row["error"].split("To find fewer lines")[1]
    assert row["error"] == (f"More than {params['more']} lines with these settings, at most 10 on this site: the "
                            "estimate stopped there. To find fewer lines" + advice)
    assert funnel == {"refused_estimate_at_least": params["n"]}, funnel
    assert "refused_estimate_at_least" in jb.REFUSED_STEPS and not set(funnel) & set(jb.FUNNEL_STEPS)
    gc.collect()


def test_the_estimates_texts(monkeypatch):
    """The texts of the estimate (spec-search.md 2.2, "Seen"): two significant digits, in millions from a
    million, plain numbers below (never an exponent or a fraction of a million), the warning that it is close
    (none for an estimate of no line), both refusals with the advice."""
    from types import SimpleNamespace
    import messages
    import params as pm
    import search
    from settings import Limits
    events = []
    plan = SimpleNamespace(limits=Limits(lines_max=5_000_000), memory=None, funnel={},
                           params=pm.with_slope(pm.SearchParams(lat=50, lon=19, model="sag", end_zone=5), 1.0),
                           emit=lambda kind, text: events.append((kind, text)))
    search._estimate_check(plan, 3_215_000, 320_000, 0)
    assert [(kind, text.web_text()) for kind, text in events] == [
        ("info", "About 3.2 million lines (2.6 to 3.9 million) with these settings.")]
    assert str(events[0][1]).startswith("About 3215000 lines (2575000 to 3855000)") and plan.funnel["estimate"] == 3215000
    events.clear()
    plan.limits = Limits(lines_max=1_500_000)
    search._estimate_check(plan, 1_500_000, 100_000, 0)
    assert [text.web_text() for _, text in events] == [
        "About 1.5 million lines (1.3 to 1.7 million) with these settings.",
        "That is close to this site's limit of 1.5 million: the search goes on and stops if it passes it."]
    assert events[1][0] == "warning" and events[1][1].params == {"max": 1_500_000, "limit": "1.5 million"}
    shown = []
    for estimate, se in ((42_312, 1_800), (870, 400), (987_000, 150_000), (0, 0)):
        events.clear()
        search._estimate_check(plan, estimate, se, 0)
        shown += [text.web_text() for _, text in events]
    assert shown == ["About 42 000 lines (39 000 to 46 000) with these settings.",
                     "About 870 lines (70 to 1 700) with these settings.",
                     "About 990 000 lines (690 000 to 1.3 million) with these settings.",
                     "About 0 lines (0 to 0) with these settings."]
    with pytest.raises(search.SearchError) as error:
        search._estimate_check(plan, 24_300_000, 1_700_000, 0)
    advice = messages.line_advice(plan.params)
    assert error.value.code == "too_many_lines_estimate" and error.value.params == {
        "n": 24_300_000, "lo": 20_900_000, "hi": 27_700_000, "about": "24 million", "low": "21", "high": "28 million",
        "max": 1_500_000, "limit": "1.5 million", "advice": advice}
    assert error.value.web_text() == ("About 24 million lines (21 to 28 million) with these settings, at most "
                                      f"1.5 million on this site. {messages.advice_text(advice)}")
    assert "--same-line-square 5; --end-zone 0;" in str(error.value)
    plan.limits, plan.memory = None, int(search.memory_needed(1000, 2_000_000))
    with pytest.raises(search.SearchError) as error:
        search._estimate_check(plan, 2_600_000, 100_000, 1000)
    assert error.value.code == "too_many_lines_memory_estimate" and error.value.params["max"] == 2_000_000
    assert error.value.web_text().startswith("About 2.6 million lines (2.4 to 2.8 million) with these settings, "
                                             "at most 2 million fit into the memory of this site. To find fewer")
    # a small memory (the grids and 40 lines; then the grids alone): whole numbers, no limit of 0
    texts = []
    for lines, estimate in ((40, 120), (40, 35), (0, 0)):
        events.clear()
        plan.memory = int(search.memory_needed(1000, lines))
        try:
            search._estimate_check(plan, estimate, estimate / 4, 1000)
        except search.SearchError as refused:
            events.append(("error", refused))
        texts += [text.web_text() for _, text in events]
    assert texts == ["About 120 lines (60 to 180) with these settings, at most 40 fit into the memory of this site. "
                     + messages.advice_text(advice),
                     "About 35 lines (18 to 52) with these settings.",
                     "That is close to this site's limit of 40: the search goes on and stops if it passes it.",
                     "About 0 lines (0 to 0) with these settings."]
    assert not [t for t in texts + shown if "e-" in t or "0 million" in t or "0." in t.split(" lines")[0]]
    # a stopped estimate (_refuse_stopped): its lower bound rounded down to two digits, both variants, the page's
    # sentence and the command line's
    plan.limits, plan.memory = Limits(lines_max=1_500_000), None
    for lower, more in ((1_967_743.4, "1.9 million"), (2_004_118.0, "2 million")):
        with pytest.raises(search.SearchError) as error:
            search._refuse_stopped(plan, lower, 0)
        n = int(lower)
        assert error.value.code == "too_many_lines_estimate_stopped" and error.value.params == {
            "n": n, "more": more, "max": 1_500_000, "limit": "1.5 million", "advice": advice}
        assert error.value.web_text() == (f"More than {more} lines with these settings, at most 1.5 million on this "
                                          f"site: the estimate stopped there. {messages.advice_text(advice)}")
        assert str(error.value) == (f"more than {n} lines with these settings, at most 1500000 on this site: the "
                                    f"estimate stopped there; {messages.advice_cli(advice)}")
    assert error.value.web_text().startswith("More than 2 million lines with these settings, at most 1.5 million on "
                                             "this site: the estimate stopped there. To find fewer lines, set one of "
                                             "these, the strongest first: ")  # the preview the user chose
    plan.limits, plan.memory = None, int(search.memory_needed(1000, 2_000_000))
    with pytest.raises(search.SearchError) as error:
        search._refuse_stopped(plan, 2_671_000.0, 1000)
    assert error.value.code == "too_many_lines_memory_estimate_stopped" and error.value.params == {
        "n": 2_671_000, "more": "2.6 million", "max": 2_000_000, "limit": "2 million", "advice": advice}
    assert error.value.web_text() == ("More than 2.6 million lines with these settings, at most 2 million fit into the "
                                      "memory of this site: the estimate stopped there. "
                                      + messages.advice_text(advice))
    assert str(error.value) == ("more than 2671000 lines with these settings, at most 2000000 fit into the memory of "
                                f"this site: the estimate stopped there; {messages.advice_cli(advice)}")


def _node_ready() -> bool:
    import shutil
    return shutil.which("node") is not None and os.path.isdir(os.path.join(REPO, "viewer", "node_modules", "esbuild"))


def test_the_estimates_texts_in_the_page(tmp_path):
    """The page renders the estimate's notes and refusals as the server writes them (viewer/src/i18n.ts
    errorText, detailMessage): the same words for the same values, in millions and below, with the advice."""
    from types import SimpleNamespace
    import messages
    import params as pm
    import search
    from settings import Limits
    if not _node_ready():
        pytest.skip("needs Node and `npm install` in viewer/")
    from test_viewer import run_ts
    infos = []
    plan = SimpleNamespace(limits=Limits(lines_max=1_500_000), memory=None, funnel={},
                           emit=lambda kind, text: infos.append(text.info()),
                           params=pm.with_slope(pm.SearchParams(lat=50, lon=19, model="sag", end_zone=5, anchor_lift=2),
                                                1.0))
    for estimate, se in ((1_300_000, 150_000), (42_312, 1_800), (870, 400)):
        search._estimate_check(plan, estimate, se, 0)
    with pytest.raises(search.SearchError) as error:
        search._estimate_check(plan, 24_300_000, 1_700_000, 0)
    plan.limits, plan.memory = None, int(search.memory_needed(1000, 40))
    with pytest.raises(search.SearchError) as memory:
        search._estimate_check(plan, 120, 30, 1000)
    with pytest.raises(search.SearchError) as stopped_memory:  # the stopped refusals (_refuse_stopped)
        search._refuse_stopped(plan, 1_967_743.4, 1000)
    plan.limits, plan.memory = Limits(lines_max=1_500_000), None
    with pytest.raises(search.SearchError) as stopped:
        search._refuse_stopped(plan, 1_967_743.4, 0)
    cases = infos + [error.value.detail(), memory.value.detail(), stopped.value.detail(), stopped_memory.value.detail()]
    found = run_ts(tmp_path, "i18n", f"""
console.log(JSON.stringify({json.dumps(cases)}.map((d) => m.detailMessage(d, "fallback"))));""")
    python = [messages.text(f"error.{c['code']}", **messages.web_params(c["params"])) for c in cases]
    assert found == python, (found, python)
    assert found[:4] == ["About 1.3 million lines (1 to 1.6 million) with these settings.",
                         "That is close to this site's limit of 1.5 million: the search goes on and stops if it passes it.",
                         "About 42 000 lines (39 000 to 46 000) with these settings.",
                         "About 870 lines (70 to 1 700) with these settings."]
    assert found[4] == error.value.web_text() and "1.5 million on this site. To find fewer lines" in found[4]
    assert found[5].startswith("About 120 lines (60 to 180) with these settings, at most 40 fit into the memory")
    assert found[6] == stopped.value.web_text() == ("More than 1.9 million lines with these settings, at most 1.5 "
                                                    "million on this site: the estimate stopped there. "
                                                    + messages.advice_text(messages.line_advice(plan.params)))
    assert found[7] == stopped_memory.value.web_text() and found[7].startswith(
        "More than 1.9 million lines with these settings, at most 40 fit into the memory of this site: the estimate "
        "stopped there. To find fewer lines")


def test_the_page_shows_the_estimate_as_its_own_phase(tmp_path):
    """The job page's bar (viewer/src/app/useJobs.ts jobProgress) runs from 0 to 1 over the estimate of a tiled
    search ("Estimate, tile k/n · Step 2/5", "Step 3/5" of each tile) and of one grid ("Step 3/5: estimating"),
    never back within it, and the search's own tiles then start their own bar (a 9-tile search's first tile at
    its step 2 is near 0, as before)."""
    import subprocess
    if not _node_ready():
        pytest.skip("needs Node and `npm install` in viewer/")
    viewer = os.path.join(REPO, "viewer")
    bundle = tmp_path / "useJobs.cjs"
    subprocess.run(["node", "-e", f"require('esbuild').buildSync({{entryPoints: ['src/app/useJobs.ts'], bundle: true, "
                                  f"format: 'cjs', platform: 'node', outfile: {json.dumps(str(bundle))}}})"],
                   cwd=viewer, check=True)
    steps = [f"Estimate, tile {t}/9 · Step {s}/5: {what}" for t in range(1, 10)
             for s, what in ((2, "finding significant slopes"), (3, "estimating the lines"))]
    states = [(step, share) for step in steps for share in (0.0, 0.5, 1.0)]
    states += [("Step 3/5: estimating the lines", share) for share in (0.0, 0.5, 1.0)]
    states += [("Tile 1/9 · Step 2/5: finding significant slopes", 0.5), ("Step 1/5: preparing the data", 0.5)]
    script = tmp_path / "progress.cjs"
    script.write_text(f"""globalThis.document = {{querySelector: () => null}};  // api.ts reads the page's meta tags
const m = require({json.dumps(str(bundle))});
const job = (step, share) => ({{id: "j", created: "", status: "computing", title: "t", run_id: null, error: null,
  finished: null, log: [], step, bars: {{Compute: {{bar: "Compute", stage: "x", count: share * 10, total: 10, unit: "",
  extra: {{}}, done: false}}}}}});
console.log(JSON.stringify({json.dumps(states)}.map(([step, share]) => m.jobProgress(job(step, share)).fraction)));
""", encoding="utf-8")
    result = subprocess.run(["node", str(script)], capture_output=True, text=True, encoding="utf-8", check=True)
    fractions = json.loads(result.stdout)
    tiled, grid, after = fractions[:54], fractions[54:57], fractions[57:]
    assert tiled[0] == 0 and tiled[-1] == 1 and all(b >= a for a, b in zip(tiled, tiled[1:])), tiled
    assert abs(tiled[3 * 3 + 1] - (1 + 1.5 / 2) / 9) < 1e-9  # tile 2, step 3, half way: (1 + (1 + 0.5) / 2) / 9
    assert grid == [0, 0.5, 1]
    assert abs(after[0] - (1.5 / 5) / 9) < 1e-9 and abs(after[1] - 0.5 / 5) < 1e-9  # the search's own steps as before
