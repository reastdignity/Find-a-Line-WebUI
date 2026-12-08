"""tools/flaky_repeat.py: a scratch test file outside the repository run by the tool in its own pytest processes (the
count, the evidence kept and removed, "not run", --until-fail, the child's environment), its load processes (there
while a run goes, gone after the tool ended, failed, was interrupted or killed) and its refusals. Offline, no
browser; every load process is found by its mark and none is left. The tests that start the tool as a process
(`_tool`, `_held`) give it `_env` (no secret-named variable of this process; its docstring says what a failure inside
such a run prints). Left open: the three tests that call `fr.main` in this process
(test_the_load_ends_when_a_run_is_interrupted_or_raises, test_a_run_that_cannot_start_ends_the_tool_with_2,
test_a_run_without_its_job_is_recorded_and_warned_once) get tools/flaky_repeat.py's `child_env`, the whole
environment but `DROPPED`: a failure raised in `fr.main` after it binds that environment, and not caught there,
prints it with `-l`."""

import contextlib
import json
import os
import re
import signal
import subprocess
import sys
import tempfile
import time

import psutil
import pytest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOL = os.path.join(REPO, "tools", "flaky_repeat.py")
sys.path.insert(0, os.path.join(REPO, "tools"))

import flaky_repeat as fr  # noqa: E402
from test_held_port import nested_env  # noqa: E402

SENTINEL = "sentinel-value-never-printed-5c1e"


def _marked(text: str) -> list:
    """The processes whose command line holds `text`."""
    found = []
    for p in psutil.process_iter(["cmdline"]):
        try:
            if any(text in part for part in p.info["cmdline"] or []):
                found.append(p)
        except (psutil.Error, TypeError):
            pass
    return found


def _spinners(mark: str) -> list:
    """The load processes of `mark`, one per load: the marked processes without a marked child (a venv's python.exe
    on Windows is a launcher with the interpreter as its child, both marked)."""
    marked = _marked(mark)
    pids = {p.pid for p in marked}
    out = []
    for p in marked:
        try:
            if not any(c.pid in pids for c in p.children()):
                out.append(p)
        except psutil.Error:
            pass
    return out


def _gone(mark: str, seconds: float = 15) -> list:
    """The processes of `mark` still there after waiting up to `seconds` for them to end."""
    end = time.monotonic() + seconds
    while (left := _marked(mark)) and time.monotonic() < end:
        time.sleep(0.2)
    return left


def _scratch(tmp_path, body: str):
    """A folder with a pytest.ini (its own root, no repository conftest) and test_scratch.py of `body`."""
    folder = tmp_path / "t"
    folder.mkdir()
    (folder / "pytest.ini").write_text("[pytest]\n", encoding="utf-8")
    (folder / "test_scratch.py").write_text(body, encoding="utf-8")
    return folder


def _counted(tmp_path, fail: set, extra: str = "", test: str = "") -> str:
    """A test that fails in the runs of `fail` (counted in a file outside its tmp_path)."""
    counter = tmp_path / "counter.txt"
    return (f"import json, os, pathlib, time\nCOUNTER = pathlib.Path({str(counter)!r})\nFAIL = {sorted(fail)!r}\n"
            f"OUT = pathlib.Path({str(tmp_path / 'out')!r})\n{extra}\n"
            "def test_counted(tmp_path):\n"
            "    n = int(COUNTER.read_text()) + 1 if COUNTER.exists() else 1\n"
            "    COUNTER.write_text(str(n))\n"
            "    (tmp_path / 'evidence.txt').write_text(str(n))\n"
            f"{test}"
            "    assert n not in FAIL\n")


