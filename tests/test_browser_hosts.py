"""tests/browser_hosts.py: the tests' browsers refuse every outside host, and the guard names a host off the list.

"Outside" here is 127.0.0.2, an address of this machine that is not the tests' 127.0.0.1: without the mechanism a
request to it reaches this file's own listener (so nothing leaves the machine even then, and the listener counts
what came), with it the request fails at once and the listener sees no connection. A wait here is for the page's
own event (the fetch's rejection or answer writes the title), never a pause.

The source checks read tests/*.py and need neither Edge nor Playwright; the browser tests skip without them; the
guard's hooks are tested in a nested pytest run (`-p browser_hosts`) whose tests feed a stand-in context, so they
need no browser either.
"""

import ast
import functools
import json
import os
import socketserver
import subprocess
import sys
import threading
import time
import xml.etree.ElementTree as ET
from http.server import BaseHTTPRequestHandler
from pathlib import Path

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import browser_hosts  # noqa: E402
from browser_hosts import edge_offline  # noqa: E402
from http_server import HttpServer  # noqa: E402

TESTS = Path(__file__).resolve().parent
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
EDGE_FLAGS = ("--headless", "--dump-dom", "--screenshot")
# Not tests: a script a person runs on real data (its Edge renders the real result map, tiles and all), and the
# module that holds the mechanism
NOT_CHECKED = ("regression.py", "browser_hosts.py")
# The files whose tests carry the marker real_outside_hosts (their browsers reach outside hosts): none
MARKED: list = []
# Ways to a browser that the wrapper of BrowserType.launch / launch_persistent_context does not see
UNCOVERED = ("connect_over_cdp", "launch_server", "async_playwright", "_impl_obj", "playwright._impl")


@functools.lru_cache(maxsize=1)
def _sources():
    """[(file name, text, tree)] of tests/*.py less NOT_CHECKED, read once per process."""
    return [(path.name, text, ast.parse(text)) for path in sorted(TESTS.glob("*.py")) if path.name not in NOT_CHECKED
            for text in [path.read_text(encoding="utf-8")]]


def _is_edge_offline(node) -> bool:
    return (isinstance(node, ast.Starred) and isinstance(node.value, ast.Call)
            and getattr(node.value.func, "id", getattr(node.value.func, "attr", "")) == "edge_offline")


def edge_command_lines():
    """Every headless Edge command line of tests/: (file, line, has edge_offline()). A command line is a list
    literal with one of EDGE_FLAGS among its strings or a name EDGE first."""
    found = []
    for name, _, tree in _sources():
        for node in ast.walk(tree):
            if not isinstance(node, ast.List) or not node.elts:
                continue
            strings = [e.value for e in node.elts if isinstance(e, ast.Constant) and isinstance(e.value, str)]
            first = node.elts[0]
            if any(s.startswith(EDGE_FLAGS) for s in strings) or getattr(first, "id", getattr(first, "attr", "")) == "EDGE":
                found.append((name, node.lineno, any(_is_edge_offline(e) for e in node.elts)))
    return found


def launches():
    """Every call of .launch( / .launch_persistent_context( in tests/: (file, line)."""
    return [(name, node.lineno) for name, _, tree in _sources() for node in ast.walk(tree)
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
            and node.func.attr in ("launch", "launch_persistent_context")]


def test_every_edge_command_line_refuses_outside_hosts():
    lines = edge_command_lines()
    assert lines, "no headless Edge command line found: the check reads nothing"
    missing = [f"tests/{name}:{line}" for name, line, ok in lines if not ok]
    assert not missing, "a headless Edge command line without *browser_hosts.edge_offline(): " + ", ".join(missing)


