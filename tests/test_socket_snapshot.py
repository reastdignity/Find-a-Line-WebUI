"""tools/socket_snapshot.py, the snapshot of the PC's sockets in counts only that a test meeting Windows' "no buffer
space" (WSAENOBUFS, 10055; flaky-tests item 4) carries: what it counts from planted data, that no address, port of a
connection, process name, user name or path gets into it (the text goes into test output that CI's logs publish), that
a part that cannot be read says so with its error's type or a command's exit code only (never as an empty answer),
that it never raises, is cut at its deadline with a bounded wait after the kill, is taken once per test and only on
Windows, and that this PC's commands are accepted and every real part is read. The hooks' tests:
tests/test_held_port.py (a test server's start) and tests/test_browser_hosts.py (a page's failed request). Offline, no
browser.

What a failure prints: pytest shows a failed assert's operands as well as its message (cut at 240 characters, at 2 400
with `-v`, whole with `-vv`; a message that is a string is never cut). Of anything read from this PC (a command's
answer, the real snapshot before its privacy check) the asserts hold only types, exit codes, lengths and counts; an
operand may hold text the test planted (stand-in strings, forced errors, the snapshot rendered from planted data).
pytest also prints the arguments of each function in the traceback, and with `-l` (`--showlocals`) every local of
each, cut the same way. A snapshot's text is checked before any other assert of it (`_checked`) and one that fails is
dropped first, so neither shows it; the commands test keeps no answer in a local. Other locals do show with `-l` where
a test fails: planted text, and the hang test's commands with the interpreter's path (which may name the user)."""

import collections
import contextlib
import getpass
import os
import re
import socket
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "tools"))
import socket_snapshot  # noqa: E402

# Address forms: IPv4, IPv6 (three or more groups, or a "::"; a time HH:MM:SS has two colons)
IPV4 = re.compile(r"(?<![\d.])\d{1,3}(?:\.\d{1,3}){3}(?![\d.])")
IPV6 = re.compile(r"(?i)(?<![0-9a-f:])(?:[0-9a-f]{1,4}:){3,7}[0-9a-f]{1,4}(?![0-9a-f:])|::")
LABELS = [label for label, _ in socket_snapshot.PARTS]

Conn = collections.namedtuple("Conn", "fd family type laddr raddr status pid")
Addr = collections.namedtuple("Addr", "ip port")
TCP, UDP, V4, V6 = socket.SOCK_STREAM, socket.SOCK_DGRAM, socket.AF_INET, socket.AF_INET6

# Planted: what must never come out
PLANTED_PORTS = (61234, 59999, 50123, 49000, 52001, 1234, 4242, 443, 5353)
PLANTED_TEXTS = ("203.0.113.77", "198.51.100.9", "2001:db8:4:5::7", "planted-secret-tool", "planted-user",
                 "planted-host", "Planted-Provider", "C:\\Users", "4343")
ROWS = [
    Conn(-1, V4, TCP, Addr("127.0.0.1", 61234), Addr("127.0.0.1", 50123), "ESTABLISHED", 101),  # Edge to a server
    Conn(-1, V4, TCP, Addr("127.0.0.1", 50123), Addr("127.0.0.1", 61234), "ESTABLISHED", 202),  # the server's side
    Conn(-1, V4, TCP, Addr("127.0.0.1", 50123), (), "LISTEN", 202),
    Conn(-1, V4, TCP, Addr("127.0.0.1", 59999), Addr("127.0.0.1", 50123), "TIME_WAIT", 0),
    Conn(-1, V4, TCP, Addr("127.0.0.1", 49000), Addr("127.0.0.1", 50123), "TIME_WAIT", 0),
    Conn(-1, V4, TCP, Addr("203.0.113.77", 1234), Addr("198.51.100.9", 443), "CLOSE_WAIT", 4343),
    Conn(-1, V6, TCP, Addr("2001:db8:4:5::7", 52001), Addr("2001:db8:4:5::8", 443), "ESTABLISHED", 4343),
    Conn(-1, V4, TCP, Addr("0.0.0.0", 4242), (), "LISTEN", 4),
    Conn(-1, V4, UDP, Addr("0.0.0.0", 5353), (), "NONE", 4343),
    Conn(-1, V6, UDP, Addr("::", 5353), (), "NONE", 101),
]
NAMES = {101: "msedge.exe", 202: "python.exe", 4343: "planted-secret-tool.exe", 4: "system"}
RANGE = b"\r\nProtocol tcp Dynamic Port Range\r\n---------------------------------\r\nStart Port      : 49152\r\n" \
        b"Number of Ports : 16384\r\n"
