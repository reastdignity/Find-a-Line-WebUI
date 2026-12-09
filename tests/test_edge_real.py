"""tests/edge_real.py: need_playwright's skip and CI's failure, the module without Playwright, how a launch's
processes are known (by the whole `--user-data-dir=` argument; the launched browser among this process's
grandchildren), and with Edge and Playwright here a page's HTML, the Content-Security-Policy violations of a whole
launch, its prefers-reduced-motion, its screenshot (and one that times out), the ceiling (nothing killed) and the
watchdog (the launch's own processes killed, none of a browser this test holds open), each leaving none of the
launch's processes. These assert on what was killed, never on seconds or on a foreign process being alive: both
failed under load without a defect. The small pages are data: URLs (no host: tests/browser_hosts.py's wrappers let
them through and no server is needed), but for the violations' page, which needs a real policy header: a server of
its own on this PC."""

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


def _edge_lines(capsys, label: str) -> list:
    """The EDGE-REAL lines of `label` printed so far; the captured text is written back, so -rA still shows it."""
    out = capsys.readouterr().out
    sys.stdout.write(out)
    return [x for x in out.splitlines() if x.startswith(f"EDGE-REAL {label}: ")]


class Fake:
    """A process as edge_real reads it: name, command line, create time, children."""
    def __init__(self, name, args=(), created=0.0, children=()):
        self.pid, self._name, self._args, self._created, self._children = id(self), name, args, created, children

    def name(self):
        return self._name

    def cmdline(self):
        if self._args is None:
            raise psutil.AccessDenied(self.pid)
        return list(self._args)

    def create_time(self):
        return self._created

    def children(self):
        return list(self._children)


def test_of_profile_takes_the_whole_argument_only(monkeypatch):
    one = "--user-data-dir=C:\\t\\profile-1"
    browser = Fake("msedge.exe", ["msedge.exe", one])
    renderer = Fake("msedge.exe", ["msedge.exe", "--type=renderer", one])
    longer = Fake("msedge.exe", ["msedge.exe", one + "0"])
    other = Fake("python.exe", ["python.exe", one])
    unreadable = Fake("msedge.exe", None)
    cleared = []

    def process_iter(*a, **k):
        return iter([renderer, longer, other, unreadable, browser])
    process_iter.cache_clear = lambda: cleared.append(1)
    monkeypatch.setattr(psutil, "process_iter", process_iter)
    assert edge_real._of_profile(one) == [browser, renderer] and not cleared  # the browser process first
    # fresh: the cache cleared first, whose objects keep a reused pid's old name on Windows
    assert edge_real._of_profile(one, fresh=True) == [browser, renderer] and cleared == [1]


