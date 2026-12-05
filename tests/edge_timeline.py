"""A timeline of one headless Edge launch of a 3D page test, taken on the test server's real clock.

Why: CI's ring job (tests/test_view3d_ring.py) runs three Edge launches; of 230 since 2026-11-14, 41 % ran into the
1 500 s ceiling while a healthy one takes 16 to 60 s, on the same runners (local/ring-stall-2026-12-05/plan.md). A
stopped Edge prints nothing and the page's clock is virtual, so nothing said where the time went: slow frames, frames
that stopped, polls held by a request that never ended, or a result written and Edge never ending.

What it records:
- **`Recorder`**, around the test server's ASGI app (`test_web._server(..., wrap=recorder.wrap)`): every HTTP
  request's start and end (`time.monotonic()`), its path and status; the query only of `stubs.js` requests, which
  carry the page's state (`test_view3d.UNTIL_JS`'s polls: `p f r t d v`; the ring script's `mark=result`); every
  other query is dropped (a token may be in it). No I/O per request: an append to a list.
- **`run_edge`**: Edge started as `subprocess.run(command, capture_output=True, text=True, encoding="utf-8",
  timeout=seconds)` starts it, stopped at the ceiling as it stops it (only the process it started is killed, the
  pipes drained, the same `TimeoutExpired` raised again); beside it stamps of the start, the kill and the end, the
  `msedge.exe` processes alive before the launch (counts by kind, and how many under pytest's basetemp: left by an
  earlier launch), and every 10 s the CPU seconds of the launched process and its descendants by kind (`--type=`)
  and of pytest's own process (the server runs in it), read with psutil.
- **`run_real`** (PROBE, branch ring-stall-probe, round 2): the same page in headless Edge through Playwright in real
  time, with the same block and stamps of its own (see its docstring).

What it never does: change anything of a launch (the command line, the ceiling, the way Edge is stopped, the page's
requests); end a process it did not start; print or store a process's command line or path (the user's own browser
runs on the same PC); write a file unless FINDALINE_EDGE_TIMELINE names a folder (then one gzip-compressed JSON file
per launch with the raw records, `<label>-<n>.json.gz`). A fault of the timeline itself is printed and swallowed, never raised in place of the launch's own
result.

What it prints, at the end of every launch, also when the ceiling raised: one block (`summary`) between the lines
`EDGE-TIMELINE <label> <seconds> s` and `EDGE-TIMELINE end`, plain ASCII, all times in seconds from the launch's
start: the stamps, the polls per script, a table by minute, the phases with seconds per completed poll, the requests
still open at the kill (or Edge's end) and the slow ones, the CPU seconds by kind of process."""

import asyncio
import bisect
import collections
import gzip
import html
import json
import math
import os
import re
import subprocess
import sys
import threading
import time
from typing import Dict, List, NamedTuple, Optional, Sequence
from urllib.parse import parse_qs

import psutil

RING_PATH = "/runs/view3dtest/ring/"
IMG_PATH = "/runs/view3dtest/img/"
SAMPLE_SECONDS = 10.0  # a stored sample
READ_SECONDS = 5.0  # a read of Edge's processes (and one 1 s after the start)
SLOW_SECONDS = 10.0
LISTED = 20
STATE_KEYS = "pfrtdv"
_PS_ERRORS = (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess)


class Request(NamedTuple):
    """One request as the recorder saw it: monotonic start and end (None: still open), path, the query of a
    `stubs.js` request (None for every other path), the response's status (None: not started)."""
    start: float
    end: Optional[float]
    path: str
    query: Optional[str]
    status: Optional[int]


class _Live:
    __slots__ = ("start", "end", "path", "query", "status")

    def __init__(self, start, path, query):
        self.start, self.end, self.path, self.query, self.status = start, None, path, query, None


HOLD_SECONDS = 30.0


async def _hold(receive, send):
    """PROBE: waits until the client went away (the page aborted the request when its frame came) or HOLD_SECONDS,
    then answers an empty 204 (ignored when nobody is left to read it)."""
    deadline = time.monotonic() + HOLD_SECONDS
    while True:
        left = deadline - time.monotonic()
        if left <= 0:
            break
        try:
            message = await asyncio.wait_for(receive(), left)
        except asyncio.TimeoutError:
            break
        if message.get("type") == "http.disconnect":
            break
    try:
        await send({"type": "http.response.start", "status": 204, "headers": []})
        await send({"type": "http.response.body", "body": b""})
    except Exception:
        pass


