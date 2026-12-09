"""A snapshot of this PC's sockets, in counts only, for a test that meets Windows' "no buffer space" (WSAENOBUFS, error
10055; in Chromium and Edge `net::ERR_NO_BUFFER_SPACE`). `python tools/socket_snapshot.py` prints one now.

Why: now and then, under load, Windows refuses one new loopback TCP connection with WSAENOBUFS (docs/known-bugs.md,
flaky-tests item 4: 4 times in 40 runs of the browser files together, 2026-12-05 and 06). It came at a test server's
start, where asyncio's event loop makes its self-pipe with `socket.socketpair()` (a loopback TCP connection on
Windows), and in Edge, on one request to the test's own server. Agent V's sampler (every 2 s over 20 runs) found the
counts far from the dynamic port range's end and no TCP/IP event in the System log; the cause was not found. The
user chose "Snapshot at next failure" (2026-12-06): no retry, the failure stays a failure, and it brings the PC's
socket state of that moment as evidence.

Who calls it (`once()`): tools/held_port.py, when a test server's start fails because its thread ended with the error
or uvicorn's lines name it (`HeldPort.start`), or a child server's lines name it (`ChildLines`): the snapshot becomes
a note of the RuntimeError, printed under the error in pytest's log; the same for the OSError of a held port's own
socket or bind (`bound_socket`). tests/browser_hosts.py, when a request of a
watched Playwright context fails with `net::ERR_NO_BUFFER_SPACE`: the snapshot becomes a section of the test's failed
report. `met()` tells the error from others: the error object (`winerror` or `errno` 10055, through its causes) or
a text naming it (`[WinError 10055]`, `[Errno 10055]`, `OSError(10055`, WSAENOBUFS, ERR_NO_BUFFER_SPACE): never a
bare 10055, which may be a port.

What it holds (`take()`: `read()`, then `render()`):
- TCP connections by state; by owner kind (edge: msedge.exe, python: python*.exe, system: process 4, none: process 0,
  which every TIME_WAIT has, other: every other process), each kind with its states; loopback connections (to
  127.x or ::1) and how many of them are in TIME_WAIT;
- the dynamic TCP ports in use (distinct local ports in the dynamic range, IPv4 and IPv6: listening and connected
  sockets), the range's size and how many of its ports reserved ranges exclude (netsh; the range's start is used,
  not printed);
- UDP sockets by owner kind;
- the system's non-paged pool (GetPerformanceInfo);
- the System log's events of Tcpip (4227 TIME_WAIT reuse, 4231 ephemeral ports used up, 4266 UDP ports), AFD and the
  resource-exhaustion detector of the last EVENT_MINUTES minutes: provider, event id, how many, the newest's time and
  how many seconds before the snapshot.
Never an address, the port number of a connection, a process's name or command line, a user name or a path: the text
goes into test output that CI's logs publish (CLAUDE.md, "Always"). Owners are counted in kinds; a part that cannot
be read says "not read (<the error's type>)" or, for a command, "not read (exit code N)", never the error's message
or the command's stderr (they may hold an address or a path).

How: netsh twice and wevtutil once, started first and side by side, each with a thread of its own that reads its
standard output from the start (`Command`); while they run, psutil's connection table (one call for TCP and UDP), the
process names from one Toolhelp32 snapshot (psutil asks each process: 68 of them took 0.27 s, measured 2026-12-06)
and the pool. A command's answer is kept only when the command ended with exit code 0 and its output was read to the
end by DEADLINE s after its start: another code makes its part "not read (exit code N)", never an empty answer
("none", "0 excluded"); its stderr is never read. Being read while it runs, an answer larger than its pipe's buffer
(wevtutil's 50 events) drains as it comes, and no answer waits for this process's own reads or for another command
to be read first. Bounded: a command not read by DEADLINE is killed, and the killed ones are waited for (their
readers, then their end) KILL_WAIT s more in all: about 1.7 s at most, besides this process's own reads, which have
no limit of their own (in-process calls: psutil's table took 11 ms for 2 597 sockets, measured 2026-12-06); a killed
command's part is "not read (TimeoutExpired)", a part lost and said so, never a wrong one. Windows only: elsewhere
`once()` returns None and nothing is read. Never raises: a snapshot that fails as a whole is one line, "socket
snapshot: not taken (<the error's type>)". Time: 0.08-0.13 s on this PC in 40 readings of 2026-12-06, 20 beside
another session's tests and 20 beside a load of 6; with the readers of `Command`, 0.08-0.09 s in 20 readings of
2026-12-09 beside another session's search, taken alternately with 20 of the tool before them (0.07-0.09 s).

At most one per test (`once()`): per process (an xdist worker is one), keyed by the test pytest names in
PYTEST_CURRENT_TEST, or by the caller's own key for it: tests/browser_hosts.py passes its node id, because pytest
removes PYTEST_CURRENT_TEST at the end of its own teardown, before browser_hosts' teardown fetches the pages' last
events (held_port's callers fail in a setup, a call or a finalizer, while the variable is set). A later call in the
same test returns None. Outside pytest (and between two tests) the key is None: the first call is taken and later
ones return None until another test's.

Not seen: sockets bound but neither listening nor connected (psutil's table has none; PowerShell's
`Get-NetTCPConnection -State Bound` took 1-2 s under load), anything that came and went before the snapshot (a burst
shorter than the time from the refusal to the hook), other kernel pools, other logs."""

