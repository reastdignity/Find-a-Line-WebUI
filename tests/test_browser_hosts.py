"""tests/browser_hosts.py: the tests' browsers refuse every outside host, and the guard names a host off the list.

"Outside" here is 127.0.0.2, an address of this machine that is not the tests' 127.0.0.1: without the mechanism a
request to it reaches this file's own listener (so nothing leaves the machine even then, and the listener counts
what came), with it the request fails at once and the listener sees no connection. A wait here is for the page's
own event (the fetch's rejection or answer writes the title, or a request reaches the local server), never a pause.

The source checks read tests/*.py and need neither Edge nor Playwright (each is also shown on small sample sources:
what it flags and what it lets pass); the browser tests skip without them; the guard's hooks are tested in nested
pytest runs (`-p browser_hosts`): one whose tests feed a stand-in context (no browser needed), one with real pages
that ask after their test's last Playwright call. Windows' "no buffer space" (`net::ERR_NO_BUFFER_SPACE`) is forced
the same way: stand-in contexts fail requests with it, and in a real Edge page aborted scripts stand for it (the
error's name swapped); the socket snapshot comes once with the failed test's report, never with a passed one.

What a failure of the snapshot's tests prints: of a nested run's output, their asserts hold counts and yes/no only,
and that output stays in a helper's frame (`_snapshots_run`, `_teardown_run`; its environment in `_nested`'s), out of
what `-l` shows of the test's own. `-l` does show them when the failure is raised inside a helper (the nested run's
timeout or crash), the environment then without secret-named variables (test_held_port's `nested_env`); also the
real page's address in the real-request test, and `tmp_path`, which pytest prints in any failure (under the user's
temp folder unless `--basetemp` says otherwise).
"""

import ast
import functools
import html
import json
import os
import re
import socket
import socketserver
import subprocess
import sys
import threading
import time
import xml.etree.ElementTree as ET
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import urlsplit

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import browser_hosts  # noqa: E402
from browser_hosts import edge_offline  # noqa: E402
from http_server import HttpServer  # noqa: E402
from test_held_port import nested_env  # noqa: E402

TESTS = Path(__file__).resolve().parent
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
# Not tests: a script a person runs on real data (its Edge renders the real result map, tiles and all), and the
# module that holds the mechanism
NOT_CHECKED = ("regression.py", "browser_hosts.py")
# This file holds the mechanism's own tests: its own proxy, its own resolver rules, take() and sample sources
SELF = "test_browser_hosts.py"
# Ways to a browser that the wrapper of BrowserType.launch / launch_persistent_context does not see: the methods, and
# the modules imported
UNCOVERED_CALLS = ("connect_over_cdp", "launch_server", "_impl_obj")
UNCOVERED_MODULES = ("playwright.async_api", "playwright._impl")
# A headless browser's flags: with a browser first (or a "--dump-dom"), a list holding one is a headless command line
HEADLESS_FLAGS = ("--headless", "--dump-dom", "--screenshot")
# A flag of a headless browser inside a longer string
FLAG_IN_A_STRING = re.compile(r"\s--(dump-dom|headless|screenshot)\b")
# The calls that take a proxy of their own
PROXY_CALLS = ("launch", "launch_persistent_context", "new_context", "new_page")
# Playwright's own HTTP client (`page.request`, `context.request`, `playwright.request`; browser_hosts.py, "Not
# covered"): its methods, and the one keyword of new_context that holds a URL
REQUEST_METHODS = ("get", "post", "put", "patch", "delete", "head", "fetch")
# A file whose tests use a browser: it names Playwright or Edge, or a test takes a page, a context or a browser
BROWSER_WORDS = ("playwright", "edge_offline", "msedge")
BROWSER_ARGS = ("page", "context", "browser")


def _parsed(items):
    return [(name, text, ast.parse(text)) for name, text in items]


@functools.lru_cache(maxsize=1)
def _sources():
    """[(file name, text, tree)] of tests/*.py less NOT_CHECKED, read once per process."""
    return _parsed((path.name, path.read_text(encoding="utf-8")) for path in sorted(TESTS.glob("*.py"))
                   if path.name not in NOT_CHECKED)


def _name(node) -> str:
    return getattr(node, "id", getattr(node, "attr", ""))


