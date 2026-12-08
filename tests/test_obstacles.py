"""The obstacle surface (obstacles.py): rock faces are no obstacles, trees and buildings stay.

The grids are made as the services make theirs from a fine surface (0.1 m): the terrain
model is the ground at each pixel's centre, the surface model the highest point of the pixel.
The rows are all alike, so a line along a row sees one profile.
"""

import os
import sys
import threading
from concurrent.futures import Future

import numpy as np
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import helpers as sh  # noqa: E402
import obstacles  # noqa: E402

FINE = 10  # fine samples per pixel of 1 m
ROWS = 7


def rasterize(ground, surface, width):
    """Terrain and surface model of `width` pixels of 1 m from functions of x (metres): the
    ground at the pixel's centre, the highest fine sample of the pixel's surface."""
    x = (np.arange(width * FINE) + 0.5) / FINE
    centres = np.arange(width) + 0.5
    dtm = np.tile(ground(centres).astype(np.float32), (ROWS, 1))
    dsm = np.tile(surface(x).reshape(width, FINE).max(axis=1).astype(np.float32), (ROWS, 1))
    return dtm, dsm


def canyon(x):
    """Plateaus at 100 m, a floor at 50 m between walls that stand inside pixels 20 and 69."""
    return np.where((x >= 20.35) & (x < 69.65), 50.0, 100.0)


def test_wall_inside_a_pixel_is_no_obstacle():
    dtm, dsm = rasterize(canyon, canyon, 90)
    assert dsm[0, 20] - dtm[0, 20] == 50  # the rim stands in the pixel of the floor
    assert dsm[0, 69] - dtm[0, 69] == 50
    surface = obstacles.obstacle_surface(dtm, dsm, 1.0)
    np.testing.assert_array_equal(surface, dtm)  # bare rock: the terrain everywhere


def test_line_from_the_rim():
    """The first pixel of a line from a wall: over the raw surface model the line is marked,
    over the obstacle surface it is as clear as over the terrain, and a tree in the middle
    still marks it."""
    dtm, dsm = rasterize(canyon, canyon, 90)
    a1, a2 = np.array([3, 19]), np.array([3, 70])
    raw = sh.evaluate_line(a1, a2, dtm, 1.0, dsm)
    clearance, clearance_nmpt = raw[3], raw[4]
    assert clearance > 40 and clearance_nmpt < 0  # 100 - 6.15 - 100 at the rim
    rule = sh.evaluate_line(a1, a2, dtm, 1.0, obstacles.obstacle_surface(dtm, dsm, 1.0))
    assert rule[4] == rule[3] == clearance

    tree = lambda x: canyon(x) + np.where((x >= 43) & (x < 46), 45.0, 0.0)  # noqa: E731
    dtm, dsm = rasterize(canyon, tree, 90)
    rule = sh.evaluate_line(a1, a2, dtm, 1.0, obstacles.obstacle_surface(dtm, dsm, 1.0))
    assert rule[3] == clearance and rule[4] < 0  # 95 m over a limit of 90.25 m


def test_trees_and_buildings_stay():
    slope = np.tan(np.radians(40))

    def ground(x):
        return np.where(x < 20.35, 100.0,  # a plateau with its rim inside pixel 20
                        np.where(x < 50, 50.0,  # flat ground
                                 50.0 + slope * (x - 50)))  # a slope of 40 degrees

    def things(x):
        return np.select([(x >= 15) & (x < 18),  # a tree of 15 m on the plateau near the rim
                          (x >= 30) & (x < 34),  # a tree of 15 m on flat ground
                          (x >= 38) & (x < 44),  # a building of 8 m
                          (x >= 46) & (x < 48),  # a shrub of 0.8 m: below MIN_HEIGHT
                          (x >= 60) & (x < 64)],  # a tree of 12 m on the slope
                         [15.0, 15.0, 8.0, 0.8, 12.0], 0.0)

    dtm, dsm = rasterize(ground, lambda x: ground(x) + things(x), 80)
    surface = obstacles.obstacle_surface(dtm, dsm, 1.0)[0]
    kept = surface > dtm[0]
    assert kept[[15, 16, 17, 30, 31, 32, 33, 38, 43, 60, 61, 62, 63]].all()
    np.testing.assert_array_equal(surface[kept], dsm[0][kept])  # an obstacle keeps its full height
    assert not kept[[19, 20, 21, 46, 47]].any()  # the rim and the shrub
    assert kept.sum() == 13 + 4  # the building's middle pixels too (39-42)


