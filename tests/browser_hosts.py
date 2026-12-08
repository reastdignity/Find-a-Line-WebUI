"""The tests' browsers ask no outside host, and a test whose page asks a host off the allowed list fails, naming it.

Why: the browser tests waited for OpenTopoMap's tiles, and when its servers held connections without answering, the
pages of the new search never loaded (16 of 20 tests of tests/test_start_view.py failed with `Page.goto: Timeout`;
the probe of 2026-12-04, local/flaky-tests-2026-12-04). No test reads a tile's picture: a refused tile changes no
assertion, and a refusal comes at once, where a held connection kept the page (and headless Edge's virtual time)
waiting. Only this PC answers; no test can come to depend on an outside host (there is no way out for a test).

- **This PC** is one definition for the refusal and the guard: 127.0.0.1, ::1, localhost and every name under
  .localhost (THIS_PC and LOCAL_SUFFIX, from which RESOLVER_RULES' exclusions, the WebKit proxy's bypass and local()
  are made; each measured in Chromium, WebKit and headless Edge: local/flaky-tests-2026-12-04/C/build/fix-r1/
  local_matrix.txt). A name ending in a dot (`localhost.`) is not this PC's: Chromium and headless Edge refuse it,
  WebKit's proxy lets it through, and the guard names it in both engines, so no test can come to depend on it.
- **Headless Edge** (`msedge --headless ... --dump-dom`, and the two `--screenshot` lines a person runs by hand, so
  that the picture shows the page as the test saw it): every command line in tests/ carries `*edge_offline()`
  (NO_OUTSIDE_HOSTS; tests/test_browser_hosts.py checks the sources). Every other host, a name or an address, maps
  to "not found", so a request to it fails at once (net::ERR_NAME_NOT_RESOLVED) and nothing leaves the machine.
  tests/regression.py is a script a person runs on real data, not a test: left as it is.
- **Playwright** (in pytest's process and its xdist workers): the plugin's `pytest_configure` (registered by
  tests/conftest.py) calls `install()`, which wraps the public `BrowserType.launch` and
  `BrowserType.launch_persistent_context`, so a new test gets it without knowing. Chromium gets NO_OUTSIDE_HOSTS
  among its arguments (merged: a launch's own `args` stay, its own resolver rules come first); WebKit (and Firefox)
  get a proxy of this process (`refuser()`) that resets each connection at once. A launch's or a context's own
  proxy is kept, and then nothing is refused, in Chromium too (the proxy resolves the names): the source check fails
  any test file but tests/test_browser_hosts.py that passes one. A test's own `route` still answers its own names
  (walks.test, bare.test, example.invalid): a route answers before any name is resolved or any proxy is asked.
- **The guard**: every context made through the public API (`Browser.new_context`, `Browser.new_page`, a persistent
  context) gets a `request` listener (a listener, not a route: any route turns the browser's HTTP cache off). A
  request of the network (http, https, ws, wss; not the browser's own edge:// pages) to a host that is neither this
  PC's, nor a name the tests make up and route themselves (TEST_SUFFIXES), nor on ALLOWED, fails a test at its
  teardown, named with its first URL cut to the path (no query: a key may be in it). A request a route answered is
  judged as any other: the guard judges what the page asks, not who answered.
  Which test: Playwright's sync API hands a context's events over only during a later Playwright call, so the
  teardown hook first fetches them (`flush()`: one round trip per browser of pytest's thread with an open context,
  none when no context is open; a context closed by a finalizer has handed them over in its close), and so does the
  end of a `sync_playwright()` block (Playwright's stop drops the messages it has not read yet). A request is
  reported in the test during which its event arrives, which is the test in which the page asked it (or, for a
  shared page, possibly the time since the previous test's teardown). It is named by its context: a context the
  test made (in its body or a function-scoped fixture): "a page of this test"; a context of a fixture of a wider
  scope: "a shared page, in this test or after the previous test's teardown" (no more is known); a context an
  earlier test made and left open, whose page asked after that test ended: "a page of <that test>, after that test
  ended", failing the test in which it asked. An event that arrives between two tests fails the next test, one after
  the last test is printed at the session's end. Nothing is dropped, except in the cases of "Not covered".
- **`take()`**: forgets what the running test's pages asked; only tests/test_browser_hosts.py may call it (the
  source check pins it), to assert what its own pages asked.
- **Windows' "no buffer space"** (docs/known-bugs.md, flaky-tests item 4: now and then Windows refuses one new
  loopback connection with WSAENOBUFS, and Edge fails one request to the test's own server with
  `net::ERR_NO_BUFFER_SPACE`; the page then misses a script or an answer and a later wait times out): every watched
  context also gets a `requestfailed` listener (one, shared with the measuring log), which takes a snapshot of the
  PC's sockets at that event (tools/socket_snapshot.py: counts only, at most one per test, Windows only) and keeps
  it; a failed report of the test carries it as a section ("socket snapshot ..."), printed under the failure. Before
  a failed report is made the events are fetched (`flush()`), so an event still in Playwright's queue is not missed.
  No retry: the test fails as it would have. tools/held_port.py does the same for a test server's start (a note of
  its error). The section is in pytest's log (also from an xdist worker), not in a JUnit file (pytest writes only
  the captured output there: tools/flaky_repeat.py's `run-<i>.log` holds it, its `.xml` not), and `--tb=line`,
  `--tb=no` or a `--show-capture` other than `all` hide it.

Not covered:
- Playwright's own HTTP client (`page.request`, `context.request`, `playwright.request`): the driver's, not a
  browser's. Chromium's rules do not reach it and it fires no request event; WebKit's proxy covers the first two.
  The suite asks local addresses with it; the source check flags a call whose URL is a literal of another host,
  not a URL built from a variable.
- A context of Playwright running in another thread: flush() does not touch it (a call from pytest's thread would
  leave that thread's event loop marked as running in pytest's thread); its events are judged when that thread
  hands them over.
- With -x or --maxfail, an event handed over by a teardown that pytest runs after the session's end (the print of
  `_between` comes first).
- A browser started by a child process (a tool run with subprocess: the wrapper is not in that process; none does
  today; the source check sees Playwright code in a string, not a tool run by its path).
- The guard on headless Edge (no context to listen to: the rule refuses, but no test fails naming the host; a
  measuring pass reads the net logs that `edge_offline()` adds under FINDALINE_TEST_HOSTS_LOG).
- A test marked xfail (pytest reports the guard's teardown error as the expected failure: the source check keeps
  the marker out of browser test files), and a finalizer that calls pytest.skip (the teardown is reported skipped;
  the guard's message is a note on the skip that the report does not show).
- The socket snapshot where no listener is: headless Edge's command lines, Playwright's own HTTP client, the event
  loop `sync_playwright()` makes (its self-pipe is a loopback connection too), a test's own HTTP client, a test
  server other than held_port's (tests/http_server.py's `HttpServer`, refused at its bind or its start), and a
  failure event that comes after the test's last report (its snapshot is dropped with the test); and WebKit's
  failures, whose text is not Chromium's (none seen: the four failures were Edge's and Python's).

Without Playwright (CI's jobs without the `ui` group, the Linux container) `install()` imports nothing and does
nothing.

The wrappers, `pytest_configure` and `pytest_runtest_protocol` also call tests/browser_trace.py, the tracing switch
(FINDALINE_TEST_TRACE; off, it does nothing).
"""