import collections
import contextlib
import ctypes
import os
import re
import socket
import subprocess
import sys
import threading
import time
from datetime import datetime, timezone

WINDOWS = os.name == "nt"
WSAENOBUFS = 10055
HEADER = "socket snapshot"
DEADLINE = 1.2  # s: the commands' limit from their start (side by side, while this process reads its own parts)
KILL_WAIT = 0.5  # s: how long the commands killed at DEADLINE are waited for, all together
EVENT_MINUTES = 10
EVENT_PROVIDERS = ("Tcpip", "AFD", "Microsoft-Windows-Winsock-AFD", "Microsoft-Windows-Resource-Exhaustion-Detector")
# The error named in a text: never a bare 10055 (a port may be 10055)
NOBUFS_TEXT = re.compile(r"ERR_NO_BUFFER_SPACE|WSAENOBUFS|\[WinError 10055\]|\[Errno 10055\]|OSError\(10055\b")
DEFAULT_RANGE = (49152, 16384)  # Windows' default dynamic range (start, size), when netsh cannot be read
KINDS = ("edge", "python", "system", "none", "other")
_NOT_YET = object()
_FROM_ENV = object()  # once()'s default key: the test PYTEST_CURRENT_TEST names
_last = _NOT_YET  # the test (node id, None outside pytest) of this process's last snapshot


def met(error: BaseException = None, text: str = "") -> bool:
    """Whether `error` (or one of its causes or contexts) is Windows' WSAENOBUFS, or `text` names it."""
    seen = set()
    while error is not None and id(error) not in seen:
        seen.add(id(error))
        if isinstance(error, OSError) and WSAENOBUFS in (getattr(error, "winerror", None), error.errno):
            return True
        error = error.__cause__ or error.__context__
    return bool(NOBUFS_TEXT.search(text or ""))


def current_test():
    """The node id of the test pytest is running (PYTEST_CURRENT_TEST without its phase), None outside one."""
    value = os.environ.get("PYTEST_CURRENT_TEST")
    return value.rsplit(" (", 1)[0] if value else None


def once(why: str, test=_FROM_ENV):
    """The snapshot's text (`take(why)`), or None: off Windows, and for a second call in the same test (see the
    module's docstring). `test` is the caller's key for the test running (tests/browser_hosts.py's node id, kept
    through the test's teardown); by default `current_test()`. Never raises."""
    global _last
    if not WINDOWS:
        return None
    try:
        test = current_test() if test is _FROM_ENV else test
        if test == _last:
            return None
        _last = test
        return take(why)
    except Exception as error:  # noqa: BLE001 - the test fails for its own reason, never for the snapshot
        return f"{HEADER}: not taken ({type(error).__name__})"


