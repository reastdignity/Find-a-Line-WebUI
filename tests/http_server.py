"""A local HTTP server for the tests of the download code: static answers, recorded answers
(cassettes of tools/record_answers.py) and handlers, with HTTP range requests as GDAL's
/vsicurl/ sends them (one range, several in one request, beyond the end), faults of range
answers on request (`fault`: cut short, or the connection closed without one), and a log of
every request (its User-Agent, the requests nothing answered, when it was being answered: `peak`).

Standard library only (http.server in a thread on a free port), so requests, GDAL and
pyogrio read the same answers offline. The fixture `http_server` is in conftest.py.
"""

import contextlib
import gzip
import json
import mimetypes
import os
import re
import sys
import threading
import time
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Callable, Dict, List, Optional, Tuple
from urllib.parse import parse_qsl, urlsplit

Key = Tuple[str, str, Tuple[Tuple[str, str], ...]]  # method, path, sorted query

LOCAL_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})  # the test server's


@contextlib.contextmanager
def only_local_hosts():
    """A guard for tests that must ask no host but the test server (fix round 3 of the USA's OPR layer: a test asked
    the real TNM API through a layer of the catalogue). Inside it every name resolution of Python's sockets
    (socket.getaddrinfo: requests, urllib3, urllib; so the app's HTTP path, net._get and ranges) and every GDAL open
    through the app's path (sources.net.open_gdal of a /vsicurl/ URL) to another host raises at once, before anything
    leaves the machine, and the host is added to the list yielded, which a fixture asserts empty. Not seen: GDAL
    opened directly (rasterio.open of a /vsicurl/ URL without net.open_gdal; libcurl resolves names itself), and
    other processes. A thread that was running before the guard (another test's daemon left behind in this worker:
    search.download_data's lookup of a run's name asked Nominatim during a test of tests/test_stack.py in a full
    pytest of 2026-11-29) is refused the same way but not counted: the list holds the asks of this thread and of the
    threads begun inside the guard (a download's pools)."""
    import socket

    from sources import net
    asked: List[str] = []
    real_getaddrinfo, real_open = socket.getaddrinfo, net.open_gdal
    earlier = set(threading.enumerate()) - {threading.current_thread()}

    def refused(name: str):
        if threading.current_thread() not in earlier:
            asked.append(name)

    def getaddrinfo(host, *args, **kwargs):
        name = host.decode() if isinstance(host, bytes) else host
        if name is not None and name not in LOCAL_HOSTS:
            refused(name)
            raise OSError(f"the tests' guard: {name} is an outside host; only the test server may be asked")
        return real_getaddrinfo(host, *args, **kwargs)

    def open_gdal(path, *args, **kwargs):
        found = re.match(r"/vsi\w+/(?:vsi\w+/)?https?://([^/:\[\]]+)", str(path))
        if found and found.group(1) not in LOCAL_HOSTS:
            refused(found.group(1))
            raise OSError(f"the tests' guard: GDAL asked to read {found.group(1)}, an outside host")
        return real_open(path, *args, **kwargs)
    socket.getaddrinfo, net.open_gdal = getaddrinfo, open_gdal
    try:
        yield asked
    finally:
        socket.getaddrinfo, net.open_gdal = real_getaddrinfo, real_open


@dataclass
class Answer:
    status: int = 200
    body: bytes = b""
    headers: Dict[str, str] = field(default_factory=dict)
    ranges: bool = True  # False: a Range header is ignored (the whole body with 200, as some servers answer)


@dataclass
class Request:
    method: str
    path: str
    query: Tuple[Tuple[str, str], ...]
    headers: Dict[str, str]
    answered: bool = True
    started: float = 0.0  # time.monotonic() when it came, and when its answer was sent (0: not yet)
    ended: float = 0.0

    @property
    def user_agent(self) -> Optional[str]:
        return self.headers.get("user-agent")


def key_of(method: str, url: str) -> Key:
    """What a request is matched by: its method (HEAD as GET), path and query, sorted."""
    parts = urlsplit(url)
    method = "GET" if method == "HEAD" else method
    return method, parts.path or "/", tuple(sorted(parse_qsl(parts.query, keep_blank_values=True)))


def _ranges(header: str, size: int) -> Optional[List[Tuple[int, int]]]:
    """The ranges of a Range header as (first, last) bytes; [] if none can be served; None if
    the header is not one of bytes."""
    match = re.fullmatch(r"\s*bytes=(.+)", header)
    if not match:
        return None
    found = []
    for part in match.group(1).split(","):
        first, _, last = part.strip().partition("-")
        if first == "":  # the last n bytes
            n = int(last)
            if n > 0:
                found.append((max(size - n, 0), size - 1))
            continue
        first = int(first)
        last = min(int(last), size - 1) if last else size - 1
        if first < size and first <= last:
            found.append((first, last))
    return found


