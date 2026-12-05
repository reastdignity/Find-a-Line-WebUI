"""tests/edge_timeline.py without a browser (they run on Linux too): the recorder on a tiny ASGI app, the summary on
made-up records (a healthy launch, one stopped at the ceiling, one without a poll, two scripts' polls), run_edge
with this Python in place of Edge (its stdout returned; at a 2 s ceiling TimeoutExpired raised, the block printed,
the child ended and its own child left alone), the raw JSON only with FINDALINE_EDGE_TIMELINE."""

import asyncio
import gzip
import json
import os
import subprocess
import sys
import time

import psutil
import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import edge_timeline as et  # noqa: E402


def _call(app, path, query=b""):
    """One request through the ASGI app; the messages it sent."""
    sent = []

    async def receive():
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(message):
        sent.append(message)

    scope = {"type": "http", "method": "GET", "path": path, "query_string": query, "headers": []}
    asyncio.run(app(scope, receive, send))
    return sent


async def _answer(scope, receive, send):
    if scope["path"] == "/boom":
        raise RuntimeError("boom")
    await send({"type": "http.response.start", "status": 404 if scope["path"] == "/missing" else 200, "headers": []})
    await send({"type": "http.response.body", "body": b"x", "more_body": True})
    await send({"type": "http.response.body", "body": b"y"})


def test_recorder_keeps_start_end_status_and_only_stubs_queries():
    recorder = et.Recorder()
    app = recorder.wrap(_answer)
    before = time.monotonic()
    assert len(_call(app, "/runs/view3dtest/stubs.js", b"poll=abc-1&p=0&f=3")) == 3  # every message forwarded
    _call(app, "/missing", b"token=secret-token-123")
    with pytest.raises(RuntimeError):
        _call(app, "/boom", b"token=secret-token-123")
    first, missing, boom = recorder.requests()
    assert before <= first.start <= first.end and first.status == 200
    assert first.query == "poll=abc-1&p=0&f=3" and first.path == "/runs/view3dtest/stubs.js"
    assert missing.status == 404 and missing.query is None
    assert boom.end is not None and boom.status is None  # ended by the raise
    assert "secret-token-123" not in repr(recorder.requests())


def test_recorder_passes_lifespan_and_keeps_a_request_open():
    recorder = et.Recorder()
    seen = []

    async def app(scope, receive, send):
        seen.append(scope["type"])
        if scope["type"] == "http":
            await send({"type": "http.response.start", "status": 200, "headers": []})
            await asyncio.sleep(3600)  # never answers its body

    wrapped = recorder.wrap(app)

    async def main():
        await wrapped({"type": "lifespan"}, None, None)
        task = asyncio.ensure_future(wrapped({"type": "http", "path": "/held", "query_string": b""}, None,
                                             lambda m: asyncio.sleep(0)))
        await asyncio.sleep(0.05)
        open_now = recorder.requests()
        task.cancel()
        return open_now

    open_now = asyncio.run(main())
    assert seen == ["lifespan", "http"]
    assert len(open_now) == 1 and open_now[0].end is None and open_now[0].status == 200
    assert recorder.requests()[0].end is not None  # the cancelled call ended it


T0 = 1000.0


def _poll(t, pid, n, p, f="", r="", tiles="", d="", v=0, end=0.01):
    query = f"poll={pid}-{n}&p={p}&f={f}&r={r}&t={tiles}&d={d}&v={v}"
    return et.Request(T0 + t, T0 + t + end, "/runs/view3dtest/stubs.js", query, 200)


def _get(t, path, end=0.3, status=200):
    return et.Request(T0 + t, None if end is None else T0 + t + end, path, None, status)