EXCLUDED = (b"\r\nProtocol tcp Port Exclusion Ranges\r\n\r\nStart Port    End Port\r\n----------    --------\r\n"
            b"      1462        1462\r\n     50000       50059     *\r\n     65500       65600\r\n\r\n* - Administered "
            b"port exclusions.\r\n")


def _event(provider: str, number: int, stamp: str) -> str:
    return (f"<Event xmlns='http://schemas.microsoft.com/win/2004/08/events/event'><System><Provider Name='{provider}' "
            f"Guid='{{2f07e2ee-15db-40f1-90ef-9d7ba282188a}}'/><EventID Qualifiers='16384'>{number}</EventID>"
            f"<TimeCreated SystemTime='{stamp}'/><Computer>planted-host</Computer></System><EventData>"
            "<Data>203.0.113.77</Data><Data>C:\\Users\\planted-user\\x</Data></EventData></Event>")


EVENTS = (_event("Tcpip", 4231, "2026-12-06T11:07:15.1234567Z") + _event("Planted-Provider", 1, "2026-12-06T11:06:00Z")
          + _event("Tcpip", 4231, "2026-12-06T11:05:00.0Z") + _event("AFD", 16001, "2026-12-06T11:00:17.0Z")
          ).encode("utf-8")  # as wevtutil gives them (/rd:true): the newest first
AT = datetime(2026, 12, 6, 11, 7, 17, tzinfo=timezone.utc)


def _planted(monkeypatch, **parts):
    """The readers replaced by the planted data (or by what `parts` gives: a value, or an error to raise)."""
    given = {"connections": ROWS, "names": NAMES, "nonpaged": 4321.4,
             "outputs": {"range": RANGE, "excluded": EXCLUDED, "events": EVENTS}, **parts}

    def reader(name):
        def read(*args):
            if isinstance(given[name], Exception):
                raise given[name]
            return given[name]
        return read
    monkeypatch.setattr(socket_snapshot, "connections", reader("connections"))
    monkeypatch.setattr(socket_snapshot, "process_names", reader("names"))
    monkeypatch.setattr(socket_snapshot, "nonpaged_mb", reader("nonpaged"))
    monkeypatch.setattr(socket_snapshot, "start", reader("outputs"))  # "started": each output, or its error
    monkeypatch.setattr(socket_snapshot, "collect", lambda started, end: started)


def _found(text: str, planted: bool = True) -> dict:
    """How many of what must never come out `text` holds: address forms, this user's name, the home folder or a users'
    folder, this PC's name; with `planted`, also the planted texts and the planted connections' ports (as numbers).
    Counts only, for the asserts: pytest prints a failed assert's operands as well as its message, and this user's
    name, home and host are among what is looked for."""
    lower, user, host = text.lower(), getpass.getuser().lower(), socket.gethostname().lower()
    found = {"addresses": len(IPV4.findall(text)) + len(IPV6.findall(text)),
             "user name": lower.count(user) if len(user) >= 3 else 0,
             "home": lower.count(str(Path.home()).lower()) + lower.count("\\users\\"),
             "host name": lower.count(host) if len(host) >= 3 else 0}
    if planted:
        found["planted texts"] = sum(text.count(item) for item in PLANTED_TEXTS)
        found["planted ports"] = len(set(re.findall(r"\d+", text)) & {str(p) for p in PLANTED_PORTS})
    return found


def _checked(text: str, planted: bool = True) -> str:
    """`text`, once it holds no address form, no user name, no home, not this PC's name and, with `planted`, none of
    the planted texts or of the planted connections' ports as a number (`_found`: counts only, in the assert too).
    Called on a text before any other assert of it: a text that fails is dropped before the assert, so neither this
    frame's arguments (pytest prints them in any failure) nor `-l`'s locals show it, and it is never bound in the
    caller's frame."""
    found = _found(text, planted)
    if found != dict.fromkeys(found, 0):
        text = None
    assert found == dict.fromkeys(found, 0)
    return text


