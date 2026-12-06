"""
Run by hand: one test (or several) N times, each run its own pytest process, one after another, optionally beside
a CPU load, and count how many runs failed, keeping each failed run's evidence. It gives a failure rate in the words
docs/known-bugs.md uses ("5 failed of 46 runs (load 4)"). Standard library only.

    python tools/flaky_repeat.py --runs N [--load K] [--out DIR] [--basetemp ROOT] [--env NAME=VALUE]...
                                 [--until-fail] [--keep-logs] -- <pytest arguments: node ids, options>

Each run is `<this Python> -m pytest -p no:cacheprovider --basetemp ROOT-<i> --junitxml OUT/run-<i>.xml <pytest
arguments>` (on Windows `-c RUN_BOOT` in place of `-m pytest`: the same pytest, see below), in the current folder (run
it from the worktree whose tests are meant), in a process group of its own (POSIX: a session of its own). The run's
environment is the tool's, without `ESRI_API_KEY` (it fails tests of a full suite), `PYTEST_XDIST_WORKER` and
`PYTEST_XDIST_WORKER_COUNT` (a nested pytest started from an xdist worker would take itself for one), with each
`--env NAME=VALUE` added (for a switch a test reads). No value of the environment is printed or recorded: the summary
names the variables added and removed, never their values.

What of a run is ended, and when:
- A run that ends by itself: what it left running is ended with it (Windows: the job its interpreter joins first,
  RUN_BOOT; POSIX: its process group, killed after the run's end).
- An interrupted run (the tool gets Ctrl+C; Ctrl+Break and SIGTERM are taken as the same): it is asked to stop the
  way a console would (Windows: Ctrl+Break to its process group, which RUN_BOOT turns into Ctrl+C; POSIX: SIGINT to
  its process group), so pytest's teardown and the fixtures' finalizers run; after GRACE seconds (5), or at a second
  interruption, its whole tree is ended (the same means as above). Python takes a signal between two bytecodes: a
  test blocked in one long call gets its teardown only if that call returns within the grace. With `-n N` (xdist)
  the teardown is the main process's only: on Windows the workers keep the default Ctrl+Break and end at once
  without their fixtures' finalizers (the job still ends them and what they started); on POSIX they get the SIGINT
  as well (what they do with it is not checked; the group is killed after the grace all the same).
- Escapes: a process that leaves the job by asking to (breakaway) or, on POSIX, starts a session of its own.
- A run without its job (Windows: the job could not be made, e.g. inside a job that forbids it): the run goes on;
  its record says `"job": false` with `job_problem`, and the tool prints a warning the first time. An interrupted
  run's tree is then not ended whole, nor what a run leaves running.
- The tool killed outright: the load ends (below), the running run is not ended by the tool and runs to its own end.
  To find it: its pytest process has the run's basetemp in its command line (PowerShell: `Get-CimInstance
  Win32_Process | Where-Object CommandLine -match 'rep-3'`); ending that process (on Windows the interpreter, or its
  launcher) ends the rest through the job; on POSIX kill its process group (`kill -9 -<its pid>`). On POSIX the run
  is in a session of its own, so a kill of the tool's process group (the test lock's stop or timeout:
  `os.killpg(<pid>, SIGKILL)`) ends the tool and not the run. A SIGTERM to the tool is taken as an interruption:
  its handler stops the run as above; a SIGKILL leaves the run to its own end. On Windows the test lock's stop
  (`taskkill /T /F`, parent ids) takes the run with the tool.

Each run has its own short basetemp, `ROOT-<i>` (default ROOT `C:\\fal\\rep` on Windows, `<temp>/rep` elsewhere:
a long path makes Edge exit at once, .claude/rules/browser-tests.md). After a passed run it is removed; after a failed
one it is kept, and with it the failed test's `tmp_path` (pyproject's `tmp_path_retention_policy = "failed"`). pytest
empties an existing basetemp, so a ROOT that exists, or any `ROOT-<digits>` beside it (a former series' evidence), is
refused before anything starts and left as it is; so is a `--basetemp` among the pytest arguments.

`--load K` starts K processes that each keep one core busy (a Python loop) before the first run and stops them after
the last; also when the tool is interrupted (Ctrl+C; Ctrl+Break and SIGTERM are taken as the same), when a run
raises, and when the tool is killed: each load process reads its standard input, a pipe only the tool holds, and ends
when that pipe closes, which the system does when the tool's process ends however it ends (`TaskStop` of a harness,
`Stop-Process`, `kill -9`). Their command line carries the mark `flaky-repeat-load:<token>` (`summary.json`'s
`load_mark`), so they can be listed. On Windows a venv's `python.exe` is a launcher: each load is then two processes
with the mark (the launcher and the interpreter, which the launcher's job ends with it).

The load and the runs have the tool's priority. Under the test lock's shared lane that is below the normal priority:
the load and the test then share the cores as equals but give way to every process of normal priority on the PC, so
the pressure the test feels depends on what else runs; `--heavy` (normal priority, unless the user's state
`heavy-ok` tames it) is the lane for it, and it is right anyway because the load takes cores from every shared command
beside it.

What a rate from it means: k failed of n runs of the named tests alone, each in a fresh process (session fixtures
built cold every run), beside K spinning cores. It is not a run inside a parallel full pytest: there the test shares
its process with other files' tests and their leftover state (module globals, fixtures), the order of the files
changes from run to run, the other workers load memory, disk, sockets and browsers as well as cores, and the lock caps
each worker's threads (3). A failure that needs another test's state shows only there; one that needs a busy CPU
shows here.

Recorded in `--out DIR` (default: `ROOT-out-<YYYYmmdd-HHMMSS>` beside the basetemp root; an existing folder is
refused, as is one that is, lies in or holds the runs' folders): `run-<i>.log` with a run's full output and
`run-<i>.xml` its JUnit file (both kept for failed and "not run" runs, removed for passed ones unless `--keep-logs`),
and `summary.json` (written at the start and after each run): the command, the variables added and removed, the load
and its mark, the counts, each run (its number, "passed" / "failed" / "not run", pytest's exit status, the seconds,
the failed tests as JUnit names them, its log, JUnit file and basetemp and whether they were kept, `interrupted` for
the run an interruption stopped, `job`: on Windows whether it had its job, null elsewhere), the Python and the
platform, the start and end times. A run passed when pytest's exit status is 0; it failed when the status is 1 and
its JUnit file is complete and names a failed test or one in error (pytest finished its session with failures);
anything else is "not run" (no test collected, a usage error such
as an unknown node id, an internal error, an interruption, a process ended from outside, which on Windows also ends
with 1): counted apart, never as a pass or a failure.

Printed: a line per run as it ends (with the failed tests), then `k failed of n runs (load K)` (n: the runs that ran,
passed or failed), `, m not run` when there are any, and where the evidence is; every line that says how many runs
ran counts the same way. Exit status: 0 when every run ran (failed runs are the result, not an error of the tool), 2
when a run could not be run or started, the tool was interrupted, or the arguments are wrong (a `--basetemp`,
`--junitxml` or `--junit-xml` among the pytest arguments too: the tool gives each run its own). `--until-fail` stops
at the first failed run (to catch one, with its evidence) and says how many ran.

Traces of the pages (tests/browser_trace.py): `--env FINDALINE_TEST_TRACE=1` switches Playwright's tracing on in
the runs ("0", "off", "false", "no" or empty: off). A failed test then leaves a trace per browser context in its
run's kept basetemp, `ROOT-<i>/traces/` (`ROOT-<i>/popen-gwN/traces/` under `-n`), opened by
`python -m playwright show-trace <file>`; a passed run's go with its basetemp. A trace holds the pages' DOM and URLs,
so the switch stays off (one line on stderr) while a key the app puts into its pages is set: this tool removes
ESRI_API_KEY, and `--env ESRI_API_KEY=...` would keep the runs untraced. A traced rate is not comparable with an
untraced one: tracing takes screenshots and DOM snapshots at every step and so changes the timing (its costs: that
module's docstring). Measure the rate untraced, then catch a failure traced (`--until-fail`).

It does not go through the test lock itself: wrap it, with `--heavy` (see above). A browser test from PowerShell
(headless Edge prints an empty page when started from Git Bash), in the worktree:

    $env:ESRI_API_KEY = $null
    & C:\\...\\Find-a-Line\\.venv\\Scripts\\python.exe C:\\...\\Find-a-Line\\tools\\test_lock.py run --heavy -- `
        C:\\...\\Find-a-Line\\.venv\\Scripts\\python.exe tools\\flaky_repeat.py --runs 20 --load 4 `
        --basetemp C:\\fal\\rep-viewer -- tests/test_viewer.py::test_name -q

Then remove the kept `ROOT-<i>` folders and the out folder when read.
"""