class Recorder:
    """Records every HTTP request of the ASGI app it wraps; `requests()` is a snapshot, safe from another thread."""

    def __init__(self):
        self._lock = threading.Lock()
        self._live: List[_Live] = []

    def wrap(self, app):
        async def recorded(scope, receive, send):
            if scope.get("type") != "http":  # lifespan (the scheduler's start) and websockets pass untouched
                return await app(scope, receive, send)
            path = sys.intern(scope.get("path") or "")
            last = path.rsplit("/", 1)[-1]
            query = scope.get("query_string", b"").decode("latin-1") if last in ("stubs.js", "hold") else None
            live = _Live(time.monotonic(), path, query)
            with self._lock:
                self._live.append(live)

            async def sending(message):
                kind = message.get("type")
                if kind == "http.response.start":
                    live.status = message.get("status")
                await send(message)
                if live.end is None and ((kind == "http.response.body" and not message.get("more_body", False))
                                         or kind in ("http.response.pathsend", "http.response.zerocopysend")):
                    live.end = time.monotonic()

            if last == "hold":  # PROBE (FINDALINE_RING_PROBE=hold): a poll's held request, answered here, not by the app
                try:
                    await _hold(receive, sending)
                finally:
                    if live.end is None:
                        live.end = time.monotonic()
                return
            try:
                return await app(scope, receive, sending)
            finally:
                if live.end is None:
                    live.end = time.monotonic()
        return recorded

    def requests(self) -> List[Request]:
        with self._lock:
            return [Request(r.start, r.end, r.path, r.query, r.status) for r in self._live]


def kind_of(cmdline, utility_split: bool = True) -> str:
    """An Edge process's kind from its command line: browser (no --type), gpu-process, renderer, network (a utility
    process of the network service) or utility (with utility_split False: both utility), other."""
    kind = next((a[len("--type="):] for a in cmdline if a.startswith("--type=")), None)
    if kind is None:
        return "browser"
    if kind in ("gpu-process", "renderer"):
        return kind
    if kind == "utility":
        sub = next((a for a in cmdline if a.startswith("--utility-sub-type=")), "")
        return "network" if utility_split and "network" in sub.lower() else "utility"
    return "other"


def _under(path: str, folder: str) -> bool:
    a, b = os.path.normcase(os.path.abspath(path)), os.path.normcase(os.path.abspath(folder))
    return a == b or a.startswith(b.rstrip(os.sep) + os.sep)


def edge_census(basetemp=None) -> dict:
    """The msedge.exe processes alive on the machine, counted by kind, and how many have a --user-data-dir under
    `basetemp` (None: not counted). Counts only: no command line or path leaves this function."""
    kinds: Dict[str, int] = collections.Counter()
    ours = 0
    for process in psutil.process_iter(["name"]):
        try:
            if (process.info.get("name") or "").lower() not in ("msedge.exe", "msedge"):
                continue
            cmdline = process.cmdline()
        except _PS_ERRORS:
            kinds["unreadable"] += 1
            continue
        kinds[kind_of(cmdline, utility_split=False)] += 1
        profile = next((a.split("=", 1)[1] for a in cmdline if a.startswith("--user-data-dir=")), None)
        if basetemp is not None and profile and _under(profile.strip('"'), str(basetemp)):
            ours += 1
    return {"kinds": dict(kinds), "total": sum(kinds.values()), "under_basetemp": ours if basetemp is not None else None}