def test_overhang_needs_two_pixels():
    """A lip reaching 0.85 m beyond the foot of the wall: the ground filter keeps the floor
    under it, the surface model the lip. The envelope of 3 x 3 pixels does not reach the
    plateau from there; that of 5 x 5 (RADIUS) does, and so does a band of 3 pixels around
    terrain steeper than 70 degrees."""
    ground = lambda x: np.where(x < 20.35, 100.0, 50.0)  # noqa: E731
    lip = lambda x: np.where(x < 21.2, 100.0, 50.0)  # noqa: E731
    dtm, dsm = rasterize(ground, lip, 40)
    assert dsm[0, 21] == 100 and dtm[0, 21] == 50
    assert obstacles.obstacle_surface(dtm, dsm, 1.0, radius=1)[0, 21] == 100
    assert obstacles.obstacle_surface(dtm, dsm, 1.0, radius=1, wall=(70, 3))[0, 21] == 50
    assert obstacles.RADIUS == 2 and obstacles.obstacle_surface(dtm, dsm, 1.0)[0, 21] == 50


def test_bare_pixels():
    """A sea cliff whose foot the terrain model lacks: filled with the sea's 0 m, while the
    surface model holds the face over two pixels of "sea". Filled water is bare: never an obstacle."""
    ground = lambda x: np.where(x < 20.0, 60.0, 0.0)  # noqa: E731
    face = lambda x: np.where(x < 23.0, 60.0, 0.0)  # noqa: E731
    dtm, dsm = rasterize(ground, face, 40)
    filled = np.zeros(dtm.shape, dtype=bool)
    filled[:, 20:] = True
    assert (obstacles.obstacle_surface(dtm, dsm, 1.0)[:, 22] == 60).all()  # 3 pixels: beyond the envelope
    surface = obstacles.obstacle_surface(dtm, dsm, 1.0, bare=filled)
    assert (surface[:, 20:] == 0).all() and (surface[:, :20] == 60).all()


def test_rule_and_reach():
    assert obstacles.RULE == {"radius": obstacles.RADIUS, "min_height": obstacles.MIN_HEIGHT}
    assert obstacles.reach() == 2 and obstacles.reach(1, (70, 3)) == 4


def test_cut_block_top_stays_an_obstacle():
    """The limit of these rules: a block whose top the ground filter cut 3 m lower is rock,
    but the surface model stands above every terrain around it (tools/obstacle_study.py
    counts how often this happens)."""
    ground = lambda x: np.where((x >= 30.35) & (x < 36.35), 60.0, 50.0)  # noqa: E731
    block = lambda x: np.where((x >= 30.35) & (x < 36.35), 63.0, 50.0)  # noqa: E731
    dtm, dsm = rasterize(ground, block, 60)
    for wall in (None, (70, 3)):
        assert (obstacles.obstacle_surface(dtm, dsm, 1.0, wall=wall)[0, 31:36] == 63).all()


def test_no_data():
    dtm, dsm = rasterize(canyon, lambda x: canyon(x) + np.where((x >= 43) & (x < 46), 45.0, 0.0), 90)
    dsm[:, 50:55] = np.nan
    dtm[:, 42] = np.nan  # a pixel without terrain neither hides nor marks the trees next to it
    surface = obstacles.obstacle_surface(dtm, dsm, 1.0)
    assert np.isnan(surface[:, 50:55]).all()  # not measured there, as before
    assert (surface[:, 43:46] == 95).all() and np.isnan(surface[:, 42]).all()


def test_blocks_give_one_pass():
    """Blocks of rows with their halo give what one pass over the whole grid gives."""
    rng = np.random.default_rng(7)
    dtm = np.cumsum(np.cumsum(rng.normal(0, 1, (61, 47)), axis=0), axis=1).astype(np.float32)
    dsm = dtm + np.where(rng.random(dtm.shape) < 0.2, rng.uniform(0, 20, dtm.shape), 0).astype(np.float32)
    dsm[rng.random(dtm.shape) < 0.05] = np.nan
    bare = rng.random(dtm.shape) < 0.1
    for radius, wall in ((1, None), (2, (60, 3)), (1, (45, 5))):
        whole = obstacles.obstacle_surface(dtm, dsm, 2.0, radius=radius, wall=wall, bare=bare, block_rows=1000)
        for rows in (1, 3, 8):
            parts = obstacles.obstacle_surface(dtm, dsm, 2.0, radius=radius, wall=wall, bare=bare, block_rows=rows)
            np.testing.assert_array_equal(parts, whole)


