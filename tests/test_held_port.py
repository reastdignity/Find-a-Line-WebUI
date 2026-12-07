"""tools/held_port.py, the servers' port held from its pick to the server's stop (the port race of 2026-12-05), its
reader of a child process's lines (ChildLines), and the source check that keeps the race out: no file of tests/ or
tools/ picks a port by binding port 0 and giving the socket or server up while the number lives on (`port_picks`),
and none binds a number it did not get from its own bind of port 0 (`number_binds`), but the commented exceptions of
NUMBER_BINDS_KEPT. A start or a port's bind that meets Windows' "no buffer space" (WSAENOBUFS, forced) fails as before
and carries a snapshot of the PC's sockets as its error's note, once per test (tools/socket_snapshot.py; its own tests:
tests/test_socket_snapshot.py). Offline, no browser.

What a failure prints of the snapshot's tests: of a real snapshot and of a nested run's output, their asserts hold
counts and yes/no only, and the nested run's environment and output stay in a helper's frame (`_inner_log`), out of
what `-l` shows of the test's own. `-l` does show them when the failure is raised inside the helper (the nested run's
timeout or crash), the environment then without secret-named variables (`nested_env`, also the nested runs' of
tests/test_browser_hosts.py); also a start's note (the snapshot, printed with a real failure anyway) when a check
inside the start test's loop fails, the path of tools/ through the module the start test imports, and `tmp_path`,
which pytest prints in any failure (under the user's temp folder unless `--basetemp` says otherwise)."""

import ast
import asyncio
import gc
import os
import re
import socket
import subprocess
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

# A variable whose name holds one of these (any case) is never passed to a nested pytest run (`nested_env`)
SECRET_NAME = re.compile(r"KEY|TOKEN|SECRET|PASSW", re.IGNORECASE)


def nested_env(*drop: str) -> dict:
    """This process's environment for a nested pytest run, without the variables named in `drop` and without any whose
    name looks like a secret's (`SECRET_NAME`): no nested run needs one, and a failure raised while a nested run is
    made or read (its timeout, a report it did not write) prints the environment with `-l`, as `subprocess.run`'s
    `env` and as its caller's local. Also tests/test_browser_hosts.py's `_nested`."""
    return {k: v for k, v in os.environ.items() if k not in drop and not SECRET_NAME.search(k)}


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


def _listening(port: int) -> list:
    """This process's TCP sockets listening on `port` (asked of the system: a probe connecting to the number could
    reach another process that bound it after it was given back)."""
    import psutil
    return [c for c in psutil.Process().net_connections(kind="tcp")
            if c.status == psutil.CONN_LISTEN and c.laddr and c.laddr.port == port]


def test_the_port_is_known_before_the_app_and_served():
    """The number comes before the app (which is made with it) and is the one the server answers on; at the end its
    thread has ended, the socket is closed and nothing of this process listens on the port. Only this server's own
    thread is looked at: another test's server ending meanwhile changes nothing here."""
    with HeldPort() as held:
        assert held.port > 0 and held.host == "127.0.0.1"
        with held.serve(_app(held.port)) as server:
            assert server.started and _get(held.port) == str(held.port)
            thread = held.thread
            assert thread.is_alive() and thread in _servers() and _listening(held.port)
    assert not thread.is_alive() and thread not in _servers() and held.sock.fileno() == -1
    assert _listening(held.port) == []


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
    """An app whose start fails ends uvicorn's thread (its SystemExit(3), uvicorn's own exit, not raised again): the
    start fails at once, long before the deadline, naming the thread's end and uvicorn's lines of it; the socket is
    closed (uvicorn leaves a given socket open when the start fails), no thread left. (No listening check here: the
    server never listened, and the system lists no socket that is bound but not listening, closed or not.)"""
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
    assert not getattr(failed.value, "__notes__", None)  # not Windows' "no buffer space": no socket snapshot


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