class _Sampler(threading.Thread):
    """The CPU seconds of the launched process and its descendants (kept by pid and start time, so those left after
    the root ended are still read, and a reused pid never is) and of this process. Found and read at once, 1 s after
    the start (so a short launch still shows the children) and then every READ_SECONDS; every SAMPLE_SECONDS a read
    is also stored as a sample, and one more when the launch ends. The last value seen per process counts. A read
    walks the process table (about 20 ms with 550 processes) in pytest's process, which serves the page: hence 5 s,
    not every second. Touches no Popen object: psutil by pid only. Notes when the root process ended (Windows: a
    wait on its handle, which reaps nothing; elsewhere a poll every half second, never waitpid, which would take
    Popen's exit status)."""

    def __init__(self, pid: int):
        super().__init__(daemon=True, name="edge-timeline")
        self.pid = pid
        self.stopping = threading.Event()
        self.known: Dict[tuple, list] = {}  # (pid, create time) -> [psutil.Process, kind, last CPU s, still read]
        self.samples: List[dict] = []
        self.root_ended: Optional[float] = None
        self.left = 0  # of the known processes, those alive at the last sample
        self.me = psutil.Process()

    def _cpu(self, process) -> Optional[float]:
        try:
            t = process.cpu_times()
            return t.user + t.system
        except _PS_ERRORS:
            return None

    def _sample(self, root):
        self._read(root)
        self.samples.append({"t": time.monotonic(), "pytest": self._cpu(self.me),
                             "pids": {f"{k[0]}-{k[1]:.3f}": [e[1], round(e[2], 3)] for k, e in self.known.items()}})

    def _read(self, root):
        """New descendants found (while the root lives) and every known process's CPU seconds read (a process that
        ends between two reads keeps the value of the read before)."""
        found = []
        if root is not None and self.root_ended is None:
            try:
                found = [root] + root.children(recursive=True)
            except _PS_ERRORS:
                found = [root]
        for process in found:
            try:
                key = (process.pid, process.create_time())
                if key not in self.known:
                    self.known[key] = [process, kind_of(process.cmdline()), 0.0, True]
            except _PS_ERRORS:
                pass
        alive = 0
        for entry in self.known.values():
            if not entry[3]:
                continue
            # is_running() compares the start time: an ended process's pid taken by another is never read again
            try:
                running = entry[0].is_running()
            except _PS_ERRORS:
                running = False
            cpu = self._cpu(entry[0]) if running else None
            if cpu is None:
                entry[3] = False
            else:
                entry[2] = cpu
                alive += 1
        self.left = alive

    def _wait(self, root, deadline):
        """Until the monotonic `deadline` or the stop, noting the root's end on the way."""
        while not self.stopping.is_set():
            left = deadline - time.monotonic()
            if left <= 0:
                return
            if root is None or self.root_ended is not None:
                self.stopping.wait(min(left, 1.0))
                continue
            try:
                if os.name == "nt":
                    root.wait(timeout=min(left, 1.0))
                    self.root_ended = time.monotonic()
                else:
                    gone = not root.is_running() or root.status() == psutil.STATUS_ZOMBIE
                    if gone:
                        self.root_ended = time.monotonic()
                    else:
                        self.stopping.wait(min(left, 0.5))
            except psutil.TimeoutExpired:
                pass
            except _PS_ERRORS:
                self.root_ended = time.monotonic()

    def run(self):
        try:
            try:
                root = psutil.Process(self.pid)
            except _PS_ERRORS:
                root = None
            start = time.monotonic()
            self._sample(root)
            n = 0
            while True:
                at = 1.0 if n == 0 else READ_SECONDS * n  # 1, 5, 10, 15, ... s after the start
                self._wait(root, start + at)
                if self.stopping.is_set():
                    break
                if n and at % SAMPLE_SECONDS == 0:
                    self._sample(root)
                else:
                    self._read(root)
                n += 1
            self._sample(root)  # the launch ended: the last values
        except Exception as e:  # the timeline only watches: a fault here never reaches the launch
            print(f"EDGE-TIMELINE sampler failed: {type(e).__name__}: {e}", file=sys.stderr)

    def stop(self):
        self.stopping.set()
        self.join(5)


def cpu_by_kind(samples: List[dict]) -> Dict[str, float]:
    """The last CPU seconds seen per pid, summed by kind."""
    last: Dict[str, list] = {}
    for sample in samples:
        last.update(sample["pids"])
    out: Dict[str, float] = collections.defaultdict(float)
    for kind, cpu in last.values():
        out[kind] += cpu
    return dict(out)


_runs = collections.Counter()


def _write_raw(label: str, raw: dict):
    folder = os.environ.get("FINDALINE_EDGE_TIMELINE")
    if not folder:
        return None
    os.makedirs(folder, exist_ok=True)
    safe = re.sub(r"[^A-Za-z0-9._-]", "_", label) or "edge"
    n = _runs[safe]
    while True:
        n += 1
        path = os.path.join(folder, f"{safe}-{n}.json.gz")
        if not os.path.exists(path):
            break
    _runs[safe] = n
    with gzip.open(path, "wt", encoding="utf-8") as f:  # about 38 MB of JSON at a 1 500 s ceiling before
        json.dump(raw, f, separators=(",", ":"))
    return path


