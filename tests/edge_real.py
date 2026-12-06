"""A test page in headless Edge through Playwright in real time, for a page whose wait stalls under the dump-dom
harness (`msedge --headless --dump-dom --virtual-time-budget=...`) on CI's runners: the ring page of
tests/test_view3d_ring.py.

Why: on CI's job `view3d ring (windows-latest)` the ring loaded in seconds and the test's wait after it then nearly
stopped under the harness (41 % of the launches since 2026-11-14 ran into the 1 500 s ceiling); a smaller window, one
held request, one shared poll loop, Playwright's command-line switches and SwiftShader on the harness did not hold,
while the same page with the same scripts driven through Playwright in real time passed in 8 of 8 jobs, 24 of 24
launches in 11 to 64 s (the probe rounds of 2026-12-05 and 2026-12-06). The other 3D page tests keep
tests/test_view3d.py's harness.

`page_html` opens the page in the installed Edge (Playwright's `msedge` channel: no browser download), waits for the
page's own result elements and returns its HTML, closing the browser in every case. No outside host: the launch and
its page go through the wrappers that tests/browser_hosts.py installs (registered by tests/conftest.py). Playwright
(the `ui` group) is imported inside `page_html` only: CI's jobs without that group and Linux import this module;
`need_playwright()` skips a test without it, or fails it on CI."""

import html
import importlib.util
import os
import threading
import time
from typing import Dict, Optional, Sequence

import psutil
import pytest

BROWSER_NAMES = ("msedge.exe", "msedge")
_PS_ERRORS = (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess)


def need_playwright() -> None:
    """Returns when Playwright is installed; else skips the test, or fails it where the environment variable CI is set
    (GitHub Actions sets CI=true)."""
    if importlib.util.find_spec("playwright") is not None:
        return
    # On CI a missing Playwright fails: a job that lost the group would pass having tested nothing
    if os.environ.get("CI"):
        pytest.fail("Playwright is not installed: the job installs it with `uv sync --group ui`", pytrace=False)
    pytest.skip("needs Playwright: `uv sync --group ui`")


def _walk() -> Dict[tuple, tuple]:
    """The msedge processes among this process's descendants: (pid, create time) -> (process, the key of its nearest
    msedge ancestor on the way down from this process, or None)."""
    # Level by level: children(recursive=True) compares each process's create time with this process's, so an orphan
    # whose dead parent's pid went to one of our processes would count; children() compares it with its own parent's
    out = {}
    stack = [(psutil.Process(), None)]
    while stack:
        parent, edge = stack.pop()
        try:
            children = parent.children()
        except _PS_ERRORS:
            continue
        for process in children:
            try:
                key = (process.pid, process.create_time())
                if process.name().lower() in BROWSER_NAMES:
                    out[key] = (process, edge)
                    stack.append((process, key))
                else:
                    stack.append((process, edge))
            except _PS_ERRORS:
                pass
    return out


def _edges_below() -> Dict[tuple, psutil.Process]:
    """The msedge processes among this process's descendants: (pid, create time) -> process."""
    return {key: process for key, (process, _) in _walk().items()}


def _own_edges(before: Dict[tuple, psutil.Process], own: Dict[tuple, psutil.Process]) -> None:
    """Adds to `own` this launch's msedge processes among those new under this process since `before` (by pid and
    create time): its root (no msedge on the way down from this process: its parent is Playwright's driver) and every
    process whose nearest msedge ancestor is already in `own` or a root of this call. What another browser of this
    pytest process starts meanwhile (a renderer, its GPU process) is not taken, nor a process the walk down from this
    process does not reach (its ancestry unread): never a kill on doubt. A process once taken stays, also when its
    parent has died since. The ancestry comes from the walk itself: psutil's parents() read the whole process table
    once per level and made a launch seconds slower."""
    found = {key: item for key, item in _walk().items() if key not in before and key not in own}
    added = True
    while added:  # a parent taken in one pass lets its children in on the next
        added = False
        for key, (process, edge) in list(found.items()):
            if edge is None or edge in own:
                own[key] = process
                del found[key]
                added = True