def test_a_server_thread_that_fails_is_named_and_raised(tmp_path, monkeypatch):
    """A server whose thread fails with an error of its own, not uvicorn's exit (a certificate file that is not there:
    uvicorn's config load raises in the thread before any listener): the start fails at once, naming that error; the
    thread raises it again (threading.excepthook gets it, as pytest's report of a thread's error does); the socket is
    closed, no thread left."""
    raised = []
    monkeypatch.setattr(threading, "excepthook", lambda args: raised.append(args.exc_value))
    missing = str(tmp_path / "no-certificate.pem")
    held = HeldPort()
    started = time.monotonic()
    with pytest.raises(RuntimeError) as failed:
        held.start(_app(held.port), wait=60, ssl_certfile=missing, ssl_keyfile=missing)
    assert time.monotonic() - started < 30
    text = str(failed.value)
    assert text.startswith(f"the server on port {held.port} ended before it started: its thread ended with "
                           "FileNotFoundError("), text
    assert [type(e) for e in raised] == [FileNotFoundError], raised
    assert held.sock.fileno() == -1 and not held.thread.is_alive()
    assert not getattr(failed.value, "__notes__", None)


def _no_buffer_space_in_servers(monkeypatch):
    """socket.socketpair fails with Windows' "no buffer space" (WSAENOBUFS, 10055) in a server's thread (`uvicorn-`)
    only: asyncio's self-pipe there, as at run 15 of 2026-12-06 (local/flaky-tests-2026-12-04/V); every other caller
    gets the real one. The thread raises the error again: threading.excepthook keeps it."""
    real = socket.socketpair

    def socketpair(*args, **kwargs):
        if threading.current_thread().name.startswith("uvicorn-"):
            raise OSError(10055, "no buffer space (forced by the test)", None, 10055)
        return real(*args, **kwargs)
    monkeypatch.setattr(socket, "socketpair", socketpair)
    raised = []
    monkeypatch.setattr(threading, "excepthook", lambda args: raised.append(args.exc_value))
    return raised


def _stand_in_snapshot(monkeypatch):
    """tools/socket_snapshot.py's take() as a stand-in that counts its calls, on every system (the hooks' logic; the
    real snapshot is tests/test_socket_snapshot.py's); its memory of the last test cleared."""
    import socket_snapshot
    taken = []
    monkeypatch.setattr(socket_snapshot, "WINDOWS", True)
    monkeypatch.setattr(socket_snapshot, "_last", socket_snapshot._NOT_YET)
    monkeypatch.setattr(socket_snapshot, "take", lambda why: taken.append(why) or f"STAND-IN SNAPSHOT {len(taken)}")
    return taken