def _shape(out: dict) -> dict:
    """Each command's answer as (its type's name, its length if bytes, a CommandFailed's exit code): all that an
    assert may show of a command's answer, never its bytes (wevtutil's XML names this PC, `<Computer>`, and holds the
    events' data)."""
    return {name: (type(value).__name__, len(value) if isinstance(value, bytes) else
                   value.code if isinstance(value, socket_snapshot.CommandFailed) else None)
            for name, value in out.items()}


def _answer_problems(out: dict) -> list:
    """What is wrong with the commands' answers (test_the_commands_are_accepted_here): a part missing or not bytes (its
    shape), netsh's range or excluded table that does not parse, wevtutil's answer that does not parse or is neither
    empty nor XML events (the parser's error type and the answer's length). Part names, type names, exit codes, counts
    and lengths only, never an answer's bytes: the test asserts on this list and prints it when it fails."""
    shape = _shape(out)
    problems = [("parts", sorted(out))] if sorted(out) != ["events", "excluded", "range"] else []
    problems += [(name, *shape[name]) for name in sorted(out) if shape[name][0] != "bytes"]
    if problems:
        return problems
    try:
        start, size = socket_snapshot._range(out["range"].decode("latin-1"))
    except Exception as error:  # noqa: BLE001
        return [("range", type(error).__name__, len(out["range"]))]
    try:
        excluded = socket_snapshot._excluded(out["excluded"].decode("latin-1"), start, size)
        if not 0 <= excluded <= size:
            problems.append(("excluded", excluded, "of", size))
    except Exception as error:  # noqa: BLE001
        problems.append(("excluded", type(error).__name__, len(out["excluded"])))
    try:
        socket_snapshot._events(out["events"].decode("utf-8", "replace"))
    except Exception as error:  # noqa: BLE001
        problems.append(("events", type(error).__name__, len(out["events"])))
    if out["events"].strip() and b"<Event" not in out["events"]:
        problems.append(("events", "not XML events", len(out["events"])))
    return problems


def _local(stamp: str) -> str:
    return datetime.fromisoformat(stamp.replace("Z", "+00:00")).astimezone().strftime("%H:%M:%S")


def test_counts_from_planted_data_and_nothing_else(monkeypatch):
    """Every part counted from planted rows and outputs, each with its label; owners in kinds (a planted process name
    is "other", process 0 "none", process 4 "system"); the dynamic range's ports in use (IPv4 and IPv6 apart, the
    listening one counted, ports below the range not), the range's size and its excluded ports (50000-50059 and
    65500-65535: 96); the events grouped by provider and id, newest first, a provider not asked for as "other"; and
    none of the planted addresses, ports, names, host or paths."""
    _planted(monkeypatch)
    text = _checked(socket_snapshot.render(socket_snapshot.read(), "a test's words", AT, 0.25))
    lines = text.splitlines()
    assert lines[0] == (f"socket snapshot at {AT.astimezone():%H:%M:%S} (a test's words), read in 0.25 s; counts only, "
                        "no address or port:")
    assert lines[1:] == [
        "  TCP by state: ESTABLISHED 3, LISTEN 2, TIME_WAIT 2, CLOSE_WAIT 1; all 8",
        "  TCP by owner: python 2 (ESTABLISHED 1, LISTEN 1), none 2 (TIME_WAIT 2), "
        "other 2 (CLOSE_WAIT 1, ESTABLISHED 1), edge 1 (ESTABLISHED 1), system 1 (LISTEN 1)",
        "  TCP loopback: 4, of them TIME_WAIT 2",
        "  dynamic TCP ports: in use IPv4 3, IPv6 1; the range 16384 ports, 96 of them excluded",
        "  UDP sockets by owner: edge 1, other 1; all 2",
        "  non-paged pool: 4321 MB",
        f"  System log, Tcpip/AFD/resource exhaustion, last {socket_snapshot.EVENT_MINUTES} min: "
        f"Tcpip 4231 x2 (newest {_local('2026-12-06T11:07:15Z')}, 2 s before), "
        f"other 1 x1 (newest {_local('2026-12-06T11:06:00Z')}, 77 s before), "
        f"AFD 16001 x1 (newest {_local('2026-12-06T11:00:17Z')}, 420 s before)"]


