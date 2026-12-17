"""A tiled run is held by the process that computes it (search._open_run, search_lines, save_run): a lock file
runs/_locks/<run id>.lock, an OS lock through filelock, taken before the run's folder is written and kept until the
run is saved, its save failed, its search raised or its process ended. Another process leaves a held run alone and
opens a run of its own; a run whose process is gone is taken up at once; a saved run (its run.json) is never taken
up again; runs/_locks is no run for any reader of the runs folder; two jobs of one request computing at once (the
real admission and claim of the queue) keep their own runs. The public site's side: tests/test_run_hold_web.py.

Processes: `spawn` children (the same on every system), at most three per test, each ended in a `finally`; a child
says what it did through a pipe, never after a fixed sleep. No search but one: the clip's tiled search of
tests/test_offline.py, in this process."""

import contextlib
import json
import multiprocessing
import os
import subprocess
import sys
import time
from datetime import datetime
from types import SimpleNamespace

import pytest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import cache  # noqa: E402
import search  # noqa: E402
from test_search_findings import _plan, _state, _unfinished, _web  # noqa: E402

CONTEXT = multiprocessing.get_context("spawn")
ANSWER_SECONDS = 180  # a child's start (its imports) and answer, on a busy machine
REQUEST = {"model": "sag", "fall_zone": 4.5}  # any request: its key is what the runs are compared by
FREED_SECONDS = 30  # how long a killed process's lock may take to be freed by the system


# --- the children ---------------------------------------------------------------------------------------------------

def _child_plan(runs, values, owner):
    plan = _plan(_web(values), owner, runs)
    plan.emit = lambda kind, text: None
    return plan


def opens_and_waits(conn, runs, values, owner=None):
    """In a child: opens the run of the request (search._open_run), sends its folder, then waits for a word: "end"
    returns (the process ends, its hold with it); "saved" writes the files save_run writes, run.json last, then
    marks the run done and lets it go as save_run does (a stand-in for a job's save: no lines); "fail save" calls
    the real save_run with a plan whose area cannot be described (a failure inside its try, as a full disk), sends
    the error's code and waits again."""
    plan = _child_plan(runs, values, owner)
    run = search._open_run(plan)
    conn.send(run["path"])
    while True:
        word = conn.recv()
        if word == "end":
            return
        if word == "saved":
            import linestore
            for name in linestore.FILES + ("map.html", "ATTRIBUTION.txt"):
                with open(os.path.join(run["path"], name), "w", encoding="utf-8") as f:
                    f.write("saved")
            with open(os.path.join(run["path"], "run.json"), "w", encoding="utf-8") as f:
                json.dump({"id": run["id"], "store": {}}, f)
            search._progress(run, "done")
            search._release_run(run, saved=True)
            conn.send("saved")
        elif word == "fail save":
            conn.send(_failing_save(plan, run))


def _failing_save(plan, run):
    """save_run of a run whose plan's area cannot be described: the error's code (run_not_saved)."""
    def full(*args):
        raise OSError(28, "No space left on device")
    plan.area = SimpleNamespace(center=(36.04, 14.24), describe=full)
    plan.center_xy, plan.crs, plan.tile_label = (0.0, 0.0), "EPSG:32633", ""
    lines = SimpleNamespace(results=None, spot_groups=None, terrain=None)
    try:
        search.save_run(plan, lines, run)
    except search.SearchError as error:
        return error.code
    return "saved"


def fails_in_step_1(conn, runs, values):
    """In a child: search_lines of the request, its step 1 failing (a stand-in error after the run was opened);
    sends the error's text, then waits for "end" (alive, after the failure)."""
    plan = _child_plan(runs, values, None)

    def failing(*args, **kwargs):
        raise RuntimeError("step 1 failed")
    search.prepare_data = failing
    try:
        search.search_lines(plan)
    except RuntimeError as error:
        conn.send(str(error))
    conn.recv()


# --- helpers --------------------------------------------------------------------------------------------------------