def _healthy():
    reqs = [_get(0.5, "/runs/view3dtest/index.html"), et.Request(T0 + 0.6, T0 + 0.61, "/runs/view3dtest/stubs.js", "", 200),
            _get(2.0, "/api/patch", end=1.0)]
    reqs += [_get(5 + i, f"/runs/view3dtest/ring/12/{i}/1.png") for i in range(4)]
    reqs += [_get(6 + i, f"/runs/view3dtest/img/14/{i}/1.png", status=404 if i == 0 else 200) for i in range(3)]
    n = 0
    for i in range(40):  # script A: one poll a second, two requests each
        for _ in range(2):
            n += 1
            reqs.append(_poll(1 + i, "k3j9x2", n, i, f=str(i), r="loaded" if i >= 30 else "loading", tiles="4", d="1",
                              v=i * 150))
    reqs.append(_poll(3, "zz81qq", 1, 0))  # script B
    reqs.append(_poll(4, "zz81qq", 2, 1))
    reqs.append(et.Request(T0 + 41, T0 + 41.01, "/runs/view3dtest/stubs.js", "mark=result&v=9000", 200))
    stamps = {"start": T0, "popen": T0 + 0.1, "ended": T0 + 45, "return": T0 + 45.2, "root_ended": T0 + 44.9}
    return reqs, stamps


def test_summary_of_a_healthy_launch():
    reqs, stamps = _healthy()
    cpu = {"kinds": {"browser": 2.0, "gpu-process": 30.0, "renderer": 20.0}, "pytest": 5.0, "samples": 5, "left": 0}
    text = et.summary("full-None", reqs, stamps, cpu, {"kinds": {"browser": 1}, "total": 1, "under_basetemp": 0},
                      (4, 2))
    lines = text.splitlines()
    assert lines[0] == "EDGE-TIMELINE full-None 45.2 s" and lines[-1] == "EDGE-TIMELINE end"
    assert "Edge started 0.1, first request 0.5, patch asked 2.0 answered 3.0, loaded 31.0, result 41.0" in text
    assert "kill -, Edge's process ended 44.9, Edge's end (pipes closed) 45.0, return 45.2" in text
    assert "ring tiles: first 5.0 last end 8.3, 4 requests, 0 not 200" in text
    assert "imagery: first 6.0 last end 8.3, 3 requests, 1 not 200" in text
    assert "polls A: 80 requests, 39 completed, last at 40.0: p=39 f=39 r=loaded t=4 d=1 v=5850" in text
    assert "polls B: 2 requests, 1 completed" in text
    assert "k3j9x2" not in text and "zz81qq" not in text
    assert ["gpu-process", "30.0", "16.6", "%"] in [line.split() for line in lines]
    assert ["pytest", "5.0", "2.8", "%"] in [line.split() for line in lines]
    assert "open at Edge's end (45.0): 0" in text
    assert all(len(line) <= 120 for line in lines) and text.isascii()
    phase = next(line for line in lines if line.startswith("loaded -> result"))
    assert phase.split()[3:] == ["10.0", "10", "1.00", "2.0"], phase  # 10 s, 10 polls, 20 requests
    assert sum(1 for line in lines if line[:4].strip().isdigit()) == 1  # one minute


def test_summary_of_a_launch_stopped_at_the_ceiling():
    reqs = [_get(0.5, "/runs/view3dtest/index.html"), _get(2.0, "/api/patch", end=1.0),
            _poll(3, "aaa", 1, 0, f="1", r="loading"), _poll(4, "aaa", 2, 1, f="2", r="loading"),
            _get(5, "/runs/view3dtest/ring/12/1/1.png", end=None), _get(6, "/api/slow", end=30.0)]
    reqs[3] = reqs[3]._replace(end=None)
    reqs.append(_get(125.5, "/late", end=None))  # asked between the kill and the process's end: not open at the kill
    stamps = {"start": T0, "popen": T0 + 0.1, "kill": T0 + 125, "ended": T0 + 126, "return": T0 + 126.5}
    text = et.summary("phone-None", reqs, stamps, {"kinds": {}, "pytest": None, "samples": 0, "left": 3}, None,
                      (8, 4))
    assert "result -" in text and "loaded -" in text and "kill 125.0" in text
    assert "open at the kill (125.0): 2" in text and "open /late" not in text
    assert "  open /runs/view3dtest/stubs.js for 121.0 s" in text and "  open /runs/view3dtest/ring/12/1/1.png for 120.0 s" in text
    assert "over 10 s: 1" in text and "  slow /api/slow 30.0 s" in text
    assert "cpu: 0 samples, 3 of Edge's processes alive at return" in text and "msedge.exe before: -" in text
    minutes = [line for line in text.splitlines() if line[:4].strip().isdigit()]
    assert len(minutes) == 3 and float(minutes[2].split()[3]) == pytest.approx(122.0)  # the last poll to Edge's end


