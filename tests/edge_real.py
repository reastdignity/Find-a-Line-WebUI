"""A test page in headless Edge through Playwright in real time, for a page whose wait stalls under the dump-dom
harness (`msedge --headless --dump-dom --virtual-time-budget=...`) on CI's runners: the ring page of
tests/test_view3d_ring.py.

Why: on CI's job `view3d ring (windows-latest)` the ring loaded in seconds and the test's wait after it then nearly
stopped under the harness (41 % of the launches since 2026-11-14 ran into the 1 500 s ceiling); a smaller window, one
held request, one shared poll loop, Playwright's command-line switches and SwiftShader on the harness did not hold,
while the same page with the same scripts driven through Playwright in real time passed in 8 of 8 jobs, 24 of 24
launches in 11 to 64 s (the probe rounds of 2026-12-05 and 2026-12-06). The other 3D page tests open their pages
through it too (tests/test_view3d.py `real_dom`): the `view3d` job showed the same stall.

`page_html` opens the page in the installed Edge (Playwright's `msedge` channel: no browser download), waits for the
page's own result elements and returns its HTML, closing the browser in every case. No outside host: the launch and
its page go through the wrappers that tests/browser_hosts.py installs (registered by tests/conftest.py). Playwright
(the `ui` group) is imported inside `page_html` only: CI's jobs without that group and Linux import this module;
`need_playwright()` skips a test without it, or fails it on CI."""

import html
import importlib.util
import os
import re
import threading
import time
from typing import Dict, List, Optional, Sequence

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


def _launched(since: float) -> Optional[str]:
    """The `--user-data-dir=...` argument of the Edge this call's Playwright started: the one msedge process without a
    `--type=` that is a child of a child of this process (Playwright's driver) created at or after `since` (epoch
    seconds); None for none or several. Two levels of children() only: a scan of every process here, between the
    launch and the page's load, cost seconds in a loaded process."""
    found = []
    try:
        drivers = psutil.Process().children()
    except _PS_ERRORS:
        return None
    for driver in drivers:
        try:
            children = driver.children()
        except _PS_ERRORS:
            continue
        for process in children:
            try:
                if process.name().lower() in BROWSER_NAMES and process.create_time() >= since - 1:
                    args = process.cmdline()
                    if not any(a.startswith("--type=") for a in args):
                        found.append([a for a in args if a.startswith("--user-data-dir=")])
            except _PS_ERRORS:  # an unreadable process is no candidate
                pass
    return found[0][0] if len(found) == 1 and len(found[0]) == 1 else None


def _of_profile(argument: str, fresh: bool = False) -> List[psutil.Process]:
    """Every msedge process holding `argument` itself (never a prefix), the browser processes first. `fresh` clears
    process_iter's cache (seconds; its objects keep a reused pid's old name on Windows: a renderer escaped so)."""
    out = []
    if fresh:  # a rescan right after one uses the cache: milliseconds
        psutil.process_iter.cache_clear()
    for process in psutil.process_iter():
        try:
            args = process.cmdline() if process.name().lower() in BROWSER_NAMES else []
            if argument in args:
                out.insert(len(out) if any(a.startswith("--type=") for a in args) else 0, process)
        except _PS_ERRORS:
            pass
    return out


def _end_profile(argument: str, seconds: float = 10.0, scans: int = 10) -> None:
    """Kills every msedge process that carries `argument` and scans again until a scan finds none or the bound is
    reached: one born after a scan is caught by the next. psutil's kill checks the create time (a reused pid)."""
    end = time.monotonic() + seconds
    for scan in range(scans):
        found = _of_profile(argument, fresh=scan == 0)
        if not found:
            return
        for process in found:
            try:
                process.kill()
            except _PS_ERRORS:
                pass
        if time.monotonic() > end:
            return
        psutil.wait_procs(found, timeout=0.5)