import argparse
import json
import os
import platform
import re
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import time
import uuid
from datetime import datetime
from xml.etree import ElementTree

MARK = "flaky-repeat-load"  # the load processes' command line: MARK:<token>
DROPPED = ("ESRI_API_KEY", "PYTEST_XDIST_WORKER", "PYTEST_XDIST_WORKER_COUNT")
# A load process: one core busy until its standard input (a pipe only the tool holds) closes
LOAD_CODE = """import os, sys, threading
def _watch():
    try:
        sys.stdin.buffer.read()
    finally:
        os._exit(0)
threading.Thread(target=_watch, daemon=True).start()
while True:
    pass
"""
NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
OWN_OPTIONS = ("--basetemp", "--junitxml", "--junit-xml")  # pytest options the tool gives each run itself
WAIT_ROUND = 0.25  # seconds of one round of waiting for a run (run_once)
GRACE = 5.0  # seconds an interrupted run has for pytest's teardown before its tree is ended (stop_run)
# A run on Windows: `python -c RUN_BOOT <job file> <pytest arguments>`. Its interpreter joins a job of its own that
# ends every process still in it when the interpreter ends (kill on close; a process may leave it only by asking to,
# breakaway allowed but never silent), so what the run started cannot outlive it; and Ctrl+Break (the only console
# event that can be sent to one process group) is taken as Ctrl+C, so pytest's teardown runs. It writes "ok", or why
# it has no job, into the job file (read by job_state). Then pytest as `-m pytest` runs it.
RUN_BOOT = """import sys
_job_file = sys.argv.pop(1)
_state = 'no job: the boot stopped before it'
try:
    import ctypes, signal
    from ctypes import wintypes
    k = ctypes.WinDLL('kernel32', use_last_error=True)
    k.CreateJobObjectW.restype = wintypes.HANDLE
    class _Basic(ctypes.Structure):
        _fields_ = [('a', ctypes.c_int64), ('b', ctypes.c_int64), ('flags', wintypes.DWORD),
                    ('wmin', ctypes.c_size_t), ('wmax', ctypes.c_size_t), ('active', wintypes.DWORD),
                    ('affinity', ctypes.c_size_t), ('priority', wintypes.DWORD), ('scheduling', wintypes.DWORD)]
    class _Extended(ctypes.Structure):
        _fields_ = [('basic', _Basic), ('io', ctypes.c_uint64 * 6), ('pmem', ctypes.c_size_t),
                    ('jmem', ctypes.c_size_t), ('ppeak', ctypes.c_size_t), ('jpeak', ctypes.c_size_t)]
    _job = k.CreateJobObjectW(None, None)
    _info = _Extended()
    _info.basic.flags = 0x2000 | 0x800  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE | JOB_OBJECT_LIMIT_BREAKAWAY_OK
    if not (_job and k.SetInformationJobObject(_job, 9, ctypes.byref(_info), ctypes.sizeof(_info))
            and k.AssignProcessToJobObject(_job, wintypes.HANDLE(-1))):
        _state = f'no job: Windows error {ctypes.get_last_error()}'
    else:
        _state = 'ok'
    signal.signal(signal.SIGBREAK, signal.default_int_handler)
except Exception as e:
    _state = f'no job: {type(e).__name__}: {e}'
if _state != 'ok':
    print('flaky_repeat:', _state, file=sys.stderr)
try:
    with open(_job_file, 'w', encoding='utf-8') as f:
        f.write(_state)
except OSError:
    pass
import pytest
sys.exit(pytest.console_main())
"""


