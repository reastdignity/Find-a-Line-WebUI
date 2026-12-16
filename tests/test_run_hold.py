"""A tiled run is held by the process that computes it (search._open_run, search_lines, save_run): a lock file
runs/_locks/<run id>.lock, an OS lock through filelock, taken before the run's folder is written and kept until the
run is saved, its save failed, its search raised or its process ended. Another process leaves a held run alone and
opens a run of its own; a run whose process is gone is taken up at once; a saved run (its run.json) is never taken
up again; runs/_locks is no run for any reader of the runs folder.

Processes: `spawn` children (the same on every system), at most three per test, each ended in a `finally`; a child
says what it did through a pipe, never after a fixed sleep. No search but one: the clip's tiled search of
tests/test_offline.py, in this process."""

import contextlib
import json
import multiprocessing
import os
import subprocess
import sys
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
        assert any("in use by another process" in text for text in said), said
        assert len(run_folders(runs)) == 2
        conn.send("end")
        process.join(60)
        assert process.exitcode == 0


def test_a_run_whose_process_was_killed_is_taken_up_at_once(runs):
    """The holder killed (not ended in order): the next search of the request resumes its run at once."""
    with children() as start:
        process, conn = start(opens_and_waits, runs, REQUEST)
        first = answer(conn)
        process.kill()
        process.join(60)
        assert held_elsewhere(runs, os.path.basename(first)) is False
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

def _saved_but_running(runs, key, name="saved"):
    folder = _unfinished(runs, key, name)
    with open(os.path.join(folder, "run.json"), "w", encoding="utf-8") as f:
        json.dump({"id": name}, f)
    return folder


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
        assert held_elsewhere(runs, run_id) is False
        assert os.listdir(os.path.join(runs, cache.RUN_LOCKS)) == []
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