@pytest.mark.filterwarnings("ignore::pytest.PytestUnraisableExceptionWarning")
@pytest.mark.filterwarnings("ignore:coroutine 'Server.serve' was never awaited:RuntimeWarning")
@pytest.mark.parametrize("snapshot", ["stand-in", "real"])
def test_a_start_that_meets_no_buffer_space_carries_a_snapshot(monkeypatch, snapshot):
    """Windows' "no buffer space" at a test server's start (the self-pipe in the server's thread, forced): the start
    fails as before, at once, with the same text (the thread's error named, the socket closed, the error raised in the
    thread), and its error carries one note, a snapshot of the PC's sockets taken at the failure; a second start that
    meets it in the same test carries none (one per test). With the real snapshot (Windows only) the note is its text,
    counts only. The half-made event loop and uvicorn's unawaited coroutine that such a start leaves (as the real
    failure did) are collected here, so their warnings do not land on a later test."""
    if snapshot == "real" and os.name != "nt":
        pytest.skip("the snapshot is Windows'")
    import socket_snapshot
    raised = _no_buffer_space_in_servers(monkeypatch)
    taken = _stand_in_snapshot(monkeypatch) if snapshot == "stand-in" else None
    monkeypatch.setattr(socket_snapshot, "_last", socket_snapshot._NOT_YET)
    notes = []
    for _ in range(2):
        held = HeldPort()
        started = time.monotonic()
        with pytest.raises(RuntimeError) as failed:
            held.start(_app(held.port), wait=60)
        took = time.monotonic() - started
        text = str(failed.value).replace(f"the server on port {held.port} ", "the server on port <port> ", 1)
        notes.append(getattr(failed.value, "__notes__", []))
        failed = None  # `-l` prints the frame's locals: the error's message names the server's port
        assert took < 30
        assert text.startswith("the server on port <port> ended before it started: its thread ended with "
                               "OSError(10055, 'no buffer space (forced by the test)'")
        assert "socket snapshot" not in text and "STAND-IN" not in text  # the error's own text is as it was
        assert held.sock.fileno() == -1 and not held.thread.is_alive()
    assert [type(e) for e in raised] == [OSError, OSError]
    raised.clear()
    held = failed = None  # their tracebacks hold the half-made loops
    gc.collect()
    if taken is not None:
        assert notes == [["STAND-IN SNAPSHOT 1"], []]
        assert taken == ["a test server's start met Windows' WSAENOBUFS, 10055"]
    else:  # the real snapshot: what the asserts show of it, counts only (its privacy: tests/test_socket_snapshot.py)
        note = notes[0][0] if len(notes[0]) == 1 else ""
        seen = (len(notes[0]), len(notes[1]), note.startswith("socket snapshot at "), "\n  TCP by state: " in note)
        notes = note = None  # `-l` prints the frame's locals
        assert seen == (1, 0, True, True)


@pytest.mark.parametrize("ci", ["", "true"], ids=["local", "CI"])
def test_the_snapshot_shows_in_a_failed_run_s_log(tmp_path, ci):
    """In a nested run (`-rfE`): a fixture whose server start meets Windows' "no buffer space" (forced) still errors
    the test at its setup with the start's message, and the log shows the snapshot (a stand-in: on every system)
    once under the error, in the ERRORS block; a test whose server starts passes. The short summary's line of the
    error holds it too only on CI (`CI` set, as GitHub Actions does: pytest prints the whole crash message, notes
    included, there), never elsewhere: both are run here whatever the outer run's environment."""
    (tmp_path / "test_inner.py").write_text('''
import socket
import threading

import pytest

import socket_snapshot
from held_port import HeldPort

socket_snapshot.WINDOWS = True
socket_snapshot.take = lambda why: "STAND-IN SNAPSHOT: " + why


async def app(scope, receive, send):
    if scope["type"] == "lifespan":
        while (await receive())["type"] != "lifespan.shutdown":
            await send({"type": "lifespan.startup.complete"})
        await send({"type": "lifespan.shutdown.complete"})


@pytest.fixture
def site(monkeypatch):
    real = socket.socketpair

    def socketpair(*args, **kwargs):
        if threading.current_thread().name.startswith("uvicorn-"):
            raise OSError(10055, "no buffer space (forced)", None, 10055)
        return real(*args, **kwargs)
    monkeypatch.setattr(socket, "socketpair", socketpair)
    monkeypatch.setattr(threading, "excepthook", lambda args: None)
    with HeldPort() as held, held.serve(app):
        yield held.port


def test_served(site):
    pass


def test_starts():
    with HeldPort() as held, held.serve(app):
        pass
''', encoding="utf-8")
    seen = _inner_log(tmp_path, ci)
    assert seen == {"exit code": 1, "1 passed, 1 error": True, "the start's error in its block": True,
                    "snapshots in the block": 1, "the error in the summary": True,
                    "snapshots in the summary": 1 if ci else 0, "snapshots in all": 2 if ci else 1}


