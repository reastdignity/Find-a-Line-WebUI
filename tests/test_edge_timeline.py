"""tests/edge_timeline.py without a browser (they run on Linux too): the recorder on a tiny ASGI app, the summary on
made-up records (a healthy launch, one stopped at the ceiling, one without a poll, two scripts' polls), run_edge
with this Python in place of Edge (its stdout returned; at a 2 s ceiling TimeoutExpired raised, the block printed,
the child ended and its own child left alone), the raw JSON only with FINDALINE_EDGE_TIMELINE."""

import asyncio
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
    assert phase.split()[3:] == ["10.0", "9", "1.11", "2.2"], phase  # 10 s, 9 polls (p counts those before), 20 requests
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
    assert files == ["full_edges-1.json", "full_edges-2.json"]
    raw = json.loads((folder / files[0]).read_text("utf-8"))
    assert raw["label"] == "full/edges" and {"start", "popen", "ended", "return"} <= set(raw["stamps"])
    assert raw["samples"] and raw["requests"] == []