def test_a_part_that_fails_names_only_its_error_s_type(monkeypatch):
    """Readers that fail with an address or a path in their message: each part says "not read (<type>)" and goes on;
    the dynamic ports fall back to Windows' default range, said so; no message gets out."""
    _planted(monkeypatch, names=PermissionError(r"C:\Users\planted-user\denied"),
             nonpaged=OSError("203.0.113.77:61234 refused"),
             outputs={"range": FileNotFoundError(r"C:\Users\planted-user\netsh.exe"),
                      "excluded": EXCLUDED, "events": TimeoutError("planted-host:4242")})
    text = _checked(socket_snapshot.render(socket_snapshot.read(), "why", AT, 1.0))
    assert "  TCP by owner: not read (PermissionError)" in text
    assert "  UDP sockets by owner: not read (PermissionError)" in text
    assert "  non-paged pool: not read (OSError)" in text
    assert ("  dynamic TCP ports: in use IPv4 3, IPv6 1; the range not read (FileNotFoundError), Windows' default of "
            "16384 ports assumed") in text
    assert "last 10 min: not read (TimeoutError)" in text
    assert "  TCP by state: ESTABLISHED 3" in text  # read
    _planted(monkeypatch, connections=OSError("203.0.113.77 and 2001:db8:4:5::7"))
    text = _checked(socket_snapshot.render(socket_snapshot.read(), "why", AT, 1.0))
    assert [line.split(": ", 1)[1] for line in text.splitlines()[1:6]] == ["not read (OSError)"] * 5


def test_a_command_that_fails_is_not_read(monkeypatch):
    """A command that ends with an exit code other than 0 (wevtutil's and netsh's way to fail: a message on stderr,
    nothing on stdout) is its part's error, named by the code only, never read as an empty answer: the System log's
    line says "not read (exit code N)", not "none"; netsh's excluded ranges likewise, not "0 of them excluded", and
    an answer of exit code 0 without netsh's table is not read either. The command's stderr (a planted path here)
    never gets in. An empty answer of wevtutil with exit code 0 is "none" (no event matched)."""
    planted = r"C:\Users\planted-user\wevtutil 203.0.113.77"
    out = socket_snapshot.run_all({
        "bad": [sys.executable, "-c", f"import sys; sys.stderr.write({planted!r}); sys.exit(15)"],
        "good": [sys.executable, "-c", "print(5)"]}, 30.0)
    shape = _shape(out)
    assert (shape["bad"], shape["good"][0]) == (("CommandFailed", 15), "bytes")
    assert out["good"].strip() == b"5"
    _planted(monkeypatch, outputs={"range": RANGE, "excluded": out["bad"],
                                   "events": socket_snapshot.CommandFailed(15001)})
    text = _checked(socket_snapshot.render(socket_snapshot.read(), "why", AT, 1.0))
    assert ("  dynamic TCP ports: in use IPv4 3, IPv6 1; the range 16384 ports, the excluded ones not read "
            "(exit code 15)") in text
    assert text.endswith(f"last {socket_snapshot.EVENT_MINUTES} min: not read (exit code 15001)")
    _planted(monkeypatch, outputs={"range": socket_snapshot.CommandFailed(1), "excluded": EXCLUDED, "events": b""})
    text = _checked(socket_snapshot.render(socket_snapshot.read(), "why", AT, 1.0))
    assert ("  dynamic TCP ports: in use IPv4 3, IPv6 1; the range not read (exit code 1), Windows' default of 16384 "
            "ports assumed") in text
    assert text.endswith(f"last {socket_snapshot.EVENT_MINUTES} min: none")
    _planted(monkeypatch, outputs={"range": RANGE, "excluded": b"", "events": EVENTS})
    text = _checked(socket_snapshot.render(socket_snapshot.read(), "why", AT, 1.0))
    assert "the range 16384 ports, the excluded ones not read (ValueError)" in text