import contextlib
import importlib.util
import json
import os
import socket
import struct
import sys
import threading
import time
import uuid
from typing import Dict, List, Optional, Tuple
from urllib.parse import urlsplit

import pytest

import browser_trace  # the tracing switch (FINDALINE_TEST_TRACE): called from the wrappers and hooks below

# This PC: the addresses and names that answer in every engine and that the guard counts as local, and the rest
# made from them
THIS_PC = ("127.0.0.1", "::1", "localhost")
LOCAL_SUFFIX = ".localhost"
LOCAL_HOSTS = frozenset(THIS_PC)
RESOLVER_RULES = "MAP * ~NOTFOUND, " + ", ".join(f"EXCLUDE {host}" for host in (*THIS_PC, "*" + LOCAL_SUFFIX))
NO_OUTSIDE_HOSTS = "--host-resolver-rules=" + RESOLVER_RULES
PROXY_BYPASS = ",".join(THIS_PC)  # WebKit's curl: "localhost" also covers every name under .localhost
# Names the tests make up and answer with their own route (walks.test in test_ui_walks, bare.test in test_view_gate2,
# example.invalid in test_web and test_view_parity_pages): reserved, resolved nowhere (RFC 2606, RFC 6761); the
# launch refuses them like any other name when no route answers
TEST_SUFFIXES = (".test", ".invalid", ".example")
NETWORK_SCHEMES = ("http", "https", "ws", "wss")
_RUN = uuid.uuid4().hex[:12]  # this process's files of a measuring pass cannot collide with an earlier run's
_netlogs = iter(range(1, 1 << 30))