def take(why: str) -> str:
    """A snapshot now: `read()`, then `render()`, headed by `why` (the hook's own words). Never raises."""
    try:
        at, start = datetime.now(timezone.utc), time.monotonic()
        data = read()
        return render(data, why, at, time.monotonic() - start)
    except Exception as error:  # noqa: BLE001
        return f"{HEADER}: not taken ({type(error).__name__})"


# --- reading --------------------------------------------------------------------------------------------------------

def _windir() -> str:
    return os.path.join(os.environ.get("SystemRoot") or r"C:\Windows", "System32")


def commands() -> dict:
    """The commands read side by side: name -> argv."""
    providers = " or ".join(f"@Name='{p}'" for p in EVENT_PROVIDERS)
    query = (f"*[System[Provider[{providers}] and TimeCreated[timediff(@SystemTime) <= "
             f"{EVENT_MINUTES * 60 * 1000}]]]")
    netsh, wevtutil = os.path.join(_windir(), "netsh.exe"), os.path.join(_windir(), "wevtutil.exe")
    return {"range": [netsh, "interface", "ipv4", "show", "dynamicport", "tcp"],
            "excluded": [netsh, "interface", "ipv4", "show", "excludedportrange", "tcp"],
            "events": [wevtutil, "qe", "System", f"/q:{query}", "/rd:true", "/c:50", "/f:xml"]}


class CommandFailed(Exception):
    """A command that ended with an exit code other than 0 (wevtutil and netsh say so on stderr, with nothing on
    stdout): its part is not read. Only the code is kept, never the command's error text (it may hold a path)."""

    def __init__(self, code: int):
        super().__init__(code)
        self.code = code