def run_edge(command, seconds, recorder: Optional[Recorder] = None, label: str = "", basetemp=None,
             probe: Optional[str] = None) -> str:
    """Edge's stdout, as `subprocess.run(command, capture_output=True, text=True, encoding="utf-8",
    timeout=seconds).stdout` gives it, also at the ceiling (CPython's run mirrored: kill of the one process started,
    the pipes drained, the same TimeoutExpired raised); the timeline printed at the end in every case. `basetemp`:
    pytest's basetemp, for the count of Edge processes an earlier launch of the tests left (None: not counted)."""
    stamps: Dict[str, Optional[float]] = {"census": time.monotonic(), "start": time.monotonic()}
    sampler = None
    census = None
    pytest_cpu = None
    try:
        try:
            census = edge_census(basetemp)
            t = psutil.Process().cpu_times()
            pytest_cpu = t.user + t.system
        except Exception as e:
            print(f"EDGE-TIMELINE census failed: {type(e).__name__}: {e}", file=sys.stderr)
        stamps["start"] = time.monotonic()  # the launch's start: right before Popen, after the census
        with subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                              encoding="utf-8") as process:
            stamps["popen"] = time.monotonic()
            try:
                sampler = _Sampler(process.pid)
                sampler.start()
            except Exception as e:
                sampler = None
                print(f"EDGE-TIMELINE sampler not started: {type(e).__name__}: {e}", file=sys.stderr)
            try:
                stdout, _ = process.communicate(None, timeout=seconds)
            except subprocess.TimeoutExpired as exc:
                stamps["kill"] = time.monotonic()
                process.kill()
                if os.name == "nt":
                    exc.stdout, exc.stderr = process.communicate()
                else:
                    process.wait()
                stamps["ended"] = time.monotonic()
                raise
            except:  # noqa: E722 (as subprocess.run: KeyboardInterrupt too)
                process.kill()
                raise
            stamps["ended"] = time.monotonic()
            process.poll()
        return stdout
    finally:
        stamps["return"] = time.monotonic()
        _report(label, recorder, stamps, sampler, pytest_cpu, census, probe)


def _report(label, recorder, stamps, sampler, pytest_cpu, census, probe, cpu_note=None, notes=()):
    """The end of a launch for run_edge and run_real: the sampler stopped, the block printed, the raw file written;
    a fault here is printed and swallowed."""
    try:
        if sampler is not None:
            sampler.stop()
        samples = sampler.samples if sampler is not None else []
        if sampler is not None and sampler.root_ended is not None:
            stamps["root_ended"] = sampler.root_ended
        requests = recorder.requests() if recorder is not None else []
        t = psutil.Process().cpu_times()
        cpu = {"kinds": cpu_by_kind(samples),
               "pytest": (t.user + t.system - pytest_cpu) if pytest_cpu is not None else None,
               "samples": len(samples), "left": sampler.left if sampler is not None else None}
        if cpu_note:
            cpu["note"] = cpu_note
        cpus = (psutil.cpu_count(), psutil.cpu_count(logical=False))
        print(summary(label, requests, stamps, cpu, census, cpus, probe, notes), flush=True)
        t0 = stamps["start"]
        compact = [[round(r.start - t0, 4), None if r.end is None else round(r.end - t0, 4), r.path, r.query,
                    r.status] for r in requests]
        raw = {"label": label, "probe": probe, "stamps": stamps, "census": census, "cpu": cpu, "cpus": cpus,
               "samples": samples, "requests": compact,
               "requests_fields": "start end (s from the launch's start) path query status"}
        if notes:
            raw["notes"] = list(notes)
        _write_raw(label, raw)
    except Exception as e:  # the timeline only watches: never in place of the launch's own result
        print(f"EDGE-TIMELINE failed: {type(e).__name__}: {e}", flush=True)


# PROBE real: what WebGL draws with, from a canvas made for the question (None when it cannot be read)
RENDERER_JS = """() => {
  try {
    const gl = document.createElement("canvas").getContext("webgl");
    const info = gl && gl.getExtension("WEBGL_debug_renderer_info");
    return info ? String(gl.getParameter(info.UNMASKED_RENDERER_WEBGL)) : null;
  } catch (e) { return null; }
}"""
BROWSER_NAMES = ("msedge.exe", "msedge")


def _edges_below() -> Dict[tuple, psutil.Process]:
    """The msedge processes among this process's descendants: (pid, create time) -> process."""
    out = {}
    for process in psutil.Process().children(recursive=True):
        try:
            if process.name().lower() in BROWSER_NAMES:
                out[(process.pid, process.create_time())] = process
        except _PS_ERRORS:
            pass
    return out


def _own_edges(before: Dict[tuple, psutil.Process], own: Dict[tuple, psutil.Process]) -> None:
    """Adds to `own` the msedge processes among this process's descendants that were not in `before` (by pid and
    create time): this launch's, the browser's children that came since included."""
    for key, process in _edges_below().items():
        if key not in before:
            own.setdefault(key, process)