def test_summary_without_a_poll():
    stamps = {"start": T0, "popen": T0 + 0.1, "ended": T0 + 0.2, "return": T0 + 0.3}
    text = et.summary("", [], stamps)
    assert "polls: none" in text and "first request -" in text and text.endswith("EDGE-TIMELINE end")
    text = et.summary("x", [_get(0.1, "/")], {"start": T0, "return": T0})
    assert text.startswith("EDGE-TIMELINE x 0.0 s")


def test_run_edge_returns_stdout(capsys):
    out = et.run_edge([sys.executable, "-c", "print('hello ring')"], 60, et.Recorder(), "plain")
    assert out == "hello ring\n"
    printed = capsys.readouterr().out
    assert "EDGE-TIMELINE plain " in printed and printed.rstrip().endswith("EDGE-TIMELINE end")
    assert "kill -" in printed


def test_run_edge_at_the_ceiling_kills_only_its_child(tmp_path, capsys):
    pids = tmp_path / "pids.txt"
    child = (
        "import subprocess, sys, time, os\n"
        "g = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(120)'], stdin=subprocess.DEVNULL,\n"
        "                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)\n"
        f"open({str(pids)!r}, 'w').write(f'{{os.getpid()}} {{g.pid}}')\n"
        "print('started', flush=True)\n"
        "time.sleep(120)\n")
    grandchild = None
    try:
        start = time.monotonic()
        with pytest.raises(subprocess.TimeoutExpired):
            et.run_edge([sys.executable, "-c", child], 2, et.Recorder(), "ceiling")
        assert time.monotonic() - start < 60
        me, grandchild = map(int, pids.read_text().split())
        printed = capsys.readouterr().out
        assert "EDGE-TIMELINE ceiling " in printed and "EDGE-TIMELINE end" in printed and "kill 2." in printed
        assert not psutil.pid_exists(me) or psutil.Process(me).status() == psutil.STATUS_ZOMBIE
        assert psutil.Process(grandchild).is_running()  # run_edge ends only the process it started
    finally:
        if grandchild is None and pids.exists():
            grandchild = int(pids.read_text().split()[1])
        if grandchild is not None:
            try:
                psutil.Process(grandchild).kill()
            except psutil.NoSuchProcess:
                pass


def test_raw_records_only_with_the_variable(tmp_path, monkeypatch):
    folder = tmp_path / "timeline"
    monkeypatch.delenv("FINDALINE_EDGE_TIMELINE", raising=False)
    et.run_edge([sys.executable, "-c", "print(1)"], 60, et.Recorder(), "full-None")
    assert not folder.exists() and not list(tmp_path.iterdir())
    monkeypatch.setenv("FINDALINE_EDGE_TIMELINE", str(folder))
    et.run_edge([sys.executable, "-c", "print(1)"], 60, et.Recorder(), "full/edges")
    et.run_edge([sys.executable, "-c", "print(1)"], 60, et.Recorder(), "full/edges")
    files = sorted(p.name for p in folder.iterdir())
    assert files == ["full_edges-1.json.gz", "full_edges-2.json.gz"]
    with gzip.open(folder / files[0], "rt", encoding="utf-8") as f:
        raw = json.load(f)
    assert raw["label"] == "full/edges" and {"start", "popen", "ended", "return"} <= set(raw["stamps"])
    assert raw["samples"] and raw["requests"] == []


def _phases(text):
    """The phase table's rows: name -> (seconds, polls done, requests/poll as printed)."""
    lines = text.splitlines()
    start = next(i for i, line in enumerate(lines) if line.startswith("phase "))
    rows = {}
    for line in lines[start + 1:]:
        if line.startswith("open at"):
            break
        name, rest = line[:34].strip(), line[34:].split()
        rows[name] = (float(rest[0]), int(rest[1]), rest[3])
    return rows