def _rough(seed, shape=(83, 47)):
    """Rough terrain with walls, trees and buildings on it, holes in both models and bare pixels."""
    rng = np.random.default_rng(seed)
    dtm = np.cumsum(np.cumsum(rng.normal(0, 1, shape), axis=0), axis=1).astype(np.float32)
    dtm[:, 20:] += np.float32(40)  # a wall across every block
    dsm = dtm + np.where(rng.random(shape) < 0.2, rng.uniform(0, 20, shape), 0).astype(np.float32)
    dsm[rng.random(shape) < 0.05] = np.nan
    dtm[rng.random(shape) < 0.02] = np.nan
    bare = rng.random(shape) < 0.1
    return dtm, dsm, bare


def test_obstacle_surface_the_same_on_threads(monkeypatch):
    """Blocks side by side on threads give the arrays of one thread and of one pass over the
    whole grid: with a wall, bare pixels, holes, and blocks smaller (rows 3 against halos of 3,
    5 and 7 rows) and larger than the halo, so every block boundary lies inside another block's halo."""
    dtm, dsm, bare = _rough(11)
    names = set()
    block = obstacles._block

    def recording(*args):
        names.add(threading.current_thread().name)
        return block(*args)

    monkeypatch.setattr(obstacles, "_block", recording)
    for radius, wall in ((2, None), (1, (60, 3)), (2, (45, 5))):
        for b in (None, bare):
            whole = obstacles.obstacle_surface(dtm, dsm, 2.0, radius=radius, wall=wall, bare=b, block_rows=1000)
            for rows in (3, 8, 20):
                one = obstacles.obstacle_surface(dtm, dsm, 2.0, radius=radius, wall=wall, bare=b, block_rows=rows)
                np.testing.assert_array_equal(one, whole)
                for threads in (3, 7):
                    names.clear()
                    side = obstacles.obstacle_surface(dtm, dsm, 2.0, radius=radius, wall=wall, bare=b,
                                                      block_rows=rows, threads=threads)
                    np.testing.assert_array_equal(side, whole)
                    assert names and all(n.startswith("obstacles") for n in names)  # every block on the pool


def test_obstacle_surface_on_threads_into_memory_maps(tmp_path):
    """As search.prepare_data calls it: memory-mapped inputs, out a memory-mapped .npy."""
    dtm, dsm, bare = _rough(12, (70, 31))
    paths = {name: str(tmp_path / f"{name}.npy") for name in ("dtm", "dsm", "bare", "one", "side")}
    np.save(paths["dtm"], dtm)
    np.save(paths["dsm"], dsm)
    np.save(paths["bare"], bare)
    z, s, b = (np.load(paths[name], mmap_mode="r") for name in ("dtm", "dsm", "bare"))
    for name, threads in (("one", 1), ("side", 4)):
        out = np.lib.format.open_memmap(paths[name], mode="w+", dtype=np.float32, shape=dtm.shape)
        obstacles.obstacle_surface(z, s, 1.0, out, bare=b, block_rows=6, threads=threads)
        out.flush()
        del out
    del z, s, b
    np.testing.assert_array_equal(np.load(paths["side"]), np.load(paths["one"]))
    np.testing.assert_array_equal(np.load(paths["one"]), obstacles.obstacle_surface(dtm, dsm, 1.0, bare=bare))


def test_obstacle_surface_one_thread_makes_no_pool(monkeypatch):
    """threads 1, or a grid of one block, is the plain loop: no pool is made."""
    dtm, dsm, bare = _rough(13, (40, 20))

    def no_pool(*args, **kwargs):
        raise AssertionError("a pool was made")

    monkeypatch.setattr(obstacles, "ThreadPoolExecutor", no_pool)
    expected = obstacles.obstacle_surface(dtm, dsm, 1.0, bare=bare, block_rows=1000)
    np.testing.assert_array_equal(obstacles.obstacle_surface(dtm, dsm, 1.0, bare=bare, block_rows=7), expected)
    np.testing.assert_array_equal(obstacles.obstacle_surface(dtm, dsm, 1.0, bare=bare, block_rows=40, threads=7),
                                  expected)