def _kill_own(own: Dict[tuple, psutil.Process]) -> None:
    """Kills this launch's own msedge processes, the browser process (the one without `--type=`) first; psutil
    checks a process's create time before the kill, so a pid taken by another process since is never touched."""
    def is_root(process):
        try:
            return not any(a.startswith("--type=") for a in process.cmdline())
        except _PS_ERRORS:
            return False
    for process in sorted(own.values(), key=lambda p: not is_root(p)):
        try:
            process.kill()
        except _PS_ERRORS:
            pass


def page_html(url: str, seconds: float, selectors: Sequence[str], window=(1200, 800), label: str = "",
              margin: float = 60.0) -> str:
    """The page's HTML once each element of `selectors` (ids, in this order) is attached. `seconds` is one ceiling
    from the call's start for the page's load and all the selectors; at it the browser is closed and TimeoutError
    raised, saying which element was missing. A watchdog bounds the calls that have no timeout of their own (the
    page's content, the evaluate, the close): at `seconds` + `margin` it kills this launch's own msedge processes
    (new among this process's descendants against those before the launch, by pid and create time; never another:
    the user's browser runs on this PC, other tests' browsers under xdist are other processes' children), and
    whatever fails after it fired counts as the ceiling. One line `EDGE-REAL <label>: ...` is printed in every case
    (seconds from the call's start; no URL). It starts its own sync Playwright, so it cannot be called from a test
    that holds a sync Playwright open in the same thread (Playwright refuses the second one; tried 2026-12-06)."""
    start = time.monotonic()
    stamps: Dict[str, Optional[float]] = {}
    before: Dict[tuple, psutil.Process] = {}
    own: Dict[tuple, psutil.Process] = {}
    fired = threading.Event()
    watchdog = None
    left = None
    left_s = lambda: seconds - (time.monotonic() - start)  # noqa: E731
    remaining = lambda: max(1.0, left_s()) * 1000  # noqa: E731 (ms; Playwright reads 0 as no timeout)

    def fire():
        stamps["watchdog"] = time.monotonic()
        fired.set()
        try:
            _own_edges(before, own)  # the browser's children that came since the launch
        except Exception:
            pass
        _kill_own(own)

    try:
        before = _edges_below()
        from playwright.sync_api import TimeoutError as PlaywrightTimeout, sync_playwright
        timed_out = False
        dom = ""
        try:
            with sync_playwright() as p:
                browser = None
                try:
                    browser = p.chromium.launch(channel="msedge", headless=True, args=["--disable-gpu"])
                    stamps["up"] = time.monotonic()
                    watchdog = threading.Timer(max(0.0, left_s() + margin), fire)
                    watchdog.daemon = True
                    watchdog.start()
                    _own_edges(before, own)
                    page = browser.new_page(viewport={"width": window[0], "height": window[1]})
                    try:
                        page.goto(url, wait_until="domcontentloaded", timeout=remaining())
                        for name in selectors:
                            page.wait_for_selector("#" + name, state="attached", timeout=remaining())
                            stamps[name] = time.monotonic()
                    except PlaywrightTimeout:
                        timed_out = True
                    if not timed_out:
                        dom = page.content()
                        # test_web.CSP_STUB writes <pre id="csp"> after 30 s of page time, which here are 30 real
                        # seconds: before that the page's list is read and written as the stub would, so that
                        # test_web._violations(dom) reads the same either way
                        if '<pre id="csp">' not in dom:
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
                        stamps["closed"] = time.monotonic()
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
            missing = next((name for name in selectors if name not in stamps), None)
            if "up" not in stamps:
                came = "Edge not up"
            elif missing is not None:
                came = f"#{missing} missing"
            else:
                came = "every element there, the page did not answer after them"
            how = " (the watchdog ended it)" if fired.is_set() else ""
            raise TimeoutError(f"{label or 'a page'} in Edge through Playwright: not done within {seconds} s, "
                               f"{came}{how}")
        return dom
    finally:
        at = lambda key: "-" if stamps.get(key) is None else f"{stamps[key] - start:.1f}"  # noqa: E731
        found = ", ".join(f"#{name} after {at(name)} s" for name in selectors)
        print(f"EDGE-REAL {label}: Edge up after {at('up')} s, {found}, closed after {at('closed')} s, "
              f"{'-' if left is None else left} of its processes left", flush=True)
