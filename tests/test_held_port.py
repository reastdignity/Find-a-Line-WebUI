"""tools/held_port.py, the servers' port held from its pick to the server's stop (the port race of 2026-12-05), and
the source check that keeps the race out: no file of tests/ or tools/ picks a port by binding port 0 and closing the
socket while the number lives on (`port_picks`), and no file of tests/ binds a number it did not get from its own bind
of port 0 (`number_binds`), but the commented exceptions of NUMBER_BINDS_KEPT. Offline, no browser."""

import ast
import asyncio
import socket
import sys
import threading
import time
import urllib.request
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
TESTS, TOOLS = REPO / "tests", REPO / "tools"
sys.path.insert(0, str(TOOLS))
import held_port  # noqa: E402
from held_port import HeldPort  # noqa: E402


def _app(port_given: int, startup=None, shutdown=None):
    """A plain ASGI app answering the port it was made with; `startup` and `shutdown` (async) run in its lifespan's
    start and end."""
    async def app(scope, receive, send):
        if scope["type"] == "lifespan":
            while True:
                message = await receive()
                if message["type"] == "lifespan.startup":
                    try:
                        if startup is not None:
                            await startup()
                    except Exception as e:  # noqa: BLE001 - the start's failure, as Starlette reports one
                        await send({"type": "lifespan.startup.failed", "message": f"Traceback ...\n{e!r}"})
                        return
                    await send({"type": "lifespan.startup.complete"})
                elif message["type"] == "lifespan.shutdown":
                    if shutdown is not None:
                        await shutdown()
                    await send({"type": "lifespan.shutdown.complete"})
                    return
        elif scope["type"] == "http":
            await send({"type": "http.response.start", "status": 200, "headers": [(b"content-type", b"text/plain")]})
            await send({"type": "http.response.body", "body": str(port_given).encode()})
    return app


def _get(port: int) -> str:
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))  # never through a proxy of the test's
    with opener.open(f"http://127.0.0.1:{port}/", timeout=20) as answer:
        return answer.read().decode()


def _servers() -> list:
    return [t for t in threading.enumerate() if t.name.startswith("uvicorn-")]


def test_the_port_is_known_before_the_app_and_served():
    """The number comes before the app (which is made with it) and is the one the server answers on; at the end the
    thread has ended, the socket is closed and nothing listens on the port."""
    before = _servers()
    with HeldPort() as held:
        assert held.port > 0 and held.host == "127.0.0.1"
        with held.serve(_app(held.port)) as server:
            assert server.started and _get(held.port) == str(held.port)
            thread = held.thread
            assert thread.is_alive()
    assert not thread.is_alive() and held.sock.fileno() == -1 and _servers() == before
    with socket.socket() as probe:
        probe.settimeout(10)
        assert probe.connect_ex(("127.0.0.1", held.port)) != 0


@pytest.mark.parametrize("reuse", [False, True], ids=["plain", "SO_REUSEADDR"])
def test_a_hold_cannot_take_the_port(reuse):
    """Another socket binding the held number between the pick and the start (the race's hold, plainly or with
    SO_REUSEADDR) is refused, and the server starts on the port and answers itself."""
    with HeldPort() as held:
        foreign = socket.socket()
        try:
            if reuse:
                foreign.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            with pytest.raises(OSError):
                foreign.bind(("127.0.0.1", held.port))  # the hold: NUMBER_BINDS_KEPT
        finally:
            foreign.close()
        with held.serve(_app(held.port)):
            assert _get(held.port) == str(held.port)


def test_a_server_that_ends_fails_at_once_with_its_reason():
    """An app whose start fails ends uvicorn's thread (its SystemExit(3)): the start fails at once, long before the
    deadline, naming the thread's end and uvicorn's lines of it; the socket is closed, no thread left."""
    async def broken():
        raise RuntimeError("the database is gone")
    held = HeldPort()
    started = time.monotonic()
    with pytest.raises(RuntimeError) as failed:
        held.start(_app(held.port, broken), wait=60)
    assert time.monotonic() - started < 30
    text = str(failed.value)
    assert text.startswith(f"the server on port {held.port} ended before it started: its thread ended with "
                           "SystemExit(3)"), text
    assert "uvicorn: RuntimeError('the database is gone')" in text and "Application startup failed" in text, text
    assert held.sock.fileno() == -1 and not held.thread.is_alive()