def _pings(started: dict) -> list:
    """The ping.exe children of the started commands that still run (psutil; a process that ends meanwhile is
    skipped)."""
    import psutil
    found = []
    for process in started.values():
        with contextlib.suppress(psutil.Error, AttributeError):  # ended, or a start's error in place of its Popen
            for child in psutil.Process(process.pid).children():
                with contextlib.suppress(psutil.Error):
                    if child.name().lower() == "ping.exe":
                        found.append(child)
    return found


@pytest.mark.skipif(os.name != "nt", reason="cmd and ping: Windows'")
def test_the_commands_are_bounded_also_when_a_killed_one_holds_its_pipe(monkeypatch):
    """collect(): commands not ended by their deadline are killed and waited for KILL_WAIT s more in all, not each:
    here two whose child (ping) inherits the output pipe and keeps it open after the kill, as a command's own child
    could. The waits after the kills are read where they are asked (the time each `read_by` and each `wait` with a
    timeout after a `kill` is given): for each killed command its reader, then its own end (a killed command is
    awaited also while its child holds the pipe), together at most KILL_WAIT, and 0.01 s per killed command for the
    clock (before, 2 s each). The clock checks that the held pipes used the kill wait (at least the deadline and 0.9
    KILL_WAIT) and, loosely, that it ended (under 4 s: before, at least 4.5 s). The commands and their children are
    ended afterwards, also when a check failed before collect() ran: a command still running is suspended first, so
    it starts nothing after its children are listed (a killed command's children are no longer found by their parent:
    those are the pings found before)."""
    import psutil
    hold = ["cmd.exe", "/d", "/c", "ping -n 60 -w 1000 127.0.0.1"]
    started = socket_snapshot.start({"one": hold, "two": hold})
    pings, kills, waits = [], [], []
    real_kill, real_read_by, real_wait = subprocess.Popen.kill, socket_snapshot.Command.read_by, subprocess.Popen.wait

    def kill(self):
        kills.append(self)
        return real_kill(self)

    def read_by(self, end):
        if any(self is killed for killed in kills):
            waits.append(("read", max(0.0, end - time.monotonic())))
        return real_read_by(self, end)

    def wait_for(self, timeout=None):  # a reader's own wait (no timeout) is not collect()'s
        if timeout is not None and any(self is killed for killed in kills):
            waits.append(("end", timeout))
        return real_wait(self, timeout)
    try:
        wait = time.monotonic() + 10
        while len(pings) < 2 and time.monotonic() < wait:  # each cmd's ping, once it runs (not its conhost)
            pings = _pings(started)
            time.sleep(0.05)
        assert ([type(p).__name__ for p in started.values()], len(pings)) == (["Command", "Command"], 2)
        with monkeypatch.context() as patched:  # only collect()'s own calls are recorded
            patched.setattr(subprocess.Popen, "kill", kill)
            patched.setattr(socket_snapshot.Command, "read_by", read_by)
            patched.setattr(subprocess.Popen, "wait", wait_for)
            begun = time.monotonic()
            out = socket_snapshot.collect(started, begun + 0.5)
            took = time.monotonic() - begun
        assert _shape(out) == {"one": ("TimeoutExpired", None), "two": ("TimeoutExpired", None)}
        killed = len(kills)  # a count in the asserts (pytest prints a call's argument: Popen's repr holds its command)
        assert (killed, [kind for kind, _ in waits]) == (2, ["read", "end", "read", "end"])
        assert sum(t for _, t in waits) <= socket_snapshot.KILL_WAIT + 0.01 * killed, waits  # before: 2 s each
        assert took >= 0.5 + socket_snapshot.KILL_WAIT * 0.9, took  # the pipes were held: the kill wait was used
        assert took < 4.0, took
    finally:  # each running command suspended and its children listed; all of them killed, the commands reaped
        children = list(pings)
        for process in started.values():
            with contextlib.suppress(psutil.Error, AttributeError):
                command = psutil.Process(process.pid)
                command.suspend()
                children += command.children(recursive=True)
        for child in children:
            with contextlib.suppress(psutil.Error):
                child.kill()
        for process in started.values():
            with contextlib.suppress(Exception):
                process.kill()
            with contextlib.suppress(Exception):
                process.reader.join(10)  # its reader ends with the pipe's last holder, after reaping the command