def _log_folder() -> Optional[str]:
    folder = os.environ.get("FINDALINE_TEST_HOSTS_LOG")
    if folder:
        os.makedirs(folder, exist_ok=True)
    return folder or None


def edge_offline() -> List[str]:
    """The arguments every headless Edge command line of tests/ carries (`*browser_hosts.edge_offline()`, checked by
    tests/test_browser_hosts.py): NO_OUTSIDE_HOSTS, and in a measuring pass (FINDALINE_TEST_HOSTS_LOG: a folder,
    made if missing) a net log of the run in that folder, which shows every URL the page asked (whole, queries too:
    a measuring pass's folder is a person's own) and how it ended."""
    folder = _log_folder()
    if not folder:
        return [NO_OUTSIDE_HOSTS]
    path = os.path.join(folder, f"netlog-{_RUN}-{next(_netlogs)}.json")
    with open(os.path.join(folder, f"netlogs-{_RUN}.jsonl"), "a", encoding="utf-8") as f:
        f.write(json.dumps({"netlog": os.path.basename(path), "test": os.environ.get("PYTEST_CURRENT_TEST")}) + "\n")
    return [NO_OUTSIDE_HOSTS, f"--log-net-log={path}"]


# The outside hosts a test's page may ask (each refused by the launch, so nothing is asked of them): an entry covers
# the host and its subdomains ("tile.opentopomap.org" covers a., b. and c.tile.opentopomap.org). A page that starts
# asking another host fails the test that opened it, naming the host: the host joins this list with its page and its
# reason, or the page is changed.
ALLOWED = {
    # viewer/src/baselayers.ts OPENTOPO ({s} = a, b, c): the default base layer of every map (the new search's place
    # map, the result map, the layer page, the home screen's thumbnails in ui/Thumb.tsx)
    "tile.opentopomap.org": "base layer OpenTopoMap",
    # viewer/src/baselayers.ts OSM: the base layer "OpenStreetMap" (the layer switch, the result map's phone tests)
    "tile.openstreetmap.org": "base layer OpenStreetMap",
    # viewer/src/layers.ts, the satellite layer (Esri World Imagery) where the page has a key (web.key_meta): the
    # result map's satellite tests (tests/test_web.py, tests/test_view_parity_pages.py with a fake key)
    "ibasemaps-api.arcgis.com": "satellite layer Esri World Imagery",
}

