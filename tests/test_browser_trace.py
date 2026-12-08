"""tests/browser_trace.py: the tracing switch (FINDALINE_TEST_TRACE). Off it changes nothing; on, a failed test keeps
a readable trace of each context that was open during it, under its basetemp's `traces/`, whoever closed the
context; a passed test keeps none; while a key the app puts into its pages (or a 3D ring URL with a query) is in the
environment it stays off and says so, naming the variable, never its value; a tracing call that fails never changes a
test's outcome.

The switch's reading, the keys and the files' names are tested here; the hooks in nested pytest runs with the plugin
(`-p browser_hosts`, the pattern of tests/test_browser_hosts.py: the child's environment without secret-named
variables (test_held_port's `nested_env`), without the xdist worker's variables and without the page keys, with the
switch set or removed explicitly, as the outer run may be traced itself). One nested run feeds stand-in contexts (no
browser: it runs everywhere, alone and under xdist), some of whose tracing calls raise, and a stand-in key (a made-up
value); one drives real pages in Edge (skipped without Edge or Playwright), a test per way a context ends, each
failing mid-way on a Playwright call that carries a marker of its own, which is then looked for in the trace's zip.
The scratch tests' sources take Playwright's start, launches and page from this file (start(), launch(),
persistent(), PAGE), so that their strings hold no Playwright code that tests/test_browser_hosts.py's source checks
cannot read. Every page they open is this PC's.

What a failure prints: the asserts' messages give a nested run's whole output (paths into tests/, the home folder
among them), and pytest prints `tmp_path` in any failure. The nested run's environment stays in `_nested`'s frame,
out of what `-l` shows of a test's own; `-l` shows it when the failure is raised inside `_nested` (the nested run's
timeout, a JUnit file it did not write), as `_nested`'s local and as `subprocess.run`'s `env`: this process's
environment without secret-named variables (paths that name the user, the PC's name), with what `_nested` plants
(PYTHONPATH, the switch, TRACE_LOG, and a key test's made-up key or ring URL).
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
from test_held_port import nested_env  # noqa: E402

TESTS = Path(__file__).resolve().parent
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"


STAND_IN_KEY = "stand-in-value-not-a-key-5e1d"  # made up: stands for a key in the environment, never a real one
# A ring URL whose query holds that made-up key (as a ring server's key would be), and one without a query
RING_WITH_KEY = "https://tiles.example.invalid/{z}/{x}/{y}.webp?key=" + STAND_IN_KEY
RING_PLAIN = "https://tiles.example.invalid/{z}/{x}/{y}.webp"
HELD = (*browser_trace.KEYS, browser_trace.RING_URL)  # the variables that may keep the switch off


def test_the_switch_reads_the_variable():
    """Unset, and "", "0", "off", "false" or "no" in any case with spaces around, are off (the project's other
    switches take "off": tests/conftest.py); "1" (the one to use) and any other value are on."""
    assert browser_trace.VARIABLE == "FINDALINE_TEST_TRACE"
    off = (None, "", " ", "0", "off", "OFF", " Off ", "false", "False", "no", "NO")
    assert [browser_trace.wanted(v) for v in off] == [False] * len(off)
    assert [browser_trace.wanted(v) for v in ("1", "yes", "on", "true")] == [True] * 4


def test_the_keys_are_those_the_app_puts_into_its_pages():
    """KEYS are the variables of settings.WebKeys, the keys web.py puts into its pages (web.key_meta's meta element,
    runs.js's FINDALINE_APP), so a new page key keeps the switch off too."""
    import settings
    assert set(browser_trace.KEYS) == {name.upper() for name in settings.WebKeys.model_fields}
    # RING_URL is the variable of settings.ViewSettings.ring_url
    assert "ring_url" in settings.ViewSettings.model_fields
    assert browser_trace.RING_URL == settings.ViewSettings.model_config["env_prefix"] + "RING_URL"
    assert settings.ViewSettings(ring_url=RING_WITH_KEY).ring_url == RING_WITH_KEY  # a query passes its validator


def test_a_key_is_looked_for_as_settings_reads_it(monkeypatch):
    """A key counts when set with a value: its name in any case (pydantic-settings reads it so, on Linux too), a value
    of only spaces none (settings._read_key). The ring's URL counts when it holds a query string, not without one."""
    for name in [n for n in os.environ if n.upper() in HELD]:
        monkeypatch.delenv(name)
    assert browser_trace.key_set() is None
    monkeypatch.setenv("ESRI_API_KEY", "  ")
    assert browser_trace.key_set() is None
    monkeypatch.setenv("FINDALINE_3D_RING_URL", RING_PLAIN)
    assert browser_trace.key_set() is None
    monkeypatch.setenv("findaline_3d_ring_url", RING_WITH_KEY)
    assert browser_trace.key_set() == "FINDALINE_3D_RING_URL"
    monkeypatch.setenv("esri_api_key", STAND_IN_KEY)
    assert browser_trace.key_set() == "ESRI_API_KEY"


def test_an_error_s_first_line():
    """What a `browser_trace:` line says of an error: its first line, at most 200 characters, else its type's name."""
    first = browser_trace._first_line
    assert first(RuntimeError("Target page, context or browser has been closed\nCall log: ...")) == \
        "Target page, context or browser has been closed"
    assert first(RuntimeError("")) == "RuntimeError" and first(OSError()) == "OSError"
    assert first(RuntimeError("  \n" + "x" * 300)) == "x" * 200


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

# A stand-in context records every Playwright call of the switch into a file of its process, TRACE_LOG.<pid> (one
# JSON line each: [the context's label, the call, its argument]; xdist's workers would interleave their appends to one
# file), and writes a small file where stop_chunk is given a path. One that
# is not `lasting` stands for a context gone after its test (its browser closed): a chunk for another test raises.
# `fails` names its calls that raise after they are noted: "start", "save" (stop_chunk with a path), "drop" (without)
STAND_IN = '''
import json
import os

import pytest

import browser_hosts
import browser_trace

LOG = f"{os.environ['TRACE_LOG']}.{os.getpid()}"


def note(*what):
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(json.dumps(list(what)) + "\\n")


class Tracing:
    def __init__(self, label, lasting, fails):
        self.label, self.lasting, self.fails, self.title = label, lasting, fails, None

    def start(self, title=None, **options):
        self.title = title
        note(self.label, "start", title, sorted(k for k, v in options.items() if v))
        if "start" in self.fails:
            raise RuntimeError("stand-in: tracing cannot start")

    def start_chunk(self, title=None):
        if not self.lasting and title != self.title:
            raise RuntimeError("Target page, context or browser has been closed")
        note(self.label, "start_chunk", title)

    def stop_chunk(self, path=None):
        note(self.label, "stop_chunk", os.path.basename(path) if path else None)
        if ("save" if path else "drop") in self.fails:
            raise RuntimeError("stand-in: the chunk cannot be " + ("written" if path else "dropped"))
        if path:
            with open(path, "w", encoding="utf-8") as f:
                f.write(self.label)


class Manager:
    """Stands for Playwright's PlaywrightContextManager, which browser_hosts' wrapper of its __exit__ hands to
    stopping(): `_exit_was_called` once it has stopped (a second stop is a no-op for Playwright)."""

    def __init__(self, stopped=False):
        self._exit_was_called = stopped


class Context:
    browser = None

    def __init__(self, label, lasting, fails):
        self.tracing = Tracing(label, lasting, fails)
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


def made(label, watched=False, lasting=False, fails=()):
    context = Context(label, lasting, fails)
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
    browser_trace.stopping(Manager())
    assert 1 == 2


def test_a_stopped_playwright_stops_again():
    context = made("restopped", lasting=True)
    before = browser_trace.traced()  # [context] with the switch on, [] off
    browser_trace.stopping(Manager(stopped=True))  # changes nothing: the context is a later Playwright's
    assert browser_trace.traced() == before
    context.close()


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

# Tracing calls that raise: the outcome stays the test's own. And a failed test with two contexts
OFFLINE3 = STAND_IN + '''

def test_start_fails_passing():
    made("start_fails_passing", fails=("start",))


def test_start_fails_failing():
    made("start_fails_failing", fails=("start",))
    assert 1 == 2


def test_save_fails_failing():
    made("save_fails_failing", fails=("save",))
    assert 1 == 2


def test_save_fails_at_a_close_passing():
    made("save_fails_at_close", fails=("save",)).close()


def test_drop_fails_passing():
    made("drop_fails_passing", fails=("drop",))


def test_two_contexts_failing():
    made("first")
    made("second")
    assert 1 == 2
'''

OFFLINE_FILES = {"test_offline.py": OFFLINE, "test_offline2.py": OFFLINE2, "test_offline_errors.py": OFFLINE3}


def _outcomes(junit: Path) -> dict:
    """{test name: sorted kinds of its failure / error / skipped elements}."""
    found = {}
    for case in ET.parse(junit).getroot().iter("testcase"):
        kinds = sorted(e.tag for e in case if e.tag in ("failure", "error", "skipped"))
        found[case.get("name")] = sorted(found.get(case.get("name"), []) + kinds)
    return found


def _captured(junit: Path) -> dict:
    """{test name: what it wrote on stderr while pytest captured it} (the nested runs' JUnit files hold it)."""
    return {case.get("name"): "".join(e.text or "" for e in case if e.tag == "system-err")
            for case in ET.parse(junit).getroot().iter("testcase")}


def _nested(tmp_path, files: dict, workers: str, traced: bool, extra_env=None):
    """A nested pytest run of `files` with the plugin, the switch on or off, in this process's environment without
    secret-named variables (test_held_port's `nested_env`) and without a page key, then `extra_env` (which may plant
    one): (result, outcomes, the inner basetemp). Its JUnit file holds each test's captured stderr."""
    for name, text in files.items():
        (tmp_path / name).write_text(text, encoding="utf-8")
    env = {k: v for k, v in nested_env("PYTEST_XDIST_WORKER", "PYTEST_XDIST_WORKER_COUNT", "PYTEST_ADDOPTS",
                                       "FINDALINE_TEST_HOSTS_LOG", browser_trace.VARIABLE).items()
           if k.upper() not in HELD}
    env["PYTHONPATH"] = os.pathsep.join([str(TESTS), str(tmp_path)])
    if traced:
        env[browser_trace.VARIABLE] = "1"
    env.update(extra_env or {})
    inner = tmp_path / "inner"
    result = subprocess.run([sys.executable, "-m", "pytest", "-p", "browser_hosts", "-p", "no:cacheprovider", "-q",
                             "-n", workers, "--dist", "loadfile", f"--junitxml={tmp_path / 'junit.xml'}",
                             "-o", "junit_logging=system-err", f"--basetemp={inner}",
                             *[n for n in files if n.startswith("test_")]],
                            cwd=tmp_path, env=env, capture_output=True, text=True, encoding="utf-8", timeout=600)
    return result, _outcomes(tmp_path / "junit.xml"), inner


def _traces(inner: Path) -> dict:
    """{file name: its path relative to the inner basetemp} of every trace a nested run left."""
    return {p.name: p.relative_to(inner).as_posix() for p in inner.rglob("*.zip") if p.parent.name == "traces"}


def _logged(path: Path) -> list:
    """Every line the stand-ins logged, from the files of all processes (`<path>.<pid>`; a label's lines are all in
    one, as a test runs in one process), each file in its order."""
    return [json.loads(line) for part in sorted(path.parent.glob(path.name + ".*"))
            for line in part.read_text(encoding="utf-8").splitlines()]


def _log(path: Path) -> dict:
    """{label: [(call, argument), ...]} of the stand-ins' calls, in their order."""
    calls = {}
    for label, call, *argument in _logged(path):
        calls.setdefault(label, []).append((call, argument[0] if argument else None))
    return calls


# The outcomes of the stand-ins' tests: the same with the switch off, on, and kept off by a key
OFFLINE_KINDS = {"test_passes": [], "test_fails": ["failure"], "test_fails_closed_in_its_body": ["failure"],
                 "test_passes_closed_in_its_body": [], "test_fails_closed_by_a_finalizer": ["failure"],
                 "test_teardown_fails": ["error"], "test_the_guard_fails_it": ["error"], "test_skipped": ["skipped"],
                 "test_a_playwright_stops": ["failure"], "test_a_stopped_playwright_stops_again": [],
                 "test_shared_1": [], "test_shared_2": ["failure"], "test_shared_3": [],
                 "test_fails_in_another_file": ["failure"], "test_start_fails_passing": [],
                 "test_start_fails_failing": ["failure"], "test_save_fails_failing": ["failure"],
                 "test_save_fails_at_a_close_passing": [], "test_drop_fails_passing": [],
                 "test_two_contexts_failing": ["failure"]}


@pytest.mark.parametrize("workers", ["0", "2"])
def test_a_failed_test_keeps_its_part(tmp_path, workers):
    """With stand-in contexts, alone and under xdist (each worker's traces in its own basetemp, popen-gwN): tracing
    starts as a context is made (screenshots and snapshots, not the sources), titled with the test; a failed test
    keeps a file per context (its call, its teardown, the guard's error at its teardown; a context closed in its body
    or by a finalizer wrote its file at the close; two contexts give `-1` and `-2`, in the order they were made); a
    passed or skipped test keeps none (a file written at a close is removed); a Playwright's stop writes the chunk and
    forgets the context, a second stop of a stopped one changes nothing; a module's shared context gives each test its
    own chunk and the failed test its own file, the passed ones' dropped. A tracing call that raises (a start, a
    write, a drop) leaves the outcome as it is with the switch off; a failed start or write is a `browser_trace:` line
    on stderr (captured with the test's output when it happens during the test, else the run's own)."""
    log = tmp_path / "calls.jsonl"
    result, kinds, inner = _nested(tmp_path, OFFLINE_FILES, workers, True, {"TRACE_LOG": str(log)})
    assert kinds == OFFLINE_KINDS, result.stdout + result.stderr
    traces = _traces(inner)
    assert sorted(traces) == ["test_offline-test_a_playwright_stops-1.zip", "test_offline-test_fails-1.zip",
                              "test_offline-test_fails_closed_by_a_finalizer-1.zip",
                              "test_offline-test_fails_closed_in_its_body-1.zip", "test_offline-test_shared_2-1.zip",
                              "test_offline-test_teardown_fails-1.zip", "test_offline-test_the_guard_fails_it-1.zip",
                              "test_offline2-test_fails_in_another_file-1.zip",
                              "test_offline_errors-test_two_contexts_failing-1.zip",
                              "test_offline_errors-test_two_contexts_failing-2.zip"], traces
    two = "test_offline_errors-test_two_contexts_failing"
    assert [(inner / traces[f"{two}-{n}.zip"]).read_text(encoding="utf-8") for n in (1, 2)] == ["first", "second"]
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
    assert calls["restopped"] == [("start", node + "test_a_stopped_playwright_stops_again"),
                                  ("stop_chunk", "test_offline-test_a_stopped_playwright_stops_again-1.zip")]
    assert calls["shared"] == [("start", node + "test_shared_1"), ("stop_chunk", None),
                               ("start_chunk", node + "test_shared_2"), ("stop_chunk", "test_offline-test_shared_2-1.zip"),
                               ("start_chunk", node + "test_shared_3"), ("stop_chunk", "test_offline-test_shared_3-1.zip")]
    starts = [line[3] for line in _logged(log) if line[1] == "start"]
    assert starts and all(s == options for s in starts)  # Tracing.start's options that are on: never the sources
    errors = "test_offline_errors.py::"
    assert calls["start_fails_passing"] == [("start", errors + "test_start_fails_passing")]  # then untraced
    assert calls["save_fails_at_close"] == [("start", errors + "test_save_fails_at_a_close_passing"), (
        "stop_chunk", "test_offline_errors-test_save_fails_at_a_close_passing-1.zip")]  # then forgotten
    assert calls["drop_fails_passing"] == [("start", errors + "test_drop_fails_passing"), ("stop_chunk", None)]
    assert calls["first"] == [("start", errors + "test_two_contexts_failing"), ("stop_chunk", f"{two}-1.zip")]
    assert calls["second"] == [("start", errors + "test_two_contexts_failing"), ("stop_chunk", f"{two}-2.zip")]
    captured = _captured(tmp_path / "junit.xml")
    for name in ("test_start_fails_passing", "test_start_fails_failing"):
        assert (f"browser_trace: a context of {errors}{name} is not traced: stand-in: tracing cannot start"
                in captured[name]), captured
    assert (f"browser_trace: a trace of {errors}test_save_fails_at_a_close_passing could not be written: stand-in: "
            "the chunk cannot be written" in captured["test_save_fails_at_a_close_passing"]), captured
    printed = [line for line in result.stderr.splitlines() if line.startswith("browser_trace:")]
    assert printed == [f"browser_trace: a trace of {errors}test_save_fails_failing could not be written: stand-in: "
                       "the chunk cannot be written"], result.stderr  # end()'s, after the test's capture


def test_off_nothing_is_traced(tmp_path):
    """The switch off: the same run calls no stand-in's tracing, leaves no `traces/` folder and prints nothing."""
    log = tmp_path / "calls.jsonl"
    result, kinds, inner = _nested(tmp_path, OFFLINE_FILES, "0", False, {"TRACE_LOG": str(log)})
    assert kinds == OFFLINE_KINDS, result.stdout + result.stderr
    assert not _logged(log) and not any(inner.rglob("traces")), _log(log)
    assert "browser_trace" not in result.stderr + "".join(_captured(tmp_path / "junit.xml").values())


@pytest.mark.parametrize("workers, variable, value, said", [
    ("0", "ESRI_API_KEY", STAND_IN_KEY, "ESRI_API_KEY is set"),
    ("2", "ESRI_API_KEY", STAND_IN_KEY, "ESRI_API_KEY is set"),
    ("0", "FINDALINE_3D_RING_URL", RING_WITH_KEY, "FINDALINE_3D_RING_URL is set with a query, which may hold a key")])
def test_a_key_in_the_environment_keeps_it_off(tmp_path, workers, variable, value, said):
    """The switch on while a page key, or a ring URL with a query, is in the environment (made-up values): nothing is
    traced (no stand-in's tracing is called, no `traces/` folder), the outcomes are those of the switch off, and one
    line on stderr says why, naming the variable, never its value: once a run, also under xdist (not again in each
    worker)."""
    log = tmp_path / "calls.jsonl"
    result, kinds, inner = _nested(tmp_path, OFFLINE_FILES, workers, True, {"TRACE_LOG": str(log), variable: value})
    assert kinds == OFFLINE_KINDS, result.stdout + result.stderr
    assert not _logged(log) and not any(inner.rglob("traces")), _log(log)
    printed = [line for line in result.stderr.splitlines() if "browser_trace" in line]
    assert len(printed) == 1 and printed[0].startswith(
        f"browser_trace: FINDALINE_TEST_TRACE is on, but {said}: nothing is traced"), result.stderr
    everything = result.stdout + result.stderr + (tmp_path / "junit.xml").read_text(encoding="utf-8")
    assert STAND_IN_KEY not in everything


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
        context.new_page().close()  # not the context's own page (as Browser.new_page's is): its close writes nothing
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


def test_second_stop(site):
    first = start().start()
    first.stop()
    with start() as p:
        context = launch(p).new_context()
        first.stop()  # a no-op for Playwright, which stopped it already: the context stays traced
        steps(context.new_page(), site, "marker-second-stop")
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
               "browser_close": "test_real_own", "end_of_block": "test_real_own", "persistent": "test_real_own",
               "second_stop": "test_real_own"}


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
    failing call with its marker and error, whether its context was closed by a `with` block's end (after a page of
    it that is not its own was closed), a fixture's finalizer, the close of a page of Browser.new_page, Browser.close
    without a close of the context, the end of a Playwright block without any close (also after a second stop of an
    earlier, stopped Playwright), or the close of a persistent context; a passing test leaves none; of a module's
    shared context the failed test keeps its own chunk only (its click and marker, not the passed tests' clicks)."""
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