def _inner_log(tmp_path, ci: str) -> dict:
    """test_the_snapshot_shows_in_a_failed_run_s_log's nested run of `tmp_path`'s test_inner.py, with `CI` set to `ci`
    or not set: what the test asserts on. The environment (`nested_env`: no secret-named variable) and the run's output
    stay in this frame, so a failure of the test's assert (with `-l`, every local of the test's frame) shows neither."""
    env = nested_env("PYTEST_XDIST_WORKER", "PYTEST_XDIST_WORKER_COUNT", "PYTEST_ADDOPTS", "PYTEST_CURRENT_TEST", "CI",
                     "BUILD_NUMBER")
    env["PYTHONPATH"] = os.pathsep.join([str(TOOLS), str(tmp_path)])
    if ci:
        env["CI"] = ci
    result = subprocess.run([sys.executable, "-m", "pytest", "-p", "no:cacheprovider", "-rfE", "-n", "0",
                             f"--basetemp={tmp_path / 'inner'}", "test_inner.py"], cwd=tmp_path, env=env,
                            capture_output=True, text=True, encoding="utf-8", timeout=300)
    out = result.stdout
    snapshot = "STAND-IN SNAPSHOT: a test server's start met Windows' WSAENOBUFS, 10055"
    block = out.partition("ERROR at setup of test_served")[2].split("\n===", 1)[0]  # up to the next banner
    summary = out.partition("short test summary info")[2]
    # counts and yes/no only: the run's output holds paths (its header, the tracebacks into tools/)
    return {"exit code": result.returncode, "1 passed, 1 error": "1 passed, 1 error" in out,
            "the start's error in its block": "ended before it started: its thread ended with OSError(10055" in block,
            "snapshots in the block": block.count(snapshot),
            "the error in the summary": "ERROR test_inner.py::test_served" in summary,
            "snapshots in the summary": summary.count(snapshot), "snapshots in all": out.count(snapshot)}


def test_a_nested_run_gets_no_secret_named_variable(monkeypatch):
    """nested_env(): a variable whose name holds KEY, TOKEN, SECRET or PASSW, in any case, is left out, as are the
    names given; the others pass as they are (planted names and values)."""
    planted = {"FAL_PLANTED_API_KEY": "v1", "FAL_PLANTED_TOKEN": "v2", "FAL_PLANTED_SECRET": "v3",
               "FAL_PLANTED_PASSWORD": "v4", "FAL_PLANTED_DROPPED": "v5", "FAL_PLANTED_KEPT": "v6"}
    for name, value in planted.items():
        monkeypatch.setenv(name, value)
    env = nested_env("FAL_PLANTED_DROPPED")
    assert {name: env.get(name) for name in planted} == {**dict.fromkeys(planted), "FAL_PLANTED_KEPT": "v6"}
    assert env.get("PATH") == os.environ.get("PATH")
    assert [bool(SECRET_NAME.search(name)) for name in ("api_key", "Access_Token", "client_secret", "passwd", "PATH",
                                                         "HOME")] == [True, True, True, True, False, False]


def test_a_child_whose_lines_name_no_buffer_space_carries_a_snapshot(monkeypatch):
    """ChildLines: a child server that prints Windows' "no buffer space" (its traceback's last line) and ends fails the
    wait as before, with the snapshot as the error's note; a child that ends otherwise carries none."""
    taken = _stand_in_snapshot(monkeypatch)
    for code, note in (("print('OSError: [WinError 10055] An operation on a socket could not be performed', "
                        "flush=True); import sys; sys.exit(1)", ["STAND-IN SNAPSHOT 1"]),
                       ("print('OSError: [WinError 10048] address in use', flush=True); import sys; sys.exit(1)", [])):
        lines = held_port.ChildLines(_child(code))
        with pytest.raises(RuntimeError) as failed:
            lines.line(1, wait=60)
        assert str(failed.value).startswith("the process ended with exit code 1 before its line 2; its last lines: "
                                            "['OSError: [WinError 100")
        assert getattr(failed.value, "__notes__", []) == note
        lines.stop()
    assert taken == ["a child server's start met Windows' WSAENOBUFS, 10055"]