def _text(node) -> str:
    """A string literal's text, or an f-string's text up to its first value; "" for anything else."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.JoinedStr):
        out = ""
        for part in node.values:
            if not (isinstance(part, ast.Constant) and isinstance(part.value, str)):
                break
            out += part.value
        return out
    return ""


BROWSER_WORDS = {"edge", "msedge", "browser"}


def _names_a_browser(node) -> bool:
    """A name with the word "edge", "msedge" or "browser" among its parts (EDGE, MSEDGE_EXE, edge, BROWSER; not
    knowledge or ledges), or a string naming msedge. A list that starts with a name like `edge` or `cliff_edge`
    and holds `*more` is still taken for a command line."""
    words = set(re.split(r"[^a-z0-9]+", _name(node).lower()))
    return bool(words & BROWSER_WORDS) or "msedge" in _text(node).lower()


def _is_edge_offline(node) -> bool:
    return isinstance(node, ast.Starred) and isinstance(node.value, ast.Call) and _name(node.value.func) == "edge_offline"


def _is_command_line(node) -> bool:
    """A list or tuple (not an assignment's target) that starts with a browser and holds a headless flag or a
    `*flags` (a helper's), or that holds "--dump-dom" and something else than flags (a URL; a list of flags alone,
    such as HEADLESS_FLAGS, is not a command line)."""
    if not isinstance(node, (ast.List, ast.Tuple)) or not node.elts or not isinstance(node.ctx, ast.Load):
        return False
    flags = [_text(e) for e in node.elts]
    if any(f.startswith("--dump-dom") for f in flags) and not all(f.startswith("--") for f in flags):
        return True
    return _names_a_browser(node.elts[0]) and (any(f.startswith(HEADLESS_FLAGS) for f in flags) or any(
        isinstance(e, ast.Starred) and not _is_edge_offline(e) for e in node.elts))


def _carries_offline(node, assigned) -> bool:
    """Whether a command line's part carries edge_offline(): `*edge_offline()` in a list, `edge_offline()` itself,
    a name assigned such a list in the file, or a sum holding one of them."""
    if isinstance(node, ast.Call):
        return _name(node.func) == "edge_offline"
    if isinstance(node, (ast.List, ast.Tuple)):
        return any(_is_edge_offline(e) for e in node.elts)
    if isinstance(node, ast.Name):
        return node.id in assigned
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        return _carries_offline(node.left, assigned) or _carries_offline(node.right, assigned)
    return False


def _docstrings(tree) -> set:
    return {id(n.body[0].value) for n in ast.walk(tree)
            if isinstance(n, (ast.Module, ast.FunctionDef, ast.ClassDef)) and n.body
            and isinstance(n.body[0], ast.Expr) and isinstance(n.body[0].value, ast.Constant)}


def edge_command_lines(sources):
    """Every headless Edge command line (_is_command_line): (file, line, carries edge_offline()). A list summed with
    others (`base + ["--dump-dom", url]`, `[EDGE, "--headless"] + edge_offline() + [...]`) carries it when the sum
    does."""
    found = []
    for name, _, tree in sources:
        parents = {id(child): node for node in ast.walk(tree) for child in ast.iter_child_nodes(node)}
        assigned = {t.id for node in ast.walk(tree) if isinstance(node, ast.Assign) for t in node.targets
                    if isinstance(t, ast.Name) and _carries_offline(node.value, set())}
        for node in ast.walk(tree):
            if not _is_command_line(node):
                continue
            top = node
            while isinstance(parents.get(id(top)), ast.BinOp) and isinstance(parents[id(top)].op, ast.Add):
                top = parents[id(top)]
            found.append((name, node.lineno, _carries_offline(top, assigned)))
    return found


def command_strings(sources):
    """A command line the check above cannot see: a string (an f-string whole) that holds a headless flag after a
    space and names msedge (or an EDGE or BROWSER value) or holds "--dump-dom"; or a "--dump-dom" alone outside a
    list or tuple (a command line built piece by piece). A help text or a lone "--headless" passes."""
    found = []
    for name, _, tree in sources:
        if name == SELF:
            continue
        listed = {id(e) for node in ast.walk(tree) if isinstance(node, (ast.List, ast.Tuple)) for e in node.elts}
        inner = {id(p) for node in ast.walk(tree) if isinstance(node, ast.JoinedStr) for p in node.values}
        docs = _docstrings(tree)
        for node in ast.walk(tree):
            if id(node) in docs or id(node) in inner:
                continue
            if isinstance(node, ast.JoinedStr):
                text = "".join(p.value for p in node.values if isinstance(p, ast.Constant))
                browser = any(isinstance(p, ast.FormattedValue) and _names_a_browser(p.value) for p in node.values)
            elif isinstance(node, ast.Constant) and isinstance(node.value, str):
                text, browser = node.value, False
            else:
                continue
            if FLAG_IN_A_STRING.search(text) and (browser or "msedge" in text.lower() or "--dump-dom" in text):
                found.append(f"tests/{name}:{node.lineno} a browser's command line in one string: write it as a list "
                             "that holds *edge_offline()")
            elif text.startswith("--dump-dom") and id(node) not in listed:
                found.append(f"tests/{name}:{node.lineno} --dump-dom outside a list: write the command line as one "
                             "list that holds *edge_offline()")
    return found


def own_routes_out(sources):
    """A launch's or a context's own proxy (a keyword, or a dict with a "proxy" key: `**options`), or own resolver
    rules: either would let a browser reach outside hosts. Docstrings are not read."""
    found = []
    for name, _, tree in sources:
        if name == SELF:
            continue
        docs = _docstrings(tree)
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and _name(node.func) in PROXY_CALLS and any(
                    k.arg == "proxy" for k in node.keywords):
                found.append(f"tests/{name}:{node.lineno} its own proxy (nothing would be refused)")
            if isinstance(node, ast.Dict) and any(_text(k) == "proxy" for k in node.keys if k is not None):
                found.append(f"tests/{name}:{node.lineno} a dict with a proxy (for a launch's or a context's "
                             "**options: nothing would be refused)")
            if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in docs and (
                    "--host-resolver-rules" in node.value or "--proxy-server" in node.value
                    or "--proxy-pac-url" in node.value):
                found.append(f"tests/{name}:{node.lineno} its own resolver rules or proxy (would replace the refusal)")
    return found


def _via_request(node) -> bool:
    """Whether an expression goes through a `.request` attribute (page.request, context.request,
    playwright.request.new_context())."""
    while isinstance(node, (ast.Attribute, ast.Call)):
        if isinstance(node, ast.Attribute) and node.attr == "request":
            return True
        node = node.value if isinstance(node, ast.Attribute) else node.func
    return False


def request_api(sources):
    """A call of Playwright's HTTP client whose URL is a literal of a host that is not this PC's (`get("https://..")`,
    `new_context(base_url="https://..")`): nothing refuses it. A URL built from a variable is not judged."""
    found = []
    for name, _, tree in sources:
        if name == SELF:
            continue
        for node in ast.walk(tree):
            if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                    and _via_request(node.func.value)):
                continue
            if node.func.attr in REQUEST_METHODS:
                urls = node.args[:1] + [k.value for k in node.keywords if k.arg == "url"]
            elif node.func.attr == "new_context":
                urls = [k.value for k in node.keywords if k.arg == "base_url"]
            else:
                continue
            for url in urls:
                text = _text(url)
                host = urlsplit(text).hostname if text.startswith(("http://", "https://")) else None
                if host and not browser_hosts.local(host) and not host.endswith(browser_hosts.TEST_SUFFIXES):
                    found.append(f"tests/{name}:{node.lineno} Playwright's HTTP client asks {host} (not refused: "
                                 "ask this PC's server)")
    return found


def guard_internals(sources):
    """Outside this file only edge_offline is used from browser_hosts (conftest.py too, which only registers the
    module as the plugin): take() and the guard's state are the mechanism's own test hooks. The module under another
    name (`import browser_hosts as bh`) counts as itself; reached in another way (importlib, getattr) it is not seen."""
    found = []
    for name, _, tree in sources:
        if name == SELF:
            continue
        names = {"browser_hosts"} | {a.asname for node in ast.walk(tree) if isinstance(node, ast.Import)
                                     for a in node.names if a.name == "browser_hosts" and a.asname}
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module == "browser_hosts":
                found += [f"tests/{name}:{node.lineno} browser_hosts.{a.name}" for a in node.names
                          if a.name != "edge_offline"]
            if (isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name)
                    and node.value.id in names and node.attr != "edge_offline"):
                found.append(f"tests/{name}:{node.lineno} browser_hosts.{node.attr}")
    return found


def _browser_file(text, tree) -> bool:
    return any(word in text for word in BROWSER_WORDS) or any(
        isinstance(node, ast.FunctionDef) and any(a.arg in BROWSER_ARGS for a in node.args.args)
        for node in ast.walk(tree))


def xfails(sources):
    """The xfail marker in a browser test file (`pytest.mark.xfail`, `mark.xfail`, `getattr(pytest.mark, "xfail")`,
    in a decorator or a pytestmark): pytest would report the guard's teardown error as the test's expected failure
    (XFAIL), so a page asking an outside host would go unseen. The imperative `pytest.xfail()` is not flagged: the
    guard's error still shows at teardown."""
    found = []
    for name, text, tree in sources:
        if name == SELF or not _browser_file(text, tree):
            continue
        for node in ast.walk(tree):
            marker = (isinstance(node, ast.Attribute) and node.attr == "xfail" and _name(node.value) == "mark") or (
                isinstance(node, ast.Call) and _name(node.func) == "getattr" and len(node.args) > 1
                and _text(node.args[1]) == "xfail")
            if marker:
                found.append(f"tests/{name}:{node.lineno} the xfail marker in a browser test: the guard's failure "
                             "would be reported as XFAIL (use pytest.skip, or mend the test)")
    return found


def launches(sources):
    """Every call of .launch( / .launch_persistent_context( : (file, line)."""
    return [(name, node.lineno) for name, _, tree in sources for node in ast.walk(tree)
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
            and node.func.attr in ("launch", "launch_persistent_context")]


def unwrapped_ways(sources):
    """Ways to a browser that the wrapper does not see: connect/CDP, a launch server, the implementation's objects
    (each as an attribute), the async API or the implementation imported, Playwright code handed to a child process
    in a string. A function of the test's own with such a name, or a comment, passes."""
    found = []
    for name, _, tree in sources:
        if name == SELF:
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.Attribute) and node.attr in UNCOVERED_CALLS:
                found.append(f"tests/{name}:{node.lineno} {node.attr}")
            if isinstance(node, ast.Attribute) and node.attr == "connect" and _name(node.value) in (
                    "chromium", "webkit", "firefox"):
                found.append(f"tests/{name}:{node.lineno} BrowserType.connect")
            modules = ([a.name for a in node.names] if isinstance(node, ast.Import)
                       else [node.module or ""] if isinstance(node, ast.ImportFrom) else [])
            found += [f"tests/{name}:{node.lineno} import {m}" for m in modules if m.startswith(UNCOVERED_MODULES)]
            if isinstance(node, ast.Constant) and isinstance(node.value, str) and "\n" in node.value and (
                    "sync_playwright" in node.value or ".launch(" in node.value):
                found.append(f"tests/{name}:{node.lineno} Playwright code in a string (a child process?)")
    return found


def test_every_edge_command_line_refuses_outside_hosts():
    """Not seen (browser_hosts.py, "Not covered"): a command line whose list starts with no browser's name and holds
    no "--dump-dom" (flags handed to a helper under another name), and a browser that a child process starts."""
    lines = edge_command_lines(_sources())
    assert lines, "no headless Edge command line found: the check reads nothing"
    missing = [f"tests/{name}:{line}" for name, line, ok in lines if not ok]
    assert not missing, "a headless Edge command line without *browser_hosts.edge_offline(): " + ", ".join(missing)
    assert not command_strings(_sources()), command_strings(_sources())


def test_no_own_proxy_or_resolver_rules():
    """Not seen: a proxy that reaches a launch through a dict not written as a literal in the file."""
    assert not own_routes_out(_sources()), own_routes_out(_sources())