def default_root() -> str:
    return r"C:\fal\rep" if os.name == "nt" else os.path.join(tempfile.gettempdir(), "rep")


def env_pair(text: str):
    """`NAME=VALUE` as (name, value); an error names the name only, never the value."""
    name, sep, value = text.partition("=")
    if not sep or not NAME.fullmatch(name):
        raise argparse.ArgumentTypeError(f"expected NAME=VALUE with a variable's name, got the name {name!r}")
    return name, value


def run_folders(root: str) -> list:
    """`root` and the `root-<digits>` beside it that exist."""
    parent, base = os.path.split(os.path.abspath(root))
    found = [os.path.abspath(root)] if os.path.lexists(root) else []
    if os.path.isdir(parent):
        found += [os.path.join(parent, n) for n in sorted(os.listdir(parent))
                  if re.fullmatch(re.escape(base) + r"-\d+", n, flags=re.IGNORECASE)]
    return found


def child_env(added) -> dict:
    env = {k: v for k, v in os.environ.items() if k.upper() not in DROPPED}
    env.update(added)
    return env


def start_load(k: int, mark: str) -> list:
    return [subprocess.Popen([sys.executable, "-c", LOAD_CODE, mark], stdin=subprocess.PIPE,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) for _ in range(k)]


def stop_load(procs: list):
    for p in procs:
        try:
            p.stdin.close()
        except OSError:
            pass
        try:
            p.kill()
        except OSError:
            pass
    for p in procs:
        try:
            p.wait(timeout=30)
        except subprocess.TimeoutExpired:
            pass