# Kept per process (an xdist worker is one); Playwright's sync API calls the listeners in the test's own thread
_current: Optional[str] = None  # the node id of the test running (setup, call, teardown), None between tests
_scopes: List[str] = []  # the scopes of the fixtures being set up, innermost last
_found: Dict[str, List[Tuple[str, str, str]]] = {}  # node id -> [(host, first URL cut, who asked)]
_between: List[Tuple[str, str, str]] = []  # arrived between tests: handed to the next test
_live: Dict[int, Tuple[object, str, int]] = {}  # id -> (an open context, its owner, the thread it was made in)
SHARED = "<shared>"
WIDE_SCOPES = ("session", "package", "module", "class")


def local(host: Optional[str]) -> bool:
    """Whether `host` is this PC's: what every launch lets through (a name ending in a dot is not)."""
    host = (host or "").lower()
    return host in LOCAL_HOSTS or host.endswith(LOCAL_SUFFIX)


def allowed(host: Optional[str]) -> bool:
    """Whether a page may ask `host`: this PC, a name the tests make up, or an ALLOWED host or its subdomain.
    A URL without a host (data:, blob:, about:) is the page's own."""
    if not host:
        return True
    if local(host):
        return True
    host = host.lower().rstrip(".")
    if host.endswith(TEST_SUFFIXES):
        return True
    return any(host == h or host.endswith("." + h) for h in ALLOWED)


def cut(url: str) -> str:
    """The URL's scheme, host and the start of its path; never its query or fragment (a key may be in either)."""
    parts = urlsplit(url)
    path = parts.path if len(parts.path) <= 40 else parts.path[:40] + "..."
    return f"{parts.scheme}://{parts.netloc.rsplit('@', 1)[-1]}{path}"


# --- the test running, set by the plugin's hooks --------------------------------------------------------------------

def begin(nodeid: str) -> None:
    global _current
    _current = nodeid
    for host, first, who in _between:  # asked between two tests: the first test after them answers for it
        _add(nodeid, host, first, who + ", which arrived between two tests")
    _between.clear()


def end() -> None:
    global _current
    _found.pop(_current, None)
    _snapshots.clear()  # a socket snapshot of a test that passed: nobody reads it
    _current = None


@contextlib.contextmanager
def fixture_scope(scope: str):
    _scopes.append(scope)
    try:
        yield
    finally:
        _scopes.pop()


def found(nodeid: str) -> List[Tuple[str, str, str]]:
    return list(_found.get(nodeid, ()))


def take() -> List[Tuple[str, str]]:
    """The (host, first URL) off the list that the running test's pages asked so far, forgotten. Only for
    tests/test_browser_hosts.py, whose pages ask such a host on purpose (the source check fails any other caller)."""
    return [(host, first) for host, first, _ in _found.pop(_current, [])]


def failure(nodeid: str) -> Optional[str]:
    """The guard's message for the test `nodeid`, or None when no page asked a host off the list."""
    hosts = _found.get(nodeid)
    if not hosts:
        return None
    lines = [f"  {host} (first: {first}) {who}" for host, first, who in hosts]
    return ("pages asked outside hosts that are not on tests/browser_hosts.py ALLOWED (add the host with its page "
            "and reason, or change the page):\n" + "\n".join(lines))


def _add(nodeid: str, host: str, first: str, who: str) -> None:
    hosts = _found.setdefault(nodeid, [])
    if all((h, w) != (host, who) for h, _, w in hosts):
        hosts.append((host, first, who))


def record(owner: str, url: str) -> None:
    """A request to `url` by a context of `owner` (a node id or SHARED), as its event arrives: judged, and kept for
    the test it is reported in (see the module's docstring). Only a URL of the network is judged: the browser's own
    pages are not (Edge's downloads bubble asks edge://downloads-hub/ in the context of a test that downloads)."""
    parts = urlsplit(url)
    host = parts.hostname
    if parts.scheme not in NETWORK_SCHEMES or allowed(host):
        return
    first = cut(url)
    if owner == SHARED:
        who = ("asked by a shared page (a fixture of a wider scope), in this test or after the previous test's "
               "teardown")
    elif owner == _current:
        who = "asked by a page of this test"
    else:
        who = f"asked by a page of {owner}, after that test ended"
    if _current is None:
        _between.append((host, first, who))
    else:
        _add(_current, host, first, who)