def _env(**extra) -> dict:
    """The tool's environment in these tests: this process's without secret-named variables (test_held_port's
    `nested_env`), then the planted ones: a made-up ESRI_API_KEY and xdist worker (SENTINEL: the tool removes them
    and never prints a value), PYTHONIOENCODING, and `extra`. Planted after the filter, so the made-up key reaches the
    tool. It goes straight to the tool's process (`_tool`, `_held`): `-l` shows it when a failure is raised while
    that process is made or awaited (`_tool`'s timeout), as `subprocess.run`'s `env`: paths that name the user, the
    PC's name and the sentinel, never a variable of this process whose name looks like a secret's."""
    env = dict(nested_env(), ESRI_API_KEY=SENTINEL + "-esri", PYTEST_XDIST_WORKER=SENTINEL + "-w",
               PYTEST_XDIST_WORKER_COUNT="97", PYTHONIOENCODING="utf-8")
    env.update(extra)
    return env


def _tool_command(tmp_path, args, tests) -> list:
    return [sys.executable, TOOL, "--basetemp", str(tmp_path / "bt" / "r"), "--out", str(tmp_path / "out"), *args,
            "--", *tests]


def _tool(tmp_path, folder, args, tests=("test_scratch.py", "-q")):
    return subprocess.run(_tool_command(tmp_path, args, tests), cwd=folder, capture_output=True, text=True,
                          encoding="utf-8", env=_env(), timeout=300)


def _summary(tmp_path) -> dict:
    return json.loads((tmp_path / "out" / "summary.json").read_text(encoding="utf-8"))


def test_counts_failed_runs_and_keeps_their_evidence(tmp_path):
    folder = _scratch(tmp_path, _counted(tmp_path, {2, 4}))
    done = _tool(tmp_path, folder, ["--runs", "5"])
    assert done.returncode == 0, done.stdout + done.stderr
    assert f"2 failed of 5 runs (load 0); evidence in {tmp_path / 'out'}" in done.stdout
    assert "not run" not in done.stdout
    assert [line.split(":")[0] for line in done.stdout.splitlines() if line.startswith("run ")] == [
        f"run {i} of 5" for i in range(1, 6)]
    summary = _summary(tmp_path)
    assert summary["counts"] == {"runs": 5, "passed": 3, "failed": 2, "not_run": 0}
    assert [r["result"] for r in summary["runs"]] == ["passed", "failed", "passed", "failed", "passed"]
    assert summary["command"][1:2] == (["-c"] if os.name == "nt" else ["-m"])
    after = 4 if os.name == "nt" else 3  # on Windows the job file follows RUN_BOOT
    assert summary["command"][after:after + 2] == ["-p", "no:cacheprovider"] and "--junitxml" in summary["command"]
    if os.name == "nt":
        assert summary["command"][2:4] == ["<RUN_BOOT>", str(tmp_path / "out" / "run-<i>.job")]
    assert summary["started"] and summary["ended"] and summary["python"] and summary["platform"]
    for r in summary["runs"]:
        i, failed = r["run"], r["result"] == "failed"
        basetemp, log = tmp_path / "bt" / f"r-{i}", tmp_path / "out" / f"run-{i}.log"
        assert r["exit_status"] == (1 if failed else 0) and r["seconds"] > 0
        assert r["basetemp"] == str(basetemp) and r["log"] == str(log)
        assert basetemp.is_dir() is failed and r["basetemp_kept"] is failed
        assert log.is_file() is failed and r["log_kept"] is failed
        assert (tmp_path / "out" / f"run-{i}.xml").is_file() is failed
        assert r["failed_tests"] == (["test_scratch::test_counted"] if failed else [])
        assert r["job"] is (True if os.name == "nt" else None) and "job_problem" not in r
        if failed:  # the failed test's tmp_path within it, and its output in the log
            assert any(p.name == "evidence.txt" for p in basetemp.rglob("evidence.txt"))
            assert "1 failed" in log.read_text(encoding="utf-8", errors="replace")
            assert f"run {i} of 5: failed (exit status 1)" in done.stdout
    assert done.stdout.count("; failed: test_scratch::test_counted;") == 2