def run_prefix(job_file: str) -> list:
    """The start of a run's command: on Windows the interpreter first joins a job of its own (RUN_BOOT, which says
    in `job_file` whether it has one), elsewhere `-m pytest` (the run gets a session of its own)."""
    return [sys.executable, "-c", RUN_BOOT, job_file] if os.name == "nt" else [sys.executable, "-m", "pytest"]


def job_state(job_file: str):
    """Whether a Windows run had its job: (True, None), (False, why), the file removed; (None, None) elsewhere."""
    if os.name != "nt":
        return None, None
    try:
        with open(job_file, encoding="utf-8") as f:
            text = f.read().strip()
        os.remove(job_file)
    except OSError:
        return False, "no job: the run did not say (no job file)"
    return (True, None) if text == "ok" else (False, text)


def _wait(child, seconds=None):
    """The child's exit status once it ends (None after `seconds`), waiting in rounds of WAIT_ROUND: on Windows a
    signal's handler runs only when a blocking wait returns."""
    end = None if seconds is None else time.monotonic() + seconds
    while end is None or time.monotonic() < end:
        try:
            return child.wait(timeout=WAIT_ROUND)
        except subprocess.TimeoutExpired:
            pass
    return child.poll()


def end_tree(child):
    """What is left of a run's tree ended: on POSIX its session's process group (it outlives its leader); on Windows
    the run's process (a venv launcher's job ends its interpreter, whose own job of RUN_BOOT ends the rest)."""
    if os.name == "nt":
        if child.poll() is None:
            child.kill()
    else:
        try:
            os.killpg(child.pid, signal.SIGKILL)
        except OSError:  # no process left in the group
            pass
    child.wait()


def stop_run(child):
    """An interrupted run asked to stop as a console would (Windows: Ctrl+Break to its process group, which RUN_BOOT
    takes as Ctrl+C; POSIX: SIGINT to its process group), so pytest's teardown runs; after GRACE seconds (or at a
    second interruption) its whole tree is ended."""
    try:
        try:
            if os.name == "nt":
                os.kill(child.pid, signal.CTRL_BREAK_EVENT)
            else:
                os.killpg(child.pid, signal.SIGINT)
        except OSError:  # no console to send it through, or the run already gone
            pass
        _wait(child, GRACE)
    except KeyboardInterrupt:
        pass
    finally:
        end_tree(child)