def test_playwright_s_http_client_asks_this_pc_only():
    assert not request_api(_sources()), request_api(_sources())


def test_the_guard_s_hooks_are_this_file_s_own():
    assert not guard_internals(_sources()), guard_internals(_sources())
    assert not xfails(_sources()), xfails(_sources())


def test_every_launch_goes_through_the_wrapper():
    """The wrapper patches the public BrowserType class, so every launch in pytest's process goes through it whatever
    the expression (`p.chromium.launch`, `getattr(p, engine).launch`, a tool's function imported in-process)."""
    assert launches(_sources()), "no launch found: the check reads nothing"
    assert not unwrapped_ways(_sources()), unwrapped_ways(_sources())


def _sample(*lines):
    return "\n".join(lines) + "\n"


# Small sources, each with the checks that must flag it: the code reviews' samples (review 1: a tuple, one command
# string, a helper, an ordinary test holding "--screenshot" and "--headless=new", take() elsewhere; review 2: the
# misses and the false alarms of TASK\C\build\review-code-2\scan2_check.py) and more
SAMPLES = {
    "test_tuple.py": (_sample('import subprocess', 'EDGE = "msedge.exe"', 'def test_tuple():',
                              '    subprocess.run((EDGE, "--headless", "--dump-dom", "http://outside.example.com/"))'),
                      {"edge_command_lines"}),
    "test_string.py": (_sample('import subprocess', 'BROWSER = "msedge.exe"', 'def test_string():',
                               '    subprocess.run(f\'"{BROWSER}" --headless --dump-dom http://outside.example.com/\')'),
                       {"command_strings"}),
    "test_helper.py": (_sample('import subprocess', 'BROWSER = "msedge.exe"', 'def dom(url, *flags):',
                               '    return subprocess.run([BROWSER, *flags, url]).stdout', 'def test_helper():',
                               '    dom("http://outside.example.com/", f"--{\'headless\'}", f"--{\'dump-dom\'}")'),
                       {"edge_command_lines"}),
    "test_screenshot_lowercase_exe.py": (_sample(
        'import shutil, subprocess', 'edge = shutil.which("msedge")', 'def test_shot(tmp_path):',
        '    subprocess.run([edge, "--headless", f"--screenshot={tmp_path}", "https://outside.example.com/"])'),
        {"edge_command_lines"}),
    "test_screenshot_exe_constant.py": (_sample(
        'import subprocess', 'MSEDGE_EXE = "msedge.exe"', 'def test_shot():',
        '    subprocess.run([MSEDGE_EXE, "--headless", "--screenshot=a.png", "https://outside.example.com/"])'),
        {"edge_command_lines"}),
    "test_false_alarm.py": (_sample('def parse(argv):', '    return {"shot": "--screenshot" in argv}',
                                    'def test_tool_options():',
                                    '    assert parse(["--screenshot", "out.png"]) == {"shot": True}',
                                    'def test_command_line_has_headless():', '    cmd = ["chrome", "--headless=new"]',
                                    '    assert "--headless=new" in cmd'), set()),
    "test_edge_not_a_command_line.py": (_sample(
        'import os, subprocess', 'import pytest', 'EDGE = "msedge.exe"', 'DEFAULT_BROWSER = "chromium"',
        'def edge_and_profile(tmp_path):', '    return EDGE, str(tmp_path)', 'def test_edge_installed():',
        '    assert os.path.exists(EDGE), (EDGE, "not installed")', 'def edge_version():',
        '    return subprocess.run([EDGE, "--version"]).stdout',
        '@pytest.mark.parametrize("engine", [DEFAULT_BROWSER, "webkit"])', 'def test_engines(engine):',
        '    assert engine'), set()),
    "test_help_text.py": (_sample('def test_tool_help():', '    text = "usage: ui_shots.py [--screenshot FILE] [--headless]"',
                                  '    assert " --headless" in text or "[--headless]" in text'), set()),
    "test_summed_command_lines.py": (_sample(
        'import subprocess', 'from browser_hosts import edge_offline', 'EDGE = "msedge.exe"', 'def test_dom(url):',
        '    base = [EDGE, "--headless", "--disable-gpu", *edge_offline()]',
        '    subprocess.run(base + ["--dump-dom", url])',
        '    subprocess.run([EDGE, "--headless"] + edge_offline() + ["--dump-dom", url])'), set()),
    "test_summed_without_offline.py": (_sample(
        'import subprocess', 'EDGE = "msedge.exe"', 'def test_dom(url):', '    base = [EDGE, "--headless"]',
        '    subprocess.run(base + ["--dump-dom", url])'), {"edge_command_lines"}),
    "test_take.py": (_sample('import browser_hosts', 'def test_forgets():', '    browser_hosts.take()'),
                     {"guard_internals"}),
    "test_take_imported.py": (_sample('from browser_hosts import edge_offline, take'), {"guard_internals"}),
    "test_take_aliased.py": (_sample('import browser_hosts as bh', 'def test_forgets():', '    bh.take()'),
                             {"guard_internals"}),
    "conftest.py": (_sample('import browser_hosts', 'def pytest_runtest_teardown(item):', '    browser_hosts.take()'),
                    {"guard_internals"}),
    "test_plugin_registered.py": (_sample('import browser_hosts', 'def pytest_configure(config):',
                                          '    config.pluginmanager.register(browser_hosts, "browser_hosts")'), set()),
    "test_proxy.py": (_sample('def test_own_proxy(p):', '    p.webkit.launch(proxy={"server": "http://127.0.0.1:9"})',
                              '    p.chromium.launch(args=["--proxy-server=http://127.0.0.1:9"])'), {"own_routes_out"}),
    "test_context_proxy.py": (_sample('def test_own_proxy(browser):', '    browser.new_context(proxy={"server": "x"})'),
                              {"own_routes_out"}),
    "test_proxy_through_kwargs.py": (_sample(
        'OPTIONS = {"proxy": {"server": "http://proxy.outside.example.com:3128"}}', 'def test_own_proxy(browser):',
        '    browser.new_context(**OPTIONS).new_page()', '    browser.new_context(**{"proxy": {"server": "x"}})'),
        {"own_routes_out"}),
    "test_docstring_names_the_rules.py": (_sample(
        '"""The pages of the new search: their browsers get --host-resolver-rules from tests/browser_hosts.py."""',
        'def test_nothing():', '    pass'), set()),
    "test_request_api.py": (_sample(
        'def test_api(page, playwright):', '    page.request.get("https://outside.example.com/api")',
        '    page.context.request.post(f"http://127.0.0.2:{8}/x")',
        '    playwright.request.new_context(base_url="https://outside.example.com")'), {"request_api"}),
    "test_request_api_local.py": (_sample(
        'def test_api(page, context, address, port):', '    page.request.get(address)',
        '    context.request.get(f"http://127.0.0.1:{port}/x")', '    page.request.get(f"https://{address}/x")',
        '    page.route("**/*", lambda route: route.fetch())', '    page.request.get("https://walks.test/x")'), set()),
    "test_edge_words.py": (_sample('def test_words(knowledge, facts, ledges):', '    assert [knowledge, *facts]',
                                   '    assert (ledges, *facts, "--headless")'), set()),
    "test_xfail.py": (_sample('import pytest', '@pytest.mark.xfail', 'def test_x(page):', '    pass'), {"xfails"}),
    "test_xfail_getattr.py": (_sample('import pytest', '@getattr(pytest.mark, "xfail")', 'def test_known_bug(page):',
                                      '    page.goto("http://127.0.0.1:1/")'), {"xfails"}),
    "test_xfail_not_a_browser_test.py": (_sample(
        'import pytest', '@pytest.mark.xfail(strict=True, reason="docs/known-bugs.md: rounding")',
        'def test_band_rounding():', '    assert round(2.675, 2) == 2.68'), set()),
    "test_xfail_imperative.py": (_sample('import pytest', 'def test_needs_a_feature(page):',
                                         '    pytest.xfail("GDAL 3.9 lacks it")'), set()),
    "test_launch_server_helper.py": (_sample(
        '# Not async_playwright: the sync API is enough here', 'import subprocess, sys', 'def launch_server(port):',
        '    return subprocess.Popen([sys.executable, "findaline.py", "web", "--port", str(port)])',
        'def test_server_starts():', '    launch_server(8799)'), set()),
    "test_unwrapped.py": (_sample('from playwright.async_api import async_playwright', 'def test_x(p):',
                                  '    p.chromium.launch_server()', '    p.chromium.connect_over_cdp("http://x")'),
                          {"unwrapped_ways"}),
    "test_good.py": (_sample('import subprocess', 'from browser_hosts import edge_offline', 'EDGE = "msedge.exe"',
                             'def test_good(url):',
                             '    subprocess.run([EDGE, "--headless", *edge_offline(), "--dump-dom", url])',
                             '    subprocess.run([EDGE, "--headless", *edge_offline(), "--screenshot=x.png", url])'),
                     set()),
}