class HttpServer:
    """The server: `base` is its address; answers are added by `add`, `add_folder`,
    `add_cassette` and `route`; `log` holds every request, `stray()` those nothing answered."""

    BOUNDARY = "findaline-test-boundary"

    def __init__(self, port: int = 0):
        """`port`: 0 for a free one (every test but the one of `close`, which takes the port of a server just closed)."""
        self.answers: Dict[Key, Answer] = {}
        self.routes: List[Tuple[str, Callable[[Request], Optional[Answer]]]] = []
        self.log: List[Request] = []
        self.faults: Dict[str, Tuple[str, Callable[[int, str], bool], bool]] = {}
        self.fault_keep: Dict[str, Optional[int]] = {}  # bytes of a truncated answer's body (None: half)
        self._ranges_asked: Dict[str, int] = {}
        self._lock = threading.Lock()
        server = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *args):
                pass

            def do_GET(self):
                server._handle(self, head=False)

            def do_HEAD(self):
                server._handle(self, head=True)

        self.httpd = ThreadingHTTPServer(("127.0.0.1", port), Handler)
        self.httpd.daemon_threads = True
        self.base = f"http://127.0.0.1:{self.httpd.server_address[1]}"
        # shutdown() waits until the serving loop next wakes: the default poll of 0.5 s cost every test that
        # used the server up to half a second at its end
        self.thread = threading.Thread(target=self.httpd.serve_forever, kwargs={"poll_interval": 0.01},
                                       daemon=True)
        self.thread.start()

    def close(self):
        """Stop the server, and drop its files from GDAL's cache of ranges: /vsicurl/ keeps what it read for the
        process, under the file's address, and a later test's server that was given the same port had another
        test's file read from them (tests/test_window_groups.py's other.tif came out as
        tests/test_netherlands.py's, in EPSG:32620, once in a full run of 2026-11-18). Only in a process that has
        rasterio loaded: nothing else here needs it."""
        self.httpd.shutdown()
        self.httpd.server_close()
        if "rasterio" in sys.modules:
            import rasterio.cache
            rasterio.cache.invalidate(self.base)

    def url(self, path: str) -> str:
        return self.base + path

    # Answers

    def add(self, path: str, body: bytes, content_type: str = "application/octet-stream", status: int = 200,
            method: str = "GET", headers: Optional[Dict[str, str]] = None):
        """A fixed answer to path (with its query, if any: matched sorted)."""
        self.answers[key_of(method, path)] = Answer(status, body, {"Content-Type": content_type, **(headers or {})})

    def add_folder(self, prefix: str, folder: str, content_type: Optional[str] = None):
        """Every file under folder at prefix/<its relative path> (the type by its extension
        unless given)."""
        for root, _, files in os.walk(folder):
            for name in files:
                path = os.path.join(root, name)
                with open(path, "rb") as f:
                    rel = os.path.relpath(path, folder).replace(os.sep, "/")
                    kind = content_type or mimetypes.guess_type(name)[0] or "application/octet-stream"
                    self.add(f"{prefix.rstrip('/')}/{rel}", f.read(), kind)

    def add_cassette(self, folder: str):
        """The answers recorded by tools/record_answers.py in folder (answers.json and the bodies),
        the recorded hosts (`hosts`) in their bodies and headers replaced by this server's base."""
        with open(os.path.join(folder, "answers.json"), encoding="utf-8") as f:
            cassette = json.load(f)
        for entry in cassette["answers"]:
            with open(os.path.join(folder, entry["body"]), "rb") as f:
                body = f.read()
            if entry["body"].endswith(".gz"):
                body = gzip.decompress(body)
            for host in cassette.get("hosts", []):
                body = body.replace(host.encode(), self.base.encode())
            self.answers[key_of(entry.get("method", "GET"), entry["url"])] = Answer(
                entry["status"], body, {"Content-Type": entry["content_type"]})

    def route(self, prefix: str, handler: Callable[[Request], Optional[Answer]]):
        """A handler of the paths starting with prefix (None from it: not found)."""
        self.routes.append((prefix, handler))

    # Faults

    FAULTS = ("truncate", "close")

    def fault(self, path: str, kind: str, when: Callable[[int, str], bool], plain: bool = False,
              keep: Optional[int] = None):
        """Break range answers (206) to path: `when(n, range)` of the n-th range request to path
        (from 1) and its Range header decides. `truncate`: the headers of the whole answer, half
        of its body (keep: that many bytes of it), then the connection closed (curl: "end of response with ... bytes
        missing"); `close`: the connection closed without an answer (curl: "Empty reply from
        server", no HTTP status). With plain, whole answers (200) to requests without a Range header are
        broken too (`when(n, "")`): a download cut short, its Content-Length larger than the bytes sent."""
        if kind not in self.FAULTS:
            raise ValueError(kind)
        self.faults[path] = (kind, when, plain)
        self.fault_keep[path] = keep

    def _fault_of(self, request: Request) -> Optional[str]:
        if request.path not in self.faults:
            return None
        kind, when, plain = self.faults[request.path]
        if "range" not in request.headers and not plain:
            return None
        with self._lock:
            self._ranges_asked[request.path] = n = self._ranges_asked.get(request.path, 0) + 1
        return kind if when(n, request.headers.get("range", "")) else None

    # The log

    def requests(self, path_prefix: str = "") -> List[Request]:
        with self._lock:
            return [r for r in self.log if r.path.startswith(path_prefix)]

    def peak(self, path_prefix: str = "", suffix: str = "") -> int:
        """The most requests to paths starting with path_prefix (and ending with suffix) answered at the same moment:
        from their arrival to just before their answer's headers were sent (the time a route takes, Mirror.delay)."""
        with self._lock:
            spans = [(r.started, r.ended or float("inf")) for r in self.log
                     if r.path.startswith(path_prefix) and r.path.endswith(suffix)]
        events = sorted([(s, 1) for s, _ in spans] + [(e, -1) for _, e in spans], key=lambda e: (e[0], e[1]))
        most = now = 0
        for _, step in events:  # an end before a start at the same moment: not overlapping
            now += step
            most = max(most, now)
        return most

    def stray(self) -> List[Request]:
        """Requests that nothing answered (a 404 of the server itself)."""
        with self._lock:
            return [r for r in self.log if not r.answered]

    # Serving

    def _find(self, request: Request) -> Optional[Answer]:
        answer = self.answers.get((("GET" if request.method == "HEAD" else request.method), request.path,
                                   tuple(sorted(request.query))))
        if answer is not None:
            return answer
        for prefix, handler in self.routes:
            if request.path.startswith(prefix):
                answer = handler(request)
                if answer is not None:
                    return answer
        return None

    def _handle(self, handler: BaseHTTPRequestHandler, head: bool):
        parts = urlsplit(handler.path)
        request = Request(handler.command, parts.path, tuple(parse_qsl(parts.query, keep_blank_values=True)),
                          {k.lower(): v for k, v in handler.headers.items()}, started=time.monotonic())
        try:
            self._answer(handler, head, request)
        finally:
            request.ended = request.ended or time.monotonic()  # an answer that sent no headers (a fault, an error)

    def _answer(self, handler: BaseHTTPRequestHandler, head: bool, request: Request):
        answer = self._find(request)
        request.answered = answer is not None
        with self._lock:
            self.log.append(request)
        if answer is None:
            answer = Answer(404, b"not found", {"Content-Type": "text/plain"})
        status, body, headers = answer.status, answer.body, dict(answer.headers)
        headers.setdefault("Content-Type", "application/octet-stream")
        if status == 200 and answer.ranges:
            headers["Accept-Ranges"] = "bytes"
            ranges = _ranges(request.headers["range"], len(body)) if "range" in request.headers else None
            if ranges == []:
                status, headers, body = 416, {"Content-Range": f"bytes */{len(body)}",
                                              "Content-Type": "text/plain"}, b""
            elif ranges and len(ranges) == 1:
                (first, last), = ranges
                headers["Content-Range"] = f"bytes {first}-{last}/{len(body)}"
                status, body = 206, body[first:last + 1]
            elif ranges:
                content_type = headers["Content-Type"]
                parts = []
                for first, last in ranges:
                    parts.append(f"--{self.BOUNDARY}\r\nContent-Type: {content_type}\r\n"
                                 f"Content-Range: bytes {first}-{last}/{len(body)}\r\n\r\n".encode()
                                 + body[first:last + 1] + b"\r\n")
                status, body = 206, b"".join(parts) + f"--{self.BOUNDARY}--\r\n".encode()
                headers["Content-Type"] = f"multipart/byteranges; boundary={self.BOUNDARY}"
        fault = self._fault_of(request) if status == 206 or (status == 200 and "range" not in request.headers) else None
        if fault == "close":
            handler.close_connection = True
            return
        handler.send_response(status)
        for name, value in headers.items():
            handler.send_header(name, value)
        handler.send_header("Content-Length", str(len(body)))
        # Its end for peak(), before the headers leave: the client cannot have the answer and send its next request
        # on this connection before this, so two requests in a row on one connection never count as overlapping
        request.ended = time.monotonic()
        handler.end_headers()
        if fault == "truncate":
            keep = self.fault_keep.get(request.path)
            handler.wfile.write(body[:len(body) // 2 if keep is None else keep])
            handler.wfile.flush()
            handler.close_connection = True
            return
        if not head:
            handler.wfile.write(body)