def flush() -> float:
    """Fetches the events the browsers have sent for every open context made in this thread: one round trip per
    browser with an open context (cookies() of one of its contexts). A context of another thread is not touched (a
    call from here would leave that thread's event loop marked as running in this one). The events
    that any page of the browser sent before it are handed over before its answer: measured in Chromium and WebKit,
    40 of 40 each, also when the page was another context's (local/flaky-tests-2026-12-04/C/build/fix-r1/
    flush_order.txt). A context whose browser or Playwright is gone is forgotten. Returns the seconds it took."""
    start = time.perf_counter()
    asked = set()
    thread = threading.get_ident()
    for key, (context, _, made_in) in list(_live.items()):
        if made_in != thread:
            continue
        try:
            browser = context.browser or context
            if id(browser) in asked:
                continue
            context.cookies()
            asked.add(id(browser))
        except Exception:  # closed, its Playwright stopped, or another thread's: nothing more can come from it
            _live.pop(key, None)
    return time.perf_counter() - start


# --- the log of a measuring pass (FINDALINE_TEST_HOSTS_LOG: a folder) ----------------------------------------------

def _log(event: str, owner: str, url: str, **extra) -> None:
    parts = urlsplit(url)
    if parts.scheme not in NETWORK_SCHEMES or not parts.hostname or local(parts.hostname):
        return
    folder = _log_folder()
    if not folder:
        return
    line = {"event": event, "test": _current, "owner": owner, "url": cut(url), **extra}
    with open(os.path.join(folder, f"hosts-{_RUN}.jsonl"), "a", encoding="utf-8") as f:
        f.write(json.dumps(line) + "\n")


def watch(context) -> None:
    """The guard's listener on a public BrowserContext, the listener of its failed requests (Windows' "no buffer
    space": no_buffer_space) and the measuring log's, when it is asked for."""
    owner = SHARED if (_current is None or (_scopes and _scopes[-1] in WIDE_SCOPES)) else _current
    key = id(context)
    _live[key] = (context, owner, threading.get_ident())
    context.on("close", lambda _: _live.pop(key, None))
    context.on("request", lambda request: (record(owner, request.url), _log("request", owner, request.url)))
    context.on("requestfailed", lambda request: (no_buffer_space(request),
                                                 _log("failed", owner, request.url, failure=request.failure)))
    if os.environ.get("FINDALINE_TEST_HOSTS_LOG"):
        context.on("response", lambda response: _log("response", owner, response.url, status=response.status))


# --- Windows' "no buffer space": a snapshot of the PC's sockets --------------------------------------------------

TOOLS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools")
NO_BUFFER_SPACE = "ERR_NO_BUFFER_SPACE"  # Chromium's failure text for Windows' WSAENOBUFS (10055) on a connection
_snapshots: List[str] = []  # the snapshot taken during the test running, until a failed report of it carries it


def _socket_snapshot():
    """tools/socket_snapshot.py, the one module object tools/held_port.py also imports (tools/ appended to the path
    when it is not there: searched last, so it hides no other module)."""
    if TOOLS not in sys.path:
        sys.path.append(TOOLS)
    import socket_snapshot
    return socket_snapshot