def test_a_server_that_does_not_start_fails_at_the_deadline():
    """An app whose start never ends: the start fails at its deadline with the reason ("its thread still runs"),
    closes the socket and leaves no thread once the start is let go."""
    release = threading.Event()

    async def stuck():
        while not release.is_set():
            await asyncio.sleep(0.02)
    held = HeldPort()
    started = time.monotonic()
    with pytest.raises(RuntimeError) as failed:
        held.start(_app(held.port, stuck), wait=1)
    assert 1 <= time.monotonic() - started < 25  # the deadline, plus the stop's join (the start still blocks it)
    assert str(failed.value) == f"the server on port {held.port} did not start within 1 s: its thread still runs"
    assert held.sock.fileno() == -1
    release.set()
    held.thread.join(20)
    assert not held.thread.is_alive()


def test_a_second_close_does_not_wait_again():
    """close() twice (a test's own stop, then its fixture's, as tests/test_device_page.py does) while the server is
    still shutting down: the first waits its join, the second returns without waiting its own; the thread ends when
    the shutdown does, the socket is closed."""
    release = threading.Event()

    async def slow_stop():
        while not release.is_set():
            await asyncio.sleep(0.02)
    held = HeldPort()
    held.start(_app(held.port, shutdown=slow_stop))
    began = time.monotonic()
    held.close(join=0.5)
    assert time.monotonic() - began >= 0.4 and held.thread.is_alive()
    began = time.monotonic()
    held.close(join=8)
    assert time.monotonic() - began < 4 and held.thread.is_alive()  # not the second join's 8 s
    assert held.sock.fileno() == -1
    release.set()
    held.thread.join(20)
    assert not held.thread.is_alive()


def test_the_port_is_given_back_when_the_app_cannot_be_made():
    """A `with HeldPort()` block that fails before any server: the socket is closed all the same."""
    with pytest.raises(ValueError), HeldPort() as held:
        raise ValueError("no app")
    assert held.sock.fileno() == -1


def test_bound_socket_is_bound_and_not_listening():
    """bound_socket: a port of its own on the host, nothing accepted until a server listens (tools/lan_app.py's
    `serve --port 0`)."""
    sock = held_port.bound_socket("127.0.0.1")
    try:
        host, port = sock.getsockname()[:2]
        assert host == "127.0.0.1" and port > 0
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            assert sock.getsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE) == 1
    finally:
        sock.close()


# ---- the source check -------------------------------------------------------------------------------------------

# Binds of a number not got from the test's own bind of port 0, kept on purpose: (file, function) -> why
NUMBER_BINDS_KEPT = {
    ("test_window_groups.py", "test_a_later_server_on_the_same_port_serves_its_own_file"):
        "the second server must get the first one's port (GDAL's ranges kept under the address); its docstring "
        "accepts the moment between the two binds",
    ("test_held_port.py", "test_a_hold_cannot_take_the_port"): "the race's hold itself, refused by the held port",
    ("http_server.py", "__init__"): "HttpServer's own bind of the port its caller gives (0 by default); the callers "
                                    "are checked",
}


def _parsed(items):
    return [(name, ast.parse(text)) for name, text in items]


def _read(folder: Path):
    """Every .py file of the folder and its subfolders (tests/data's recorders too), named from the repository."""
    return _parsed((path.relative_to(folder.parent).as_posix(), path.read_text(encoding="utf-8"))
                   for path in sorted(folder.rglob("*.py")))


def _scopes(tree):
    """The module and every function, each with its own nodes (not those of the functions inside it)."""
    def own(node):
        for child in ast.iter_child_nodes(node):
            yield child
            if not isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
                yield from own(child)
    yield tree, list(own(tree))
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            yield node, list(own(node))


def _is_zero(node) -> bool:
    return isinstance(node, ast.Constant) and node.value == 0 and not isinstance(node.value, bool)


def _ref(node) -> str:
    """A name or a dotted attribute as written (`s`, `self.sock`), "" for anything else."""
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute) and _ref(node.value):
        return f"{_ref(node.value)}.{node.attr}"
    return ""


def _method(node, name: str) -> str:
    """The object a call `<object>.<name>(...)` is made on (`s`, `self.sock`), else ""."""
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == name:
        return _ref(node.func.value)
    return ""


