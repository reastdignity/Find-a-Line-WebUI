"""tests/browser_trace.py: the tracing switch (FINDALINE_TEST_TRACE). Off it changes nothing; on, a failed test keeps
a readable trace of each context that was open during it, under its basetemp's `traces/`, whoever closed the
context; a passed test keeps none.

The switch's reading and the files' names are tested here; the hooks in nested pytest runs with the plugin
(`-p browser_hosts`, the pattern of tests/test_browser_hosts.py: the child's environment without the xdist worker's
variables, with the switch set or removed explicitly, as the outer run may be traced itself). One nested run feeds
stand-in contexts (no browser: it runs everywhere, alone and under xdist); one drives real pages in Edge (skipped
without Edge or Playwright), a test per way a context ends, each failing mid-way on a Playwright call that carries
a marker of its own, which is then looked for in the trace's zip. The scratch tests' sources take Playwright's start,
launches and page from this file (start(), launch(), persistent(), PAGE), so that their strings hold no Playwright
code that tests/test_browser_hosts.py's source checks cannot read. Every page they open is this PC's.
"""

import json
import os
import subprocess
import sys
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import browser_trace  # noqa: E402

TESTS = Path(__file__).resolve().parent
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"


def test_the_switch_reads_the_variable():
    """Unset, empty and "0" are off; "1" (the one to use) and any other value are on."""
    assert browser_trace.VARIABLE == "FINDALINE_TEST_TRACE"
    assert [browser_trace.wanted(v) for v in (None, "", " ", "0", "1", "yes")] == [False, False, False, False, True,
                                                                                 True]


def test_a_trace_s_name_is_safe_and_short():
    """The node id without `tests/`, `::` as `-`, other characters than letters, digits, `.`, `_`, `-` as `_`; a long
    id cut with a hash of the whole, so ids that differ only at their end stay apart."""
    name = browser_trace.name
    assert name("tests/test_view_kit.py::test_layers_box_is_a_disclosure") == \
        "test_view_kit-test_layers_box_is_a_disclosure"
    assert name("tests/test_view_link.py::test_sheet_moves[iPhone 13-webkit]") == \
        "test_view_link-test_sheet_moves_iPhone_13-webkit"
    assert name("test_inner.py::TestA::test_b") == "test_inner-TestA-test_b"
    long_a = "tests/test_view3d.py::test_view3d_lines_from_a_point_with_a_long_name[phone-a-very-long-case-one]"
    long_b = long_a.replace("one]", "two]")
    assert len(name(long_a)) == browser_trace.NAME_LIMIT and name(long_a) != name(long_b)
    assert name(long_a)[:-9] == name(long_b)[:-9]
    for nodeid in (long_a, "tests/test_x.py::test_y[a/b\\c:d*e?f\"g<h>i|j]", "tests/test_x.py::test_é[ü]"):
        assert all(c.isascii() and (c.isalnum() or c in "._-") for c in name(nodeid)), name(nodeid)


# --- the hooks with stand-in contexts, in a nested run ---------------------------------------------------------------

# A stand-in context records every Playwright call of the switch into the file TRACE_LOG names (one JSON line each:
# [the context's label, the call, its argument]), and writes a small file where stop_chunk is given a path. One that
# is not `lasting` stands for a context gone after its test (its browser closed): a chunk for another test raises
STAND_IN = '''
import json
import os

import pytest

import browser_hosts
import browser_trace

LOG = os.environ["TRACE_LOG"]


def note(*what):
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(json.dumps(list(what)) + "\\n")


class Tracing:
    def __init__(self, label, lasting):
        self.label, self.lasting, self.title = label, lasting, None

    def start(self, title=None, **options):
        self.title = title
        note(self.label, "start", title, sorted(k for k, v in options.items() if v))

    def start_chunk(self, title=None):
        if not self.lasting and title != self.title:
            raise RuntimeError("Target page, context or browser has been closed")
        note(self.label, "start_chunk", title)

    def stop_chunk(self, path=None):
        note(self.label, "stop_chunk", os.path.basename(path) if path else None)
        if path:
            with open(path, "w", encoding="utf-8") as f:
                f.write(self.label)


class Context:
    browser = None

    def __init__(self, label, lasting):
        self.tracing = Tracing(label, lasting)
        self.listeners = {}

    def on(self, event, listener):
        self.listeners.setdefault(event, []).append(listener)

    def cookies(self):
        return []

    def close(self):
        """As the wrapper of BrowserContext.close does, then the context's close event."""
        browser_trace.closing(self)
        for listener in self.listeners.get("close", []):
            listener(None)

    def ask(self, url):
        for listener in self.listeners.get("request", []):
            listener(type("Request", (), {"url": url})())


def made(label, watched=False, lasting=False):
    context = Context(label, lasting)
    if watched:
        browser_hosts.watch(context)
    browser_trace.made(context)
    return context
'''

