"""The square rule (--same-line-square, samelines.py): of all valid lines between the same two anchor
squares one is kept while the pair search runs.

The reducer against a plain reference on small tables (the order of a pair's lines, the counts, any order
of the parts, a tile's core, the join of tiles, its check), then searches of the Żabi Koń clip: with the
option off the files of before, with it on one grid's lines from tiles and from any number of threads,
the kept lines of the full table's pairs, the limits counted on kept lines, and what a run stores."""

import ast
import csv
import gc
import glob
import hashlib
import io
import json
import os
import re
import subprocess
import sys
import threading
import time
import weakref

import numpy as np
import pytest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)
DATA = os.path.join(REPO, "tests", "data")

import grid as gd  # noqa: E402
import helpers as sh  # noqa: E402
import samelines  # noqa: E402

COLUMN = samelines.COLUMN
# A square area of the clip (as test_offline.test_area_in_tiles) and the two settings searched: the
# formula, and the sag model with the no-fall zone and A-frames (the rigging classes of the order)
SQUARE = {"type": "Polygon", "coordinates": [[[19.7522, 50.1546], [19.7590, 50.1546], [19.7590, 50.1580],
                                              [19.7522, 50.1580], [19.7522, 50.1546]]]}
SETTINGS = {"formula": {}, "sag": {"model": "sag", "end_zone": 5, "anchor_lift": 2}}
# lines.csv of those two searches with the option off, as branch line-volume at 3353f68 wrote it (before
# the option existed): a change that moves results changes these with the regression set's checksums
OFF_SHA256 = {"formula": "63acf23e3188d5e5497a73f57d62f7e8f8cbd10f580dab09972a78b0c85ae51c",
              "sag": "da5bb3092dcd86a964e433f84251f2792731091081db7361297ec83d6b9b0ea9"}


def _grid(left=1000.0, top=5000.0, res=1.0, size=30) -> gd.Grid:
    return gd.Grid(left, top, res, size, size, "EPSG:2180")