@pytest.mark.parametrize("sample", sorted(SAMPLES))
def test_the_source_checks_on_samples(sample):
    text, flagged_by = SAMPLES[sample]
    sources = _parsed([(sample, text)])
    says = {"edge_command_lines": any(not ok for _, _, ok in edge_command_lines(sources)),
            "command_strings": bool(command_strings(sources)), "own_routes_out": bool(own_routes_out(sources)),
            "request_api": bool(request_api(sources)), "guard_internals": bool(guard_internals(sources)),
            "xfails": bool(xfails(sources)), "unwrapped_ways": bool(unwrapped_ways(sources))}
    assert {check for check, flags in says.items() if flags} == flagged_by


def test_launch_settings_merge_and_keep():
    """A launch's own arguments and proxy stay: Chromium's own resolver rules come first (first match wins), WebKit's
    own proxy is not replaced; WebKit's refusing proxy lets through exactly this PC's names."""
    own = browser_hosts.launch_settings("chromium", {"args": ["--lang=fr", "--host-resolver-rules=MAP kept.test 127.0.0.2"],
                                                     "headless": True})
    assert own["args"][0] == "--lang=fr" and own["headless"] is True
    assert own["args"][1] == "--host-resolver-rules=MAP kept.test 127.0.0.2, " + browser_hosts.RESOLVER_RULES
    assert browser_hosts.launch_settings("chromium", {})["args"] == [browser_hosts.NO_OUTSIDE_HOSTS]
    proxy = {"server": "http://127.0.0.1:9"}
    assert browser_hosts.launch_settings("webkit", {"proxy": proxy})["proxy"] is proxy
    assert browser_hosts.launch_settings("webkit", {})["proxy"] == {"server": browser_hosts.refuser(),
                                                                     "bypass": browser_hosts.PROXY_BYPASS}


def test_this_pc_is_one_definition():
    """What the guard counts as this PC's is what the launch lets through: the rule's exclusions, the proxy's bypass
    and local() are made from THIS_PC and LOCAL_SUFFIX (that they answer: test_only_this_pc_answers). A name ending
    in a dot is not this PC's (Chromium and headless Edge refuse it)."""
    excluded = [part.split()[1] for part in browser_hosts.RESOLVER_RULES.split(", ") if part.startswith("EXCLUDE")]
    assert excluded == [*browser_hosts.THIS_PC, "*" + browser_hosts.LOCAL_SUFFIX]
    assert browser_hosts.PROXY_BYPASS.split(",") == list(browser_hosts.THIS_PC)  # localhost covers *.localhost
    for host in ("127.0.0.1", "::1", "localhost", "app.localhost", "LOCALHOST"):
        assert browser_hosts.local(host) and browser_hosts.allowed(host), host
    for host in ("127.0.0.2", "localhost.", "app.localhost.", "localhost.example.org", "10.0.0.1", "walks.test"):
        assert not browser_hosts.local(host), host
    assert not browser_hosts.allowed("localhost.") and browser_hosts.allowed("walks.test.")


def test_a_missing_log_folder_is_made(tmp_path, monkeypatch):
    """A measuring pass's folder that does not exist yet is made; two processes' net logs cannot share a name."""
    folder = tmp_path / "not" / "yet"
    monkeypatch.setenv("FINDALINE_TEST_HOSTS_LOG", str(folder))
    first, second = edge_offline(), edge_offline()
    assert folder.is_dir() and first[0] == second[0] == browser_hosts.NO_OUTSIDE_HOSTS
    assert first[1] != second[1] and browser_hosts._RUN in first[1]
    index = [json.loads(line) for line in
             (folder / f"netlogs-{browser_hosts._RUN}.jsonl").read_text(encoding="utf-8").splitlines()]
    assert [line["netlog"] for line in index] == [Path(first[1].split("=", 1)[1]).name,
                                                  Path(second[1].split("=", 1)[1]).name]


def test_the_refusing_proxy_survives_an_accept_error():
    """An accept() error (a client that reset first, too many open files) does not end the proxy's thread while its
    socket listens: the next connection is still reset at once."""

    class Flaky:
        def __init__(self):
            self.calls = 0
            self.real = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            self.real.bind(("127.0.0.1", 0))
            self.real.listen(8)

        def accept(self):
            self.calls += 1
            if self.calls == 1:
                raise ConnectionResetError("a client reset before the accept")
            return self.real.accept()

        def fileno(self):
            return self.real.fileno()

    flaky = Flaky()
    thread = threading.Thread(target=browser_hosts._refuse, args=(flaky,), daemon=True)
    thread.start()
    client = socket.create_connection(flaky.real.getsockname(), timeout=5)  # 5 s: only the hang's guard
    start = time.monotonic()
    try:
        try:
            outcome = "closed" if client.recv(1) == b"" else "answered"
        except ConnectionResetError:
            outcome = "reset"
        except TimeoutError:
            outcome = "held"
    finally:
        client.close()
    seconds = time.monotonic() - start
    assert outcome in ("reset", "closed") and seconds < 1, (outcome, seconds)  # the reset ends the wait, not a timeout
    assert flaky.calls >= 2 and thread.is_alive()
    try:
        flaky.real.shutdown(socket.SHUT_RDWR)  # wakes a blocked accept() on Linux, where close() alone does not
    except OSError:
        pass
    flaky.real.close()
    thread.join(5)
    assert not thread.is_alive()  # a closed socket ends it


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
# The page fetches every URL of a {name: url} and writes {name: outcome} into its title
PAGE_ALL = """<!doctype html><title>waiting</title><script>
const urls = %s, out = {};
Promise.all(Object.entries(urls).map(([k, u]) => fetch(u, {mode: "no-cors", cache: "no-store"})
  .then(() => { out[k] = "answered"; }, () => { out[k] = "refused"; })))
  .then(() => { document.title = JSON.stringify(out); });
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
    """Skips without what `engine` needs: Edge for "chromium" and "edge" (headless Edge, no Playwright), Playwright
    for "chromium" and "webkit"."""
    import importlib.util
    if engine in ("chromium", "edge") and not os.path.exists(EDGE):
        pytest.skip("needs Microsoft Edge")
    if engine != "edge" and importlib.util.find_spec("playwright") is None:
        pytest.skip("needs Playwright (group ui)")


def _launch(p, engine):
    kind = getattr(p, engine)
    return kind.launch(channel="msedge", headless=True) if engine == "chromium" else kind.launch()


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
        browser = _launch(p, engine)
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


def test_chromium_refuses_a_host_name(outside, page_server):
    """A NAME is refused as an address is: far-name.example.org is mapped to the listener by the launch's own
    --host-rules (no name is resolved, no hosts file; without the refusal it answers: the mechanism-off run), and the
    refusal's resolver rules still refuse it, at once. The guard names the name."""
    _playwright_or_skip("chromium")
    from playwright.sync_api import sync_playwright
    target = f"http://far-name.example.org:{outside.port}/name"
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="msedge", headless=True,
                                    args=["--host-rules=MAP far-name.example.org 127.0.0.2"])
        try:
            page = browser.new_page()
            page.goto(_page(page_server, target))
            outcome, ms = _title(page).split()
        finally:
            browser.close()
    assert outcome == "refused" and outside.connections == 0, (outcome, outside.lines)
    assert int(ms) < 1500
    assert browser_hosts.take() == [("far-name.example.org", target)]