def page_html(url: str, seconds: float, selectors: Sequence[str], window=(1200, 800), label: str = "",
              margin: float = 60.0, reduced_motion: Optional[str] = None, screenshot: Optional[str] = None) -> str:
    """The page's HTML once each element of `selectors` (ids, in this order) is attached. Where the page keeps
    `window.CSP_VIOLATIONS` (test_web.CSP_STUB), the HTML's one `<pre id="csp">` holds that list as read after the
    HTML, whether or not the stub had written its own snapshot yet; a page without it comes back as it is. `seconds`
    is one ceiling from the call's start for the page's load and all the selectors; at it the browser is closed and
    TimeoutError raised, saying which element was missing. A watchdog bounds the calls that have no timeout of their
    own (the page's content, the evaluate, the close): at `seconds` + `margin` it kills this launch's own msedge
    processes, and whatever fails after it fired counts as the ceiling. Its own are those that carry the
    `--user-data-dir=` of the browser process this launch started: Playwright gives each launch a profile folder of its
    own and Edge hands that argument to every process of the browser. Not the process tree: its walks were slow under
    load, missed late processes and took other browsers' children. A miss leaves a process alive, never ends another
    (the user's Edge runs on this PC); a launch whose Edge cannot be identified runs without the watchdog's bound (a
    hung call then lasts until the job's limit) and its line says so. One line `EDGE-REAL <label>: ...` (seconds from
    the call's start; no URL) in every case. Its own sync Playwright: no call from a test holding one open in the same
    thread (Playwright refuses; 2026-12-06). `reduced_motion` ("reduce" or "no-preference") is the page's
    prefers-reduced-motion, Playwright's own setting in place of Edge's --force-prefers-(no-)reduced-motion; None
    passes nothing (Playwright's default, which its docs give as no-preference). `screenshot`, a file path: a PNG of the
    viewport (not the full page) written once the last element came, before the HTML is read, within the same ceiling
    and watchdog; a picture that fails fails the launch, one not done at the ceiling is named so in the TimeoutError
    (the 3D tests' pictures by hand)."""
    start, since = time.monotonic(), time.time()
    stamps: Dict[str, Optional[float]] = {}
    profile = None
    fired = threading.Event()
    watchdog = None
    left = None
    left_s = lambda: seconds - (time.monotonic() - start)  # noqa: E731
    remaining = lambda: max(1.0, left_s()) * 1000  # noqa: E731 (ms; Playwright reads 0 as no timeout)

    def fire():
        stamps["watchdog"] = time.monotonic()
        fired.set()
        try:  # armed only with a profile
            _end_profile(profile)
        except Exception:
            pass

    try:
        from playwright.sync_api import TimeoutError as PlaywrightTimeout, sync_playwright
        timed_out = False
        dom = ""
        try:
            with sync_playwright() as p:
                browser = None
                try:
                    browser = p.chromium.launch(channel="msedge", headless=True, args=["--disable-gpu"])
                    stamps["up"] = time.monotonic()
                    # Before the timer (at once after a late start). An Edge not identified runs as measured, with no
                    # timer: the launch is what CI measures, a wrong guess about a runner's Edge must not turn it red
                    try:
                        profile = _launched(since)
                    except Exception:
                        profile = None
                    if profile is not None:
                        watchdog = threading.Timer(max(0.0, left_s() + margin), fire)
                        watchdog.daemon = True
                        watchdog.start()
                    page = browser.new_page(viewport={"width": window[0], "height": window[1]},
                                            reduced_motion=reduced_motion)  # None is dropped: nothing passed
                    try:
                        page.goto(url, wait_until="domcontentloaded", timeout=remaining())
                        for name in selectors:
                            page.wait_for_selector("#" + name, state="attached", timeout=remaining())
                            stamps[name] = time.monotonic()
                        if screenshot:  # caret "initial": Playwright's default hides it with a style of its own
                            stamps["shot"] = None  # asked for; a time once written
                            page.screenshot(path=screenshot, caret="initial", timeout=remaining())
                            stamps["shot"] = time.monotonic()
                    except PlaywrightTimeout:
                        timed_out = True
                    if not timed_out:
                        dom = page.content()
                        # test_web.CSP_STUB writes <pre id="csp"> once, 30 s after the page started, which here are 30
                        # real seconds: a launch longer than that would return the list of its first 30 s. So the
                        # page's live list is read and stands in the DOM's <pre id="csp">: the stub's element's content
                        # replaced, or the element appended where the stub has not written it yet (escaped as
                        # test_web._violations undoes it); a page without the list is returned as it is. The DOM is
                        # read first, the list after it: the list only grows, so it holds every violation up to the
                        # DOM's read and those that came between the two reads; the other order would lose those
                        listed = page.evaluate("() => JSON.stringify(window.CSP_VIOLATIONS || null)")
                        if listed is not None and listed != "null":
                            element = '<pre id="csp">' + html.escape(listed, quote=False) + "</pre>"
                            stub = re.search(r'<pre id="csp">.*?</pre>', dom, re.S)  # as test_web._violations reads
                            dom = dom + element if stub is None else dom[:stub.start()] + element + dom[stub.end():]
                except Exception:
                    if not fired.is_set():
                        raise
                finally:
                    try:
                        if browser is not None:
                            browser.close()
                    except Exception:
                        if not fired.is_set():
                            raise
                    finally:
                        stamps["closed"] = time.monotonic()
                        try:
                            if profile is not None:
                                if fired.is_set():  # what the browser started after the watchdog's last scan
                                    _end_profile(profile)
                                left = len(psutil.wait_procs(_of_profile(profile, fresh=True), timeout=3)[1])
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
            elif "shot" in stamps and stamps["shot"] is None:
                came = "every element there, the screenshot did not come"
            else:
                came = "every element there, the page did not answer after them"
            how = " (the watchdog ended it)" if fired.is_set() else ""
            raise TimeoutError(f"{label or 'a page'} in Edge through Playwright: not done within {seconds} s, "
                               f"{came}{how}")
        return dom
    finally:
        at = lambda key: "-" if stamps.get(key) is None else f"{stamps[key] - start:.1f}"  # noqa: E731
        found = ", ".join(f"#{name} after {at(name)} s" for name in selectors)
        note = " (its Edge not identified: no watchdog)" if "up" in stamps and profile is None else ""
        print(f"EDGE-REAL {label}: Edge up after {at('up')} s, {found}, closed after {at('closed')} s, "
              f"{'-' if left is None else left} of its processes left{note}", flush=True)