def test_obstacle_surface_error_on_a_thread_is_raised(monkeypatch):
    """An error in a block on a worker thread reaches the caller: the lowest failing block's, and
    the blocks after the window of submitted ones are never computed."""
    rows = np.arange(80, dtype=np.float32)[:, None]
    dtm = np.repeat(rows, 6, axis=1)  # a block's first halo row tells its place
    dsm = dtm + np.float32(5)
    block = obstacles._block
    started = []

    def failing(z, *args):
        h0 = int(z[0, 0])
        started.append(h0)
        if threading.current_thread().name.startswith("obstacles") and h0 in fail:
            raise ValueError(f"block from row {h0}")
        return block(z, *args)

    monkeypatch.setattr(obstacles, "_block", failing)
    fail = {9, 17}  # the blocks of rows 12 and 20 (block_rows 4, halo 3)
    with pytest.raises(ValueError, match="block from row 9$"):
        obstacles.obstacle_surface(dtm, dsm, 1.0, block_rows=4, threads=3)
    fail, started[:] = {0}, []  # the first block fails: the pass stops after the blocks in flight
    with pytest.raises(ValueError, match="block from row 0$"):
        obstacles.obstacle_surface(dtm, dsm, 1.0, block_rows=4, threads=2)
    assert len(started) <= 3 < 20  # at most threads + 1 blocks submitted, of 20


class _LazyPool:
    """A stand-in for ThreadPoolExecutor without threads: a block runs when its result is asked or, if not
    cancelled, when the pool ends (as shutdown(wait=True) runs the queued ones), so a missing cancel shows."""

    made = []  # the pools of a test, to read how many blocks each had submitted when a result was first asked

    def __init__(self, *args, **kwargs):
        self.futures, self.before_first = [], None
        _LazyPool.made.append(self)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        for future in self.futures:
            if not future.done():
                future.result_now()

    def submit(self, fn, arg):
        pool = self

        class Lazy(Future):
            def result_now(self):
                if self.set_running_or_notify_cancel():
                    try:
                        self.set_result(fn(arg))
                    except BaseException as e:  # noqa: BLE001  (handed to the caller as a pool would)
                        self.set_exception(e)

            def result(self, timeout=None):
                if pool.before_first is None:
                    pool.before_first = len(pool.futures)
                if not self.done():
                    self.result_now()
                return super().result(timeout)

        self.futures.append(Lazy())
        return self.futures[-1]


def test_obstacle_surface_blocks_not_started_are_cancelled(monkeypatch):
    """At most threads + 1 blocks are submitted before the first is waited for; when a block fails, the blocks
    submitted and not started are cancelled: none is computed after it."""
    dtm = np.zeros((40, 6), dtype=np.float32)
    started = []

    def failing(z, *args):
        started.append(1)
        raise ValueError("the first block")

    monkeypatch.setattr(obstacles, "ThreadPoolExecutor", _LazyPool)
    monkeypatch.setattr(obstacles, "_block", failing)
    _LazyPool.made.clear()
    with pytest.raises(ValueError, match="the first block"):
        obstacles.obstacle_surface(dtm, dtm + np.float32(5), 1.0, block_rows=4, threads=3)
    assert started == [1]  # three more blocks were submitted
    assert [pool.before_first for pool in _LazyPool.made] == [4]  # of 10


def test_obstacle_surface_refuses_out_over_elevation_or_bare():
    """out over the terrain would be read as later blocks' halo after it was written: refused,
    at one thread too; out over bare too."""
    dtm, dsm, bare = _rough(15, (40, 20))
    for threads in (1, 3):
        z = dtm.copy()
        with pytest.raises(ValueError, match="elevation or bare"):
            obstacles.obstacle_surface(z, dsm, 1.0, z, block_rows=4, threads=threads)
        with pytest.raises(ValueError, match="elevation or bare"):
            obstacles.obstacle_surface(z, dsm, 1.0, z[::-1], block_rows=4, threads=threads)
        b = np.zeros(4 * dtm.size, dtype=bool)
        with pytest.raises(ValueError, match="elevation or bare"):
            obstacles.obstacle_surface(dtm, dsm, 1.0, b.view(np.float32).reshape(dtm.shape),
                                       bare=b[:dtm.size].reshape(dtm.shape), block_rows=4, threads=threads)