def test_a_status_1_without_a_finished_session_is_not_run(tmp_path):
    """A pytest process that ends with 1 before it wrote its JUnit file (as one ended from outside does on Windows)
    is "not run", not a failure."""
    folder = _scratch(tmp_path, "import os\ndef test_gone():\n    os._exit(1)\n")
    done = _tool(tmp_path, folder, ["--runs", "1"])
    assert done.returncode == 2, done.stdout + done.stderr
    assert "0 failed of 0 runs (load 0), 1 not run" in done.stdout
    run = _summary(tmp_path)["runs"][0]
    assert run["result"] == "not run" and run["exit_status"] == 1 and run["failed_tests"] == []


def test_an_other_exit_status_is_not_run(tmp_path):
    folder = _scratch(tmp_path, _counted(tmp_path, set()))
    done = _tool(tmp_path, folder, ["--runs", "2"], tests=("test_scratch.py::test_no_such_test", "-q"))
    assert done.returncode == 2, done.stdout + done.stderr
    assert "0 failed of 0 runs (load 0), 2 not run" in done.stdout
    summary = _summary(tmp_path)
    assert summary["counts"] == {"runs": 0, "passed": 0, "failed": 0, "not_run": 2}
    assert all(r["result"] == "not run" and r["exit_status"] not in (0, 1) and r["log_kept"]
               for r in summary["runs"])
    assert (tmp_path / "out" / "run-1.log").is_file() and (tmp_path / "out" / "run-2.log").is_file()


def test_until_fail_stops_at_the_first_failure(tmp_path):
    folder = _scratch(tmp_path, _counted(tmp_path, {3}))
    done = _tool(tmp_path, folder, ["--runs", "10", "--until-fail", "--keep-logs"])
    assert done.returncode == 0, done.stdout + done.stderr
    assert "stopped at the first failed run (run 3 of 10): 3 runs ran" in done.stdout
    assert "1 failed of 3 runs (load 0)" in done.stdout
    summary = _summary(tmp_path)
    assert summary["stopped_at_first_failure"] and len(summary["runs"]) == 3
    assert (tmp_path / "counter.txt").read_text() == "3"
    assert all((tmp_path / "out" / f"run-{i}.log").is_file() for i in (1, 2, 3))  # --keep-logs
    assert not (tmp_path / "bt" / "r-1").exists() and (tmp_path / "bt" / "r-3").is_dir()


def test_the_runs_environment(tmp_path):
    seen = tmp_path / "seen.json"
    body = ("import json, os\n"
            "def test_env():\n"
            "    names = ('ESRI_API_KEY', 'PYTEST_XDIST_WORKER', 'PYTEST_XDIST_WORKER_COUNT', 'FLAKY_ADDED')\n"
            f"    open({str(seen)!r}, 'w').write(json.dumps({{n: os.environ.get(n) for n in names}}))\n")
    folder = _scratch(tmp_path, body)
    done = _tool(tmp_path, folder, ["--runs", "1", "--env", f"FLAKY_ADDED={SENTINEL}-added"])
    assert done.returncode == 0, done.stdout + done.stderr
    assert json.loads(seen.read_text()) == {"ESRI_API_KEY": None, "PYTEST_XDIST_WORKER": None,
                                            "PYTEST_XDIST_WORKER_COUNT": None, "FLAKY_ADDED": SENTINEL + "-added"}
    recorded = (tmp_path / "out" / "summary.json").read_text(encoding="utf-8")
    for text in (done.stdout, done.stderr, recorded):
        assert SENTINEL not in text
    summary = _summary(tmp_path)
    assert summary["env_added"] == ["FLAKY_ADDED"] and "ESRI_API_KEY" in summary["env_removed"]


LOAD_SEEN = """
import psutil
SEEN = pathlib.Path(__file__).parent / 'load_seen.txt'
def spinners(mark):
    marked = [p for p in psutil.process_iter(['cmdline']) if any(mark in a for a in (p.info['cmdline'] or []))]
    pids = {p.pid for p in marked}
    return [p for p in marked if not any(c.pid in pids for c in p.children())]
"""


