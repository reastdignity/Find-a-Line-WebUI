"""The tracing switch: with FINDALINE_TEST_TRACE=1 every page of the tests is traced by Playwright, and a failed test
keeps a trace of what its pages did, under the run's basetemp in `traces/`, opened by `playwright show-trace <file>`.

Why: a browser test that fails only now and then (under load: tools/flaky_repeat.py, docs/known-bugs.md) leaves its
assertion's message and its tmp_path, not what its pages showed and asked up to the failure. A trace holds each
Playwright call with its error, a DOM snapshot before and after it, screenshots, the network and the console.

- **Off** (the variable unset, empty or "0"): nothing changes. No wrapper is added, no Playwright call is made, no
  folder is made: configure() reads the variable once per process and every other function returns at once.
- **On** (any other value; "1" is the one to use): every context made through Playwright's public API in the thread
  that runs the tests is traced, the contexts tests/browser_hosts.py reaches (Browser.new_context, Browser.new_page,
  BrowserType.launch_persistent_context: its wrappers call made()). Tracing starts as the context is made, with
  screenshots and DOM snapshots and without the sources (the tests' code is in the repository).
- **A test's part**: one trace chunk per test and context. browser_hosts' pytest_runtest_protocol calls begin() and
  end(): at a test's start a context that is already open (left by an earlier test, or a fixture's of a wider scope:
  module, session) starts a chunk of its own; at the test's end every chunk still running is written, if the test
  failed, or dropped. So a context shared by a module's tests gives the failed test its own part, not the module's.
- **A context closed during the test** writes its chunk before it closes (the closing is the last moment its trace
  can be had), whoever closes it: `BrowserContext.close` (its own call, the end of a `with` block, a fixture's
  finalizer), `Browser.close` (each of its contexts; also `with browser:`), `Page.close` of a page made by
  `Browser.new_page` (which closes its own context), and the end of Playwright's `with` block or `Playwright.stop()`
  without any close (browser_hosts' wrapper of PlaywrightContextManager.__exit__ calls stopping(): every traced
  context is that Playwright's, as a thread holds one sync Playwright at a time). The three closes are wrapped here,
  only when the switch is on (browser_hosts wraps no close). A file written so is kept or removed with the test's
  others at its end.
- **Failed**: pytest counted a failed report of the test (`session.testsfailed` grew between begin() and end()): its
  setup, its call or its teardown, browser_hosts' guard's error at teardown included. A skipped test, an expected
  failure (xfail) and a passed one keep nothing.
- **Where**: `<basetemp>/traces/<the test's node id made safe>-<n>.zip` (name()), n counting the files of the test
  (one per context, in the order they were written). Under pytest-xdist each worker's basetemp is
  `<basetemp>/popen-gwN`: its traces are there. tools/flaky_repeat.py keeps a failed run's basetemp and removes a
  passed one's; a passed test's files are removed at its end (after its teardown), and `traces/` too when it is left
  empty, so a traced full run does not fill its basetemp (Playwright's own temporary folder: Costs, below).

Costs, measured 2026-12-05 on this PC (Playwright 1.64.1; under the test lock's heavy lane, other sessions' runs
beside; each test alone in its own pytest process, three runs untraced and three traced, alternating; the seconds
JUnit gives the test; local/flaky-tests-2026-12-04/T/costs-run.txt):
- the new search's layers box, Edge, two contexts (tests/test_view_kit.py::test_layers_box_is_a_disclosure):
  2.24-2.50 s untraced, 2.33-2.36 s traced, no difference above the noise; a failed run keeps 0.57 MB (two files);
- the coverage page, Edge, one context (tests/test_coverage_page_layout.py::
  test_row_press_goes_to_the_map_and_back_on_a_desktop): 1.75-1.90 s, traced 1.98-2.11 s (+0.2 s, about +12 %);
  keeps 1.6 MB;
- the result view's sheet on an iPhone, WebKit, three contexts, much drawing (tests/test_view_link.py::
  test_sheet_moves[iPhone 13-webkit]): 15.8-16.2 s untraced (one first run 40.2 s), traced 20.2-21.2 s (+4.7 s,
  about +30 %); keeps 22.3 MB (three files of 7.3-7.7 MB).
A passing test's files are written at each close and removed at its end: inside the times above. Playwright also
keeps a traced browser's frames and snapshots in the system's temporary folder (`playwright-artifacts-*`) until the
browser closes, dropped chunks included: peaks of 1.1, 3.8 and 29 MB in the three; a module's browser that lives
through many tests holds more (4.5 to 8 KB per action on a small page). So a traced full run keeps its basetemp
small, not that folder: it grows with each browser's life.

Not covered:
- Headless Edge's `--dump-dom` and `--screenshot` command lines (no Playwright context to trace).
- Playwright in another thread (its contexts are not traced: begin() and end() run in pytest's thread and may not
  call another thread's Playwright, as browser_hosts' flush()) or in a child process (no wrapper there).
- A context whose browser crashed or was killed, or whose Playwright's driver ended before its chunk was written:
  its chunk is lost; a failed save is printed on stderr, the test's outcome stays as it is.
- The guard's own judgement (tests/browser_hosts.py fails a test at its teardown, after the test's steps): the
  trace holds those steps, and the request the guard names in its network tab when the context was traced then.
- A context closed between two tests (no test is running): its chunk is dropped.
"""

