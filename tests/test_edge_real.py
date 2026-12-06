"""tests/edge_real.py: need_playwright's skip and CI's failure, the module without Playwright, and with Edge and
Playwright here a page's HTML, the ceiling and the watchdog, each leaving none of the launch's processes and ending
no msedge process that a test did not start (the user's browser). The small pages are data: URLs (no host: tests/browser_hosts.py's wrappers let them
through and no server is needed)."""

import importlib
import importlib.util
import os
import sys
import time
from urllib.parse import quote

import psutil
import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import edge_real  # noqa: E402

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


def _started_by_tests(process) -> bool:
    """Whether a Python or Node process is among the process's ancestors: a browser of a test (this one's, another
    xdist worker's, another session's suite under the test lock), which come and go at any time."""
    try:
        return any((p.name() or "").lower().startswith(("python", "node")) for p in process.parents())
    except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
        return True


def _others() -> set:
    """The msedge processes of this PC that no test started (the user's browser): (pid, create time). The browsers of
    other tests are left out: on 2026-12-06 another session's suite ended a dozen of its own during this file's test."""
    out = set()
    for process in psutil.process_iter(["name", "create_time"]):
        if (process.info["name"] or "").lower() in edge_real.BROWSER_NAMES and not _started_by_tests(process):
            out.add((process.pid, process.info["create_time"]))
    return out


def _alive(key) -> bool:
    try:
        return psutil.Process(key[0]).create_time() == key[1]
    except psutil.NoSuchProcess:
        return False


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


@needs_edge
def test_a_page_s_html_comes_back(capsys):
    pytest.importorskip("playwright")
    dom = edge_real.page_html(_page(WRITE + 'window.CSP_VIOLATIONS = ["x"];'), 60, ("one", "two"), label="small")
    assert '<pre id="one">' in dom and '<pre id="two">' in dom
    assert '<pre id="csp">["x"]</pre>' in dom  # as test_web.CSP_STUB writes it after 30 s
    line = [x for x in capsys.readouterr().out.splitlines() if x.startswith("EDGE-REAL small: ")]
    assert len(line) == 1 and "#one after " in line[0] and "#two after " in line[0], line
    assert "after - s" not in line[0] and line[0].endswith(", 0 of its processes left"), line


@needs_edge
def test_the_ceiling(capsys):
    pytest.importorskip("playwright")
    others = _others()
    start = time.monotonic()
    with pytest.raises(TimeoutError, match="#one missing"):
        edge_real.page_html(_page("// writes nothing"), 3, ("one", "two"), label="never")
    took = time.monotonic() - start
    assert took < 20, took
    line = [x for x in capsys.readouterr().out.splitlines() if x.startswith("EDGE-REAL never: ")]
    assert len(line) == 1 and "#one after - s, #two after - s" in line[0], line
    assert line[0].endswith(", 0 of its processes left"), line
    assert all(_alive(key) for key in others), [key for key in others if not _alive(key)]


@needs_edge
def test_the_watchdog(capsys):
    """Both elements are there and then the page never yields: its list of violations is a getter that spins, so
    the evaluate (which has no timeout of its own) hangs until the watchdog kills the launch's processes."""
    pytest.importorskip("playwright")
    spin = 'Object.defineProperty(window, "CSP_VIOLATIONS", {get() { for (;;) {} }});'
    others = _others()
    start = time.monotonic()
    with pytest.raises(TimeoutError, match="the watchdog ended it"):
        edge_real.page_html(_page(WRITE + spin), 5, ("one", "two"), label="spins", margin=2)
    took = time.monotonic() - start
    assert 7 <= took < 20, took
    line = [x for x in capsys.readouterr().out.splitlines() if x.startswith("EDGE-REAL spins: ")]
    assert len(line) == 1 and "after - s" not in line[0], line
    assert line[0].endswith(", 0 of its processes left"), line
    assert all(_alive(key) for key in others), [key for key in others if not _alive(key)]