def test_no_own_resolver_rules_or_dump_dom_elsewhere():
    """A second --host-resolver-rules on an Edge command line would replace the refusal (the last one counts), and
    a --dump-dom outside a list literal is a command line the check above cannot see."""
    found = []
    for name, _, tree in _sources():
        listed = {id(sub) for node in ast.walk(tree) if isinstance(node, (ast.List, ast.Tuple)) for e in node.elts
                  for sub in ast.walk(e)}
        docs = {id(n.body[0].value) for n in ast.walk(tree)
                if isinstance(n, (ast.Module, ast.FunctionDef, ast.ClassDef)) and n.body
                and isinstance(n.body[0], ast.Expr) and isinstance(n.body[0].value, ast.Constant)}
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in docs:
                if "--host-resolver-rules" in node.value and name != "test_browser_hosts.py":
                    found.append(f"tests/{name}:{node.lineno} sets its own resolver rules")
                if node.value.startswith(EDGE_FLAGS) and id(node) not in listed:
                    found.append(f"tests/{name}:{node.lineno} an Edge flag outside a command line's list")
    assert not found, found


def test_every_launch_goes_through_the_wrapper():
    """The wrapper patches the public BrowserType class, so every launch in pytest's process goes through it whatever
    the expression (`p.chromium.launch`, `getattr(p, engine).launch`, a tool's function imported in-process). Not
    through it: a browser reached by connect/CDP or a launch server, the async API, the implementation's objects,
    and Playwright code that a test hands to a child process in a string."""
    assert launches(), "no launch found: the check reads nothing"
    found = []
    for name, text, tree in _sources():
        if name == "test_browser_hosts.py":
            continue
        for word in UNCOVERED:
            if word in text:
                found.append(f"tests/{name}: {word}")
        for node in ast.walk(tree):
            if isinstance(node, ast.Attribute) and node.attr == "connect" and getattr(node.value, "attr", "") in (
                    "chromium", "webkit", "firefox"):
                found.append(f"tests/{name}:{node.lineno} BrowserType.connect")
            if isinstance(node, ast.Constant) and isinstance(node.value, str) and "\n" in node.value and (
                    "sync_playwright" in node.value or ".launch(" in node.value):
                found.append(f"tests/{name}:{node.lineno} Playwright code in a string (a child process?)")
    assert not found, found


def test_the_marker_for_real_outside_hosts_is_seen():
    """A test that wants a real outside host carries @pytest.mark.real_outside_hosts; its file is named in MARKED,
    so that adding one changes this file too and is seen in review."""
    marked = sorted(name for name, text, _ in _sources() if "real_outside_hosts" in text
                    and name != "test_browser_hosts.py")
    assert marked == sorted(MARKED)


def test_launch_settings_merge_and_keep():
    """A launch's own arguments and proxy stay: Chromium's own resolver rules come first (first match wins), WebKit's
    own proxy is not replaced."""
    own = browser_hosts.launch_settings("chromium", {"args": ["--lang=fr", "--host-resolver-rules=MAP kept.test 127.0.0.2"],
                                                     "headless": True})
    assert own["args"][0] == "--lang=fr" and own["headless"] is True
    assert own["args"][1] == "--host-resolver-rules=MAP kept.test 127.0.0.2, " + browser_hosts.RESOLVER_RULES
    assert browser_hosts.launch_settings("chromium", {})["args"] == [browser_hosts.NO_OUTSIDE_HOSTS]
    proxy = {"server": "http://127.0.0.1:9"}
    assert browser_hosts.launch_settings("webkit", {"proxy": proxy})["proxy"] is proxy
    assert browser_hosts.launch_settings("webkit", {})["proxy"]["server"] == browser_hosts.refuser()


def test_without_playwright_nothing_is_imported():
    import importlib.util
    if importlib.util.find_spec("playwright") is not None:
        pytest.skip("Playwright is installed here (group ui)")
    assert browser_hosts.install() is False
    assert not any(m.split(".")[0] == "playwright" for m in sys.modules)


# --- the browsers ---------------------------------------------------------------------------------------------------