class _V6Server:
    """A server on ::1 that answers every GET (for the test below); `port` None where ::1 cannot be bound."""

    def __init__(self):
        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                self.send_response(200)
                self.send_header("Content-Length", "2")
                self.end_headers()
                self.wfile.write(b"ok")

        class Server(socketserver.ThreadingMixIn, socketserver.TCPServer):
            address_family = socket.AF_INET6
            daemon_threads = True

        try:
            self.server = Server(("::1", 0), Handler)
        except OSError:
            self.server, self.port = None, None
            return
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True).start()

    def close(self):
        if self.server:
            self.server.shutdown()
            self.server.server_close()


@pytest.mark.parametrize("engine", ["chromium", "webkit", "edge"])
def test_only_this_pc_answers(engine, outside, page_server, tmp_path):
    """This PC's names answer (127.0.0.1, localhost, a name under .localhost, [::1] where ::1 is bound) and are not
    named by the guard; 127.0.0.2 standing for an outside host is refused and named: the launch's refusal and the
    guard's "local" are one definition. `localhost.` (a trailing dot) is not this PC's: Chromium and headless Edge
    refuse it, WebKit's proxy lets it through, and the guard names it in both Playwright engines."""
    _playwright_or_skip(engine)
    v6 = _V6Server()
    page_server.add("/ok", b"ok", "text/plain")
    port = urlsplit(page_server.base).port
    urls = {"127.0.0.1": f"http://127.0.0.1:{port}/ok", "localhost": f"http://localhost:{port}/ok",
            "app.localhost": f"http://app.localhost:{port}/ok", "127.0.0.2": outside.base + "/outside",
            "localhost.": f"http://localhost.:{port}/ok"}
    if v6.port:
        urls["[::1]"] = f"http://[::1]:{v6.port}/ok"
    page_server.add("/all.html", (PAGE_ALL % json.dumps(urls)).encode(), "text/html")
    try:
        if engine == "edge":
            dom = subprocess.run(
                [EDGE, "--headless", "--disable-gpu", f"--user-data-dir={tmp_path / 'edge'}", "--no-first-run",
                 *edge_offline(), "--virtual-time-budget=10000", "--dump-dom", page_server.url("/all.html")],
                capture_output=True, text=True, encoding="utf-8", timeout=120).stdout
            outcomes = json.loads(html.unescape(dom[dom.find("<title>") + 7:dom.find("</title>")]))
        else:
            from playwright.sync_api import sync_playwright
            with sync_playwright() as p:
                browser = _launch(p, engine)
                try:
                    page = browser.new_page()
                    page.goto(page_server.url("/all.html"))
                    outcomes = json.loads(_title(page))
                finally:
                    browser.close()
    finally:
        v6.close()
    print(engine, outcomes)
    refused = {"127.0.0.2"} if engine == "webkit" else {"127.0.0.2", "localhost."}
    assert outcomes == {name: "refused" if name in refused else "answered" for name in urls}, outside.lines
    assert all(browser_hosts.local(urlsplit(url).hostname) == (name not in ("127.0.0.2", "localhost."))
               for name, url in urls.items())
    if engine != "edge":
        assert sorted(browser_hosts.take()) == [("127.0.0.2", outside.base + "/outside"),
                                                ("localhost.", f"http://localhost.:{port}/ok")]


@pytest.mark.parametrize("engine", ["chromium", "webkit"])
def test_a_route_answers_its_own_name(engine, outside, page_server):
    """A name a test makes up and routes itself (walks.test, bare.test) still answers: a route answers before any
    name is resolved and before any proxy is asked. The context made by Browser.new_context is watched: its second
    page's request to 127.0.0.2 is refused and named."""
    _playwright_or_skip(engine)
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        browser = _launch(p, engine)
        try:
            context = browser.new_context()
            context.route("http://routed.test/**", lambda route: route.fulfill(
                status=200, content_type="text/html", body="<title>routed</title>"))
            page = context.new_page()
            page.goto("http://routed.test/page")
            routed = page.title()
            second = context.new_page()
            second.goto(_page(page_server, outside.base + "/from-a-context"))
            outcome = _title(second).split()[0]
        finally:
            browser.close()
    assert (routed, outcome, outside.connections) == ("routed", "refused", 0), outside.lines
    assert browser_hosts.take() == [("127.0.0.2", f"{outside.base}/from-a-context")]


@pytest.mark.parametrize("engine", ["chromium", "webkit"])
def test_a_persistent_context_refuses_and_is_watched(engine, outside, page_server, tmp_path):
    """BrowserType.launch_persistent_context gets the refusal and the guard's listener like a launch and its
    contexts."""
    _playwright_or_skip(engine)
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        kind = getattr(p, engine)
        options = {"channel": "msedge", "headless": True} if engine == "chromium" else {}
        context = kind.launch_persistent_context(str(tmp_path / "profile"), **options)
        try:
            page = context.new_page()
            page.goto(_page(page_server, outside.base + "/persistent"))
            outcome = _title(page).split()[0]
        finally:
            context.close()
    assert outcome == "refused" and outside.connections == 0, (outcome, outside.lines)
    assert browser_hosts.take() == [("127.0.0.2", f"{outside.base}/persistent")]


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
    """A WebKit launch with its own proxy keeps it: the request goes to that proxy (here the listener). Only this
    file may pass one (the source check)."""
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
    browser = None

    def __init__(self):
        self.listeners = []

    def on(self, event, listener):
        if event == "request":
            self.listeners.append(listener)

    def cookies(self):
        return []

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
                "http://localhost:9/", "http://app.localhost:9/", "http://[::1]:9/", "data:image/png;base64,AAAA",
                "edge://downloads-hub/", "edge://resources/js/x.js", "blob:http://127.0.0.1:9/1234"):
        own.ask(url)


def test_two_contexts(own):
    own.ask("https://one.example.org/1")
    made().ask("https://two.example.org/2")


def test_leaves_a_page_open(own):
    LEFT.append(own)


def test_after_a_page_was_left_open():
    LEFT[0].ask("https://late.example.org/")


def test_shared_context(shared):
    shared.ask("https://shared.example.org/p")


def test_shared_context_quiet(shared):
    pass


def test_in_the_body():
    made().ask("https://body.example.org/")


class Queued(Context):
    """Hands its requests over only at its next call (cookies()), as Playwright's sync API does."""
    def __init__(self):
        super().__init__()
        self.queue = []

    def ask(self, url):
        self.queue.append(url)

    def cookies(self):
        queue, self.queue = self.queue, []
        for url in queue:
            Context.ask(self, url)
        return []


def queued():
    context = Queued()
    browser_hosts.watch(context)
    return context


@pytest.fixture
def raising():
    context = queued()
    yield context
    raise RuntimeError("its own finalizer failed")


def test_queued_request():
    queued().ask("https://queued.example.org/q")


def test_finalizer_raises(raising):
    raising.ask("https://raising.example.org/r")


def test_after_the_finalizer():
    pass
'''

OTHER = '''
from test_inner import made


def test_off_list_in_another_module():
    made().ask("https://other.example.org/q")
'''

# Asks while no test runs (after the collection): handed to the first test of the process
BETWEEN = '''
def pytest_collection_finish(session):
    from test_inner import made
    made().ask("https://between.example.org/b")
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


def _nested(tmp_path, files: dict, workers: str, extra_env=None):
    """`files` written into `tmp_path` and its test files run in a nested pytest with the plugin, in this process's
    environment without secret-named variables (test_held_port's `nested_env`) and with `extra_env`: the run, its
    outcomes by test and their texts by test."""
    for name, text in files.items():
        (tmp_path / name).write_text(text, encoding="utf-8")
    env = nested_env("PYTEST_XDIST_WORKER", "PYTEST_XDIST_WORKER_COUNT", "PYTEST_ADDOPTS", "FINDALINE_TEST_HOSTS_LOG")
    env["PYTHONPATH"] = os.pathsep.join([str(TESTS), str(tmp_path)])
    env.update(extra_env or {})
    result = subprocess.run([sys.executable, "-m", "pytest", "-p", "browser_hosts", "-p", "no:cacheprovider", "-q",
                             "-n", workers, "--dist", "loadfile", f"--junitxml={tmp_path / 'junit.xml'}",
                             f"--basetemp={tmp_path / 'inner'}", *[n for n in files if n.startswith("test_")]],
                            cwd=tmp_path, env=env, capture_output=True, text=True, encoding="utf-8", timeout=300)
    outcomes = _outcomes(tmp_path / "junit.xml")
    return (result, {name: kind for name, (kind, _) in outcomes.items()},
            {name: " ".join(t) for name, (_, t) in outcomes.items()})