def test_summary_phases_in_time_order_never_negative():
    """A ring tile that ends after "loaded" (a held or late tile, as in a stalled launch): the phases follow the
    stamps' times, named by their two ends, none negative."""
    reqs = [_get(1.0, "/api/patch", end=1.0), _get(3.0, "/runs/view3dtest/ring/12/1/1.png", end=47.0),
            _poll(5, "aaa", 1, 0), _poll(10, "aaa", 2, 1, r="loaded"), _poll(20, "aaa", 3, 2, r="loaded")]
    stamps = {"start": T0, "popen": T0 + 0.1, "ended": T0 + 60, "return": T0 + 60.1}
    rows = _phases(et.summary("x", reqs, stamps))
    assert list(rows) == ["start -> patch answered", "patch answered -> first ring tile", "first ring tile -> loaded",
                          "loaded -> last ring tile", "last ring tile -> Edge's end"], rows
    assert all(seconds >= 0 and done >= 0 for seconds, done, _ in rows.values()), rows
    assert rows["loaded -> last ring tile"][0] == pytest.approx(40.0)


def test_summary_counts_requests_and_polls_by_one_rule():
    """The poll request on a phase's boundary (the one that saw "loaded") belongs to the phase it starts, with the
    completed poll it first reports; so no phase has polls done without poll requests."""
    reqs = [_poll(1, "aaa", 1, 0), _poll(2, "aaa", 2, 1), _poll(3, "aaa", 3, 2, r="loaded")]
    stamps = {"start": T0, "popen": T0 + 0.1, "ended": T0 + 4, "return": T0 + 4}
    rows = _phases(et.summary("x", reqs, stamps))
    # [0, 3): requests at 1 and 2, the first completed poll reported at 2; [3, end): the request at 3 reports the 2nd
    assert rows["start -> loaded"] == (3.0, 1, "2.0") and rows["loaded -> Edge's end"] == (1.0, 1, "1.0"), rows
    minute = next(line for line in et.summary("x", reqs, stamps).splitlines() if line.startswith("  0 "))
    assert minute.split()[1:3] == ["3", "2"]  # three requests, two completed polls in the one minute


def test_sampler_reads_a_childs_cpu(tmp_path, monkeypatch):
    """The CPU seconds of a launched process that burns about 1.5 s are read (the read 1 s after the start)."""
    monkeypatch.setenv("FINDALINE_EDGE_TIMELINE", str(tmp_path))
    burn = "import time\nend = time.process_time() + 1.5\nwhile time.process_time() < end: pass\ntime.sleep(1.5)\n"
    et.run_edge([sys.executable, "-c", burn], 60, et.Recorder(), "burn")
    with gzip.open(tmp_path / "burn-1.json.gz", "rt", encoding="utf-8") as f:
        raw = json.load(f)
    assert et.cpu_by_kind(raw["samples"])["browser"] > 0.3, raw["samples"]
    assert raw["cpu"]["kinds"]["browser"] > 0.3 and len(raw["samples"]) >= 2


def test_kind_of_under_and_cpu_by_kind():
    assert et.kind_of(["msedge.exe", "--no-first-run"]) == "browser"
    assert et.kind_of(["msedge.exe", "--type=gpu-process"]) == "gpu-process"
    assert et.kind_of(["msedge.exe", "--type=renderer", "--lang=en"]) == "renderer"
    network = ["msedge.exe", "--type=utility", "--utility-sub-type=network.mojom.NetworkService"]
    assert et.kind_of(network) == "network" and et.kind_of(network, utility_split=False) == "utility"
    assert et.kind_of(["msedge.exe", "--type=utility", "--utility-sub-type=storage.mojom.StorageService"]) == "utility"
    assert et.kind_of(["msedge.exe", "--type=crashpad-handler"]) == "other"
    base = os.path.join(os.path.abspath(os.sep), "fal", "ring-w")
    assert et._under(os.path.join(base, "t0", "edge"), base) and et._under(base, base)
    assert not et._under(base + "-other", base) and not et._under(os.path.dirname(base), base)
    samples = [{"pids": {"1-1.0": ["renderer", 1.0], "2-1.0": ["gpu-process", 2.0]}},
               {"pids": {"1-1.0": ["renderer", 3.0], "3-1.0": ["renderer", 0.5]}}]  # 2 ended: its last value counts
    assert et.cpu_by_kind(samples) == {"renderer": 3.5, "gpu-process": 2.0}