def test_the_load_runs_beside_each_run_and_ends_after_a_failed_one(tmp_path):
    """K spinners while each run goes, at the run's own priority (the tool's: both inherit it), none after the tool
    ended with a failed run last."""
    test = ("    mark = json.loads((OUT / 'summary.json').read_text())['load_mark']\n"
            "    found = spinners(mark)\n"
            "    with open(SEEN, 'a') as f:\n"
            "        f.write(json.dumps([len(found), sorted({p.nice() for p in found}), psutil.Process().nice()]))\n"
            "        f.write('\\n')\n")
    folder = _scratch(tmp_path, _counted(tmp_path, {2}, extra=LOAD_SEEN, test=test))
    try:
        done = _tool(tmp_path, folder, ["--runs", "2", "--load", "2"])
        assert done.returncode == 0, done.stdout + done.stderr
        assert "1 failed of 2 runs (load 2)" in done.stdout
        mark = _summary(tmp_path)["load_mark"]
        assert mark.startswith(fr.MARK + ":")
        seen = [json.loads(line) for line in (folder / "load_seen.txt").read_text().split("\n") if line]
        assert [count for count, _, _ in seen] == [2, 2]
        assert all(nices == [own] for _, nices, own in seen)
        assert _gone(mark, 5) == []
    finally:
        _end_load(tmp_path)


def _end_load(tmp_path):
    """Every load process of the series in `tmp_path` ended (a test's own cleanup, whatever it asserted)."""
    try:
        mark = _summary(tmp_path)["load_mark"]
    except (OSError, ValueError, KeyError):
        return
    if mark:
        _kill(_marked(mark))


def _kill(procs):
    for p in procs:
        try:
            p.kill()
        except psutil.Error:
            pass
    psutil.wait_procs(procs, timeout=30)


@pytest.mark.parametrize("raised", [KeyboardInterrupt, RuntimeError])
def test_the_load_ends_when_a_run_is_interrupted_or_raises(tmp_path, monkeypatch, raised):
    seen = []

    def run_once(command, env, log_path):
        seen.append(len(_spinners(_summary(tmp_path)["load_mark"])))
        raise raised()

    monkeypatch.setattr(fr, "run_once", run_once)
    argv = ["--runs", "3", "--load", "2", "--basetemp", str(tmp_path / "bt" / "r"), "--out", str(tmp_path / "out"),
            "--", "x"]
    try:
        if raised is KeyboardInterrupt:
            assert fr.main(argv) == 2
            assert _summary(tmp_path)["interrupted"] is True
        else:
            with pytest.raises(RuntimeError):
                fr.main(argv)
        assert seen == [2]
        assert _gone(_summary(tmp_path)["load_mark"], 5) == []
        assert _summary(tmp_path)["ended"]
    finally:
        _end_load(tmp_path)


def test_a_run_that_cannot_start_ends_the_tool_with_2(tmp_path, monkeypatch, capsys):
    """An OSError when a run is started (here: no such program): one line, exit 2, the load stopped."""
    monkeypatch.setattr(fr, "run_prefix", lambda job_file: [str(tmp_path / "no-such-python.exe")])
    argv = ["--runs", "2", "--load", "2", "--basetemp", str(tmp_path / "bt" / "r"), "--out", str(tmp_path / "out"),
            "--", "x"]
    try:
        assert fr.main(argv) == 2
        out = capsys.readouterr().out
        assert "run 1 could not be started: FileNotFoundError" in out and "Traceback" not in out
        summary = _summary(tmp_path)
        assert summary["error"].startswith("run 1 could not be started") and summary["runs"] == []
        assert _gone(summary["load_mark"], 5) == []
    finally:
        _end_load(tmp_path)


HOLD = """
import pathlib, signal, time
if hasattr(signal, 'SIGBREAK'):  # a Ctrl+Break sent to the tool's group must not end it: the tool has to
    signal.signal(signal.SIGBREAK, signal.SIG_IGN)
HERE = pathlib.Path(__file__).parent
def test_held():
    (HERE / 'started').write_text('1')
    end = time.monotonic() + 60
    while not (HERE / 'release').exists() and time.monotonic() < end:
        time.sleep(0.1)
"""


