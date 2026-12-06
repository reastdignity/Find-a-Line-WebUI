"""tests/edge_real.py: need_playwright's skip and CI's failure, the module without Playwright, the walk that counts
only true descendants, and with Edge and Playwright here a page's HTML, the ceiling (nothing killed) and the
watchdog (only processes new under this process killed, a browser this test held open left alive), each leaving
none of the launch's processes. The small pages are data: URLs (no host: tests/browser_hosts.py's wrappers let
them through and no server is needed)."""

import importlib
import importlib.util
import os
import subprocess
import sys
import threading
import time
from urllib.parse import quote

import psutil
import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import edge_real  # noqa: E402
from browser_hosts import edge_offline  # noqa: E402

EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
needs_edge = pytest.mark.skipif(not os.path.exists(EDGE), reason="needs Microsoft Edge")


def _page(script: str) -> str:
    return "data:text/html," + quote(f"<!DOCTYPE html><html><body><script>{script}</script></body></html>")


# Writes <pre id="one"> at once and <pre id="two"> a little later
WRITE = """
const put = (id) => { const e = document.createElement("pre"); e.id = id; document.body.appendChild(e); };
put("one");
setTimeout(() => put("two"), 300);
"""


def _alive(key) -> bool:
    try:
        return psutil.Process(key[0]).create_time() == key[1]
    except psutil.NoSuchProcess:
        return False


def _edge_lines(capsys, label: str) -> list:
    """The EDGE-REAL lines of `label` printed so far; the captured text is written back, so -rA still shows it."""
    out = capsys.readouterr().out
    sys.stdout.write(out)
    return [x for x in out.splitlines() if x.startswith(f"EDGE-REAL {label}: ")]


def _record_kills(monkeypatch, at_kill=None) -> list:
    """edge_real._kill_own wrapped: each call's keys of `own` recorded (one list per call), then the real kill; with
    `at_kill`, what it returns at that moment is recorded first (`at_kill` attribute of the list)."""
    class Calls(list):
        at_kill: list
    calls, real = Calls(), edge_real._kill_own
    calls.at_kill = []

    def kill(own):
        if at_kill is not None:
            calls.at_kill.append(at_kill())
        calls.append(list(own))
        real(own)
    monkeypatch.setattr(edge_real, "_kill_own", kill)
    return calls


def test_need_playwright_skips_or_fails_without_it(monkeypatch):
    monkeypatch.setattr(importlib.util, "find_spec", lambda name, *a: None)
    monkeypatch.delenv("CI", raising=False)
    with pytest.raises(pytest.skip.Exception, match="uv sync --group ui"):
        edge_real.need_playwright()
    monkeypatch.setenv("CI", "true")
    with pytest.raises(pytest.fail.Exception, match="uv sync --group ui"):
        edge_real.need_playwright()


def test_need_playwright_returns_with_it(monkeypatch):
    monkeypatch.setattr(importlib.util, "find_spec", lambda name, *a: object())
    monkeypatch.setenv("CI", "true")
    assert edge_real.need_playwright() is None


def test_the_module_imports_without_playwright(monkeypatch):
    monkeypatch.setitem(sys.modules, "playwright", None)
    monkeypatch.delenv("CI", raising=False)
    module = importlib.reload(edge_real)
    with pytest.raises(pytest.skip.Exception):
        module.need_playwright()


def test_an_orphan_under_a_reused_pid_is_not_counted(monkeypatch):
    """B, started first, is shown (a patched table of parent pids) as the child of C, started after it, as if C had
    taken the pid of B's dead parent (Windows keeps it as B's parent pid): psutil's recursive walk would count B."""
    sleep = [sys.executable, "-c", "import time; time.sleep(30)"]
    b = subprocess.Popen(sleep)
    time.sleep(0.5)
    c = subprocess.Popen(sleep)
    try:
        time.sleep(0.5)
        real = psutil._ppid_map
        monkeypatch.setattr(psutil, "_ppid_map", lambda: {**real(), b.pid: c.pid})
        monkeypatch.setattr(edge_real, "BROWSER_NAMES", (psutil.Process(c.pid).name().lower(),))
        assert b.pid in {p.pid for p in psutil.Process().children(recursive=True)}  # what the walk avoids
        found = {pid for pid, _ in edge_real._edges_below()}
        assert c.pid in found and b.pid not in found, found
    finally:
        for process in (b, c):
            process.kill()
            process.wait()


@needs_edge
def test_a_page_s_html_comes_back(capsys):
    pytest.importorskip("playwright")
    start = time.monotonic()
    dom = edge_real.page_html(_page(WRITE + 'window.CSP_VIOLATIONS = ["x"];'), 60, ("one", "two"), label="small")
    print(f"page_html took {time.monotonic() - start:.1f} s")
    assert '<pre id="one">' in dom and '<pre id="two">' in dom
    assert '<pre id="csp">["x"]</pre>' in dom  # as test_web.CSP_STUB writes it after 30 s
    line = _edge_lines(capsys, "small")
    assert len(line) == 1 and "#one after " in line[0] and "#two after " in line[0], line
    assert "after - s" not in line[0] and line[0].endswith(", 0 of its processes left"), line