def port_picks(sources) -> list:
    """(file, line) of every port picked and given up: a socket bound on port 0 whose number (its getsockname()) is
    returned from inside the `with` that closes the socket, or read into a name that is used after that `with` ends
    or after the socket's close(): the number then lives on while the system may give it to another process."""
    found = []
    for name, tree in sources:
        for scope, nodes in _scopes(tree):
            zero = {_method(n, "bind") for n in nodes if _method(n, "bind") and n.args
                    and isinstance(n.args[0], ast.Tuple) and len(n.args[0].elts) >= 2 and _is_zero(n.args[0].elts[1])}
            for sock in zero:
                withs = [w for w in nodes if isinstance(w, (ast.With, ast.AsyncWith))
                         and any(_ref(i.optional_vars) == sock for i in w.items if i.optional_vars is not None)]
                closes = sorted(n.lineno for n in nodes if _method(n, "close") == sock)
                for read in (n for n in nodes if _method(n, "getsockname") == sock):
                    around = [w for w in withs if w.lineno <= read.lineno <= w.end_lineno]
                    names = {t.id for a in nodes if isinstance(a, ast.Assign) and read in ast.walk(a.value)
                             for target in a.targets for t in ast.walk(target) if isinstance(t, ast.Name)}
                    ends = [w.end_lineno for w in around] + [line for line in closes if line > read.lineno][:1]
                    returned = any(isinstance(r, ast.Return) and r.value is not None
                                   and any(w.lineno <= r.lineno <= w.end_lineno for w in around)
                                   and any(x is read or (isinstance(x, ast.Name) and x.id in names)
                                           for x in ast.walk(r.value)) for r in nodes)
                    used_after = any(isinstance(x, ast.Name) and isinstance(x.ctx, ast.Load) and x.id in names
                                     and any(x.lineno > end for end in ends) for x in nodes)
                    if returned or used_after:
                        found.append((name, read.lineno))
    return found


def _bound_ports(call) -> list:
    """The port expressions a call binds: `<socket>.bind((host, port))`, a server made on `(host, port)` (a class or
    function whose name ends in Server/server: HTTPServer, ThreadingHTTPServer, socket.create_server, ...),
    `HttpServer(port)` (tests/http_server.py), `uvicorn.Config(..., port=)`, `uvicorn.run(..., port=)`,
    `metrics.serve(port, ...)`; [] for any other call."""
    func, args = call.func, call.args
    callee = getattr(func, "attr", getattr(func, "id", ""))
    owner = getattr(func.value, "id", "") if isinstance(func, ast.Attribute) else ""
    keyword = [k.value for k in call.keywords if k.arg == "port"]
    pair = bool(args) and isinstance(args[0], ast.Tuple) and len(args[0].elts) == 2
    if pair and (callee == "bind" or callee.lower().endswith("server")):
        return [args[0].elts[1]]
    if callee == "HttpServer" or (owner, callee) == ("metrics", "serve"):
        return args[:1] + keyword
    if owner == "uvicorn" and callee in ("Config", "run"):
        return keyword
    return []


def number_binds(sources) -> list:
    """(file, line, function) of every bind of a port number other than the literal 0 (_bound_ports): a number got
    elsewhere (a pick, an earlier server's) can have been given to another process meanwhile."""
    return [(name, call.lineno, getattr(scope, "name", "")) for name, tree in sources for scope, nodes in _scopes(tree)
            for call in nodes if isinstance(call, ast.Call) and any(not _is_zero(p) for p in _bound_ports(call))]


def _sample(*lines):
    return "\n".join(lines) + "\n"


