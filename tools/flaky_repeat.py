"""
Run by hand: one test (or several) N times, each run its own pytest process, one after another, optionally beside
a CPU load, and count how many runs failed, keeping each failed run's evidence. It gives a failure rate in the words
docs/known-bugs.md uses ("5 failed of 46 runs (load 4)"). Standard library only.

    python tools/flaky_repeat.py --runs N [--load K] [--out DIR] [--basetemp ROOT] [--env NAME=VALUE]...
                                 [--until-fail] [--keep-logs] -- <pytest arguments: node ids, options>

Each run is `<this Python> -m pytest -p no:cacheprovider --basetemp ROOT-<i> <pytest arguments>`, in the current
folder (run it from the worktree whose tests are meant). The run's environment is the tool's, without
`ESRI_API_KEY` (it fails tests of a full suite), `PYTEST_XDIST_WORKER` and `PYTEST_XDIST_WORKER_COUNT` (a nested
pytest started from an xdist worker would take itself for one), with each `--env NAME=VALUE` added (for a switch a
test reads, such as a later tracing switch). No value of the environment is printed or recorded: the summary names
the variables added and removed, never their values.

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
with the mark (the launcher and the interpreter, which the launcher's job ends with it). The tool ends a running
pytest child itself when it is interrupted; when the tool is killed outright, its running pytest child (and any
browser that child started) is not ended by the tool: it runs to its own end (the test lock's stop ends the whole
tree).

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
refused): `run-<i>.log` with a run's full output (kept for failed and "not run" runs, removed for passed ones unless
`--keep-logs`), and `summary.json` (written at the start and after each run): the command, the variables added and
removed, the load and its mark, the counts, each run (its number, "passed" / "failed" / "not run", pytest's exit
status, the seconds, its log and basetemp and whether each was kept), the Python and the platform, the start and end
times. pytest's exit status 0 is a pass, 1 a failure, anything else (no test collected, a usage error such as an
unknown node id, an internal error, an interruption) "not run": counted apart, never as a pass.

Printed: a line per run as it ends, then `k failed of n runs (load K)` (n: the runs that ran), `, m not run` when
there are any, and where the evidence is. Exit status: 0 when every run ran (failed runs are the result, not an error
of the tool), 2 when a run could not be run, the tool was interrupted, or the arguments are wrong. `--until-fail`
stops at the first failed run (to catch one, with its evidence) and says how many ran.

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
WAIT_ROUND = 0.25  # seconds of one round of waiting for a run (run_once)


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


def run_once(command: list, env: dict, log_path: str) -> int:
    """One pytest process, its output into `log_path`: its exit status. Interrupted, it ends the child first. The wait
    is in short rounds: on Windows a signal's handler runs only when a blocking wait returns, so a child that outlives
    a Ctrl+Break would hold the interruption until its own end."""
    with open(log_path, "wb") as log:
        child = subprocess.Popen(command, stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, env=env)
        try:
            while True:
                try:
                    return child.wait(timeout=WAIT_ROUND)
                except subprocess.TimeoutExpired:
                    pass
        except BaseException:
            child.kill()
            child.wait()
            raise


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
    if any(a == "--basetemp" or a.startswith("--basetemp=") for a in tests):
        parser.error("--basetemp among the pytest arguments: the tool gives each run its own (use its --basetemp)")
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
    return args, tests


def main(argv=None) -> int:
    args, tests = parse(argv)
    added = dict(args.env)
    os.makedirs(args.out)
    os.makedirs(os.path.dirname(args.basetemp), exist_ok=True)
    mark = f"{MARK}:{uuid.uuid4().hex[:12]}"
    base = [sys.executable, "-m", "pytest", "-p", "no:cacheprovider"]
    summary = {
        "command": base + ["--basetemp", args.basetemp + "-<i>"] + tests, "cwd": os.getcwd(),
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
    load = []
    try:
        load = start_load(args.load, mark)
        for i in range(1, args.runs + 1):
            basetemp = f"{args.basetemp}-{i}"
            log = os.path.join(args.out, f"run-{i}.log")
            t0 = time.monotonic()
            code = run_once(base + ["--basetemp", basetemp] + tests, env, log)
            seconds = round(time.monotonic() - t0, 2)
            result = {0: "passed", 1: "failed"}.get(code, "not run")
            record = {"run": i, "result": result, "exit_status": code, "seconds": seconds, "log": log,
                      "log_kept": True, "basetemp": basetemp, "basetemp_kept": os.path.isdir(basetemp)}
            if result == "passed":
                error = remove(basetemp)
                record["basetemp_kept"] = os.path.isdir(basetemp)
                if error:
                    record["cleanup_error"] = error  # noted, not counted: the run passed
                if not args.keep_logs:
                    try:
                        os.remove(log)
                        record["log_kept"] = False
                    except OSError as e:
                        error = f"{error}; " if error else ""
                        record["cleanup_error"] = f"{error}{type(e).__name__}: {e}"
                counts["passed"] += 1
            elif result == "failed":
                counts["failed"] += 1
            else:
                counts["not_run"] += 1
            counts["runs"] = counts["passed"] + counts["failed"]
            summary["runs"].append(record)
            write()
            text = f"run {i} of {args.runs}: {result}"
            if result != "passed":
                text += f" (exit status {code})"
            text += f" in {seconds:.1f} s"
            if record["log_kept"]:
                text += f"; log {log}"
            if result != "passed" and record["basetemp_kept"]:
                text += f"; basetemp kept {basetemp}"
            if record.get("cleanup_error"):
                text += f"; not removed: {record['cleanup_error']}"
            print(text, flush=True)
            if result == "failed" and args.until_fail:
                summary["stopped_at_first_failure"] = True
                print(f"stopped at the first failed run: {i} of {args.runs} planned runs ran", flush=True)
                break
    except KeyboardInterrupt:
        summary["interrupted"] = True
        print(f"interrupted after {len(summary['runs'])} runs", flush=True)
    finally:
        stop_load(load)
        summary["ended"] = datetime.now().astimezone().isoformat(timespec="seconds")
        write()
    line = f"{counts['failed']} failed of {counts['runs']} runs (load {args.load})"
    if counts["not_run"]:
        line += f", {counts['not_run']} not run"
    print(f"{line}; evidence in {args.out}", flush=True)
    return 2 if counts["not_run"] or summary["interrupted"] else 0


def _interrupt(signum, frame):
    raise KeyboardInterrupt


if __name__ == "__main__":
    for _name in ("SIGBREAK", "SIGTERM"):  # Ctrl+Break (Windows) and a polite stop: the same as Ctrl+C
        if hasattr(signal, _name):
            signal.signal(getattr(signal, _name), _interrupt)
    sys.exit(main())