@contextlib.contextmanager
def children():
    """Start children through start(target, *args) -> the parent's end of its pipe; every child is ended (killed
    when still alive) and joined at the end."""
    started = []

    def start(target, *args):
        mine, theirs = CONTEXT.Pipe()
        process = CONTEXT.Process(target=target, args=(theirs, *args), daemon=True)
        process.start()
        started.append(process)
        return process, mine
    try:
        yield start
    finally:
        for process in started:
            if process.is_alive():
                process.kill()
            process.join(60)


def answer(conn):
    assert conn.poll(ANSWER_SECONDS), "the child did not answer"
    return conn.recv()


def held_elsewhere(runs, run_id) -> bool:
    """Whether another holder has the run's lock: a new FileLock of its file is refused (the OS refuses a second
    handle also within one process, on Windows and on Linux; filelock 4.3.3 without blocking raises Timeout)."""
    from filelock import Timeout
    lock = cache.run_lock(runs, run_id)
    try:
        lock.acquire(blocking=False)
    except Timeout:
        return True
    lock.release()
    return False


def lock_file(runs, run_id) -> str:
    return os.path.join(runs, cache.RUN_LOCKS, f"{run_id}.lock")


def run_folders(runs):
    return sorted(n for n in os.listdir(runs) if not n.startswith("_"))


def read_bytes(path):
    with open(path, "rb") as f:
        return f.read()


def let_go_under(folder):
    """End this process's holds of the runs under `folder` (a test's own), so its files can be removed."""
    held = getattr(search, "_held_runs", {})
    for path in list(held):
        if path.startswith(os.path.normcase(os.path.abspath(str(folder)))):
            held.pop(path).release()


@pytest.fixture
def runs(tmp_path):
    folder = tmp_path / "runs"
    folder.mkdir()
    yield str(folder)
    let_go_under(tmp_path)


def _local(runs):
    return _plan(_web(REQUEST), None, runs)


# --- the hold -------------------------------------------------------------------------------------------------------

def test_a_run_is_held_before_its_state_is_written(runs, monkeypatch):
    """The run _open_run returns is held by this process before its progress.json is written: a new run before it
    says "running", a run found under a key of before before its key is rewritten."""
    seen = []
    real = search._progress

    def watched(run, status):
        seen.append((run["id"], status, held_elsewhere(os.path.dirname(run["path"]), run["id"])))
        real(run, status)
    monkeypatch.setattr(search, "_progress", watched)
    new = search._open_run(_local(runs))
    assert seen == [(new["id"], "running", True)]
    assert os.path.isfile(lock_file(runs, new["id"]))
    from test_search_findings import BEFORE, _migrated
    other = os.path.join(os.path.dirname(runs), "before")
    folder = _unfinished(other, BEFORE[None])
    seen.clear()
    found = search._open_run(_plan(_migrated(), None, other))
    assert found["path"] == folder and seen == [("unfinished", "running", True)]


def test_a_held_run_is_left_alone(runs):
    """A run held by a live process: the same request in another process writes nothing into its folder and opens
    a run of its own, which it holds."""
    with children() as start:
        process, conn = start(opens_and_waits, runs, REQUEST)
        first = answer(conn)
        before = read_bytes(os.path.join(first, "progress.json"))
        said = []
        plan = _local(runs)
        plan.emit = lambda kind, text: said.append(text)
        own = search._open_run(plan)
        assert os.path.normcase(own["path"]) != os.path.normcase(first)
        assert read_bytes(os.path.join(first, "progress.json")) == before
        assert sorted(os.listdir(first)) == ["progress.json"]
        assert held_elsewhere(runs, own["id"]) and held_elsewhere(runs, os.path.basename(first))
        note = f"Run {os.path.basename(first)} is in use by another process: this search leaves it alone"
        assert note in said, said
        assert len(run_folders(runs)) == 2
        conn.send("end")
        process.join(60)
        assert process.exitcode == 0