def _wait_for(path, seconds=60):
    end = time.monotonic() + seconds
    while not path.exists() and time.monotonic() < end:
        time.sleep(0.1)
    assert path.exists(), f"{path} did not appear"


@contextlib.contextmanager
def _held(tmp_path, body=HOLD, **popen):
    """The tool with a load of 2 and a run (of `body`) held until released: (folder, proc, mark). Whatever happens
    in the block, the run is released and every process of this test (its tmp_path in their command line) and of
    its load ended."""
    folder = _scratch(tmp_path, body)
    proc = subprocess.Popen(_tool_command(tmp_path, ["--runs", "2", "--load", "2"], ["test_scratch.py", "-q"]),
                            cwd=folder, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8",
                            env=_env(), **popen)
    try:
        _wait_for(folder / "started")
        mark = _summary(tmp_path)["load_mark"]
        assert len(_spinners(mark)) == 2
        yield folder, proc, mark
    finally:
        (folder / "release").write_text("1")
        _kill(_marked(str(tmp_path)))
        _end_load(tmp_path)
        if proc.poll() is None:
            proc.kill()
        proc.communicate(timeout=30)


# A held run whose fixture starts a process (as a server fixture does) that ignores every stop request, and whose
# teardown writes a file but leaves that process running: only the end of the run's tree takes it. `STUBBORN` True:
# the test ignores the stop request too, so only the end of the tree after the grace ends the run.
INTERRUPTED = """
import pathlib, signal, subprocess, sys, time
import pytest
HERE = pathlib.Path(__file__).parent
STUBBORN = {stubborn}
IGNORE = ("import signal, time\\n"
          "for s in ('SIGINT', 'SIGTERM', 'SIGBREAK'):\\n"
          "    if hasattr(signal, s): signal.signal(getattr(signal, s), signal.SIG_IGN)\\n"
          "time.sleep(120)\\n")
if STUBBORN:
    for s in ('SIGINT', 'SIGBREAK'):
        if hasattr(signal, s):
            signal.signal(getattr(signal, s), signal.SIG_IGN)
@pytest.fixture
def server():
    p = subprocess.Popen([sys.executable, '-c', IGNORE, {grand!r}])
    yield p
    (HERE / 'teardown').write_text('1')
def test_held(server, tmp_path):
    (tmp_path / 'evidence.txt').write_text('1')
    (HERE / 'started').write_text('1')
    end = time.monotonic() + 60
    while not (HERE / 'release').exists() and time.monotonic() < end:
        time.sleep(0.1)
"""

STOPS = ([("break", False), ("break", True)] if os.name == "nt"
         else [("SIGINT", False), ("SIGTERM", False), ("SIGINT", True)])


@pytest.mark.parametrize("stop, stubborn", STOPS)
def test_an_interrupted_run_is_stopped_and_its_tree_ended(tmp_path, stop, stubborn):
    """A real Ctrl+Break (Windows: the tool in a process group of its own), SIGINT or SIGTERM (to the tool alone)
    while a run goes: the run is asked to stop (its teardown runs), or, ignoring that, its tree is ended after the
    grace; the process its fixture started is gone either way, so is the load; the interrupted run is recorded with
    its log and basetemp; exit 2."""
    grand = str(tmp_path / "grand-mark")
    body = INTERRUPTED.format(stubborn=stubborn, grand=grand)
    flags = {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP} if os.name == "nt" else {}
    with _held(tmp_path, body, **flags) as (folder, proc, mark):
        _wait_for_process(grand)
        if stop == "break":
            os.kill(proc.pid, signal.CTRL_BREAK_EVENT)
        else:
            proc.send_signal(getattr(signal, stop))
        t0 = time.monotonic()
        out, _ = proc.communicate(timeout=60)
        took = time.monotonic() - t0
        assert proc.returncode == 2, out
        assert (folder / "teardown").exists() is not stubborn, out
        assert took < 15 + (fr.GRACE if stubborn else 0), took  # not the held run's own end (60 s)
        assert "run 1 of 2: interrupted, not run" in out and "interrupted in run 1 of 2: 0 runs ran, 1 not run" in out
        summary = _summary(tmp_path)
        assert summary["interrupted"] is True and summary["ended"]
        run = summary["runs"][0]
        assert run["interrupted"] is True and run["result"] == "not run"
        assert run["log"] in out and os.path.isfile(run["log"])
        assert run["basetemp_kept"] is True and run["basetemp"] in out and os.path.isdir(run["basetemp"])
        assert _gone(mark) == []
        assert _gone(grand) == []  # what the run's fixture started
        assert _gone(str(tmp_path / "bt")) == []  # the run itself
        assert not (folder / "release").exists()  # ended, not released