def test_it_never_raises(monkeypatch):
    """A snapshot that fails as a whole is one line naming the error's type; rows of the wrong shape make their parts
    say "not read"; once() never raises either."""
    def broken():
        raise RuntimeError("203.0.113.77 planted")
    monkeypatch.setattr(socket_snapshot, "read", broken)
    assert socket_snapshot.take("why") == "socket snapshot: not taken (RuntimeError)"
    monkeypatch.undo()
    _planted(monkeypatch, connections=[object()], names="not a dict", nonpaged="x",
             outputs={"range": b"no numbers", "excluded": None, "events": 5})
    text = _checked(socket_snapshot.render(socket_snapshot.read(), "why", AT, 0.0))
    assert (len(text.splitlines()), text.count("not read (")) == (1 + len(LABELS), len(LABELS))
    monkeypatch.setattr(socket_snapshot, "WINDOWS", True)
    monkeypatch.setattr(socket_snapshot, "_last", socket_snapshot._NOT_YET)
    monkeypatch.setattr(socket_snapshot, "current_test", lambda: 1 / 0)
    assert socket_snapshot.once("why") == "socket snapshot: not taken (ZeroDivisionError)"


def test_once_per_test_and_only_on_windows(monkeypatch):
    """once(): the first call of a test takes a snapshot, a second in the same test (any phase) none, another test's
    first one again; outside pytest the first call too; a caller's own key for the test counts as the test, also
    without PYTEST_CURRENT_TEST; elsewhere than on Windows nothing is taken."""
    taken = []
    monkeypatch.setattr(socket_snapshot, "take", lambda why: taken.append(why) or f"snapshot {len(taken)}")
    monkeypatch.setattr(socket_snapshot, "_last", socket_snapshot._NOT_YET)
    monkeypatch.setattr(socket_snapshot, "WINDOWS", True)
    calls = []
    for current in ("tests/test_a.py::test_one[x] (setup)", "tests/test_a.py::test_one[x] (call)",
                    "tests/test_a.py::test_two (call)", "tests/test_a.py::test_two (teardown)", None, None):
        if current is None:
            monkeypatch.delenv("PYTEST_CURRENT_TEST", raising=False)
        else:
            monkeypatch.setenv("PYTEST_CURRENT_TEST", current)
        calls.append(socket_snapshot.once(f"why {len(calls)}"))
    assert calls == ["snapshot 1", None, "snapshot 2", None, "snapshot 3", None]
    assert taken == ["why 0", "why 2", "why 4"]
    # the caller's own key (browser_hosts' node id) holds also where PYTEST_CURRENT_TEST is gone (a teardown's flush)
    monkeypatch.setenv("PYTEST_CURRENT_TEST", "tests/test_a.py::test_four (call)")
    assert socket_snapshot.once("why 6") == "snapshot 4"
    monkeypatch.delenv("PYTEST_CURRENT_TEST")
    assert socket_snapshot.once("why 7", test="tests/test_a.py::test_four") is None  # the same test's teardown
    assert socket_snapshot.once("why 8", test="tests/test_a.py::test_five") == "snapshot 5"  # the next test's own
    assert socket_snapshot.once("why 9", test=None) == "snapshot 6"  # between two tests
    assert taken[3:] == ["why 6", "why 8", "why 9"]
    monkeypatch.setattr(socket_snapshot, "WINDOWS", False)
    monkeypatch.setenv("PYTEST_CURRENT_TEST", "tests/test_a.py::test_three (call)")
    assert socket_snapshot.once("why") is None and len(taken) == 6