def test_a_bind_that_meets_no_buffer_space_carries_a_snapshot(monkeypatch):
    """bound_socket (HeldPort's port; tools/lan_app.py's `--port 0`): a bind refused with Windows' "no buffer space"
    (forced, in this thread only) raises the same OSError, its socket closed, with the snapshot as its note; a bind
    refused otherwise (10048, the address in use) carries none."""
    taken = _stand_in_snapshot(monkeypatch)
    real, here, made = socket.socket.bind, threading.current_thread(), []
    for code, note in ((10048, []), (10055, ["STAND-IN SNAPSHOT 1"])):
        def bind(self, address, code=code):
            if threading.current_thread() is not here:
                return real(self, address)
            made.append(self)
            raise OSError(code, "refused (forced by the test)", None, code)
        monkeypatch.setattr(socket.socket, "bind", bind)
        with pytest.raises(OSError) as failed:
            HeldPort()
        assert failed.value.args[:2] == (code, "refused (forced by the test)")
        assert getattr(failed.value, "__notes__", []) == note
        assert made[-1].fileno() == -1
    assert taken == ["a server's port bind met Windows' WSAENOBUFS, 10055"]


def _child(code: str):
    return subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                            encoding="utf-8")


def test_a_child_that_ends_before_its_line_fails_at_once():
    """ChildLines (the child-process tests' reader): a child that prints and ends before the awaited line fails the
    wait at once, long before its deadline, with its exit code and what it printed; a child already gone is stopped
    without an error and has no descendants."""
    child = _child("print('starting', flush=True); import sys; sys.exit(4)")
    lines = held_port.ChildLines(child)
    for wait in (lambda: lines.wait_for(r"running at http://127\.0\.0\.1:(\d+)/", wait=60),
                 lambda: lines.line(1, wait=60)):
        started = time.monotonic()
        with pytest.raises(RuntimeError) as failed:
            wait()
        assert time.monotonic() - started < 30
        assert "the process ended with exit code 4 before " in str(failed.value), failed.value
        assert "its last lines: ['starting']" in str(failed.value), failed.value
    assert lines.line(0) == "starting"
    assert lines.stop() == [] and child.returncode == 4


def test_a_child_line_is_found_and_the_child_stopped():
    """ChildLines: the awaited line of a child that keeps running is found (the line after it read on), the wait for a
    line it never prints fails at its deadline naming a running child, and stop ends it."""
    child = _child("import time; print('noise', flush=True); print('is running at http://127.0.0.1:5123/', "
                   "flush=True); print('after', flush=True); time.sleep(60)")
    lines = held_port.ChildLines(child)
    try:
        assert lines.wait_for(r"is running at http://127\.0\.0\.1:(\d+)/", wait=60).group(1) == "5123"
        assert lines.line(2, wait=60) == "after"
        with pytest.raises(RuntimeError) as failed:
            lines.wait_for("never printed", wait=0.5)
        assert str(failed.value).startswith("a line matching 'never printed' not printed within 0.5 s, the process "
                                            "still running"), failed.value
    finally:
        lines.stop()
    assert child.poll() is not None


def test_the_descendants_of_a_child_that_ended_are_stopped():
    """ChildLines remembers a child's descendants while it runs: a child that starts a grandchild and ends (an app that
    died after starting its worker) leaves it running, and stop() ends it all the same, through the process object
    seen while the child ran; nothing it returns is left. The grandchild has its own pipes (not the child's output):
    it is up when the child names it."""
    import psutil
    code = ("import subprocess, sys; "
            "g = subprocess.Popen([sys.executable, '-c', 'print(1, flush=True); import time; time.sleep(120)'], "
            "stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL); "
            "g.stdout.readline(); print('grandchild', g.pid, flush=True); sys.stdin.read()")
    child = subprocess.Popen([sys.executable, "-c", code], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                             stderr=subprocess.STDOUT, text=True, encoding="utf-8")
    lines = held_port.ChildLines(child)
    try:
        grandchild = int(lines.wait_for(r"^grandchild (\d+)$", wait=60).group(1))
        child.stdin.close()  # the child ends; its grandchild sleeps on
        assert child.wait(timeout=30) == 0
        stopped = lines.stop()
        assert grandchild in [p.pid for p in stopped], stopped
        assert psutil.wait_procs(stopped, timeout=30)[1] == []
    finally:
        lines.stop()  # again: nothing still running is left, also when an assertion above failed