class Outside:
    """A server on 127.0.0.2 (this machine) that stands for an outside host: answers every request with a small text,
    counts the connections it accepted and the requests' first lines."""

    def __init__(self):
        outside = self
        self.connections = 0
        self.lines = []

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                outside.lines.append(self.requestline)
                self.send_response(200)
                self.send_header("Content-Type", "text/plain")
                self.send_header("Content-Length", "2")
                self.send_header("Access-Control-Allow-Origin", "*")
                self.end_headers()
                self.wfile.write(b"ok")

        class Server(socketserver.ThreadingMixIn, socketserver.TCPServer):
            daemon_threads = True
            allow_reuse_address = False

            def verify_request(self, request, client_address):
                outside.connections += 1
                return True

        self.server = Server(("127.0.0.2", 0), Handler)
        self.port = self.server.server_address[1]
        self.base = f"http://127.0.0.2:{self.port}"
        threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()


# The page fetches `target` and writes the outcome and the milliseconds it took into its title
PAGE = """<!doctype html><title>waiting</title><script>
const t0 = performance.now();
fetch(%s, {mode: "no-cors", cache: "no-store"}).then(
  () => { document.title = "answered " + Math.round(performance.now() - t0); },
  () => { document.title = "refused " + Math.round(performance.now() - t0); });
</script>"""


@pytest.fixture
def outside():
    server = Outside()
    yield server
    server.close()


@pytest.fixture
def page_server():
    server = HttpServer()
    yield server
    server.close()


def _page(server, target: str) -> str:
    path = f"/page-{abs(hash(target))}.html"
    server.add(path, (PAGE % json.dumps(target)).encode(), "text/html")
    return server.url(path)


def _playwright_or_skip(engine):
    import importlib.util
    if importlib.util.find_spec("playwright") is None:
        pytest.skip("needs Playwright (group ui)")
    if engine == "chromium" and not os.path.exists(EDGE):
        pytest.skip("needs Microsoft Edge")


def _title(page) -> str:
    page.wait_for_function("() => document.title !== 'waiting'", timeout=20000)
    return page.title()


@pytest.mark.parametrize("engine", ["chromium", "webkit"])
def test_playwright_refuses_an_outside_host_at_once(engine, outside, page_server):
    """Refused, not answered: the listener saw no connection; at once: the page's fetch failed within 1.5 s of its
    start (a closed port takes 2 s on Windows, a held connection 30 s). The guard names the host."""
    _playwright_or_skip(engine)
    from playwright.sync_api import sync_playwright
    url = _page(page_server, outside.base + "/a/tile.png?key=not-a-key")
    with sync_playwright() as p:
        kind = getattr(p, engine)
        browser = kind.launch(channel="msedge", headless=True) if engine == "chromium" else kind.launch()
        try:
            page = browser.new_page()
            page.goto(url)
            outcome, ms = _title(page).split()
        finally:
            browser.close()
    print(engine, outcome, ms, "ms")
    assert outcome == "refused" and outside.connections == 0, (outcome, outside.lines)
    assert int(ms) < 1500
    assert browser_hosts.take() == [("127.0.0.2", f"{outside.base}/a/tile.png")]


@pytest.mark.parametrize("engine", ["chromium", "webkit"])
def test_a_route_answers_its_own_name(engine, page_server):
    """A name a test makes up and routes itself (walks.test, bare.test) still answers: a route answers before any
    name is resolved and before any proxy is asked."""
    _playwright_or_skip(engine)
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        kind = getattr(p, engine)
        browser = kind.launch(channel="msedge", headless=True) if engine == "chromium" else kind.launch()
        try:
            context = browser.new_context()
            context.route("http://routed.test/**", lambda route: route.fulfill(
                status=200, content_type="text/html", body="<title>routed</title>"))
            page = context.new_page()
            page.goto("http://routed.test/page")
            assert page.title() == "routed"
        finally:
            browser.close()
    assert browser_hosts.take() == []