def _wait_for_process(text, seconds=60):
    end = time.monotonic() + seconds
    while not _marked(text) and time.monotonic() < end:
        time.sleep(0.1)
    assert _marked(text), f"no process with {text}"


def test_the_load_ends_when_the_tool_is_killed(tmp_path):
    """The tool's process killed outright: its load processes end with it (their standard input closes); its pytest
    child is not ended by the tool (on Windows a venv launcher's job may end it), released here."""
    with _held(tmp_path) as (folder, proc, mark):
        tool = psutil.Process(proc.pid)
        # on Windows a venv's python.exe is a launcher: the tool is the child that runs flaky_repeat.py
        real = next((c for c in tool.children() if any("flaky_repeat.py" in a for a in c.cmdline())), tool)
        real.kill()
        real.wait(30)
        assert _gone(mark) == []
    assert _gone(str(tmp_path / "bt")) == []


HOLDER = """
import sys, time
sys.path.insert(0, sys.argv[1])
import flaky_repeat
load = flaky_repeat.start_load(2, sys.argv[2])
print('started', flush=True)
time.sleep(120)
"""


def test_the_load_ends_with_its_holder_alone(tmp_path):
    """What ends the load is its pipe, not a job of a launcher: the load started by a process of the base interpreter
    (on Windows a venv's python.exe launcher would end its child's whole tree with a job object, which would hide
    the pipe's part in the test above), that process killed, the load gone."""
    mark = f"{fr.MARK}:holder-{os.getpid()}"
    base = getattr(sys, "_base_executable", sys.executable)
    holder = subprocess.Popen([base, "-c", HOLDER, os.path.join(REPO, "tools"), mark], stdout=subprocess.PIPE,
                              text=True)
    try:
        assert holder.stdout.readline().strip() == "started"
        assert len(_spinners(mark)) == 2
        assert {p.ppid() for p in _spinners(mark)} == {holder.pid}  # no launcher between them
        holder.kill()
        holder.wait(30)
        assert _gone(mark) == []
    finally:  # whatever failed, no spinner stays (with a broken pipe nobody else would end them)
        if holder.poll() is None:
            holder.kill()
            holder.wait(30)
        holder.stdout.close()
        _kill(_marked(mark))


def test_an_existing_basetemp_root_is_refused_and_kept(tmp_path, capsys):
    for name in ("r", "r-7"):
        root = tmp_path / "bt"
        (root / name).mkdir(parents=True)
        (root / name / "keep.txt").write_text("evidence")
        with pytest.raises(SystemExit) as stop:
            fr.main(["--runs", "1", "--basetemp", str(root / "r"), "--out", str(tmp_path / "out"), "--", "x"])
        assert stop.value.code == 2
        assert "refused" in capsys.readouterr().err
        assert (root / name / "keep.txt").read_text() == "evidence"
        assert not (tmp_path / "out").exists()
        (root / name / "keep.txt").unlink()
        (root / name).rmdir()


