"""
The square rule (--same-line-square, off by default): of all valid lines between the same two anchor
squares one is kept, while the pair search runs.

The ground is cut into squares, a lattice with a corner at (0, 0) of the grid's CRS, so the same squares
for every tile, grid and area. Their side is the option's value in metres on data of 1 m or finer and
that many pixels on coarser data (side(): 5 gives 5 m at 1 m and 10 m at 2 m; a square of fixed metres
would hold too few pixels of a coarse grid to join anything). A line's key is the pair of its anchors'
squares without order.

BestPerSquarePair is the sink of step 3 (linesearch.find_valid_lines(sink=); search._pair_search puts it
behind Behind, on a thread of its own, so it reduces a part while the next pairs are searched): it
takes the evaluated parts and keeps per key the first line of a fixed order (the module's ORDER below),
with the number of found lines the key had (COLUMN, "stands_for": the kept line among them). The
dropped lines are never held beyond their own part. "The first of a key" and "the sum of a key" are
commutative and associative, so the parts, the tiles and the threads may come in any order and give the
same lines; reduce_table does the same on a tiled search's join, where a key may hold a line of each of
two tiles (a line belongs to the tile of its first anchor, its key to neither).

The order of the lines of a key: a line that needs neither the no-fall zone nor A-frames (lift_no_zone
0), then one that needs no A-frames (lift_needed 0), then the highest mean height above the terrain, then
the longest, then the anchors' coordinates (the first anchor's x, y, then the second's; the first anchor
is the one with the smaller x, then y, as mapping.first_anchor). Without the no-fall zone and A-frames
the first two steps do not exist. No two lines share both anchors, so the order is total.

Plain numpy, and no numba in this module or in the ones it imports: that is a rule, not a habit. Behind
runs a sink on a thread of its own, beside the kernels of the search's thread (search._pair_search: the
reducer and each part's end values, helpers.lift_values), and nothing on that thread may start a numba
kernel (Behind's docstring; tests/test_same_lines.py holds the tests).
"""

import queue
import threading
from typing import Callable, Dict, Optional

import numpy as np

import helpers as sh

COLUMN = "stands_for"      # the kept lines' column (int64): the found lines of the line's pair of squares
MERGE_ROWS = 1 << 20       # reduced parts are merged into the kept lines once this many rows wait (or as many
                           # as the kept lines, if more): each merge sorts the kept lines once
CHECK_ROWS = 1 << 16       # with a check: the rows that wait (or an eighth of the kept lines, if more) before
                           # the check is asked whether the rows held would be refused (then merged at once)
_KEYS = ("_ka", "_kb", "_xa", "_ya", "_xb", "_yb")  # the helper columns of a part and of the kept lines