def test_a_second_close_does_not_wait_again():
    """close() twice (a test's own stop, then its fixture's) while the server is still shutting down: the first waits
    its join, the second returns without waiting its own; the thread ends when the shutdown does, the socket is
    closed."""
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

# Binds of a number not got from the code's own bind of port 0, kept on purpose: (file, function) -> why
NUMBER_BINDS_KEPT = {
    ("tests/test_window_groups.py", "test_a_later_server_on_the_same_port_serves_its_own_file"):
        "the second server must get the first one's port (GDAL's ranges kept under the address); its docstring "
        "accepts the moment between the two binds",
    ("tests/test_held_port.py", "test_a_hold_cannot_take_the_port"): "the race's hold itself, refused by the held port",
    ("tests/http_server.py", "__init__"): "HttpServer's own bind of the port its caller gives (0 by default); the "
                                          "callers are checked",
    ("tools/held_port.py", "start"): "uvicorn's Config is given the held number for its messages only: uvicorn serves "
                                     "the held socket (`sockets=`) and binds nothing",
    ("tools/lan_app.py", "serve"): "the port the user gives (`--port`, default 8443); with `--port 0` the number of "
                                   "the socket it holds, which uvicorn serves (`sockets=`)",
    ("tools/device_page.py", "serve"): "the port the user gives the phone's page (`--port`, default 8443), a number "
                                       "they know; a tool run by hand",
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


def _callee(call) -> str:
    """The name a call calls (`bind`, `create_server`, `TCPServer`), "" for anything else."""
    return getattr(call.func, "attr", getattr(call.func, "id", ""))


def _zero_pair(node) -> bool:
    """An address `(host, 0)`: the literal 0 as its port."""
    return isinstance(node, ast.Tuple) and len(node.elts) >= 2 and _is_zero(node.elts[1])


def _zero_server(node) -> bool:
    """A server made on `(host, 0)`: a call whose name ends in server/Server (socket.create_server,
    socketserver.TCPServer, http.server.HTTPServer, ...) with that address first."""
    return (isinstance(node, ast.Call) and _callee(node).lower().endswith("server") and bool(node.args)
            and _zero_pair(node.args[0]))


def _holders(nodes) -> set:
    """What binds port 0 in a scope, as written (`s`, `self.sock`): a socket's `.bind((host, 0))`, and a server made on
    `(host, 0)` assigned to a name or attribute or taken `as` one by a `with`."""
    held = {_method(n, "bind") for n in nodes if _method(n, "bind") and n.args and _zero_pair(n.args[0])}
    for n in nodes:
        if isinstance(n, ast.Assign) and _zero_server(n.value):
            held.update(_ref(t) for t in n.targets)
        elif isinstance(n, (ast.With, ast.AsyncWith)):
            held.update(_ref(i.optional_vars) for i in n.items
                        if i.optional_vars is not None and _zero_server(i.context_expr))
    return held - {""}


def _reads(nodes, holder: str) -> list:
    """The reads of a holder's number: `<holder>.getsockname()`, `<holder>.server_address`, `<holder>.server_port`."""
    return [n for n in nodes if _method(n, "getsockname") == holder
            or (isinstance(n, ast.Attribute) and isinstance(n.ctx, ast.Load)
                and n.attr in ("server_address", "server_port") and _ref(n.value) == holder)]


def _target_names(target) -> set:
    """The names an assignment's target binds or fills (`port`, `host, port`, an item's container: `ports` of
    `ports[kind]`, `ports[a][b]`); none for an attribute (`self.port`) or an attribute's item (`self.ports[kind]`)."""
    if isinstance(target, ast.Name):
        return {target.id}
    if isinstance(target, (ast.Tuple, ast.List)):
        return set().union(*(_target_names(t) for t in target.elts))
    if isinstance(target, ast.Starred):
        return _target_names(target.value)
    if isinstance(target, ast.Subscript):
        base = target.value
        while isinstance(base, ast.Subscript):
            base = base.value
        return {base.id} if isinstance(base, ast.Name) else set()
    return set()


def port_picks(sources) -> list:
    """(file, line) of every port picked and given up: a number read from what binds port 0 (`_holders`: a socket's
    `getsockname()`, a server's `server_address` or `server_port`) and returned from inside the `with` that closes
    it, or assigned to a name (by `=`, an annotated assignment or `:=`) or an item of one (`ports[kind] = ...`) that
    is loaded after that `with` ends or after the holder's `close()` or `server_close()`, a load inside a lambda or a
    function defined in the scope included: the number then lives on while the system may give it to another
    process. Not covered: a number kept in an attribute or an attribute's item (`self.port`, `self.ports[kind]`),
    wherever it is read, a number read (not only used) inside a lambda or nested function, a pick made by a
    helper of another module. A nested function's own variable of the picked name counts as a use."""
    found = []
    for name, tree in sources:
        for scope, nodes in _scopes(tree):
            inner = list(ast.walk(scope))  # the scope with its nested functions and lambdas: a closure's use counts
            for holder in _holders(nodes):
                withs = [w for w in nodes if isinstance(w, (ast.With, ast.AsyncWith))
                         and any(_ref(i.optional_vars) == holder for i in w.items if i.optional_vars is not None)]
                closes = sorted(n.lineno for n in nodes if holder in (_method(n, "close"), _method(n, "server_close")))
                for read in _reads(nodes, holder):
                    around = [w for w in withs if w.lineno <= read.lineno <= w.end_lineno]
                    names = set()
                    for a in nodes:
                        if isinstance(a, (ast.Assign, ast.AnnAssign, ast.NamedExpr)) and a.value is not None \
                                and read in ast.walk(a.value):
                            for target in (a.targets if isinstance(a, ast.Assign) else [a.target]):
                                names |= _target_names(target)
                    ends = [w.end_lineno for w in around] + [line for line in closes if line > read.lineno][:1]
                    returned = any(isinstance(r, ast.Return) and r.value is not None
                                   and any(w.lineno <= r.lineno <= w.end_lineno for w in around)
                                   and any(x is read or (isinstance(x, ast.Name) and x.id in names)
                                           for x in ast.walk(r.value)) for r in nodes)
                    used_after = any(isinstance(x, ast.Name) and isinstance(x.ctx, ast.Load) and x.id in names
                                     and any(x.lineno > end for end in ends) for x in inner)
                    if returned or used_after:
                        found.append((name, read.lineno))
    return found


def _bound_ports(call) -> list:
    """The port expressions a call binds: `<socket>.bind((host, port))`, a server made on `(host, port)` (a class or
    function whose name ends in Server/server: HTTPServer, ThreadingHTTPServer, socket.create_server, ...),
    `HttpServer(port)` (tests/http_server.py), `uvicorn.Config(..., port=)`, `uvicorn.run(..., port=)`,
    `metrics.serve(port, ...)`; [] for any other call."""
    func, args = call.func, call.args
    callee = _callee(call)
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
        "    get(f'http://127.0.0.1:{port}/')", "    server.server_close()"), set()),
    "test_server_object_closed_then_used.py": (_sample(
        "import http.server", "def test_after():", "    server = http.server.HTTPServer(('127.0.0.1', 0), Handler)",
        "    port = server.server_port", "    server.server_close()", "    start_child(port)"), {"picks"}),
    "test_create_server_picked.py": (_sample(
        "import socket, subprocess, sys", "def test_child():",
        "    with socket.create_server(('127.0.0.1', 0)) as s:", "        port = s.getsockname()[1]",
        "    subprocess.Popen([sys.executable, 'findaline.py', 'web', '--port', str(port)])"), {"picks"}),
    "test_create_server_held.py": (_sample(
        "import socket", "def test_while_open():", "    with socket.create_server(('127.0.0.1', 0)) as s:",
        "        port = s.getsockname()[1]", "        serve_on(s)", "        get(f'http://127.0.0.1:{port}/')"), set()),
    "test_tcpserver_address.py": (_sample(
        "import socketserver", "def test_child():", "    with socketserver.TCPServer(('127.0.0.1', 0), None) as s:",
        "        host, port = s.server_address", "    start_child(port)"), {"picks"}),
    "test_annotated_pick.py": (_sample(
        "import socket", "def free_port() -> int:", "    with socket.socket() as s:", "        s.bind(('127.0.0.1', 0))",
        "        port: int = s.getsockname()[1]", "    return port"), {"picks"}),
    "test_used_in_a_lambda.py": (_sample(
        "import socket, threading", "def test_thread():", "    with socket.socket() as s:",
        "        s.bind(('127.0.0.1', 0))", "        port = s.getsockname()[1]",
        "    threading.Thread(target=lambda: serve(port)).start()"), {"picks"}),
    "test_used_in_a_nested_def.py": (_sample(
        "import socket", "def test_nested():", "    with socket.socket() as s:", "        s.bind(('127.0.0.1', 0))",
        "        port = s.getsockname()[1]", "    def run():", "        serve(port)", "    run()"), {"picks"}),
    "test_item_used_after_the_with.py": (_sample(
        "import socket", "def test_children(kinds):", "    ports = {}", "    for kind in kinds:",
        "        with socket.socket() as s:", "            s.bind(('127.0.0.1', 0))",
        "            ports[kind] = s.getsockname()[1]", "    start_children(ports)"), {"picks"}),
    "test_walrus_pick.py": (_sample(
        "import socket", "def test_child():", "    with socket.socket() as s:", "        s.bind(('127.0.0.1', 0))",
        "        print('port', (port := s.getsockname()[1]))", "    start_child(port)"), {"picks"}),
    "test_items_while_held.py": (_sample(
        "import socket", "def test_children(kinds):", "    socks, ports = [], {}", "    for kind in kinds:",
        "        s = socket.socket()", "        s.bind(('127.0.0.1', 0))", "        socks.append(s)",
        "        ports[kind] = s.getsockname()[1]", "    probe_all(ports)", "    for s in socks:", "        s.close()"),
        set()),
    "test_lambda_inside_the_with.py": (_sample(
        "import socket, threading", "def test_thread():", "    with socket.socket() as s:",
        "        s.bind(('127.0.0.1', 0))", "        port = s.getsockname()[1]",
        "        threading.Thread(target=lambda: probe(port)).start()"), set()),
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
    after it, after a close() or server_close(), through socket.create_server, a server's server_address or
    server_port, an annotated name, a `:=`, an item of a dict, a lambda or nested function after the `with`), a bind
    of a remembered number; not the held port, a held closed port, a number read and used while its socket or server
    is open (a lambda inside the `with`, items while their sockets are kept, too), a server object binding port 0, a
    port that is only passed on."""
    text, flagged_by = SAMPLES[sample]
    sources = _parsed([(sample, text)])
    says = {"picks": bool(port_picks(sources)), "binds": bool(number_binds(sources))}
    assert {check for check, flags in says.items() if flags} == flagged_by


def test_no_port_is_picked_and_given_up():
    """No file of tests/ or tools/ picks a port and closes its socket while the number lives on (tools/held_port.py
    keeps it), and none binds a number but NUMBER_BINDS_KEPT's: each named by file and line."""
    tests, tools = _read(TESTS), _read(TOOLS)
    assert port_picks(tests + tools) == []
    kept = set(NUMBER_BINDS_KEPT)
    binds = number_binds(tests + tools)
    assert [(file, line) for file, line, function in binds if (file, function) not in kept] == []
    assert {(file, function) for file, _, function in binds} == kept  # an exception no longer needed goes