def _tally(result) -> dict:
    """A nested run's output in counts only, for an assert's message: its exit code, its lines, its internal errors
    and the numbers of its last line ("2 failed, 1 passed in 0.5s"). The output itself holds paths (the tracebacks
    into tests/), and a message that is a string is printed whole."""
    last = (result.stdout.strip().splitlines() or [""])[-1]
    return {"exit code": result.returncode, "lines": len((result.stdout + result.stderr).splitlines()),
            "internal errors": (result.stdout + result.stderr).count("INTERNALERROR"),
            **{word: int(n) for n, word in re.findall(r"(\d+) (passed|failed|errors?|skipped|warnings?)\b", last)}}


@pytest.mark.parametrize("workers", ["0", "2"])
def test_the_guard_fails_the_test_that_asked(tmp_path, workers):
    """In a nested run with the plugin (`-p browser_hosts`), alone and under xdist: the test whose context asked a
    host off the list fails at its teardown naming the host and its URL cut to the path (no query); a test's own
    failure stays beside the guard's; one test's two contexts are both named; a page an earlier test left open that
    asks later fails the test in which it asks, naming the test whose page it is; a module's shared context counts
    for the test running, said so; a request made between tests fails the next test; the allowed hosts pass. With
    a context that hands its requests over only at its next call (as Playwright's): the teardown fetches them, also
    when a finalizer raised (its error keeps the guard's message as a note, and the next test is not blamed)."""
    result, kinds, text = _nested(tmp_path, {"test_inner.py": INNER, "test_other.py": OTHER, "conftest.py": BETWEEN},
                                  workers)
    assert kinds == {"test_off_list": ["error"], "test_own_failure_and_guard": ["error", "failure"],
                     "test_allowed": [], "test_two_contexts": ["error"], "test_leaves_a_page_open": [],
                     "test_after_a_page_was_left_open": ["error"], "test_shared_context": ["error"],
                     "test_shared_context_quiet": [], "test_in_the_body": ["error"], "test_queued_request": ["error"],
                     "test_finalizer_raises": ["error"], "test_after_the_finalizer": [],
                     "test_off_list_in_another_module": ["error"]}, result.stdout
    assert "tiles.outside.example.com (first: https://tiles.outside.example.com/a/b/c.png) asked by a page of this " \
           "test" in text["test_off_list"]
    assert "SECRET1" not in result.stdout + result.stderr + (tmp_path / "junit.xml").read_text(encoding="utf-8")
    assert "second.example.net" in text["test_own_failure_and_guard"]
    assert "its own failure" in text["test_own_failure_and_guard"]
    assert "one.example.org" in text["test_two_contexts"] and "two.example.org" in text["test_two_contexts"]
    assert ("late.example.org (first: https://late.example.org/) asked by a page of "
            "test_inner.py::test_leaves_a_page_open, after that test ended") in text["test_after_a_page_was_left_open"]
    assert "shared.example.org" in text["test_shared_context"] and "asked by a shared page" in text["test_shared_context"]
    assert "body.example.org" in text["test_in_the_body"]
    assert "queued.example.org" in text["test_queued_request"]
    assert "its own finalizer failed" in text["test_finalizer_raises"]
    assert "raising.example.org (first: https://raising.example.org/r) asked by a page of this test" in \
        text["test_finalizer_raises"]
    assert "other.example.org" in text["test_off_list_in_another_module"]
    first = text["test_off_list"] + text["test_off_list_in_another_module"]  # the first test of a worker
    assert "between.example.org" in first and "arrived between two tests" in first


# Real pages that ask 127.0.0.2 after their test's last Playwright call: each page waits for /go-<name> on the local
# server (added by a test), then asks, then fetches /done-<name>, which a test waits for without a Playwright call
LIVE = '''
import json
import os
import time

import pytest
from playwright.sync_api import sync_playwright

from http_server import HttpServer
from test_browser_hosts import Outside

ENGINE = os.environ["LIVE_ENGINE"]
PAGE = """<!doctype html><title>p</title><script>
(async () => {
  while (!(await fetch("/go-%(name)s", {cache: "no-store"})).ok) await new Promise(r => setTimeout(r, 20));
  await fetch(%(target)s, {mode: "no-cors", cache: "no-store"}).catch(() => 0);
  await fetch("/done-%(name)s", {cache: "no-store"});
})();
</script>"""


@pytest.fixture(scope="module")
def env():
    server, outside = HttpServer(), Outside()
    with sync_playwright() as p:
        kind = getattr(p, ENGINE)
        browser = kind.launch(channel="msedge", headless=True) if ENGINE == "chromium" else kind.launch()
        yield browser, server, outside
        browser.close()
    server.close()
    outside.close()


@pytest.fixture(scope="module")
def shared_page(env):
    return env[0].new_page()


def open_page(env, page, name):
    browser, server, outside = env
    server.add(f"/p-{name}.html", (PAGE % {"name": name, "target": json.dumps(f"{outside.base}/{name}")}).encode(),
               "text/html")
    page.goto(server.url(f"/p-{name}.html"))


def release(env, name):
    env[1].add(f"/go-{name}", b"go", "text/plain")


def wait_done(env, name):
    end = time.monotonic() + 20
    while not any(r.path == f"/done-{name}" for r in env[1].log):
        assert time.monotonic() < end, "the page never asked"
        time.sleep(0.005)


def test_own_a(env):
    page = env[0].new_context().new_page()  # left open: the module's browser outlives the test
    open_page(env, page, "own")
    release(env, "own")
    wait_done(env, "own")  # asked after this test's last Playwright call


def test_own_b(env):
    env[0].new_context().close()  # a Playwright call: the event of test_own_a's page would be handed over here


def test_shared_a(env, shared_page):
    open_page(env, shared_page, "shared")
    release(env, "shared")
    wait_done(env, "shared")


def test_shared_b(env, shared_page):
    shared_page.evaluate("1")


def test_late_a(env):
    page = env[0].new_context().new_page()
    open_page(env, page, "late")  # its page asks only when test_late_b lets it


def test_late_b(env):
    release(env, "late")
    wait_done(env, "late")


def test_late_c(env):
    env[0].new_context().close()
'''

# The end of a `sync_playwright()` block without a close (Playwright's stop drops the messages it has not read), and
# Playwright running in another thread with a page open while pytest's thread flushes
LIVE2 = '''
import asyncio
import json
import threading
import time

import pytest
from playwright.sync_api import sync_playwright

from http_server import HttpServer
from test_browser_hosts import Outside
from test_live import ENGINE, PAGE


def launch(p):
    kind = getattr(p, ENGINE)
    return kind.launch(channel="msedge", headless=True) if ENGINE == "chromium" else kind.launch()


def test_exit_without_close():
    server, outside = HttpServer(), Outside()
    try:
        with sync_playwright() as p:
            page = launch(p).new_page()
            server.add("/p.html", (PAGE % {"name": "exit", "target": json.dumps(f"{outside.base}/exit")}).encode(),
                       "text/html")
            page.goto(server.url("/p.html"))
            server.add("/go-exit", b"go", "text/plain")
            end = time.monotonic() + 20
            while not any(r.path == "/done-exit" for r in server.log):
                assert time.monotonic() < end, "the page never asked"
                time.sleep(0.005)
            # the block ends without browser.close()
    finally:
        server.close()
        outside.close()


@pytest.fixture(scope="module")
def worker():
    ready, stop = threading.Event(), threading.Event()

    def run():
        with sync_playwright() as p:
            browser = launch(p)
            browser.new_page()
            ready.set()
            stop.wait(60)
            browser.close()

    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    assert ready.wait(60)
    yield
    stop.set()
    thread.join(60)


def test_thread_a(worker):
    pass


def test_thread_b(worker):
    asyncio.run(asyncio.sleep(0))
    with sync_playwright() as p:
        launch(p).close()
'''