def test_obstacle_surface_into_its_own_surface():
    """out may be the surface itself, pixel for pixel (each pixel read before its own block writes
    it, by no other block): the same result at any thread count; a shifted overlap is refused."""
    dtm, dsm, bare = _rough(16, (40, 20))
    expected = obstacles.obstacle_surface(dtm, dsm, 1.0, bare=bare, block_rows=4)
    for threads in (1, 3, 7):
        s = dsm.copy()
        obstacles.obstacle_surface(dtm, s, 1.0, s, bare=bare, block_rows=4, threads=threads)
        np.testing.assert_array_equal(s, expected)
        buffer = np.vstack([dsm, dsm[:1]])
        with pytest.raises(ValueError, match="pixel for pixel"):
            obstacles.obstacle_surface(dtm, buffer[:-1], 1.0, buffer[1:], block_rows=4, threads=threads)


# (radius, wall) of the threads test, and for each a grid whose answer at the first row of a block
# needs every row of reach(radius, wall) above it
HALO_RULES = ((2, None), (1, (60, 3)), (2, (45, 5)))


def _cliff_row(radius, wall, p, height=48, width=9):
    """Flat or gently sloping ground and one row k that the answer at row p (a block's first row)
    reads from reach(radius, wall) rows away, so a block whose halo is one needed row short gives
    another answer there. No wall: a ridge row k = p - radius, the surface at p below the ridge
    (no obstacle) but above the ground. With wall (degrees, pixels): the ground falls gently (26.6
    degrees, under both walls) from row k = p - pixels, below it a cliff of 1000 m; row k is steep
    only by its central difference, which reads row k - 1 = p - reach. Near that wall the wide
    envelope (row k, the highest) applies at p, so the surface 0.5 m above row k is no obstacle;
    a block that cannot see row k - 1 finds no wall and takes the narrow envelope: an obstacle."""
    if wall is None:
        k = p - radius
        dtm = np.full((height, width), 50.0, dtype=np.float32)
        dtm[k] = 100.0
        dsm = dtm.copy()
        dsm[p] = 80.0
    else:
        k = p - wall[1]
        z = 500.0 - 0.5 * (np.arange(height) - k)  # 0.5 m a row of 1 m
        z[:k] = z[k] - 1000.0
        dtm = np.repeat(z[:, None], width, axis=1).astype(np.float32)
        dsm = dtm.copy()
        dsm[p] = dtm[k] + np.float32(0.5)
    return dtm, dsm


@pytest.mark.parametrize("radius, wall", HALO_RULES)
def test_obstacle_surface_reads_every_needed_halo_row(radius, wall, monkeypatch):
    """A cliff or ridge row exactly reach(radius, wall) rows above a block's first row: blocks on
    threads give one pass's answer, which there is the terrain (no obstacle); with a halo one
    needed row short (reach(radius, wall) - 1 + 1: the + 1 of obstacle_surface is a spare row, since
    reach already counts the slope's row) a block gives the surface there (an obstacle), so the
    test sees a block that reads too few rows."""
    p = 24
    dtm, dsm = _cliff_row(radius, wall, p)
    whole = obstacles.obstacle_surface(dtm, dsm, 1.0, radius=radius, wall=wall, block_rows=1000)
    np.testing.assert_array_equal(whole[p], dtm[p])  # the ridge or the wall's envelope hides it
    for threads in (1, 3, 7):
        side = obstacles.obstacle_surface(dtm, dsm, 1.0, radius=radius, wall=wall, block_rows=8, threads=threads)
        np.testing.assert_array_equal(side, whole)
    reach = obstacles.reach
    monkeypatch.setattr(obstacles, "reach", lambda r=obstacles.RADIUS, w=None: reach(r, w) - 2)
    short = obstacles.obstacle_surface(dtm, dsm, 1.0, radius=radius, wall=wall, block_rows=8)
    np.testing.assert_array_equal(short[p], dsm[p])  # one needed row short: an obstacle at p