class _FakeProcess:
    def __init__(self, name, cmdline):
        self.info = {"name": name}
        self._cmdline = cmdline

    def cmdline(self):
        if self._cmdline is None:
            raise psutil.AccessDenied(1)
        return self._cmdline


def test_edge_census_counts_only(monkeypatch, tmp_path):
    ours = str(tmp_path / "t0" / "edge")
    fakes = [_FakeProcess("msedge.exe", ["msedge.exe", f"--user-data-dir={ours}", "--no-first-run"]),
             _FakeProcess("msedge.exe", ["msedge.exe", "--type=renderer", f"--user-data-dir={ours}"]),
             _FakeProcess("msedge.exe", ["msedge.exe", "--type=utility", "--utility-sub-type=network.mojom.X",
                                         r"--user-data-dir=C:\Users\someone\Edge"]),
             _FakeProcess("MSEDGE.EXE", None),  # another user's: unreadable
             _FakeProcess("python.exe", ["python.exe", f"--user-data-dir={ours}"])]
    monkeypatch.setattr(et.psutil, "process_iter", lambda attrs=None: iter(fakes))
    found = et.edge_census(tmp_path)
    assert found == {"kinds": {"browser": 1, "renderer": 1, "utility": 1, "unreadable": 1}, "total": 4,
                     "under_basetemp": 2}
    assert et.edge_census(None)["under_basetemp"] is None
    text = json.dumps(found)
    assert "someone" not in text and str(tmp_path) not in text and "--" not in text  # counts only


def test_probe_hold_answered_by_the_recorder(monkeypatch):
    """PROBE: a `hold` request never reaches the app; it is answered 204 when the client went away (or after
    HOLD_SECONDS), recorded with its query."""
    recorder = et.Recorder()
    called = []

    async def app(scope, receive, send):
        called.append(scope["path"])

    wrapped = recorder.wrap(app)

    async def call(messages):
        sent = []

        async def receive():
            if messages:
                return messages.pop(0)
            await asyncio.sleep(3600)

        async def send(message):
            sent.append(message)

        await wrapped({"type": "http", "path": "/runs/view3dtest/hold", "query_string": b"poll=a-1&p=0"}, receive,
                      send)
        return sent

    gone = asyncio.run(call([{"type": "http.request", "body": b""}, {"type": "http.disconnect"}]))
    monkeypatch.setattr(et, "HOLD_SECONDS", 0.2)
    late = asyncio.run(call([{"type": "http.request", "body": b""}]))
    assert called == [] and gone[0]["status"] == 204 and late[0]["status"] == 204
    first, second = recorder.requests()
    assert first.query == "poll=a-1&p=0" and first.end is not None and second.end - second.start >= 0.2


def test_probe_frames_and_name_in_the_summary():
    reqs = [_poll(1, "aaa", 1, 0), _poll(2, "aaa", 2, 1),
            et.Request(T0 + 1.5, T0 + 1.51, "/runs/view3dtest/stubs.js", "frame=10&f=3&r=loading", 200),
            et.Request(T0 + 70, T0 + 70.01, "/runs/view3dtest/stubs.js", "frame=40&f=9&r=loading", 200),
            et.Request(T0 + 3, T0 + 3.01, "/runs/view3dtest/hold", "poll=bbb-1&p=0&r=loaded", 204)]
    text = et.summary("full-None", reqs, {"start": T0, "ended": T0 + 80, "return": T0 + 80}, probe="frames")
    lines = text.splitlines()
    assert lines[0] == "EDGE-TIMELINE full-None 80.0 s probe=frames"
    assert "frames: 2 reports, largest frame 40, last at 70.0" in text
    rows = [line.split() for line in lines if line[:4].strip().isdigit()]
    assert rows[0][1] == "3" and rows[0][-2] == "10" and rows[1][-2] == "40"  # the hold request is a poll request
    assert "polls B: 1 requests" in text and "requests: 5, stubs.js 3, polls 3" in text


