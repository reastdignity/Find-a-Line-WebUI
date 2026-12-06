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
(tools/lan_app.py `serve --port 0`). A server in a child process binds port 0 itself and prints the number
(`findaline.py web --port 0`): `ChildLines` reads its lines and fails as soon as the child ends without the awaited
one, with its exit code and its last lines, not at the deadline; it remembers the child's descendants while the child
runs, so its stop ends them also after the child's own end. Tests import this module from tools/, as they import
today_page and start_view; held_port.py imports nothing from tests/ (tests/test_held_port.py).

Windows' "no buffer space" (WSAENOBUFS, 10055; docs/known-bugs.md, flaky-tests item 4): a start that fails because
the server's thread ended with it (asyncio's self-pipe, `socket.socketpair()`, is a loopback connection on Windows),
or whose uvicorn lines or child's last lines name it, carries a snapshot of the PC's sockets, counts only, as a note of
its RuntimeError, taken at the failure (tools/socket_snapshot.py, at most one per test; nothing elsewhere than on
Windows); so does the OSError of a held port's own socket or bind (`bound_socket`). The error's own text stays as it
was, and so does the failure: no retry. A note travels with the error: pytest prints it under the error, a JUnit file
holds it in the failure's text, and on CI (`CI` or `BUILD_NUMBER` set) the `-rfE` summary line shows it too (pytest
prints the whole crash message there; elsewhere that line is cut to its first line)."""

import contextlib
import logging
import re
import socket
import threading
import time
from contextlib import contextmanager

WAIT = 30.0  # s: the start's deadline, unless the caller gives its own (most servers of the tests had 30 s before)
JOIN = 10.0  # s: how long stop waits for the server's thread (the tests' join of before)
LINE_WAIT = 120.0  # s: a child's line awaited (the tests' wait for the app's first line before)
LAST_LINES = 20  # a failure names this many of the child's last lines


def bound_socket(host: str = "127.0.0.1") -> socket.socket:
    """A TCP socket bound on `host` port 0 (a free port the system picks), not listening; the caller closes it. A
    socket or bind refused with Windows' "no buffer space" carries a snapshot as its note (no_buffer_space_note)."""
    sock = None
    try:
        sock = socket.socket(socket.AF_INET6 if ":" in host else socket.AF_INET, socket.SOCK_STREAM)
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):  # Windows: no second bind of the port, SO_REUSEADDR or not
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        sock.bind((host, 0))
    except BaseException as error:
        if sock is not None:
            sock.close()
        no_buffer_space_note(error, error, "", "a server's port bind")
        raise
    return sock


def no_buffer_space_note(error: BaseException, cause, text: str, where: str) -> None:
    """When `cause` (an exception) or `text` is Windows' "no buffer space" (WSAENOBUFS, 10055: socket_snapshot.met), a
    snapshot of the PC's sockets (counts only; at most one per test; Windows only) is added to `error` as a note,
    which pytest prints under the error. Never raises; adds nothing when socket_snapshot cannot be imported (this
    module imported in another way than from tools/ on the path)."""
    try:
        import socket_snapshot  # tools/, beside this module
    except ImportError:
        return
    try:
        if socket_snapshot.met(cause, text):
            note = socket_snapshot.once(f"{where} met Windows' WSAENOBUFS, 10055")
            if note:
                error.add_note(note)
    except Exception as failed:  # noqa: BLE001 - the error stays the start's own
        error.add_note(f"{socket_snapshot.HEADER}: not taken ({type(failed).__name__})")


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
                    raise self._failed("ended before it started", lines.lines)
                if time.monotonic() >= deadline:
                    raise self._failed(f"did not start within {wait:g} s", lines.lines)
                time.sleep(0.02)
        except BaseException:
            self.close()
            raise
        finally:
            log.removeHandler(lines)
        return server

    def _failed(self, what: str, lines) -> RuntimeError:
        """The start's error: what happened and why (`_why`), with a snapshot of the PC's sockets as its note when the
        thread ended with Windows' "no buffer space" or uvicorn's lines name it (`no_buffer_space_note`)."""
        error = RuntimeError(f"the server on port {self.port} {what}: " + self._why(lines))
        no_buffer_space_note(error, self._ended, " ".join(lines), "a test server's start")
        return error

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