SAMPLES = {
    "test_picked_and_closed.py": (_sample(
        "import socket, uvicorn", "def test_old():", "    with socket.socket() as s:",
        "        s.bind(('127.0.0.1', 0))", "        port = s.getsockname()[1]",
        "    server = uvicorn.Server(uvicorn.Config(app, host='127.0.0.1', port=port))"), {"picks", "binds"}),
    "test_returned_from_the_with.py": (_sample(
        "import socket", "def free_port() -> int:", "    with socket.socket() as sock:",
        "        sock.bind(('127.0.0.1', 0))", "        return sock.getsockname()[1]"), {"picks"}),
    "test_name_returned_from_the_with.py": (_sample(
        "import socket", "def free_port():", "    with socket.socket() as sock:", "        sock.bind(('', 0))",
        "        port = sock.getsockname()[1]", "        return port"), {"picks"}),
    "test_closed_then_refused.py": (_sample(
        "import socket", "def test_refused():", "    s = socket.socket()", "    s.bind(('127.0.0.1', 0))",
        "    host, port = s.getsockname()", "    s.close()", "    get(f'http://127.0.0.1:{port}/x')"), {"picks"}),
    "test_held_port.py": (_sample(
        "from held_port import HeldPort", "def test_new(data):", "    with HeldPort() as held:",
        "        app = create_app(data, port=held.port)", "        with held.serve(app):",
        "            get(f'http://127.0.0.1:{held.port}/')"), set()),
    "test_held_closed_port.py": (_sample(
        "import socket, pytest", "@pytest.fixture", "def refusing_port():", "    with socket.socket() as holder:",
        "        holder.bind(('127.0.0.1', 0))", "        yield holder.getsockname()[1]",
        "def closed_port():", "    s = socket.socket()", "    s.bind(('127.0.0.1', 0))", "    try:",
        "        yield s.getsockname()[1]", "    finally:", "        s.close()"), set()),
    "test_read_while_open.py": (_sample(
        "import socket", "def test_timeout():", "    listener = socket.socket()", "    listener.bind(('127.0.0.1', 0))",
        "    listener.listen(1)", "    try:", "        get(f'http://127.0.0.1:{listener.getsockname()[1]}/x')",
        "    finally:", "        listener.close()", "def refuser():", "    server = socket.socket()",
        "    server.bind(('127.0.0.1', 0))", "    server.listen(128)",
        "    return f'http://127.0.0.1:{server.getsockname()[1]}'"), set()),
    "test_server_objects.py": (_sample(
        "import http.server", "from http_server import HttpServer", "def test_servers():",
        "    server = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Handler)", "    port = server.server_port",
        "    other = HttpServer(port=0)", "    third = HttpServer()", "    metrics.serve(0, '127.0.0.1', data)",
        "    server.server_close()", "    get(f'http://127.0.0.1:{port}/')"), set()),
    "test_rebinds_a_number.py": (_sample(
        "from http_server import HttpServer", "def test_again():", "    port = 0", "    for _ in range(2):",
        "        server = HttpServer(port)", "        port = server.httpd.server_address[1]", "        server.close()"),
        {"binds"}),
    "test_binds_a_number.py": (_sample(
        "import socket, http.server, uvicorn", "def test_numbers(port):", "    s = socket.socket()",
        "    s.bind(('127.0.0.1', port))", "    http.server.HTTPServer(('127.0.0.1', port), Handler)",
        "    uvicorn.run(app, port=port)", "    metrics.serve(port, '127.0.0.1', data)"), {"binds"}),
    "test_other_ports.py": (_sample(
        "def test_not_binds(port):", "    view_main(['--port', str(port)])", "    make_app(data, port, [], build)",
        "    Config(app, port=port)", "    ui_shots.serve(data)", "    create_app(data, port=port)"), set()),
}


@pytest.mark.parametrize("sample", sorted(SAMPLES))
def test_the_source_check_on_samples(sample):
    """The checks flag the old patterns and only them: a port picked and given up (returned from its `with`, used
    after it, after a close()), a bind of a remembered number; not the held port, a held closed port, a number read
    while its socket is open, a server object binding port 0, a port that is only passed on."""
    text, flagged_by = SAMPLES[sample]
    sources = _parsed([(sample, text)])
    says = {"picks": bool(port_picks(sources)), "binds": bool(number_binds(sources))}
    assert {check for check, flags in says.items() if flags} == flagged_by


def test_no_port_is_picked_and_given_up():
    """No file of tests/ or tools/ picks a port and closes its socket while the number lives on (tools/held_port.py
    keeps it), and no file of tests/ binds a number but NUMBER_BINDS_KEPT's: each named by file and line."""
    tests, tools = _read(TESTS), _read(TOOLS)
    assert port_picks(tests + tools) == []
    kept = {(f"tests/{file}", function) for file, function in NUMBER_BINDS_KEPT}
    binds = number_binds(tests)
    assert [(file, line) for file, line, function in binds if (file, function) not in kept] == []
    assert {(file, function) for file, _, function in binds} == kept  # an exception no longer needed goes