class Command(subprocess.Popen):
    """A command started with a thread of its own that reads its standard output from the start (stdin none, stderr
    dropped, no window): the whole output, then the command's end awaited, kept in `answer` in one step; or the error
    that stopped the read, kept at once (the command is then left to collect(), which kills it and waits for it). So a
    command's answer is ready when it ends and has never waited for another command to be read first, and an answer
    larger than its pipe's buffer (wevtutil's 50 events) drains while the command runs."""

    def __init__(self, argv):
        self.begun = time.monotonic()
        super().__init__(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                         creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        self.answer = []  # [its whole standard output] once read and the command ended, or [the read's error]
        self.reader = threading.Thread(target=self._read_through, name="socket_snapshot.reader", daemon=True)
        try:
            self.reader.start()
        except BaseException:  # no reader: the command is ended, its pipe closed and its end awaited a little
            for step in (self.kill, self.stdout.close, lambda: self.wait(KILL_WAIT)):
                with contextlib.suppress(Exception):
                    step()
            raise

    def _read_through(self):
        try:
            with self.stdout:
                stdout = self.stdout.read()
            self.wait()
            self.answer.append(stdout)
        except Exception as error:  # noqa: BLE001 - kept as the answer, never raised in the thread
            self.answer.append(error)

    def read_by(self, end: float):
        """Its answer by `end` (time.monotonic()): the bytes once read to their end and the command ended, or the
        read's error; else None."""
        self.reader.join(max(0.0, end - time.monotonic()))
        return self.answer[0] if self.answer else None


def start(argvs: dict) -> dict:
    """Each command started (its Command, read from its start), or the error that stopped its start."""
    started = {}
    for name, argv in argvs.items():
        try:
            started[name] = Command(argv)
        except Exception as error:  # noqa: BLE001
            started[name] = error
    return started


def collect(started: dict, end: float) -> dict:
    """Each started command's standard output (bytes) when it ended with exit code 0 and its output was read to its end
    by `end` (time.monotonic()), or the error in its place: CommandFailed (another exit code), TimeoutExpired (it was
    killed at `end`), the read's or the start's own error. Every command has been read since its start (Command), so
    the order they are taken in here costs none of them anything: once `end` has passed, each is taken as it is.
    Killed commands are waited for KILL_WAIT s more, all of them together (each its reader, then its own end: a child
    of it may hold its pipe longer), then left to the system."""
    out, killed = {}, []
    for name, command in started.items():
        if isinstance(command, Exception):
            out[name] = command
            continue
        answer = command.read_by(end)
        if isinstance(answer, bytes):
            out[name] = answer if command.returncode == 0 else CommandFailed(command.returncode)
            continue
        out[name] = answer if answer is not None else subprocess.TimeoutExpired(command.args, end - command.begun)
        killed.append(command)
        with contextlib.suppress(Exception):  # ended meanwhile
            command.kill()
    wait_end = time.monotonic() + KILL_WAIT
    for command in killed:
        command.read_by(wait_end)
        with contextlib.suppress(Exception):  # not ended by then: left to the system
            command.wait(max(0.0, wait_end - time.monotonic()))
    return out


def run_all(argvs: dict, deadline: float) -> dict:
    """`collect(start(argvs), ...)`: all started at once, each killed when it has not ended `deadline` s after."""
    return collect(start(argvs), time.monotonic() + deadline)


def connections():
    """psutil's table of this PC's TCP and UDP sockets (IPv4 and IPv6)."""
    import psutil
    return psutil.net_connections("inet")


def process_names() -> dict:
    """{process id: its executable's name in lower case} of every process, from one Toolhelp32 snapshot."""
    from ctypes import wintypes as wt

    class Entry(ctypes.Structure):
        _fields_ = [("dwSize", wt.DWORD), ("cntUsage", wt.DWORD), ("th32ProcessID", wt.DWORD),
                    ("th32DefaultHeapID", ctypes.c_size_t), ("th32ModuleID", wt.DWORD), ("cntThreads", wt.DWORD),
                    ("th32ParentProcessID", wt.DWORD), ("pcPriClassBase", ctypes.c_long), ("dwFlags", wt.DWORD),
                    ("szExeFile", ctypes.c_wchar * 260)]

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)  # its own prototypes: windll.kernel32's stay as they are
    kernel.CreateToolhelp32Snapshot.argtypes, kernel.CreateToolhelp32Snapshot.restype = [wt.DWORD, wt.DWORD], wt.HANDLE
    for step in (kernel.Process32FirstW, kernel.Process32NextW):
        step.argtypes, step.restype = [wt.HANDLE, ctypes.POINTER(Entry)], wt.BOOL
    kernel.CloseHandle.argtypes, kernel.CloseHandle.restype = [wt.HANDLE], wt.BOOL
    snap = kernel.CreateToolhelp32Snapshot(0x2, 0)  # TH32CS_SNAPPROCESS
    if not snap or snap == ctypes.c_void_p(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        entry, names = Entry(), {}
        entry.dwSize = ctypes.sizeof(Entry)
        more = kernel.Process32FirstW(snap, ctypes.byref(entry))
        while more:
            names[entry.th32ProcessID] = entry.szExeFile.lower()
            more = kernel.Process32NextW(snap, ctypes.byref(entry))
        return names
    finally:
        kernel.CloseHandle(snap)


def nonpaged_mb() -> float:
    """The system's non-paged pool in MB (GetPerformanceInfo)."""
    from ctypes import wintypes as wt

    class Info(ctypes.Structure):
        _fields_ = [("cb", wt.DWORD)] + [(n, ctypes.c_size_t) for n in (
            "CommitTotal", "CommitLimit", "CommitPeak", "PhysicalTotal", "PhysicalAvailable", "SystemCache",
            "KernelTotal", "KernelPaged", "KernelNonpaged", "PageSize")] + [
            ("HandleCount", wt.DWORD), ("ProcessCount", wt.DWORD), ("ThreadCount", wt.DWORD)]

    psapi = ctypes.WinDLL("psapi", use_last_error=True)
    psapi.GetPerformanceInfo.argtypes, psapi.GetPerformanceInfo.restype = [ctypes.POINTER(Info), wt.DWORD], wt.BOOL
    info = Info()
    info.cb = ctypes.sizeof(Info)
    if not psapi.GetPerformanceInfo(ctypes.byref(info), info.cb):
        raise ctypes.WinError(ctypes.get_last_error())
    return info.KernelNonpaged * info.PageSize / 2 ** 20


def _attempt(read, *args):
    """`read(*args)`, or the error it raised (kept as the part's value)."""
    try:
        return read(*args)
    except Exception as error:  # noqa: BLE001
        return error


def read() -> dict:
    """The raw parts: "connections" (psutil's rows), "names" ({pid: name}), "nonpaged" (MB), and each command's
    output (bytes); each part may be the error that stopped it. The commands start first and run while this process
    reads its own parts; they are collected DEADLINE s after their start (collect)."""
    end = time.monotonic() + DEADLINE
    started = _attempt(start, commands())
    data = {"connections": _attempt(connections), "names": _attempt(process_names),
            "nonpaged": _attempt(nonpaged_mb)}
    outputs = _attempt(collect, started, end) if isinstance(started, dict) else started
    for name in ("range", "excluded", "events"):
        data[name] = outputs.get(name, KeyError(name)) if isinstance(outputs, dict) else outputs
    return data


# --- rendering: counts only -----------------------------------------------------------------------------------------

def _failed(value) -> str:
    """A part not read: its error's type, or a command's exit code; never the error's message."""
    if isinstance(value, CommandFailed) and isinstance(value.code, int):
        return f"not read (exit code {value.code})"
    return f"not read ({type(value).__name__})"


def kind(pid, names: dict) -> str:
    """A process's kind (KINDS), never its name."""
    if not pid:
        return "none"
    if pid == 4:
        return "system"
    name = names.get(pid, "")
    return "edge" if name == "msedge.exe" else "python" if name.startswith("python") else "other"


def _loopback(address) -> bool:
    ip = address[0] if address else ""
    return ip.startswith("127.") or ip in ("::1",) or ip.startswith("::ffff:127.")


def _counts(counter) -> str:
    return ", ".join(f"{key} {n}" for key, n in sorted(counter.items(), key=lambda kv: (-kv[1], kv[0])))


def _range(text) -> tuple:
    """(start, size) from netsh's dynamic port range (its two numbers, whatever the labels' language)."""
    numbers = [int(n) for n in re.findall(r":\s*(\d+)", text)]
    if len(numbers) < 2 or numbers[1] <= 0:
        raise ValueError("no range")
    return numbers[0], numbers[1]


def _excluded(text, start: int, size: int) -> int:
    """How many ports of [start, start + size) netsh's reserved ranges (lines of two numbers) exclude; an answer
    without the table's rule line (dashes) is not netsh's table (raises), never "0 excluded"."""
    if not re.search(r"(?m)^\s*-{4,}", text):
        raise ValueError("no table")
    end, seen = start + size - 1, set()
    for low, high in re.findall(r"(?m)^\s*(\d+)\s+(\d+)", text):
        seen.update(range(max(int(low), start), min(int(high), end) + 1))
    return len(seen)


def _events(text) -> list:
    """[(provider, event id, count, newest time)] of wevtutil's XML, the newest first; only the provider's name if it
    is one of EVENT_PROVIDERS, the id, the time: nothing of the event's data."""
    groups = collections.OrderedDict()
    for event in re.findall(r"<Event\b.*?</Event>", text, re.S):
        provider = re.search(r"<Provider\s+Name=['\"]([^'\"]+)", event)
        number = re.search(r"<EventID[^>]*>(\d+)<", event)
        when = re.search(r"SystemTime=['\"]([^'\"]+)", event)
        if not (provider and number and when):
            continue
        name = provider.group(1) if provider.group(1) in EVENT_PROVIDERS else "other"
        stamp = datetime.fromisoformat(when.group(1).replace("Z", "+00:00"))
        key = (name, int(number.group(1)))
        count, newest = groups.get(key, (0, stamp))
        groups[key] = (count + 1, max(newest, stamp))
    return [(name, number, count, newest) for (name, number), (count, newest) in groups.items()]


def _need(value, kind_of=None):
    """`value`, or raises the error it holds (a part that was not read); `kind_of` (a type) checks what it is."""
    if isinstance(value, Exception):
        raise value
    if value is None or (kind_of is not None and not isinstance(value, kind_of)):
        raise LookupError("missing")
    return value


def _sockets(data: dict, kind_of: int) -> list:
    return [c for c in _need(data.get("connections")) if c.type == kind_of]


def _tcp_states(data, at) -> str:
    states = collections.Counter(c.status for c in _sockets(data, socket.SOCK_STREAM))
    return f"{_counts(states)}; all {sum(states.values())}" if states else "none"


def _owners(data, kind_of: int, with_states: bool) -> str:
    names, rows = _need(data.get("names"), dict), _sockets(data, kind_of)
    groups = collections.defaultdict(collections.Counter)
    for c in rows:
        groups[kind(c.pid, names)][c.status] += 1
    if not groups:
        return "none"
    order = sorted(groups, key=lambda k: (-sum(groups[k].values()), KINDS.index(k)))
    if with_states:
        return ", ".join(f"{k} {sum(groups[k].values())} ({_counts(groups[k])})" for k in order)
    return ", ".join(f"{k} {sum(groups[k].values())}" for k in order) + f"; all {len(rows)}"


def _tcp_owners(data, at) -> str:
    return _owners(data, socket.SOCK_STREAM, True)


def _udp_owners(data, at) -> str:
    return _owners(data, socket.SOCK_DGRAM, False)


def _tcp_loopback(data, at) -> str:
    looped = [c for c in _sockets(data, socket.SOCK_STREAM) if _loopback(c.raddr)]
    return f"{len(looped)}, of them TIME_WAIT {sum(c.status == 'TIME_WAIT' for c in looped)}"


def _dynamic(data, at) -> str:
    """The dynamic range's ports in use, its size and its excluded ports; Windows' default range when netsh's
    answer is missing (said so)."""
    try:
        start, size = _range(_need(data.get("range"), bytes).decode("latin-1"))
        known = None
    except Exception as error:  # noqa: BLE001
        (start, size), known = DEFAULT_RANGE, error
    v4, v6 = set(), set()
    for c in _sockets(data, socket.SOCK_STREAM):
        port = c.laddr[1] if c.laddr else None
        if port is not None and start <= port < start + size:
            (v6 if c.family == socket.AF_INET6 else v4).add(port)
    text = f"in use IPv4 {len(v4)}, IPv6 {len(v6)}; "
    if known is not None:
        return text + f"the range {_failed(known)}, Windows' default of {size} ports assumed"
    try:
        cut = f"{_excluded(_need(data.get('excluded'), bytes).decode('latin-1'), start, size)} of them excluded"
    except Exception as error:  # noqa: BLE001
        cut = f"the excluded ones {_failed(error)}"
    return text + f"the range {size} ports, {cut}"


def _pool(data, at) -> str:
    return f"{_need(data.get('nonpaged'), (int, float)):.0f} MB"


def _log_events(data, at) -> str:
    found = _events(_need(data.get("events"), bytes).decode("utf-8", "replace"))
    if not found:
        return "none"
    return ", ".join(f"{name} {number} x{count} (newest {newest.astimezone():%H:%M:%S}, "
                     f"{max(0, (at - newest).total_seconds()):.0f} s before)" for name, number, count, newest in found)


PARTS = (("TCP by state", _tcp_states), ("TCP by owner", _tcp_owners), ("TCP loopback", _tcp_loopback),
         ("dynamic TCP ports", _dynamic), ("UDP sockets by owner", _udp_owners), ("non-paged pool", _pool),
         (f"System log, Tcpip/AFD/resource exhaustion, last {EVENT_MINUTES} min", _log_events))


def render(data: dict, why: str, at: datetime, seconds: float) -> str:
    """The snapshot's text: counts only (see the module's docstring), a line per part (PARTS), a part that could not
    be read saying so with its error's type."""
    lines = [f"{HEADER} at {at.astimezone():%H:%M:%S} ({why}), read in {seconds:.2f} s; counts only, no address "
             "or port:"]
    for label, make in PARTS:
        try:
            lines.append(f"  {label}: {make(data, at)}")
        except Exception as error:  # noqa: BLE001
            lines.append(f"  {label}: {_failed(error)}")
    return "\n".join(lines)


if __name__ == "__main__":
    for _stream in (sys.stdout, sys.stderr):  # UTF-8 when redirected (progress.utf8_output, inline: the tool imports
        _stream.reconfigure(encoding="utf-8", errors="replace")  # nothing of the repository)
    if not WINDOWS:
        sys.exit("socket_snapshot: Windows only")
    print(take("asked by hand"))