@pytest.mark.parametrize("engine", ["chromium", "webkit"])
def test_the_guard_judges_a_real_page_by_when_it_asked(tmp_path, engine):
    """Real pages, real delays (Playwright hands a context's events over only during a later call): a request made
    after the test's last Playwright call is still that test's, with a context of its own and with a module's shared
    page (the next test is not blamed); a request that a page left open makes during a later test fails that later
    test, naming the test whose page it is, and not the test after it. A request made just before a
    `sync_playwright()` block ends without a close still fails its test; Playwright running in another thread with a
    page open does not break the next test's asyncio or sync_playwright()."""
    _playwright_or_skip(engine)
    result, kinds, text = _nested(tmp_path, {"test_live.py": LIVE, "test_live2.py": LIVE2}, "0",
                                  {"LIVE_ENGINE": engine})
    assert kinds == {"test_own_a": ["error"], "test_own_b": [], "test_shared_a": ["error"], "test_shared_b": [],
                     "test_late_a": [], "test_late_b": ["error"], "test_late_c": [],
                     "test_exit_without_close": ["error"], "test_thread_a": [], "test_thread_b": []}, \
        result.stdout + result.stderr
    assert "127.0.0.2" in text["test_own_a"] and "asked by a page of this test" in text["test_own_a"]
    assert "asked by a shared page" in text["test_shared_a"]
    assert "asked by a page of test_live.py::test_late_a, after that test ended" in text["test_late_b"]
    assert "127.0.0.2" in text["test_exit_without_close"] and "asked by a page of this test" in \
        text["test_exit_without_close"]


# --- Windows' "no buffer space": the socket snapshot of a failed request --------------------------------------------

# Stand-in contexts whose requests fail as Playwright's would (a request with `failure` and `resource_type`), now or
# at the context's next call (cookies(), as the sync API hands events over); SNAPSHOT=stand-in replaces the real
# snapshot by a counted text (every system), SNAPSHOT=real keeps it (Windows)
SNAPSHOTS = '''
import itertools
import os

import pytest

import browser_hosts

socket_snapshot = browser_hosts._socket_snapshot()
if os.environ["SNAPSHOT"] == "stand-in":
    socket_snapshot.WINDOWS = True
    _taken = itertools.count(1)
    socket_snapshot.take = lambda why: f"STAND-IN SNAPSHOT {next(_taken)}: {why}"
NO_BUFFER_SPACE = "net::ERR_NO_BUFFER_SPACE"


class Context:
    browser = None

    def __init__(self):
        self.listeners, self.queue = {}, []

    def on(self, event, listener):
        self.listeners.setdefault(event, []).append(listener)

    def cookies(self):
        queue, self.queue = self.queue, []
        for failure, kind in queue:
            self.fail(failure, kind)
        return []

    def fail(self, failure, kind="script"):
        for listener in self.listeners.get("requestfailed", []):
            listener(type("Request", (), {"url": "http://127.0.0.1:9/app.js", "failure": failure,
                                          "resource_type": kind})())


def made():
    context = Context()
    browser_hosts.watch(context)
    return context


@pytest.fixture(scope="module")
def shared():
    return made()


@pytest.fixture
def broken():
    made().fail(NO_BUFFER_SPACE, "document")
    raise RuntimeError("the page never loaded")


def test_misses_its_script():
    page = made()
    page.fail(NO_BUFFER_SPACE)
    page.fail(NO_BUFFER_SPACE, "fetch")
    assert False, "the view never drew"


def test_other_failure_takes_none():
    made().fail("net::ERR_NAME_NOT_RESOLVED", "image")
    assert False, "its own failure"


def test_passes_with_one():
    made().fail(NO_BUFFER_SPACE)


def test_handed_over_at_the_report():
    page = made()
    page.queue.append((NO_BUFFER_SPACE, "script"))
    assert False, "failed before its next Playwright call"


def test_shared_page(shared):
    shared.fail(NO_BUFFER_SPACE, "fetch")
    assert False, "the answer never came"


def test_fails_at_setup(broken):
    pass


class Gone(Context):
    def cookies(self):
        raise RuntimeError("Target page, context or browser has been closed")


def test_gone_at_the_report():
    page = Gone()
    browser_hosts.watch(page)
    page.queue.append((NO_BUFFER_SPACE, "script"))
    assert False, "the browser was gone"


def test_last_passes():
    pass
'''

FAILURE_HEADER = re.compile(r"^_{2,} (?:ERROR at \w+ of )?(test_\w+) _{2,}$")


def _sections(stdout: str) -> dict:
    """{test name: the text of its failure or error section} of a run's output."""
    found, name = {}, None
    for line in stdout.splitlines():
        header = FAILURE_HEADER.match(line)
        if header:
            name = header.group(1)
            found[name] = ""
        elif line.startswith("==="):  # ERRORS, FAILURES, the summaries
            name = None
        elif name:
            found[name] += line + "\n"
    return found


@pytest.mark.parametrize("workers, snapshot", [("0", "stand-in"), ("2", "stand-in"), ("0", "real")])
def test_a_failed_request_s_snapshot_comes_with_the_failure(tmp_path, workers, snapshot):
    """In a nested run (`-p browser_hosts -rfE`, alone and under xdist): a context's request that fails with
    net::ERR_NO_BUFFER_SPACE gives its test's failure a section holding a snapshot of the PC's sockets, once (the test's
    second such failure takes none), also when the event is handed over only by the fetch before the report (a test
    that failed before its next Playwright call), for a module's shared context and for a fixture that fails at the
    setup. Every test fails or passes as it would have: its own error is the failure; another failure text takes
    none; a test that passes shows nothing; a context whose browser is gone when the report fetches its events (the
    usual state after a crash) leaves the test's failure as it is, without a snapshot and without an internal error.
    With the real snapshot (Windows only) each section is its text, counts only, no address."""
    if snapshot == "real" and os.name != "nt":
        pytest.skip("the snapshot is Windows'")
    kinds, tally, seen = _snapshots_run(tmp_path, workers, snapshot)
    assert kinds == {"test_misses_its_script": ["failure"], "test_other_failure_takes_none": ["failure"],
                     "test_passes_with_one": [], "test_handed_over_at_the_report": ["failure"],
                     "test_shared_page": ["failure"], "test_fails_at_setup": ["error"],
                     "test_gone_at_the_report": ["failure"], "test_last_passes": []}, tally
    with_one = ("test_misses_its_script", "test_handed_over_at_the_report", "test_shared_page", "test_fails_at_setup")
    expected = {"internal errors": 0, "the view's failure": True, "the setup's error": True,
                "the gone browser's failure": True,
                "snapshots by test": {"test_misses_its_script": 1, "test_other_failure_takes_none": 0,
                                      "test_handed_over_at_the_report": 1, "test_shared_page": 1,
                                      "test_fails_at_setup": 1, "test_gone_at_the_report": 0},
                "snapshots in all": 4, "a script's why": True, "a document's why": True,
                "under the section's heading": dict.fromkeys(with_one, True)}
    if snapshot == "real":
        expected.update(counted=dict.fromkeys(with_one, True), addresses=dict.fromkeys(with_one, 0))
    assert seen == expected


def _snapshots_run(tmp_path, workers: str, snapshot: str) -> tuple:
    """test_a_failed_request_s_snapshot_comes_with_the_failure's nested run: its outcomes by test, its tally (`_tally`)
    and what the test asserts on. The run's output and its sections stay in this frame (the environment in
    `_nested`'s), so a failure of the test's asserts (with `-l`, every local of the test's frame) shows none of them."""
    result, kinds, text = _nested(tmp_path, {"test_snapshots.py": SNAPSHOTS}, workers, {"SNAPSHOT": snapshot})
    sections = _sections(result.stdout)
    marker = "STAND-IN SNAPSHOT " if snapshot == "stand-in" else "socket snapshot at "
    snaps = {name: section.partition("- socket snapshot (Windows' no buffer space, WSAENOBUFS) -")[2]
             for name, section in sections.items() if marker in section}
    # counts and yes/no only: the run's output holds paths (the tracebacks into tests/), the real snapshot this PC's
    seen = {"internal errors": (result.stdout + result.stderr).count("INTERNALERROR"),
            "the view's failure": "the view never drew" in text.get("test_misses_its_script", ""),
            "the setup's error": "the page never loaded" in text.get("test_fails_at_setup", ""),
            "the gone browser's failure": "the browser was gone" in text.get("test_gone_at_the_report", ""),
            "snapshots by test": {name: section.count(marker) for name, section in sections.items()},
            "snapshots in all": result.stdout.count(marker),
            "a script's why": "ERR_NO_BUFFER_SPACE on a request of a page, a script" in sections.get(
                "test_misses_its_script", ""),
            "a document's why": "ERR_NO_BUFFER_SPACE on a request of a page, a document" in sections.get(
                "test_fails_at_setup", ""),
            "under the section's heading": {name: marker in snap for name, snap in snaps.items()}}
    if snapshot == "real":
        seen["counted"] = {name: "\n  TCP by state: " in snap for name, snap in snaps.items()}
        seen["addresses"] = {name: len(re.findall(r"\d+\.\d+\.\d+\.\d+|::", snap)) for name, snap in snaps.items()}
    return kinds, _tally(result), seen