@pytest.mark.parametrize("argv, said", [
    (["--runs", "0", "--", "x"], "--runs must be at least 1"),
    (["--runs", "1", "--load", "-1", "--", "x"], "--load must be 0 or more"),
    (["--runs", "1"], "no pytest arguments"),
    (["--runs", "1", "--", "x", "--basetemp", "y"], "--basetemp among the pytest arguments"),
    (["--runs", "1", "--", "x", "--basetemp=y"], "--basetemp among the pytest arguments"),
    (["--runs", "1", "--", "x", "--junitxml", "y"], "--junitxml among the pytest arguments"),
    (["--runs", "1", "--", "x", "--junit-xml=y"], "--junit-xml among the pytest arguments"),
    (["--runs", "1", "--env", f"1X={SENTINEL}", "--", "x"], "NAME=VALUE"),
    (["--runs", "1", "--env", "NOVALUE", "--", "x"], "NAME=VALUE"),
])
def test_wrong_arguments(tmp_path, capsys, argv, said):
    own = ["--basetemp", str(tmp_path / "r"), "--out", str(tmp_path / "out")]
    with pytest.raises(SystemExit) as stop:
        fr.main(own + argv)
    assert stop.value.code == 2
    err = capsys.readouterr().err
    assert said in err and SENTINEL not in err
    assert not (tmp_path / "out").exists()


@pytest.mark.parametrize("out", ["r", "r-1", "r-12/sub", "r/sub", "."])
def test_an_out_folder_over_the_runs_folders_is_refused(tmp_path, capsys, out):
    """--out that is the root or a ROOT-<i>, lies in one, or holds them (here the root's own folder) is refused
    before anything is made."""
    root = tmp_path / "bt" / "r"
    with pytest.raises(SystemExit) as stop:
        fr.main(["--runs", "1", "--basetemp", str(root), "--out", str(tmp_path / "bt" / out), "--", "x"])
    assert stop.value.code == 2
    assert "refused: --out" in capsys.readouterr().err
    assert not (tmp_path / "bt").exists()


def test_the_defaults_of_the_root_and_the_out_folder(tmp_path):
    """The root: short on Windows (C:\fal\rep), the temporary folder elsewhere; the out folder: ROOT-out-<time>."""
    expected = r"C:\fal\rep" if os.name == "nt" else os.path.join(tempfile.gettempdir(), "rep")
    assert fr.default_root() == expected
    args, tests = fr.parse(["--runs", "1", "--basetemp", str(tmp_path / "r"), "--", "x", "-q"])
    assert re.fullmatch(re.escape(str(tmp_path / "r")) + r"-out-\d{8}-\d{6}", args.out)
    assert tests == ["x", "-q"] and not os.path.exists(args.out)


@pytest.mark.skipif(os.name != "nt", reason="the run's job object is Windows only")
def test_a_run_without_its_job_is_recorded_and_warned_once(tmp_path, monkeypatch, capsys):
    """The job's setup made to fail (a test hook: RUN_BOOT with its assignment replaced by False): the runs go on,
    each record says `"job": false` with why, and one warning line says what it means."""
    assignment = "and k.AssignProcessToJobObject(_job, wintypes.HANDLE(-1))"
    assert fr.RUN_BOOT.count(assignment) == 1
    monkeypatch.setattr(fr, "RUN_BOOT", fr.RUN_BOOT.replace(assignment, "and False"))
    folder = _scratch(tmp_path, "def test_ok():\n    pass\n")
    monkeypatch.chdir(folder)
    argv = ["--runs", "2", "--basetemp", str(tmp_path / "bt" / "r"), "--out", str(tmp_path / "out"), "--",
            "test_scratch.py", "-q"]
    assert fr.main(argv) == 0
    out = capsys.readouterr().out
    assert out.count("warning: run 1 had no job of its own (no job: Windows error") == 1
    assert "warning: run 2" not in out and "0 failed of 2 runs (load 0)" in out
    runs = _summary(tmp_path)["runs"]
    assert [r["job"] for r in runs] == [False, False]
    assert all(r["job_problem"].startswith("no job: Windows error") for r in runs)
    assert not list((tmp_path / "out").glob("*.job"))