OFFLINE = STAND_IN + '''

def test_passes():
    made("passes")


def test_fails():
    made("fails")
    assert 1 == 2


def test_fails_closed_in_its_body():
    context = made("closed_in_body")
    try:
        assert 1 == 2
    finally:
        context.close()


def test_passes_closed_in_its_body():
    made("closed_passing").close()


@pytest.fixture
def own():
    context = made("finalizer")
    yield context
    context.close()


def test_fails_closed_by_a_finalizer(own):
    assert 1 == 2


@pytest.fixture
def raising():
    made("raising")
    yield
    raise RuntimeError("its own finalizer failed")


def test_teardown_fails(raising):
    pass


def test_the_guard_fails_it():
    made("guard", watched=True).ask("https://outside.example.org/x")


def test_skipped():
    made("skipped")
    pytest.skip("on purpose")


def test_a_playwright_stops():
    made("stopped", lasting=True)  # forgotten at the stop, so no later test starts a chunk of it
    browser_trace.stopping()
    assert 1 == 2


@pytest.fixture(scope="module")
def shared():
    context = made("shared", lasting=True)
    yield context
    context.close()


def test_shared_1(shared):
    pass


def test_shared_2(shared):
    assert 1 == 2


def test_shared_3(shared):
    pass
'''

# A second file, so that under xdist another worker may run it
OFFLINE2 = STAND_IN + '''

def test_fails_in_another_file():
    made("other")
    assert 1 == 2
'''


def _outcomes(junit: Path) -> dict:
    """{test name: sorted kinds of its failure / error / skipped elements}."""
    found = {}
    for case in ET.parse(junit).getroot().iter("testcase"):
        kinds = sorted(e.tag for e in case if e.tag in ("failure", "error", "skipped"))
        found[case.get("name")] = sorted(found.get(case.get("name"), []) + kinds)
    return found


def _nested(tmp_path, files: dict, workers: str, traced: bool, extra_env=None):
    """A nested pytest run of `files` with the plugin, the switch on or off: (result, outcomes, the inner basetemp)."""
    for name, text in files.items():
        (tmp_path / name).write_text(text, encoding="utf-8")
    env = {k: v for k, v in os.environ.items()
           if k not in ("PYTEST_XDIST_WORKER", "PYTEST_XDIST_WORKER_COUNT", "PYTEST_ADDOPTS",
                        "FINDALINE_TEST_HOSTS_LOG", browser_trace.VARIABLE)}
    env["PYTHONPATH"] = os.pathsep.join([str(TESTS), str(tmp_path)])
    if traced:
        env[browser_trace.VARIABLE] = "1"
    env.update(extra_env or {})
    inner = tmp_path / "inner"
    result = subprocess.run([sys.executable, "-m", "pytest", "-p", "browser_hosts", "-p", "no:cacheprovider", "-q",
                             "-n", workers, "--dist", "loadfile", f"--junitxml={tmp_path / 'junit.xml'}",
                             f"--basetemp={inner}", *[n for n in files if n.startswith("test_")]],
                            cwd=tmp_path, env=env, capture_output=True, text=True, encoding="utf-8", timeout=600)
    return result, _outcomes(tmp_path / "junit.xml"), inner


def _traces(inner: Path) -> dict:
    """{file name: its path relative to the inner basetemp} of every trace a nested run left."""
    return {p.name: p.relative_to(inner).as_posix() for p in inner.rglob("*.zip") if p.parent.name == "traces"}


def _log(path: Path) -> dict:
    """{label: [(call, argument), ...]} of the stand-ins' calls, in their order."""
    calls = {}
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            label, call, *argument = json.loads(line)
            calls.setdefault(label, []).append((call, argument[0] if argument else None))
    return calls


OFFLINE_KINDS = {"test_passes": [], "test_fails": ["failure"], "test_fails_closed_in_its_body": ["failure"],
                 "test_passes_closed_in_its_body": [], "test_fails_closed_by_a_finalizer": ["failure"],
                 "test_teardown_fails": ["error"], "test_the_guard_fails_it": ["error"], "test_skipped": ["skipped"],
                 "test_a_playwright_stops": ["failure"], "test_shared_1": [], "test_shared_2": ["failure"],
                 "test_shared_3": [], "test_fails_in_another_file": ["failure"]}