class ChildLines:
    """The lines a child process prints (a `subprocess.Popen` with `stdout=PIPE` in text mode; stderr merged into it
    shows a failed start's traceback), read to the end in a thread of their own (a full pipe would stop the child).
    `line(i)` and `wait_for(pattern)` wait for a line and fail with RuntimeError as soon as the child has ended without
    it (its exit code and its last lines) or at the deadline (the child still running). `lines` holds every line read
    so far, without its line break. `stop()` ends the child and its descendants, skipping a process already gone.

    The descendants are remembered while the child runs (at each line read, before the line is seen; at each poll of
    a wait; at the stop), as psutil.Process objects, which know their start time: a child that has ended (an app that
    died after starting its worker) leaves its descendants to the stop all the same. Only a descendant the child
    started after the last look and before its own end is not found."""

    def __init__(self, process):
        import psutil
        self.process, self.lines = process, []
        self._changed = threading.Condition()
        self._watching, self._seen = threading.Lock(), set()  # the descendants seen while the child ran
        self._root = None
        if process.poll() is None:  # running, so its number is still its own (a Windows handle, an unreaped zombie)
            with contextlib.suppress(psutil.NoSuchProcess):
                self._root = psutil.Process(process.pid)
        self._reader = threading.Thread(target=self._read, daemon=True, name=f"lines-{process.pid}")
        self._reader.start()

    def _read(self):
        for text in self.process.stdout:
            self._watch()  # before the line is seen: a waiter that has the line has its descendants too
            with self._changed:
                self.lines.append(text.rstrip("\r\n"))
                self._changed.notify_all()

    def _watch(self):
        """The child's descendants added to those seen, while the child runs: its psutil.Process, made at the start,
        compares the start time (`is_running`), so a number another process got after the child's end is not
        looked at."""
        import psutil
        if self._root is None:
            return
        with self._watching:
            try:
                if self._root.is_running():
                    self._seen.update(self._root.children(recursive=True))
            except (psutil.NoSuchProcess, psutil.AccessDenied):  # ended meanwhile
                pass

    def line(self, index: int = 0, wait: float = LINE_WAIT) -> str:
        """The child's line number `index` (0: its first), once printed."""
        return self._await(lambda: self.lines[index] if len(self.lines) > index else None,
                           "its first line" if index == 0 else f"its line {index + 1}", wait)

    def wait_for(self, pattern: str, wait: float = LINE_WAIT, tick=None):
        """The `re.search` match of the first line read so far that matches `pattern` (a regular expression: "Ctrl+C"
        is `r"Ctrl\\+C"`), once printed; `tick()` (when given) called about every 0.1 s meanwhile."""
        def found():
            return next((m for m in (re.search(pattern, text) for text in self.lines) if m), None)
        return self._await(found, f"a line matching {pattern!r}", wait, tick)

    def join(self, timeout: float = 10.0):
        """Waits at most `timeout` s for the reader to reach the end of the child's output."""
        self._reader.join(timeout)

    def _await(self, found, what: str, wait: float, tick=None):
        deadline = time.monotonic() + wait
        while True:
            with self._changed:
                value = found()
                code = self.process.poll() if value is None else None
                waiting = value is None and code is None and time.monotonic() < deadline
                if waiting:
                    self._changed.wait(0.1)
            if value is not None:
                return value
            if waiting:
                self._watch()
                if tick is not None:
                    tick()
                continue
            if code is None:
                raise self._failed(f"{what} not printed within {wait:g} s, the process still running")
            self.join(5)  # the lines it printed just before its end
            with self._changed:
                value = found()
            if value is not None:
                return value
            raise self._failed(f"the process ended with exit code {code} before {what}")

    def _failed(self, what: str) -> RuntimeError:
        """The wait's error: what happened and the child's last lines, with a snapshot of the PC's sockets as its note
        when those lines name Windows' "no buffer space" (no_buffer_space_note)."""
        with self._changed:
            last = self.lines[-LAST_LINES:]
        error = RuntimeError(f"{what}; {self._last()}")
        no_buffer_space_note(error, None, "\n".join(last), "a child server's start")
        return error

    def _last(self) -> str:
        with self._changed:
            last = self.lines[-LAST_LINES:]
        return f"its last lines: {last!r}" if last else "it printed nothing"

    def stop(self, wait: float = 30.0) -> list:
        """The child's descendants and the child killed, the child awaited at most `wait` s, the reader let reach the
        end (at most 5 s) and the pipe closed once it has; the descendants killed (psutil.Process objects). They are
        those seen while the child ran (`_watch`, once more here) that still run: each asked through its own object,
        whose `is_running()` compares the start time, so a number given to another process meanwhile is never
        killed."""
        import psutil
        self._watch()
        with self._watching:
            seen = list(self._seen)
        children = [p for p in seen if p.is_running()]
        for child in children:
            with contextlib.suppress(psutil.NoSuchProcess):
                child.kill()
        self.process.kill()  # Popen's own: nothing when it has ended already
        self.process.wait(wait)
        self.join(5)
        if not self._reader.is_alive():  # a reader still blocked in the pipe would block its close too
            self.process.stdout.close()
        return children