def test_of_two_unfinished_runs_the_one_no_process_holds_is_taken_up(runs):
    """Of two unfinished runs of a search that both fit it, the newer held by another process: the search leaves
    that one alone (the line about the run in use), takes up the other with its finished tiles and its tile size,
    and opens no folder of its own."""
    with children() as start:
        process, conn = start(opens_and_waits, runs, REQUEST)
        held = answer(conn)
        before = read_bytes(os.path.join(held, "progress.json"))
        older = _unfinished(runs, search._search_hash(_local(runs)), "0-older")  # sorted after the held run's id
        with open(os.path.join(older, "tiles", search.TILE_FILE.format(0)), "wb") as f:
            f.write(b"a finished tile")
        said = []
        plan = _local(runs)
        plan.emit = lambda kind, text: said.append(text)
        run = search._open_run(plan)
        assert os.path.normcase(run["path"]) == os.path.normcase(older) and plan.tile_core == 400
        assert os.listdir(os.path.join(older, "tiles")) == [search.TILE_FILE.format(0)]
        assert f"Run {os.path.basename(held)} is in use by another process: this search leaves it alone" in said
        assert read_bytes(os.path.join(held, "progress.json")) == before
        assert run_folders(runs) == sorted([os.path.basename(held), "0-older"])
        conn.send("end")
        process.join(60)
        assert process.exitcode == 0


def test_a_run_whose_process_was_killed_is_taken_up_at_once(runs):
    """The holder killed (not ended in order): the next search of the request resumes its run once the system has
    freed the killed process's lock (Windows frees it "depending on available system resources": asked again until
    it is free, at most FREED_SECONDS)."""
    with children() as start:
        process, conn = start(opens_and_waits, runs, REQUEST)
        first = answer(conn)
        process.kill()
        process.join(60)
        deadline = time.monotonic() + FREED_SECONDS
        while held_elsewhere(runs, os.path.basename(first)):
            assert time.monotonic() < deadline, "the killed process's lock was not freed"
            time.sleep(0.05)
        assert search._open_run(_local(runs))["path"] == first
        assert run_folders(runs) == [os.path.basename(first)]


def test_a_failed_search_lets_its_run_go(runs):
    """search_lines raising (here step 1) ends the hold while its process is still alive: another process takes the
    run up at once."""
    with children() as start:
        process, conn = start(fails_in_step_1, runs, REQUEST)
        assert answer(conn) == "step 1 failed"
        assert process.is_alive()
        (first,) = run_folders(runs)
        assert held_elsewhere(runs, first) is False
        assert os.path.basename(search._open_run(_local(runs))["path"]) == first
        conn.send("end")


def test_a_failed_save_lets_its_run_go(runs):
    """save_run failing (inside its try: the run not saved) ends the hold after its cleanup, while its process is
    still alive: another process takes the run up at once; the run's work state stays."""
    with children() as start:
        process, conn = start(opens_and_waits, runs, REQUEST)
        first = answer(conn)
        assert held_elsewhere(runs, os.path.basename(first))
        conn.send("fail save")
        assert answer(conn) == "run_not_saved"
        assert process.is_alive()
        assert _state(first)["status"] == "running"
        assert search._open_run(_local(runs))["path"] == first
        conn.send("end")


def test_the_holder_takes_its_own_run_up_again(runs):
    """The process that holds a run gets the same folder from _open_run again (a search tried again in one
    process), and holds it once: one let-go ends the hold."""
    first = search._open_run(_local(runs))
    assert search._open_run(_local(runs))["path"] == first["path"]
    assert held_elsewhere(runs, first["id"])
    search._release_run(first, saved=False)
    assert held_elsewhere(runs, first["id"]) is False


def test_letting_go_of_a_run_not_held_makes_nothing(runs):
    """Letting go of a run this process does not hold (a run dict made by hand, a run of a search of one grid)
    creates nothing in the runs folder, not even runs/_locks."""
    folder = os.path.join(runs, "by-hand")
    os.makedirs(folder)
    run = {"id": "by-hand", "path": folder, "name": "by hand", "created": datetime(2026, 12, 16), "search": "k",
           "tile_core": 150}
    search._release_run(run, saved=False)
    search._release_run(run, saved=True)
    assert os.listdir(runs) == ["by-hand"] and os.listdir(folder) == []


# --- a saved run ----------------------------------------------------------------------------------------------------

def _changed_state(folder, **changes):
    """progress.json of a stand-in run with these fields changed."""
    state = {**_state(folder), **changes}
    with open(os.path.join(folder, "progress.json"), "w", encoding="utf-8") as f:
        json.dump(state, f)