@pytest.mark.parametrize("workers", ["0", "2"])
def test_a_failed_test_keeps_its_part(tmp_path, workers):
    """With stand-in contexts, alone and under xdist (each worker's traces in its own basetemp, popen-gwN): tracing
    starts as a context is made (screenshots and snapshots, not the sources), titled with the test; a failed test
    keeps a file per context (its call, its teardown, the guard's error at its teardown; a context closed in its body
    or by a finalizer wrote its file at the close); a passed or skipped test keeps none (a file written at a close is
    removed); a Playwright's stop writes the chunk and forgets the context; a module's shared context gives each test
    its own chunk and the failed test its own file, the passed ones' dropped."""
    log = tmp_path / "calls.jsonl"
    result, kinds, inner = _nested(tmp_path, {"test_offline.py": OFFLINE, "test_offline2.py": OFFLINE2}, workers,
                                   True, {"TRACE_LOG": str(log)})
    assert kinds == OFFLINE_KINDS, result.stdout + result.stderr
    traces = _traces(inner)
    assert sorted(traces) == ["test_offline-test_a_playwright_stops-1.zip", "test_offline-test_fails-1.zip", "test_offline-test_fails_closed_by_a_finalizer-1.zip",
                              "test_offline-test_fails_closed_in_its_body-1.zip", "test_offline-test_shared_2-1.zip",
                              "test_offline-test_teardown_fails-1.zip", "test_offline-test_the_guard_fails_it-1.zip",
                              "test_offline2-test_fails_in_another_file-1.zip"], traces
    folders = {Path(rel).parent.as_posix() for rel in traces.values()}
    if workers == "0":
        assert folders == {"traces"}
    else:
        assert all(f.startswith("popen-gw") and f.endswith("/traces") for f in folders), folders
    assert (inner / traces["test_offline-test_shared_2-1.zip"]).read_text(encoding="utf-8") == "shared"
    calls = _log(log)
    node = "test_offline.py::"
    options = ["screenshots", "snapshots"]
    assert calls["passes"] == [("start", node + "test_passes"), ("stop_chunk", None)]
    assert calls["fails"] == [("start", node + "test_fails"), ("stop_chunk", "test_offline-test_fails-1.zip")]
    assert calls["closed_in_body"] == [("start", node + "test_fails_closed_in_its_body"),
                                       ("stop_chunk", "test_offline-test_fails_closed_in_its_body-1.zip")]
    assert calls["closed_passing"] == [("start", node + "test_passes_closed_in_its_body"),
                                       ("stop_chunk", "test_offline-test_passes_closed_in_its_body-1.zip")]
    assert calls["finalizer"] == [("start", node + "test_fails_closed_by_a_finalizer"),
                                  ("stop_chunk", "test_offline-test_fails_closed_by_a_finalizer-1.zip")]
    assert calls["raising"] == [("start", node + "test_teardown_fails"),
                                ("stop_chunk", "test_offline-test_teardown_fails-1.zip")]
    assert calls["guard"] == [("start", node + "test_the_guard_fails_it"),
                              ("stop_chunk", "test_offline-test_the_guard_fails_it-1.zip")]
    assert calls["skipped"] == [("start", node + "test_skipped"), ("stop_chunk", None)]
    assert calls["stopped"] == [("start", node + "test_a_playwright_stops"),
                                ("stop_chunk", "test_offline-test_a_playwright_stops-1.zip")]  # then forgotten
    assert calls["shared"] == [("start", node + "test_shared_1"), ("stop_chunk", None),
                               ("start_chunk", node + "test_shared_2"), ("stop_chunk", "test_offline-test_shared_2-1.zip"),
                               ("start_chunk", node + "test_shared_3"), ("stop_chunk", "test_offline-test_shared_3-1.zip")]
    with open(log, encoding="utf-8") as f:
        starts = [json.loads(line)[3] for line in f if json.loads(line)[1] == "start"]
    assert starts and all(s == options for s in starts)  # Tracing.start's options that are on: never the sources


def test_off_nothing_is_traced(tmp_path):
    """The switch off: the same run calls no stand-in's tracing and leaves no `traces/` folder."""
    log = tmp_path / "calls.jsonl"
    result, kinds, inner = _nested(tmp_path, {"test_offline.py": OFFLINE, "test_offline2.py": OFFLINE2}, "0", False,
                                   {"TRACE_LOG": str(log)})
    assert kinds == OFFLINE_KINDS, result.stdout + result.stderr
    assert not log.exists() and not any(inner.rglob("traces")), _log(log)