def run_once(command: list, env: dict, log_path: str):
    """One pytest process, its output into `log_path`: (its exit status, interrupted). After its end what it left
    running is ended. Interrupted (Ctrl+C, or a signal the tool takes as one) it is stopped by stop_run and
    (status, True) returned; any other exception stops it the same way and goes on."""
    group = ({"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP} if os.name == "nt"
             else {"start_new_session": True})
    with open(log_path, "wb") as log:
        child = subprocess.Popen(command, stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, env=env,
                                 **group)
        try:
            code = _wait(child)
        except KeyboardInterrupt:
            stop_run(child)
            return child.returncode, True
        except BaseException:
            stop_run(child)
            raise
        end_tree(child)
        return code, False


def junit_failures(path: str):
    """The tests a run's JUnit file names as failed or in error ("classname::name"), or None without a complete
    file (the run did not finish its session)."""
    try:
        root = ElementTree.parse(path).getroot()
    except (OSError, ElementTree.ParseError):
        return None
    return [f"{case.get('classname', '')}::{case.get('name', '')}" for case in root.iter("testcase")
            if case.find("failure") is not None or case.find("error") is not None]


def result_of(code, failures) -> str:
    """0: passed; 1 with failures in a complete JUnit file: failed (pytest finished its session with failures);
    anything else, also 1 from a process ended from outside: "not run"."""
    if code == 0:
        return "passed"
    return "failed" if code == 1 and failures else "not run"


def remove(path: str):
    """A folder removed (read-only files too); the error's text, or None."""
    def onexc(func, p, exc):
        os.chmod(p, stat.S_IWRITE)
        func(p)
    try:
        if os.path.lexists(path):
            shutil.rmtree(path, onexc=onexc)
        return None
    except OSError as e:
        return f"{type(e).__name__}: {e}"


def parse(argv):
    parser = argparse.ArgumentParser(
        prog="flaky_repeat.py", description=__doc__.strip().split("\n\n")[0],
        usage="%(prog)s --runs N [--load K] [--out DIR] [--basetemp ROOT] [--env NAME=VALUE]... [--until-fail] "
              "[--keep-logs] -- <pytest arguments>")
    parser.add_argument("--runs", type=int, required=True, metavar="N",
                        help="how many runs (each its own pytest process)")
    parser.add_argument("--load", type=int, default=0, metavar="K",
                        help="processes keeping one core busy each (default 0)")
    parser.add_argument("--out", metavar="DIR",
                        help="folder of summary.json and the logs (default: ROOT-out-<time>; must not exist)")
    parser.add_argument("--basetemp", default=default_root(), metavar="ROOT",
                        help=f"root of the runs' basetemps ROOT-<i> (default {default_root()}; must not exist)")
    parser.add_argument("--env", type=env_pair, action="append", default=[], metavar="NAME=VALUE",
                        help="a variable added to each run's environment (repeatable; its value never printed)")
    parser.add_argument("--until-fail", action="store_true", help="stop at the first failed run")
    parser.add_argument("--keep-logs", action="store_true", help="keep the logs of passed runs too")
    argv = list(sys.argv[1:] if argv is None else argv)
    if "--" in argv:
        at = argv.index("--")
        own, tests = argv[:at], argv[at + 1:]
    else:
        own, tests = argv, []
    args = parser.parse_args(own)
    if not tests:
        parser.error("no pytest arguments: give them after `--`")
    for option in OWN_OPTIONS:
        if any(a == option or a.startswith(option + "=") for a in tests):
            parser.error(f"{option} among the pytest arguments: the tool gives each run its own")
    if args.runs < 1:
        parser.error("--runs must be at least 1")
    if args.load < 0:
        parser.error("--load must be 0 or more")
    args.basetemp = os.path.abspath(args.basetemp)
    existing = run_folders(args.basetemp)
    if existing:
        parser.error(f"refused: {existing[0]} exists (pytest would empty it); remove it or name another --basetemp")
    if args.out is None:
        args.out = f"{args.basetemp}-out-{datetime.now():%Y%m%d-%H%M%S}"
    args.out = os.path.abspath(args.out)
    if os.path.lexists(args.out):
        parser.error(f"refused: {args.out} exists; name another --out")
    if overlaps(args.out, args.basetemp):
        parser.error(f"refused: --out {args.out} is, lies in or holds the runs' folders {args.basetemp}-<i>")
    return args, tests


def _within(path: str, folder: str) -> bool:
    path, folder = os.path.normcase(path), os.path.normcase(folder)
    try:
        return os.path.commonpath([path, folder]) == folder
    except ValueError:  # other drives
        return False


def overlaps(out: str, root: str) -> bool:
    """`out` is the root or a `root-<digits>` folder, lies inside one, or holds the root's folder (and so them all)."""
    parent, base = os.path.split(root)
    if _within(parent, out):
        return True
    if not _within(out, parent) or os.path.normcase(out) == os.path.normcase(parent):
        return False
    first = os.path.relpath(out, parent).split(os.sep)[0]
    return re.fullmatch(re.escape(base) + r"(-\d+)?", first, flags=re.IGNORECASE) is not None


def main(argv=None) -> int:
    args, tests = parse(argv)
    added = dict(args.env)
    os.makedirs(args.out)
    os.makedirs(os.path.dirname(args.basetemp), exist_ok=True)
    mark = f"{MARK}:{uuid.uuid4().hex[:12]}"
    job_files = os.path.join(args.out, "run-<i>.job")
    shown = [{RUN_BOOT: "<RUN_BOOT>"}.get(a, a) for a in run_prefix(job_files)] + ["-p", "no:cacheprovider"]
    summary = {
        "command": shown + ["--basetemp", args.basetemp + "-<i>", "--junitxml", os.path.join(args.out, "run-<i>.xml")]
        + tests, "cwd": os.getcwd(),
        "env_added": sorted(added), "env_removed": list(DROPPED), "load": args.load,
        "load_mark": mark if args.load else None, "runs_planned": args.runs, "until_fail": args.until_fail,
        "basetemp_root": args.basetemp, "out": args.out, "python": sys.version.split()[0],
        "executable": sys.executable, "platform": platform.platform(),
        "started": datetime.now().astimezone().isoformat(timespec="seconds"), "ended": None,
        "counts": {"runs": 0, "passed": 0, "failed": 0, "not_run": 0}, "runs": [],
        "interrupted": False, "stopped_at_first_failure": False}

    def write():
        with open(os.path.join(args.out, "summary.json"), "w", encoding="utf-8") as f:
            json.dump(summary, f, indent=1)

    write()
    names = ", ".join(sorted(added)) or "none"
    print(f"{args.runs} runs of pytest {' '.join(tests)} (load {args.load}; variables added: {names}); "
          f"basetemps {args.basetemp}-<i>; out {args.out}", flush=True)
    env = child_env(added)
    counts = summary["counts"]

    def ran() -> str:
        """How many runs ran (passed or failed), with the "not run" apart: the words of every line."""
        text = f"{counts['runs']} runs ran"
        return text + (f", {counts['not_run']} not run" if counts["not_run"] else "")

    load = []
    i = 0
    warned = False
    try:
        load = start_load(args.load, mark)
        for i in range(1, args.runs + 1):
            basetemp = f"{args.basetemp}-{i}"
            log = os.path.join(args.out, f"run-{i}.log")
            xml = os.path.join(args.out, f"run-{i}.xml")
            job_file = os.path.join(args.out, f"run-{i}.job")
            command = run_prefix(job_file) + ["-p", "no:cacheprovider", "--basetemp", basetemp, "--junitxml", xml]
            t0 = time.monotonic()
            try:
                code, interrupted = run_once(command + tests, env, log)
            except OSError as e:  # the run could not be started, or its log not opened
                summary["error"] = f"run {i} could not be started: {type(e).__name__}: {e}"
                print(summary["error"], flush=True)
                break
            seconds = round(time.monotonic() - t0, 2)
            failures = junit_failures(xml)
            result = "not run" if interrupted else result_of(code, failures)
            record = {"run": i, "result": result, "exit_status": code, "seconds": seconds,
                      "failed_tests": (failures or []) if result == "failed" else [], "log": log, "log_kept": True,
                      "junit": xml, "basetemp": basetemp, "basetemp_kept": os.path.isdir(basetemp)}
            if interrupted:
                record["interrupted"] = True
            record["job"], why = job_state(job_file)
            if why:
                record["job_problem"] = why
                if not warned:
                    warned = True
                    print(f"warning: run {i} had no job of its own ({why}): an interrupted run's tree may not be "
                          "ended whole, and what a run leaves running is not ended with it", flush=True)
            if result == "passed":
                errors = [remove(basetemp)]
                record["basetemp_kept"] = os.path.isdir(basetemp)
                if not args.keep_logs:
                    for path in (log, xml):
                        try:
                            if os.path.lexists(path):
                                os.remove(path)
                        except OSError as e:
                            errors.append(f"{type(e).__name__}: {e}")
                    record["log_kept"] = os.path.exists(log)
                if any(errors):  # noted, not counted: the run passed
                    record["cleanup_error"] = "; ".join(e for e in errors if e)
                counts["passed"] += 1
            elif result == "failed":
                counts["failed"] += 1
            else:
                counts["not_run"] += 1
            counts["runs"] = counts["passed"] + counts["failed"]
            summary["runs"].append(record)
            write()
            text = f"run {i} of {args.runs}: " + ("interrupted, not run" if interrupted else result)
            if result != "passed":
                text += f" (exit status {code})"
            text += f" in {seconds:.1f} s"
            if record["failed_tests"]:
                text += "; failed: " + ", ".join(record["failed_tests"])
            if record["log_kept"]:
                text += f"; log {log}"
            if result != "passed" and record["basetemp_kept"]:
                text += f"; basetemp kept {basetemp}"
            if record.get("cleanup_error"):
                text += f"; not removed: {record['cleanup_error']}"
            print(text, flush=True)
            if interrupted:
                raise KeyboardInterrupt
            if result == "failed" and args.until_fail:
                summary["stopped_at_first_failure"] = True
                print(f"stopped at the first failed run (run {i} of {args.runs}): {ran()}", flush=True)
                break
    except KeyboardInterrupt:
        summary["interrupted"] = True
        where = f"in run {i} of {args.runs}" if i else "before the first run"
        print(f"interrupted {where}: {ran()}", flush=True)
    finally:
        stop_load(load)
        summary["ended"] = datetime.now().astimezone().isoformat(timespec="seconds")
        write()
    line = f"{counts['failed']} failed of {counts['runs']} runs (load {args.load})"
    if counts["not_run"]:
        line += f", {counts['not_run']} not run"
    print(f"{line}; evidence in {args.out}", flush=True)
    return 2 if counts["not_run"] or summary["interrupted"] or summary.get("error") else 0


def _interrupt(signum, frame):
    raise KeyboardInterrupt


if __name__ == "__main__":
    for _stream in (sys.stdout, sys.stderr):  # redirected output in UTF-8, not the Windows code page (a test's
        if hasattr(_stream, "reconfigure"):   # name may hold any character); progress.utf8_output's two lines,
            _stream.reconfigure(encoding="utf-8", errors="replace")  # the tool imports nothing of the repo
    for _name in ("SIGBREAK", "SIGTERM"):  # Ctrl+Break (Windows) and a polite stop: the same as Ctrl+C
        if hasattr(signal, _name):
            signal.signal(getattr(signal, _name), _interrupt)
    sys.exit(main())