@pytest.mark.parametrize("error, text, expected", [
    (OSError(10055, "no buffer space", None, 10055), "", True),
    (OSError(10054, "reset", None, 10054), "", False),
    (RuntimeError("wrapped"), "", False),
    (None, "its thread ended with OSError(10055, 'Nie można przeprowadzić operacji', None, 10055, None)", True),
    (None, "OSError: [WinError 10055] An operation on a socket could not be performed", True),
    (None, "Page.goto: net::ERR_NO_BUFFER_SPACE at http://127.0.0.1:9/", True),  # a made-up port
    (None, "WSAENOBUFS", True),
    (None, "the server on port 10055 ended before it started", False),
    (None, "OSError(100550, 'other')", False),
], ids=["error-10055", "error-10054", "other-error", "repr-localised", "winerror-text", "edge-text", "wsaenobufs",
        "port-10055", "errno-100550"])
def test_met_knows_the_error_and_not_a_port(error, text, expected):
    """met(): the error object (winerror or errno 10055, also as the cause of another error) or a text naming it in
    one of its forms; a bare 10055 (a port) is not it."""
    assert socket_snapshot.met(error, text) is expected
    if error is not None:
        try:
            try:
                raise error
            except Exception as inner:
                raise RuntimeError("the start failed") from inner
        except RuntimeError as outer:
            assert socket_snapshot.met(outer) is expected


def test_a_command_that_hangs_is_cut_at_the_deadline():
    """run_all(): the commands run side by side, each read from its start; one that has not ended by the deadline is
    killed and its part is the timeout, the others' output kept whatever their place after it, all within a margin
    that only catches a hang. The hanging one comes first, so the others are taken only once the deadline has passed:
    the quick one (a Python start: 0.05-0.08 s here) ended long before; the large one writes more than its pipe's
    buffer, then waits 0.5 s, so it ends only if it was read while it ran (read one after another, a command taken
    after the deadline had 0.05 s and lost its part on a busy runner: docs/known-bugs.md, 2026-12-09). The deadline
    is 5 s, so a saturated runner still runs both to their end; the sleeper's 120 s are cut either way. The sleeper is
    not left running: no process of it among this one's descendants within 10 s (a killed process is listed a little
    longer, as Windows ends it after the kill returned). The commands run on the base interpreter, which starts no
    process of its own (a venv's python.exe on Windows is a launcher that runs the interpreter as its child: killed,
    the launcher leaves that child to end later, out of this process's tree)."""
    import psutil
    python = getattr(sys, "_base_executable", None) or sys.executable
    slow = [python, "-c", "import time; time.sleep(120)  # planted-sleeper"]
    quick = [python, "-c", "print(5)"]
    large = [python, "-c", f"import sys, time; sys.stdout.write('5' * {2 ** 20}); sys.stdout.flush(); time.sleep(0.5)"]
    started = time.monotonic()
    out = socket_snapshot.run_all({"slow": slow, "quick": quick, "large": large}, 5.0)
    assert time.monotonic() - started < 30
    assert {name: (kind, size if name == "large" else None) for name, (kind, size) in _shape(out).items()} == {
        "slow": ("TimeoutExpired", None), "quick": ("bytes", None), "large": ("bytes", 2 ** 20)}
    assert out["quick"].strip() == b"5"
    end = time.monotonic() + 10
    while True:
        left = []
        for child in psutil.Process().children(recursive=True):
            with contextlib.suppress(psutil.Error):  # ended meanwhile
                left += [child.pid] if "planted-sleeper" in " ".join(child.cmdline()) else []
        if not left or time.monotonic() >= end:
            break
        time.sleep(0.05)
    assert not left


@pytest.mark.skipif(os.name != "nt", reason="the commands are Windows'")
def test_the_commands_are_accepted_here():
    """Each command of commands() ends with exit code 0 on this system and its answer parses: netsh's range and its
    excluded ranges' table, wevtutil's XML (none or some events). A broken query (wevtutil's exit code 15001) fails
    here. A generous deadline: the hook's own is tested above. A failure shows only what is wrong, by part name, type,
    exit code and length (`_answer_problems`), never an answer: wevtutil's XML names this PC and holds the events'
    data, and the answers are kept in no local of this test's frame (`--showlocals`)."""
    problems = _answer_problems(socket_snapshot.run_all(socket_snapshot.commands(), 30.0))
    assert not problems, problems