def _kill_own(own: Dict[tuple, psutil.Process]) -> None:
    """Kills this launch's own msedge processes, the browser process first; psutil checks a process's create time
    before the kill, so a pid taken by another process since is never touched."""
    def is_root(process):
        try:
            return kind_of(process.cmdline()) == "browser"
        except _PS_ERRORS:
            return False
    for process in sorted(own.values(), key=lambda p: not is_root(p)):
        try:
            process.kill()
        except _PS_ERRORS:
            pass


def run_real(url, seconds, recorder: Optional[Recorder] = None, label: str = "", basetemp=None,
             probe: Optional[str] = None, window=(1200, 800), margin: float = 60.0) -> str:
    """PROBE real: the page in headless Edge through Playwright, in real time (no virtual time budget, no dump of
    the DOM by Edge): the page's HTML once #ring and then #result are attached (and the recorder holds the ring
    script's mark=result, at most 30 s more), as run_edge returns Edge's stdout. At the ceiling (`seconds` from the
    start, for the page's load and both selectors) the browser is closed and subprocess.TimeoutExpired raised, as
    from run_edge. A watchdog bounds the calls that have no timeout of their own (the page's content, evaluate, the
    close): at `seconds` + `margin` after the start it kills this launch's own msedge processes (new against those
    among this process's descendants before the launch, by pid and create time; never another), and whatever
    Playwright call then fails counts as the ceiling. The timeline is printed in every case, with the stamps `ring`
    and `result` (each selector found) and `watchdog` (when it fired), the renderer WebGL reports and how many of
    the launch's own processes still ran 3 s after the close. No outside host: the launch and its page go through
    the wrappers that tests/browser_hosts.py installs (registered by tests/conftest.py)."""
    stamps: Dict[str, Optional[float]] = {"census": time.monotonic(), "start": time.monotonic()}
    sampler = None
    census = None
    pytest_cpu = None
    before: Dict[tuple, psutil.Process] = {}
    own: Dict[tuple, psutil.Process] = {}
    cpu_note = None
    renderer = "-"
    left = None
    extra: List[str] = []
    fired = threading.Event()
    watchdog = None
    try:
        try:
            census = edge_census(basetemp)
            before = _edges_below()
            t = psutil.Process().cpu_times()
            pytest_cpu = t.user + t.system
        except Exception as e:
            print(f"EDGE-TIMELINE census failed: {type(e).__name__}: {e}", file=sys.stderr)
        from playwright.sync_api import TimeoutError as PlaywrightTimeout, sync_playwright
        stamps["start"] = time.monotonic()  # before Playwright starts, after the census
        left_s = lambda: seconds - (time.monotonic() - stamps["start"])  # noqa: E731
        remaining = lambda: max(1.0, left_s()) * 1000  # noqa: E731 (ms; Playwright reads 0 as no timeout)

        def fire():
            stamps["watchdog"] = time.monotonic()
            fired.set()
            try:
                _own_edges(before, own)  # the browser's children that came since the launch
            except Exception:
                pass
            _kill_own(own)

        timed_out = False
        dom = ""
        try:
            with sync_playwright() as p:
                browser = None
                try:
                    browser = p.chromium.launch(channel="msedge", headless=True, args=["--disable-gpu"])
                    stamps["popen"] = time.monotonic()
                    watchdog = threading.Timer(max(0.0, left_s() + margin), fire)
                    watchdog.daemon = True
                    watchdog.start()
                    _own_edges(before, own)
                    roots = []
                    for process in own.values():
                        try:
                            if kind_of(process.cmdline()) == "browser":
                                roots.append(process)
                        except _PS_ERRORS:
                            pass
                    if len(roots) == 1:
                        try:
                            sampler = _Sampler(roots[0].pid)
                            sampler.start()
                        except Exception as e:
                            sampler = None
                            cpu_note = f"no CPU sampler (not started: {type(e).__name__})"
                    else:
                        cpu_note = (f"no CPU sampler ({len(roots)} new browser processes of msedge among this "
                                    "process's descendants, not one)")
                    page = browser.new_page(viewport={"width": window[0], "height": window[1]})
                    try:
                        page.goto(url, wait_until="domcontentloaded", timeout=remaining())
                        for name in ("ring", "result"):
                            page.wait_for_selector("#" + name, state="attached", timeout=remaining())
                            stamps[name] = time.monotonic()
                    except PlaywrightTimeout:
                        stamps["kill"] = time.monotonic()
                        timed_out = True
                    if not timed_out and recorder is not None:
                        # The ring script starts its mark=result request after it wrote #ring; when #result came
                        # last, the close could cut that request off (and the test fail without a stall)
                        limit = max(0.0, min(left_s(), 30.0))
                        while not any(r.query and r.query.startswith("mark=result") for r in recorder.requests()):
                            if time.monotonic() - stamps["result"] >= limit:
                                extra.append(f"mark=result: not seen within {limit:.0f} s of #result")
                                break
                            page.wait_for_timeout(100)
                    if not timed_out:
                        dom = page.content()
                        try:
                            found = page.evaluate(RENDERER_JS)
                            if found:
                                renderer = found.encode("ascii", "replace").decode("ascii")[:100]
                        except Exception:
                            if fired.is_set():
                                raise
                        if '<pre id="csp">' not in dom:  # CSP_STUB writes it after 30 s of page time: real seconds
                            listed = page.evaluate("() => JSON.stringify(window.CSP_VIOLATIONS || null)")
                            if listed is not None and listed != "null":
                                dom += '<pre id="csp">' + html.escape(listed, quote=False) + "</pre>"
                except Exception:
                    if not fired.is_set():
                        raise
                finally:
                    try:
                        _own_edges(before, own)  # once more just before the close
                    except Exception:
                        pass
                    try:
                        if browser is not None:
                            browser.close()
                    except Exception:
                        if not fired.is_set():
                            raise
                    finally:
                        stamps["ended"] = time.monotonic()
                        try:
                            left = len(psutil.wait_procs(list(own.values()), timeout=3)[1])
                        except Exception:
                            left = None
        except Exception:
            if not fired.is_set():
                raise
        finally:
            if watchdog is not None:  # after the end of the Playwright block, which the watchdog's reach covers too
                watchdog.cancel()
        if timed_out or fired.is_set():  # a fired watchdog is a ceiling, whether or not a call failed after it
            raise subprocess.TimeoutExpired(["playwright", "channel msedge, real time", label or url], seconds)
        return dom
    finally:
        stamps["return"] = time.monotonic()
        notes = [f"renderer: {renderer}", f"left after close: {'-' if left is None else left}", *extra]
        _report(label, recorder, stamps, sampler, pytest_cpu, census, probe, cpu_note, notes)


