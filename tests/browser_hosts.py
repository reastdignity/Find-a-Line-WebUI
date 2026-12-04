"""The tests' browsers ask no outside host, and a test whose page asks a host off the allowed list fails, naming it.

Why: the browser tests waited for OpenTopoMap's tiles, and when its servers held connections without answering, the
pages of the new search never loaded (16 of 20 tests of tests/test_start_view.py failed with `Page.goto: Timeout`;
the probe of 2026-12-04, local/flaky-tests-2026-12-04). No test reads a tile's picture: a refused tile changes no
assertion, and a refusal comes at once, where a held connection kept the page (and headless Edge's virtual time)
waiting.

- **Headless Edge** (`msedge --headless ... --dump-dom`, and the two `--screenshot` lines a person runs by hand, so
  that the picture shows the page as the test saw it): every command line in tests/ carries `*edge_offline()`
  (NO_OUTSIDE_HOSTS; tests/test_browser_hosts.py checks the sources). Every host but 127.0.0.1 and localhost maps to
  "not found", so a request to an outside host fails at once (net::ERR_NAME_NOT_RESOLVED) and nothing leaves the
  machine. tests/regression.py is a script a person runs on real data, not a test: left as it is.
- **Playwright** (in pytest's process and its xdist workers): the plugin's `pytest_configure` (registered by
  tests/conftest.py) calls `install()`, which wraps the public `BrowserType.launch` and
  `BrowserType.launch_persistent_context`, so a new test gets it without knowing. Chromium gets NO_OUTSIDE_HOSTS
  among its arguments (merged: a launch's own `args` stay, its own resolver rules come first); WebKit (and Firefox)
  get a proxy of this process (`refuser()`) that resets each connection at once, with 127.0.0.1 and localhost
  bypassing it; a launch's own proxy is kept as it is (the test then answers for what it reaches; the guard still
  judges its pages). A test's own `route` still answers its own names (walks.test, bare.test, example.invalid): a
  route answers before any name is resolved or any proxy is asked.
- **The guard**: every context made through the public API (`Browser.new_context`, `Browser.new_page`, a persistent
  context) gets a `request` listener (a listener, not a route: any route turns the browser's HTTP cache off). A
  request to a host that is neither this machine's nor on ALLOWED is recorded against the test it belongs to, and
  the plugin's teardown hook fails that test naming each host and its first URL cut to the path (no query: a key
  may be in it). A request a route answered is judged as any other: the guard judges what the page asks, not who
  answered (the names tests make up end in a reserved suffix, TEST_SUFFIXES, and pass).
  Which test a request belongs to: a context made in a test's body or in a function-scoped fixture belongs to that
  test, and its requests after the test ended (a page left open) fail no later test (they are kept in `late()`); a
  context made in a fixture of a wider scope (a module's browser and context) is shared, and its request belongs to
  the test running when it was made.
- **A test that wants a real outside host** carries the marker `real_outside_hosts` (on the module when a module's
  fixture launches the browser): launches made while it runs get nothing added and its requests are not judged.
  None does today; tests/test_browser_hosts.py lists the files that use it (MARKED there), so a new one is seen.

Not covered: a browser started by a child process (a tool run with subprocess: the wrapper is not in that process;
none does today, and the source check flags Playwright code in a string), and the guard on headless Edge (no context
to listen to: the resolver rule refuses, but no test fails naming the host; a measuring pass reads the net logs
that `edge_offline()` adds under FINDALINE_TEST_HOSTS_LOG).

Without Playwright (CI's jobs without the `ui` group, the Linux container) `install()` imports nothing and does
nothing.
"""

import contextlib
import importlib.util
import json
import os
import socket
import struct
import threading
from typing import Dict, List, Optional, Tuple
from urllib.parse import urlsplit

import pytest

# Headless Edge and Playwright's Chromium: every host, a name or an address, maps to "not found" but 127.0.0.1 and
# localhost (the tests' servers). tests/test_browser_hosts.py shows an outside address refused and a launch's own
# rules, put before these, keeping their meaning.
RESOLVER_RULES = "MAP * ~NOTFOUND, EXCLUDE 127.0.0.1, EXCLUDE localhost"
NO_OUTSIDE_HOSTS = "--host-resolver-rules=" + RESOLVER_RULES
_netlogs = iter(range(1, 1 << 30))