import hashlib
import importlib.util
import os
import re
import sys
import threading
from typing import Dict, List, Optional

VARIABLE = "FINDALINE_TEST_TRACE"
FOLDER = "traces"
NAME_LIMIT = 60  # characters of a file's name before "-<n>.zip": the basetemp is kept short on purpose
UNSAFE = re.compile(r"[^A-Za-z0-9._-]+")
# What a trace records (Tracing.start): screenshots for the timeline, DOM snapshots and the network for each action
START = {"screenshots": True, "snapshots": True, "sources": False}


class _Traced:
    """A context being traced: its owner page (a page made by Browser.new_page closes its context), whether a chunk
    of it is running."""
    __slots__ = ("context", "owner", "chunk")

    def __init__(self, context, owner):
        self.context, self.owner, self.chunk = context, owner, True


# Kept per process (an xdist worker is one)
_on = False
_config = None  # pytest's config: its basetemp
_thread: Optional[int] = None  # the thread that runs the tests
_traced: Dict[int, _Traced] = {}  # id(context) -> its record, for the contexts made in that thread and open
_test: Optional[str] = None  # the node id of the test running, None between tests
_failed_before = 0  # session.testsfailed at the test's start
_files: List[str] = []  # the files written during the test running


def wanted(value: Optional[str]) -> bool:
    """Whether the variable's value switches tracing on: unset, empty and "0" do not."""
    return (value or "").strip() not in ("", "0")


def name(nodeid: str) -> str:
    """A test's node id made safe for a file name and short: without the leading `tests/`, `::` as `-`, every run of
    other characters than letters, digits, `.`, `_` and `-` as one `_`; past NAME_LIMIT cut, with 8 hex digits of the
    whole id's hash, so two long ids that differ only at their end stay apart."""
    text = nodeid[len("tests/"):] if nodeid.startswith("tests/") else nodeid
    text = UNSAFE.sub("_", text.replace(".py::", "-").replace("::", "-")).strip("._-")
    if len(text) > NAME_LIMIT or not text:
        text = text[:NAME_LIMIT - 9].rstrip("._-") + "-" + hashlib.sha1(nodeid.encode("utf-8")).hexdigest()[:8]
    return text


def traced() -> List[object]:
    """The contexts being traced now (for the tests of this module)."""
    return [record.context for record in _traced.values()]


def configure(config) -> bool:
    """Reads the switch (once per process: browser_hosts' pytest_configure). When it is on and Playwright is
    installed, wraps the three closes. Returns whether tracing is on."""
    global _on, _config, _thread
    _on = wanted(os.environ.get(VARIABLE))
    if not _on:
        return False
    _config, _thread = config, threading.get_ident()
    if importlib.util.find_spec("playwright") is not None:
        _wrap_closes()
    return True


def made(context, owner=None) -> None:
    """A context made through the public API (browser_hosts' wrappers): tracing starts, its first chunk with it.
    `owner`: the page of Browser.new_page, whose close closes the context."""
    if not _on or threading.get_ident() != _thread:
        return
    try:
        context.tracing.start(title=_test or "between tests", **START)
    except Exception as error:  # the test goes on untraced: the switch never changes a test's outcome
        print(f"browser_trace: a context of {_test} is not traced: {_first_line(error)}", file=sys.stderr)
        return
    key = id(context)
    _traced[key] = _Traced(context, owner)
    context.on("close", lambda _: _traced.pop(key, None))


def begin(item) -> None:
    """A test starts: every traced context that is open starts its chunk for it."""
    global _test, _failed_before, _thread
    if not _on:
        return
    _test, _failed_before, _thread = item.nodeid, item.session.testsfailed, threading.get_ident()
    _files.clear()
    for key, record in list(_traced.items()):
        if record.chunk:  # made between two tests: its first chunk runs on into this test
            continue
        try:
            record.context.tracing.start_chunk(title=_test)
            record.chunk = True
        except Exception:  # closed, its browser or Playwright gone: nothing more can come from it
            _traced.pop(key, None)