def no_buffer_space(request) -> None:
    """A watched context's request failed: on `net::ERR_NO_BUFFER_SPACE` a snapshot of the PC's sockets is taken at
    once (tools/socket_snapshot.py: counts only, at most one per test, keyed by `_current`, which stays the test's
    through its teardown; Windows only) and kept for the test's failed report (pytest_runtest_makereport); one taken
    while no test runs goes to stderr. The request's URL is not named
    (it holds the server's address and port), only its kind. Never raises: a listener's error would reach the
    Playwright call that handed the event over."""
    try:
        if NO_BUFFER_SPACE not in (request.failure or ""):
            return
        what = getattr(request, "resource_type", "")
    except Exception:  # noqa: BLE001 - not a failure this listener can read: not its business
        return
    try:  # keyed by this module's own test (pytest has removed PYTEST_CURRENT_TEST by the teardown's flush)
        text = _socket_snapshot().once("Edge's ERR_NO_BUFFER_SPACE on a request of a page"
                                       + (f", a {what}" if isinstance(what, str) and what.isalpha() else ""),
                                       test=_current)
    except Exception as error:  # noqa: BLE001
        text = f"socket snapshot: not taken ({type(error).__name__})"
    if not text:
        return
    if _current is None:
        print(f"browser_hosts: between two tests: {text}", file=sys.stderr)
    else:
        _snapshots.append(text)


# --- WebKit's refusing proxy ---------------------------------------------------------------------------------------

_refuser: Optional[socket.socket] = None
_refuser_lock = threading.Lock()
# struct linger {on, seconds}: close with a reset; Windows's members are u_short, POSIX's int
LINGER_RESET = struct.pack("HH" if os.name == "nt" else "ii", 1, 0)


def refuser() -> str:
    """The address of this process's refusing proxy (started at the first call): a listener on 127.0.0.1 that resets
    every connection as it is accepted (SO_LINGER 0), so a request through it fails at once. Measured on Windows
    (local/flaky-tests-2026-12-04/C/build/connect_time.txt): a reset in under 1 ms, where a connection to a closed
    or a bound but not listening port is refused only after 2 s (Windows retries a refused connection)."""
    global _refuser
    with _refuser_lock:
        if _refuser is None:
            server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            server.bind(("127.0.0.1", 0))
            server.listen(128)
            threading.Thread(target=_refuse, args=(server,), name="browser_hosts.refuser", daemon=True).start()
            _refuser = server
        return f"http://127.0.0.1:{_refuser.getsockname()[1]}"


def _refuse(server) -> None:
    """Resets each connection; lives as long as its socket listens: an accept error (a client that reset before the
    accept, too many open files) is survived, and only a closed socket ends the loop, so a request through the
    proxy is refused and never held."""
    while True:
        try:
            conn, _ = server.accept()
        except OSError:
            if server.fileno() == -1:  # the socket was closed: nothing listens any more
                return
            time.sleep(0.01)  # not a busy loop when the error repeats (too many open files)
            continue
        with contextlib.suppress(OSError):
            conn.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, LINGER_RESET)
        conn.close()


# --- the launch settings and the wrappers --------------------------------------------------------------------------

def launch_settings(engine: str, kwargs: dict) -> dict:
    """`kwargs` of a launch with the refusal merged in (a new dict; the caller's own `args` and `proxy` kept)."""
    kwargs = dict(kwargs)
    if engine == "chromium":
        args = list(kwargs.get("args") or [])
        own = [i for i, a in enumerate(args) if a.startswith("--host-resolver-rules=")]
        if own:  # the launch's own rules first (first match wins), then everything else refused
            args[own[-1]] = args[own[-1]] + ", " + RESOLVER_RULES
        else:
            args.append(NO_OUTSIDE_HOSTS)
        kwargs["args"] = args
    elif kwargs.get("proxy") is None:
        kwargs["proxy"] = {"server": refuser(), "bypass": PROXY_BYPASS}
    return kwargs