# A page's request that fails with "no buffer space" during its test's teardown: the event comes at the guard's
# teardown flush, after pytest removed PYTEST_CURRENT_TEST; the fixture's page also asks an outside host then, so the
# guard fails the teardown and its report is printed. The stand-in snapshot names the key once() took.
TEARDOWN_KEY = '''
import itertools

import pytest

import browser_hosts

socket_snapshot = browser_hosts._socket_snapshot()
socket_snapshot.WINDOWS = True
_taken = itertools.count(1)
socket_snapshot.take = lambda why: f"STAND-IN SNAPSHOT {next(_taken)} key={socket_snapshot._last}"
NO_BUFFER_SPACE = "net::ERR_NO_BUFFER_SPACE"


class Request:
    def __init__(self, url, failure=None):
        self.url, self.failure, self.resource_type = url, failure, "fetch"


class Context:
    browser = None

    def __init__(self):
        self.listeners, self.queue = {}, []

    def on(self, event, listener):
        self.listeners.setdefault(event, []).append(listener)

    def cookies(self):
        queue, self.queue = self.queue, []
        for event, value in queue:
            for listener in self.listeners.get(event, []):
                listener(value)
        return []

    def fail_now(self, url):
        for listener in self.listeners.get("requestfailed", []):
            listener(Request(url, NO_BUFFER_SPACE))


@pytest.fixture
def page():
    context = Context()
    browser_hosts.watch(context)
    yield context
    context.queue.append(("request", Request("https://outside.example.org/x")))
    context.queue.append(("requestfailed", Request("http://127.0.0.1:9/late.js", NO_BUFFER_SPACE)))


def test_a_call_and_teardown(page):
    page.fail_now("http://127.0.0.1:9/a.js")
    assert False, "the view never drew"


def test_b_teardown_only(page):
    pass
'''

BLOCK_HEADER = re.compile(r"^_{2,} (?:ERROR at (setup|teardown) of )?(test_\w+) _{2,}$")
# TEARDOWN_KEY's blocks, as `_blocks` keys them: (phase, test name)
A_CALL, A_DOWN, B_DOWN = (("call", "test_a_call_and_teardown"), ("teardown", "test_a_call_and_teardown"),
                          ("teardown", "test_b_teardown_only"))


def _blocks(stdout: str) -> dict:
    """{(phase, test name): text} of a run's ERRORS and FAILURES blocks (the phase "call" for a failure)."""
    found, key = {}, None
    for line in stdout.splitlines():
        header = BLOCK_HEADER.match(line)
        if header:
            key = (header.group(1) or "call", header.group(2))
            found[key] = ""
        elif line.startswith("==="):
            key = None
        elif key:
            found[key] += line + "\n"
    return found


@pytest.mark.parametrize("workers", ["0", "2"])
def test_a_snapshot_at_the_teardown_is_its_test_s_own(tmp_path, workers):
    """A failed request handed over by the guard's teardown flush, when pytest has already removed
    PYTEST_CURRENT_TEST, is keyed by its own test (browser_hosts' `_current`): a test that had its snapshot in its call
    takes no second one at its teardown, and the next test, whose only such failure comes at its teardown, gets its
    own under its teardown's error. Before, both went to one key, None: a second snapshot for the first test, none for
    the next (the code review's probe, finding 3)."""
    kinds, tally, seen = _teardown_run(tmp_path, workers)
    assert kinds == {"test_a_call_and_teardown": ["error", "failure"], "test_b_teardown_only": ["error"]}, tally
    assert seen == {"internal errors": 0, "snapshots by block": {A_CALL: 1, A_DOWN: 0, B_DOWN: 1},
                    "the call's own failure": True, "the guard names the host": True,
                    "the call's snapshot is its test's": True, "the teardown's snapshot is its test's": True,
                    "snapshots in all": 2}


def _teardown_run(tmp_path, workers: str) -> tuple:
    """test_a_snapshot_at_the_teardown_is_its_test_s_own's nested run: its outcomes by test, its tally (`_tally`) and
    what the test asserts on. The run's output and its blocks stay in this frame (the environment in `_nested`'s), so a
    failure of the test's asserts (with `-l`, every local of the test's frame) shows none of them."""
    result, kinds, _ = _nested(tmp_path, {"test_teardown_key.py": TEARDOWN_KEY}, workers)
    blocks = _blocks(result.stdout)
    # counts and yes/no only: the run's output holds paths (the tracebacks into tests/)
    seen = {"internal errors": (result.stdout + result.stderr).count("INTERNALERROR"),
            "snapshots by block": {key: block.count("STAND-IN SNAPSHOT") for key, block in blocks.items()},
            "the call's own failure": "the view never drew" in blocks.get(A_CALL, ""),
            "the guard names the host": "outside.example.org" in blocks.get(B_DOWN, ""),
            "the call's snapshot is its test's": "STAND-IN SNAPSHOT 1 key=test_teardown_key.py::"
                                                 "test_a_call_and_teardown" in blocks.get(A_CALL, ""),
            "the teardown's snapshot is its test's": "STAND-IN SNAPSHOT 2 key=test_teardown_key.py::"
                                                     "test_b_teardown_only" in blocks.get(B_DOWN, ""),
            "snapshots in all": result.stdout.count("STAND-IN SNAPSHOT")}
    return kinds, _tally(result), seen


def test_a_real_failed_request_reaches_the_snapshot(page_server, monkeypatch):
    """A real page's failed requests reach the listener (Chromium's own event, through the launch's wrapper and the
    context's listener). Playwright's abort codes give no ERR_NO_BUFFER_SPACE, so the page's two scripts are aborted
    as refused (`route.abort("connectionrefused")`: net::ERR_CONNECTION_REFUSED) and the listener looks for that text
    here (NO_BUFFER_SPACE set to it): one snapshot (a stand-in) is kept for the test's report, the second failure takes
    none."""
    _playwright_or_skip("chromium")
    from playwright.sync_api import sync_playwright
    socket_snapshot = browser_hosts._socket_snapshot()
    taken = []
    monkeypatch.setattr(socket_snapshot, "WINDOWS", True)
    monkeypatch.setattr(socket_snapshot, "_last", socket_snapshot._NOT_YET)
    monkeypatch.setattr(socket_snapshot, "take", lambda why: taken.append(why) or "STAND-IN SNAPSHOT")
    monkeypatch.setattr(browser_hosts, "NO_BUFFER_SPACE", "ERR_CONNECTION_REFUSED")
    page_server.add("/two.html", b'<!doctype html><title>waiting</title><script src="/a.js"></script>'
                                 b'<script src="/b.js"></script>', "text/html")
    failed = []
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="msedge", headless=True)
        try:
            context = browser.new_context()
            context.route("**/*.js", lambda route: route.abort("connectionrefused"))
            context.on("requestfailed", lambda request: failed.append(request.failure))
            page = context.new_page()
            page.goto(page_server.url("/two.html"))
            end = time.monotonic() + 20
            while len(failed) < 2:  # each call hands the events over
                assert time.monotonic() < end, len(failed)
                page.evaluate("1")
        finally:
            browser.close()
    assert failed == ["net::ERR_CONNECTION_REFUSED"] * 2
    assert taken == ["Edge's ERR_NO_BUFFER_SPACE on a request of a page, a script"]
    assert browser_hosts._snapshots == ["STAND-IN SNAPSHOT"]
    browser_hosts._snapshots.clear()