def _saved_but_running(runs, key, name="saved", before=False, **changes):
    folder = _unfinished(runs, key, name, before=before)
    _changed_state(folder, **changes)
    with open(os.path.join(folder, "run.json"), "w", encoding="utf-8") as f:
        json.dump({"id": name}, f)
    return folder


@pytest.mark.parametrize("cut", ["none kept", "another results version"])
def test_a_saved_run_gets_its_done_mark_whatever_it_was_cut_from(runs, cut):
    """A saved run still "running" of the same search gets its "done" mark also when what its tiles were cut from is
    not today's (a run begun before it was kept, a run of another results version): the runs' listing then no longer
    calls it a search still running, the search opens a run of its own, and nothing of the saved run but its
    progress.json changes."""
    import runs as rn
    plan = _local(runs)
    version, digest = search._cut_of(plan, plan.tiles)["results"]  # today's, as a run keeps them
    changes = {"results": [version + 1, digest]} if cut == "another results version" else {}
    folder = _saved_but_running(runs, search._search_hash(plan), before=cut == "none kept", **changes)
    state, saved = _state(folder), read_bytes(os.path.join(folder, "run.json"))
    assert rn.run_state(folder)[0] == rn.RUNNING
    run = search._open_run(plan)
    assert os.path.normcase(run["path"]) != os.path.normcase(folder)
    assert _state(folder) == {**state, "status": "done"} and rn.run_state(folder)[0] != rn.RUNNING
    assert sorted(os.listdir(folder)) == ["progress.json", "run.json", "tiles"]
    assert read_bytes(os.path.join(folder, "run.json")) == saved


@pytest.mark.parametrize("cut", ["none kept", "another outline"])
def test_a_run_that_does_not_fit_is_never_held(runs, monkeypatch, cut):
    """An unfinished run of the same search cut from something else than today's plan (none kept: a run begun
    before; another outline of the area) is never held: its progress.json stays byte for byte, no lock file of it is
    made, and no line names it; the search opens a run of its own."""
    plan = _local(runs)
    folder = _unfinished(runs, search._search_hash(plan), before=cut == "none kept")
    if cut == "another outline":
        _changed_state(folder, outline="0" * 64)
    state = read_bytes(os.path.join(folder, "progress.json"))
    held, said = [], []
    real = search._hold_run
    monkeypatch.setattr(search, "_hold_run", lambda runs_dir, run_id: held.append(run_id) or real(runs_dir, run_id))
    plan.emit = lambda kind, text: said.append(text)
    run = search._open_run(plan)
    assert os.path.normcase(run["path"]) != os.path.normcase(folder)
    assert read_bytes(os.path.join(folder, "progress.json")) == state
    assert "unfinished" not in held and not os.path.exists(lock_file(runs, "unfinished"))
    assert not [text for text in said if "unfinished" in text]


def test_a_saved_run_is_never_resumed(runs):
    """A folder that holds run.json is not taken up, whatever its progress.json says: one still "running" (its
    "done" mark not written) gets the mark, its other fields as they were, and the search opens a run of its own."""
    plan = _local(runs)
    folder = _saved_but_running(runs, search._search_hash(plan))
    state = _state(folder)
    run = search._open_run(plan)
    assert os.path.normcase(run["path"]) != os.path.normcase(folder)
    assert _state(folder) == {**state, "status": "done"}
    assert sorted(os.listdir(folder)) == ["progress.json", "run.json", "tiles"]
    assert not os.path.exists(lock_file(runs, "saved"))


def test_a_run_saved_before_the_hold_is_not_taken_up(runs, monkeypatch):
    """The state is read again once the hold is taken: a run whose holder saved it and let it go between this
    search's first look and its hold (forced here: its "done" mark written right before the hold) is not taken
    up."""
    plan = _local(runs)
    folder = _unfinished(runs, search._search_hash(plan))
    real = search._hold_run

    def late(runs_dir, run_id):
        if run_id == "unfinished":
            done = {**_state(folder), "status": "done"}
            with open(os.path.join(folder, "progress.json"), "w", encoding="utf-8") as f:
                json.dump(done, f)
        return real(runs_dir, run_id)
    monkeypatch.setattr(search, "_hold_run", late)
    run = search._open_run(plan)
    assert os.path.basename(run["path"]) != "unfinished" and _state(folder)["status"] == "done"
    assert held_elsewhere(runs, "unfinished") is False