# Planted answers that do not parse, each holding what must never be printed
NOT_A_RANGE = b"<Computer>planted-host</Computer>"
NOT_A_TABLE = b"C:\\Users\\planted-user 203.0.113.77"
NOT_XML = b"planted-host: 203.0.113.77 C:\\Users\\planted-user\\x"
BAD_TIME = (b"<Event><System><Provider Name='Tcpip'/><EventID>4231</EventID><TimeCreated SystemTime='planted-host'/>"
            b"<Computer>planted-host</Computer></System><EventData><Data>203.0.113.77</Data></EventData></Event>")


@pytest.mark.parametrize("outputs, problems", [
    ({"range": RANGE, "excluded": EXCLUDED, "events": EVENTS}, []),
    ({"range": RANGE, "excluded": EXCLUDED, "events": b""}, []),
    ({"range": socket_snapshot.CommandFailed(1), "excluded": EXCLUDED, "events": EVENTS},
     [("range", "CommandFailed", 1)]),
    ({"range": RANGE, "excluded": subprocess.TimeoutExpired("netsh", 1.2), "events": FileNotFoundError("x")},
     [("events", "FileNotFoundError", None), ("excluded", "TimeoutExpired", None)]),
    ({"range": RANGE, "events": EVENTS}, [("parts", ["events", "range"])]),
    ({"range": NOT_A_RANGE, "excluded": EXCLUDED, "events": EVENTS}, [("range", "ValueError", len(NOT_A_RANGE))]),
    ({"range": RANGE, "excluded": NOT_A_TABLE, "events": EVENTS}, [("excluded", "ValueError", len(NOT_A_TABLE))]),
    ({"range": RANGE, "excluded": EXCLUDED, "events": NOT_XML}, [("events", "not XML events", len(NOT_XML))]),
    ({"range": RANGE, "excluded": EXCLUDED, "events": BAD_TIME}, [("events", "ValueError", len(BAD_TIME))]),
], ids=["events", "no-events", "range-failed", "timeout-and-start-error", "part-missing", "range-unparsed",
        "excluded-unparsed", "events-not-xml", "events-unparsed"])
def test_the_commands_check_names_what_is_wrong_and_shows_no_answer(outputs, problems):
    """test_the_commands_are_accepted_here's check, on planted answers (holding a planted host, event data, address
    and path): each wrong part is named by its name, type, exit code and length only, and what that test prints of a
    failure (its problems, as the assert's message and operand) holds nothing of an answer."""
    found = _answer_problems(outputs)
    assert found == problems
    _checked(repr(found))
    assert not re.search(r"(?i)Computer|EventData|<Data|<Event\b|Provider|Tcpip|planted", repr(found))


@pytest.mark.skipif(os.name != "nt", reason="the snapshot is Windows'")
def test_a_real_snapshot_holds_the_counts_and_no_address(monkeypatch):
    """This PC's snapshot: a header and a line per part with its label, every part read (the pool in MB, the System
    log's line "none" or its events: never "not read"), no address form, no user name, no home, not this PC's name.
    That is checked first and in counts only (`_checked`), and a text that fails it is never bound in this frame, so
    `-l` does not show it either; the later asserts show the text when they fail, and it is printed only once every
    check has passed. The commands get a generous deadline here, so a loaded PC does not cut them (the deadline is
    tested above)."""
    monkeypatch.setattr(socket_snapshot, "DEADLINE", 20.0)
    started = time.monotonic()
    text = _checked(socket_snapshot.take("a test's own"), planted=False)
    seconds = time.monotonic() - started
    lines = text.splitlines()
    assert lines[0].startswith("socket snapshot at ") and "(a test's own), read in " in lines[0]
    assert [line.split(": ", 1)[0].strip() for line in lines[1:]] == LABELS
    assert "not read" not in text and "assumed" not in text
    assert re.fullmatch(r"  non-paged pool: \d+ MB", lines[LABELS.index("non-paged pool") + 1])
    assert re.fullmatch(r"  System log, [^:]+: (none|(\S+ \d+ x\d+ \(newest \d\d:\d\d:\d\d, \d+ s before\)(, )?)+)",
                        lines[-1])
    assert "TIME_WAIT" in text or "ESTABLISHED" in text
    print(f"{seconds:.2f} s\n{text}")
