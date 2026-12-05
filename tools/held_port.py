"""A free port held from its pick to the server's stop, for the servers the tests and the tools start in their own
process (uvicorn in a thread). A port picked by binding port 0 and closing the socket again could be taken by another
process before the server bound the number (another xdist worker's server, another session's suite under the test
lock: seen in tests/test_rename_home_page.py on 2026-12-05), and four of the helpers then waited for a start that never
came, with no end.

`HeldPort()` binds a TCP socket on 127.0.0.1 port 0 and keeps it (`bound_socket`): `port` is known before the app is
made (the app needs the number: `web.create_app(port=...)`'s local origins, a public site's `public_url`), and the
system gives the number to nobody else meanwhile (on Windows SO_EXCLUSIVEADDRUSE: not even a bind with SO_REUSEADDR
takes it). `serve(app, **config)` (a context) or `start`/`close` run uvicorn on that very socket in a thread
(`uvicorn.Server.run(sockets=[sock])`: uvicorn serves a socket made beforehand, on every system;
`uvicorn.Config`'s keywords pass through, `ssl_certfile` for HTTPS) and wait for the start at most `wait` seconds: a
server whose thread ends first, or that has not started by then, fails at once with what happened (how the thread
ended, uvicorn's error lines of that thread, or the deadline). `close` asks the server to end and waits `join` seconds
for its thread, once (a second close does not wait again); uvicorn's shutdown closes the listening socket first, then waits for open connections (an event
stream) and the app's lifespan (the worker's stop), so a thread still waiting there is left to finish, as before
(`force_exit` would skip the lifespan's end and leave the app's worker running). The socket is closed in every path:
by uvicorn's shutdown, `close` and the end of a `with HeldPort()` block, also when the app could not be made.

A bound socket is not listening until the server starts: a connection meanwhile is refused (Windows retries for
about 2 s first). `bound_socket(host)` alone serves a tool that runs uvicorn in its main thread
(tools/lan_app.py `serve --port 0`). Tests import this module from tools/, as they import today_page and start_view;
no tool imports from tests/ (tests/test_held_port.py)."""

import logging
import socket
import threading
import time
from contextlib import contextmanager

WAIT = 30.0  # s: the start's deadline, unless the caller gives its own (most servers of the tests had 30 s before)
JOIN = 10.0  # s: how long stop waits for the server's thread (the tests' join of before)


def bound_socket(host: str = "127.0.0.1") -> socket.socket:
    """A TCP socket bound on `host` port 0 (a free port the system picks), not listening; the caller closes it."""
    sock = socket.socket(socket.AF_INET6 if ":" in host else socket.AF_INET, socket.SOCK_STREAM)
    try:
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):  # Windows: no second bind of the port, SO_REUSEADDR or not
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        sock.bind((host, 0))
    except BaseException:
        sock.close()
        raise
    return sock


class _ThreadLines(logging.Handler):
    """The log records of one thread, for the reason of a start that failed (uvicorn's "Application startup failed",
    the app's error), each as its last line (a traceback's is the exception)."""

    def __init__(self, thread: threading.Thread):
        super().__init__()
        self.thread, self.lines = thread, []

    def emit(self, record):
        if record.thread == self.thread.ident:
            text = record.getMessage().strip()
            if record.exc_info and record.exc_info[1] is not None:
                text = f"{text} {record.exc_info[1]!r}"
            self.lines.append(text.splitlines()[-1] if text else text)


class HeldPort:
    """A TCP port of `host` held from now until `close()` (or the end of its `with` block); `port` is its number."""

    def __init__(self, host: str = "127.0.0.1"):
        self.sock = bound_socket(host)
        self.host, self.port = self.sock.getsockname()[:2]
        self.server = self.thread = None
        self._ended = None  # how the server's thread ended: an exception, None while it runs or ended plainly
        self._closed = False

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def start(self, app, wait: float = WAIT, **config):
        """uvicorn serving `app` on the held socket in a thread, once started (at most `wait` s); the Server.
        RuntimeError naming what happened when it does not start; the port is closed then."""
        import uvicorn
        if self.server is not None:
            raise RuntimeError(f"port {self.port} is served already")
        config.setdefault("log_level", "warning")
        # Config sets up uvicorn's loggers (a handler added before would be dropped): the lines' handler after it
        server = uvicorn.Server(uvicorn.Config(app, host=self.host, port=self.port, **config))

        def run():
            try:
                server.run(sockets=[self.sock])
            except BaseException as error:  # SystemExit(3): uvicorn's start failed (the app's lifespan said so)
                self._ended = error
                if not isinstance(error, SystemExit) and not server.should_exit:
                    raise  # reported as any thread's error is (pytest's warning); not one after our stop

        self.server, self.thread = server, threading.Thread(target=run, daemon=True, name=f"uvicorn-{self.port}")
        lines = _ThreadLines(self.thread)
        log = logging.getLogger("uvicorn.error")
        log.addHandler(lines)
        try:
            self.thread.start()
            deadline = time.monotonic() + wait
            while not server.started:
                if not self.thread.is_alive() and not server.started:
                    raise RuntimeError(f"the server on port {self.port} ended before it started: "
                                       + self._why(lines.lines))
                if time.monotonic() >= deadline:
                    raise RuntimeError(f"the server on port {self.port} did not start within {wait:g} s: "
                                       + self._why(lines.lines))
                time.sleep(0.02)
        except BaseException:
            self.close()
            raise
        finally:
            log.removeHandler(lines)
        return server

    def _why(self, lines) -> str:
        ended = self._ended
        how = ("its thread still runs" if self.thread.is_alive() else
               f"its thread ended with {ended!r}" if ended is not None else "its thread ended")
        return how + "".join(f"; uvicorn: {line}" for line in lines)

    def close(self, join: float = JOIN):
        """The server (if one was started) asked to end and its thread awaited at most `join` s (see the module's
        docstring); the socket closed, the port given back. A second close (a test's own, then its fixture's) does not
        wait for the thread again."""
        if self.server is not None and not self._closed:
            self.server.should_exit = True
            self.thread.join(join)
        self._closed = True
        self.sock.close()

    @contextmanager
    def serve(self, app, wait: float = WAIT, join: float = JOIN, **config):
        """`start`, then `close` at the end of the block; yields the Server."""
        server = self.start(app, wait, **config)
        try:
            yield server
        finally:
            self.close(join)