def edge_offline() -> List[str]:
    """The arguments every headless Edge command line of tests/ carries (`*browser_hosts.edge_offline()`, checked by
    tests/test_browser_hosts.py): NO_OUTSIDE_HOSTS, and in a measuring pass (FINDALINE_TEST_HOSTS_LOG: a folder) a
    net log of the run in that folder, which shows every URL the page asked and how it ended."""
    folder = os.environ.get("FINDALINE_TEST_HOSTS_LOG")
    if not folder:
        return [NO_OUTSIDE_HOSTS]
    path = os.path.join(folder, f"netlog-{os.getpid()}-{next(_netlogs)}.json")
    with open(os.path.join(folder, f"netlogs-{os.getpid()}.jsonl"), "a", encoding="utf-8") as f:
        f.write(json.dumps({"netlog": os.path.basename(path), "test": os.environ.get("PYTEST_CURRENT_TEST")}) + "\n")
    return [NO_OUTSIDE_HOSTS, f"--log-net-log={path}"]


LOCAL_HOSTS = frozenset({"127.0.0.1", "localhost", "::1", "[::1]"})
# Names the tests make up and answer with their own route (walks.test in test_ui_walks, bare.test in test_view_gate2,
# example.invalid in test_web and test_view_parity_pages): reserved, never resolved anywhere (RFC 2606, RFC 6761)
TEST_SUFFIXES = (".test", ".invalid", ".example", ".localhost")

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
_outside_ok = False  # the running test carries real_outside_hosts
_scopes: List[str] = []  # the scopes of the fixtures being set up, innermost last
_found: Dict[str, List[Tuple[str, str]]] = {}  # node id -> [(host, first URL cut)], one entry per host
_late: List[Tuple[str, str, str]] = []  # (owner's node id, host, URL cut): asked after the owner ended
SHARED = "<shared>"
WIDE_SCOPES = ("session", "package", "module", "class")


NETWORK_SCHEMES = ("http", "https", "ws", "wss")


def allowed(host: Optional[str]) -> bool:
    """Whether a page may ask `host`: this machine, a name the tests make up, or an ALLOWED host or its subdomain.
    A URL without a host (data:, blob:, about:) is the page's own."""
    if not host:
        return True
    host = host.lower().rstrip(".")
    if host in LOCAL_HOSTS or host.endswith(TEST_SUFFIXES):
        return True
    return any(host == h or host.endswith("." + h) for h in ALLOWED)


def cut(url: str) -> str:
    """The URL's scheme, host and the start of its path; never its query or fragment (a key may be in either)."""
    parts = urlsplit(url)
    path = parts.path if len(parts.path) <= 40 else parts.path[:40] + "..."
    return f"{parts.scheme}://{parts.netloc.rsplit('@', 1)[-1]}{path}"


# --- the test running, set by the plugin's hooks --------------------------------------------------------------------

def begin(nodeid: str, outside_ok: bool = False) -> None:
    global _current, _outside_ok
    _current, _outside_ok = nodeid, outside_ok


def end() -> None:
    global _current, _outside_ok
    _found.pop(_current, None)
    _current, _outside_ok = None, False


@contextlib.contextmanager
def fixture_scope(scope: str):
    _scopes.append(scope)
    try:
        yield
    finally:
        _scopes.pop()


def found(nodeid: str) -> List[Tuple[str, str]]:
    return list(_found.get(nodeid, ()))


def take() -> List[Tuple[str, str]]:
    """The hosts off the list that the running test's pages asked so far, forgotten: for a test whose page asks an
    outside host on purpose (tests/test_browser_hosts.py) and asserts what was asked."""
    return _found.pop(_current, [])


def failure(nodeid: str) -> Optional[str]:
    """The guard's message for the test `nodeid`, or None when its pages asked no host off the list."""
    hosts = _found.get(nodeid)
    if not hosts:
        return None
    lines = [f"  {host} (first: {first})" for host, first in hosts]
    return ("pages of this test asked outside hosts that are not on tests/browser_hosts.py ALLOWED "
            "(add the host with its page and reason, or change the page):\n" + "\n".join(lines))


def late() -> List[Tuple[str, str, str]]:
    return list(_late)


def record(owner: str, url: str) -> None:
    """A request to `url` by a context of `owner` (a node id or SHARED): judged and kept for the test it belongs to.
    Only a URL of the network is judged: the browser's own pages are not (Edge's downloads bubble asks
    edge://downloads-hub/, edge://fileicon/ and edge://resources/ in the context of a test that downloads a file)."""
    parts = urlsplit(url)
    host = parts.hostname
    if parts.scheme not in NETWORK_SCHEMES or allowed(host):
        return
    target = _current if owner == SHARED else owner
    if target is None or target != _current:  # between tests, or a page an earlier test left open
        _late.append((owner, host, cut(url)))
        return
    if _outside_ok:
        return
    hosts = _found.setdefault(target, [])
    if all(h != host for h, _ in hosts):
        hosts.append((host, cut(url)))


# --- the log of a measuring pass (FINDALINE_TEST_HOSTS_LOG: a folder) ----------------------------------------------