def _table(n: int, seed: int, ends: bool = True, size: int = 30) -> sh.LineTable:
    """n different lines between random pixels of a grid of size pixels, with few different values of
    the mean height, the length and the A-frame heights, so the later steps of the order decide too."""
    rng = np.random.default_rng(seed)
    pixels = rng.choice(size ** 4, 2 * n, replace=False)
    pixels = pixels[pixels // size ** 2 < pixels % size ** 2][:n]  # a pair of pixels once, not in both directions
    swap = rng.random(len(pixels)) < 0.5
    pixels = np.where(swap, pixels % size ** 2 * size ** 2 + pixels // size ** 2, pixels)
    a1 = np.column_stack([pixels // size ** 3, pixels // size ** 2 % size])
    a2 = np.column_stack([pixels // size % size, pixels % size])
    n = len(pixels)
    columns = {"a1": a1.astype(np.int64), "a2": a2.astype(np.int64)}
    for name in sh.LINE_VALUES:
        columns[name] = rng.random(n)
    columns["height_mean"] = rng.integers(0, 3, n).astype(np.float64)
    columns["length"] = rng.integers(40, 43, n).astype(np.float64)
    if ends:
        columns["lift_no_zone"] = rng.choice([0.0, 0.0, 0.4, 1.5], n)
        columns["lift_needed"] = np.where(rng.random(n) < 0.5, 0.0, columns["lift_no_zone"])
    return sh.LineTable(columns)


def _ends(grid: gd.Grid, a1, a2):
    """The anchors of lines as (xa, ya, xb, yb), the first anchor (the smaller x, then y) first."""
    x1, y1 = grid.pixel_to_xy(a1[:, 0], a1[:, 1])
    x2, y2 = grid.pixel_to_xy(a2[:, 0], a2[:, 1])
    return [(a, b, c, d) if (a, b) <= (c, d) else (c, d, a, b)
            for a, b, c, d in zip(x1.tolist(), y1.tolist(), x2.tolist(), y2.tolist())]


def _reference(ends, values, side: float, core=None) -> dict:
    """The rule written plainly: {pair of squares: (the anchors of its first line, its lines)} of lines
    given by their anchors (_ends) and values (dicts): per pair the least of (rigging class, -mean height,
    -length, the anchors)."""
    best = {}
    for (xa, ya, xb, yb), v in zip(ends, values):
        if core is not None and not (core[0] <= xa < core[2] and core[1] <= ya < core[3]):
            continue
        squares = sorted([(xa // side, ya // side), (xb // side, yb // side)])
        key = (squares[0], squares[1])
        rigging = 0 if "lift_no_zone" not in v or v["lift_no_zone"] == 0 else 1 if v["lift_needed"] == 0 else 2
        rank = (rigging, -v["height_mean"], -v["length"], xa, ya, xb, yb)
        if key not in best:
            best[key] = [rank, 0]
        best[key] = [min(best[key][0], rank), best[key][1] + 1]
    return {key: (rank[3:], count) for key, (rank, count) in best.items()}


def _kept(grid: gd.Grid, table: sh.LineTable) -> dict:
    """{the anchors of a kept line: the lines it stands for} of a reducer's table."""
    ends = _ends(grid, table.columns["a1"], table.columns["a2"])
    assert len(set(ends)) == len(ends)
    return dict(zip(ends, table.columns[COLUMN].tolist()))


def _rows(table: sh.LineTable) -> list:
    return [{name: table.columns[name][k] for name in table.columns if name not in ("a1", "a2")}
            for k in range(len(table))]


def test_side_of_the_squares():
    """The option's metres on data of 1 m or finer, that many pixels on coarser data."""
    assert samelines.side(5, 1) == 5 and samelines.side(5, 2) == 10 and samelines.side(3, 2.5) == 7.5
    assert samelines.side(5, 0.5) == 5
    import runs
    assert runs.STANDS_FOR == COLUMN  # runs is imported without samelines (the web process)


@pytest.mark.parametrize("ends", [True, False])
def test_reducer_as_plain_reference(ends, monkeypatch):
    """The reducer keeps, per pair of squares without order, the first line of the order (least rigging,
    highest mean height, longest, the anchors' coordinates) with the number of the pair's lines: the
    plain reference's answer, whatever the parts and their order, in the order of the keys; with a core
    only the lines whose first anchor lies in it."""
    grid, side = _grid(), 5.0
    table = _table(6000, 1, ends)
    values = _rows(table)
    expected = _reference(_ends(grid, table.columns["a1"], table.columns["a2"]), values, side)
    assert len(expected) < len(table) / 2  # many lines share a pair
    tables = []
    for parts, merge_rows, seed in ((1, 1 << 20, 0), (7, 1 << 20, 1), (40, 300, 2), (40, 1, 3)):
        monkeypatch.setattr(samelines, "MERGE_ROWS", merge_rows)
        order = np.random.default_rng(seed).permutation(len(table))
        reducer = samelines.BestPerSquarePair(side, grid)
        for index in np.array_split(order, parts):
            reducer(table.take(index))
        counts = reducer.counts()
        kept = reducer.table()
        assert counts["found"] == len(table) and counts["kept"] == len(kept) == len(expected)
        assert _kept(grid, kept) == {anchors: count for anchors, count in expected.values()}
        assert int(kept.columns[COLUMN].sum()) == len(table) and kept.columns[COLUMN].dtype == np.int64
        assert not any(name.startswith("_") for name in kept.columns)
        tables.append(kept)
    for other in tables[1:]:  # the same rows in the same order, every column
        assert list(other.columns) == list(tables[0].columns)
        assert all(np.array_equal(other.columns[name], tables[0].columns[name]) for name in other.columns)
    # a tile's core: its own lines only (the first anchor's test of search.line_coordinates)
    core = (1004.0, 4977.0, 1019.0, 4993.0)
    reducer = samelines.BestPerSquarePair(side, grid, core)
    for index in np.array_split(np.arange(len(table)), 5):
        reducer(table.take(index))
    in_core = _reference(_ends(grid, table.columns["a1"], table.columns["a2"]), values, side, core)
    assert 0 < len(in_core) < len(expected)
    assert reducer.counts()["found"] == sum(count for _, count in in_core.values())
    assert _kept(grid, reducer.table()) == {anchors: count for anchors, count in in_core.values()}
    # no line at all: an empty table with the column
    empty = samelines.BestPerSquarePair(side, grid)
    empty(sh.LineTable.empty())
    assert len(empty.table()) == 0 and COLUMN in samelines.BestPerSquarePair(side, grid).table().columns


def test_squares_on_a_coarse_grid_and_any_lattice_side():
    """The lattice has a corner at (0, 0) of the CRS whatever the grid's own corner; other sides and a
    2 m grid follow the same reference."""
    for grid, side in ((_grid(1001.0, 5003.0, 1.0), 3.0), (_grid(1000.0, 5000.0, 2.0), 10.0),
                       (_grid(-37.0, 12.0, 1.0), 5.0)):
        table = _table(3000, 5, size=20)
        expected = _reference(_ends(grid, table.columns["a1"], table.columns["a2"]), _rows(table), side)
        reducer = samelines.BestPerSquarePair(side, grid)
        reducer(table)
        assert _kept(grid, reducer.table()) == {anchors: count for anchors, count in expected.values()}


def test_join_of_tiles_as_one_grid():
    """Tiles reduce their own lines; a pair of squares may hold lines of two tiles, so the join is
    reduced again (reduce_table, on the coordinates): one grid's lines, counts and order."""
    grid, side = _grid(), 5.0
    table = _table(6000, 2)
    whole = samelines.BestPerSquarePair(side, grid)
    whole(table.take(np.arange(len(table))))
    whole = whole.table()
    whole.reorder(np.argsort(-whole.columns["length"], kind="stable"))  # as search._pair_search returns it
    tiles, held = [], 0
    for core in ((1000.0, 4970.0, 1013.0, 5000.0), (1013.0, 4970.0, 1030.0, 4983.0),
                 (1013.0, 4983.0, 1030.0, 5000.0)):  # cores that cut squares
        reducer = samelines.BestPerSquarePair(side, grid, core)
        for index in np.array_split(np.random.default_rng(3).permutation(len(table)), 9):
            reducer(table.take(index))
        tile = reducer.table()
        for name, pixels in (("a1_xy", tile.columns["a1"]), ("a2_xy", tile.columns["a2"])):
            tile.columns[name] = np.column_stack(grid.pixel_to_xy(pixels[:, 0], pixels[:, 1]))
        held += len(tile)
        tiles.append(tile.reorder(np.argsort(-tile.columns["length"], kind="stable")))
    joined = samelines.reduce_table(sh.LineTable.join(tiles), side)
    assert len(whole) < held  # some pairs had lines of two tiles
    assert len(joined) == len(whole) and int(joined.columns[COLUMN].sum()) == len(table)
    for name in whole.columns:
        assert np.array_equal(joined.columns[name], whole.columns[name]), name
    assert samelines.reduce_table(sh.LineTable.empty(), side) is not None


def test_reducer_asks_its_check_about_kept_lines(monkeypatch):
    """The check gets the kept lines after a merge, never the found ones: it stops a search whose kept
    lines pass the limit, lets one pass whose found lines do, and bounds the rows held between merges."""
    grid, side = _grid(), 5.0
    table = _table(6000, 4)
    pairs = len(_reference(_ends(grid, table.columns["a1"], table.columns["a2"]), _rows(table), side))
    monkeypatch.setattr(samelines, "CHECK_ROWS", 1)

    class Stop(Exception):
        pass

    def run(limit):
        asked = []

        def check(count):
            asked.append(count)
            if count > limit:
                raise Stop(count)
        reducer = samelines.BestPerSquarePair(side, grid, check=check)
        for index in np.array_split(np.arange(len(table)), 60):
            reducer(table.take(index))
        return reducer, asked

    reducer, asked = run(pairs)  # the found lines are four times the limit
    assert len(reducer.table()) == pairs and max(asked) <= len(table) and reducer.found == len(table)
    assert reducer.peak_rows <= pairs + pairs // 8 + 200  # merged whenever the rows held would be refused
    with pytest.raises(Stop) as stopped:
        run(pairs // 2)
    assert pairs // 2 < stopped.value.args[0] <= pairs  # kept lines, and stopped before the last part
    reducer, asked = samelines.BestPerSquarePair(side, grid), []
    reducer(table)
    assert reducer.peak_rows == pairs  # without a check: merged by MERGE_ROWS alone


# --- the reducer on a thread of its own (samelines.Behind) ---

WAIT = 60  # seconds a test waits for the other thread before it fails (never reached by a working Behind)


def _reducer_threads() -> list:
    """The living threads named for the reducer (Behind.THREAD)."""
    return [thread for thread in threading.enumerate() if thread.name == samelines.Behind.THREAD]


def _aside(call) -> threading.Thread:
    """`call` on a thread of the test's own, started: for a call that may have to wait (a hand-in at a full
    queue), so a test can see that it waits, and a broken Behind fails a test instead of hanging it."""
    thread = threading.Thread(target=call, name="test-caller", daemon=True)
    thread.start()
    return thread


def _until(condition) -> bool:
    """Whether condition() came true within WAIT seconds."""
    deadline = time.monotonic() + WAIT
    while not condition() and time.monotonic() < deadline:
        time.sleep(0.002)
    return bool(condition())


class _Part:
    """A part for a sink that does not look into it: with a number, and one a weakref can watch."""

    def __init__(self, number: int):
        self.number = number


def test_behind_hands_the_parts_on_in_their_order():
    """Behind runs its sink on one thread of its own, named Behind.THREAD and never the caller's, with the parts
    in the order they were handed in, each once, whether the sink or the caller is the slower one; close()
    comes back when the sink has had them all, and no thread is left."""
    assert not _reducer_threads()
    for slow in ("sink", "caller", "neither"):
        seen, threads = [], set()

        def sink(part):
            threads.add(threading.current_thread())
            if slow == "sink" and part % 5 == 0:
                time.sleep(0.003)
            seen.append(part)

        behind = samelines.Behind(sink)
        try:
            assert [thread.name for thread in _reducer_threads()] == [samelines.Behind.THREAD]
            for part in range(150):
                behind(part)
                if slow == "caller" and part % 5 == 0:
                    time.sleep(0.003)
            behind.close()
        finally:
            behind.stop()
        assert seen == list(range(150)) and behind.given == 150, slow
        assert len(threads) == 1 and threading.current_thread() not in threads, slow
        assert threads.pop().name == samelines.Behind.THREAD
        assert behind.error is None and behind.failed is None and not behind.refused.is_set()
        assert not _reducer_threads()
        behind.close()  # again, and stop() after it: nothing left to wait for, nothing raised
        behind.stop()
    # never given a part: the thread ends all the same
    for end in ("close", "stop"):
        behind = samelines.Behind(lambda part: None)
        getattr(behind, end)()
        assert not _reducer_threads() and behind.given == 0


def test_a_full_queue_makes_the_caller_wait():
    """With the sink busy, DEPTH parts wait in the queue and the caller's next one waits in the caller's hands
    until the sink takes a part: at most DEPTH + 2 parts beyond the sink's own rows (search.LINE_BYTES counts
    on it). The thread holds no part once the sink is done with it, also while it waits for the next."""
    depth = samelines.Behind.DEPTH
    assert depth == 2  # the specification's; LINE_BYTES was measured with it
    gate, entered, seen, handed, alive = threading.Event(), threading.Event(), [], [], []

    def sink(part):
        entered.set()
        assert gate.wait(WAIT)
        seen.append(part.number)

    behind = samelines.Behind(sink)

    def hand(numbers):
        for number in numbers:
            part = _Part(number)
            alive.append(weakref.ref(part))
            behind(part)
            del part
            handed.append(number)

    try:
        hand([1])
        assert entered.wait(WAIT)  # part 1 is in the sink's hands
        caller = _aside(lambda: hand(range(2, depth + 5)))
        assert _until(lambda: len(handed) >= depth + 1)  # the queue takes DEPTH parts without waiting
        assert _until(lambda: behind.given >= depth + 2)  # the caller is at its next hand-in
        time.sleep(0.3)
        assert handed == list(range(1, depth + 2)) and caller.is_alive()  # the next one waits with the caller
        assert seen == [] and behind.given == depth + 2  # numbered, not yet in the queue
        assert len(alive) == depth + 2 and all(ref() is not None for ref in alive)
        gate.set()
        caller.join(WAIT)
        assert not caller.is_alive() and handed == list(range(1, depth + 5))
        assert _until(lambda: len(seen) == depth + 4)  # the sink has had them all; the thread waits for more
        assert _until(lambda: gc.collect() >= 0 and not any(ref() is not None for ref in alive))
        assert [thread.is_alive() for thread in _reducer_threads()] == [True]
        behind.close()
        assert seen == list(range(1, depth + 5))
    finally:
        gate.set()
        behind.stop()
    assert not _reducer_threads()


class _Refused(Exception):
    """A sink's error of these tests (as the check's SearchError: an Exception)."""


def _refusing(bad: int, seen: list, entered: threading.Event = None, gate: threading.Event = None):
    """A sink that notes every part it gets in `seen` and refuses part `bad`; with a gate, it sets `entered`
    when it has the refused part and waits for the gate before it raises."""
    def sink(part):
        seen.append(part)
        if part == bad:
            if gate is not None:
                entered.set()
                assert gate.wait(WAIT)
            raise _Refused(part)
    return sink


def test_an_error_behind_surfaces_at_the_next_part():
    """A sink that raises behind the queue: the next part handed in raises the sink's own error on the caller's
    thread, `failed` is the number of the refused part, the parts handed in between never reach the sink and no
    thread is left. Every later hand-in raises it again at once (it never waits for a thread that is gone);
    stop() raises nothing."""
    seen, entered, gate = [], threading.Event(), threading.Event()
    behind = samelines.Behind(_refusing(3, seen, entered, gate))
    try:
        for part in (1, 2, 3):
            behind(part)
        assert entered.wait(WAIT)  # the sink has part 3
        behind(4)                  # not refused yet: taken
        gate.set()
        assert behind.refused.wait(WAIT)
        # the flag is all the caller's thread sees of it before the thread has ended (the join orders the two)
        assert behind.failed is None and behind.error is None and behind.thread.is_alive()
        with pytest.raises(_Refused) as error:
            behind(5)
        assert error.value.args == (3,) and behind.error is error.value
        assert behind.failed == 3 and behind.given == 4 and seen == [1, 2, 3]
        assert not _reducer_threads() and behind.thread is None
        for part in (6, 7, 8, 9):  # more than the queue holds
            with pytest.raises(_Refused) as again:
                behind(part)
            assert again.value is error.value and behind.given == 4
        behind.stop()
        with pytest.raises(_Refused):
            behind.close()
    finally:
        gate.set()
        behind.stop()
    assert seen == [1, 2, 3] and not _reducer_threads()


@pytest.mark.parametrize("bad", [1, 4])
def test_an_error_behind_surfaces_within_the_queues_reach(bad):
    """Without anyone waiting for the flag: the caller hands parts in as fast as it can, the sink refuses part
    `bad` after a while, and the caller gets the error at the latest at the part DEPTH + 2 after it (the queue's
    DEPTH, one the sink had in its hands, one the caller waited with): linesearch's record of the last parts'
    counts must reach that far back."""
    depth, seen = samelines.Behind.DEPTH, []

    def sink(part):
        seen.append(part)
        time.sleep(0.02)
        if part == bad:
            raise _Refused(part)

    behind, raised = samelines.Behind(sink), []

    def caller():
        try:
            for part in range(1, bad + depth + 10):
                behind(part)
        except _Refused as error:
            raised.append((part, error))

    try:
        thread = _aside(caller)
        thread.join(WAIT)
        assert not thread.is_alive() and len(raised) == 1
        part, error = raised[0]
        assert bad < part <= bad + depth + 2 and error.args == (bad,)
        assert behind.failed == bad and behind.given == part - 1 and seen == list(range(1, bad + 1))
    finally:
        behind.stop()
    assert not _reducer_threads()


@pytest.mark.parametrize("end", ["close", "stop"])
def test_an_error_behind_surfaces_at_close(end):
    """A sink that refuses the last part (or one the caller did not hear of before its last): close() raises
    the sink's error on the caller's thread and leaves no thread; stop() in its place only waits, with the
    error and the part's number kept for a close() after it."""
    for bad, parts in ((5, 5), (4, 5), (1, 1)):
        seen, entered, gate = [], threading.Event(), threading.Event()
        behind = samelines.Behind(_refusing(bad, seen, entered, gate))
        try:
            for part in range(1, parts + 1):
                behind(part)  # none raises: the sink waits with the refused part
            assert entered.wait(WAIT)
            gate.set()
            if end == "stop":
                behind.stop()
                assert isinstance(behind.error, _Refused) and behind.failed == bad
            with pytest.raises(_Refused) as error:
                behind.close()
            assert error.value.args == (bad,) and behind.error is error.value and behind.failed == bad
            assert seen == list(range(1, bad + 1)) and behind.given == parts
            assert not _reducer_threads()
            with pytest.raises(_Refused):  # and never a part to a thread that is gone
                behind(parts + 1)
        finally:
            gate.set()
            behind.stop()


def test_a_failing_sink_surfaces_whatever_it_raises():
    """Not only the check's error: whatever the sink raises (a bug's TypeError, a BaseException that is no
    Exception) comes to the caller as the same object, with the frames of the sink's thread in its traceback."""
    import traceback

    class Other(BaseException):
        pass

    def broken(part):
        return part + None  # a TypeError

    def other(part):
        raise Other(part)

    for sink, kind in ((broken, TypeError), (other, Other)):
        behind = samelines.Behind(sink)
        try:
            behind(1)
            with pytest.raises(kind) as error:
                behind.close()
        finally:
            behind.stop()
        assert behind.failed == 1 and behind.error is error.value and not _reducer_threads()
        assert sink.__name__ in [frame.name for frame in traceback.extract_tb(error.value.__traceback__)]


def test_stop_only_waits_and_leaves_no_thread():
    """stop() in the caller's `finally`, after an error of the caller's own: it waits until the sink has had
    what was handed in, ends the thread, raises nothing; then the Behind is closed: a part handed in raises
    instead of waiting for a thread that is gone."""
    seen = []

    def sink(part):
        time.sleep(0.005)
        seen.append(part)

    behind = samelines.Behind(sink)
    with pytest.raises(KeyError):
        try:
            for part in range(6):
                behind(part)
            raise KeyError("the search's own error")
        finally:
            behind.stop()
    assert seen == list(range(6)) and not _reducer_threads()
    assert behind.error is None and behind.failed is None and behind.thread is None
    behind.stop()
    behind.close()
    for _ in range(samelines.Behind.DEPTH + 2):
        with pytest.raises(RuntimeError, match="after close"):
            behind(6)
    assert seen == list(range(6)) and behind.given == 6


@pytest.mark.parametrize("ends", [True, False])
def test_the_reducer_behind_the_queue_as_called_directly(ends, monkeypatch):
    """The square rule's reducer behind the queue, its thread held back so that it starts a part only when the
    caller has handed in the next one: the same kept lines in the same order, column by column, and the same
    counts as the reducer called directly; a check that refuses is asked the same questions, refuses with the
    same number of kept lines at the same part (`failed`: the part at which the direct call raises), after later
    parts were handed in, and leaves the reducer as the direct call does."""
    grid, side = _grid(), 5.0
    table = _table(6000, 4, ends)
    pairs = len(_reference(_ends(grid, table.columns["a1"], table.columns["a2"]), _rows(table), side))
    monkeypatch.setattr(samelines, "CHECK_ROWS", 1)
    monkeypatch.setattr(samelines, "MERGE_ROWS", 700)
    indices = np.array_split(np.random.default_rng(7).permutation(len(table)), 60)

    class Stop(Exception):
        pass

    def run(limit, behind: bool):
        """(the reducer, the questions its check was asked, the Stop or None, the part refused, the sink)."""
        asked, got, sinks = [], [0], []

        def check(count):
            asked.append(count)
            if limit is not None and count > limit:
                raise Stop(count)

        reducer = samelines.BestPerSquarePair(side, grid, check=check)

        def held_back(part):  # `given` moves when a hand-in is past its look at the flag
            got[0] += 1
            assert _until(lambda: sinks and (sinks[0].given > got[0] or sinks[0].given == len(indices)))
            reducer(part)

        sink = samelines.Behind(held_back) if behind else reducer
        sinks.append(sink)
        error = refused = None
        try:
            for number, index in enumerate(indices, 1):
                sink(table.take(index))
            if behind:
                sink.close()
        except Stop as stop:
            error, refused = stop, sink.failed if behind else number
        finally:
            if behind:
                sink.stop()
        return reducer, asked, error, refused, sink

    direct, asked, error, refused, _ = run(None, False)
    behind, asked_behind, error_behind, refused_behind, sink = run(None, True)
    assert error is None and error_behind is None and asked_behind == asked and len(asked) > 10
    assert sink.given == len(indices) and sink.failed is None
    assert behind.counts() == direct.counts() and direct.counts()["kept"] == pairs
    kept, kept_behind = direct.table(), behind.table()
    assert list(kept_behind.columns) == list(kept.columns) and len(kept) == pairs
    for name in kept.columns:
        assert np.array_equal(kept_behind.columns[name], kept.columns[name]), name
    # the check refuses midway
    direct, asked, error, refused, _ = run(pairs // 2, False)
    behind, asked_behind, error_behind, refused_behind, sink = run(pairs // 2, True)
    assert error is not None and 1 < refused < len(indices) - samelines.Behind.DEPTH - 2
    assert error_behind.args == error.args and refused_behind == refused and asked_behind == asked
    assert refused < sink.given <= refused + samelines.Behind.DEPTH + 1  # noticed after later parts were handed in
    assert behind.found == direct.found and behind.counts() == direct.counts()
    assert not _reducer_threads()


def test_the_reducers_modules_never_import_numba():
    """What runs behind the queue is plain numpy: samelines, helpers (LineTable's module) and grid, imported in
    a process of their own, leave numba out of it. (A module with a kernel imports numba at its top, so a
    kernel written into one of the three fails here.)"""
    code = (f"import json, sys; sys.path.insert(0, {REPO!r}); import samelines, helpers, grid\n"
            "assert samelines.Behind and helpers.LineTable and helpers.lift_values and grid.Grid\n"
            "print(json.dumps(sorted(m for m in sys.modules if m.split('.')[0] in "
            "('numba', 'llvmlite', 'linesearch', 'terrain', 'lineprofiles', 'grouping', 'access', 'search'))))")
    result = subprocess.run([sys.executable, "-c", code], cwd=REPO, capture_output=True, text=True, encoding="utf-8",
                            timeout=300)
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout.strip().splitlines()[-1]) == []


# The numba kernels a search starts from Python, as "module.name": ONE tuple, the kernels the guard wraps
# (guarded_kernels). A build that gives a search another kernel adds its name here if plain Python calls it, and
# to INNER_KERNELS if only other kernels do: test_every_kernel_of_a_search_is_guarded fails until it is in one
# of the two, and in the right one.
KERNELS = ("linesearch._sector_masks", "linesearch._free_rings", "linesearch._open_masks", "linesearch._cell_open",
           "linesearch._pairs", "linesearch._copy_buffered", "linesearch._evaluate", "linesearch._covered_pixels",
           "lineprofiles._profiles", "lineprofiles._compact", "terrain._prominence", "terrain._window",
           "terrain._min_rows", "terrain._min_cols_at", "grouping.greedy", "grouping.gather",
           "access._walk", "access._stands_near", "grouping._ward_chain", "grouping._ward_labels",
           "access._stands_near_one")
# The kernels the access mark's block workers call (docs/search-limits/spec.md 5.5): the guard lets them through on
# a thread of access.py's own pool opened on the search's thread (_NotBehind), and nothing else there
ACCESS_POOL_KERNELS = ("access._walk", "access._stands_near_one")
# The kernels that only other kernels call: ONE tuple. The guard cannot wrap them (a kernel that calls a wrapped
# one would not compile) and need not: they start inside a kernel of KERNELS, on its thread.
INNER_KERNELS = (
    "linesearch._index", "linesearch._margin_at",        # _line_ok's pixel and its margin
    "linesearch._zone_steps",                            # _line_ok, _evaluate and lineprofiles._profiles: the zone
    "linesearch._line_ok", "linesearch._sector", "linesearch._isqrt", "linesearch._cell_sectors",  # _pairs' own
    "linesearch._arc",                                   # _cell_sectors'
    "linesearch._interp",                                # _evaluate and lineprofiles._profiles: np.interp
    "linesearch._interp_forward",                        # _evaluate's
    "lineprofiles._first_min",                           # _profiles'
    "terrain._find",                                     # _prominence's union-find
    "grouping._close",                                   # greedy's distance test
    "grouping._condensed",                               # _ward_chain's pair index
    "grouping._ward_root",                               # _ward_labels' union-find
    "access._sift_up",                                   # _walk's heap
)
# Modules with kernels that no search calls: countkernels counts the country layer's cube, started by
# countcube.TileCounter from the count mode's sink, which is a caller's sink and never goes behind the queue
NOT_A_SEARCHS = ("countkernels",)
# The decorators that make compiled code of a function, whatever they are imported as: numba's njit and jit, and
# vectorize, guvectorize, cfunc and stencil, whose objects are no dispatchers (_kernel_home knows them)
_KERNEL_DECORATOR = re.compile(r"(?:\w+\.)*(?:n?jit|generated_jit|vectorize|guvectorize|cfunc|stencil)\b")


def _is_kernel(node) -> bool:
    """Whether a statement defines a numba kernel: a function under one of _KERNEL_DECORATOR's decorators."""
    return isinstance(node, ast.FunctionDef) and any(_KERNEL_DECORATOR.match(ast.unparse(decorator))
                                                     for decorator in node.decorator_list)


def _kernel_home(value):
    """The module that defines the function behind a numba kernel object (a dispatcher of njit or jit, a ufunc of
    vectorize or guvectorize, a cfunc, a stencil), read from numba's own attributes; None for anything else (an
    intrinsic too: it runs only inside a kernel)."""
    import numba
    from numba.core.ccallback import CFunc
    from numba.np.ufunc.dufunc import DUFunc
    from numba.np.ufunc.gufunc import GUFunc
    from numba.stencils.stencil import StencilFunc
    if isinstance(value, numba.core.dispatcher.Dispatcher):
        return value.py_func.__module__
    if isinstance(value, (DUFunc, GUFunc)):
        return value._dispatcher.py_func.__module__
    if isinstance(value, CFunc):
        return value._pyfunc.__module__
    if isinstance(value, StencilFunc):
        return value.kernel_ir.func_id.func.__module__
    return None


def _repository_modules() -> dict:
    """{module: its syntax tree} of the repository's own code: the top folder and sources/ (not tests/, tools/)."""
    trees = {}
    for path in (glob.glob(os.path.join(REPO, "*.py"))
                 + glob.glob(os.path.join(REPO, "sources", "**", "*.py"), recursive=True)):
        with open(path, encoding="utf-8") as f:
            trees[os.path.relpath(path, REPO)[:-3].replace(os.sep, ".")] = ast.parse(f.read())
    return trees


def _kernel_uses(trees: dict) -> dict:
    """{"module.name" of every kernel of the modules: [its mentions inside kernels, its mentions in plain Python]},
    read from the source of all of them. A mention: the bare name in the kernel's own module or after
    `from module import name`, or `alias.name` where the alias is an import of the kernel's module."""
    kernels = {f"{module}.{node.name}" for module, tree in trees.items() for node in tree.body if _is_kernel(node)}
    homes = {name.rpartition(".")[0] for name in kernels}
    uses = {name: [0, 0] for name in kernels}
    for module, tree in trees.items():
        bare = {name.rpartition(".")[2]: name for name in kernels if name.rpartition(".")[0] == module}
        aliases = {}
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                aliases.update({a.asname or a.name: a.name for a in node.names if a.name in homes})
            elif isinstance(node, ast.ImportFrom) and node.module in homes:
                bare.update({a.asname or a.name: f"{node.module}.{a.name}" for a in node.names})

        def mentions(root) -> list:
            found = []
            for node in ast.walk(root):
                if isinstance(node, ast.Name) and bare.get(node.id) in kernels:
                    found.append(bare[node.id])
                elif (isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name)
                      and f"{aliases.get(node.value.id)}.{node.attr}" in kernels):
                    found.append(f"{aliases[node.value.id]}.{node.attr}")
            return found

        inside = [name for node in tree.body if _is_kernel(node) for name in mentions(node)]
        for name in mentions(tree):
            uses[name][1] += 1
        for name in inside:
            uses[name][0] += 1
            uses[name][1] -= 1
    return uses


def _kernel_second_names(trees: dict, kernels: set) -> list:
    """Where a kernel gets a name the guard does not wrap (guarded_kernels replaces a kernel in its own module
    only, so only a name looked up there when the call is made finds the wrapper): `from <its module> import
    <kernel>` anywhere, and any mention of a kernel in code that runs when a module is imported (an alias, a
    table of kernels, a default argument, a class body) instead of when a function is called. As "module:line:
    what"."""
    homes = {name.rpartition(".")[0] for name in kernels}
    seen = []
    for module, tree in trees.items():
        bare = {name.rpartition(".")[2]: name for name in kernels if name.rpartition(".")[0] == module}
        aliases = {}
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                aliases.update({a.asname or a.name: a.name for a in node.names if a.name in homes})
            elif isinstance(node, ast.ImportFrom) and node.module in homes:
                seen += [f"{module}:{node.lineno}: from {node.module} import {a.name}" for a in node.names
                         if a.name == "*" or f"{node.module}.{a.name}" in kernels]

        def at_import(body: list):
            for statement in body:
                if isinstance(statement, (ast.FunctionDef, ast.AsyncFunctionDef)):  # its body runs at a call
                    args = statement.args
                    parts = statement.decorator_list + args.defaults + [d for d in args.kw_defaults if d is not None]
                elif isinstance(statement, ast.ClassDef):
                    parts = statement.decorator_list + statement.bases + [k.value for k in statement.keywords]
                    at_import(statement.body)
                else:
                    parts = [statement]
                for part in parts:
                    for node in ast.walk(part):
                        if isinstance(node, ast.Name) and node.id in bare:
                            seen.append(f"{module}:{node.lineno}: {bare[node.id]} named when the module is imported")
                        elif (isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name)
                              and f"{aliases.get(node.value.id)}.{node.attr}" in kernels):
                            seen.append(f"{module}:{node.lineno}: {aliases[node.value.id]}.{node.attr} named when "
                                        f"the module is imported")

        at_import(tree.body)
    return sorted(seen)


def test_every_kernel_of_a_search_is_guarded():
    """No kernel a search can start is left out of the guard of test_no_kernel_runs_behind_the_queue. The kernels
    are found, not listed: every numba kernel object among the attributes of the repository's modules that define
    a kernel (all of them but NOT_A_SEARCHS; the modules found by reading the source; a dispatcher, and what
    vectorize, guvectorize, cfunc and stencil make) is in KERNELS or in INNER_KERNELS, and in the right one by
    the source: a kernel of KERNELS is called from plain Python and by no kernel (the guard can wrap it), one of
    INNER_KERNELS by kernels only (it needs no guard of its own). And no kernel has a second name that the guard
    would not wrap (_kernel_second_names): no module takes one by `from ... import`, none names one when it is
    imported."""
    import importlib
    trees = _repository_modules()
    uses = _kernel_uses(trees)
    homes = {name.rpartition(".")[0] for name in uses}
    assert set(NOT_A_SEARCHS) <= homes and {"linesearch", "lineprofiles", "terrain", "grouping", "access"} <= homes
    for module in homes:  # a kernel defined inside a function or a class has no name the guard could wrap
        assert sum(map(_is_kernel, ast.walk(trees[module]))) == sum(map(_is_kernel, trees[module].body)), module
    second = _kernel_second_names(trees, set(uses))
    assert not second, "a kernel under a name the guard does not wrap:\n" + "\n".join(second)
    modules = sorted(homes - set(NOT_A_SEARCHS))
    read = {name for name in uses if name.rpartition(".")[0] in modules}
    found = set()
    for module in modules:
        for attribute, value in vars(importlib.import_module(module)).items():
            home = _kernel_home(value)
            if home is not None:
                assert home in modules, (module, attribute)  # a kernel of a module not read
                if home == module:
                    found.add(f"{module}.{attribute}")
    assert found == read, sorted(found ^ read)  # the attributes and the source name the same kernels
    assert len(set(KERNELS)) == len(KERNELS) and len(set(INNER_KERNELS)) == len(INNER_KERNELS)
    listed = set(KERNELS) | set(INNER_KERNELS)
    assert not set(KERNELS) & set(INNER_KERNELS) and found == listed, (
        f"a kernel in neither KERNELS nor INNER_KERNELS: {sorted(found - listed)}; "
        f"a name there that is no kernel of {modules}: {sorted(listed - found)}")
    for name in KERNELS:
        inside, plain = uses[name]
        assert plain and not inside, (f"{name} is in KERNELS: plain Python must call it ({plain} mentions) and no "
                                      f"kernel may ({inside}): a kernel calling a wrapped one does not compile")
    for name in INNER_KERNELS:
        inside, plain = uses[name]
        assert inside and not plain, (f"{name} is in INNER_KERNELS: only kernels may call it ({inside} mentions "
                                      f"in kernels, {plain} in plain Python); one that Python calls goes to KERNELS")


class _NotBehind:
    """A kernel under the guard (guarded_kernels): a call on any thread that is not the search's own raises and
    is noted in `breaches` (docs/search-limits/spec.md 5.3, heading 7: a kernel runs on no thread other than
    the search's): the reducer's thread (Behind.THREAD), a thread of a pool opened behind the queue, whatever
    its name, and any other thread. The search's thread is the one the fixture was set up on, the test's: a
    test under the guard runs its searches there. On it the call is the kernel's, counted in `calls`.
    The one exception (5.5): a kernel of ACCESS_POOL_KERNELS on a worker thread of the access mark's blocks, all
    three together: the thread's name starts with access.BLOCK_THREAD and access.py's pool initialiser recorded
    the search's thread as the pool's opener (access._WORKER.opener); such a call is counted in `pool_calls`.
    Everything else is the kernel's."""

    def __init__(self, name: str, kernel, breaches: list, own: threading.Thread):
        self.name, self.kernel, self.breaches, self.own, self.calls = name, kernel, breaches, own, 0
        self.pool_calls = 0

    def _access_pool(self, here: threading.Thread) -> bool:
        import access
        return (self.name in ACCESS_POOL_KERNELS and here.name.startswith(access.BLOCK_THREAD)
                and getattr(access._WORKER, "opener", None) == self.own.ident)

    def __call__(self, *args, **kwargs):
        here = threading.current_thread()
        if here is not self.own and self._access_pool(here):
            with _POOL_CALLS:
                self.pool_calls += 1
            return self.kernel(*args, **kwargs)
        if here is not self.own:
            self.breaches.append((self.name, here.name))
            raise AssertionError(f"{self.name} was called on the thread {here.name!r}, not the search's "
                                 f"({self.own.name!r}): nothing behind samelines.Behind's queue, and no other "
                                 f"thread, may start a numba kernel")
        self.calls += 1
        return self.kernel(*args, **kwargs)

    def __getattr__(self, name):
        return getattr(self.kernel, name)


_POOL_CALLS = threading.Lock()  # pool_calls counted from several workers at once


@pytest.fixture
def guarded_kernels(monkeypatch):
    """Every kernel of KERNELS wrapped so that a call on any thread but this one, the search's, raises
    (_NotBehind): {"module.name": its wrapper}, with the calls refused under "breaches" (also when something
    caught the error)."""
    import importlib
    breaches, wrapped, own = [], {}, threading.current_thread()
    for name in KERNELS:
        module, _, attribute = name.partition(".")
        module = importlib.import_module(module)
        kernel = getattr(module, attribute)
        assert _kernel_home(kernel) == module.__name__, name  # a kernel, and not wrapped twice
        wrapped[name] = _NotBehind(name, kernel, breaches, own)
        monkeypatch.setattr(module, attribute, wrapped[name])
    wrapped["breaches"] = breaches
    return wrapped


def test_the_kernel_guard_refuses_a_kernel_behind_the_queue(guarded_kernels):
    """The guard of test_no_kernel_runs_behind_the_queue has teeth: a sink that starts a kernel (here
    linesearch.covered_pixels, as the count mode's sink does: a caller's sink, which never goes behind the
    queue) passes on the search's thread only. It is refused on a thread of someone else's, behind the queue
    (heard at close() on the search's thread), and on a thread of a pool that a sink behind the queue opens,
    whose name is not the reducer's."""
    from concurrent.futures import ThreadPoolExecutor

    import linesearch
    a1, a2, mask = np.array([[0, 0]]), np.array([[0, 5]]), np.ones((1, 6), dtype=bool)
    counts, kernel, errors = [], guarded_kernels["linesearch._covered_pixels"], []

    def sink(part):
        counts.append(linesearch.covered_pixels(a1, a2, mask).tolist())

    def caught(part):
        try:
            sink(part)
        except AssertionError as error:
            errors.append(str(error))

    sink(None)  # the search's thread
    assert counts == [[4]] and kernel.calls == 1
    other = threading.Thread(target=caught, args=(None,), name="some-pool_0")  # a thread of someone else's
    other.start()
    other.join(WAIT)
    assert not other.is_alive() and len(errors) == 1 and "on the thread 'some-pool_0', not the search's" in errors[0]
    assert guarded_kernels["breaches"] == [("linesearch._covered_pixels", "some-pool_0")]
    behind = samelines.Behind(sink)
    try:
        behind(None)
        with pytest.raises(AssertionError, match="linesearch._covered_pixels was called on the thread 'square-rule'"):
            behind.close()
    finally:
        behind.stop()
    assert behind.failed == 1 and not _reducer_threads()
    assert guarded_kernels["breaches"][1:] == [("linesearch._covered_pixels", samelines.Behind.THREAD)]

    def pooled(part):  # a sink that opens a pool of its own behind the queue: the kernel on the pool's thread
        with ThreadPoolExecutor(1, thread_name_prefix="a-pool-behind") as pool:
            pool.submit(sink, part).result()

    behind = samelines.Behind(pooled)
    try:
        behind(None)
        with pytest.raises(AssertionError, match="was called on the thread 'a-pool-behind_0', not the search's"):
            behind.close()
    finally:
        behind.stop()
    assert behind.failed == 1 and not _reducer_threads()
    assert guarded_kernels["breaches"][2:] == [("linesearch._covered_pixels", "a-pool-behind_0")]
    assert counts == [[4]] and kernel.calls == 1  # the kernel itself started on the search's thread only


def test_the_kernel_guard_lets_the_access_pool_through_only(tmp_path, guarded_kernels):
    """The guard's one exception (docs/search-limits/spec.md 5.5) and its teeth. Passes: the access grid's blocks side
    by side (from memory and in files, 3 workers) opened on the search's thread give the grid at once, no breach,
    and their kernels of ACCESS_POOL_KERNELS run on the pool's threads (access.BLOCK_THREAD), counted in pool_calls;
    the parallel _stands_near only on the search's thread. Refused, each breach naming its kernel and thread: (a) a
    thread named as the pool's but made by hand; (b) the blocks side by side opened behind samelines.Behind's queue
    (the reducer is the pool's opener); (c) the parallel _stands_near on a thread of access.py's pool; (d) another
    module's kernel there; (e) a thread named as the pool's whose recorded opener is another thread; (f) a thread
    whose recorded opener is the search's but whose name is not the pool's."""
    from concurrent.futures import ThreadPoolExecutor

    import access
    import linesearch
    from test_access_search import _hills, _lakes
    z = _lakes(_hills(300, 320, 5.0, 5)).astype(np.float32)
    breaches, own = guarded_kernels["breaches"], threading.current_thread()
    walk, one, near = (guarded_kernels[name] for name in ("access._walk", "access._stands_near_one",
                                                          "access._stands_near"))
    once = access.access_grid(z, None, 5.0, alpine=True)
    assert near.calls > 0 and walk.calls > 0 and breaches == []
    threads, real = set(), access._answers

    def answers(*a, **k):
        threads.add(threading.current_thread().name)
        return real(*a, **k)

    access._answers = answers
    try:
        assert np.array_equal(access.access_grid(z, None, 5.0, alpine=True, block_px=60, workers=3), once)
        work = tmp_path / "work"
        access.block_grid(z, None, 5.0, None, str(work / "access.npy"), str(work), 60, alpine=True, workers=3)
        assert np.array_equal(np.array(np.load(work / "access.npy", mmap_mode="r")), once)
    finally:
        access._answers = real
    assert breaches == [] and walk.pool_calls > 0 and one.pool_calls > 0 and one.calls == 0 and near.pool_calls == 0
    assert threads and all(name.startswith(access.BLOCK_THREAD + "_") for name in threads), threads
    passed = (walk.pool_calls, one.pool_calls)

    def refused(target, name: str):
        errors = []

        def caught():
            try:
                target()
            except AssertionError as error:
                errors.append(str(error))

        thread = threading.Thread(target=caught, name=name)
        thread.start()
        thread.join(WAIT)
        assert not thread.is_alive() and len(errors) == 1, errors

    dummy = np.zeros((2, 2), bool)
    refused(lambda: access._walk(dummy, dummy, 5.0, 500.0), access.BLOCK_THREAD + "_0")  # (a)
    assert breaches == [("access._walk", access.BLOCK_THREAD + "_0")]

    behind = samelines.Behind(lambda part: access.access_grid(z, None, 5.0, alpine=True, block_px=60, workers=2))
    try:  # (b)
        behind(None)
        with pytest.raises(AssertionError, match=f"access._walk was called on the thread '{access.BLOCK_THREAD}_"):
            behind.close()
    finally:
        behind.stop()
    assert not _reducer_threads()
    assert breaches[1][0] == "access._walk" and breaches[1][1].startswith(access.BLOCK_THREAD + "_"), breaches
    assert all(thread.startswith(access.BLOCK_THREAD + "_") for _, thread in breaches[1:]), breaches

    def pooled(kernel_call):  # a call on a thread of access.py's own pool, opened on the search's thread
        return lambda: access._side_by_side([0, 1], lambda block: kernel_call(), 2)

    count = len(breaches)
    with pytest.raises(AssertionError, match=f"access._stands_near was called on the thread '{access.BLOCK_THREAD}_"):
        pooled(lambda: access._stands_near(dummy, dummy, z[:2, :2], np.zeros(1, np.int64), np.zeros(1, np.int64),
                                           2.0, 3.0))()  # (c)
    assert breaches[count][0] == "access._stands_near" and breaches[count][1].startswith(access.BLOCK_THREAD + "_")
    count = len(breaches)
    a1, a2, mask = np.array([[0, 0]]), np.array([[0, 5]]), np.ones((1, 6), dtype=bool)
    with pytest.raises(AssertionError, match=f"linesearch._covered_pixels was called on the thread "
                                             f"'{access.BLOCK_THREAD}_"):
        pooled(lambda: linesearch.covered_pixels(a1, a2, mask))()  # (d)
    assert breaches[count][0] == "linesearch._covered_pixels"
    assert breaches[count][1].startswith(access.BLOCK_THREAD + "_"), breaches
    other = threading.Thread(target=lambda: None)
    other.start()
    other.join(WAIT)

    def opened_by_another():
        access._WORKER.opener = other.ident  # (e): the name is the pool's, the opener is not the search's
        access._walk(dummy, dummy, 5.0, 500.0)

    count = len(breaches)
    refused(opened_by_another, access.BLOCK_THREAD + "_0")
    assert breaches[count:] == [("access._walk", access.BLOCK_THREAD + "_0")] and other.ident != own.ident
    count = len(breaches)
    with ThreadPoolExecutor(1, thread_name_prefix="some-pool", initializer=access._serial_worker,
                            initargs=(own.ident,)) as pool:  # (f): the opener is the search's, the name is not
        with pytest.raises(AssertionError, match="access._walk was called on the thread 'some-pool_0'"):
            pool.submit(access._walk, dummy, dummy, 5.0, 500.0).result()
    assert breaches[count:] == [("access._walk", "some-pool_0")]
    assert (walk.pool_calls, one.pool_calls) == passed  # nothing refused was let through


def test_option_and_its_bounds():
    """--same-line-square: 0 (off, the default) or 2 to 20; in the form's topic of the lines."""
    import params as pm
    point = {"lat": 50.0, "lon": 19.0}
    assert pm.SearchParams(**point).same_line_square == 0
    for value in (2, 5, 7.5, 20):
        assert pm.SearchParams(**point, same_line_square=value).same_line_square == value
    for value in (-1, 0.5, 1, 1.99, 20.5, 100):
        with pytest.raises(ValueError) as error:
            pm.SearchParams(**point, same_line_square=value)
        problem = error.value.errors()[0]["ctx"]["error"]
        assert problem.code == "same_line_square_range" and problem.params == {"min": 2, "max": 20}
        assert "2 to 20" in problem.web_text() and "same" not in problem.web_text()
    assert pm.TOPIC_OF["same_line_square"] == "lines"
    params = pm.parse_cli(["--lat", "50", "--lon", "19", "--same-line-square", "5"])[0][0]
    assert params.same_line_square == 5


# --- searches of the clip ---

def _search(tmp_path, name: str, limits=None, memory=None, early_stop=None, **values):
    """A search of the clip in this process: (the run's folder, its lines' table, the plan)."""
    import search
    from params import SearchParams
    area = tmp_path / "square.geojson"
    if not area.exists():
        area.write_text(json.dumps({"type": "Feature", "properties": {}, "geometry": SQUARE}))
    where = {} if "radius" in values else {"area": str(area)}
    params = SearchParams(**{"elevation_file": os.path.join(DATA, "zabi_kon_nmt.tif"), "max_length": 150,
                             "water": "off", "fill_gaps": "off", "ortho": "never", **where, **values})
    paths = search.Paths(str(tmp_path / name), str(tmp_path / name / "work"))
    os.makedirs(paths.work, exist_ok=True)
    plan = search.plan_search(params, paths, lambda kind, text: None, limits=limits)
    if memory is not None:
        plan.memory = memory(plan)
    if early_stop is not None:
        plan.early_stop = early_stop
    lines, run = search.search_lines(plan)
    table = sh.LineTable(dict(lines.results.columns))
    result = search.save_run(plan, lines, run)
    del lines
    gc.collect()  # the memory-mapped grids closed before the next search writes its own (Windows)
    return result.run["path"], table, plan


def _read(run: str, name: str) -> bytes:
    with open(os.path.join(run, name), "rb") as f:
        return f.read()


def _export(run: str, fmt: str = "csv") -> bytes:
    """The run's CSV or GeoJSON export (its lines.csv and lines.geojson before store wave 4)."""
    import clip_runs
    return clip_runs.export_text(run, fmt)


def _store(run: str):
    """(the store's lines as a LineTable, its head): data.js's rows and head before store wave 4."""
    import linestore
    return linestore.read(run, profiles=False)


def _store_table(run: str):
    """lines.arrow without its schema's metadata (the head names the run)."""
    import pyarrow as pa
    with pa.OSFile(os.path.join(run, "lines.arrow"), "rb") as f:
        return pa.ipc.open_file(f).read_all().replace_schema_metadata(None)


def _table_reference(table: sh.LineTable, side: float) -> dict:
    """_reference of a search's full table (coordinates in the grid's CRS)."""
    c = table.columns
    ends = [(a, b, x, y) if (a, b) <= (x, y) else (x, y, a, b)
            for (a, b), (x, y) in zip(c["a1_xy"].tolist(), c["a2_xy"].tolist())]
    names = [name for name in ("height_mean", "length", "lift_needed", "lift_no_zone") if name in c]
    values = [dict(zip(names, row)) for row in zip(*(c[name].tolist() for name in names))]
    return _reference(ends, values, side)


@pytest.mark.parametrize("setting", list(SETTINGS))
def test_search_with_the_option_off_as_before(tmp_path, setting):
    """Option off: the CSV export byte for byte the lines.csv of before the option existed, and no file of the run
    knows of it (no column, no value of a row, no key of run.json or of the store's head; the exports too)."""
    import search
    run, table, plan = _search(tmp_path, "off", **SETTINGS[setting])
    assert hashlib.sha256(_export(run)).hexdigest() == OFF_SHA256[setting]
    assert COLUMN not in table.columns and plan.square == 0
    meta = json.loads(_read(run, "run.json"))
    assert "found" not in meta["summary"] and not [k for k in meta["params"] if k.startswith("same_line")]
    for name, text in (("csv", _export(run)), ("geojson", _export(run, "geojson")), *(
            (name, _read(run, name)) for name in ("lines.arrow", "profiles.arrow", "run.json"))):
        assert b"stands_for" not in text and b"same_line" not in text, name
    stored, head = _store(run)
    assert COLUMN not in stored.columns and "found" not in head and "square" not in head
    assert set(sh.END_VALUES) <= set(stored.columns) if SETTINGS[setting] else \
        not set(sh.END_VALUES) & set(stored.columns)
    assert "same_line_square" not in search._run_params(plan)


@pytest.mark.parametrize("setting", list(SETTINGS))
def test_search_keeps_one_line_per_pair_of_squares(tmp_path, setting):
    """Option on: the kept lines are the first lines of the pairs of squares of the full table (the
    search without the option) and stand for all its lines; tiles and one thread give the same files."""
    values = SETTINGS[setting]
    _, full, _ = _search(tmp_path, "off", **values)
    run, kept, plan = _search(tmp_path, "on", same_line_square=5, **values)
    assert plan.square == 5 and plan.resolution == 1
    expected = _table_reference(full, plan.square)
    assert 0 < len(expected) < len(full) / 3
    assert len(kept) == len(expected) and int(kept.columns[COLUMN].sum()) == len(full)
    c = kept.columns
    got = {(a, b, x, y) if (a, b) <= (x, y) else (x, y, a, b): count
           for (a, b), (x, y), count in zip(c["a1_xy"].tolist(), c["a2_xy"].tolist(), c[COLUMN].tolist())}
    assert got == {anchors: count for anchors, count in expected.values()}
    if values:  # the rigging classes took part: a pair with lines of several keeps one of the least
        assert len(set(np.sign(full.columns["lift_no_zone"]).tolist())) == 2
    tiled, _, tiled_plan = _search(tmp_path, "tiled", same_line_square=5, tile_size=150, **values)
    assert tiled_plan.tiles and len(glob.glob(os.path.join(tiled, "tiles", "*.pkl.gz"))) > 1
    one_thread, _, _ = _search(tmp_path, "one-thread", same_line_square=5, threads=1, **values)
    for other in (tiled, one_thread):
        assert _export(other) == _export(run)
        assert _store_table(other).equals(_store_table(run))  # lines.js's rows before store wave 4
        assert json.loads(_read(other, "run.json"))["summary"] == json.loads(_read(run, "run.json"))["summary"]


def test_run_stores_the_count_and_the_side(tmp_path):
    """A run made with the option: every line with the found lines it stands for (the CSV export's last
    column, a property of the GeoJSON export, a column of the store that its head names last in "ends"),
    run.json with the option, the side its squares had and the lines found."""
    values = SETTINGS["sag"]
    _, full, _ = _search(tmp_path, "off", **values)
    run, kept, plan = _search(tmp_path, "on", same_line_square=5, **values)
    rows = list(csv.DictReader(io.StringIO(_export(run).decode("utf-8-sig"), newline="")))
    assert list(rows[0])[-1] == "stands_for" and len(rows) == len(kept)
    assert sum(int(r["stands_for"]) for r in rows) == len(full) and min(int(r["stands_for"]) for r in rows) >= 1
    features = json.loads(_export(run, "geojson"))["features"]
    assert [f["properties"]["stands_for"] for f in features] == [int(r["stands_for"]) for r in rows]
    meta = json.loads(_read(run, "run.json"))
    assert meta["summary"]["lines"] == len(kept) and meta["summary"]["found"] == len(full)
    assert meta["params"]["same_line_square"] == 5 and meta["params"]["same_line_side"] == 5
    assert "one line per pair of 5 m anchor squares" in meta["description"]
    stored, head = _store(run)
    assert head["ends"] == [*sh.END_VALUES, "stands_for"] and head["found"] == len(full) and head["square"] == 5
    assert sorted(stored.columns[COLUMN].tolist()) == sorted(kept.columns[COLUMN].tolist())
    # the formula (no A-frame heights): the count alone
    run, kept, _ = _search(tmp_path, "formula", same_line_square=5)
    stored, head = _store(run)
    assert head["ends"] == ["stands_for"] and not set(sh.END_VALUES) & set(stored.columns)
    assert int(stored.columns[COLUMN].sum()) == head["found"] > len(kept)
    # a coarser grid: the squares are as many pixels wide
    run, _, plan = _search(tmp_path, "coarse", same_line_square=5, resolution=2)
    assert plan.square == 10 and json.loads(_read(run, "run.json"))["params"]["same_line_side"] == 10


def test_hash_of_a_tiled_search_only_when_set(tmp_path, monkeypatch):
    """The search hash (resuming a tiled search) holds the option only when it is set."""
    import search
    seen = []
    real = search.hashlib.sha1
    monkeypatch.setattr(search.hashlib, "sha1", lambda data: (seen.append(data), real(data))[1])
    from params import SearchParams
    paths = search.Paths(str(tmp_path), str(tmp_path / "work"))
    for square in (0, 5):
        params = SearchParams(elevation_file=os.path.join(DATA, "zabi_kon_nmt.tif"), northing=254608,
                              easting=553966, radius=150, same_line_square=square)
        search._search_hash(search.plan_search(params, paths, lambda kind, text: None))
    assert b"same_line_square" not in seen[0] and b'"same_line_square": 5' in seen[1]


def test_limits_count_kept_lines(tmp_path, monkeypatch):
    """With the option on, the line limit and the memory check count kept lines: a search whose found
    lines pass a limit but whose kept lines do not is accepted, one whose kept lines pass it is refused
    with the codes and texts of before, early (the reducer's check) or at its end."""
    import messages
    import search
    from settings import Limits
    monkeypatch.setattr(search, "REFUSE_FACTOR", float("inf"))  # the checks of the search's own pairs (the
    # estimate before them, of a small sample of this small search: tests/test_sample_estimate.py)
    point = {"northing": 254608, "easting": 553966, "radius": 150}
    _, full, _ = _search(tmp_path, "off", **point)
    _, kept, plan = _search(tmp_path, "on", same_line_square=5, **point)
    found, pairs = len(full), len(kept)
    assert pairs < found / 2
    # the found lines over the limit, the kept lines at it: accepted with the option, refused without
    run, table, _ = _search(tmp_path, "at-limit", limits=Limits(lines_max=pairs), same_line_square=5, **point)
    assert len(table) == pairs
    with pytest.raises(search.SearchError) as error:
        _search(tmp_path, "without", limits=Limits(lines_max=pairs), **point)
    assert error.value.code == "too_many_lines_early"
    assert error.value.params["advice"][0] == {"key": "same_line_square", "value": 5}  # off: offered first
    gc.collect()
    monkeypatch.setattr(samelines, "CHECK_ROWS", 1)
    for early, code, text in ((False, "too_many_lines", f"{pairs} lines, at most {pairs - 1}"),
                              (True, "too_many_lines_early", f"more than {pairs - 1} lines (the search stopped at")):
        with pytest.raises(search.SearchError) as error:
            _search(tmp_path, f"over-{early}", limits=Limits(lines_max=pairs - 1, lines_early_stop=early),
                    same_line_square=5, **point)
        assert error.value.code == code and text in str(error.value), error.value
        assert error.value.params["max"] == pairs - 1 and pairs - 1 < error.value.params["n"] <= pairs
        assert error.value.params["advice"] == messages.line_advice(plan.params)
        # the square rule is on: the advice does not name it again
        assert "same_line_square" not in [a["key"] for a in error.value.params["advice"]]
        assert "--same-line-square" not in str(error.value), error.value
        gc.collect()
    # the memory: the grids and the kept lines fit, one line fewer does not
    pixels = plan.grid.width * plan.grid.height
    monkeypatch.setattr(search, "profile_points", lambda lines: 0)  # a circle's profiles: not counted here
    _, table, _ = _search(tmp_path, "fits", memory=lambda plan: int(search.memory_needed(pixels, pairs)),
                          same_line_square=5, **point)
    assert len(table) == pairs
    for early, code in ((False, "too_many_lines_memory"), (True, "too_many_lines_memory_early")):
        with pytest.raises(search.SearchError) as error:
            _search(tmp_path, f"memory-{early}", memory=lambda plan: int(search.memory_needed(pixels, pairs - 1)),
                    early_stop=early, same_line_square=5, **point)
        assert error.value.code == code and error.value.params["max"] == pairs - 1, error.value
        gc.collect()


# --- the reducer's thread in a search ---

@pytest.fixture
def small_parts(monkeypatch):
    """A search in many small parts (the sizes of tests/test_search_findings.py's fixture), so that many of them
    pass the reducer."""
    import linesearch
    monkeypatch.setattr(linesearch, "SINK_CHUNK", 32)
    monkeypatch.setattr(linesearch, "EVAL_PART", 50)
    monkeypatch.setattr(samelines, "CHECK_ROWS", 1)


# The CSV export of the two clip searches with the square rule of 5 m, as main wrote it at cb0b820c, before the
# reducer could run on a thread of its own: the parts' sizes, the thread and the queue change no byte of it
ON_SHA256 = {"formula": "a3913d06d38425c31aca03425973de86f1b60bdf55de833966477bd333b8e40f",
             "sag": "6d6c22a7bf34db23f6b3bb125918fcc1b4a070c12a8f2fe260db9f28ed344385"}


@pytest.mark.parametrize("setting", list(SETTINGS))
def test_no_kernel_runs_behind_the_queue(tmp_path, setting, small_parts, guarded_kernels, monkeypatch):
    """The reducer thread's invariant: nothing behind samelines.Behind's queue starts a numba kernel, and no
    other thread than the search's does. Every kernel a search starts from Python (KERNELS:
    test_every_kernel_of_a_search_is_guarded) raises when it is called on any thread but the search's (the
    reducer's, a pool's that something behind the queue opened, any other); a square-rule search of the clip in
    small parts ends normally all the same, with the pinned lines, after its parts went through the queue, and
    leaves no thread. Whatever the threading layer and the timing: under numba's workqueue layer a kernel
    started beside the search's would end the process, under the others it would pass."""
    parts, hand_in = [], samelines.Behind.__call__
    monkeypatch.setattr(samelines.Behind, "__call__",
                        lambda self, part: (parts.append(len(part)), hand_in(self, part))[1])
    run, kept, plan = _search(tmp_path, "guarded", same_line_square=5, **SETTINGS[setting])
    assert guarded_kernels["breaches"] == [] and not _reducer_threads()
    digest = hashlib.sha256(_export(run)).hexdigest()
    assert digest == ON_SHA256[setting] and COLUMN in kept.columns
    # the guard stood where the search calls its kernels (a kernel reached by another name would pass unseen)
    calls = {name: guarded_kernels[name].calls for name in KERNELS}
    for name in ("linesearch._free_rings", "linesearch._pairs", "linesearch._evaluate", "terrain._window",
                 "terrain._min_rows", "lineprofiles._profiles", "grouping.greedy"):
        assert calls[name], (name, calls)
    assert calls["linesearch._pairs"] > 10 and calls["linesearch._evaluate"] > 3, calls
    assert len(parts) > 3 and sum(parts) == plan.funnel["valid"]  # every evaluated part went through the queue


def test_no_kernel_runs_off_the_search_thread_but_the_access_pool(tmp_path, guarded_kernels, monkeypatch):
    """The access mark's blocks side by side under the guard (docs/search-limits/spec.md 5.3 and 5.5): a tiled
    square-rule search with --access at 3 threads on made-up hills of 12 km at 20 m, which search.access_way sends to
    blocks at 2 or more workers, ends without a breach, and both kernels of ACCESS_POOL_KERNELS ran on the pool's
    threads (pool_calls; without them the search would prove nothing), the parallel _stands_near on none."""
    import search
    from test_access_search import _wide_params  # the scene's file and area (a function: no fixture)
    from test_access_search import _rule_at_the_search_threads, _side_by_side_text
    ways = []  # the rule at the search's 3 threads, not capped at numba's (CI's Tests job: 2)
    monkeypatch.setattr(search, "access_way", _rule_at_the_search_threads(ways))
    params = _wide_params(tmp_path, same_line_square=5, threads=3)
    paths = search.Paths(str(tmp_path / "run"), str(tmp_path / "run" / "work"))
    os.makedirs(paths.work)
    plan = search.plan_search(params, paths, lambda kind, text: None)
    assert plan.tiles and len(plan.tiles) > 1
    lines, _ = search.search_lines(plan)
    del lines
    gc.collect()
    assert len(ways) == 1 and ways[0].way in ("memory", "blocks") and ways[0].workers >= 2, _side_by_side_text(ways, 3)
    assert guarded_kernels["breaches"] == [] and not _reducer_threads()
    assert guarded_kernels["access._walk"].pool_calls > 0, "no walk of the blocks ran on the pool's threads"
    assert guarded_kernels["access._stands_near_one"].pool_calls > 0
    assert guarded_kernels["access._stands_near"].pool_calls == 0


def test_an_untiled_search_runs_the_access_pool_only_on_its_place(tmp_path, guarded_kernels, monkeypatch):
    """The same on the one-grid path (_access_grid from _lines): an untiled square-rule search with --access at 3
    threads on the made-up hills, which search.access_way sends to blocks at 2 or more workers, ends without a
    breach, both kernels of ACCESS_POOL_KERNELS ran on the pool's threads and the parallel _stands_near on none."""
    import search
    from test_access_search import _wide_params
    from test_access_search import _rule_at_the_search_threads, _side_by_side_text
    ways = []  # the rule at the search's 3 threads, not capped at numba's (CI's Tests job: 2)
    monkeypatch.setattr(search, "access_way", _rule_at_the_search_threads(ways))
    params = _wide_params(tmp_path, same_line_square=5, threads=3, tile_size=20000)
    paths = search.Paths(str(tmp_path / "run"), str(tmp_path / "run" / "work"))
    os.makedirs(paths.work)
    plan = search.plan_search(params, paths, lambda kind, text: None)
    assert not plan.tiles
    lines, _ = search.search_lines(plan)
    del lines
    gc.collect()
    assert len(ways) == 1 and ways[0].way in ("memory", "blocks") and ways[0].workers >= 2, _side_by_side_text(ways, 3)
    assert guarded_kernels["breaches"] == [] and not _reducer_threads()
    assert guarded_kernels["access._walk"].pool_calls > 0, "no walk of the blocks ran on the pool's threads"
    assert guarded_kernels["access._stands_near_one"].pool_calls > 0
    assert guarded_kernels["access._stands_near"].pool_calls == 0


WORKQUEUE_SEARCH = """
import hashlib, json, os, sys
sys.path.insert(0, {repo!r})
sys.path.insert(0, os.path.join({repo!r}, "tests"))
import numba
import linesearch, samelines, search
from params import SearchParams
import clip_runs
linesearch.SINK_CHUNK, linesearch.EVAL_PART, samelines.CHECK_ROWS = 32, 50, 1  # the fixture small_parts
parts, hand_in = [], samelines.Behind.__call__
samelines.Behind.__call__ = lambda self, part: (parts.append(len(part)), hand_in(self, part))[1]
out = {{}}
for setting, values in json.loads(sys.argv[2]).items():
    folder = os.path.join(sys.argv[1], setting)
    params = SearchParams(elevation_file={clip!r}, max_length=150, water="off", fill_gaps="off", ortho="never",
                          area=sys.argv[3], same_line_square=5, threads=4, **values)
    paths = search.Paths(folder, os.path.join(folder, "work"))
    os.makedirs(paths.work, exist_ok=True)
    plan = search.plan_search(params, paths, lambda kind, text: None)
    lines, run = search.search_lines(plan)
    result = search.save_run(plan, lines, run)
    out[setting] = hashlib.sha256(clip_runs.export_text(result.run["path"], "csv")).hexdigest()
print(json.dumps({{"sha256": out, "layer": numba.threading_layer(), "threads": numba.get_num_threads(),
                  "parts": len(parts)}}))
"""


def test_a_square_rule_search_under_workqueue(tmp_path):
    """The reducer thread's invariant under the threading layer that punishes a breach: numba's workqueue layer
    (the one of the repository's Docker image) ends the process when two threads start parallel regions at once
    (exit code 134 on Linux, 3 on Windows), where the other layers would pass. The square-rule searches of the
    clip in small parts, in a process of its own with that layer forced and four threads (whatever the machine
    has): exit code 0, the pinned lines, the layer really workqueue, and the parts went through the queue."""
    area = tmp_path / "square.geojson"
    area.write_text(json.dumps({"type": "Feature", "properties": {}, "geometry": SQUARE}))
    script = WORKQUEUE_SEARCH.format(repo=REPO, clip=os.path.join(DATA, "zabi_kon_nmt.tif"))
    env = {**os.environ, "NUMBA_THREADING_LAYER": "workqueue", "NUMBA_NUM_THREADS": "4", "PYTHONIOENCODING": "utf-8",
           "HTTP_PROXY": "http://127.0.0.1:9", "HTTPS_PROXY": "http://127.0.0.1:9", "NO_PROXY": "",
           "FINDALINE_PROGRESS": "text"}
    done = subprocess.run([sys.executable, "-c", script, str(tmp_path), json.dumps(SETTINGS), str(area)],
                          capture_output=True, text=True, encoding="utf-8", env=env, cwd=str(tmp_path), timeout=600)
    assert done.returncode == 0, (done.returncode, done.stdout[-2000:], done.stderr[-4000:])
    said = json.loads(done.stdout.strip().splitlines()[-1])
    assert said["layer"] == "workqueue" and said["threads"] == 4, said  # with one thread nothing could collide
    assert said["sha256"] == ON_SHA256 and said["parts"] > 6, said


def _plan_of(tmp_path, name: str, limits=None, **values):
    """The plan of a search of the clip's circle (tests/test_search_findings.py's), not run."""
    import search
    from params import SearchParams
    params = SearchParams(elevation_file=os.path.join(DATA, "zabi_kon_nmt.tif"), max_length=150, water="off",
                          fill_gaps="off", ortho="never", northing=254608, easting=553966, radius=150, **values)
    paths = search.Paths(str(tmp_path / name), str(tmp_path / name / "work"))
    os.makedirs(paths.work, exist_ok=True)
    return search.plan_search(params, paths, lambda kind, text: None, limits=limits)


def _stopped(tmp_path, name: str, limits=None, **values):
    """A search of the clip's circle in this process: (Plan.funnel without "estimate", which follows the clip's
    path, the error that ended it or None)."""
    import search
    plan = _plan_of(tmp_path, name, limits, **values)
    error = None
    try:
        lines, _ = search.search_lines(plan)
        del lines
    except Exception as e:  # noqa: BLE001 - the test looks at it
        error = e
    gc.collect()  # the memory-mapped grids closed before the next search writes its own (Windows)
    return {k: v for k, v in plan.funnel.items() if k != "estimate"}, error


class _Direct:
    """samelines.Behind's stand-in that calls the sink at once, on the search's thread: the search as it was
    before the reducer had a thread (find_valid_lines sees a sink that raises when called, without `failed`)."""
    DEPTH, THREAD = samelines.Behind.DEPTH, samelines.Behind.THREAD  # no thread of that name is ever made

    def __init__(self, sink):
        self.sink = sink

    def __call__(self, part):
        self.sink(part)

    def stop(self):
        pass


@pytest.fixture
def tiny_parts(monkeypatch):
    """A search in still smaller parts than small_parts': the clip's circle then hands its reducer twenty."""
    import linesearch
    monkeypatch.setattr(linesearch, "SINK_CHUNK", 8)
    monkeypatch.setattr(linesearch, "EVAL_PART", 10)
    monkeypatch.setattr(samelines, "CHECK_ROWS", 1)


@pytest.fixture
def behinds(monkeypatch):
    """Every samelines.Behind a search makes, in a list, each noting whether the search's thread is at close()
    (`closing`) and where its sink's error was raised there (`heard`: "call", at a part handed in; "close", at
    close(), after the last part)."""
    made = []

    class Recorded(samelines.Behind):
        def __init__(self, sink):
            self.heard, self.calling, self.closing = None, False, False
            made.append(self)
            super().__init__(sink)

        def __call__(self, part):
            self.calling = True
            try:
                super().__call__(part)
            finally:
                self.calling = False

        def close(self):
            self.closing = not self.calling
            try:
                super().close()
            except BaseException:
                self.heard = self.heard or ("call" if self.calling else "close")
                raise

    monkeypatch.setattr(samelines, "Behind", Recorded)
    return made


@pytest.fixture
def reducer_held_back(monkeypatch, behinds):
    """The reducer's thread as slow as it can be: before each part the reducer waits until the search's thread
    has handed in every part the queue lets it (the part in the reducer's hands, DEPTH in the queue, one more
    its caller waits to put) or stands at close(). Returns the parts the reducer was given (their rows)."""
    seen, real = [], samelines.BestPerSquarePair.__call__

    def held(self, part):
        seen.append(len(part))
        if behinds:
            behind, number = behinds[-1], len(seen)
            assert _until(lambda: behind.given >= number + behind.DEPTH + 1 or behind.closing)
        return real(self, part)

    monkeypatch.setattr(samelines.BestPerSquarePair, "__call__", held)
    return seen


@pytest.mark.parametrize("heard, lines_max", [("call", 40), ("close", 113)])
def test_a_stop_behind_the_queue_counts_the_refused_part(tmp_path, tiny_parts, guarded_kernels, behinds,
                                                         reducer_held_back, monkeypatch, heard, lines_max):
    """A search the reducer's check refuses gives the refusal and the funnel counts of the same search with the
    reducer called directly, although the search's thread is then up to DEPTH + 1 parts further (the reducer's
    thread held back as far as the queue allows): the counts are those of the refused part. Both ways the
    refusal is heard: at a later part handed in (the limit passed midway), and at close(), after the last part
    (the limit passed by the last lines). The check's own code runs behind the queue, under the kernel guard."""
    import search
    from settings import Limits
    monkeypatch.setattr(search, "REFUSE_FACTOR", float("inf"))  # the search's own check decides, not the estimate
    values = {"same_line_square": 5}
    funnel, error = _stopped(tmp_path, "behind", Limits(lines_max=lines_max), **values)
    behind, = behinds
    given, refused_at = behind.given, behind.failed
    assert isinstance(error, search.SearchError) and error.code == "too_many_lines_early", error
    assert behind.heard == heard and behind.error is error and not _reducer_threads()
    assert len(reducer_held_back) == refused_at  # the parts after the refused one never reached the reducer
    if heard == "call":
        assert given == refused_at + behind.DEPTH + 1  # the search was as far ahead as it can be
    else:
        assert refused_at < given <= refused_at + behind.DEPTH + 1  # ahead, and at its end
    assert guarded_kernels["breaches"] == []
    del reducer_held_back[:], behinds[:]
    monkeypatch.setattr(samelines, "Behind", _Direct)
    direct, direct_error = _stopped(tmp_path, "direct", Limits(lines_max=lines_max), **values)
    assert isinstance(direct_error, search.SearchError), repr(direct_error)
    assert funnel == direct and len(reducer_held_back) == refused_at
    assert (error.code, error.params, str(error)) == (direct_error.code, direct_error.params, str(direct_error))
    # ... and not those of the search's thread when it heard of it: later parts had more
    whole, none = _stopped(tmp_path, "whole", **values)
    assert none is None and funnel["valid"] < whole["valid"] and funnel["candidates"] < whole["candidates"]


class _Broken(Exception):
    """Not a refusal: a sink, or the search itself, that fails."""


@pytest.mark.parametrize("where", ["reducer", "reducer at its last part", "search"])
def test_a_failing_sink_surfaces_and_leaves_no_thread(tmp_path, tiny_parts, behinds, monkeypatch, where):
    """An error that is not the check's refusal ends the search with that very error, raised on the search's
    thread, and no thread of the reducer is left: when the reducer fails at a part midway, when it fails at
    the last part (heard at close()), and when the search's own thread fails while the reducer works."""
    import linesearch
    whole, none = _stopped(tmp_path, "whole", same_line_square=5)
    parts = behinds[0].given
    assert none is None and parts > 8 and not _reducer_threads()
    del behinds[:]
    broken, seen = _Broken(where), []
    if where == "search":
        real = linesearch.evaluate_lines

        def evaluate(*args, **kwargs):
            seen.append(threading.current_thread().name)
            if len(seen) == 5:
                raise broken
            return real(*args, **kwargs)

        monkeypatch.setattr(linesearch, "evaluate_lines", evaluate)
    else:
        real = samelines.BestPerSquarePair.__call__
        bad = 3 if where == "reducer" else parts

        def reduce(self, part):
            seen.append(threading.current_thread().name)
            if len(seen) == bad:
                raise broken
            return real(self, part)

        monkeypatch.setattr(samelines.BestPerSquarePair, "__call__", reduce)
    funnel, error = _stopped(tmp_path, "broken", same_line_square=5)
    behind, = behinds
    assert error is broken and not _reducer_threads() and behind.thread is None
    if where == "search":
        assert behind.failed is None and behind.given == 4 and set(seen) == {threading.current_thread().name}
    else:
        assert behind.failed == bad == len(seen) and set(seen) == {samelines.Behind.THREAD}
        assert behind.heard == ("call" if where == "reducer" else "close")
        assert 0 < funnel["valid"] <= whole["valid"] and (funnel["valid"] < whole["valid"]) == (where == "reducer")


def _a_failure_after_a_refusal(tmp_path, monkeypatch, behinds, error: BaseException, after: int, first: str):
    """Sets up a search of the clip's circle whose reducer refuses a part (a line limit of 40) and whose own
    thread then raises `error` while it builds the part `after` parts later, before it could hear of the
    refusal. first "the refusal": the reducer has refused when the search's thread fails (it waits for the flag
    in linesearch.evaluate_lines, where nothing looks at the queue); "the failure": the reducer holds the part
    until the search's thread has failed, and refuses it while Behind.stop() waits. Returns the answer of the
    same search with the reducer called directly (its funnel, its error, the number of the refused part), the
    threads that reduced a part since, and the limits and values of the search to run."""
    import linesearch
    import search
    from settings import Limits
    monkeypatch.setattr(search, "REFUSE_FACTOR", float("inf"))  # the search's own check decides, not the estimate
    limits, values = Limits(lines_max=40), {"same_line_square": 5}
    reduced, hold, failing = [], [], threading.Event()
    real_reduce, real_evaluate = samelines.BestPerSquarePair.__call__, linesearch.evaluate_lines

    def reduce(self, part):
        reduced.append(threading.current_thread().name)
        if hold and len(reduced) == refused_at:
            assert hold[0]()
        return real_reduce(self, part)

    monkeypatch.setattr(samelines.BestPerSquarePair, "__call__", reduce)
    with monkeypatch.context() as patch:
        patch.setattr(samelines, "Behind", _Direct)
        direct, direct_error = _stopped(tmp_path, "direct", limits, **values)
    refused_at = len(reduced)
    assert isinstance(direct_error, search.SearchError) and direct_error.code == "too_many_lines_early"
    assert refused_at > 1 and behinds == []
    del reduced[:]

    def evaluate(*args, **kwargs):
        if behinds and behinds[-1].given == refused_at + after - 1:  # the part `after` the refused one is built
            if first == "the refusal":
                assert behinds[-1].refused.wait(WAIT)
            failing.set()
            raise error
        return real_evaluate(*args, **kwargs)

    monkeypatch.setattr(linesearch, "evaluate_lines", evaluate)
    hold.append((lambda: _until(lambda: behinds[-1].given >= refused_at + after - 1)) if first == "the refusal"
                else (lambda: failing.wait(WAIT)))
    return direct, direct_error, refused_at, reduced, limits, values


@pytest.mark.parametrize("first", ["the refusal", "the failure"])
@pytest.mark.parametrize("after", [1, 2])
def test_a_refusal_behind_the_queue_outlives_a_later_failure(tmp_path, tiny_parts, guarded_kernels, behinds,
                                                             monkeypatch, after, first):
    """A refusal the reducer raised behind the queue is not replaced by another error of the search's thread in
    the parts after it. The reducer refuses a part; the search's thread fails while it builds the next part, or
    the one after, before it hears of the refusal (and, the other way round, before the reducer has reached the
    part). The search ends with the refusal, as it would with the reducer called directly: the same error, the
    funnel of the refused part, the other error kept as its cause, and no thread left."""
    import search
    broken = _Broken("the search's own")
    direct, direct_error, refused_at, reduced, limits, values = _a_failure_after_a_refusal(
        tmp_path, monkeypatch, behinds, broken, after, first)
    funnel, error = _stopped(tmp_path, "behind", limits, **values)
    behind, = behinds
    assert isinstance(error, search.SearchError) and error is behind.error, repr(error)
    assert error.__cause__ is broken
    assert behind.failed == refused_at == len(reduced) and set(reduced) == {samelines.Behind.THREAD}
    # the search's thread never heard of the refusal at the queue: it was as far as its own failure
    assert behind.given == refused_at + after - 1 and behind.heard is None
    assert not _reducer_threads() and behind.thread is None and guarded_kernels["breaches"] == []
    assert funnel == direct
    assert (error.code, error.params, str(error)) == (direct_error.code, direct_error.params, str(direct_error))


@pytest.mark.parametrize("kind", [KeyboardInterrupt, SystemExit])
def test_an_interrupt_is_never_replaced_by_a_refusal(tmp_path, tiny_parts, behinds, monkeypatch, kind):
    """A KeyboardInterrupt or a SystemExit of the search's thread ends the search as itself, also when the
    reducer has refused a part behind the queue just before; the thread is ended all the same."""
    import search
    interrupt = kind("the search's own")
    _, _, refused_at, reduced, limits, values = _a_failure_after_a_refusal(
        tmp_path, monkeypatch, behinds, interrupt, 1, "the refusal")
    plan = _plan_of(tmp_path, "interrupted", limits, **values)
    with pytest.raises(kind) as raised:
        search.search_lines(plan)
    assert raised.value is interrupt and raised.value.__cause__ is None
    behind, = behinds
    assert isinstance(behind.error, search.SearchError) and behind.failed == refused_at == len(reduced)
    assert not _reducer_threads() and behind.thread is None and behind.heard is None
    del raised, plan
    gc.collect()


class _Closable:
    """A caller's sink that happens to have what samelines.Behind has, a close() and a `failed` (as
    countcube.TileCounter has a close()): the rows of its parts, how often it was closed; with `bad` it fails
    at that part."""
    failed = 1

    def __init__(self, bad=None):
        self.rows, self.closed, self.bad = [], 0, bad

    def __call__(self, part):
        self.rows.append(len(part))
        if len(self.rows) == self.bad:
            raise _Broken("the sink's own")

    def close(self):
        self.closed += 1


def test_a_sink_of_a_caller_is_never_closed(tmp_path, tiny_parts, behinds):
    """find_valid_lines closes a samelines.Behind and reads its `failed`, and no other sink's, whatever the
    object has: a caller's sink with a close() of its own is not closed after the last part, and when it fails
    at its third part the funnel is that part's (the counts as they stand, as for a plain function), not the
    one its `failed` names."""
    import search

    def run(name: str, sink):
        plan = _plan_of(tmp_path, name)
        data = search.prepare_data(plan)
        found = search._anchors(plan, data, quiet=True, deferred=True)
        error = None
        try:
            search._pair_search(plan, data, found, None, None, sink=sink)
        except _Broken as e:
            error = e
        del data, found
        gc.collect()
        return dict(plan.funnel), error

    whole = _Closable()
    funnel, error = run("whole", whole)
    assert error is None and whole.closed == 0 and len(whole.rows) > 5 and sum(whole.rows) == funnel["valid"]
    failing, seen = _Closable(bad=3), []

    def plain(part):
        seen.append(len(part))
        if len(seen) == 3:
            raise _Broken("the sink's own")

    stopped, error = run("stopped", failing)
    as_plain, plain_error = run("plain", plain)
    assert isinstance(error, _Broken) and isinstance(plain_error, _Broken) and failing.closed == 0
    assert failing.rows == seen == whole.rows[:3] and stopped == as_plain
    assert stopped["valid"] == sum(seen) > seen[0]  # the third part's counts, not the first's
    assert behinds == [] and not _reducer_threads()


def test_the_count_mode_has_no_reducer_thread(tmp_path, small_parts, guarded_kernels, behinds):
    """The count mode (search.count_tile, the country layer) never puts its sink behind the queue, also when
    the plan has the square rule set: its sink starts a parallel kernel (linesearch.covered_pixels) and its
    anchor values terrain's. No samelines.Behind is made, the sink runs on the search's thread, the kernel
    guard sees no breach; and the sample of the estimate before the pairs (its own sink) makes none either."""
    import search
    plan = _plan_of(tmp_path, "count", same_line_square=5)
    assert plan.square == 5
    threads, rows = set(), []

    def sink(part):
        threads.add(threading.current_thread().name)
        rows.append(len(part))
        assert "water_px" in part.columns

    funnel = search.count_tile(plan, search.prepare_data(plan), None, sink)
    assert behinds == [] and not _reducer_threads() and guarded_kernels["breaches"] == []
    assert threads == {threading.current_thread().name} and len(rows) > 3 and sum(rows) == funnel["valid"] > 100
    assert guarded_kernels["terrain._window"].calls > 0  # the lines' anchor values, asked for by a part
    gc.collect()


def test_the_counts_kept_reach_past_the_queue():
    """linesearch keeps the funnel's counts of more parts than a refusal behind the queue can lie back (the
    refused part, DEPTH in the queue, one in the search's hands, one it could not hand in)."""
    import linesearch
    assert linesearch.SINK_COUNTS >= samelines.Behind.DEPTH + 3


# --- the web app: the Advanced form's field ---

def test_form_field_round_trip(tmp_path, monkeypatch):
    """The field of the Advanced form: in the schema with the page's words (topic "lines"), also on the
    public site; a request keeps its value through the queue ("search again", the form's edit) into
    run.json; a value outside 0 or 2 to 20 is refused for everyone, with the catalogue's text."""
    pytest.importorskip("httpx2")
    import time
    from fastapi.testclient import TestClient
    import messages
    import web
    from jobs import Jobs, Scheduler
    from settings import Limits
    public = Limits.load(public=True)
    for limits in (None, public):
        field = {f["name"]: f for f in web.schema(limits)}["same_line_square"]
        assert (field["type"], field["default"], field["topic"], field["unit"]) == ("number", 0, "lines", "m")
        assert field["label"] == messages.text("field.same_line_square.label") and "0: off" in field["help"]
        assert not field["optional"] and (field["min"], field["max"]) == (None, None)
    point = {"lat": 50.1, "lon": 19.7}
    for limits in (None, public):
        for value in (0, 2, 5, 20, "5"):
            web.checked_request({"params": {**point, "same_line_square": value}}, limits)
        for value in (1, 1.9, 21, -5, 1e9, "x"):
            with pytest.raises(ValueError) as error:
                web.checked_request({"params": {**point, "same_line_square": value}}, limits)
            if value != "x":
                assert "One line per pair of anchor squares is 0 (off) or 2 to 20 m." in str(web.error_detail(error.value))
    # the page's request, kept by the queue and given back for "search again" and the form's edit
    token, local = "test-token", "http://127.0.0.1:8765"
    app = web.create_app(str(tmp_path), token=token, start_scheduler=False)
    headers = {"x-findaline-token": token}
    with TestClient(app, base_url=local) as client:
        assert "same_line_square" in {f["name"] for f in client.get("/api/schema").json()["fields"]}
        request = {"params": {**point, "radius": 300, "same_line_square": 5}}
        job = client.post("/api/jobs", json=request, headers=headers).json()["id"]
        assert client.get(f"/api/jobs/{job}").json()["request"]["params"]["same_line_square"] == 5
        answer = client.post("/api/jobs", json={"params": {**point, "same_line_square": 1}}, headers=headers)
        assert answer.status_code == 400 and "0 (off) or 2 to 20 m" in answer.text
        jobs = Jobs(str(tmp_path))
        jobs.set(job, "failed", error="interrupted")
        again = client.post(f"/api/jobs/{job}/again", headers=headers).json()["id"]
        assert json.loads(jobs.get(again)["request"])["params"]["same_line_square"] == 5
        for waiting in (job, again):
            jobs.set(waiting, "cancelled")
    # a job through the worker: the run knows the option, the side and the lines found
    for key, value in {"HTTP_PROXY": "http://127.0.0.1:9", "HTTPS_PROXY": "http://127.0.0.1:9", "NO_PROXY": ""}.items():
        monkeypatch.setenv(key, value)
    params = {"elevation_file": os.path.join(DATA, "zabi_kon_nmt.tif"), "northing": 254608, "easting": 553966,
              "radius": 150, "water": "off", "fill_gaps": "off", "name": "Clip", "ortho": "never",
              "same_line_square": 5}
    job = jobs.add({"params": params, "geometry": None}, "clip")
    scheduler = Scheduler(jobs)
    scheduler.start()
    try:
        deadline = time.time() + 300
        while jobs.get(job)["status"] not in ("done", "failed") and time.time() < deadline:
            time.sleep(0.5)
    finally:
        scheduler.stop()
    result = jobs.get(job)
    assert result["status"] == "done", result["error"]
    meta = json.loads(_read(str(tmp_path / "runs" / result["run_id"]), "run.json"))
    assert meta["params"]["same_line_square"] == 5 and meta["params"]["same_line_side"] == 5
    assert meta["summary"]["found"] > 2 * meta["summary"]["lines"] > 0
    assert any("Square rule:" in str(e["data"]) for e in jobs.events(0, job) if e["kind"] == "info")


# --- the page: the lines found, and what a line stands for ---

PAGE_SCRIPT = """
run({
  loaded(next) { wait(() => model() && rows().length, () => {
    result.summary = text(".r-summary-count");
    result.foundLine = text(".r-found-line");
    result.found = [model().data.found, model().data.square, ($(".r-found") || {title: null}).title];
    result.sum = Array.from({length: model().total}, (_, k) => model().lineAt(k)).reduce((n, l) => n + (l.stands_for || 0), 0);
    result.n = model().count;
    // the tight mark: on every row under 1 m and on no other; the first row is the line made tight (TIGHT_LINE)
    result.marks = rows().every((r, k) => !!r.querySelector(".r-tight") === (model().rows[k].line.clr < 1));
    result.first = [!!rows()[0].querySelector(".r-tight"), rows()[0].querySelector(".r-clr").textContent];
    result.key = text(".r-tight-key");
    rows()[0].click();
    wait(() => $(".r-kv") && $(".r-card .fal-profile-title"), () => {
      result.facts = $$(".r-kv dt").map((dt) => [dt.textContent, dt.nextElementSibling.textContent]);
      result.stands = model().selected.line.stands_for;
      result.tightLine = text(".r-tight-line");
      result.card = text(".r-card");  // the profile's title: the line's clearance as the rows write it
      next();
    });
  }); },
  why(next) {
    const link = $(".r-why-link");
    if (!link) { result.why = null; return next(); }
    link.click();
    wait(() => $(".r-why"), () => {
      result.why = {text: text(".r-why-text"), rows: $$(".r-why-row").map((r) => r.textContent),
                    bar: !!$(".r-why-bar")};
      const counts = model().needCounts();
      if (!counts) { result.counts = null; return next(); }  // without the zone and A-frames: the first sentence only
      const k = counts.indexOf(Math.max(...counts));
      result.counts = [counts, k];
      $$(".r-why-row input")[k].click();
      // the page drawn again after the model changed: its count of hidden lines and "Clear all"
      wait(() => model().shown.lines < result.n && text(".r-summary-count").includes("hidden") && button("Clear all"), () => {
        result.hidden = [result.n - model().shown.lines, text(".r-summary-count"), $$(".r-why-row input").map((i) => i.checked)];
        button("Clear all").click();
        wait(() => model().shown.lines === result.n && !text(".r-summary-count").includes("hidden"), () => {
          result.cleared = $$(".r-why-row input").map((i) => i.checked);
          next();
        });
      });
    });
  },
  noTight(next) {
    model().setFilters({...model().filters, clrMin: 1});
    later(() => { result.keyAfter = [!!$(".r-tight-key"), $$(".r-rows .r-tight").length]; next(); });
  },
});
"""

# The first line of the run made tight (0.99 m) and the highest on average, so its spot is the list's first row (the
# store's columns: test_web.store_with)
TIGHT_LINE = {"clr": 0.99, "hmean": 10000}


def _spaced(n: int) -> str:
    """A count as the page writes it: a no-break space as the thousands separator."""
    return f"{n:,}".replace(",", " ")


@pytest.mark.skipif(not os.path.exists(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"),
                    reason="needs Microsoft Edge")
def test_page_says_found_and_what_a_line_stands_for(tmp_path, monkeypatch):
    """The result page of a run made with the option (here with the no-fall zone and A-frames): the head's counts
    with a no-break space as the thousands separator, a second line "1 234 found. Why so many?" (with what that
    means as its title) whose box says what the found lines are and how many of the run's lines need each class of
    rigging (adding up to its lines; a cleared "Show" hides that class like a filter, "Clear all" shows it again);
    a line's details how many found lines it stands for. The tight mark on every row under 1 m and on no other,
    its key above the list only while a row is tight, its words with the A-frames, and without them on a run
    without A-frames, the profile card's clearance rounded down as the rows'. A run without the option shows no
    second line and no box; one made with it without the no-fall zone and A-frames only the box's first sentence."""
    import test_web as tw
    monkeypatch.delenv("ESRI_API_KEY", raising=False)
    monkeypatch.setattr("settings.SECRETS_DIR", str(tmp_path / "no-secrets"))
    results = {}
    for name, extra in (("on", ("--same-line-square", "5", "--end-zone", "5", "--anchor-lift", "2")), ("off", ())):
        run_id = tw._clip_run(tmp_path, monkeypatch, "--name", name, *extra)
        folder = tmp_path / "runs" / run_id
        page = tw._map_page(folder, "square_test", tw.MAP_HELPERS + PAGE_SCRIPT, before_data=tw.INTROS_SEEN,
                            first=TIGHT_LINE)
        r = tw._result_in(tw._edge_page(tmp_path, f"runs/{run_id}/{page}", size="1280,800", profile=f"edge-{name}"))
        assert "timeout" not in r and r["at"] == "end" and "error" not in r, r
        results[name] = (r, json.loads(_read(str(folder), "run.json"))["summary"])
    # the run without the option, its head given a count of found lines: a run made with the square rule without
    # the no-fall zone and A-frames (no new search)
    page = tw._map_page(folder, "plain_test", tw.MAP_HELPERS + PAGE_SCRIPT, before_data=tw.INTROS_SEEN,
                        head={"found": 12345, "square": 5}, first=TIGHT_LINE)
    plain = tw._result_in(tw._edge_page(tmp_path, f"runs/{run_id}/{page}", size="1280,800", profile="edge-plain"))
    assert "timeout" not in plain and plain["at"] == "end" and "error" not in plain, plain
    assert plain["foundLine"] == f"{_spaced(12345)} found. Why so many?" and plain["counts"] is None, plain
    assert plain["why"] == {"text": f"Each line stands for the found lines a few metres from it: {_spaced(12345)} in all.",
                            "rows": [], "bar": False}, plain
    r, summary = results["on"]
    found, n = summary["found"], summary["lines"]
    assert found > 2 * n and r["sum"] == found and r["found"][:2] == [found, 5] and r["n"] == n, r
    assert f"{_spaced(n)} lines" in r["summary"] and "found" not in r["summary"] and found >= 1000, r
    assert r["foundLine"] == f"{_spaced(found)} found. Why so many?" and "5 m anchor squares" in r["found"][2], r
    assert r["why"]["text"] == (f"Each line stands for the found lines a few metres from it: {_spaced(found)} in all. "
                                f"Of all {_spaced(n)} lines of the result:"), r
    counts, k = r["counts"]
    assert sum(counts) == n and r["hidden"][0] == counts[k] > 0, r
    assert f"{_spaced(counts[k])} hidden by filters" in r["hidden"][1] and r["hidden"][2] == [j != k for j in range(3)], r
    assert r["cleared"] == [True] * 3 and len(r["why"]["rows"]) == 3, r
    assert r["why"]["rows"][2].startswith(f"{_spaced(counts[2])} need") and r["why"]["rows"][2].endswith("A-framesShow"), r
    stands = dict(r["facts"])["Stands for"]
    assert stands == (f"{_spaced(r['stands'])} found lines between the same two anchor squares" if r["stands"] > 1 else
                      "this line only: no other was found between its two anchor squares"), r
    assert r["marks"] and r["first"] == [True, "0.9 m"] and r["keyAfter"] == [False, 0], r
    assert r["key"] == "Tight: under 1 m clear at the tightest point, with the 2 m A-frames up.", r
    assert r["tightLine"] == "Tight: 0.9 m clear at its tightest point, with the 2 m A-frames up.", r
    assert "min. clearance 0.9 m" in r["card"] and "min. clearance 1.0 m" not in r["card"], r
    r, summary = results["off"]
    assert "found" not in summary and "found" not in r["summary"] and r["found"] == [None, None, None], r
    assert r["summary"].endswith(f"{_spaced(summary['lines'])} lines") and r["sum"] == 0 and r["stands"] is None, r
    assert "Stands for" not in dict(r["facts"]) and r["foundLine"] == "" and r["why"] is None, r
    assert r["marks"] and r["first"] == [True, "0.9 m"] and r["keyAfter"] == [False, 0], r
    assert r["key"] == "Tight: under 1 m clear at the tightest point." and r["tightLine"] == (
        "Tight: 0.9 m clear at its tightest point."), r