# --- real pages, in a nested run -------------------------------------------------------------------------------------

# The page of the scratch tests: buttons whose clicks are actions of the trace
PAGE = b"""<!doctype html><title>trace</title>
<button id="go" onclick="document.title='go'">go</button><button id="one">one</button>
<button id="two">two</button><button id="three">three</button>"""


def start():
    """Playwright's sync API, to be entered (the scratch tests' `with start() as p`)."""
    from playwright.sync_api import sync_playwright
    return sync_playwright()


def launch(p):
    return p.chromium.launch(channel="msedge", headless=True)


def persistent(p, folder):
    return p.chromium.launch_persistent_context(str(folder), channel="msedge", headless=True)



# Each test fails mid-way on a Playwright call whose error carries a marker of its own (steps()), in one way its
# context ends. First the tests on a module's browser (its Playwright alive through them), then, in a file of their
# own, those that start their own Playwright
REAL = '''
import pytest

from http_server import HttpServer
from test_browser_trace import PAGE, launch, start


def steps(page, site, marker):
    page.goto(site)
    page.click("#go")
    page.evaluate("(m) => { throw new Error(m); }", marker)  # fails: the error carries the marker


@pytest.fixture(scope="module")
def site():
    server = HttpServer()
    server.add("/p.html", PAGE, "text/html")
    yield server.url("/p.html")
    server.close()


@pytest.fixture(scope="module")
def browser():
    with start() as p:
        browser = launch(p)
        yield browser
        browser.close()


def test_with_block(browser, site):
    with browser.new_context() as context:
        steps(context.new_page(), site, "marker-with-block")


@pytest.fixture
def own(browser):
    context = browser.new_context()
    yield context
    context.close()


def test_finalizer(own, site):
    steps(own.new_page(), site, "marker-finalizer")


def test_owned_page(browser, site):
    page = browser.new_page()
    try:
        steps(page, site, "marker-owned-page")
    finally:
        page.close()


def test_passes(browser, site):
    with browser.new_context() as context:
        page = context.new_page()
        page.goto(site)
        page.click("#go")


@pytest.fixture(scope="module")
def shared(browser, site):
    page = browser.new_context().new_page()
    page.goto(site)
    yield page
    page.context.close()


def test_shared_1(shared):
    shared.click("#one")


def test_shared_2(shared):
    shared.click("#two")
    shared.evaluate("(m) => { throw new Error(m); }", "marker-shared")


def test_shared_3(shared):
    shared.click("#three")
'''

REAL_OWN = '''
from test_browser_trace import persistent, launch, start
from test_real import site, steps  # noqa: F401


def test_browser_close(site):
    with start() as p:
        browser = launch(p)
        try:
            steps(browser.new_context().new_page(), site, "marker-browser-close")
        finally:
            browser.close()


def test_end_of_block(site):
    with start() as p:
        steps(launch(p).new_context().new_page(), site, "marker-end-of-block")


def test_persistent(site, tmp_path):
    with start() as p:
        context = persistent(p, tmp_path / "profile")
        try:
            steps(context.new_page(), site, "marker-persistent")
        finally:
            context.close()
'''

# The switch off: no close is wrapped, no context is traced (the test's own Tracing.start succeeds, where a second
# start fails); it fails, so that a trace, if any were made, would be kept. The same test with the switch on fails
# at that start
UNTRACED = '''
from playwright.sync_api import BrowserContext

import browser_trace
from test_browser_trace import launch, start


def test_untraced():
    with start() as p:
        browser = launch(p)
        context = browser.new_context()
        context.tracing.start()  # with the switch on: "Tracing has been already started"
        context.tracing.stop()
        assert not getattr(BrowserContext.close, "browser_trace", False)
        assert browser_trace.traced() == []
        browser.close()
    assert 1 == 2, "on purpose"
'''

REAL_FILES = {"test_real.py": REAL, "test_real_own.py": REAL_OWN, "test_untraced.py": UNTRACED}
REAL_FAILED = {"with_block": "test_real", "finalizer": "test_real", "owned_page": "test_real",
               "browser_close": "test_real_own", "end_of_block": "test_real_own", "persistent": "test_real_own"}


def _browser_or_skip():
    import importlib.util
    if not os.path.exists(EDGE):
        pytest.skip("needs Microsoft Edge")
    if importlib.util.find_spec("playwright") is None:
        pytest.skip("needs Playwright (group ui)")