def test_probe_one_counts_polls_from_g():
    """PROBE one: both scripts share one chain, so a script's p reaches the server only on the requests it started;
    the page-wide g (the polls of both scripts completed when the request started) counts the polls done."""
    def poll(t, pid, n, p, g):
        return et.Request(T0 + t, T0 + t + 0.01, "/runs/view3dtest/stubs.js",
                          f"poll={pid}-{n}&p={p}&f=&r={'loaded' if t >= 70 else ''}&t=&d=&v=0&g={g}", 200)
    # A asks most requests; B's polls are woken by A's answers and reported only through g
    reqs = [poll(1, "aaa", 1, 0, 0), poll(2, "bbb", 1, 0, 0), poll(10, "aaa", 2, 1, 3), poll(50, "aaa", 3, 2, 8),
            poll(70, "aaa", 4, 3, 12), poll(80, "bbb", 2, 7, 20)]
    stamps = {"start": T0, "popen": T0 + 0.1, "ended": T0 + 90, "return": T0 + 90}
    text = et.summary("full-None", reqs, stamps, probe="one")
    assert "polls: counted from g (one chain)" in text
    assert "polls A: 4 requests, 3 completed" in text and "polls B: 2 requests, 7 completed" in text
    assert all(line.endswith(" (own requests only)") for line in text.splitlines() if line.startswith("polls ")
               and not line.startswith("polls:"))
    minutes = [line.split() for line in text.splitlines() if line[:4].strip().isdigit()]
    assert [row[2] for row in minutes] == ["8", "12"]  # minute 0: g 8 less 0; minute 1: g 20 less 8
    rows = _phases(text)
    assert rows["start -> loaded"][1] == 8 and rows["loaded -> Edge's end"][1] == 12, rows
    plain = et.summary("x", [r._replace(query=r.query.rsplit("&g=", 1)[0]) for r in reqs], stamps)
    assert "counted from g" not in plain and "own requests" not in plain  # without g: per script the largest p, summed (3 + 7)
    assert [line.split()[2] for line in plain.splitlines() if line[:4].strip().isdigit()] == ["2", "8"]


def test_probe_real_lines_in_the_summary():
    """PROBE real: the selectors' stamps on a line of their own, the cpu line's note, the launch's own lines before
    the end; none of them without their values."""
    stamps = {"start": T0, "popen": T0 + 1, "ring": T0 + 20, "result": T0 + 24.5, "ended": T0 + 25, "return": T0 + 25}
    cpu = {"kinds": {}, "pytest": 1.0, "samples": 0, "left": None, "note": "no CPU sampler (0 new, not one)"}
    text = et.summary("full-None", [], stamps, cpu, probe="real", notes=["renderer: SwiftShader", "left after close: 0"])
    lines = text.splitlines()
    assert lines[0] == "EDGE-TIMELINE full-None 25.0 s probe=real"
    assert "stamps: #ring seen 20.0, #result seen 24.5" in lines
    assert lines[-3:] == ["renderer: SwiftShader", "left after close: 0", "EDGE-TIMELINE end"]
    assert any(line.startswith("cpu: 0 samples") and line.endswith("; no CPU sampler (0 new, not one)") for line in lines)
    stamps.update(watchdog=T0 + 65)
    assert "stamps: #ring seen 20.0, #result seen 24.5, watchdog 65.0" in et.summary("x", [], stamps)
    plain = et.summary("full-None", [], {"start": T0, "return": T0 + 1})
    assert "seen" not in plain and "watchdog" not in plain and "renderer" not in plain and "sampler" not in plain