class Behind:
    """A sink of linesearch.find_valid_lines that runs another sink on one thread of its own (named THREAD),
    behind a queue of DEPTH parts. The sink gets the parts in the order they were handed in, each once, so it
    sees what it would see when called directly: the same merges, the same check at the same part. With the
    queue full the caller waits, so at most DEPTH + 2 parts exist beyond the sink's own rows (the queue's,
    one in the sink's hands, one in the caller's). The kernels release the GIL in their parallel regions, so
    the sink's numpy runs while the search's thread finds the next pairs. A part belongs to the sink from
    the moment it is handed in (the reducer changes it in place, later): the caller neither reads nor writes
    it afterwards, nor an array one of its columns shares memory with.

    **Nothing behind the queue may start a numba kernel, parallel or not; the thread wraps the square rule's
    reducer and its end values only, never a sink handed in by a caller.** numba's workqueue layer ends the
    process when two threads start parallel regions at once, and a serial kernel holds the GIL for its whole
    run, which stalls the search's thread.

    A sink that raises (the reducer's check stopping the search) is noticed by the caller at the next part
    or at close(): the sink's error is raised there, on the caller's thread, at the latest by the part
    DEPTH + 2 after the refused one. The parts handed in after the refused one never reach the sink.
    - __call__(part): hands a part in; raises the sink's error instead if it has failed (again at every
      later call: a part is never handed to a thread that is gone).
    - close(), after the last part: waits until the sink has had every part, ends the thread and raises the
      sink's error if there is one.
    - stop(), in the caller's `finally`: the same wait, the thread ended, nothing raised. Harmless after
      close() and when repeated. It lets the sink finish what was handed in: an error of the caller's own
      waits for up to DEPTH + 1 more parts, and a sink that never returns makes stop() wait for ever. When
      the sink refuses one of those parts, the search raises that refusal in place of its own error, which
      becomes the refusal's cause (linesearch._sink_lines: the answer of the sink called directly).
    `error` and `failed` (the number, from 1, of the part the sink refused) are None until the thread has
    ended: the thread keeps them to itself (`_outcome`) and stop() takes them over after the join, so the two
    threads share only the queue and the flag `refused` (a threading.Event), which the caller looks at before
    handing in a part."""
    DEPTH = 2
    THREAD = "square-rule"

    def __init__(self, sink: Callable[[sh.LineTable], None]):
        self.sink = sink
        self.parts: queue.Queue = queue.Queue(maxsize=self.DEPTH)
        self.refused = threading.Event()  # set by the thread when its sink has raised
        self.given = 0                    # the parts handed in: the number of the last one
        self.error: Optional[BaseException] = None
        self.failed: Optional[int] = None
        self._outcome: Optional[tuple] = None  # the thread's own (error, number): read after the join only
        self._ending = False              # the end mark is in the queue: no part may follow it
        self.thread: Optional[threading.Thread] = threading.Thread(target=self._run, name=self.THREAD,
                                                                   daemon=True)
        self.thread.start()

    def _run(self):
        while True:
            item = self.parts.get()
            if item is None:
                return
            if self._outcome is None:
                try:
                    self.sink(item[1])
                except BaseException as error:  # noqa: BLE001 - raised again on the caller's thread
                    self._outcome = (error, item[0])
                    self.refused.set()
            del item  # not held while waiting for the next part

    def __call__(self, part: sh.LineTable):
        if self.refused.is_set() or self._ending:
            self.close()
            raise RuntimeError("samelines.Behind: a part handed in after close() or stop()")
        self.given += 1
        self.parts.put((self.given, part))

    def stop(self):
        if self.thread is None:
            return
        if not self._ending:
            self.parts.put(None)  # waits while the queue is full: the thread takes parts until this mark
            self._ending = True
        self.thread.join()
        self.thread = None
        if self._outcome is not None:
            self.error, self.failed = self._outcome

    def close(self):
        self.stop()
        if self.error is not None:
            raise self.error


def side(square: float, resolution: float) -> float:
    """The side of the squares in metres: `square` metres on data of 1 m or finer, `square` pixels on
    coarser data (the option's "5 pixels wide, at least 5 m")."""
    return float(square) * max(1.0, float(resolution))


def square_keys(xa: np.ndarray, ya: np.ndarray, xb: np.ndarray, yb: np.ndarray, side: float):
    """The two halves of a line's key from its ends in the grid's CRS: the squares of both ends, the
    smaller (square x, then square y) first; each square as one int64."""
    s = float(side)
    cxa, cya = np.floor(xa / s).astype(np.int64), np.floor(ya / s).astype(np.int64)
    cxb, cyb = np.floor(xb / s).astype(np.int64), np.floor(yb / s).astype(np.int64)
    first = (cxa < cxb) | ((cxa == cxb) & (cya <= cyb))
    one, two = (cxa << 32) + cya, (cxb << 32) + cyb
    return np.where(first, one, two), np.where(first, two, one)


def _keyed(table: sh.LineTable, x1: np.ndarray, y1: np.ndarray, x2: np.ndarray, y2: np.ndarray, side: float):
    """Give the table its helper columns (_KEYS) from the coordinates of its lines' anchors: the key's
    halves and the anchors in the order first, second (mapping.first_anchor's)."""
    first = (x1 < x2) | ((x1 == x2) & (y1 <= y2))
    xa, ya = np.where(first, x1, x2), np.where(first, y1, y2)
    xb, yb = np.where(first, x2, x1), np.where(first, y2, y1)
    ka, kb = square_keys(xa, ya, xb, yb, side)
    table.columns.update(_ka=ka, _kb=kb, _xa=xa, _ya=ya, _xb=xb, _yb=yb)


def _reduce(table: sh.LineTable) -> sh.LineTable:
    """One row per key of a table with the helper columns and COLUMN (in place; returns it): the first
    by the module's order, its COLUMN the sum of the key's; the rows left in the order of the keys."""
    c = table.columns
    ranks = [c["_yb"], c["_xb"], c["_ya"], c["_xa"], -c["length"], -c["height_mean"]]
    if sh.END_VALUES[0] in c:  # with the no-fall zone or A-frames: the least rigging first
        needed, no_zone = (c[name] for name in sh.END_VALUES)
        ranks.append(np.where(no_zone == 0, 0, np.where(needed == 0, 1, 2)).astype(np.int8))
    index = np.lexsort(tuple(ranks) + (c["_kb"], c["_ka"]))
    del ranks
    ka, kb = c["_ka"][index], c["_kb"][index]
    new = np.ones(len(index), dtype=bool)
    new[1:] = (ka[1:] != ka[:-1]) | (kb[1:] != kb[:-1])
    del ka, kb
    starts = np.flatnonzero(new)
    count = np.add.reduceat(c[COLUMN][index], starts) if len(index) else c[COLUMN]
    table.reorder(index[starts])
    table.columns[COLUMN] = count
    return table