def read_trace(zip_path: Path):
    """What a trace's zip holds (Playwright 1.64's format, trace version 10): (the titles of its `context-options`
    events, [(the method of each Playwright call, its parameters as JSON text, its error or None)]) from the `before`
    and `after` events of every `.trace` entry. The zip must hold `.trace` and `.network` entries, and DOM snapshots
    (`frame-snapshot` events). Screenshots (screencast/*.jpeg) are not asserted: the screencast sends a frame when
    the page paints, and a step of a few milliseconds may end before the first one (the measured traces of a test
    of the suite hold them)."""
    with zipfile.ZipFile(zip_path) as z:
        names = z.namelist()
        assert any(n.endswith(".trace") for n in names) and any(n.endswith(".network") for n in names), names
        titles, kinds, before, after = [], set(), {}, {}
        for name in names:
            if name.endswith(".trace"):
                for line in z.read(name).decode("utf-8").splitlines():
                    event = json.loads(line)
                    kinds.add(event.get("type"))
                    if event.get("type") == "context-options":
                        titles.append(event.get("title"))
                    elif event.get("type") == "before":
                        before[event["callId"]] = event
                    elif event.get("type") == "after":
                        after[event["callId"]] = event
    assert "frame-snapshot" in kinds, sorted(map(str, kinds))
    return titles, [(e.get("method"), json.dumps(e.get("params")), (after.get(call) or {}).get("error"))
                    for call, e in before.items()]


def _failed_with(found: list, marker: str) -> bool:
    return any(marker in params and error and marker in json.dumps(error) for _, params, error in found)


def test_a_real_page_s_trace_survives_every_close(tmp_path):
    """Edge through Playwright, the switch on: a test that fails mid-way leaves one readable trace (Playwright's zip:
    its `.trace` and `.network` entries, DOM snapshots, the chunk titled with the test) holding its steps and the
    failing call with its marker and error, whether its context was closed by a `with` block's end, a fixture's finalizer, the close of
    a page of Browser.new_page, Browser.close without a close of the context, the end of a Playwright block without
    any close, or the close of a persistent context; a passing test leaves none; of a module's shared context the
    failed test keeps its own chunk only (its click and marker, not the passed tests' clicks)."""
    _browser_or_skip()
    result, kinds, inner = _nested(tmp_path, REAL_FILES, "0", True)
    expected = {f"test_{case}": ["failure"] for case in REAL_FAILED}
    expected.update({"test_passes": [], "test_shared_1": [], "test_shared_2": ["failure"], "test_shared_3": [],
                     "test_untraced": ["failure"]})
    assert kinds == expected, result.stdout + result.stderr
    assert "Tracing has been already started" in result.stdout, result.stdout  # test_untraced's own start, switch on
    traces = _traces(inner)
    assert sorted(traces) == sorted([f"{module}-test_{case}-1.zip" for case, module in REAL_FAILED.items()]
                                    + ["test_real-test_shared_2-1.zip", "test_untraced-test_untraced-1.zip"]), traces
    for case, module in REAL_FAILED.items():
        titles, found = read_trace(inner / traces[f"{module}-test_{case}-1.zip"])
        methods = [m for m, _, _ in found]
        assert titles == [f"{module}.py::test_{case}"] and "goto" in methods and "click" in methods, (case, titles,
                                                                                                      methods)
        assert _failed_with(found, f"marker-{case.replace('_', '-')}"), (case, found)
    titles, shared = read_trace(inner / traces["test_real-test_shared_2-1.zip"])
    assert titles == ["test_real.py::test_shared_2"] and _failed_with(shared, "marker-shared"), (titles, shared)
    clicked = [json.loads(params).get("selector") for method, params, _ in shared if method == "click"]
    assert clicked == ["#two"], shared
    assert "goto" not in [m for m, _, _ in shared]  # the fixture's goto was test_shared_1's
    assert "browser_trace:" not in result.stderr, result.stderr  # no chunk failed to be written


def test_off_a_real_page_is_not_traced(tmp_path):
    """The switch off, the same failing tests: no `traces/` folder; no close is wrapped and no context traced."""
    _browser_or_skip()
    result, kinds, inner = _nested(tmp_path, REAL_FILES, "0", False)
    assert kinds["test_untraced"] == ["failure"] and "on purpose" in result.stdout, result.stdout
    assert all(kinds[f"test_{case}"] == ["failure"] for case in REAL_FAILED), kinds
    assert not any(inner.rglob("traces")), _traces(inner)