def test_folders_starting_with_an_underscore_or_a_dot_are_no_runs(runs):
    """_open_run takes up no folder whose name starts with "_" or "." (a run being removed, runs/_locks), whatever
    its progress.json says."""
    plan = _local(runs)
    for name in ("_removing-x", ".hidden", cache.RUN_LOCKS):
        _unfinished(runs, search._search_hash(plan), name)
    run = search._open_run(plan)
    assert not os.path.basename(run["path"]).startswith(("_", "."))
    for name in ("_removing-x", ".hidden", cache.RUN_LOCKS):
        assert _state(os.path.join(runs, name))["status"] == "running"


def test_the_clip_tiled_search_holds_its_run_until_it_is_saved(tmp_path, monkeypatch):
    """The tests' tiled clip search: after search_lines its run is held (the hold stays with the process while
    save_run is not called); the same process takes it up again and saves it; the saved run leaves no lock file and
    nothing holds it."""
    from test_offline import _resume_scene, _tiled_search
    params = _resume_scene(tmp_path, monkeypatch, "clip")
    data = tmp_path / "data"
    runs = str(data / "runs")
    first = _tiled_search(params, data, save=False)
    run_id = os.path.basename(first)
    try:
        assert held_elsewhere(runs, run_id)
        assert _tiled_search(params, data, save=True) == first
        assert not os.path.exists(lock_file(runs, run_id))
        assert os.listdir(os.path.join(runs, cache.RUN_LOCKS)) == []
        assert held_elsewhere(runs, run_id) is False  # (its own lock and release leave a file on Linux)
    finally:
        let_go_under(tmp_path)


def test_a_done_mark_that_cannot_be_written_stops_nothing(runs, monkeypatch):
    """The "done" mark of a saved run still "running" is best effort: when its progress.json cannot be replaced
    (another process has it open on Windows, a full disk), the search goes on with a run of its own, no .part file
    is left and nothing holds the saved run (its run.json alone keeps it from being taken up)."""
    plan = _local(runs)
    folder = _saved_but_running(runs, search._search_hash(plan))
    target = os.path.join(folder, "progress.json")
    real = os.replace

    def refused(src, dst, *args, **kwargs):
        if os.path.normcase(os.path.abspath(dst)) == os.path.normcase(os.path.abspath(target)):
            raise PermissionError(13, "The process cannot access the file", dst)
        return real(src, dst, *args, **kwargs)
    monkeypatch.setattr(os, "replace", refused)
    run = search._open_run(plan)
    monkeypatch.setattr(os, "replace", real)
    assert os.path.normcase(run["path"]) != os.path.normcase(folder)
    assert sorted(os.listdir(folder)) == ["progress.json", "run.json", "tiles"]
    assert _state(folder)["status"] == "running"
    assert held_elsewhere(runs, "saved") is False


def test_an_error_after_the_hold_in_open_run_ends_it(runs, monkeypatch):
    """An error in _open_run after the hold was taken ends the hold: for a found run (its key of before rewritten)
    and for a new run (its first state written)."""
    from test_search_findings import BEFORE, _migrated

    def failing(run, status):
        raise OSError(28, "No space left on device")
    monkeypatch.setattr(search, "_progress", failing)
    folder = _unfinished(runs, BEFORE[None])
    with pytest.raises(OSError):
        search._open_run(_plan(_migrated(), None, runs))
    assert held_elsewhere(runs, os.path.basename(folder)) is False
    empty = os.path.join(os.path.dirname(runs), "empty")
    os.makedirs(empty)
    with pytest.raises(OSError):
        search._open_run(_local(empty))
    (new,) = run_folders(empty)
    assert held_elsewhere(empty, new) is False