@pytest.mark.parametrize("roots, expected", [
    ([], None),
    ([["--user-data-dir=C:\\a"]], "--user-data-dir=C:\\a"),
    ([["--user-data-dir=C:\\a"], ["--user-data-dir=C:\\b"]], None),
    ([["--no-first-run"]], None),
    ([["--user-data-dir=C:\\a", "--user-data-dir=C:\\b"]], None),
])
def test_launched_wants_exactly_one_new_browser(monkeypatch, roots, expected):
    since = 1000.0
    browsers = [Fake("msedge.exe", ["msedge.exe"] + args, created=since + 0.5) for args in roots]
    ignored = [Fake("msedge.exe", ["msedge.exe", "--user-data-dir=C:\\old"], created=since - 5),  # before the launch
               Fake("msedge.exe", ["msedge.exe", "--type=gpu-process", "--user-data-dir=C:\\c"], created=since + 1),
               Fake("node.exe", ["node.exe", "--user-data-dir=C:\\d"], created=since + 1)]
    driver = Fake("node.exe", children=ignored[:1] + browsers + ignored[1:])
    me = Fake("python.exe", children=[Fake("conhost.exe"), driver])
    monkeypatch.setattr(psutil, "Process", lambda *a: me)
    assert edge_real._launched(since) == expected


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
@pytest.mark.parametrize("identified", [True, False])
def test_a_page_s_html_comes_back(capsys, monkeypatch, identified):
    """Also when the launch's Edge cannot be identified: the launch runs as it is, without a watchdog, and says so."""
    pytest.importorskip("playwright")
    if not identified:
        monkeypatch.setattr(edge_real, "_launched", lambda since: None)
    start = time.monotonic()
    # A wide margin: under load the close and Playwright's end ran past the default margin's watchdog
    dom = edge_real.page_html(_page(WRITE + 'window.CSP_VIOLATIONS = ["x"];'), 60, ("one", "two"), label="small",
                              margin=600)
    print(f"page_html took {time.monotonic() - start:.1f} s")
    assert '<pre id="one">' in dom and '<pre id="two">' in dom
    assert '<pre id="csp">["x"]</pre>' in dom  # as test_web.CSP_STUB writes it after 30 s
    line = _edge_lines(capsys, "small")
    assert len(line) == 1 and "#one after " in line[0] and "#two after " in line[0], line
    assert "after - s" not in line[0], line
    assert line[0].endswith(", 0 of its processes left" if identified else
                            ", - of its processes left (its Edge not identified: no watchdog)"), line


# test_web.CSP_STUB with its snapshot after 1 s in place of 30 s; then one image the policy blocks at once, one after
# the snapshot (its timer set after the stub's), and <pre id="done"> once the second violation is listed
LATE = """
window.CSP_VIOLATIONS = [];
document.addEventListener("securitypolicyviolation", (e) => {
  CSP_VIOLATIONS.push(e.violatedDirective + " " + e.blockedURI + " " + (e.sample || ""));
  if (CSP_VIOLATIONS.length === 2) put("pre", "done");
});
setTimeout(() => {
  const out = document.createElement("pre");
  out.id = "csp";
  out.textContent = JSON.stringify(CSP_VIOLATIONS);
  document.body.appendChild(out);
}, 1000);
function put(tag, id, src) {
  const e = document.createElement(tag);
  if (id) e.id = id;
  if (src) e.src = src;
  document.body.appendChild(e);
}
put("img", "", "/before.png");
setTimeout(() => put("img", "", "/after.png"), 1000);
"""


@needs_edge
def test_violations_after_the_stub_s_snapshot_come_back(capsys):
    """A launch longer than the stub's snapshot time returns the violations of its whole length, in one <pre id="csp">
    (the stub's content replaced), under a real Content-Security-Policy header from a server of this test's own."""
    pytest.importorskip("playwright")
    import test_web  # its _violations reads the DOM as the page tests do; its HeldPort (tools/held_port.py) the port
    body = f"<!DOCTYPE html><html><body><script>{LATE}</script></body></html>".encode()

    async def app(scope, receive, send):  # the page at every path; the images never reach it (the policy blocks them)
        headers = [(b"content-type", b"text/html; charset=utf-8"),
                   (b"content-security-policy", b"default-src 'none'; script-src 'unsafe-inline'")]
        await send({"type": "http.response.start", "status": 200, "headers": headers})
        await send({"type": "http.response.body", "body": body})
    with test_web.HeldPort() as held, held.serve(app, lifespan="off"):
        dom = edge_real.page_html(f"http://127.0.0.1:{held.port}/", 60, ("done",), label="late", margin=600)
    listed = test_web._violations(dom)
    assert dom.count('<pre id="csp">') == 1, dom[-1000:]
    assert len(listed) == 2 and "/before.png" in listed[0] and "/after.png" in listed[1], listed
    line = _edge_lines(capsys, "late")
    assert len(line) == 1 and "#done after " in line[0], line


# Writes into <pre id="motion"> whether the page matches prefers-reduced-motion: reduce
MOTION = """
const e = document.createElement("pre");
e.id = "motion";
e.textContent = String(matchMedia("(prefers-reduced-motion: reduce)").matches);
document.body.appendChild(e);
"""


