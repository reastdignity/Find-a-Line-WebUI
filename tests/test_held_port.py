"""tools/held_port.py, the servers' port held from its pick to the server's stop (the port race of 2026-12-05).
Offline, no browser."""

import asyncio
import os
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


def _app(port_given: int, startup=None):
    """A plain ASGI app answering the port it was made with; `startup` (async) runs in its lifespan's start."""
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
                foreign.bind(("127.0.0.1", held.port))  # the hold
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