@pytest.fixture(scope="module")
def scene_lines(tmp_path_factory):
    """The access scene's search of tests/test_access_search.py (one grid, offline), steps 1-4 once: (plan, lines)."""
    from test_access_search import _plan as scene_plan, scene
    from test_offline import OFFLINE_ENV
    with pytest.MonkeyPatch.context() as patch:
        for key, value in OFFLINE_ENV.items():
            patch.setenv(key, value)
        plan = scene_plan(tmp_path_factory.mktemp("run-hold-scene"), scene(), "s", access=False)
        lines, _ = search.search_lines(plan)
    return plan, lines


def _held_run(runs, name="tiled"):
    """A tiled run's folder (tiles, progress.json "running") and its run dict, held by this process."""
    folder = os.path.join(runs, name)
    os.makedirs(os.path.join(folder, "tiles"))
    with open(os.path.join(folder, "progress.json"), "w", encoding="utf-8") as f:
        json.dump({"status": "running"}, f)
    assert search._hold_run(runs, name)
    return {"id": name, "path": folder, "created": datetime(2026, 12, 16, 12), "name": name, "search": "k",
            "tile_core": 150}


def test_a_failed_save_ends_the_hold_after_its_cleanup(scene_lines, runs, monkeypatch):
    """A save that fails after it wrote the store (run.json's write: a full disk): its cleanup (_not_saved) runs
    while the run is still held, and the hold ends once save_run raised."""
    import runs as rn
    plan, lines = scene_lines
    run = _held_run(runs)
    real_save = rn.save_results

    def failing(run_path, lines, groups, meta, *args, **kwargs):
        if "run.json" in kwargs.get("files", ()):
            raise OSError(28, "No space left on device")
        return real_save(run_path, lines, groups, meta, *args, **kwargs)
    monkeypatch.setattr(rn, "save_results", failing)
    seen = []
    real_cleanup = search._not_saved

    def watched(run, own):
        seen.append(("lines.arrow" in os.listdir(run["path"]), held_elsewhere(runs, run["id"])))
        real_cleanup(run, own)
    monkeypatch.setattr(search, "_not_saved", watched)
    with pytest.raises(search.SearchError) as error:
        search.save_run(plan, lines, run)
    assert error.value.code == "run_not_saved"
    assert seen == [(True, True)]
    assert held_elsewhere(runs, "tiled") is False
    assert sorted(os.listdir(run["path"])) == ["progress.json", "tiles"]


def test_a_done_mark_of_save_run_that_fails_still_ends_the_hold(scene_lines, runs, monkeypatch):
    """save_run's own "done" mark failing (after run.json): the error goes on as before, the hold ends and the run's
    lock file is gone."""
    plan, lines = scene_lines
    run = _held_run(runs)
    real = search._progress

    def failing(run, status):
        if status == "done":
            raise OSError(28, "No space left on device")
        real(run, status)
    monkeypatch.setattr(search, "_progress", failing)
    with pytest.raises(OSError):
        search.save_run(plan, lines, run)
    assert os.path.isfile(os.path.join(run["path"], "run.json"))
    assert not os.path.exists(lock_file(runs, "tiled"))
    assert held_elsewhere(runs, "tiled") is False


# --- two jobs of one request ----------------------------------------------------------------------------------------

SAVED = ("lines.arrow", "profiles.arrow", "map.html", "ATTRIBUTION.txt", "run.json")