def install() -> bool:
    """Wrap Playwright's public launch and context functions and the end of `sync_playwright()` (once per process).
    False, importing nothing, when Playwright is not installed."""
    if importlib.util.find_spec("playwright") is None:
        return False
    from playwright.sync_api import Browser, BrowserType, PlaywrightContextManager
    if getattr(BrowserType.launch, "browser_hosts", False):
        return True
    launch, persistent = BrowserType.launch, BrowserType.launch_persistent_context
    new_context, new_page = Browser.new_context, Browser.new_page
    stop = PlaywrightContextManager.__exit__

    def _launch(self, *args, **kwargs):
        return launch(self, *args, **launch_settings(self.name, kwargs))

    def _persistent(self, *args, **kwargs):
        context = persistent(self, *args, **launch_settings(self.name, kwargs))
        watch(context)
        browser_trace.made(context)
        return context

    def _new_context(self, *args, **kwargs):
        context = new_context(self, *args, **kwargs)
        watch(context)
        browser_trace.made(context)
        return context

    def _new_page(self, *args, **kwargs):
        page = new_page(self, *args, **kwargs)
        watch(page.context)
        browser_trace.made(page.context, page)
        return page

    def _stop(self, *args):  # the end of a `with sync_playwright()` block and Playwright.stop()
        flush()
        browser_trace.stopping(self)
        return stop(self, *args)

    for wrapper, wrapped in ((_launch, launch), (_persistent, persistent), (_new_context, new_context),
                             (_new_page, new_page), (_stop, stop)):
        wrapper.__name__, wrapper.__qualname__, wrapper.__doc__ = wrapped.__name__, wrapped.__qualname__, wrapped.__doc__
        wrapper.browser_hosts = True
    BrowserType.launch, BrowserType.launch_persistent_context = _launch, _persistent
    Browser.new_context, Browser.new_page = _new_context, _new_page
    PlaywrightContextManager.__exit__ = _stop
    return True


# --- the pytest plugin (registered by tests/conftest.py; `-p browser_hosts` in a run without it) ---------------------

def pytest_configure(config):
    browser_trace.configure(config)
    install()


@pytest.hookimpl(wrapper=True)
def pytest_runtest_protocol(item, nextitem):
    begin(item.nodeid)
    browser_trace.begin(item)
    try:
        return (yield)
    finally:
        end()
        browser_trace.end(item)  # after end(): an event its calls hand over goes to the next test, never dropped


@pytest.hookimpl(wrapper=True)
def pytest_fixture_setup(fixturedef, request):
    with fixture_scope(fixturedef.scope):
        return (yield)


@pytest.hookimpl(wrapper=True)
def pytest_runtest_makereport(item, call):
    """A failed setup, call or teardown carries the test's socket snapshot (no_buffer_space), if one was taken, as a
    section of its report, printed under the failure (also from an xdist worker), once. Before the report is made the
    pages' events are fetched (flush(): a failure event may still wait in Playwright's queue, as a test that failed
    before its next Playwright call leaves it), only after a failure and while a context is open."""
    if call.excinfo is not None and _live:
        flush()
    report = yield
    if report.failed and _snapshots:
        report.sections.append(("socket snapshot (Windows' no buffer space, WSAENOBUFS)", "\n".join(_snapshots)))
        _snapshots.clear()
    return report


@pytest.hookimpl(wrapper=True)
def pytest_runtest_teardown(item):
    """After every finalizer of the test (a module's too, at its last test), and after the events of every open
    context are fetched: the test fails when pages asked a host off the list. Its own
    failure stays as it is, reported beside: a failed call and this teardown's error; a teardown that failed itself
    carries the message as a note."""
    try:
        result = yield
    except BaseException as error:
        flush()
        message = failure(item.nodeid)
        if message:
            error.add_note(message)
        raise
    flush()
    message = failure(item.nodeid)
    if message:
        pytest.fail(message, pytrace=False)
    return result


def pytest_sessionfinish(session):
    """A request whose event came after the last test (none is expected: the last teardown fetched them all) is
    printed, not dropped."""
    for host, first, who in _between:
        print(f"browser_hosts: {host} (first: {first}) {who}, after the last test of this process", file=sys.stderr)