def end(item) -> None:
    """A test ended (after its teardown and its reports): the chunks still running are written if it failed, else
    dropped; a passed test's files are removed."""
    global _test
    if not _on or _test is None:
        return
    failed = item.session.testsfailed > _failed_before
    for key, record in list(_traced.items()):
        if record.chunk:
            record.chunk = False
            _stop_chunk(key, record, keep=failed)
    if not failed:
        for path in _files:
            try:
                os.remove(path)
            except OSError:
                pass
        if _files:
            try:
                os.rmdir(os.path.dirname(_files[0]))  # only when empty
            except OSError:
                pass
    _files.clear()
    _test = None


def closing(context) -> None:
    """A context is about to close (the wrappers of the closes): its running chunk is written for the test running
    (kept or removed at the test's end); between two tests it is dropped with the context."""
    if not _on or threading.get_ident() != _thread:
        return
    record = _traced.pop(id(context), None)
    if record is None or not record.chunk or _test is None:
        return
    record.chunk = False
    _stop_chunk(id(context), record, keep=True)


def stopping() -> None:
    """A Playwright is about to stop (the end of its `with` block or Playwright.stop(): browser_hosts' wrapper):
    every traced context is its own, as one thread holds one sync Playwright at a time (a second one's start raises
    "Sync API inside the asyncio loop": measured), so each writes its running chunk for the test running and all are
    forgotten (between two tests the chunks are dropped with them)."""
    if not _on or threading.get_ident() != _thread:
        return
    for key, record in list(_traced.items()):
        if record.chunk and _test is not None:
            record.chunk = False
            _stop_chunk(key, record, keep=True)
    _traced.clear()


def _path() -> str:
    folder = os.path.join(str(_config._tmp_path_factory.getbasetemp()), FOLDER)  # pytest's own basetemp (xdist's)
    os.makedirs(folder, exist_ok=True)
    stem, n = name(_test), len(_files) + 1
    while os.path.exists(os.path.join(folder, f"{stem}-{n}.zip")):
        n += 1
    return os.path.join(folder, f"{stem}-{n}.zip")


def _stop_chunk(key: int, record: _Traced, keep: bool) -> bool:
    """Stops the record's chunk, written to a new file of the test running when `keep`, else dropped. False (and the
    record forgotten) when the context cannot answer any more, printed on stderr when a file was wanted. Never
    raises: it runs in a test's close and in the protocol hook."""
    path = None
    try:
        path = _path() if keep else None
        record.context.tracing.stop_chunk(path=path)
    except Exception as error:
        _traced.pop(key, None)
        if keep:
            print(f"browser_trace: a trace of {_test} could not be written: {_first_line(error)}", file=sys.stderr)
            if path and os.path.exists(path):
                _files.append(path)
        return False
    if path:
        _files.append(path)
    return True


def _first_line(error: BaseException) -> str:
    return (str(error).strip().splitlines() or [type(error).__name__])[0][:200]


def _wrap_closes() -> None:
    """Wraps BrowserContext.close, Browser.close and Page.close (once per process): each writes the chunks it would
    end before it closes."""
    from playwright.sync_api import Browser, BrowserContext, Page
    if getattr(BrowserContext.close, "browser_trace", False):
        return
    context_close, browser_close, page_close = BrowserContext.close, Browser.close, Page.close

    def _context_close(self, *args, **kwargs):
        closing(self)
        return context_close(self, *args, **kwargs)

    def _browser_close(self, *args, **kwargs):
        if threading.get_ident() == _thread:
            for record in list(_traced.values()):
                if record.context.browser is self:
                    closing(record.context)
        return browser_close(self, *args, **kwargs)

    def _page_close(self, *args, **kwargs):
        record = _traced.get(id(self.context))
        if record is not None and record.owner is self and not kwargs.get("run_before_unload"):
            closing(record.context)
        return page_close(self, *args, **kwargs)

    for wrapper, wrapped in ((_context_close, context_close), (_browser_close, browser_close),
                             (_page_close, page_close)):
        wrapper.__name__, wrapper.__qualname__, wrapper.__doc__ = wrapped.__name__, wrapped.__qualname__, wrapped.__doc__
        wrapper.browser_trace = True
    BrowserContext.close, Browser.close, Page.close = _context_close, _browser_close, _page_close