def test_two_jobs_of_one_request_keep_their_own_runs(tmp_path, monkeypatch):
    """Two jobs of one user whose requests differ in their names only (one search: the same _search_hash), admitted
    by Jobs.admission and claimed into "computing" together by Jobs.claim with two compute slots and the shared
    memory budget (the public site's settings; the disk's free space stood in for). Each job's compute phase is a
    process that opens its run through search._open_run (no search, no host: the run's name is the request's).
    The first job's process holds its run; the second's gets a folder of its own. The first saves (a stand-in
    writing the files save_run writes, run.json last) and its job is done; then the second's save_run fails inside
    its try (a failure forced in its plan): the first run's files all stay and its job stays done."""
    import shutil
    import jobs as jb
    from settings import PUBLIC, Limits
    from test_search_findings import AREA
    limits = Limits(**{**PUBLIC, "compute_slots": 2, "download_slots": 2})
    jobs = jb.Jobs(str(tmp_path), public=True)
    real_usage = shutil.disk_usage
    monkeypatch.setattr(jb.shutil, "disk_usage", lambda path: real_usage(path)._replace(free=int(500e9)))
    names = {"First": None, "Second": None}
    for name in names:
        names[name] = jobs.add({"params": {**AREA, "name": name}}, "Gozo", user_id=7,
                               check=jobs.admission(7, limits, limited=True))
    for _ in names:
        assert jobs.claim("queued", "downloading", "w1")
    for job in names.values():
        jobs.set_search(job, "geoportal", 1.0, 100.0)
        jobs.set(job, "ready")
    budget = jb.Budget(search.compute_room(limits, total=20 * 1024 ** 3), *limits.reservation())
    assert all(jobs.claim("ready", "computing", "w1", budget=budget) for _ in names)
    assert {jobs.get(job)["status"] for job in names.values()} == {"computing"}
    hashes = {search._search_hash(_plan(jb.search_params(json.loads(jobs.get(job)["request"])), 7))
              for job in names.values()}
    assert len(hashes) == 1
    runs = str(tmp_path / "runs")
    os.makedirs(runs)
    try:
        with children() as start:
            first, first_conn = start(opens_and_waits, runs, {"name": "First"}, 7)
            first_run = answer(first_conn)
            assert held_elsewhere(runs, os.path.basename(first_run))
            second, second_conn = start(opens_and_waits, runs, {"name": "Second"}, 7)
            second_run = answer(second_conn)
            assert os.path.normcase(second_run) != os.path.normcase(first_run)
            first_conn.send("saved")
            assert answer(first_conn) == "saved"
            assert jobs.set(names["First"], "done", when=("computing",), run_id=os.path.basename(first_run))
            second_conn.send("fail save")
            assert answer(second_conn) == "run_not_saved"
            assert sorted(n for n in os.listdir(first_run) if n in SAVED) == sorted(SAVED)
            assert _state(first_run)["status"] == "done"
            assert sorted(os.listdir(second_run)) == ["progress.json"]
            assert jobs.get(names["First"])["status"] == "done"
            for conn in (first_conn, second_conn):
                conn.send("end")
    finally:
        let_go_under(tmp_path)


# --- runs/_locks is no run ------------------------------------------------------------------------------------------

def test_the_lock_folder_is_no_run(tmp_path):
    """Every reader of the runs folder leaves runs/_locks out (here holding a lock file): runs.list_runs,
    runs.old_runs, runs.write_index (runs.js), Jobs.adopt_runs, Jobs.finish_removals, update.changed_runs."""
    import jobs as jb
    import runs as rn
    import update
    runs = tmp_path / "runs"
    (runs / cache.RUN_LOCKS).mkdir(parents=True)
    (runs / cache.RUN_LOCKS / "2026-12-16_120000_Gozo_0123456789abcdef.lock").write_bytes(b"")
    assert rn.list_runs(str(runs)) == []
    assert rn.old_runs(str(runs)) == {"old": [], "current": [], "skipped": [], "removing": []}
    rn.write_index(str(runs))
    assert (runs / "runs.js").read_text("utf-8") == "window.FINDALINE_RUNS = [];\n"
    jobs = jb.Jobs(str(tmp_path))
    assert jobs.adopt_runs(str(runs), None) == 0
    assert jobs.finish_removals(str(runs)) == ([], [])
    assert update.changed_runs(str(tmp_path / "cache"), str(runs)) == []
    assert os.listdir(runs / cache.RUN_LOCKS) == ["2026-12-16_120000_Gozo_0123456789abcdef.lock"]


def test_importing_cache_and_runs_imports_no_filelock():
    """The web process imports cache and runs: filelock is imported only inside the functions that lock."""
    code = "import sys, cache, runs; print('filelock' in sys.modules)"
    out = subprocess.run([sys.executable, "-c", code], cwd=REPO, capture_output=True, encoding="utf-8", check=True)
    assert out.stdout.strip() == "False"