class BestPerSquarePair:
    """The reducer: call it with every evaluated part (a sink of linesearch.find_valid_lines), then
    table(). grid: the grid of the parts' pixels ("a1", "a2"). core (left, bottom, right, top): only the
    lines whose first anchor lies in it (a tile's own lines: search.line_coordinates' test). check: a
    callable given a number of lines that raises when the search may not hold that many
    (search._early_check); it is called with the kept lines after a merge, which only grow, so a search
    it stops would be refused at its end too. To bound the rows held between two merges it is also
    asked, without stopping, about the kept and the waiting rows together once CHECK_ROWS wait: a yes
    merges them at once."""

    def __init__(self, side: float, grid, core: Optional[tuple] = None,
                 check: Optional[Callable[[int], None]] = None):
        self.side, self.grid, self.core, self.check = float(side), grid, core, check
        self.found = 0            # the lines handed in (within core)
        self.kept: Optional[sh.LineTable] = None
        self.waiting, self.rows_waiting = [], 0
        self.peak_rows = 0        # the most rows held at once (kept and waiting)

    def __call__(self, part: sh.LineTable):
        if not len(part):
            return
        c = part.columns
        x1, y1 = self.grid.pixel_to_xy(c["a1"][:, 0], c["a1"][:, 1])
        x2, y2 = self.grid.pixel_to_xy(c["a2"][:, 0], c["a2"][:, 1])
        _keyed(part, x1, y1, x2, y2, self.side)
        del x1, y1, x2, y2
        if self.core is not None:
            left, bottom, right, top = self.core
            xa, ya = c["_xa"], c["_ya"]
            inside = (left <= xa) & (xa < right) & (bottom <= ya) & (ya < top)
            if not inside.all():
                part.reorder(inside)
                if not len(part):
                    return
        self.found += len(part)
        part.columns[COLUMN] = np.ones(len(part), dtype=np.int64)
        self.waiting.append(_reduce(part))
        self.rows_waiting += len(part)
        kept = len(self.kept) if self.kept is not None else 0
        self.peak_rows = max(self.peak_rows, kept + self.rows_waiting)
        if self.rows_waiting >= max(MERGE_ROWS, kept) or (
                self.check is not None and self.rows_waiting >= max(CHECK_ROWS, kept // 8)
                and self._refused(kept + self.rows_waiting)):
            self._merge()
            if self.check is not None:
                self.check(len(self.kept))

    def _refused(self, rows: int) -> bool:
        try:
            self.check(rows)
        except Exception:
            return True
        return False

    def _merge(self):
        tables = ([self.kept] if self.kept is not None else []) + self.waiting
        self.waiting, self.rows_waiting = [], 0
        if tables:
            self.kept = tables[0] if len(tables) == 1 else _reduce(sh.LineTable.join(tables))

    def table(self) -> sh.LineTable:
        """The kept lines, one per key, in the order of the keys (the same for every order of the parts),
        with COLUMN; an empty table when no line came. The reducer is empty afterwards."""
        self._merge()
        if self.kept is None:
            table = sh.LineTable.empty()
            table.columns[COLUMN] = np.zeros(0, dtype=np.int64)
            return table
        table, self.kept = self.kept, None
        for name in _KEYS:
            table.columns.pop(name)
        return table

    def counts(self) -> Dict[str, int]:
        """found (the lines handed in), kept (the keys so far), peak_rows (the most rows held at once)."""
        self._merge()
        return {"found": self.found, "kept": len(self.kept) if self.kept is not None else 0,
                "peak_rows": self.peak_rows}


def reduce_table(table: sh.LineTable, side: float) -> sh.LineTable:
    """One line per key of a table of kept lines with coordinates ("a1_xy", "a2_xy": after
    mapping.coordify) and COLUMN, in place: the join of a tiled search's tiles. The lines left stand as
    one grid's: in the order of the keys, then the longest first (a stable sort, as the pair search's)."""
    if not len(table):
        return table
    c = table.columns
    a1, a2 = c["a1_xy"], c["a2_xy"]
    _keyed(table, a1[:, 0], a1[:, 1], a2[:, 0], a2[:, 1], side)
    del a1, a2
    _reduce(table)
    for name in _KEYS:
        c.pop(name)
    return table.reorder(np.argsort(-c["length"], kind="stable"))