def _log(event: str, owner: str, url: str, **extra) -> None:
    folder = os.environ.get("FINDALINE_TEST_HOSTS_LOG")
    parts = urlsplit(url)
    if not folder or parts.scheme not in NETWORK_SCHEMES or not parts.hostname or parts.hostname in LOCAL_HOSTS:
        return
    line = {"event": event, "test": _current, "owner": owner, "url": cut(url), **extra}
    with open(os.path.join(folder, f"hosts-{os.getpid()}.jsonl"), "a", encoding="utf-8") as f:
        f.write(json.dumps(line) + "\n")


def watch(context) -> None:
    """The guard's listener on a public BrowserContext (and the measuring log's, when it is asked for)."""
    owner = SHARED if (_current is None or (_scopes and _scopes[-1] in WIDE_SCOPES)) else _current
    if _outside_ok and owner != SHARED:
        return
    context.on("request", lambda request: (record(owner, request.url), _log("request", owner, request.url)))
    if os.environ.get("FINDALINE_TEST_HOSTS_LOG"):
        context.on("response", lambda response: _log("response", owner, response.url, status=response.status))
        context.on("requestfailed", lambda request: _log("failed", owner, request.url, failure=request.failure))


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


def _refuse(server: socket.socket) -> None:
    while True:
        try:
            conn, _ = server.accept()
        except OSError:
            return
        with contextlib.suppress(OSError):
            conn.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, LINGER_RESET)
        conn.close()


# --- the launch settings and the wrappers --------------------------------------------------------------------------

def launch_settings(engine: str, kwargs: dict) -> dict:
    """`kwargs` of a launch with the refusal merged in (a new dict; the caller's own `args` and `proxy` kept)."""
    if _outside_ok:
        return kwargs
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
        kwargs["proxy"] = {"server": refuser(), "bypass": "127.0.0.1,localhost"}
    return kwargs


def install() -> bool:
    """Wrap Playwright's public launch and context functions (once per process). False, importing nothing, when
    Playwright is not installed."""
    if importlib.util.find_spec("playwright") is None:
        return False
    from playwright.sync_api import Browser, BrowserType
    if getattr(BrowserType.launch, "browser_hosts", False):
        return True
    launch, persistent = BrowserType.launch, BrowserType.launch_persistent_context
    new_context, new_page = Browser.new_context, Browser.new_page

    def _launch(self, *args, **kwargs):
        return launch(self, *args, **launch_settings(self.name, kwargs))

    def _persistent(self, *args, **kwargs):
        context = persistent(self, *args, **launch_settings(self.name, kwargs))
        watch(context)
        return context

    def _new_context(self, *args, **kwargs):
        context = new_context(self, *args, **kwargs)
        watch(context)
        return context

    def _new_page(self, *args, **kwargs):
        page = new_page(self, *args, **kwargs)
        watch(page.context)
        return page

    for wrapper, wrapped in ((_launch, launch), (_persistent, persistent), (_new_context, new_context),
                             (_new_page, new_page)):
        wrapper.__name__, wrapper.__qualname__, wrapper.__doc__ = wrapped.__name__, wrapped.__qualname__, wrapped.__doc__
        wrapper.browser_hosts = True
    BrowserType.launch, BrowserType.launch_persistent_context = _launch, _persistent
    Browser.new_context, Browser.new_page = _new_context, _new_page
    return True


# --- the pytest plugin (registered by tests/conftest.py; `-p browser_hosts` in a run without it) ---------------------

def pytest_configure(config):
    config.addinivalue_line("markers", "real_outside_hosts: the test's browsers may ask outside hosts and its pages "
                                       "are not judged (tests/browser_hosts.py; tests/test_browser_hosts.py MARKED)")
    install()


@pytest.hookimpl(wrapper=True)
def pytest_runtest_protocol(item, nextitem):
    begin(item.nodeid, item.get_closest_marker("real_outside_hosts") is not None)
    try:
        return (yield)
    finally:
        end()


@pytest.hookimpl(wrapper=True)
def pytest_fixture_setup(fixturedef, request):
    with fixture_scope(fixturedef.scope):
        return (yield)


@pytest.hookimpl(wrapper=True)
def pytest_runtest_teardown(item):
    """After every finalizer of the test (a module's too, at its last test): the test fails when its pages asked a
    host off the list. Its own failure stays as it is, reported beside: a failed call and this teardown's error;
    a teardown that failed itself carries the message as a note."""
    try:
        result = yield
    except BaseException as error:
        message = failure(item.nodeid)
        if message:
            error.add_note(message)
        raise
    message = failure(item.nodeid)
    if message:
        pytest.fail(message, pytrace=False)
    return result