@needs_edge
@pytest.mark.parametrize("reduced_motion, reduce", [("reduce", True), ("no-preference", False), (None, False)])
def test_the_page_s_reduced_motion(capsys, reduced_motion, reduce):
    """`reduced_motion` reaches the page's matchMedia; not given, nothing is passed and the page reads Playwright's
    default (no-preference in its docs)."""
    pytest.importorskip("playwright")
    dom = edge_real.page_html(_page(MOTION), 60, ("motion",), label=f"motion-{reduced_motion}", margin=600,
                              reduced_motion=reduced_motion)
    assert f'<pre id="motion">{str(reduce).lower()}</pre>' in dom, dom[-500:]
    line = _edge_lines(capsys, f"motion-{reduced_motion}")
    assert len(line) == 1 and "#motion after " in line[0], line


@needs_edge
def test_a_screenshot_of_the_window(capsys, tmp_path):
    """`screenshot`: a PNG of the viewport, the window's size exactly (width and height from the PNG's IHDR), written
    within the launch; the HTML comes back as without it."""
    pytest.importorskip("playwright")
    shot = tmp_path / "shot.png"
    dom = edge_real.page_html(_page(WRITE), 60, ("one", "two"), window=(640, 360), label="shot", margin=600,
                              screenshot=str(shot))
    assert '<pre id="two">' in dom
    head = shot.read_bytes()[:24]
    assert head[:8] == b"\x89PNG\r\n\x1a\n" and head[12:16] == b"IHDR", head
    assert (int.from_bytes(head[16:20], "big"), int.from_bytes(head[20:24], "big")) == (640, 360)
    line = _edge_lines(capsys, "shot")
    assert len(line) == 1 and "#two after " in line[0], line


@needs_edge
def test_a_screenshot_that_times_out_is_named(monkeypatch, tmp_path):
    """A screenshot that does not come within the ceiling is named in the TimeoutError, not taken for a page that did
    not answer after its elements: Playwright's own timeout forced on the class's method, nothing waited for."""
    pytest.importorskip("playwright")
    from playwright.sync_api import Page, TimeoutError as PlaywrightTimeout

    def screenshot(self, **k):
        raise PlaywrightTimeout("forced by the test")
    monkeypatch.setattr(Page, "screenshot", screenshot)
    with pytest.raises(TimeoutError, match="every element there, the screenshot did not come$"):
        edge_real.page_html(_page(WRITE), 60, ("one", "two"), label="shot-late", margin=600,
                            screenshot=str(tmp_path / "never.png"))
    assert not (tmp_path / "never.png").exists()


def _spy_end(monkeypatch) -> list:
    """edge_real._end_profile wrapped: each call's argument recorded, then the real one."""
    calls, real = [], edge_real._end_profile

    def end(argument, *a, **k):
        calls.append(argument)
        real(argument, *a, **k)
    monkeypatch.setattr(edge_real, "_end_profile", end)
    return calls


@needs_edge
def test_the_ceiling(capsys, monkeypatch):
    pytest.importorskip("playwright")
    calls = _spy_end(monkeypatch)
    start = time.monotonic()
    # A wide margin, as above (here the close and Playwright's end took 50 s)
    with pytest.raises(TimeoutError, match="#one missing"):
        edge_real.page_html(_page("// writes nothing"), 15, ("one", "two"), label="never", margin=600)
    print(f"page_html took {time.monotonic() - start:.1f} s")
    assert calls == []  # the browser is closed at the ceiling, nothing killed
    line = _edge_lines(capsys, "never")
    assert len(line) == 1 and "#one after - s, #two after - s" in line[0], line