def _fmt(x: Optional[float]) -> str:
    return "-" if x is None else f"{x:.1f}"


def _label(i: int) -> str:
    return chr(ord("A") + i) if i < 26 else f"S{i + 1}"


def summary(label: str, requests: List[Request], stamps: Dict[str, Optional[float]], cpu: Optional[dict] = None,
            census: Optional[dict] = None, cpus=(None, None), probe: Optional[str] = None,
            notes: Sequence[str] = ()) -> str:
    """The timeline's text block: a pure function of the request records, the stamps (monotonic seconds: `start`
    before Popen, `popen`, `kill`, `ended`, `return`, `root_ended`; run_real's `ring` and `result`, its selectors
    found, and `watchdog`), the CPU seconds (`kinds`, `pytest`, `samples`, `left`; `note`, why there are none), the msedge.exe census
    before the launch, (logical, physical) CPUs and lines of the launch's own (`notes`, before the end line).

    One rule for the minutes and the phases: a request belongs to the span (minute or phase, from its start included
    to its end excluded; the last span to the end of the records) in which it started; a completed poll belongs to the
    span in which the poll request that first reported it (its `p`) started. The phases run between the stamps that
    exist, ordered by their time, each named by its two ends, so none is negative."""
    t0 = stamps["start"]
    rel = lambda t: None if t is None else t - t0  # noqa: E731
    finish = rel(stamps.get("return")) or 0.0
    ended = rel(stamps.get("ended"))
    cut = rel(stamps.get("kill")) if stamps.get("kill") is not None else (ended if ended is not None else finish)
    reqs = sorted(requests, key=lambda r: r.start)

    # The polls and marks (stubs.js with poll= or mark=; the page's plain load of stubs.js is neither)
    # (PROBE: a `hold` request is a poll request too; a `frame=` report of the frames variant is counted apart and
    # left out of the gaps between stubs.js requests, so the gaps compare with the other variants')
    # (PROBE one: a poll request may carry g, the page's completed polls of every script; see below)
    polls, marks, stubs, frames, chain = [], [], [], [], []
    for r in reqs:
        if r.query is None:
            continue
        q = parse_qs(r.query, keep_blank_values=True)
        if "frame" in q:
            count = q["frame"][0]
            frames.append((rel(r.start), int(count) if count.isdigit() else 0))
            continue
        stubs.append(rel(r.start))
        if "poll" in q:
            pid = q["poll"][0].rpartition("-")[0]
            state = {k: q.get(k, [""])[0] for k in STATE_KEYS}
            p = int(state["p"]) if state["p"].isdigit() else 0
            polls.append((rel(r.start), pid, p, state))
            g = q.get("g", [""])[0]
            chain.append(int(g) if g.isdigit() else None)
        elif "mark" in q:
            marks.append((rel(r.start), q["mark"][0]))
    names: Dict[str, str] = {}
    for _, pid, _, _ in polls:
        names.setdefault(pid, _label(len(names)))
    # polls completed by a time: per script the largest p seen, summed; when any poll request carries g (PROBE one:
    # both scripts share one chain of requests, and a script's p reaches the server only on the requests it started),
    # the largest g seen so far
    from_g = any(g is not None for g in chain)
    best: Dict[str, int] = {}
    times, totals = [], []
    largest = 0
    for (t, pid, p, _), g in zip(polls, chain):
        best[pid] = max(best.get(pid, 0), p)
        largest = max(largest, g or 0)
        times.append(t)
        totals.append(largest if from_g else sum(best.values()))

    def done_before(t):
        """Polls completed as reported by the poll requests started before t."""
        i = bisect.bisect_left(times, t)
        return totals[i - 1] if i else 0

    def counted(lo, hi):
        """(poll requests, polls completed) of the span [lo, hi), by the docstring's rule."""
        return sum(1 for x in polls if lo <= x[0] < hi), done_before(hi) - done_before(lo)

    def first(pred):
        return next((r for r in reqs if pred(r)), None)

    patch = first(lambda r: r.path.startswith("/api/patch"))
    ring = [r for r in reqs if r.path.startswith(RING_PATH)]
    img = [r for r in reqs if r.path.startswith(IMG_PATH)]
    loaded = next((t for t, _, _, s in polls if s["r"] == "loaded"), None)
    result = next((t for t, m in marks if m == "result"), None)

    def span(group):
        if not group:
            return "-", "-", 0, 0
        ends = [r.end for r in group if r.end is not None]
        return (_fmt(rel(group[0].start)), _fmt(rel(max(ends))) if ends else "-", len(group),
                sum(1 for r in group if r.status != 200))

    lines = [f"EDGE-TIMELINE {label} {finish:.1f} s" + (f" probe={probe}" if probe else "")]
    lines.append(f"stamps: Edge started {_fmt(rel(stamps.get('popen')))}, first request "
                 f"{_fmt(rel(reqs[0].start)) if reqs else '-'}, patch asked {_fmt(rel(patch.start) if patch else None)} "
                 f"answered {_fmt(rel(patch.end) if patch else None)}, loaded {_fmt(loaded)}, result {_fmt(result)}")
    lines.append(f"stamps: kill {_fmt(rel(stamps.get('kill')))}, Edge's process ended {_fmt(rel(stamps.get('root_ended')))}, "
                 f"Edge's end (pipes closed) {_fmt(ended)}, return {_fmt(finish)}")
    found = [f"{name} {_fmt(rel(stamps[key]))}" for key, name in (("ring", "#ring seen"), ("result", "#result seen"),
                                                                 ("watchdog", "watchdog")) if stamps.get(key) is not None]
    if found:  # PROBE real: the selectors Playwright found and the watchdog (a line of its own: the two above are
        # near 120 characters)
        lines.append("stamps: " + ", ".join(found))
    for name, group in (("ring tiles", ring), ("imagery", img)):
        a, b, n, bad = span(group)
        lines.append(f"{name}: first {a} last end {b}, {n} requests, {bad} not 200")

    # 2. the polls per script
    for pid, name in names.items():
        mine = [x for x in polls if x[1] == pid]
        t, _, _, s = mine[-1]
        lines.append(f"polls {name}: {len(mine)} requests, {max(x[2] for x in mine)} completed, last at {t:.1f}: "
                     + " ".join(f"{k}={s[k] or '-'}" for k in STATE_KEYS)
                     + (" (own requests only)" if from_g else ""))  # one: a script's p rides only on its own
    if not names:
        lines.append("polls: none")
    if from_g:
        lines.append("polls: counted from g (one chain)")
    if frames:
        lines.append(f"frames: {len(frames)} reports, largest frame {max(c for _, c in frames)}, "
                     f"last at {frames[-1][0]:.1f}")
    else:
        lines.append("frames: -")

    # 3. by minute
    minutes = max(1, math.ceil(finish / 60))
    stream = stubs + [ended if ended is not None else finish]
    gaps = [0.0] * minutes
    for a, b in zip(stream, stream[1:]):
        m = min(minutes - 1, max(0, int(b // 60)))
        gaps[m] = max(gaps[m], b - a)
    lines.append("min  polls  done  gap s  f       r         t     v virtual ms  frames  other requests")
    for m in range(minutes):
        lo, hi = m * 60.0, ((m + 1) * 60.0 if m < minutes - 1 else math.inf)
        inside = [x for x in polls if lo <= x[0] < hi]
        last = {k: next((x[3][k] for x in reversed(inside) if x[3][k]), "") for k in STATE_KEYS}  # any script's
        others = sum(1 for r in reqs if r.query is None and lo <= rel(r.start) < hi)
        asked, done = counted(lo, hi)
        seen = [c for t, c in frames if lo <= t < hi]
        lines.append(f"{m:>3} {asked:>6} {done:>5} {gaps[m]:>6.1f}  {last.get('f') or '-':<7} "
                     f"{last.get('r') or '-':<9} {last.get('t') or '-':<5} {last.get('v') or '-':>12}  "
                     f"{max(seen) if seen else '-':>6}  {others}")

    # 4. the phases
    marks_at = [("start", 0.0), ("patch answered", rel(patch.end) if patch and patch.end else None),
                ("first ring tile", rel(ring[0].start) if ring else None),
                ("last ring tile", rel(max(r.end for r in ring if r.end is not None))
                 if any(r.end is not None for r in ring) else None),
                ("loaded", loaded), ("result", result), ("Edge's end", ended if ended is not None else finish)]
    present = sorted(((n, t) for n, t in marks_at if t is not None), key=lambda m: m[1])  # stable: ties keep order
    lines.append("phase                              seconds  polls done  s/poll  requests/poll")
    for i, ((na, ta), (nb, tb)) in enumerate(zip(present, present[1:])):
        asked, done = counted(ta, tb if i < len(present) - 2 else math.inf)
        lines.append(f"{(na + ' -> ' + nb)[:34]:<34} {tb - ta:>7.1f} {done:>11} "
                     f"{(f'{(tb - ta) / done:.2f}' if done else '-'):>7} {(f'{asked / done:.1f}' if done else '-'):>14}")

    # 5. open and slow requests
    still = [r for r in reqs if rel(r.start) <= cut and (r.end is None or rel(r.end) > cut)]
    moment = "the kill" if stamps.get("kill") is not None else "Edge's end"
    lines.append(f"open at {moment} ({_fmt(cut)}): {len(still)}")
    for r in still[:LISTED]:
        lines.append(f"  open {r.path} for {cut - rel(r.start):.1f} s")
    slow = [r for r in reqs if r.end is not None and r.end - r.start > SLOW_SECONDS]
    lines.append(f"over {SLOW_SECONDS:.0f} s: {len(slow)}")
    for r in slow[:LISTED]:
        lines.append(f"  slow {r.path} {r.end - r.start:.1f} s")

    # 6. CPU
    logical, physical = cpus
    whole = finish * logical if logical and finish > 0 else None
    share = lambda s: f"{100 * s / whole:.1f} %" if whole and s is not None else "-"  # noqa: E731
    cpu = cpu or {}
    kinds = sorted((cpu.get("kinds") or {}).items()) + [("pytest", cpu.get("pytest"))]
    lines.append("cpu of            seconds  share of the launch x logical CPUs")
    for kind, seconds in kinds:
        lines.append(f"  {kind:<14} {_fmt(seconds):>8}  {share(seconds)}")
    lines.append(f"cpu: {cpu.get('samples', 0)} samples, {cpu.get('left') if cpu.get('left') is not None else '-'} of "
                 f"Edge's processes alive at return; {logical or '-'} logical CPUs, {physical or '-'} physical"
                 + (f"; {cpu['note']}" if cpu.get("note") else ""))
    took = f" (read in {-rel(stamps['census']):.1f} s)" if stamps.get("census") is not None else ""
    if census is not None:
        lines.append(f"msedge.exe before{took}: "
                     + (", ".join(f"{k} {v}" for k, v in sorted(census["kinds"].items())) or "none")
                     + f"; under basetemp {census['under_basetemp'] if census['under_basetemp'] is not None else '-'}")
    else:
        lines.append(f"msedge.exe before{took}: -")
    lines.append(f"requests: {len(reqs)}, stubs.js {len(stubs)}, polls {len(polls)}")
    lines.extend(notes)  # PROBE real: the renderer and what was left after the close
    lines.append("EDGE-TIMELINE end")
    return "\n".join(lines)