def test_chromium_keeps_a_launch_s_own_arguments(outside, page_server):
    """A launch's own resolver rule is kept and comes first (kept.test reaches the listener through it), the rest
    is still refused (127.0.0.2 asked directly), and its other arguments stay (the page's language)."""
    _playwright_or_skip("chromium")
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="msedge", headless=True,
                                    args=["--lang=fr", "--host-resolver-rules=MAP kept.test 127.0.0.2"])
        try:
            page = browser.new_page()
            page.goto(_page(page_server, f"http://kept.test:{outside.port}/kept"))
            kept = _title(page).split()[0]
            language = page.evaluate("navigator.language")
            page.goto(_page(page_server, outside.base + "/direct"))
            direct = _title(page).split()[0]
        finally:
            browser.close()
    assert (kept, direct, language) == ("answered", "refused", "fr"), outside.lines
    assert outside.lines == ["GET /kept HTTP/1.1"]
    assert [h for h, _ in browser_hosts.take()] == ["127.0.0.2"]  # kept.test ends in .test: a made-up name


def test_webkit_keeps_a_launch_s_own_proxy(outside, page_server):
    """A WebKit launch with its own proxy keeps it: the request goes to that proxy (here the listener)."""
    _playwright_or_skip("webkit")
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        browser = p.webkit.launch(proxy={"server": outside.base, "bypass": "127.0.0.1"})
        try:
            page = browser.new_page()
            page.goto(_page(page_server, "http://own-proxy.example.org/x"))
            outcome = _title(page).split()[0]
        finally:
            browser.close()
    assert outcome == "answered" and outside.lines == ["GET http://own-proxy.example.org/x HTTP/1.1"], outside.lines
    assert browser_hosts.take() == [("own-proxy.example.org", "http://own-proxy.example.org/x")]


def test_headless_edge_refuses_an_outside_host_at_once(outside, page_server, tmp_path):
    """The same through `msedge --dump-dom` with edge_offline(): the DOM says refused, the listener saw nothing, and
    Edge ended within 15 s (a held connection keeps its virtual time until a 30 s timeout)."""
    if not os.path.exists(EDGE):
        pytest.skip("needs Microsoft Edge")
    url = _page(page_server, outside.base + "/a/tile.png")
    start = time.monotonic()
    dom = subprocess.run(
        [EDGE, "--headless", "--disable-gpu", f"--user-data-dir={tmp_path / 'edge'}", "--no-first-run",
         *edge_offline(), "--virtual-time-budget=10000", "--dump-dom", url],
        capture_output=True, text=True, encoding="utf-8", timeout=120).stdout
    seconds = time.monotonic() - start
    print("dump-dom", seconds, "s", dom[:120])
    assert "<title>refused" in dom and outside.connections == 0, (dom[:300], outside.lines)
    assert seconds < 15


# --- the guard's hooks, in a nested run ----------------------------------------------------------------------------

INNER = '''
import pytest
import browser_hosts


class Context:
    """Stands for a Playwright context: watch() puts its listener here, ask() calls it as a request would."""
    def __init__(self):
        self.listeners = []

    def on(self, event, listener):
        if event == "request":
            self.listeners.append(listener)

    def ask(self, url):
        for listener in self.listeners:
            listener(type("Request", (), {"url": url})())


def made():
    context = Context()
    browser_hosts.watch(context)
    return context


@pytest.fixture(scope="module")
def shared():
    return made()


@pytest.fixture
def own():
    return made()


LEFT = []


def test_off_list(own):
    own.ask("https://tiles.outside.example.com/a/b/c.png?key=SECRET1")


def test_own_failure_and_guard(own):
    own.ask("https://second.example.net/x")
    assert 1 == 2, "its own failure"


def test_allowed(own):
    for url in ("https://a.tile.opentopomap.org/1/2/3.png", "https://tile.openstreetmap.org/1/2/3.png",
                "https://ibasemaps-api.arcgis.com/arcgis/rest/x", "http://walks.test/", "http://127.0.0.1:9/",
                "http://localhost:9/", "data:image/png;base64,AAAA", "edge://downloads-hub/",
                "edge://resources/js/x.js", "blob:http://127.0.0.1:9/1234"):
        own.ask(url)


def test_leaves_a_page_open(own):
    LEFT.append(own)


def test_after_a_page_was_left_open():
    LEFT[0].ask("https://late.example.org/")


def test_shared_context(shared):
    shared.ask("https://shared.example.org/p")


def test_shared_context_quiet(shared):
    pass


@pytest.mark.real_outside_hosts
def test_marked(own):
    own.ask("https://marked.example.org/")


def test_in_the_body():
    made().ask("https://body.example.org/")
'''