@needs_edge
def test_the_watchdog(capsys, monkeypatch, tmp_path):
    """Both elements are there and then the page never yields: its list of violations is a getter that spins, so
    the evaluate (which has no timeout of its own) hangs until the watchdog kills the launch's processes. A headless
    Edge of this test's own (the decoy, as a browser another test of this process holds open) loses none."""
    pytest.importorskip("playwright")
    spin = 'Object.defineProperty(window, "CSP_VIOLATIONS", {get() { for (;;) {} }});'
    mine = f"--user-data-dir={tmp_path / 'decoy'}"
    decoy = subprocess.Popen([EDGE, "--headless", "--disable-gpu", mine, "--no-first-run", *edge_offline(),
                              "--remote-debugging-port=0", "about:blank"],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    real_end, real_of, real_launched = edge_real._end_profile, edge_real._of_profile, edge_real._launched
    launched, calls, killed, active, spared = [], [], {}, [], []

    def launched_spy(since):
        launched.append(real_launched(since))
        return launched[-1]

    def of_profile(argument, *a, **k):  # what the real kill found while the spy below runs (two threads may overlap)
        found = real_of(argument, *a, **k)
        for process in found if active else ():
            try:
                killed[(process.pid, process.create_time())] = process.cmdline()
            except psutil.Error:
                killed.setdefault((process.pid, None), [])
        return found

    def end_profile(argument, *a, **k):  # the kill first; nothing read before it but the argument
        calls.append(argument)
        active.append(argument)
        ran = decoy.poll() is None  # the handle's state: no scan before the kill
        try:
            real_end(argument, *a, **k)
        finally:
            active.remove(argument)
            spared.append(not ran or decoy.poll() is None)  # a decoy that ended by itself before proves nothing
    monkeypatch.setattr(edge_real, "_launched", launched_spy)
    monkeypatch.setattr(edge_real, "_of_profile", of_profile)
    monkeypatch.setattr(edge_real, "_end_profile", end_profile)
    try:
        outcome = {}

        def launch():
            try:
                # 45 s: under load Edge came up after 18 s and the page had not loaded at 15 s
                edge_real.page_html(_page(WRITE + spin), 45, ("one", "two"), label="spins", margin=2)
            except BaseException as e:  # noqa: BLE001 - handed to the test's thread
                outcome["error"] = e
        start = time.monotonic()
        thread = threading.Thread(target=launch, daemon=True)
        thread.start()
        thread.join(120)
        if thread.is_alive():  # a broken watchdog: the launch's own processes ended, then a failure
            if launched and launched[0]:
                real_end(launched[0])
            pytest.fail("page_html had not returned after 120 s: the watchdog did not end it")
        print(f"page_html took {time.monotonic() - start:.1f} s")
        error = outcome.get("error")
        assert isinstance(error, TimeoutError) and "the watchdog ended it" in str(error), repr(error)
        assert len(launched) == 1 and (launched[0] or "").startswith("--user-data-dir="), launched
        assert calls and set(calls) == {launched[0]}, calls
        assert all(spared), "a kill ended the decoy's browser process"
        assert any(not any(a.startswith("--type=") for a in args) for args in killed.values()), killed
        assert any(any(a.startswith("--type=") for a in args) for args in killed.values()), killed
        assert real_of(launched[0], fresh=True) == []
        line = _edge_lines(capsys, "spins")
        assert len(line) == 1 and "after - s" not in line[0], line  # the page loaded: the evaluate hung
        assert line[0].endswith(", 0 of its processes left"), line
        decoy_keys = set()  # read after the kill returned; a decoy that ended by itself leaves it empty
        for process in real_of(mine, fresh=True):
            try:
                decoy_keys.add((process.pid, process.create_time()))
            except psutil.Error:
                pass
        print(f"killed {len(killed)} processes; the decoy's processes now: {len(decoy_keys)}")
        assert not set(killed) & decoy_keys, "killed a process of the decoy"
        assert not any(mine in args for args in killed.values()), "killed a process of the decoy"
    finally:
        real_end(mine)
        decoy.kill()
        decoy.wait()