@needs_edge
def test_the_ceiling(capsys, monkeypatch):
    pytest.importorskip("playwright")
    kills = _record_kills(monkeypatch)
    start = time.monotonic()
    with pytest.raises(TimeoutError, match="#one missing"):
        edge_real.page_html(_page("// writes nothing"), 3, ("one", "two"), label="never")
    took = time.monotonic() - start
    print(f"page_html took {took:.1f} s")
    assert took < 20, took
    assert kills == []  # the browser is closed at the ceiling, nothing killed
    line = _edge_lines(capsys, "never")
    assert len(line) == 1 and "#one after - s, #two after - s" in line[0], line
    assert line[0].endswith(", 0 of its processes left"), line


def _tree(process) -> dict:
    """A process and its descendants, level by level: (pid, create time) -> process."""
    out, stack = {}, [process]
    while stack:
        p = stack.pop()
        try:
            out[(p.pid, p.create_time())] = p
            stack.extend(p.children())
        except psutil.Error:
            pass
    return out


@needs_edge
def test_the_watchdog(capsys, monkeypatch, tmp_path):
    """Both elements are there and then the page never yields: its list of violations is a getter that spins, so
    the evaluate (which has no timeout of its own) hangs until the watchdog kills the launch's processes. A headless
    Edge of this test's own (the decoy, as a browser another test of this process holds open) stays alive."""
    pytest.importorskip("playwright")
    spin = 'Object.defineProperty(window, "CSP_VIOLATIONS", {get() { for (;;) {} }});'
    decoy = subprocess.Popen([EDGE, "--headless", "--disable-gpu", f"--user-data-dir={tmp_path / 'decoy'}",
                              "--no-first-run", *edge_offline(), "--remote-debugging-port=0", "about:blank"],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    # At the kill: the decoy's whole tree as it is then (it starts processes during the launch), and every msedge
    # under this process
    kills = _record_kills(monkeypatch, lambda: (_tree(psutil.Process(decoy.pid)), edge_real._edges_below()))
    seen = {}
    try:
        deadline = time.monotonic() + 30
        while len(seen) < 2 and time.monotonic() < deadline:  # the decoy and at least one child of it
            assert decoy.poll() is None, "the decoy ended by itself"
            seen = _tree(psutil.Process(decoy.pid))
            time.sleep(0.2)
        assert len(seen) >= 2, seen
        before = edge_real._edges_below()
        assert set(seen) <= set(before)
        outcome = {}

        def launch():
            try:
                edge_real.page_html(_page(WRITE + spin), 5, ("one", "two"), label="spins", margin=2)
            except BaseException as e:  # noqa: BLE001 - handed to the test's thread
                outcome["error"] = e
        start = time.monotonic()
        thread = threading.Thread(target=launch, daemon=True)
        thread.start()
        thread.join(60)
        took = time.monotonic() - start
        if thread.is_alive():  # a broken watchdog: a failure within a minute, the launch's own processes ended
            own = {}
            edge_real._own_edges(before, own)
            edge_real._kill_own(own)
            pytest.fail(f"page_html had not returned after {took:.0f} s: the watchdog did not end it")
        print(f"page_html took {took:.1f} s")
        error = outcome.get("error")
        assert isinstance(error, TimeoutError) and "the watchdog ended it" in str(error), repr(error)
        assert 7 <= took < 20, took
        line = _edge_lines(capsys, "spins")
        assert len(line) == 1 and "after - s" not in line[0], line
        assert line[0].endswith(", 0 of its processes left"), line
        killed = [key for call in kills for key in call]
        assert len(kills) == 1 and killed, kills
        assert not set(killed) & set(before), "killed a process that was under this process before the launch"
        assert not set(killed) & set(seen), "killed a process of the decoy"
        decoy_then, below_then = kills.at_kill[0]
        assert not set(killed) & set(decoy_then), "killed a process the decoy started during the launch"
        launch_tree = set(below_then) - set(before) - set(decoy_then)  # the launch's own processes at the kill
        print(f"killed {len(killed)} processes; the launch's tree at the kill: {len(launch_tree)}")
        assert launch_tree <= set(killed), launch_tree - set(killed)
        assert all(_alive(key) for key in seen),[key for key in seen if not _alive(key)]
    finally:  # the decoy's own tree only: the children listed, and those it has now
        listed = dict(seen)
        try:
            listed.update(_tree(psutil.Process(decoy.pid)))
        except psutil.Error:
            pass
        for process in listed.values():
            try:
                process.kill()
            except psutil.Error:
                pass
        decoy.kill()
        decoy.wait()