OTHER = '''
from test_inner import made


def test_off_list_in_another_module():
    made().ask("https://other.example.org/q")
'''


def _outcomes(junit: Path) -> dict:
    """{test name: (sorted kinds of its failure/error elements, their texts)}."""
    found = {}
    for case in ET.parse(junit).getroot().iter("testcase"):
        bad = [e for e in case if e.tag in ("failure", "error")]
        kinds, texts = found.get(case.get("name"), ([], []))
        found[case.get("name")] = (sorted(kinds + [e.tag for e in bad]),
                                   texts + [(e.get("message") or "") + (e.text or "") for e in bad])
    return found


@pytest.mark.parametrize("workers", ["0", "2"])
def test_the_guard_fails_the_test_that_asked(tmp_path, workers):
    """In a nested run with the plugin (`-p browser_hosts`), alone and under xdist: the test whose context asked a
    host off the list fails at its teardown naming the host and its URL cut to the path (no query); a test's own
    failure stays beside the guard's; a page an earlier test left open fails no later test; a module's shared
    context counts for the test running; the marker and the allowed hosts pass."""
    (tmp_path / "test_inner.py").write_text(INNER, encoding="utf-8")
    (tmp_path / "test_other.py").write_text(OTHER, encoding="utf-8")
    env = {k: v for k, v in os.environ.items()
           if k not in ("PYTEST_XDIST_WORKER", "PYTEST_XDIST_WORKER_COUNT", "PYTEST_ADDOPTS", "FINDALINE_TEST_HOSTS_LOG")}
    env["PYTHONPATH"] = os.pathsep.join([str(TESTS), str(tmp_path)])
    result = subprocess.run([sys.executable, "-m", "pytest", "-p", "browser_hosts", "-p", "no:cacheprovider", "-q",
                             "-n", workers, "--dist", "loadfile", f"--junitxml={tmp_path / 'junit.xml'}",
                             f"--basetemp={tmp_path / 'inner'}", "test_inner.py", "test_other.py"],
                            cwd=tmp_path, env=env, capture_output=True, text=True, encoding="utf-8", timeout=300)
    outcomes = _outcomes(tmp_path / "junit.xml")
    kinds = {name: kind for name, (kind, _) in outcomes.items()}
    assert kinds == {"test_off_list": ["error"], "test_own_failure_and_guard": ["error", "failure"],
                     "test_allowed": [], "test_leaves_a_page_open": [], "test_after_a_page_was_left_open": [],
                     "test_shared_context": ["error"], "test_shared_context_quiet": [], "test_marked": [],
                     "test_in_the_body": ["error"], "test_off_list_in_another_module": ["error"]}, result.stdout
    text = dict((name, " ".join(t)) for name, (_, t) in outcomes.items())
    assert "tiles.outside.example.com (first: https://tiles.outside.example.com/a/b/c.png)" in text["test_off_list"]
    assert "SECRET1" not in result.stdout + result.stderr + (tmp_path / "junit.xml").read_text(encoding="utf-8")
    assert "second.example.net" in text["test_own_failure_and_guard"]
    assert "its own failure" in text["test_own_failure_and_guard"]
    assert "shared.example.org" in text["test_shared_context"] and "body.example.org" in text["test_in_the_body"]
    assert "other.example.org" in text["test_off_list_in_another_module"]
    assert "late.example.org" not in result.stdout
